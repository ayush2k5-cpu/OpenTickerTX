import pytest

from opentickertx import __version__
from opentickertx.store import SCHEMA_VERSION


def test_registry_serves_health(client):
    assert client.get("/api/health").json() == {
        "app_version": __version__,
        "schema_version": SCHEMA_VERSION,
        "data_as_of": None,
    }


def test_unknown_api_path_is_404_json(client):
    r = client.get("/api/nope")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/json")
    assert r.json() == {"detail": "Not Found"}


def test_ui_paths_return_index(client):
    for path in ("/", "/screener", "/watchlist", "/settings", "/stock/RELIANCE", "/bad%00path"):
        r = client.get(path)
        assert r.status_code == 200
        assert "OpenTickerTX UI" in r.text


@pytest.mark.parametrize("path", ["/api/health", "/screener"])
def test_security_headers(client, path):
    response = client.get(path)

    assert response.status_code == 200
    assert response.headers["content-security-policy"] == (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self'; font-src 'self'; object-src 'none'; "
        "base-uri 'self'; frame-ancestors 'none'"
    )
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "same-origin"
