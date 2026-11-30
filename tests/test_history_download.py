import json
from dataclasses import replace
from datetime import date
from threading import Event
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient

from opentickertx import cli
from opentickertx.api import create_app
from opentickertx.config import Config
from opentickertx.fake_source import FakeMarketSource
from opentickertx.refresh import Refresher

FLOOR = date(2021, 11, 22)
OLD = date(2022, 7, 1)
FIRST = date(2025, 11, 21)
LAST = date(2026, 11, 19)
TODAY = date(2026, 11, 20)
HISTORY = "/api/refresh/history"
STATUS = "/api/refresh/status"


def bar(day, close):
    return {
        "date": day.isoformat(),
        "open": close,
        "high": close,
        "low": close,
        "close": close,
        "prev_close": close,
        "volume": 100,
    }


class HistorySource(FakeMarketSource):
    def __init__(self, path):
        super().__init__(path)
        self.calls = []
        self.before_history = lambda symbol: None
        self.before_listing = lambda: None

    def fetch_bars(self, symbol, start, end):
        self.calls.append((symbol, start, end))
        self.before_history(symbol)
        return super().fetch_bars(symbol, start, end)

    def fetch_index_bars(self, index, start, end):
        self.calls.append((index, start, end))
        return super().fetch_index_bars(index, start, end)

    def list_instruments(self):
        self.before_listing()
        return super().list_instruments()


@pytest.fixture
def history_source(tmp_path, con, seed):
    seed.instruments("AAA", "BBB")
    con.execute("INSERT INTO instruments (symbol, is_index) VALUES ('Nifty 50', true)")
    for symbol in ("AAA", "BBB", "Nifty 50"):
        seed.daily_bars(symbol, [bar(FIRST, 80), bar(LAST, 100)])
    source = HistorySource(tmp_path)
    fixtures = {
        "instruments": [{"symbol": symbol, "series": "EQ"} for symbol in ("AAA", "BBB")],
        "bars": {
            "AAA": [bar(date(2021, 11, 19), 50), bar(OLD, 60), bar(FIRST, 1), bar(TODAY, 110)],
            "BBB": [bar(FIRST, 80), bar(TODAY, 110)],
        },
        "index_bars": {"Nifty 50": [bar(FLOOR, 60), bar(TODAY, 110)]},
        "corporate_actions": [
            {
                "symbol": "AAA",
                "ex_date": LAST.isoformat(),
                "kind": "split",
                "adjustment_factor": 0.5,
            }
        ],
    }
    for name, value in fixtures.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")
    return source


@pytest.fixture
def history_client(con, history_source):
    refresher = Refresher(con, history_source, workers=1, today=lambda: TODAY, sleep=lambda s: None)
    with TestClient(create_app(con, refresher=refresher), base_url="http://localhost") as client:
        yield client


def wait_idle(client):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        status = client.get(STATUS).json()
        if status["state"] == "idle":
            return status
        sleep(0.01)
    pytest.fail("refresh did not finish")


def test_history_extends_adjusted_equities_and_indices_then_daily_updates(
    history_client,
    history_source,
    con,
    seed,
):
    client = history_client
    seed.watchlist("BBB", "AAA")
    con.execute("INSERT INTO saved_screens (name, definition) VALUES ('Mine', '{}')")
    con.execute("UPDATE app_settings SET value = 'off' WHERE key = 'fetch_universes'")
    con.execute("INSERT INTO fundamentals_latest (symbol, pe) VALUES ('AAA', 12)")
    con.execute("INSERT INTO market_mood (date, score) VALUES (?, 50)", [LAST])
    seed.metrics_latest("AAA", last_close=1)
    before = {
        table: con.execute(f"SELECT * FROM {table}").fetchall()
        for table in ("watchlist", "saved_screens", "app_settings", "fundamentals_latest")
    }
    assert client.get(STATUS).json()["history_start"] == FIRST.isoformat()
    assert client.post(HISTORY, json={"years": 5}).json()["started"]
    done = wait_idle(client)
    assert done["history_start"] == OLD.isoformat()
    assert done["last_success"] and done["last_error"] is None
    assert con.execute("SELECT kind, status, rows FROM refresh_runs").fetchone() == (
        "history",
        "success",
        2,
    )
    assert {symbol for symbol, _, _ in history_source.calls} == {"AAA", "BBB", "Nifty 50"}
    assert all(start == FLOOR and end < FIRST for _, start, end in history_source.calls)
    assert con.execute("SELECT min(date), max(date) FROM daily_bars").fetchone() == (FLOOR, LAST)
    stock = client.get("/api/stocks/AAA/bars", params={"range": "5Y"}).json()
    assert [(b["date"], b["close"]) for b in stock["bars"]] == [
        (OLD.isoformat(), 30),
        (FIRST.isoformat(), 40),
        (LAST.isoformat(), 100),
    ]
    assert con.execute("SELECT last_close FROM metrics_latest WHERE symbol = 'AAA'").fetchone() == (
        100,
    )
    assert con.execute("SELECT date FROM market_mood").fetchall() == []
    assert con.execute("SELECT symbol FROM scores_latest").fetchall() == [("AAA",)]
    for table, rows in before.items():
        assert con.execute(f"SELECT * FROM {table}").fetchall() == rows

    history_source.calls.clear()
    assert client.post(HISTORY, json={"years": 5}).json()["started"]
    assert wait_idle(client)["last_error"] is None
    assert history_source.calls == []

    assert client.post("/api/refresh").json()["started"]
    assert wait_idle(client)["last_error"] is None
    assert con.execute("SELECT min(date), max(date) FROM daily_bars").fetchone() == (FLOOR, TODAY)
    assert client.get(STATUS).json()["history_start"] == OLD.isoformat()


