"""Monthly equal-weight backtests over a single snapshot of the local price history."""

from array import array
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date
from itertools import chain, groupby, pairwise
from math import prod
from operator import itemgetter
from statistics import median

import duckdb
from pydantic import ValidationError

from opentickertx.metrics import MetricHistory, covers_period, period_start
from opentickertx.screener import (
    FIELDS,
    Condition,
    ScreenDefinition,
    ScreenError,
    condition_clauses,
    universe_clause,
)
from opentickertx.universes import INDEX_NAME_BY_ID

COST = 0.0025
MIN_TURNOVER = 10_000_000
TURNOVER_WINDOW = 20
type Actions = list[tuple[date, float]]
UNSUPPORTED_FIELDS = {f.id for f in FIELDS if f.group not in ("price", "volume", "technical")}
MIN_BARS = {
    "volatility_20d": 21,
    "macd": 34,
    "price_vs_sma_50_pct": 50,
    "price_vs_sma_200_pct": 200,
    "golden_cross": 210,
    "death_cross": 210,
}


class BacktestError(ValueError):
    def __init__(self, code: str, message: str, fields: list[str] | None = None):
        super().__init__(message)
        self.detail = {"code": code, "message": message, "fields": fields or []}


def parse_screen(body: object) -> ScreenDefinition:
    if isinstance(body, dict):
        if body.get("universe") == "watchlist":
            raise BacktestError(
                "watchlist",
                "A watchlist uses stocks chosen today. Choose All stocks or an index instead.",
            )
        conditions = body.get("conditions", [])
        if conditions == []:
            raise BacktestError("no_conditions", "Add at least one filter to test this screen.")
        if isinstance(conditions, list):
            ids = (c.get("field") for c in conditions if isinstance(c, dict))
            unsupported = sorted({f for f in ids if isinstance(f, str) and f in UNSUPPORTED_FIELDS})
            if unsupported:
                raise BacktestError(
                    "unsupported_fields",
                    "Remove these filters to test with price, volume and technical history: "
                    + ", ".join(unsupported)
                    + ".",
                    unsupported,
                )
        body = {k: v for k, v in body.items() if k not in ("sort", "limit")}
    try:
        definition = ScreenDefinition.model_validate(body)
        condition_clauses(definition.conditions)
    except ValidationError as e:
        error = e.errors()[0]
        location = ".".join(map(str, error["loc"])) or "screen"
        raise BacktestError("invalid_screen", f"Check {location}: {error['msg']}.") from e
    except ScreenError as e:
        raise BacktestError("invalid_screen", str(e)) from e
    return definition


@dataclass
class Swap:
    day: int  # Trade date's position in the Nifty calendar
    testable: list[str] = field(default_factory=list)
    matches: list[str] = field(default_factory=list)


def _schedule(calendar: list[date], conditions: list[Condition]) -> list[Swap]:
    fields = {c.field for c in conditions}
    required = max(MIN_BARS.get(f, TURNOVER_WINDOW) for f in fields)
    swaps = []
    for i, (signal, trade) in enumerate(pairwise(calendar), 1):
        if signal.replace(day=1) == trade.replace(day=1) or i < required:
            continue
        if swaps or all(
            start is None or covers_period(calendar[0], signal, start)
            for start in (period_start(f, signal) for f in fields)
        ):
            swaps.append(Swap(i))
    if len(swaps) < 7:
        raise BacktestError(
            "short_history", "Download more history to cover six complete holding months."
        )
    return swaps


def _stock_rows(con, universe: str, end: date) -> Iterator:
    member_clauses, params = universe_clause(universe)
    # Funds are left out: their unit splits come with no corporate action and look like crashes.
    where = " AND ".join(
        [
            "NOT coalesce(i.is_index, false)",
            "NOT coalesce(i.is_fund, false)",
            "b.date <= ?",
            *member_clauses,
        ]
    )
    cur = con.execute(
        f"""SELECT b.symbol, b.date, b.close, coalesce(b.high, b.close), coalesce(b.low, b.close),
                   b.prev_close, b.volume, b.turnover
            FROM daily_bars b JOIN instruments i USING (symbol)
            WHERE {where}
            ORDER BY b.symbol, b.date""",
        [end, *params],
    )
    batches = iter(lambda: cur.fetchmany(8192), [])
    yield from groupby(chain.from_iterable(batches), key=itemgetter(0))


