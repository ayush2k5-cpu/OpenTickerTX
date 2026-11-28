from threading import Lock
from typing import Annotated

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from opentickertx.quotes import DisplayPrice, display_price
from opentickertx.routes.deps import Con, Quotes

router = APIRouter(prefix="/api/watchlist")
write_lock = Lock()
WatchlistSymbol = Annotated[str, Field(max_length=32)]


class WatchlistRow(BaseModel):
    symbol: str
    name: str | None
    last_close: float | None
    day_change_pct: float | None
    position_52w_pct: float | None
    score: float | None = None
    quote: DisplayPrice | None


class WatchlistAdd(BaseModel):
    symbol: WatchlistSymbol


class WatchlistOrder(BaseModel):
    symbols: list[WatchlistSymbol] = Field(max_length=10000)


@router.get("")
def list_watchlist(con: Con, quotes: Quotes, include_quotes: bool = True) -> list[WatchlistRow]:
    rows = con.execute(
        """
        SELECT w.symbol, i.name, m.last_close, m.day_change_pct,
            CASE WHEN m.last_close IS NOT NULL AND m.high_52w > m.low_52w
                THEN greatest(0, least(100,
                    100 * (m.last_close - m.low_52w) / (m.high_52w - m.low_52w)))
            END,
            s.overall
        FROM watchlist w
        LEFT JOIN instruments i USING (symbol)
        LEFT JOIN metrics_latest m USING (symbol)
        LEFT JOIN scores_latest s USING (symbol)
        ORDER BY w.position, w.added_at, w.symbol
        """
    ).fetchall()
    snapshots = quotes.get(con, [row[0] for row in rows]) if include_quotes else {}
    return [
        WatchlistRow(
            symbol=symbol,
            name=name,
            last_close=close,
            day_change_pct=change,
            position_52w_pct=position,
            score=score,
            quote=display_price(con, symbol, snapshots.get(symbol), close, change)
            if include_quotes
            else None,
        )
        for symbol, name, close, change, position, score in rows
    ]


@router.post("", status_code=204)
def add_to_watchlist(con: Con, item: WatchlistAdd) -> Response:
    symbol = item.symbol.strip().upper()
    with write_lock:
        if con.execute("SELECT 1 FROM instruments WHERE symbol = ?", [symbol]).fetchone() is None:
            raise HTTPException(status_code=404, detail="Symbol not found")
        con.execute(
            """
            INSERT INTO watchlist (symbol, position)
            VALUES (?, (SELECT coalesce(max(position) + 1, 0) FROM watchlist))
            ON CONFLICT (symbol) DO NOTHING
            """,
            [symbol],
        )
    return Response(status_code=204)


@router.delete("/{symbol}", status_code=204)
def remove_from_watchlist(con: Con, symbol: str) -> Response:
    with write_lock:
        con.execute("DELETE FROM watchlist WHERE symbol = ?", [symbol.strip().upper()])
    return Response(status_code=204)


@router.put("/order", status_code=204)
def reorder_watchlist(con: Con, order: WatchlistOrder) -> Response:
    symbols = [symbol.strip().upper() for symbol in order.symbols]
    with write_lock:
        current = {row[0] for row in con.execute("SELECT symbol FROM watchlist").fetchall()}
        if len(symbols) != len(current) or set(symbols) != current:
            raise HTTPException(
                status_code=409, detail="Order must include each watched symbol once"
            )
        con.execute(
            """
            UPDATE watchlist SET position = ordering.ordinality - 1
            FROM unnest(?::VARCHAR[]) WITH ORDINALITY AS ordering(symbol, ordinality)
            WHERE watchlist.symbol = ordering.symbol
            """,
            [symbols],
        )
    return Response(status_code=204)
