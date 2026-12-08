from collections.abc import Callable
from datetime import date

import duckdb
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from opentickertx.amfi import Amfi, AmfiError
from opentickertx.fund_navs import nav_lock, prune_navs, store_navs
from opentickertx.portfolio_import import (
    MAX_BYTES,
    MAX_ROWS,
    FileLine,
    ImportFileError,
    read_holdings,
)
from opentickertx.routes.deps import Con
from opentickertx.routes.funds import AmfiList, read_schemes
from opentickertx.routes.portfolio import write_lock

router = APIRouter(prefix="/api/portfolio/import")


class Line(BaseModel):
    symbol: str = Field(max_length=32)
    quantity: float = Field(gt=0, allow_inf_nan=False)
    average_price: float = Field(gt=0, allow_inf_nan=False)


class PreviewLine(Line):
    change: str


class FundLine(BaseModel):
    isin: str = Field(max_length=32)
    quantity: float = Field(gt=0, allow_inf_nan=False)
    average_price: float = Field(gt=0, allow_inf_nan=False)


class PreviewFund(FundLine):
    name: str
    change: str


class NotImported(BaseModel):
    label: str
    reason: str


class Preview(BaseModel):
    format: str
    needs_mapping: bool
    columns: list[str]
    as_of: date
    lines: list[PreviewLine] = []
    removed: list[str] = []
    funds: list[PreviewFund] | None = None
    removed_funds: list[str] = []
    not_imported: list[NotImported] = []


class Commit(BaseModel):
    account: str = Field(max_length=100)
    as_of: date
    lines: list[Line] = Field(max_length=MAX_ROWS)
    # A list, even empty, replaces the account's funds; None keeps them.
    funds: list[FundLine] | None = Field(default=None, max_length=MAX_ROWS)


def _account(value: str) -> str:
    account = value.strip()
    if not 1 <= len(account) <= 40:
        raise HTTPException(422, "Account name must be 1 to 40 characters")
    return account


def _stocks(con: duckdb.DuckDBPyConnection) -> tuple[set[str], dict[str, str]]:
    rows = con.execute(
        "SELECT symbol, isin FROM instruments WHERE NOT coalesce(is_index, FALSE)"
    ).fetchall()
    return {symbol for symbol, _ in rows}, {isin.upper(): symbol for symbol, isin in rows if isin}


def _combine(
    lines: list[FileLine], key_of: Callable[[FileLine], str | None], unknown: str
) -> tuple[dict[str, tuple[float, float]], list[NotImported]]:
    """Key to (quantity, average price), with repeated lines combined."""
    totals: dict[str, tuple[float, float]] = {}
    skipped = []
    for line in lines:
        key = key_of(line)
        if line.quantity == 0:
            continue
        if key is None:
            skipped.append((line.symbol, unknown))
        elif line.quantity is None or line.quantity < 0:
            skipped.append((line.symbol, "no usable quantity"))
        elif line.average_price is None or line.average_price <= 0:
            skipped.append((line.symbol, "no usable average price"))
        else:
            quantity, cost = totals.get(key, (0.0, 0.0))
            totals[key] = (quantity + line.quantity, cost + line.quantity * line.average_price)
    held = {key: (q, round(cost / q, 4)) for key, (q, cost) in totals.items()}
    return held, [NotImported(label=label, reason=reason) for label, reason in skipped]


def _match(con, lines: list[FileLine]) -> tuple[dict[str, tuple[float, float]], list[NotImported]]:
    """Stored symbol to (quantity, average price), with repeated lines combined."""
    symbols, by_isin = _stocks(con)
    return _combine(
        lines,
        lambda line: line.symbol if line.symbol in symbols else by_isin.get(line.isin),
        "not an NSE stock the app stores",
    )


def _change(old: tuple[float, float] | None, quantity: float, average: float) -> str:
    if old is None:
        return "added"
    if abs(old[0] - quantity) < 1e-6 and abs(old[1] - average) < 1e-4:
        return "same"
    return "changed"


def _preview_funds(con, account: str, lines: list[FileLine], amfi: Amfi, result: Preview) -> None:
    schemes = {}
    if lines:
        try:
            schemes = amfi.schemes()
        except AmfiError as exc:
            result.not_imported += [
                NotImported(label=line.symbol, reason=str(exc)) for line in lines
            ]
            return
    held, skipped = _combine(
        lines,
        lambda line: line.isin if line.isin in schemes else None,
        "no fund with this ISIN in AMFI's list",
    )
    result.not_imported += skipped
    before = {
        isin: ((quantity, average), name)
        for isin, quantity, average, name in con.execute(
            """
            SELECT h.isin, h.quantity, h.average_price, coalesce(n.name, h.isin)
            FROM fund_holdings h LEFT JOIN fund_navs n USING (isin) WHERE h.account = ?
            """,
            [account],
        ).fetchall()
    }
    result.funds = [
        PreviewFund(
            isin=isin,
            name=schemes[isin].name,
            quantity=quantity,
            average_price=average,
            change=_change(before.get(isin, (None,))[0], quantity, average),
        )
        for isin, (quantity, average) in sorted(held.items(), key=lambda x: schemes[x[0]].name)
    ]
    result.removed_funds = sorted(name for isin, (_, name) in before.items() if isin not in held)


