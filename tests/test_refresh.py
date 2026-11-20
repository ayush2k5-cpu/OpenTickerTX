import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from opentickertx.api import create_app
from opentickertx.fake_source import FakeMarketSource
from opentickertx.refresh import INDEX_NAMES, Refresher


def weekdays(start: date, n: int) -> list[date]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def bars(days: list[date]) -> list[dict]:
    return [
        {
            "date": d.isoformat(),
            "open": 10.0,
            "high": 12.0,
            "low": 9.0,
            "close": 11.0 + i,
            "prev_close": 10.0,
            "volume": 1000 + i,
        }
        for i, d in enumerate(days)
    ]


DAYS = weekdays(date(2026, 11, 2), 10)  # Mon 2 Nov .. Fri 13 Nov
TODAY = DAYS[-1]


class Spy(FakeMarketSource):
    """Fake source that counts calls and can fail named symbols."""

    def __init__(self, fixture_dir):
        super().__init__(fixture_dir)
        self.calls: list[str] = []
        self.fail: set[str] = set()

    def fetch_bars(self, symbol, start, end):
        self.calls.append(f"history:{symbol}")
        if symbol in self.fail:
            raise ConnectionError("source dropped")
        return super().fetch_bars(symbol, start, end)

    def fetch_index_bars(self, index, start, end):
        self.calls.append(f"index:{index}")
        return super().fetch_index_bars(index, start, end)

    def fetch_latest_bars(self, symbols):
        self.calls.append("bulk")
        return super().fetch_latest_bars(symbols)

    def list_instruments(self):
        self.calls.append("list")
        return super().list_instruments()


@pytest.fixture
def source_dir(tmp_path):
    d = tmp_path / "src"
    d.mkdir()
    (d / "instruments.json").write_text(
        json.dumps([{"symbol": s, "name": s, "series": "EQ"} for s in ("AAA", "BBB", "CCC")])
    )
    (d / "bars.json").write_text(
        json.dumps({"AAA": bars(DAYS), "BBB": bars(DAYS), "CCC": bars(DAYS)})
    )
    (d / "index_bars.json").write_text(json.dumps({"Nifty 50": bars(DAYS)}))
    return d


@pytest.fixture
def spy(source_dir):
    return Spy(source_dir)


def refresher(con, source, **kw) -> Refresher:
    return Refresher(con, source, today=lambda: TODAY, **kw)


def count(con, symbol: str) -> int:
    return con.execute("SELECT count(*) FROM daily_bars WHERE symbol = ?", [symbol]).fetchone()[0]


def test_first_run_backfills_equities_and_indices(con, spy):
    assert refresher(con, spy).run()

    assert [count(con, s) for s in ("AAA", "BBB", "CCC")] == [10, 10, 10]
    assert count(con, "Nifty 50") == 10
    flags = dict(con.execute("SELECT symbol, is_index FROM instruments").fetchall())
    assert flags["AAA"] is False and flags["Nifty 50"] is True
    assert set(INDEX_NAMES) <= set(flags)
    run = con.execute("SELECT kind, status, rows, error FROM refresh_runs").fetchall()
    assert run == [("backfill", "success", 40, None)]


def test_second_run_fetches_nothing_new(con, spy):
    refresher(con, spy).run()
    spy.calls.clear()

    assert refresher(con, spy).run()

    assert "list" not in spy.calls and not [c for c in spy.calls if c.startswith("history")]
    assert spy.calls.count("bulk") == 1
    assert con.execute("SELECT count(*) FROM daily_bars").fetchone()[0] == 40
    last = con.execute("SELECT kind, status, rows FROM refresh_runs ORDER BY id DESC").fetchone()
    assert last == ("update", "success", 0)


def test_update_takes_the_new_day_in_bulk_without_history(con, spy, source_dir):
    refresher(con, spy).run()
    con.execute("DELETE FROM daily_bars WHERE date = ?", [TODAY])
    spy.calls.clear()

    assert refresher(con, spy).run()

    assert count(con, "AAA") == 10
    assert not [c for c in spy.calls if c.startswith("history")]


def test_gap_longer_than_a_day_falls_back_to_history(con, spy):
    refresher(con, spy).run()
    con.execute("DELETE FROM daily_bars WHERE symbol = 'AAA' AND date >= ?", [DAYS[5]])
    spy.calls.clear()

    assert refresher(con, spy).run()

    assert count(con, "AAA") == 10
    assert spy.calls.count("history:AAA") == 1
    assert "history:BBB" not in spy.calls


