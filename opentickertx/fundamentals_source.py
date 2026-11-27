"""FundamentalsSource: the one seam between the app and wherever company fundamentals come from.

Same rule as MarketSource: nothing above this module knows a source's field names. Ratios are
fractions (0.15 means 15 percent). Statement values are in `financial_currency`, which can differ
from the trading currency (INFY reports in USD), so only ratios within statements are unit-free.
"""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, Protocol

PeriodType = Literal["annual", "quarterly"]


@dataclass(frozen=True)
class StatementPeriod:
    symbol: str
    period_end: date
    period_type: PeriodType
    financial_currency: str | None = None
    revenue: float | None = None
    gross_profit: float | None = None
    operating_income: float | None = None
    ebit: float | None = None
    net_income: float | None = None
    eps: float | None = None
    total_assets: float | None = None
    total_debt: float | None = None
    current_assets: float | None = None
    current_liabilities: float | None = None
    equity: float | None = None
    shares: float | None = None
    operating_cash_flow: float | None = None


@dataclass(frozen=True)
class FundamentalsSnapshot:
    symbol: str
    fetched_at: datetime
    market_cap: float | None = None
    pe: float | None = None
    pb: float | None = None
    ev_ebitda: float | None = None
    dividend_yield: float | None = None
    sector: str | None = None
    industry: str | None = None
    financial_currency: str | None = None


class FundamentalsSource(Protocol):
    def fetch_statements(self, symbol: str) -> list[StatementPeriod]:
        """Annual and quarterly periods, newest first; empty when the source has none."""
        ...

    def fetch_snapshot(self, symbol: str) -> FundamentalsSnapshot | None: ...
