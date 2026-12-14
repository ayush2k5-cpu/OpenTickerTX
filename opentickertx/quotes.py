import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from threading import Lock
from time import monotonic
from typing import Literal

import duckdb

from opentickertx.nse_source import McpSessions
from opentickertx.source import IST, MarketSource, Quote
from opentickertx.store import read_bars

CACHE_TTL = timedelta(seconds=60)
FETCH_BUDGET_SECONDS = 20
MAX_QUOTE_AGE = timedelta(minutes=3) + CACHE_TTL
MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)
logger = logging.getLogger(__name__)
_warned_calendar_years: set[int] = set()
_calendar_warning_lock = Lock()

# NSE capital market circulars CMTR71775 and CMTR72260.
# Add the 2027 holiday list when NSE publishes it.
TRADING_HOLIDAYS = {
    2026: {
        (1, 15),
        (1, 26),
        (3, 3),
        (3, 26),
        (3, 31),
        (4, 3),
        (4, 14),
        (5, 1),
        (5, 28),
        (6, 26),
        (9, 14),
        (10, 2),
        (10, 20),
        (11, 10),
        (11, 24),
        (12, 25),
    },
}


def is_trading_day(day: date) -> bool:
    holidays = TRADING_HOLIDAYS.get(day.year)
    if holidays is None:
        with _calendar_warning_lock:
            if day.year not in _warned_calendar_years:
                _warned_calendar_years.add(day.year)
                logger.warning("Using weekday hours because %s has no holiday calendar", day.year)
    return day.weekday() < 5 and (holidays is None or (day.month, day.day) not in holidays)


def _market_open(now: datetime) -> bool:
    local = now.astimezone(IST)
    return is_trading_day(local.date()) and MARKET_OPEN <= local.time() < MARKET_CLOSE


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class DisplayPrice:
    label: Literal["delayed", "close"]
    price: float | None
    change: float | None
    change_pct: float | None
    quote_time: datetime | None = None


def display_price(
    con: duckdb.DuckDBPyConnection,
    symbol: str,
    quote: Quote | None,
    close: float | None,
    close_change_pct: float | None,
) -> DisplayPrice:
    if quote is not None:
        prev_close = quote.price - quote.change
        change_pct = 100 * quote.change / prev_close if prev_close > 0 else None
        return DisplayPrice("delayed", quote.price, quote.change, change_pct, quote.time)

    if close is None:
        # Backfill can make bars available before metrics have been computed.
        (last_date,) = con.execute(
            "SELECT max(date) FROM daily_bars WHERE symbol = ? AND close IS NOT NULL", [symbol]
        ).fetchone()
        if last_date is not None:
            bar = read_bars(con, symbol, last_date, last_date)[0]
            close, prev_close = bar["close"], bar["prev_close"]
            if prev_close:
                change = close - prev_close
                return DisplayPrice("close", close, change, 100 * change / prev_close)

    change = None
    if close is not None and close_change_pct is not None and close_change_pct > -100:
        change = close - close / (1 + close_change_pct / 100)
    return DisplayPrice("close", close, change, close_change_pct)


class DelayedQuotes:
    def __init__(self, source: MarketSource, clock: Callable[[], datetime] = utc_now):
        self._source = source
        self._clock = clock
        self._lock = Lock()
        self._pool = ThreadPoolExecutor(max_workers=4)
        self._sessions = McpSessions()

    def close(self) -> None:
        self._pool.shutdown(cancel_futures=True)
        self._sessions.close()

    def get(self, con: duckdb.DuckDBPyConnection, symbols: list[str]) -> dict[str, Quote]:
        deadline = monotonic() + FETCH_BUDGET_SECONDS
        with self._lock:
            now = self._clock().astimezone(UTC)
            if not symbols or not _market_open(now):
                return {}

            # DuckDB TIMESTAMP columns store UTC without timezone information.
            utc = now.replace(tzinfo=None)
            rows = con.execute(
                """
                SELECT symbol, price, change, quote_time FROM quotes_cache
                WHERE symbol IN (SELECT unnest(?::VARCHAR[]))
                  AND fetched_at > ? AND fetched_at <= ?
                """,
                [symbols, utc - CACHE_TTL, utc],
            ).fetchall()
            snapshots = {
                symbol: Quote(symbol, price, change, stamp.replace(tzinfo=UTC)) if stamp else None
                for symbol, price, change, stamp in rows
            }
        missing = dict.fromkeys(symbol for symbol in symbols if symbol not in snapshots)
        if missing:
            pending = {
                self._pool.submit(self._sessions.run, self._fetch, symbol, deadline): symbol
                for symbol in missing
            }
            done, unfinished = wait(pending, timeout=max(0, deadline - monotonic()))
            for future in unfinished:
                future.cancel()
            received = {}
            for future in done:
                finished_at, quote = future.result()
                if finished_at <= deadline:
                    received[pending[future]] = quote
            with self._lock:
                now = self._clock().astimezone(UTC)
                if received:
                    self._cache(con, received, now, utc)
            snapshots.update(received)

        if not _market_open(now):
            return {}
        return {
            symbol: quote
            for symbol, quote in snapshots.items()
            if quote is not None
            and timedelta(0) <= now - quote.time <= MAX_QUOTE_AGE
            and _market_open(quote.time)
        }

    def _fetch(self, symbol: str, deadline: float) -> tuple[float, Quote | None]:
        if monotonic() < deadline:
            try:
                for quote in self._source.fetch_quotes([symbol]):
                    if quote.symbol == symbol:
                        stamp = quote.time
                        if stamp.tzinfo is None:
                            stamp = stamp.replace(tzinfo=IST)
                        return monotonic(), Quote(
                            symbol, quote.price, quote.change, stamp.astimezone(UTC)
                        )
            except Exception as exc:
                logger.debug("Quote unavailable for %s: %s", symbol, exc)
        return monotonic(), None

    @staticmethod
    def _cache(
        con: duckdb.DuckDBPyConnection,
        quotes: dict[str, Quote | None],
        now: datetime,
        started: datetime,
    ) -> None:
        rows = [
            {
                "symbol": symbol,
                "price": quote.price if quote else None,
                "change": quote.change if quote else None,
                "quote_time": quote.time.replace(tzinfo=None) if quote else None,
            }
            for symbol, quote in quotes.items()
        ]
        # A missing quote is cached too, so page requests do not repeatedly retry it.
        con.execute(
            """
            INSERT INTO quotes_cache (symbol, price, change, quote_time, fetched_at)
            SELECT q.symbol, q.price, q.change, q.quote_time, ?
            FROM unnest(?::STRUCT(symbol VARCHAR, price DOUBLE, change DOUBLE,
                                 quote_time TIMESTAMP)[]) AS snapshots(q)
            ON CONFLICT (symbol) DO UPDATE SET price = excluded.price, change = excluded.change,
                quote_time = excluded.quote_time, fetched_at = excluded.fetched_at
            WHERE quotes_cache.fetched_at IS NULL OR quotes_cache.fetched_at < ?
                OR excluded.quote_time >= quotes_cache.quote_time
                OR (excluded.quote_time IS NOT NULL AND quotes_cache.quote_time IS NULL)
            """,
            [now.replace(tzinfo=None), rows, started],
        )
