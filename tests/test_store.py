from datetime import date

import duckdb
import pytest

from opentickertx.source import Bar
from opentickertx.store import (
    MIGRATIONS,
    SCHEMA_VERSION,
    insert_bars,
    migrate,
    open_store,
    schema_version,
)


def test_insert_bars_keeps_stored_and_first_rows_and_leaves_gaps_null(con):
    day, later = date(2026, 1, 1), date(2026, 1, 2)

    def bar(symbol, when, close, prev=None, source="nse"):
        return Bar(symbol, when, close, close + 1, close - 1, close, prev, 100, source=source)

    insert_bars(con, [])
    insert_bars(con, [bar("AAA", day, 10.0), bar("AAA", day, 20.0)])
    insert_bars(
        con, [bar("AAA", day, 30.0, source="yahoo"), bar("AAA", later, 40.0, 10.0, "yahoo")]
    )

    assert con.execute("SELECT * FROM daily_bars ORDER BY date").fetchall() == [
        ("AAA", day, 10.0, 11.0, 9.0, 10.0, None, 100, None, None, "nse"),
        ("AAA", later, 40.0, 41.0, 39.0, 40.0, 10.0, 100, None, None, "yahoo"),
    ]


def test_gap_fill_migration_preserves_stored_rows_and_marks_older_nifty_bars(tmp_path):
    path = tmp_path / "before-gaps.duckdb"
    with duckdb.connect(str(path)) as db:
        db.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY)")
        for sql in MIGRATIONS[:9]:  # schema 9, before the gap fill
            db.execute(sql)
        db.execute("INSERT INTO schema_version VALUES (?)", [9])
        db.execute(
            """
            INSERT INTO daily_bars (symbol, date, close) VALUES
                ('Nifty 50', '2024-10-04', 10),
                ('Nifty 50', '2024-10-07', 11),
                ('AAA', '2024-10-04', 12)
            """
        )

    with open_store(path) as db:
        assert schema_version(db) == SCHEMA_VERSION
        assert db.execute(
            "SELECT symbol, close, source FROM daily_bars ORDER BY close"
        ).fetchall() == [
            ("Nifty 50", 10.0, "yahoo"),
            ("Nifty 50", 11.0, "nse"),
            ("AAA", 12.0, "nse"),
        ]
        assert db.execute("SELECT * FROM gap_fill_coverage").fetchall() == []


def test_feature_tables_migration_keeps_holdings_and_adds_empty_tables(tmp_path):
    path = tmp_path / "before-features.duckdb"
    with duckdb.connect(str(path)) as db:
        db.execute("CREATE TABLE schema_version (version INTEGER PRIMARY KEY)")
        for sql in MIGRATIONS[:11]:  # schema 11, before funds, news and events
            db.execute(sql)
        db.execute("INSERT INTO schema_version VALUES (11)")
        db.execute(
            "INSERT INTO holdings (account, symbol, quantity, average_price, source, entered_on)"
            " VALUES ('Z', 'AAA', 2, 10, 'manual', '2026-12-01')"
        )

    with open_store(path) as db:
        assert schema_version(db) == SCHEMA_VERSION
        assert db.execute("SELECT symbol, quantity FROM holdings").fetchall() == [("AAA", 2.0)]
        for table in (
            "fund_holdings",
            "fund_navs",
            "news_items",
            "news_fetches",
            "upcoming_events",
        ):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)
        db.execute(
            "INSERT INTO fund_holdings (account, isin, quantity, average_price, source, entered_on)"
            " VALUES ('Z', 'INF000000001', 1, 1, 'import', '2026-12-01')"
        )
        assert db.execute("SELECT id FROM fund_holdings").fetchall() == [(1,)]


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
