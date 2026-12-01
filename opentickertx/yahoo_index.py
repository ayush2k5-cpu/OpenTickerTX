"""Nifty 50 days older than NSE's index history, from yfinance. See docs/DataSources.md."""

import math
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from opentickertx.source import Bar

YAHOO_INDEXES = {"Nifty 50": "^NSEI"}


def _default_ticker(symbol: str):
    import yfinance

    return yfinance.Ticker(symbol)


def yahoo_index_bars(
    index: str, start: date, end: date, ticker: Callable[[str], Any] = _default_ticker
) -> list[Bar]:
    """Daily bars from start through end, or nothing for an index we do not take from Yahoo."""
    symbol = YAHOO_INDEXES.get(index)
    if symbol is None:
        return []
    frame = ticker(symbol).history(
        start=start.isoformat(), end=(end + timedelta(days=1)).isoformat(), auto_adjust=False
    )
    bars = []
    for stamp, row in frame.iterrows():
        day = stamp.date()
        prices = [float(row[key]) for key in ("Open", "High", "Low", "Close")]
        if not start <= day <= end or not all(math.isfinite(p) and p > 0 for p in prices):
            continue
        volume = float(row["Volume"])
        bars.append(
            Bar(
                index,
                day,
                *prices,
                None,
                int(volume) if math.isfinite(volume) else 0,
                source="yahoo",
            )
        )
    # An empty answer is how yfinance often fails: say so, so the download is tried again.
    if not bars:
        raise RuntimeError(f"Yahoo returned no {index} history from {start} to {end}")
    return sorted(bars, key=lambda bar: bar.date)
