"""Turn Yahoo's rows into raw bars for missing share price days.

The rules are in docs/OpenTickerTxGapFillSpec.md.
"""

from bisect import bisect_left, bisect_right
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from itertools import groupby
from math import isfinite, prod

from opentickertx.source import Bar

# Asked on each side of the missing days, so the answer holds days to compare.
REQUEST_MARGIN = timedelta(days=20)
TOLERANCE = 0.005
COMPARE_DAYS = 5


@dataclass(frozen=True)
class Refusal:
    """A stretch of missing days that was not filled, and why."""

    first: date
    last: date
    reason: str


@dataclass(frozen=True)
class FillResult:
    bars: list[Bar]
    refusals: list[Refusal]
    compared: bool  # the answer held at least one day that NSE also has

    @property
    def covered(self) -> bool:
        """True when these days never need asking again."""
        return self.compared and not self.refusals


def _raw_bar(row: Bar, factors: Collection[tuple[date, float]]) -> Bar | None:
    """Undo Yahoo's split and bonus correction, or None for a row that cannot be used."""
    # Yahoo shows volume 0 for days without trades, such as a suspension.
    if not (isfinite(row.volume) and row.volume > 0):
        return None
    factor = prod(value for ex_date, value in factors if ex_date > row.date)
    prices = [row.open, row.high, row.low, row.close]
    if not all(isfinite(price) for price in prices):
        return None
    opened, high, low, close = (round(price / factor, 2) for price in prices)
    if min(opened, high, low, close) <= 0 or high < low:
        return None
    volume = round(row.volume * factor)
    if volume == 0:
        return None
    return Bar(
        row.symbol, row.date, opened, high, low, close, None, volume, close * volume, source="yahoo"
    )


def fill_missing(
    rows: Iterable[Bar],
    missing: Collection[date],
    stored: Mapping[date, tuple[float, str]],
    factors: Collection[tuple[date, float]],
) -> FillResult:
    """Bars to store for one stock's missing days.

    `rows` are Yahoo's own numbers, `stored` maps every stored day to its close and source, and
    `factors` are the stock's split and bonus factors with their ex-dates.
    """
    usable = {bar.date: bar for row in rows if (bar := _raw_bar(row, factors))}
    compare = sorted(day for day in usable if day in stored and stored[day][1] == "nse")
    stored_days = sorted(stored)
    accepted: list[Bar] = []
    refusals: list[Refusal] = []
    # Missing days that share a position among the stored days have no stored bar between them.
    for _, group in groupby(sorted(missing), key=lambda day: bisect_left(stored_days, day)):
        stretch = list(group)
        bars = [usable[day] for day in stretch if day in usable]
        if not bars:
            continue
        before = compare[: bisect_left(compare, stretch[0])][-COMPARE_DAYS:]
        after = compare[bisect_right(compare, stretch[-1]) :][:COMPARE_DAYS]
        differs = next(
            (
                day
                for day in before + after
                # The tiny extra keeps exactly 0.5% inside despite binary fractions.
                if abs(usable[day].close - stored[day][0]) > TOLERANCE * stored[day][0] + 1e-9
            ),
            None,
        )
        if differs is not None:
            reason = (
                f"close differs on {differs}: Yahoo {usable[differs].close:.2f},"
                f" NSE {stored[differs][0]:.2f}"
            )
        elif not before and not after:
            reason = "no day to compare with NSE"
        else:
            accepted += bars
            continue
        refusals.append(Refusal(stretch[0], stretch[-1], reason))

    closes = {day: close for day, (close, _) in stored.items()}
    closes |= {bar.date: bar.close for bar in accepted}
    days = sorted(closes)
    filled = []
    for bar in accepted:
        at = bisect_left(days, bar.date)
        previous = None
        if at:
            # As NSE does on an ex-day: the previous close is restated for the split or bonus.
            day = days[at - 1]
            factor = prod(value for ex_date, value in factors if day < ex_date <= bar.date)
            previous = round(closes[day] * factor, 2)
        filled.append(replace(bar, prev_close=previous))
    return FillResult(filled, refusals, bool(compare))
