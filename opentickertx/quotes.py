from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from threading import Lock
from typing import Literal

import duckdb

from opentickertx.source import IST, MarketSource, Quote
from opentickertx.store import read_bars

CACHE_TTL = timedelta(seconds=60)
MAX_QUOTE_AGE = timedelta(minutes=3) + CACHE_TTL
MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)

# NSE capital market circulars CMTR71775 and CMTR72260. Years without a calendar use closes.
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


def _market_open(now: datetime) -> bool:
    local = now.astimezone(IST)
    holidays = TRADING_HOLIDAYS.get(local.year)
    return (
        holidays is not None
        and local.weekday() < 5
        and (local.month, local.day) not in holidays
        and MARKET_OPEN <= local.time() < MARKET_CLOSE
    )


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

    def get(self, con: duckdb.DuckDBPyConnection, symbols: list[str]) -> dict[str, Quote]:
        if not symbols or not _market_open(self._clock()):
            return {}
        with self._lock:
            now = self._clock().astimezone(UTC)
            if not _market_open(now):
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
            missing = list(dict.fromkeys(symbol for symbol in symbols if symbol not in snapshots))
            if missing:
                received = {}
                for quote in self._source.fetch_quotes(missing):
                    stamp = quote.time
                    if stamp.tzinfo is None:
                        stamp = stamp.replace(tzinfo=IST)
                    received[quote.symbol] = Quote(
                        quote.symbol, quote.price, quote.change, stamp.astimezone(UTC)
                    )
                now = self._clock().astimezone(UTC)
                self._cache(con, missing, received, now)
                snapshots.update((symbol, received.get(symbol)) for symbol in missing)

        if not _market_open(now):
            return {}
        return {
            symbol: quote
            for symbol, quote in snapshots.items()
            if quote is not None
            and timedelta(0) <= now - quote.time <= MAX_QUOTE_AGE
            and _market_open(quote.time)
        }

    @staticmethod
    def _cache(
        con: duckdb.DuckDBPyConnection,
        symbols: list[str],
        quotes: dict[str, Quote],
        now: datetime,
    ) -> None:
        rows = []
        for symbol in symbols:
            quote = quotes.get(symbol)
            rows.append(
                {
                    "symbol": symbol,
                    "price": quote.price if quote else None,
                    "change": quote.change if quote else None,
                    "quote_time": quote.time.replace(tzinfo=None) if quote else None,
                }
            )
        # A missing quote is cached too, so page requests do not repeatedly retry it.
        con.execute(
            """
            INSERT OR REPLACE INTO quotes_cache (symbol, price, change, quote_time, fetched_at)
            SELECT q.symbol, q.price, q.change, q.quote_time, ?
            FROM unnest(?::STRUCT(symbol VARCHAR, price DOUBLE, change DOUBLE,
                                 quote_time TIMESTAMP)[]) AS snapshots(q)
            """,
            [now.replace(tzinfo=None), rows],
        )
