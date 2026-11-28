import duckdb
import pytest

from opentickertx.store import SCHEMA_VERSION, migrate, open_store, schema_version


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
