"""MarketSource: the one seam between the app and wherever market data comes from.

Nothing above this module knows a source's field names; adapters map into these records.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Protocol

IST = timezone(timedelta(hours=5, minutes=30), "IST")


class HistoryRateLimitError(RuntimeError):
    """The history source is limiting requests."""


@dataclass(frozen=True)
class Instrument:
    symbol: str
    name: str | None = None
    isin: str | None = None
    series: str | None = None
    sector: str | None = None
    is_index: bool = False


@dataclass(frozen=True)
class Bar:
    symbol: str
    date: date
    open: float
    high: float
    low: float
    close: float
    prev_close: float | None
    volume: int
    turnover: float | None = None
    trades: int | None = None
    source: str = "nse"  # nse or yahoo


@dataclass(frozen=True)
class CorporateAction:
    symbol: str
    ex_date: date
    kind: str  # split, bonus, dividend or other
    ratio: float | None = None
    amount: float | None = None
    purpose: str = ""
    adjustment_factor: float | None = None


@dataclass(frozen=True)
class Quote:
    symbol: str
    price: float
    change: float
    time: datetime


class MarketSource(Protocol):
    def list_instruments(self) -> list[Instrument]: ...

    def fetch_bars(self, symbol: str, start: date, end: date) -> list[Bar]: ...

    def fetch_latest_bars(self, symbols: list[str]) -> list[Bar]:
        """The latest trading day's bar for each symbol (at most 50 per call)."""
        ...

    def fetch_index_bars(self, index: str, start: date, end: date) -> list[Bar]: ...

    def fetch_corporate_actions(
        self, symbol: str, start: date, end: date
    ) -> list[CorporateAction]: ...

    def fetch_quotes(self, symbols: list[str]) -> list[Quote]: ...

    def fetch_index_constituents(self, index: str) -> list[str]: ...
