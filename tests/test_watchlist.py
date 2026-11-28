from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from opentickertx.api import create_app
from opentickertx.fake_source import FakeMarketSource
from opentickertx.refresh import Refresher
from opentickertx.store import open_store


def watched_symbols(client):
    response = client.get("/api/watchlist")
    assert response.status_code == 200
    return [row["symbol"] for row in response.json()]


def test_add_watchlist_symbol_once_and_append_to_saved_order(client, seed):
    seed.instruments("FIRST", "SECOND")
    seed.watchlist("FIRST")

    for symbol in (" second ", "FIRST", "SECOND"):
        assert client.post("/api/watchlist", json={"symbol": symbol}).status_code == 204

    assert watched_symbols(client) == ["FIRST", "SECOND"]


def test_add_unknown_watchlist_symbol_returns_404(client):
    assert client.post("/api/watchlist", json={"symbol": "MISSING"}).status_code == 404
    assert watched_symbols(client) == []


def test_watchlist_rejects_oversized_inputs(client):
    long_symbol = "X" * 33
    assert client.post("/api/watchlist", json={"symbol": long_symbol}).status_code == 422
    assert client.put("/api/watchlist/order", json={"symbols": [long_symbol]}).status_code == 422
    assert client.put("/api/watchlist/order", json={"symbols": ["X"] * 10001}).status_code == 422


def test_remove_watchlist_symbol(client, seed):
    seed.instruments("FIRST", "SECOND")
    seed.watchlist("FIRST", "SECOND")

    assert client.delete("/api/watchlist/first").status_code == 204
    assert watched_symbols(client) == ["SECOND"]


def test_watchlist_order_survives_restart(client, seed, con, tmp_path):
    seed.instruments("FIRST", "SECOND", "THIRD")
    seed.watchlist("FIRST", "SECOND")
    assert client.post("/api/watchlist", json={"symbol": "THIRD"}).status_code == 204
    assert client.delete("/api/watchlist/FIRST").status_code == 204

    order = ["THIRD", "SECOND"]
    assert client.put("/api/watchlist/order", json={"symbols": order}).status_code == 204
    assert watched_symbols(client) == order

    con.close()
    with open_store(tmp_path / "data" / "test.duckdb") as reopened:
        source = FakeMarketSource(Path(__file__).parent / "fixtures")
        with TestClient(
            create_app(reopened, refresher=Refresher(reopened, source)), base_url="http://127.0.0.1"
        ) as restarted:
            assert watched_symbols(restarted) == order


@pytest.mark.parametrize("order", [["SECOND"], ["FIRST", "FIRST"], ["SECOND", "MISSING"]])
def test_watchlist_rejects_invalid_order_without_moving_rows(client, seed, order):
    seed.instruments("FIRST", "SECOND")
    seed.watchlist("FIRST", "SECOND")

    assert client.put("/api/watchlist/order", json={"symbols": order}).status_code == 409
    assert watched_symbols(client) == ["FIRST", "SECOND"]


def test_watchlist_returns_latest_metrics_and_keeps_rows_without_metrics(client, seed):
    seed.instruments("MID", "LOW", "HIGH", "FLAT", "EMPTY")
    seed.watchlist("MID", "LOW", "HIGH", "FLAT", "EMPTY")
    seed.metrics_latest("MID", last_close=110, day_change_pct=-1.25, low_52w=100, high_52w=140)
    seed.metrics_latest("LOW", last_close=95, low_52w=100, high_52w=140)
    seed.metrics_latest("HIGH", last_close=145, low_52w=100, high_52w=140)
    seed.metrics_latest("FLAT", last_close=100, low_52w=100, high_52w=100)

    response = client.get("/api/watchlist")

    assert response.status_code == 200
    rows = response.json()
    assert rows[0] == {
        "symbol": "MID",
        "name": "MID",
        "last_close": 110,
        "day_change_pct": -1.25,
        "position_52w_pct": 25,
        "score": None,
        "quote": {
            "label": "close",
            "price": 110,
            "change": pytest.approx(-1.392405),
            "change_pct": -1.25,
            "quote_time": None,
        },
    }
    assert [row["position_52w_pct"] for row in rows] == [25, 0, 100, None, None]
    assert rows[-1]["last_close"] is None
    assert rows[-1]["day_change_pct"] is None