def test_empty_gap_fill_fails_the_run_and_is_retried_next_time(con, spy, monkeypatch):
    refresher(con, spy).run()
    con.execute("DELETE FROM daily_bars WHERE symbol = 'AAA' AND date >= ?", [DAYS[5]])
    real = Spy.fetch_bars
    monkeypatch.setattr(
        Spy, "fetch_bars", lambda self, s, a, b: [] if s == "AAA" else real(self, s, a, b)
    )

    assert not refresher(con, spy).run()

    status, error = con.execute(
        "SELECT status, error FROM refresh_runs ORDER BY id DESC"
    ).fetchone()
    assert status == "failed" and "AAA" in error and "no history returned" in error
    active = con.execute("SELECT active FROM instruments WHERE symbol = 'AAA'").fetchone()[0]
    assert active is True

    monkeypatch.setattr(Spy, "fetch_bars", real)
    assert refresher(con, spy).run()
    assert count(con, "AAA") == 10


def test_mid_run_failure_keeps_good_data_and_resumes(con, spy):
    spy.fail = {"BBB"}
    r = refresher(con, spy)

    assert r.run() is False

    assert [count(con, s) for s in ("AAA", "BBB", "CCC")] == [10, 0, 10]
    failed = con.execute("SELECT status, error FROM refresh_runs").fetchone()
    assert failed[0] == "failed" and "BBB" in failed[1]
    assert r.status()["last_error"] == failed[1]
    assert r.needs_backfill()

    spy.fail = set()
    spy.calls.clear()
    assert r.run()

    assert count(con, "BBB") == 10
    assert spy.calls.count("history:BBB") == 1
    assert "history:AAA" not in spy.calls and "history:CCC" not in spy.calls
    assert r.status()["last_error"] is None and r.status()["last_success"]
    assert not r.needs_backfill()


def test_failed_instrument_list_records_the_run_and_stores_nothing(con, spy):
    def boom():
        raise ConnectionError("no network")

    spy.list_instruments = boom
    r = refresher(con, spy)

    assert r.run() is False

    assert con.execute("SELECT count(*) FROM daily_bars").fetchone()[0] == 0
    assert "no network" in r.status()["last_error"]


def test_symbol_with_no_history_is_deactivated_and_not_retried(con, spy, source_dir):
    (source_dir / "bars.json").write_text(json.dumps({"AAA": bars(DAYS)}))
    r = refresher(con, spy)
    r.run()

    active = dict(con.execute("SELECT symbol, active FROM instruments").fetchall())
    assert active["AAA"] is True and active["BBB"] is False
    spy.calls.clear()
    r.run()
    assert "history:BBB" not in spy.calls


def test_backfill_depth_is_clamped_to_the_source_window(con, spy):
    seen = []
    original = spy.fetch_bars

    def record(symbol, start, end):
        seen.append(start)
        return original(symbol, start, end)

    spy.fetch_bars = record
    Refresher(con, spy, years=50, today=lambda: date(2026, 11, 20)).run()

    assert min(seen) == date(2021, 11, 22)


def test_interrupted_run_rows_are_closed_on_the_next_run(con, spy):
    con.execute(
        "INSERT INTO refresh_runs (started, kind, status) VALUES (now(), 'backfill', 'running')"
    )

    refresher(con, spy).run()

    assert con.execute("SELECT status FROM refresh_runs ORDER BY id").fetchall()[0] == (
        "interrupted",
    )


def test_refresh_endpoints(con, spy, web_dist):
    r = refresher(con, spy)
    client = TestClient(create_app(con, web_dist, r))

    idle = client.get("/api/refresh/status").json()
    assert idle["state"] == "idle" and idle["last_success"] is None and idle["last_error"] is None

    assert client.post("/api/refresh").json()["started"] is True
    r._lock.acquire()  # noqa: SLF001 - wait for the background run to release it
    r._lock.release()

    done = client.get("/api/refresh/status").json()
    assert done["state"] == "idle" and done["last_success"] and done["last_error"] is None
    assert client.get("/api/health").json()["data_as_of"] == TODAY.isoformat()


def test_trigger_is_refused_while_a_run_is_in_progress(con, spy, web_dist):
    r = refresher(con, spy)
    client = TestClient(create_app(con, web_dist, r))
    r._lock.acquire()  # noqa: SLF001 - pretend a run holds the lock

    body = client.post("/api/refresh").json()

    assert body["started"] is False and body["state"] == "running"
    r._lock.release()


def test_refresh_writes_one_metrics_row_per_equity_with_nulls_for_short_history(con, spy):
    refresher(con, spy).run()

    rows = con.execute(
        "SELECT symbol, as_of, last_close, sma_20, rsi_14 FROM metrics_latest ORDER BY symbol"
    ).fetchall()
    assert rows == [(s, TODAY, 20.0, None, None) for s in ("AAA", "BBB", "CCC")]
