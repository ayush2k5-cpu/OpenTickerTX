from fastapi import APIRouter, HTTPException

from opentickertx.routes.deps import Con

router = APIRouter(prefix="/api")
PERIOD_LIMIT = 8
LINES = (
    "revenue",
    "gross_profit",
    "operating_income",
    "ebit",
    "net_income",
    "eps",
    "total_assets",
    "total_debt",
    "current_assets",
    "current_liabilities",
    "equity",
    "shares",
    "operating_cash_flow",
)
KINDS = {"yearly": "annual", "quarterly": "quarterly"}


@router.get("/stocks/{symbol}/statements")
def stock_statements(con: Con, symbol: str) -> dict:
    symbol = symbol.upper()
    if con.execute("SELECT 1 FROM instruments WHERE symbol = ?", [symbol]).fetchone() is None:
        raise HTTPException(status_code=404, detail="Symbol not found")
    out: dict = {"financial_currency": None}
    columns = ", ".join(LINES)
    for key, period_type in KINDS.items():
        rows = con.execute(
            f"""
            SELECT period_end, financial_currency, {columns}
            FROM fundamental_periods
            WHERE symbol = ? AND period_type = ?
            ORDER BY period_end DESC LIMIT ?
            """,
            [symbol, period_type, PERIOD_LIMIT],
        ).fetchall()
        # Oldest first, like the forecast series.
        out[key] = [
            {"period_end": row[0].isoformat(), **dict(zip(LINES, row[2:], strict=True))}
            for row in reversed(rows)
        ]
        if rows and out["financial_currency"] is None:
            out["financial_currency"] = rows[0][1]
    return out
