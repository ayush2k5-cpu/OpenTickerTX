from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Barrier, Event

import pytest
from fastapi.testclient import TestClient

from opentickertx import quotes as quote_module
from opentickertx.api import create_app
from opentickertx.fake_source import FakeMarketSource
from opentickertx.quotes import DelayedQuotes
from opentickertx.refresh import Refresher
from opentickertx.source import Quote


@pytest.fixture
def quote_api(con):
    now = datetime.fromisoformat("2026-11-20T04:30:00+00:00")
    quote_age = timedelta(minutes=2)
    calls = []

    class QuoteSource(FakeMarketSource):
        def fetch_quotes(self, symbols):
            calls.append(symbols)
            return [
                Quote(symbol, 55, 2.5, now - quote_age) for symbol in symbols if symbol == "AAA"
            ]

    source = QuoteSource(Path(__file__).parent / "fixtures")
    refresh = Refresher(con, source, today=lambda: date(2026, 11, 19))
    assert refresh.run()

    def move_clock(instant, *, age=timedelta(minutes=2)):
        nonlocal now, quote_age
        now = datetime.fromisoformat(instant)
        quote_age = age

    with TestClient(
        create_app(con, refresher=refresh, quote_clock=lambda: now), base_url="http://127.0.0.1"
    ) as client:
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


def test_missing_holiday_calendar_uses_fresh_weekday_quotes(quote_api, monkeypatch, caplog):
    client, calls, move_clock = quote_api
    monkeypatch.setattr(quote_module, "_warned_calendar_years", set())
    url = "/api/stocks/AAA"

    move_clock("2027-01-04T10:00:00+05:30")
    assert client.get(url).json()["quote"]["label"] == "delayed"

    move_clock("2027-01-05T10:00:00+05:30", age=timedelta(minutes=10))
    assert client.get(url).json()["quote"]["label"] == "close"
    assert calls == [["AAA"], ["AAA"]]

    move_clock("2027-01-09T10:00:00+05:30")
    assert client.get(url).json()["quote"]["label"] == "close"
    assert calls == [["AAA"], ["AAA"]]
    warnings = [record for record in caplog.records if record.name == quote_module.__name__]
    (warning,) = warnings
    assert warning.levelname == "WARNING"
    assert "2027" in warning.getMessage()


def test_watchlist_requests_quotes_only_for_price_rows(quote_api, seed):
    client, calls, _ = quote_api
    seed.instruments("MISSING")
    seed.daily_bars("MISSING", [{"date": date(2026, 11, 19), "close": 10, "volume": 100}])
    assert client.post("/api/watchlist", json={"symbol": "MISSING"}).status_code == 204

    assert client.get("/api/watchlist?include_quotes=false").json()[0]["quote"] is None
    assert client.get("/api/stocks/AAA/bars").status_code == 200
    assert calls == []

    rows = client.get("/api/watchlist").json()
    assert sorted(calls) == [["AAA"], ["MISSING"]]
    assert rows[0]["quote"]["label"] == "delayed"
    assert rows[1]["quote"]["label"] == "close"
    assert rows[1]["quote"]["price"] == 10
    assert client.get("/api/stocks/MISSING").json()["quote"] == rows[1]["quote"]
    assert sorted(calls) == [["AAA"], ["MISSING"]]


def test_quote_workers_return_completed_quotes_within_budget(con, monkeypatch):
    now = datetime.fromisoformat("2026-11-20T04:30:00+00:00")
    started = Barrier(5)
    release = Event()
    monkeypatch.setattr(quote_module, "FETCH_BUDGET_SECONDS", 2)

    class QuoteSource(FakeMarketSource):
        def fetch_quotes(self, symbols):
            (symbol,) = symbols
            if symbol != "CACHED":
                started.wait(timeout=5)
            if symbol == "SLOW":
                if not release.wait(timeout=5):
                    raise TimeoutError
            if symbol == "FAILED":
                raise ConnectionError
            return [Quote(symbol, 55, 2.5, now)]

    quotes = DelayedQuotes(QuoteSource(Path(__file__).parent / "fixtures"), lambda: now)

    def get(symbols):
        with con.cursor() as cursor:
            return quotes.get(cursor, symbols)

    try:
        assert set(get(["CACHED"])) == {"CACHED"}
        with ThreadPoolExecutor(max_workers=2) as requests:
            result = requests.submit(get, ["AAA", "BBB", "FAILED", "SLOW"])
            started.wait(timeout=5)
            cached = requests.submit(get, ["CACHED"])
            assert set(cached.result(timeout=1)) == {"CACHED"}
            assert set(result.result(timeout=3)) == {"AAA", "BBB"}
            assert (
                con.execute("SELECT symbol FROM quotes_cache WHERE symbol = 'SLOW'").fetchall()
                == []
            )
    finally:
        release.set()
        quotes.close()
