from datetime import date

import duckdb
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from opentickertx.portfolio_import import (
    MAX_BYTES,
    MAX_ROWS,
    FileLine,
    ImportFileError,
    read_holdings,
)
from opentickertx.routes.deps import Con
from opentickertx.routes.portfolio import write_lock

router = APIRouter(prefix="/api/portfolio/import")


class Line(BaseModel):
    symbol: str = Field(max_length=32)
    quantity: float = Field(gt=0, allow_inf_nan=False)
    average_price: float = Field(gt=0, allow_inf_nan=False)


class PreviewLine(Line):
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
    not_imported: list[NotImported] = []


class Commit(BaseModel):
    account: str = Field(max_length=100)
    as_of: date
    lines: list[Line] = Field(max_length=MAX_ROWS)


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


def _match(con, lines: list[FileLine]) -> tuple[dict[str, tuple[float, float]], list[NotImported]]:
    """Stored symbol to (quantity, average price), with repeated lines combined."""
    symbols, by_isin = _stocks(con)
    totals: dict[str, tuple[float, float]] = {}
    skipped = []
    for line in lines:
        symbol = line.symbol if line.symbol in symbols else by_isin.get(line.isin)
        if line.quantity == 0:
            continue
        if symbol is None:
            skipped.append((line.symbol, "not an NSE stock the app stores"))
        elif line.quantity is None or line.quantity < 0:
            skipped.append((line.symbol, "no usable quantity"))
        elif line.average_price is None or line.average_price <= 0:
            skipped.append((line.symbol, "no usable average price"))
        else:
            quantity, cost = totals.get(symbol, (0.0, 0.0))
            totals[symbol] = (
                quantity + line.quantity,
                cost + line.quantity * line.average_price,
            )
    held = {symbol: (q, round(cost / q, 4)) for symbol, (q, cost) in totals.items()}
    return held, [NotImported(label=label, reason=reason) for label, reason in skipped]


def _preview(con, account: str, filename: str, data: bytes, columns) -> Preview:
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
    result.not_imported += [
        NotImported(label=label, reason="mutual funds are not supported yet")
        for label in parsed.mutual_funds
    ]
    before = {
        symbol: (quantity, average)
        for symbol, quantity, average in con.execute(
            "SELECT symbol, quantity, average_price FROM holdings WHERE account = ?", [account]
        ).fetchall()
    }
    for symbol, (quantity, average) in sorted(held.items()):
        old = before.get(symbol)
        if old is None:
            change = "added"
        elif abs(old[0] - quantity) < 1e-6 and abs(old[1] - average) < 1e-4:
            change = "same"
        else:
            change = "changed"
        result.lines.append(
            PreviewLine(symbol=symbol, quantity=quantity, average_price=average, change=change)
        )
    result.removed = sorted(set(before) - set(held))
    return result


@router.post("/preview")
async def preview(
    request: Request,
    con: Con,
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
    return await run_in_threadpool(_preview, con, _account(account), filename, bytes(data), columns)


@router.post("/commit", status_code=204)
def commit(con: Con, payload: Commit) -> Response:
    account = _account(payload.account)
    lines = [(line.symbol.strip().upper(), line) for line in payload.lines]
    if not lines or len({symbol for symbol, _ in lines}) != len(lines):
        raise HTTPException(422, "Each stock must appear once, and the list cannot be empty")
    if payload.as_of > date.today():
        raise HTTPException(422, "The file date is in the future")
    with write_lock:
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
            con.executemany(
                """
                INSERT INTO holdings (account, symbol, quantity, average_price, source, entered_on)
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
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
    return Response(status_code=204)
