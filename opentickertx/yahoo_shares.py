"""Yahoo share history in Yahoo's own units for the price gap check."""

import math
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from opentickertx.source import Bar, HistoryRateLimitError


def _default_ticker(symbol: str):
    import yfinance

    return yfinance.Ticker(symbol)


def yahoo_share_bars(
    symbol: str, start: date, end: date, ticker: Callable[[str], Any] = _default_ticker
) -> list[Bar]:
    """Fetch daily Yahoo rows from start through end."""
    from yfinance.exceptions import YFPricesMissingError, YFRateLimitError

    try:
        frame = ticker(f"{symbol}.NS").history(
            start=start.isoformat(),
            end=(end + timedelta(days=1)).isoformat(),
            auto_adjust=False,
            raise_errors=True,
        )
    except YFRateLimitError as exc:
        raise HistoryRateLimitError(str(exc)) from exc
    except YFPricesMissingError:
        # An answer, not a failure: counting it would let such symbols stop every later fill.
        return []
    bars = []
    for stamp, row in frame.iterrows():
        day = stamp.date()
        if not start <= day <= end:
            continue
        try:
            prices = [float(row.get(key, math.nan)) for key in ("Open", "High", "Low", "Close")]
        except (TypeError, ValueError):
            continue
        value = row.get("Volume")
        volume = int(value) if value is not None and math.isfinite(value) else 0
        bars.append(Bar(symbol, day, *prices, None, volume, source="yahoo"))
    return bars
