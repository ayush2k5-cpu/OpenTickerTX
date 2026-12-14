from math import isfinite
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query

from opentickertx.metrics import months_back
from opentickertx.mood import NIFTY
from opentickertx.routes.deps import Con
from opentickertx.routes.stocks import stock_peers
from opentickertx.store import read_bars

router = APIRouter(prefix="/api")

Range = Literal["3M", "6M", "1Y", "3Y", "ALL"]
MONTHS = {"3M": 3, "6M": 6, "1Y": 12, "3Y": 36}
MAX_PEERS = 3


@router.get("/stocks/{symbol}/comparison")
def stock_comparison(
    con: Con,
    symbol: str,
    range: Range = "1Y",
    peers: Annotated[list[str] | None, Query(max_length=MAX_PEERS)] = None,
) -> dict:
    symbol = symbol.upper()
    with con.cursor() as cursor:
        if not cursor.execute(
            "SELECT 1 FROM instruments WHERE symbol = ? AND NOT is_index", [symbol]
        ).fetchone():
            raise HTTPException(status_code=404, detail="Symbol not found")

        if peers is None:
            listed = stock_peers(con, symbol)["peers"]
            peers = [peer["symbol"] for peer in listed if peer["symbol"] != symbol][:MAX_PEERS]
        else:
            peers = list(dict.fromkeys(peer.strip().upper() for peer in peers))
            peers = [peer for peer in peers if peer != symbol]
            known = cursor.execute(
                "SELECT count(*) FROM instruments"
                " WHERE symbol IN (SELECT unnest(?)) AND NOT is_index",
                [peers],
            ).fetchone()[0]
            if known != len(peers):
                raise HTTPException(status_code=404, detail="Peer symbol not found")

        symbols = [symbol, NIFTY, *peers]
        end = cursor.execute(
            "SELECT max(date) FROM daily_bars WHERE symbol = ?", [symbol]
        ).fetchone()[0]
        dates = []
        closes = {ticker: {} for ticker in symbols}
        if end is not None:
            start = months_back(end, MONTHS[range]) if range != "ALL" else None
            closes = {
                ticker: {
                    bar["date"]: price
                    for bar in read_bars(cursor, ticker, start, end)
                    if (price := bar["close"]) is not None and price > 0 and isfinite(price)
                }
                for ticker in symbols
            }
            if closes[symbol]:
                available = [set(prices) for prices in closes.values() if prices]
                shared = set.intersection(*available)
                if shared:
                    baseline = min(shared)
                    dates = sorted(day for day in set.union(*available) if day >= baseline)

    return {
        "dates": dates,
        "series": [
            {
                "symbol": ticker,
                "values": [
                    100 * (prices[day] / prices[dates[0]]) if day in prices else None
                    for day in dates
                ],
            }
            for ticker, prices in closes.items()
        ],
    }
