"""Index members and company names from the Nifty Indices constituent files.

A separate adapter from the NSE MCP one: the NSE MCP has no constituent or name tool. All
files are read first and written in one transaction, so a failed load keeps the old data.
Terms and the decision to fetch are recorded in docs/DataSources.md.
"""

import csv
import io
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb

from opentickertx.settings import get_fetch_universes

BASE_URL = "https://www.niftyindices.com/IndexConstituent/"

# Screener universe id, index name stored in index_members, file name.
INDEXES = [
    ("nifty50", "Nifty 50", "ind_nifty50list.csv"),
    ("nifty100", "Nifty 100", "ind_nifty100list.csv"),
    ("nifty500", "Nifty 500", "ind_nifty500list.csv"),
]
INDEX_NAME_BY_ID = {uid: name for uid, name, _ in INDEXES}


@dataclass(frozen=True)
class Constituent:
    symbol: str
    name: str
    isin: str | None
    industry: str | None


def fetch_csv(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 OpenTickerTX"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8-sig")


def parse_constituents(text: str) -> list[Constituent]:
    rows = []
    for row in csv.DictReader(io.StringIO(text)):
        symbol = (row.get("Symbol") or "").strip().upper()
        if not symbol:
            continue
        rows.append(
            Constituent(
                symbol=symbol,
                name=(row.get("Company Name") or "").strip(),
                isin=(row.get("ISIN Code") or "").strip() or None,
                industry=(row.get("Industry") or "").strip() or None,
            )
        )
    if not rows:
        raise ValueError("constituent file has no rows with a Symbol column")
    return rows


def refresh_universes(
    con: duckdb.DuckDBPyConnection,
    fetch: Callable[[str], str] | None = None,
    today: Callable[[], date] = date.today,
    *,
    data_dir: Path | None = None,
) -> dict[str, int]:
    """Store members per index with an as-of date and fill instrument names. Returns counts."""
    if get_fetch_universes(con) == "on":
        fetch = fetch or fetch_csv
        loaded = [(name, parse_constituents(fetch(BASE_URL + file))) for _, name, file in INDEXES]
    else:
        loaded = []
        if data_dir is not None:
            for _, name, file in INDEXES:
                try:
                    contents = (data_dir / file).read_text(encoding="utf-8-sig")
                except FileNotFoundError:
                    continue
                loaded.append((name, parse_constituents(contents)))
    if not loaded:
        return {}

    as_of = today()
    con.execute("BEGIN")
    try:
        for name, rows in loaded:
            con.execute("DELETE FROM index_members WHERE index_name = ?", [name])
            con.executemany(
                "INSERT INTO index_members VALUES (?, ?, ?)",
                [(name, c.symbol, as_of) for c in rows],
            )
            names = [(c.name, c.isin, c.industry, c.symbol) for c in rows if c.name]
            if names:
                con.executemany(
                    "UPDATE instruments SET name = ?, isin = coalesce(isin, ?),"
                    " sector = coalesce(sector, ?) WHERE symbol = ? AND NOT is_index",
                    names,
                )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return {name: len(rows) for name, rows in loaded}
