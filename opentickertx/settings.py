from typing import Literal, cast

import duckdb

FetchUniverses = Literal["unset", "on", "off"]


def get_fetch_universes(con: duckdb.DuckDBPyConnection) -> FetchUniverses:
    row = con.execute("SELECT value FROM app_settings WHERE key = 'fetch_universes'").fetchone()
    return cast(FetchUniverses, row[0])


def set_fetch_universes(con: duckdb.DuckDBPyConnection, value: FetchUniverses) -> None:
    con.execute("UPDATE app_settings SET value = ? WHERE key = 'fetch_universes'", [value])