def _unchecked_funds(con, universe: str) -> int:
    """Stocks in the universe that nobody has yet told apart from funds, so they are tested."""
    member_clauses, params = universe_clause(universe)
    where = " AND ".join(
        [
            "NOT coalesce(i.is_index, false)",
            "i.is_fund IS NULL",
            "EXISTS (SELECT 1 FROM daily_bars b WHERE b.symbol = i.symbol)",
            *member_clauses,
        ]
    )
    return con.execute(f"SELECT count(*) FROM instruments i WHERE {where}", params).fetchall()[0][0]


def _history(rows: Iterable[tuple], actions: Actions) -> MetricHistory | None:
    rows = list(rows)
    if actions:
        # On the first bar after an action the store uses the prior raw close, rebased.
        dates = [row[1] for row in rows]
        by_bar = defaultdict(list)
        for ex_date, factor in actions:
            by_bar[bisect_left(dates, ex_date)].append(factor)
        for i, factors in by_bar.items():
            if 0 < i < len(rows) and rows[i - 1][2] is not None:
                row = rows[i]
                rows[i] = (*row[:5], rows[i - 1][2] * prod(factors), *row[6:])
    valid = [r[1:] for r in rows if r[2] is not None]
    return MetricHistory(*map(list, zip(*valid, strict=True))) if valid else None


def _adjusted(raw: MetricHistory, actions: Actions) -> MetricHistory:
    """Rebuild affected prefixes from raw columns, rounding volume only once per bar."""
    if not actions:
        return raw
    adjusted = MetricHistory(
        raw.dates,
        raw.closes.copy(),
        raw.highs.copy(),
        raw.lows.copy(),
        raw.previous.copy(),
        raw.volumes.copy(),
        raw.turnovers,
    )
    factor = 1.0
    for j in range(len(actions) - 1, -1, -1):
        ex_date, ratio = actions[j]
        factor *= ratio
        end = bisect_left(raw.dates, ex_date)
        start = bisect_left(raw.dates, actions[j - 1][0]) if j else 0
        for values in (adjusted.closes, adjusted.highs, adjusted.lows, adjusted.previous):
            values[start:end] = [v * factor if v is not None else None for v in values[start:end]]
        adjusted.volumes[start:end] = [
            round(v / factor) if v is not None else None for v in raw.volumes[start:end]
        ]
    return adjusted


def _matches(value, condition: Condition) -> bool:
    if value is None:
        return False
    if condition.op == "is_true":
        return value is True
    if condition.op == "gt":
        return value > condition.value
    if condition.op == "lt":
        return value < condition.value
    return condition.value <= value <= condition.value_to


def _select(
    symbol: str,
    raw: MetricHistory,
    actions: Actions,
    calendar: list[date],
    swaps: list[Swap],
    conditions: list[Condition],
) -> None:
    traded = [
        turnover if turnover is not None else close * (volume or 0)
        for turnover, close, volume in zip(raw.turnovers, raw.closes, raw.volumes, strict=True)
    ]
    ex_dates = [d for d, _ in actions]
    basis, history = 0, raw
    for swap in swaps:
        signal, trade = calendar[swap.day - 1], calendar[swap.day]
        end = bisect_right(raw.dates, signal)
        if end < TURNOVER_WINDOW or raw.dates[end - 1] != signal:
            continue
        t = bisect_left(raw.dates, trade, end)
        if t == len(raw.dates) or raw.dates[t] != trade:
            continue
        if sum(traded[end - TURNOVER_WINDOW : end]) < TURNOVER_WINDOW * MIN_TURNOVER:
            continue
        swap.testable.append(symbol)
        known = bisect_right(ex_dates, signal)
        if known != basis:
            basis, history = known, _adjusted(raw, actions[:known])
        if all(_matches(history.value(c.field, end - 1), c) for c in conditions):
            swap.matches.append(symbol)


def _daily_prices(raw: MetricHistory, actions: Actions, calendar: list[date]) -> array:
    # On this basis price(d)/price(T) includes actions through the last actual close.
    closes = raw.closes.copy()
    factor = 1.0
    for j, (ex_date, ratio) in enumerate(actions):
        factor *= ratio
        start = bisect_left(raw.dates, ex_date)
        end = bisect_left(raw.dates, actions[j + 1][0]) if j + 1 < len(actions) else len(closes)
        closes[start:end] = [c / factor for c in closes[start:end]]
    if raw.dates == calendar:
        return array("d", closes)
    end_positions = (bisect_right(raw.dates, d) for d in calendar)
    return array("d", (closes[end - 1] if end else 0.0 for end in end_positions))


