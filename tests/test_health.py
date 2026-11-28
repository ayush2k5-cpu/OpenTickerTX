import pytest
from fastapi.testclient import TestClient

from opentickertx import __version__
from opentickertx.api import create_app
from opentickertx.store import SCHEMA_VERSION, open_store


def test_health_on_empty_database(tmp_path):
    con = open_store(tmp_path / "data" / "test.duckdb")
    client = TestClient(create_app(con), base_url="http://127.0.0.1")

    body = client.get("/api/health").json()

    assert body == {
        "app_version": __version__,
        "schema_version": SCHEMA_VERSION,
        "data_as_of": None,
    }


def test_foreign_host_header_is_refused(con):
    client = TestClient(create_app(con), base_url="http://127.0.0.1")

    assert client.get("/api/health", headers={"host": "localhost:8000"}).status_code == 200
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 400


@pytest.mark.parametrize(
    "origin",
    [
        "http://127.0.0.1:8001",
        "http://localhost:8000",
        "null",
        "https://127.0.0.1:8000",
        "https://evil.example",
        "http://evil.example@localhost:5173",
        "http://localhost.:5173",
        "",
    ],
)
def test_cross_site_origin_is_refused(con, origin):
    client = TestClient(create_app(con), base_url="http://127.0.0.1:8000")
    headers = {"origin": origin}

    response = client.post("/api/watchlist", json={}, headers=headers)

    assert response.status_code == 403
    assert response.json() == {"detail": "Cross-site request refused"}
    assert "content-security-policy" in response.headers
    assert client.get("/api/health", headers=headers).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"origin": "http://127.0.0.1:8000", "sec-fetch-site": "same-origin"},
        {"origin": "http://localhost:5173", "sec-fetch-site": "same-site"},
        {"origin": "http://127.0.0.1:5173"},
        {"sec-fetch-site": "none"},
    ],
)
def test_allowed_write_reaches_route(con, headers, monkeypatch):
    monkeypatch.setenv("OPENTICKERTX_DEV", "1")
    client = TestClient(create_app(con), base_url="http://127.0.0.1:8000")

    assert client.post("/api/watchlist", json={}, headers=headers).status_code == 422


@pytest.mark.parametrize("origin", [None, "http://127.0.0.1"])
def test_cross_site_fetch_is_refused_only_for_writes(con, origin):
    client = TestClient(create_app(con), base_url="http://127.0.0.1")
    headers = {"sec-fetch-site": "cross-site"}
    if origin is not None:
        headers["origin"] = origin

    response = client.post("/api/watchlist", json={}, headers=headers)

    assert response.status_code == 403
    assert response.json() == {"detail": "Cross-site request refused"}
    assert client.get("/api/health", headers=headers).status_code == 200


@pytest.mark.parametrize("origin", ["http://localhost:5173", "http://127.0.0.1:5173"])
def test_dev_server_origin_is_refused_unless_dev_mode_is_on(con, monkeypatch, origin):
    monkeypatch.delenv("OPENTICKERTX_DEV", raising=False)
    client = TestClient(create_app(con), base_url="http://127.0.0.1:8000")

    response = client.post("/api/watchlist", json={}, headers={"origin": origin})

    assert response.status_code == 403
