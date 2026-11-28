import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from opentickertx.fake_fundamentals import FakeFundamentalsSource
from opentickertx.yfinance_source import YFinanceSource

FIXTURES = Path(__file__).parent / "fixtures"


class RecordedTicker:
    """Stands in for yfinance.Ticker, built from a made-up fixture file."""

    def __init__(self, symbol: str):
        data = json.loads((FIXTURES / "yfinance" / f"{symbol.lower()}.json").read_text())
        self.info = data.pop("info")
        for attr, rows in data.items():
            frame = pd.DataFrame(rows).T if rows else pd.DataFrame()
            if not frame.empty:
                frame.columns = pd.to_datetime(frame.columns)
            setattr(self, attr, frame)


@pytest.fixture
def source():
    return YFinanceSource(ticker_factory=RecordedTicker)


def test_statements_map_to_periods_newest_first(source):
    periods = source.fetch_statements("SOFTCO")
    annual = [p for p in periods if p.period_type == "annual"]

    assert len(annual) >= 4
    assert annual[0].period_end == date(2026, 3, 31)
    assert [p.period_end for p in annual] == sorted((p.period_end for p in annual), reverse=True)
    latest = annual[0]
    assert latest.revenue and latest.net_income and latest.equity and latest.operating_cash_flow
    assert latest.net_income / latest.shares == pytest.approx(latest.eps, rel=0.01)
    assert any(p.period_type == "quarterly" for p in periods)


def test_lender_has_no_operating_lines(source):
    latest = next(p for p in source.fetch_statements("LENDCO") if p.period_type == "annual")

    assert latest.revenue is not None and latest.net_income is not None
    assert latest.operating_income is None
    assert latest.current_assets is None and latest.current_liabilities is None


def test_snapshot_converts_dividend_yield_to_a_fraction(source):
    snap = source.fetch_snapshot("SOFTCO")
    raw = RecordedTicker("SOFTCO").info["dividendYield"]

    assert snap.dividend_yield == pytest.approx(raw / 100)
    assert snap.market_cap > 0 and snap.pe > 0
    assert snap.sector and snap.industry


def test_statement_currency_is_kept(source):
    assert source.fetch_snapshot("USDCO").financial_currency == "USD"
    assert {p.financial_currency for p in source.fetch_statements("USDCO")} == {"USD"}


def test_fake_source_reads_fixture_and_raises_for_failing_symbols():
    fake = FakeFundamentalsSource(FIXTURES / "scorecard")

    snap = fake.fetch_snapshot("ALFA")
    periods = fake.fetch_statements("ALFA")
    assert snap.pe == 10
    assert [p.period_end.year for p in periods if p.period_type == "annual"] == [
        2026,
        2025,
        2024,
        2023,
    ]
    assert fake.fetch_snapshot("NOPE") is None
    assert fake.fetch_statements("NOPE") == []
    with pytest.raises(RuntimeError):
        fake.fetch_statements("FAILCO")
