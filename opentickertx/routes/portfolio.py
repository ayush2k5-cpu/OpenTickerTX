from datetime import date
from itertools import groupby
from operator import itemgetter
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, StringConstraints

from opentickertx.fund_navs import fund_rows, nav_lock
from opentickertx.metrics import pct_change
from opentickertx.portfolio_insights import build_insights
from opentickertx.routes.deps import Con, ZerodhaDep
from opentickertx.zerodha import LIVE_ACCOUNT, LiveShare

router = APIRouter(prefix="/api/portfolio")
write_lock = Lock()

_ADJUSTMENT_FACTOR = """
    SELECT product(c.adjustment_factor)
    FROM corporate_actions c
    WHERE c.symbol = h.symbol AND c.kind IN ('split', 'bonus')
      AND c.ex_date > h.entered_on AND c.ex_date <= ?
"""


class HoldingAmounts(BaseModel):
    quantity: float = Field(gt=0, allow_inf_nan=False)
    average_price: float = Field(gt=0, allow_inf_nan=False)


class HoldingCreate(HoldingAmounts):
    account: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    symbol: str


def live_share_rows(con, shares: list[LiveShare], today: date) -> list[tuple]:
    """Kite's shares as holdings rows: stored stocks matched by ISIN, priced with stored closes."""
    stored = {}
    if shares:
        found = con.execute(
            """
            SELECT i.isin, i.symbol, i.name, m.last_close, m.day_change_pct, s.overall
            FROM instruments i
            LEFT JOIN metrics_latest m USING (symbol)
            LEFT JOIN scores_latest s USING (symbol)
            WHERE i.isin IN (SELECT unnest(?)) AND NOT coalesce(i.is_index, FALSE)
            ORDER BY i.symbol DESC
            """,
            [[share.isin for share in shares]],
        ).fetchall()
        stored = {row[0]: row[1:] for row in found}
    rows = []
    for share in shares:
        if share.isin in stored:
            symbol, name, price, change_pct, score = stored[share.isin]
        else:
            symbol, name, price, change_pct, score = (
                share.symbol,
                share.symbol,
                share.last_price,
                share.day_change_pct,
                None,
            )
        rows.append(
            (symbol, name, price, change_pct, score)
            + (None, LIVE_ACCOUNT, share.quantity, share.average_price, "live", today, None)
        )
    return rows


@router.get("")
def get_portfolio(con: Con, zerodha: ZerodhaDep) -> dict:
    today = date.today()
    zerodha_state, live = zerodha.live()
    # Live holdings replace the saved Zerodha account on screen only; saved rows stay as they are.
    holdings = con.execute(
        f"""
        SELECT h.symbol, i.name, m.last_close, m.day_change_pct, s.overall,
            h.id, h.account, h.quantity, h.average_price, h.source, h.entered_on,
            ({_ADJUSTMENT_FACTOR}) AS factor
        FROM holdings h
        LEFT JOIN instruments i USING (symbol)
        LEFT JOIN metrics_latest m USING (symbol)
        LEFT JOIN scores_latest s USING (symbol)
        {"WHERE lower(h.account) <> 'zerodha'" if live is not None else ""}
        """,
        [today],
    ).fetchall()
    if live is not None:
        holdings += live_share_rows(con, live.shares, today)
    holdings.sort(key=itemgetter(0, 6))

    accounts = set()
    rows = []
    invested_total = value_total = previous_total = 0.0
    unpriced = 0
    day_change_known = True

    for (symbol, name, price, change_pct, score), group in groupby(
        holdings, key=itemgetter(0, 1, 2, 3, 4)
    ):
        lines = []
        quantity = invested = 0.0
        for holding in group:
            line_id, account, qty, avg, source, entered, factor = holding[5:]
            quantity += qty
            invested += qty * avg
            if source != "live":
                accounts.add(account)
            adjustment = None
            if factor is not None:
                adjustment = {
                    "factor": factor,
                    "new_quantity": qty / factor,
                    "new_average_price": avg * factor,
                }
            lines.append(
                {
                    "id": line_id,
                    "account": account,
                    "quantity": qty,
                    "average_price": avg,
                    "source": source,
                    "entered_on": entered,
                    "adjustment": adjustment,
                }
                | ({"live": True} if source == "live" else {})
            )

        value = gain = gain_pct = day_change = None
        if price is None:
            unpriced += 1
        else:
            value = price * quantity
            gain = value - invested
            gain_pct = pct_change(value, invested)
            invested_total += invested
            value_total += value
            if change_pct is not None and change_pct > -100:
                previous_value = value / (1 + change_pct / 100)
                day_change = value - previous_value
                previous_total += previous_value
            else:
                day_change_known = False

        rows.append(
            {
                "symbol": symbol,
                "name": name,
                "quantity": quantity,
                "average_price": invested / quantity,
                "invested": invested,
                "price": price,
                "value": value,
                "gain": gain,
                "gain_pct": gain_pct,
                "day_change": day_change,
                "score": score,
                "lines": lines,
            }
        )

    funds = []
    funds_without_day_change = 0
    for fund, previous_value in fund_rows(con, today, live.funds if live is not None else None):
        accounts.update(line["account"] for line in fund["lines"] if "live" not in line)
        if fund["value"] is None:
            unpriced += 1
        else:
            invested_total += fund["invested"]
            value_total += fund["value"]
            # A fund with one NAV seen counts as no change today.
            previous_total += fund["value"] if previous_value is None else previous_value
            funds_without_day_change += previous_value is None
        funds.append(fund)

    for row in [*rows, *funds]:
        value = row["value"]
        row["share_pct"] = 100 * value / value_total if value is not None and value_total else None
    for items in (rows, funds):
        items.sort(key=lambda row: (row["value"] is None, -(row["value"] or 0)))

    return {
        "totals": {
            "invested": invested_total,
            "value": value_total,
            "gain": value_total - invested_total,
            "gain_pct": pct_change(value_total, invested_total),
            "day_change": value_total - previous_total if day_change_known else None,
            "day_change_pct": pct_change(value_total, previous_total) if day_change_known else None,
            "unpriced": unpriced,
            "funds_without_day_change": funds_without_day_change,
        },
        "accounts": sorted(accounts),
        "rows": rows,
        "funds": funds,
        "insights": build_insights(con, rows, funds, value_total),
        "zerodha": zerodha_state,
    }


