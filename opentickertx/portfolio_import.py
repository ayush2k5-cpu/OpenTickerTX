"""Read a holdings file (.csv or .xlsx) into lines. No database, no network."""

import csv
import io
import math
import re
from dataclasses import dataclass, field
from datetime import date

import openpyxl

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000

ZERODHA_HEADERS = ("symbol", "isin", "average price")
ZERODHA_QUANTITIES = (
    "quantity available",
    "quantity pledged (margin)",
    "quantity pledged (loan)",
)
AS_OF = re.compile(r"as on (\d{4}-\d{2}-\d{2})", re.IGNORECASE)


class ImportFileError(ValueError):
    """The file cannot be read; the message is shown to the user."""


@dataclass(frozen=True)
class FileLine:
    symbol: str
    isin: str
    quantity: float | None
    average_price: float | None


@dataclass
class HoldingsFile:
    format: str
    columns: list[str] = field(default_factory=list)
    needs_mapping: bool = False
    as_of: date | None = None
    lines: list[FileLine] = field(default_factory=list)
    # None when the file has no fund sheet; otherwise one line per fund, its ISIN in `isin`.
    funds: list[FileLine] | None = None


Rows = list[list]


def _text(value) -> str:
    return "" if value is None else str(value).strip()


def _key(value) -> str:
    return _text(value).casefold()


def _number(value) -> float | None:
    try:
        number = float(_text(value).replace(",", "").replace("₹", ""))
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _capped(rows) -> Rows:
    result = []
    for row in rows:
        if len(result) >= MAX_ROWS:
            raise ImportFileError(f"The file has more than {MAX_ROWS} rows")
        result.append(list(row))
    return result


def _sheets(filename: str, data: bytes) -> dict[str, Rows]:
    if len(data) > MAX_BYTES:
        raise ImportFileError("The file is larger than 2 MB")
    name = filename.casefold()
    if name.endswith(".csv"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
        try:
            return {"csv": _capped(csv.reader(io.StringIO(text)))}
        except csv.Error as exc:
            raise ImportFileError("This is not a readable CSV file") from exc
    if not name.endswith(".xlsx"):
        raise ImportFileError("Choose a .csv or .xlsx file")
    try:
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        sheets = {}
        for sheet in book.worksheets:
            # Some exports record a wrong sheet size; read what is really there.
            sheet.reset_dimensions()
            sheets[sheet.title] = _capped(sheet.iter_rows(values_only=True))
        book.close()
    except ImportFileError:
        raise
    except Exception as exc:  # openpyxl raises many types for a damaged file
        raise ImportFileError("This is not a readable Excel file") from exc
    return sheets


def _header(rows: Rows, required) -> tuple[int, dict[str, int]] | None:
    for at, row in enumerate(rows):
        names = {_key(cell): i for i, cell in enumerate(row) if _text(cell)}
        if all(name in names for name in required):
            return at, names
    return None


def _cell(row: list, index: int | None):
    return row[index] if index is not None and index < len(row) else None


def _lines(rows: Rows, names: dict[str, int], symbol: str, quantities, average: str, fold=True):
    for row in rows:
        name = _text(_cell(row, names[symbol]))
        name = name.upper() if fold else name
        if not name:
            continue
        parts = [_number(_cell(row, names[q])) for q in quantities if q in names]
        known = [p for p in parts if p is not None]
        yield FileLine(
            name,
            _text(_cell(row, names.get("isin"))).upper(),
            sum(known) if known else None,
            _number(_cell(row, names.get(average))),
        )


def _zerodha(sheets: dict[str, Rows]) -> HoldingsFile | None:
    rows = sheets.get("Equity")
    found = rows and _header(rows, (*ZERODHA_HEADERS, ZERODHA_QUANTITIES[0]))
    if not found:
        return None
    at, names = found
    result = HoldingsFile("zerodha", columns=[_text(c) for c in rows[at] if _text(c)])
    for row in rows[:at]:
        match = AS_OF.search(" ".join(_text(c) for c in row))
        if match:
            try:
                result.as_of = date.fromisoformat(match[1])
            except ValueError:
                pass
    result.lines = list(
        _lines(rows[at + 1 :], names, "symbol", ZERODHA_QUANTITIES, "average price")
    )
    funds = sheets.get("Mutual Funds", [])
    found = _header(funds, ("symbol",))
    if found:
        at, names = found
        result.funds = list(
            _lines(funds[at + 1 :], names, "symbol", ZERODHA_QUANTITIES, "average price", False)
        )
    return result


def read_holdings(
    filename: str,
    data: bytes,
    symbol_column: str | None = None,
    quantity_column: str | None = None,
    average_column: str | None = None,
) -> HoldingsFile:
    sheets = _sheets(filename, data)
    chosen = [symbol_column, quantity_column, average_column]
    if not any(chosen):
        zerodha = _zerodha(sheets)
        if zerodha:
            return zerodha
    rows = next(iter(sheets.values()), [])
    if all(chosen):
        symbol, quantity, average = (_key(c) for c in chosen)
        found = _header(rows, (symbol, quantity, average))
        if not found:
            raise ImportFileError("Those column names are not in one row of the file")
        at, names = found
        result = HoldingsFile("other", columns=[_text(c) for c in rows[at] if _text(c)])
        result.lines = list(_lines(rows[at + 1 :], names, symbol, (quantity,), average))
        return result
    for row in rows:
        columns = [_text(c) for c in row if _text(c) and _number(c) is None]
        if len(columns) >= 3:
            return HoldingsFile("other", columns=columns, needs_mapping=True)
    raise ImportFileError("No row of column names was found in the file")