def _portfolio(
    prices: dict[str, array], swaps: list[Swap], selections: list[list[str]], days: int
) -> tuple[list[float], list[float]]:
    series, pre_values = [], []
    units, cash = {}, 100.0
    for j, (swap, symbols) in enumerate(zip(swaps, selections, strict=True)):
        day = swap.day
        old = {s: n * prices[s][day] for s, n in units.items()}
        pre = cash + sum(old.values())
        pre_values.append(pre)
        target = pre / len(symbols) if symbols else 0
        changes = sum(abs(target - old.get(s, 0)) for s in symbols)
        sales = sum(old[s] for s in old.keys() - symbols)
        traded = changes + sales
        post = pre - COST * traded
        cash = 0 if symbols else post
        units = {s: (post / len(symbols)) / prices[s][day] for s in symbols}
        series.append(post if j else 100.0)
        stop = swaps[j + 1].day if j + 1 < len(swaps) else days
        # Accumulate each holding's intervening daily values while its prices are in cache.
        daily = [cash] * (stop - day - 1)
        for symbol, amount in units.items():
            for i, price in enumerate(prices[symbol][day + 1 : stop]):
                daily[i] += amount * price
        series.extend(daily)
    return series, [b / a - 1 for a, b in pairwise(pre_values)]


def _summary(values: list[float]) -> dict[str, float]:
    peak = values[0]
    worst = 0.0
    for value in values:
        peak = max(peak, value)
        worst = max(worst, (peak - value) / peak * 100)
    return {"total_gain_pct": values[-1] - 100, "worst_fall_pct": worst}


def run_backtest(con: duckdb.DuckDBPyConnection, body: object) -> dict:
    definition = parse_screen(body)
    con.execute("BEGIN TRANSACTION READ ONLY")
    try:
        if definition.universe != "all":
            name = INDEX_NAME_BY_ID[definition.universe]
            if not con.execute(
                "SELECT 1 FROM index_members WHERE index_name = ? LIMIT 1", [name]
            ).fetchone():
                raise BacktestError(
                    "no_members", f"Load the member list for {name} to test this universe."
                )
        index = con.execute(
            "SELECT date, close FROM daily_bars WHERE symbol = 'Nifty 50'"
            " AND close IS NOT NULL ORDER BY date"
        ).fetchall()
        if not index:
            raise BacktestError(
                "no_index_history", "Download Nifty 50 history to test this screen."
            )
        calendar = [d for d, _ in index]
        swaps = _schedule(calendar, definition.conditions)
        actions = defaultdict(list)
        for symbol, d, f in con.execute(
            "SELECT symbol, date, factor FROM adjustment_factors WHERE date <= ? ORDER BY date",
            [calendar[-1]],
        ).fetchall():
            actions[symbol].append((d, f))
        unchecked = _unchecked_funds(con, definition.universe)
        prices = {}
        for symbol, rows in _stock_rows(con, definition.universe, calendar[-1]):
            raw = _history(rows, actions[symbol])
            if raw is not None:
                _select(symbol, raw, actions[symbol], calendar, swaps, definition.conditions)
                prices[symbol] = _daily_prices(raw, actions[symbol], calendar)
    finally:
        con.execute("ROLLBACK")

    start = swaps[0].day
    screen, screen_returns = _portfolio(prices, swaps, [s.matches for s in swaps], len(calendar))
    average, average_returns = _portfolio(prices, swaps, [s.testable for s in swaps], len(calendar))
    series = {
        "screen": screen,
        "average": average,
        "nifty50": [100 * (c / index[start][1]) for _, c in index[start:]],
    }
    return {
        "start": calendar[start],
        "end": calendar[-1],
        "dates": calendar[start:],
        "etf_unchecked": unchecked,
        "series": series,
        "summary": {
            **{name: _summary(values) for name, values in series.items()},
            "months_beat_average": sum(
                s > a for s, a in zip(screen_returns, average_returns, strict=True)
            ),
            "months_total": len(screen_returns),
            "median_held": median(len(s.matches) for s in swaps[:-1]),
        },
        "periods": [
            {
                "signal_date": calendar[s.day - 1],
                "trade_date": calendar[s.day],
                "end_date": calendar[swaps[j + 1].day] if j + 1 < len(swaps) else calendar[-1],
                "complete": j + 1 < len(swaps),
                "symbols": s.matches,
                "count": len(s.matches),
            }
            for j, s in enumerate(swaps)
        ],
    }
