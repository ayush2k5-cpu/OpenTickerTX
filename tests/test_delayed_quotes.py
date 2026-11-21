from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from opentickertx.api import create_app
from opentickertx.fake_source import FakeMarketSource
from opentickertx.refresh import Refresher
from opentickertx.source import Quote


@pytest.fixture
def quote_api(con):
    now = datetime.fromisoformat("2026-11-20T04:30:00+00:00")
    calls = []

    class QuoteSource(FakeMarketSource):
        def fetch_quotes(self, symbols):
            calls.append(symbols)
            return [
                Quote(symbol, 55, 2.5, now - timedelta(minutes=2))
                for symbol in symbols
                if symbol == "AAA"
            ]

    source = QuoteSource(Path(__file__).parent / "fixtures")
    refresh = Refresher(con, source, today=lambda: date(2026, 11, 19))
    assert refresh.run()

    def move_clock(instant):
        nonlocal now
        now = datetime.fromisoformat(instant)

    with TestClient(create_app(con, refresher=refresh, quote_clock=lambda: now)) as client:
        assert client.post("/api/watchlist", json={"symbol": "AAA"}).status_code == 204
        yield client, calls, move_clock


def test_delayed_quote_cache_is_shared_across_stock_and_watchlist(quote_api):
    client, calls, move_clock = quote_api
    detail_url = "/api/stocks/AAA"
    quote = client.get(detail_url).json()["quote"]
    assert quote == {
        "label": "delayed",
        "price": 55,
        "change": 2.5,
        "change_pct": pytest.approx(100 * 2.5 / 52.5),
        "quote_time": "2026-11-20T04:28:00Z",
    }
    assert calls == [["AAA"]]

    move_clock("2026-11-20T10:00:59+05:30")
    assert client.get("/api/watchlist").json()[0]["quote"] == quote
    assert calls == [["AAA"]]

    move_clock("2026-11-20T10:01:00+05:30")
    assert client.get(detail_url).json()["quote"]["quote_time"] == "2026-11-20T04:29:00Z"
    assert calls == [["AAA"], ["AAA"]]


@pytest.mark.parametrize(
    "instant",
    [
        "2026-11-20T09:14:59+05:30",
        "2026-11-20T15:30:00+05:30",
        "2026-11-21T10:00:00+05:30",
        "2026-11-24T10:00:00+05:30",
    ],
)
def test_closed_market_uses_close_without_fetching(quote_api, instant):
    client, calls, move_clock = quote_api
    move_clock(instant)

    quote = client.get("/api/stocks/AAA").json()["quote"]

    assert {
        "label": "close",
        "price": 105,
        "change": pytest.approx(2),
        "change_pct": pytest.approx(200 / 103),
        "quote_time": None,
    } == quote
    assert client.get("/api/watchlist").json()[0]["quote"] == quote
    assert calls == []


def test_watchlist_requests_quotes_only_for_price_rows(quote_api, seed):
    client, calls, _ = quote_api
    seed.instruments("MISSING")
    seed.daily_bars("MISSING", [{"date": date(2026, 11, 19), "close": 10, "volume": 100}])
    assert client.post("/api/watchlist", json={"symbol": "MISSING"}).status_code == 204

    assert client.get("/api/watchlist?include_quotes=false").json()[0]["quote"] is None
    assert client.get("/api/stocks/AAA/bars").status_code == 200
    assert calls == []

    rows = client.get("/api/watchlist").json()
    assert calls == [["AAA", "MISSING"]]
    assert rows[0]["quote"]["label"] == "delayed"
    assert rows[1]["quote"]["label"] == "close"
    assert rows[1]["quote"]["price"] == 10
    assert client.get("/api/stocks/MISSING").json()["quote"] == rows[1]["quote"]
    assert calls == [["AAA", "MISSING"]]
