import json
from statistics import mean
from typing import Literal

import duckdb
from fastapi import APIRouter, HTTPException

from opentickertx.forecasts import trend_forecast
from opentickertx.fundamentals import coverage
from opentickertx.portfolio_insights import YAHOO_TO_NIFTY
from opentickertx.quotes import display_price
from opentickertx.routes.deps import Con, Quotes
from opentickertx.scores import CHECKS, PILLARS, peer_groups
from opentickertx.signals import signals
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
            WHERE NOT is_index
              AND (starts_with(upper(symbol), $term) OR contains(upper(name), $term))
            ORDER BY starts_with(upper(symbol), $term) DESC, symbol
            LIMIT 20
            """,
            {"term": term},
        ).fetchall()
    return [{"symbol": symbol, "name": name} for symbol, name in rows]


RETURN_FIELDS = {
    "1W": "return_1w",
    "1M": "return_1m",
    "3M": "return_3m",
    "6M": "return_6m",
    "1Y": "return_1y",
}
STAT_FIELDS = [
    "last_close",
    "day_change_pct",
    "high_52w",
    "low_52w",
    "dist_high_52w_pct",
    "dist_low_52w_pct",
    "sma_20",
    "sma_50",
    "sma_200",
    "price_vs_sma_20_pct",
    "price_vs_sma_50_pct",
    "price_vs_sma_200_pct",
    "ema_20",
    "rsi_14",
    "macd",
    "macd_signal",
    "avg_volume_20d",
    "volume_spike_ratio",
    "volatility_20d",
    "atr_14",
    "turnover",
]


def _corporate_actions(
    cursor: duckdb.DuckDBPyConnection, symbol: str, limit: int | None = None
) -> list[dict]:
    rows = cursor.execute(
        """
        SELECT ex_date, kind, purpose FROM corporate_actions
        WHERE symbol = ? ORDER BY ex_date DESC, kind, purpose LIMIT ?
        """,
        [symbol, limit],
    ).fetchall()
    return [
        {"ex_date": d.isoformat(), "kind": kind, "purpose": purpose} for d, kind, purpose in rows
    ]


def _fundamentals(cursor, symbol: str) -> dict | None:
    """Stored fundamentals as fractions and plain numbers, or None when the stock has none."""
    cursor.execute("SELECT * FROM fundamentals_latest WHERE symbol = ?", [symbol])
    row = cursor.fetchone()
    if row is None:
        return None
    data = dict(zip([c[0] for c in cursor.description], row, strict=True))
    data.pop("symbol")
    for key in ("fetched_at", "latest_period"):
        if data[key] is not None:
            data[key] = data[key].isoformat()
    return data


def _sector(nifty: str | None, yahoo: str | None) -> str | None:
    return (nifty or "").strip() or YAHOO_TO_NIFTY.get((yahoo or "").strip().casefold())


def _sector_averages(cursor, sector: str) -> dict:
    rows = cursor.execute(
        """
        SELECT i.sector, f.yf_sector, f.pe, f.pb, f.dividend_yield
        FROM fundamentals_latest f
        JOIN instruments i USING (symbol)
        WHERE f.symbol IN (SELECT unnest(?)) AND NOT i.is_index
        """,
        [coverage(cursor)],
    ).fetchall()
    peers = [values for nifty, yahoo, *values in rows if _sector(nifty, yahoo) == sector]
    averages = {}
    for index, key in enumerate(("pe", "pb", "dividend_yield")):
        values = [peer[index] for peer in peers if peer[index] is not None]
        if len(values) >= 3:
            averages[key] = {"average": mean(values), "count": len(values)}
    return averages


def _scorecard(cursor, symbol: str) -> tuple[dict | None, dict | None]:
    """Scorecard and Piotroski red flags from scores_latest; (None, None) without a score row."""
    cursor.execute("SELECT * FROM scores_latest WHERE symbol = ?", [symbol])
    row = cursor.fetchone()
    if row is None:
        return None, None
    data = dict(zip([c[0] for c in cursor.description], row, strict=True))
    try:
        details = json.loads(data["details"])
        pillars = []
        for pillar in PILLARS:
            entry = {"id": pillar, "score": data[pillar]}
            if pillar == "entry_point":
                entry_point = details["entry_point"]
                entry["inputs"] = [
                    {"id": key, "value": entry_point["values"][key], "subscore": sub}
                    for key, sub in entry_point["subscores"].items()
                ]
            elif pillar != "red_flags":
                entry["inputs"] = details["pillars"][pillar]
            pillars.append(entry)
        checks = {key: details["checks"][key] for key in CHECKS}
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
        return None, None
    scorecard = {
        "overall": data["overall"],
        "peer": {
            "level": data["peer_level"],
            "name": data["peer_group"],
            "count": data["peer_count"],
        },
        "pillars": pillars,
    }
    red_flags = {
        "healthy": data["piotroski_healthy"],
        "checked": data["piotroski_checked"],
        "total": len(CHECKS),
        "score": data["red_flags"],
        "checks": [
            {
                "id": key,
                "status": "not_checked"
                if checks[key] is None
                else ("pass" if checks[key] else "fail"),
            }
            for key in CHECKS
        ],
    }
    return scorecard, red_flags


@router.get("/stocks/{symbol}")
def stock_detail(con: Con, quotes: Quotes, symbol: str) -> dict:
    with con.cursor() as cursor:
        instrument = cursor.execute(
            "SELECT symbol, name, sector FROM instruments WHERE symbol = ?", [symbol.upper()]
        ).fetchone()
        if instrument is None:
            raise HTTPException(status_code=404, detail="Symbol not found")
        symbol, name, sector = instrument

        cursor.execute("SELECT * FROM metrics_latest WHERE symbol = ?", [symbol])
        row = cursor.fetchone()
        metrics = dict(zip([c[0] for c in cursor.description], row, strict=True)) if row else {}
        actions = _corporate_actions(cursor, symbol)
        fundamentals = _fundamentals(cursor, symbol)
        sector = _sector(sector, fundamentals["yf_sector"] if fundamentals else None)
        if fundamentals is not None:
            fundamentals["sector_averages"] = _sector_averages(cursor, sector) if sector else {}
        scorecard, red_flags = _scorecard(cursor, symbol)
        annual = cursor.execute(
            """
            SELECT period_end, financial_currency, revenue, eps
            FROM fundamental_periods
            WHERE symbol = ? AND period_type = 'annual'
            ORDER BY period_end
            """,
            [symbol],
        ).fetchall()

    forecast = trend_forecast(annual)
    as_of = metrics.get("as_of")
    quote = quotes.get(con, [symbol]).get(symbol)
    return {
        "symbol": symbol,
        "name": name,
        "sector": sector,
        "as_of": as_of.isoformat() if as_of else None,
        "quote": display_price(
            con, symbol, quote, metrics.get("last_close"), metrics.get("day_change_pct")
        ),
        "stats": {f: metrics.get(f) for f in STAT_FIELDS},
        "returns": {label: metrics.get(f) for label, f in RETURN_FIELDS.items()},
        "signals": signals(metrics),
        "corporate_actions": actions,
        "fundamentals": fundamentals,
        "scorecard": scorecard,
        "red_flags": red_flags,
        "forecast": forecast,
    }


@router.get("/stocks/{symbol}/peers")
def stock_peers(con: Con, symbol: str) -> dict:
    symbol = symbol.upper()
    with con.cursor() as cursor:
        instrument = cursor.execute(
            """
            SELECT f.symbol FROM instruments i
            LEFT JOIN fundamentals_latest f USING (symbol)
            WHERE i.symbol = ?
            """,
            [symbol],
        ).fetchone()
        if instrument is None:
            raise HTTPException(status_code=404, detail="Symbol not found")
        if instrument[0] is None:
            return {"peers": [], "reason": "No fundamentals for this stock."}

        cursor.execute(
            """
            SELECT f.symbol, i.name, m.last_close AS price, f.market_cap, f.pe,
                   f.revenue_growth_1y, f.roe, f.debt_to_equity, s.overall AS score,
                   i.sector AS industry, f.yf_sector
            FROM fundamentals_latest f
            LEFT JOIN instruments i USING (symbol)
            LEFT JOIN metrics_latest m USING (symbol)
            LEFT JOIN scores_latest s USING (symbol)
            """
        )
        columns = [c[0] for c in cursor.description]
        covered = {row[0]: dict(zip(columns, row, strict=True)) for row in cursor.fetchall()}

    _, _, members = peer_groups(covered)[symbol]
    stock = covered[symbol]
    market_cap = stock["market_cap"]

    def by_distance(member: str) -> tuple[float, str]:
        cap = covered[member]["market_cap"]
        distance = (
            abs(cap - market_cap) if cap is not None and market_cap is not None else float("inf")
        )
        return distance, member

    closest = sorted((member for member in members if member != symbol), key=by_distance)[:10]
    return {
        "peers": [
            {key: covered[member][key] for key in columns[:-2]} for member in [symbol, *closest]
        ],
        "reason": None,
    }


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
        actions = _corporate_actions(cursor, symbol, limit=10)

    return {
        "symbol": symbol,
        "name": name,
        "bars": bars,
        "corporate_actions": actions,
    }
