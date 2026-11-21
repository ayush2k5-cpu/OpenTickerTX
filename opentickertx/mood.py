"""Market Mood Index: five components, each scaled 0 to 100 against its own trailing year.

The maths functions are pure over {date: value} series. Inputs come only from stored data, and a
component that cannot be computed for a day is left out of that day's score.
"""

from datetime import date, timedelta

import duckdb

WINDOW_DAYS = 365
MIN_HISTORY = 20
BREADTH_SMOOTHING = 5
MOMENTUM_DAYS = 125
TURNOVER_DAYS = 20
NIFTY = "Nifty 50"
VIX = "India VIX"

# key: (phrase when the score is above 50, phrase when below)
COMPONENTS = {
    "breadth": ("advancers outpacing decliners", "decliners outpacing advancers"),
    "highs_lows": ("more new 52-week highs than lows", "more new 52-week lows than highs"),
    "vix": ("calm India VIX", "elevated India VIX"),
    "momentum": (
        f"Nifty 50 above its {MOMENTUM_DAYS}-day average",
        f"Nifty 50 below its {MOMENTUM_DAYS}-day average",
    ),
    "turnover": ("heavy market turnover", "light market turnover"),
}
ZONES = [(30, "Ice Cold"), (50, "Chill"), (70, "Heating Up")]
TOP_ZONE = "On Fire"

Series = dict[date, float]


def zone(score: float) -> str:
    return next((label for limit, label in ZONES if score < limit), TOP_ZONE)


def rolling_mean(series: Series, n: int) -> Series:
    """Mean of the last n entries, only once n entries exist."""
    days = sorted(series)
    return {
        day: sum(series[d] for d in days[i - n + 1 : i + 1]) / n
        for i, day in enumerate(days)
        if i >= n - 1
    }


def percentile_scores(raw: Series, invert: bool = False) -> Series:
    """Mid-rank percentile of each day's value among the values of the trailing year."""
    days = sorted(raw)
    scores = {}
    for day in days:
        floor = day - timedelta(days=WINDOW_DAYS)
        window = [raw[d] for d in days if floor < d <= day]
        if len(window) < MIN_HISTORY:
            continue
        below = sum(1 for v in window if v < raw[day])
        level = sum(1 for v in window if v == raw[day])
        score = 100 * (below + level / 2) / len(window)
        scores[day] = 100 - score if invert else score
    return scores


def mood_rows(
    advances_declines: dict[date, tuple[int, int]],
    highs_lows: dict[date, tuple[int, int]],
    turnover: Series,
    vix: Series,
    nifty: Series,
) -> list[dict]:
    """One row per day that has at least one component score, oldest first."""
    breadth = {d: a / (a + n) for d, (a, n) in advances_declines.items() if a + n}
    highs = {d: h / (h + lo) for d, (h, lo) in highs_lows.items() if h + lo}
    average = rolling_mean(nifty, MOMENTUM_DAYS)
    traded = rolling_mean(turnover, TURNOVER_DAYS)
    scores = {
        "breadth": percentile_scores(rolling_mean(breadth, BREADTH_SMOOTHING)),
        "highs_lows": percentile_scores(highs),
        "vix": percentile_scores(vix, invert=True),
        "momentum": percentile_scores({d: nifty[d] / m - 1 for d, m in average.items() if m}),
        "turnover": percentile_scores({d: turnover[d] / m for d, m in traded.items() if m}),
    }
    rows = []
    for day in sorted(set().union(*scores.values())):
        parts = {key: s[day] for key, s in scores.items() if day in s}
        rows.append(
            {
                "date": day,
                "score": sum(parts.values()) / len(parts),
                **{key: parts.get(key) for key in COMPONENTS},
            }
        )
    return rows


def why(score: float, parts: dict[str, float]) -> str:
    """Name the two components furthest from neutral, with the direction each pushed."""
    ranked = sorted(parts, key=lambda k: abs(parts[k] - 50), reverse=True)[:2]
    phrases = [COMPONENTS[k][0 if parts[k] > 50 else 1] for k in ranked]
    return f"{zone(score)} at {score:.0f}. Biggest pushes: {' and '.join(phrases)}."