def _preview(con, account: str, filename: str, data: bytes, columns, amfi: Amfi) -> Preview:
    try:
        parsed = read_holdings(filename, data, *columns)
    except ImportFileError as exc:
        raise HTTPException(422, str(exc)) from exc
    result = Preview(
        format=parsed.format,
        needs_mapping=parsed.needs_mapping,
        columns=parsed.columns,
        as_of=min(parsed.as_of or date.today(), date.today()),
    )
    if parsed.needs_mapping:
        return result
    held, result.not_imported = _match(con, parsed.lines)
    before = {
        symbol: (quantity, average)
        for symbol, quantity, average in con.execute(
            "SELECT symbol, quantity, average_price FROM holdings WHERE account = ?", [account]
        ).fetchall()
    }
    for symbol, (quantity, average) in sorted(held.items()):
        result.lines.append(
            PreviewLine(
                symbol=symbol,
                quantity=quantity,
                average_price=average,
                change=_change(before.get(symbol), quantity, average),
            )
        )
    result.removed = sorted(set(before) - set(held))
    if parsed.funds is not None:
        _preview_funds(con, account, parsed.funds, amfi, result)
    return result


@router.post("/preview")
async def preview(
    request: Request,
    con: Con,
    amfi: AmfiList,
    filename: str,
    account: str,
    symbol_column: str | None = None,
    quantity_column: str | None = None,
    average_column: str | None = None,
) -> Preview:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BYTES:
            raise HTTPException(422, "The file is larger than 2 MB")
    columns = (symbol_column, quantity_column, average_column)
    return await run_in_threadpool(
        _preview, con, _account(account), filename, bytes(data), columns, amfi
    )


@router.post("/commit", status_code=204)
def commit(con: Con, amfi: AmfiList, payload: Commit) -> Response:
    account = _account(payload.account)
    lines = [(line.symbol.strip().upper(), line) for line in payload.lines]
    funds = None
    if payload.funds is not None:
        funds = [(line.isin.strip().upper(), line) for line in payload.funds]
    if not lines and not funds:
        raise HTTPException(422, "There is nothing to save")
    if len({symbol for symbol, _ in lines}) != len(lines) or (
        funds is not None and len({isin for isin, _ in funds}) != len(funds)
    ):
        raise HTTPException(422, "Each stock and fund must appear once")
    if payload.as_of > date.today():
        raise HTTPException(422, "The file date is in the future")
    schemes = read_schemes(amfi) if funds else {}
    unknown_funds = [isin for isin, _ in funds or [] if isin not in schemes]
    if unknown_funds:
        raise HTTPException(404, f"Fund not found: {unknown_funds[0]}")
    with write_lock, nav_lock:
        symbols, _ = _stocks(con)
        unknown = [symbol for symbol, _ in lines if symbol not in symbols]
        if unknown:
            raise HTTPException(404, f"Symbol not found: {unknown[0]}")
        con.execute("BEGIN")
        try:
            # Update in place and delete only the rest: DuckDB refuses to insert a unique key
            # again in the transaction that deleted it.
            con.execute(
                "DELETE FROM holdings WHERE account = ? AND NOT list_contains(?, symbol)",
                [account, [symbol for symbol, _ in lines]],
            )
            if lines:  # executemany refuses an empty list
                con.executemany(
                    """
                    INSERT INTO holdings
                        (account, symbol, quantity, average_price, source, entered_on)
                    VALUES (?, ?, ?, ?, 'import', ?)
                    ON CONFLICT (account, symbol) DO UPDATE SET quantity = excluded.quantity,
                        average_price = excluded.average_price, source = excluded.source,
                        entered_on = excluded.entered_on
                    """,
                    [
                        (account, symbol, line.quantity, line.average_price, payload.as_of)
                        for symbol, line in lines
                    ],
                )
            if funds is not None:
                con.execute(
                    "DELETE FROM fund_holdings WHERE account = ? AND NOT list_contains(?, isin)",
                    [account, [isin for isin, _ in funds]],
                )
                if funds:
                    con.executemany(
                        """
                        INSERT INTO fund_holdings
                            (account, isin, quantity, average_price, source, entered_on)
                        VALUES (?, ?, ?, ?, 'import', ?)
                        ON CONFLICT (account, isin) DO UPDATE SET quantity = excluded.quantity,
                            average_price = excluded.average_price, source = excluded.source,
                            entered_on = excluded.entered_on
                        """,
                        [
                            (account, isin, line.quantity, line.average_price, payload.as_of)
                            for isin, line in funds
                        ],
                    )
                store_navs(con, schemes, [isin for isin, _ in funds])
                prune_navs(con)
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
    return Response(status_code=204)
