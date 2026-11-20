from fastapi.testclient import TestClient

from opentickertx import __version__
from opentickertx.api import create_app
from opentickertx.store import SCHEMA_VERSION, open_store


def test_health_on_empty_database(tmp_path):
    con = open_store(tmp_path / "data" / "test.duckdb")
    client = TestClient(create_app(con))

    body = client.get("/api/health").json()

    assert body == {
        "app_version": __version__,
        "schema_version": SCHEMA_VERSION,
        "data_as_of": None,
    }
