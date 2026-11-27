"""FundamentalsSource backed by yfinance (unofficial Yahoo Finance wrapper), `.NS` symbols.

Personal, local use only; see docs/DataSources.md. Field quirks found in the Otx20 spike:
dividend yield comes in percent, lenders have no operating income, EBIT, current assets or
current liabilities, and some companies report statements in another currency.
"""

import math
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from opentickertx.fundamentals_source import FundamentalsSnapshot, PeriodType, StatementPeriod

INCOME_ROWS = {
    "revenue": "Total Revenue",
    "gross_profit": "Gross Profit",
    "operating_income": "Operating Income",
    "ebit": "EBIT",
    "net_income": "Net Income",
    "eps": "Diluted EPS",
}
BALANCE_ROWS = {
    "total_assets": "Total Assets",
    "total_debt": "Total Debt",
    "current_assets": "Current Assets",
    "current_liabilities": "Current Liabilities",
    "equity": "Stockholders Equity",
    "shares": "Ordinary Shares Number",
}
CASH_ROWS = {"operating_cash_flow": "Operating Cash Flow"}


def _num(value: Any) -> float | None:
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def _columns(frame, rows: dict[str, str]) -> dict:
    """{period end date: {field: value}} from a yfinance statement frame."""
    out: dict = {}
    if frame is None or frame.empty:
        return out
    for col in frame.columns:
        values = {
            field: _num(frame.at[row, col]) if row in frame.index else None
            for field, row in rows.items()
        }
        out[col.date()] = values
    return out


def map_statements(
    symbol: str,
    period_type: PeriodType,
    income,
    balance,
    cash,
    currency: str | None,
) -> list[StatementPeriod]:
    """Join the three statement frames on period end; a period needs an income statement."""
    inc = _columns(income, INCOME_ROWS)
    bal = _columns(balance, BALANCE_ROWS)
    csh = _columns(cash, CASH_ROWS)
    periods = []
    for end in sorted(inc, reverse=True):
        values = {**inc[end], **bal.get(end, {}), **csh.get(end, {})}
        if all(v is None for v in values.values()):
            continue
        periods.append(
            StatementPeriod(
                symbol=symbol,
                period_end=end,
                period_type=period_type,
                financial_currency=currency,
                **values,
            )
        )
    return periods


def map_snapshot(symbol: str, info: dict, fetched_at: datetime) -> FundamentalsSnapshot | None:
    if not info or _num(info.get("marketCap")) is None:
        return None
    dividend_yield = _num(info.get("dividendYield"))
    return FundamentalsSnapshot(
        symbol=symbol,
        fetched_at=fetched_at,
        market_cap=_num(info.get("marketCap")),
        pe=_num(info.get("trailingPE")),
        pb=_num(info.get("priceToBook")),
        ev_ebitda=_num(info.get("enterpriseToEbitda")),
        dividend_yield=dividend_yield / 100 if dividend_yield is not None else None,
        sector=info.get("sector") or None,
        industry=info.get("industry") or None,
        financial_currency=info.get("financialCurrency") or None,
    )


def _default_ticker(symbol: str):
    import yfinance

    return yfinance.Ticker(f"{symbol}.NS")


class YFinanceSource:
    def __init__(self, ticker_factory: Callable[[str], Any] = _default_ticker):
        self._ticker = ticker_factory

    def fetch_statements(self, symbol: str) -> list[StatementPeriod]:
        t = self._ticker(symbol)
        currency = (t.info or {}).get("financialCurrency")
        annual = map_statements(
            symbol, "annual", t.income_stmt, t.balance_sheet, t.cashflow, currency
        )
        quarterly = map_statements(
            symbol,
            "quarterly",
            t.quarterly_income_stmt,
            t.quarterly_balance_sheet,
            t.quarterly_cashflow,
            currency,
        )
        return annual + quarterly

    def fetch_snapshot(self, symbol: str) -> FundamentalsSnapshot | None:
        return map_snapshot(symbol, self._ticker(symbol).info, datetime.now(UTC))