def test_longer_history_checks_only_dates_before_previous_coverage(history_client, history_source):
    assert history_client.post(HISTORY, json={"years": 1}).json()["started"]
    assert wait_idle(history_client)["history_start"] == FIRST.isoformat()
    history_source.calls.clear()

    assert history_client.post(HISTORY, json={"years": 5}).json()["started"]
    assert wait_idle(history_client)["history_start"] == OLD.isoformat()
    assert set(history_source.calls) == {
        (symbol, FLOOR, date(2025, 11, 19)) for symbol in ("AAA", "BBB", "Nifty 50")
    }


def test_history_start_is_null_without_equity_bars(history_client, con):
    con.execute("DELETE FROM daily_bars WHERE symbol <> 'Nifty 50'")
    assert history_client.get(STATUS).json()["history_start"] is None


@pytest.mark.parametrize("value", [0, 6, True, "3", 1.5, None])
def test_history_api_rejects_invalid_years(history_client, value):
    assert history_client.post(HISTORY, json={"years": value}).status_code == 422


def test_history_and_daily_refresh_share_the_lock_and_write_guard(history_client, history_source):
    client = history_client
    assert (
        client.post(
            HISTORY, json={"years": 5}, headers={"Origin": "https://example.com"}
        ).status_code
        == 403
    )
    gate = Event()
    fetching = Event()

    def pause_history(symbol):
        fetching.set()
        gate.wait(10)

    history_source.before_history = pause_history
    try:
        assert client.post(HISTORY, json={"years": 5}).json()["started"]
        assert fetching.wait(10)
        status = client.get(STATUS).json()
        assert status["state"] == "running" and status["kind"] == "history"
        assert status["done"] == 0 and status["remaining"] == status["total"] == 3
        assert client.post("/api/refresh").json()["started"] is False
        assert client.post(HISTORY, json={"years": 5}).json()["started"] is False
    finally:
        gate.set()
        wait_idle(client)

    gate.clear()
    history_source.before_listing = lambda: gate.wait(10)
    try:
        assert client.post("/api/refresh").json()["started"]
        assert client.post(HISTORY, json={"years": 5}).json()["started"] is False
    finally:
        gate.set()
        wait_idle(client)


@pytest.fixture
def history_cli(monkeypatch, tmp_path, con, history_source):
    monkeypatch.setattr(cli, "load_cli_config", lambda: Config(data_dir=tmp_path))
    monkeypatch.setattr(cli, "open_cli_store", lambda path: con.cursor())
    monkeypatch.setattr(
        cli,
        "make_refresher",
        lambda config, store: Refresher(store, history_source, workers=1, today=lambda: TODAY),
    )
    return ["update", "--history", "5"]


def test_history_cli_rolls_back_a_failed_stock(
    history_cli, history_source, con, seed, monkeypatch, capsys
):
    seed.adjustment_factors("AAA", {LAST: 0.25})
    con.execute(
        "INSERT INTO corporate_actions (symbol, ex_date, kind, purpose)"
        " VALUES ('AAA', ?, 'other', 'existing')",
        [LAST],
    )
    old_actions = con.execute("SELECT * FROM corporate_actions").fetchall()
    fetch_actions = history_source.fetch_corporate_actions

    def invalid_split(symbol, start, end):
        return [
            replace(action, adjustment_factor=0) for action in fetch_actions(symbol, start, end)
        ]

    monkeypatch.setattr(history_source, "fetch_corporate_actions", invalid_split)
    with pytest.raises(SystemExit, match="History download failed: .*AAA"):
        cli.main(history_cli)
    assert "history: 3 of 3 steps done, 1 failed" in capsys.readouterr().out
    assert con.execute(
        "SELECT min(date), max(date) FROM daily_bars WHERE symbol = 'AAA'"
    ).fetchone() == (FIRST, LAST)
    assert con.execute("SELECT * FROM corporate_actions").fetchall() == old_actions
    assert con.execute("SELECT factor FROM adjustment_factors WHERE symbol = 'AAA'").fetchall() == [
        (0.25,)
    ]

    history_source.calls.clear()
    monkeypatch.setattr(history_source, "fetch_corporate_actions", fetch_actions)
    cli.main(history_cli)
    assert [call[0] for call in history_source.calls] == ["AAA"]
    assert "History download finished" in capsys.readouterr().out


def test_history_cli_resumes_after_an_interruption(history_cli, history_source, con):
    def interrupt(symbol):
        if symbol != "BBB":
            return
        with con.cursor() as cursor:
            deadline = monotonic() + 10
            while monotonic() < deadline:
                if cursor.execute(
                    "SELECT 1 FROM daily_bars WHERE symbol = 'AAA' AND date = ?", [OLD]
                ).fetchone():
                    raise KeyboardInterrupt
                sleep(0.01)
        pytest.fail("first stock did not commit before interruption")

    history_source.before_history = interrupt
    with pytest.raises(KeyboardInterrupt):
        cli.main(history_cli)
    history_source.before_history = lambda symbol: None
    history_source.calls.clear()

    cli.main(history_cli)
    assert "BBB" in {call[0] for call in history_source.calls}
    assert "AAA" not in {call[0] for call in history_source.calls}
    assert con.execute("SELECT kind, status FROM refresh_runs ORDER BY id").fetchall() == [
        ("history", "interrupted"),
        ("history", "success"),
    ]


@pytest.mark.parametrize("args", [("0",), ("6",), ("1.5",), ("3", "--fundamentals")])
def test_history_cli_rejects_bad_arguments(args, capsys):
    with pytest.raises(SystemExit) as error:
        cli.main(["update", "--history", *args])
    assert error.value.code == 2
    assert "--history" in capsys.readouterr().err
