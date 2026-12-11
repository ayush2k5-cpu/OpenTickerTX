from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import StringConstraints

from opentickertx.amfi import Amfi, AmfiError, Scheme
from opentickertx.fund_navs import nav_lock, prune_navs, store_navs
from opentickertx.routes.deps import Con
from opentickertx.routes.portfolio import HoldingAmounts, write_lock

router = APIRouter(prefix="/api/portfolio/funds")
SEARCH_LIMIT = 20
MIN_QUERY = 3


def get_amfi(request: Request) -> Amfi:
    return request.app.state.amfi


AmfiList = Annotated[Amfi, Depends(get_amfi)]


def read_schemes(amfi: Amfi) -> dict[str, Scheme]:
    try:
        return amfi.schemes()
    except AmfiError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


class FundCreate(HoldingAmounts):
    account: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    isin: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, max_length=32)]


@router.get("/search")
def search_funds(amfi: AmfiList, q: str = "") -> list[dict]:
    words = q.casefold().split()
    if len("".join(words)) < MIN_QUERY:
        raise HTTPException(status_code=422, detail="Type at least 3 characters")
    found = [
        scheme
        for scheme in read_schemes(amfi).values()
        if all(word in scheme.name.casefold() for word in words)
    ]
    found.sort(key=lambda scheme: (scheme.name.casefold(), scheme.isin))
    return [
        {"isin": s.isin, "name": s.name, "nav": s.nav, "nav_date": s.nav_date}
        for s in found[:SEARCH_LIMIT]
    ]


@router.post("", status_code=201)
def add_fund(con: Con, amfi: AmfiList, item: FundCreate) -> Response:
    schemes = read_schemes(amfi)
    if item.isin not in schemes:
        raise HTTPException(status_code=404, detail="Fund not found")
    with write_lock, nav_lock:
        con.execute("BEGIN")
        try:
            added = con.execute(
                """
                INSERT INTO fund_holdings
                    (account, isin, quantity, average_price, source, entered_on)
                VALUES (?, ?, ?, ?, 'manual', ?)
                ON CONFLICT (account, isin) DO NOTHING
                RETURNING id
                """,
                [item.account, item.isin, item.quantity, item.average_price, date.today()],
            ).fetchone()
            if added is not None:
                store_navs(con, schemes, [item.isin])
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        if added is None:
            raise HTTPException(status_code=409, detail="Account already holds this fund")
    return Response(status_code=201)


@router.put("/{holding_id}", status_code=204)
def edit_fund(con: Con, holding_id: int, item: HoldingAmounts) -> Response:
    with write_lock:
        updated = con.execute(
            """
            UPDATE fund_holdings SET quantity = ?, average_price = ?, entered_on = ?
            WHERE id = ? RETURNING id
            """,
            [item.quantity, item.average_price, date.today(), holding_id],
        ).fetchone()
        if updated is None:
            raise HTTPException(status_code=404, detail="Fund holding not found")
    return Response(status_code=204)


@router.delete("/{holding_id}", status_code=204)
def delete_fund(con: Con, holding_id: int) -> Response:
    with write_lock, nav_lock:
        deleted = con.execute("DELETE FROM fund_holdings WHERE id = ? RETURNING id", [holding_id])
        if deleted.fetchone() is None:
            raise HTTPException(status_code=404, detail="Fund holding not found")
        prune_navs(con)
    return Response(status_code=204)
