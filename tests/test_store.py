from datetime import date

import duckdb
import pytest

from opentickertx.source import Bar
from opentickertx.store import SCHEMA_VERSION, insert_bars, migrate, open_store, schema_version


def test_insert_bars_keeps_stored_and_first_rows_and_leaves_gaps_null(con):
    day, later = date(2026, 1, 1), date(2026, 1, 2)

    def bar(symbol, when, close, prev=None):
        return Bar(symbol, when, close, close + 1, close - 1, close, prev, 100)

    insert_bars(con, [])
    insert_bars(con, [bar("AAA", day, 10.0), bar("AAA", day, 20.0)])
    insert_bars(con, [bar("AAA", day, 30.0), bar("AAA", later, 40.0, prev=10.0)])

    assert con.execute("SELECT * FROM daily_bars ORDER BY date").fetchall() == [
        ("AAA", day, 10.0, 11.0, 9.0, 10.0, None, 100, None, None),
        ("AAA", later, 40.0, 41.0, 39.0, 40.0, 10.0, 100, None, None),
    ]


def test_newer_schema_is_refused(tmp_path):
    db_path = tmp_path / "newer.duckdb"
    newer_version = SCHEMA_VERSION + 1
    message = "data file is from a newer OpenTickerTX version"
    with duckdb.connect(str(db_path)) as con:
        con.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY)")
        con.execute("INSERT INTO schema_version VALUES (?)", [newer_version])
        with pytest.raises(RuntimeError, match=message):
            migrate(con)

    with pytest.raises(RuntimeError, match=message):
        open_store(db_path)

    with duckdb.connect(str(db_path), read_only=True) as con:
        assert schema_version(con) == newer_version
