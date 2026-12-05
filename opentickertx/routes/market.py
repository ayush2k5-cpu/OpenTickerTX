from datetime import date

from fastapi import APIRouter

from opentickertx.metrics import pct_change
from opentickertx.mood import mood_block
from opentickertx.refresh import INDEX_NAMES
from opentickertx.routes.deps import Con
from opentickertx.store import latest_share_date

router = APIRouter(prefix="/api/market")


def _indices(con: Con, as_of: date | None) -> list[dict]:
    rows = con.execute(
        """
        SELECT symbol, date, close, prev_close
        FROM daily_bars
        WHERE symbol IN (SELECT unnest(?)) AND date <= ? AND close IS NOT NULL
        QUALIFY row_number() OVER (PARTITION BY symbol ORDER BY date DESC) <= 20
        ORDER BY symbol, date
        """,
        [INDEX_NAMES, as_of],
    ).fetchall()
    history = {}
    for symbol, day, close, prev_close in rows:
        history.setdefault(symbol, []).append((day, close, prev_close))

    cards = []
    for symbol in INDEX_NAMES:
        bars = history.get(symbol)
        if not bars or bars[-1][0] != as_of:
            continue
        _, close, previous = bars[-1]
        if not previous and len(bars) > 1:
            previous = bars[-2][1]
        cards.append(
            {
                "symbol": symbol,
                "last_close": close,
                "day_change_pct": pct_change(close, previous) if previous else None,
                "trend": [bar[1] for bar in bars],
            }
        )
    return cards


@router.get("/overview")
def market_overview(con: Con) -> dict:
    # Keep all blocks on one stored snapshot while a refresh commits new bars and metrics.
    with con:
        con.begin()
        as_of = latest_share_date(con)
        indices = _indices(con, as_of)
        mood = mood_block(con, as_of)
        rows = con.execute(
            """
            WITH factors AS (
                SELECT symbol, product(factor) AS factor FROM adjustment_factors
                WHERE date > $day GROUP BY symbol
            )
            SELECT b.symbol, b.close, m.day_change_pct, b.volume, b.turnover,
                   b.high * coalesce(f.factor, 1) >= m.high_52w,
                   b.low * coalesce(f.factor, 1) <= m.low_52w
            FROM daily_bars b JOIN instruments i USING (symbol)
            LEFT JOIN metrics_latest m ON m.symbol = b.symbol AND m.as_of = b.date
            LEFT JOIN factors f ON f.symbol = b.symbol
            WHERE b.date = $day AND i.active AND NOT i.is_index
            ORDER BY b.symbol
            """,
            {"day": as_of},
        ).fetchall()
        con.commit()

    stocks = []
    highs_lows = {"highs": 0, "lows": 0, "eligible": 0}
    for symbol, close, change, volume, turnover, high, low in rows:
        stocks.append(
            dict(
                symbol=symbol,
                last_close=close,
                day_change_pct=change,
                volume=volume,
                turnover=turnover,
            )
        )
        if high is not None and low is not None:
            highs_lows["eligible"] += 1
            highs_lows["highs"] += high
            highs_lows["lows"] += low

    moves = [s for s in stocks if s["day_change_pct"] is not None]
    gainers = [s for s in moves if s["day_change_pct"] > 0]
    losers = [s for s in moves if s["day_change_pct"] < 0]

    def most_active(field: str) -> list[dict]:
        available = (s for s in stocks if s[field] is not None)
        return sorted(available, key=lambda s: s[field], reverse=True)[:10]

    return {
        "as_of": as_of,
        "indices": indices,
        "gainers": sorted(gainers, key=lambda s: -s["day_change_pct"])[:10],
        "losers": sorted(losers, key=lambda s: s["day_change_pct"])[:10],
        "most_active_by_volume": most_active("volume"),
        "most_active_by_turnover": most_active("turnover"),
        "breadth": {
            "advances": len(gainers),
            "declines": len(losers),
            "unchanged": len(moves) - len(gainers) - len(losers),
        },
        "highs_lows_52w": highs_lows,
        "mood": mood,
    }