@router.post("/holdings", status_code=201)
def add_holding(con: Con, item: HoldingCreate) -> Response:
    symbol = item.symbol.strip().upper()
    with write_lock:
        if (
            con.execute(
                "SELECT 1 FROM instruments WHERE symbol = ? AND NOT coalesce(is_index, FALSE)",
                [symbol],
            ).fetchone()
            is None
        ):
            raise HTTPException(status_code=404, detail="Symbol not found")
        added = con.execute(
            """
            INSERT INTO holdings (account, symbol, quantity, average_price, source, entered_on)
            VALUES (?, ?, ?, ?, 'manual', ?)
            ON CONFLICT (account, symbol) DO NOTHING
            RETURNING id
            """,
            [item.account, symbol, item.quantity, item.average_price, date.today()],
        ).fetchone()
        if added is None:
            raise HTTPException(status_code=409, detail="Account already holds this symbol")
    return Response(status_code=201)


@router.put("/holdings/{holding_id}", status_code=204)
def edit_holding(con: Con, holding_id: int, item: HoldingAmounts) -> Response:
    with write_lock:
        updated = con.execute(
            """
            UPDATE holdings SET quantity = ?, average_price = ?, entered_on = ?
            WHERE id = ? RETURNING id
            """,
            [item.quantity, item.average_price, date.today(), holding_id],
        ).fetchone()
        if updated is None:
            raise HTTPException(status_code=404, detail="Holding not found")
    return Response(status_code=204)


@router.post("/holdings/{holding_id}/apply-adjustment", status_code=204)
def apply_adjustment(con: Con, holding_id: int) -> Response:
    with write_lock:
        today = date.today()
        holding = con.execute(
            f"SELECT ({_ADJUSTMENT_FACTOR}) FROM holdings h WHERE h.id = ?",
            [today, holding_id],
        ).fetchone()
        if holding is None:
            raise HTTPException(status_code=404, detail="Holding not found")
        (factor,) = holding
        if factor is None:
            raise HTTPException(status_code=409, detail="No adjustment to apply")
        con.execute(
            """
            UPDATE holdings
            SET quantity = quantity / ?, average_price = average_price * ?, entered_on = ?
            WHERE id = ?
            """,
            [factor, factor, today, holding_id],
        )
    return Response(status_code=204)


@router.delete("/holdings/{holding_id}", status_code=204)
def delete_holding(con: Con, holding_id: int) -> Response:
    with write_lock:
        deleted = con.execute("DELETE FROM holdings WHERE id = ? RETURNING id", [holding_id])
        if deleted.fetchone() is None:
            raise HTTPException(status_code=404, detail="Holding not found")
    return Response(status_code=204)


@router.delete("", status_code=204)
def delete_portfolio(con: Con) -> Response:
    with write_lock, nav_lock:
        con.execute("BEGIN")
        try:
            for table in ("holdings", "fund_holdings", "fund_navs"):
                con.execute(f"DELETE FROM {table}")
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
    return Response(status_code=204)