def load_inputs(con: duckdb.DuckDBPyConnection) -> dict:
    breadth = con.execute(
        """
        SELECT date,
               count(*) FILTER (WHERE close > ref), count(*) FILTER (WHERE close < ref),
               sum(turnover)
        FROM (
            SELECT b.date, b.close, b.turnover,
                   coalesce(nullif(b.prev_close, 0),
                            lag(b.close) OVER (PARTITION BY b.symbol ORDER BY b.date)) AS ref
            FROM daily_bars b JOIN instruments i USING (symbol)
            WHERE NOT i.is_index AND b.close IS NOT NULL
        )
        GROUP BY date ORDER BY date
        """
    ).fetchall()
    # Past days use raw stored highs and lows over a one-year window; stocks need a full year
    # of bars to count. Splits are not adjusted here, only today's counts below are.
    highs_lows = {
        day: (highs, lows)
        for day, highs, lows in con.execute(
            """
            WITH s AS (
                SELECT b.date, b.high, b.low,
                       max(b.high) OVER w AS year_high, min(b.low) OVER w AS year_low,
                       min(b.date) OVER (PARTITION BY b.symbol) AS first_date
                FROM daily_bars b JOIN instruments i USING (symbol)
                WHERE NOT i.is_index AND b.close IS NOT NULL
                WINDOW w AS (PARTITION BY b.symbol ORDER BY b.date
                             RANGE BETWEEN INTERVAL 1 YEAR PRECEDING AND CURRENT ROW)
            )
            SELECT date, count(*) FILTER (WHERE high >= year_high),
                   count(*) FILTER (WHERE low <= year_low)
            FROM s WHERE first_date <= date - 360
            GROUP BY date
            """
        ).fetchall()
    }
    if breadth:
        today = breadth[-1][0]
        highs, lows, eligible = con.execute(
            """
            WITH factors AS (
                SELECT symbol, product(factor) AS factor FROM adjustment_factors
                WHERE date > $day GROUP BY symbol
            )
            SELECT count(*) FILTER (WHERE b.high * coalesce(f.factor, 1) >= m.high_52w),
                   count(*) FILTER (WHERE b.low * coalesce(f.factor, 1) <= m.low_52w), count(*)
            FROM daily_bars b JOIN instruments i USING (symbol)
            JOIN metrics_latest m ON m.symbol = b.symbol AND m.as_of = b.date
            LEFT JOIN factors f ON f.symbol = b.symbol
            WHERE b.date = $day AND i.active AND NOT i.is_index
              AND m.high_52w IS NOT NULL AND m.low_52w IS NOT NULL
            """,
            {"day": today},
        ).fetchone()
        if eligible:
            highs_lows[today] = (highs, lows)

    def closes(name: str) -> Series:
        rows = con.execute(
            "SELECT date, close FROM daily_bars WHERE symbol = ? AND close IS NOT NULL", [name]
        ).fetchall()
        return dict(rows)

    return {
        "advances_declines": {d: (a, n) for d, a, n, _ in breadth},
        "highs_lows": highs_lows,
        "turnover": {d: t for d, _, _, t in breadth if t},
        "vix": closes(VIX),
        "nifty": closes(NIFTY),
    }


def write_mood(cur: duckdb.DuckDBPyConnection) -> None:
    """Rebuild market_mood over all stored history: backfill and daily update are one path."""
    rows = mood_rows(**load_inputs(cur))
    cur.execute("BEGIN")
    try:
        cur.execute("DELETE FROM market_mood")
        if rows:
            cur.executemany(
                "INSERT INTO market_mood VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(r["date"], r["score"], *(r[key] for key in COMPONENTS)) for r in rows],
            )
        cur.execute("COMMIT")
    except Exception:
        cur.execute("ROLLBACK")
        raise


def mood_block(con: duckdb.DuckDBPyConnection, as_of: date | None) -> dict | None:
    """Latest stored mood on or before as_of, with its history, or None when none is stored."""
    rows = con.execute(
        "SELECT date, score, breadth_score, highs_lows_score, vix_score, momentum_score,"
        " turnover_score FROM market_mood WHERE score IS NOT NULL AND date <= ? ORDER BY date",
        [as_of],
    ).fetchall()
    if not rows:
        return None
    day, score, *values = rows[-1]
    parts = {k: v for k, v in zip(COMPONENTS, values, strict=True) if v is not None}
    return {
        "date": day,
        "score": score,
        "zone": zone(score),
        "components": parts,
        "missing": [k for k in COMPONENTS if k not in parts],
        "why": why(score, parts),
        "history": [{"date": d, "score": s} for d, s, *_ in rows],
    }
