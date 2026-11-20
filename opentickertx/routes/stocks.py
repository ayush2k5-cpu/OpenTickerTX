from typing import Literal

from fastapi import APIRouter, HTTPException

from opentickertx.routes.deps import Con
from opentickertx.store import read_bars

router = APIRouter(prefix="/api")

Range = Literal["1W", "1M", "6M", "1Y", "5Y"]
LOOKBACK = {"1W": "1 week", "1M": "1 month", "6M": "6 months", "1Y": "1 year", "5Y": None}


@router.get("/search")
def search(con: Con, q: str = "") -> list[dict]:
    term = q.strip().upper()
    if not term:
        return []

    with con.cursor() as cursor:
        rows = cursor.execute(
            """
            SELECT symbol, name FROM instruments
            WHERE starts_with(upper(symbol), $term) OR contains(upper(name), $term)
            ORDER BY starts_with(upper(symbol), $term) DESC, symbol
            LIMIT 20
            """,
            {"term": term},
        ).fetchall()
    return [{"symbol": symbol, "name": name} for symbol, name in rows]


@router.get("/stocks/{symbol}/bars")
def stock_bars(con: Con, symbol: str, range: Range = "1Y") -> dict:
    with con.cursor() as cursor:
        instrument = cursor.execute(
            "SELECT symbol, name FROM instruments WHERE symbol = ?", [symbol.upper()]
        ).fetchone()
        if instrument is None:
            raise HTTPException(status_code=404, detail="Symbol not found")

        symbol, name = instrument
        start, end = cursor.execute(
            "SELECT CAST(max(date) - CAST(? AS INTERVAL) AS DATE), max(date)"
            " FROM daily_bars WHERE symbol = ?",
            [LOOKBACK[range], symbol],
        ).fetchone()
        bars = read_bars(cursor, symbol, start, end) if end else []
        actions = cursor.execute(
            """
            SELECT ex_date, kind, purpose FROM corporate_actions
            WHERE symbol = ? ORDER BY ex_date DESC, kind, purpose LIMIT 10
            """,
            [symbol],
        ).fetchall()

    return {
        "symbol": symbol,
        "name": name,
        "bars": bars,
        "corporate_actions": [
            {"ex_date": ex_date, "kind": kind, "purpose": purpose}
            for ex_date, kind, purpose in actions
        ],
    }
