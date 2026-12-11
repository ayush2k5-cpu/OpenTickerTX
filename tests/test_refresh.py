import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from opentickertx.api import create_app
from opentickertx.fake_source import FakeMarketSource
from opentickertx.mood import load_inputs
from opentickertx.refresh import INDEX_NAMES, Refresher
from opentickertx.source import Bar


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
    return Refresher(con, source, today=lambda: TODAY, sleep=lambda s: None, **kw)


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


def test_update_prints_a_timing_line_for_each_phase(con, spy, capsys):
    assert refresher(con, spy).run()

    line = next(x for x in capsys.readouterr().out.splitlines() if x.startswith("Timing: "))
    for phase in ("stock list sync", "fetching and saving", "metrics", "mood", "scores"):
        assert phase in line


def test_second_run_fetches_nothing_new(con, spy):
    refresher(con, spy).run()
    spy.calls.clear()

    assert refresher(con, spy).run()

    assert spy.calls.count("list") == 1
    assert not [c for c in spy.calls if c.startswith("history")]
    assert spy.calls.count("bulk") == 1
    assert con.execute("SELECT count(*) FROM daily_bars").fetchone()[0] == 40
    last = con.execute("SELECT kind, status, rows FROM refresh_runs ORDER BY id DESC").fetchone()
    assert last == ("update", "success", 0)


def test_update_takes_the_new_day_in_bulk_without_history(con, spy, source_dir, web_dist):
    refresher(con, spy).run()
    con.execute("DELETE FROM daily_bars WHERE date = ?", [TODAY])
    spy.calls.clear()
    updated = bars(DAYS)
    updated[-1]["turnover"] = updated[-1]["close"] * updated[-1]["volume"]
    (source_dir / "bars.json").write_text(
        json.dumps({"AAA": updated, "BBB": bars(DAYS), "CCC": bars(DAYS)})
    )
    r = refresher(con, spy)

    assert r.run()

    assert count(con, "AAA") == 10
    assert not [c for c in spy.calls if c.startswith("history")]
    turnover = con.execute(
        "SELECT turnover FROM daily_bars WHERE symbol = 'AAA' AND date = ?", [TODAY]
    ).fetchone()[0]
    assert turnover == 20180.0
    with TestClient(create_app(con, web_dist, r), base_url="http://127.0.0.1") as client:
        overview = client.get("/api/market/overview").json()
    assert [(row["symbol"], row["turnover"]) for row in overview["most_active_by_turnover"]] == [
        ("AAA", turnover)
    ]
    assert load_inputs(con)["turnover"][TODAY] == turnover


def test_update_adds_new_listing_and_preserves_existing_metadata(con, spy, source_dir):
    r = refresher(con, spy)
    assert r.run()
    listing = [
        {"symbol": s, "name": f"Live {s}", "series": "BE"} for s in ("AAA", "BBB", "CCC", "NEW")
    ]
    (source_dir / "instruments.json").write_text(json.dumps(listing))
    (source_dir / "bars.json").write_text(json.dumps({"NEW": bars(DAYS[-2:])}))

    assert r.run()

    assert con.execute(
        "SELECT symbol, name, series, active FROM instruments"
        " WHERE symbol IN ('AAA', 'NEW') ORDER BY symbol"
    ).fetchall() == [("AAA", "AAA", "EQ", True), ("NEW", "Live NEW", "BE", True)]
    assert count(con, "NEW") == 2


def test_update_deactivates_missing_symbol_and_reactivates_it_when_listed(con, spy, source_dir):
    r = refresher(con, spy)
    assert r.run()
    instruments = source_dir / "instruments.json"
    original = instruments.read_text()
    instruments.write_text(
        json.dumps([row for row in json.loads(original) if row["symbol"] != "BBB"])
    )

    assert r.run()
    assert con.execute("SELECT active FROM instruments WHERE symbol = 'BBB'").fetchone() == (False,)

    instruments.write_text(original)
    assert r.run()
    assert con.execute("SELECT active FROM instruments WHERE symbol = 'BBB'").fetchone() == (True,)
    assert count(con, "BBB") == 10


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


@pytest.mark.parametrize("step_failure", [False, True])
def test_refresh_sanitizes_and_caps_stored_error(con, spy, monkeypatch, step_failure):
    def fail(*args):
        raise ConnectionError("bad\x00\n\r\t data\x1b\x7f\x85 " + "x" * 600)

    if step_failure:
        original = spy.fetch_bars
        monkeypatch.setattr(
            spy,
            "fetch_bars",
            lambda symbol, *args: fail() if symbol == "AAA" else original(symbol, *args),
        )
    else:
        monkeypatch.setattr(spy, "list_instruments", fail)

    assert refresher(con, spy).run() is False

    error = con.execute("SELECT error FROM refresh_runs").fetchone()[0]
    assert "bad\t data " in error
    assert len(error) == 500
    assert not any(c in error for c in "\x00\n\r\x1b\x7f\x85")


def test_empty_history_keeps_listed_symbol_active_and_retries_on_update(con, spy, source_dir):
    original = (source_dir / "bars.json").read_text()
    (source_dir / "bars.json").write_text(json.dumps({"AAA": bars(DAYS)}))
    r = refresher(con, spy)
    assert r.run()

    assert con.execute("SELECT active FROM instruments WHERE symbol = 'BBB'").fetchone() == (True,)
    assert count(con, "BBB") == 0
    assert not refresher(con, spy).needs_backfill()
    spy.calls.clear()
    (source_dir / "bars.json").write_text(original)
    assert r.run()
    assert spy.calls.count("history:BBB") == 1
    assert count(con, "BBB") == 10


def test_empty_listing_does_not_deactivate_stored_stocks(con, spy):
    r = refresher(con, spy)
    assert r.run()
    spy.list_instruments = lambda: []

    r.run()

    inactive = con.execute("SELECT count(*) FROM instruments WHERE NOT is_index AND NOT active")
    assert inactive.fetchone() == (0,)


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
        ", (now(), 'update', 'running'), (now(), 'fundamentals', 'running')"
    )

    refresher(con, spy).run()

    assert con.execute(
        "SELECT kind, status, finished IS NULL FROM refresh_runs ORDER BY id LIMIT 3"
    ).fetchall() == [
        ("backfill", "interrupted", False),
        ("update", "interrupted", False),
        ("fundamentals", "running", True),
    ]


def test_refresh_endpoints(con, spy, web_dist):
    r = refresher(con, spy)
    client = TestClient(create_app(con, web_dist, r), base_url="http://127.0.0.1")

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
    client = TestClient(create_app(con, web_dist, r), base_url="http://127.0.0.1")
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


def many_symbols(source_dir, n: int) -> list[str]:
    symbols = [f"S{i:03d}" for i in range(n)]
    (source_dir / "instruments.json").write_text(
        json.dumps([{"symbol": s, "name": s, "series": "EQ"} for s in symbols])
    )
    (source_dir / "bars.json").write_text(json.dumps({s: bars(DAYS) for s in symbols}))
    return symbols


def test_flaky_step_is_retried_and_counted_as_retried(con, spy, capsys):
    real = spy.fetch_bars
    tries = {"BBB": 0}

    def flaky(symbol, start, end):
        if symbol == "BBB":
            tries["BBB"] += 1
            if tries["BBB"] < 3:
                raise ConnectionError("blip")
        return real(symbol, start, end)

    spy.fetch_bars = flaky
    r = refresher(con, spy)

    assert r.run()

    assert tries["BBB"] == 3 and count(con, "BBB") == 10
    assert r._progress["retried"] == 1 and r._progress["errors"] == 0  # noqa: SLF001
    assert "summary: 11 ok, 1 retried, 0 failed. Failed: none" in capsys.readouterr().out


def test_step_failing_all_attempts_is_counted_and_named(con, spy, capsys):
    spy.fail = {"BBB"}
    r = refresher(con, spy)

    assert r.run() is False

    assert spy.calls.count("history:BBB") == 3
    out = capsys.readouterr().out
    assert "summary: 11 ok, 0 retried, 1 failed. Failed: BBB" in out
    assert "12 of 12 steps done, 1 failed (8.3%), 0 retried" in out


def test_too_many_failures_stop_the_run_early(con, spy, source_dir):
    symbols = many_symbols(source_dir, 200)
    spy.fail = set(symbols[::2])
    r = refresher(con, spy, workers=1)

    assert r.run() is False

    assert r._progress["done"] < 209  # noqa: SLF001
    status, error = con.execute("SELECT status, error FROM refresh_runs").fetchone()
    assert status == "failed" and "stopped early" in error
    assert error.count("source dropped") == 3
    assert con.execute("SELECT count(*) FROM metrics_latest").fetchone()[0] == 0
    assert con.execute("SELECT count(DISTINCT symbol) FROM daily_bars").fetchone()[0] < 200


def test_few_failures_do_not_stop_the_run(con, spy, source_dir):
    symbols = many_symbols(source_dir, 100)
    spy.fail = set(symbols[:5])
    r = refresher(con, spy, workers=1)

    assert r.run() is False

    error = con.execute("SELECT error FROM refresh_runs").fetchone()[0]
    assert "stopped early" not in error and error.startswith("5 of ")
    assert con.execute("SELECT count(DISTINCT symbol) FROM daily_bars").fetchone()[0] >= 95


def test_status_reports_counts_while_running(con, spy):
    r = refresher(con, spy)
    r._progress.update(kind="backfill", done=40, total=100, errors=2, retried=3)  # noqa: SLF001
    r._lock.acquire()  # noqa: SLF001
    try:
        s = r.status()
    finally:
        r._lock.release()  # noqa: SLF001

    assert (s["done"], s["total"], s["remaining"], s["errors"], s["retried"]) == (40, 100, 60, 2, 3)
    assert s["failure_percent"] == 5.0
    assert "40 of 100 steps done, 2 failed (5.0%), 3 retried" in s["progress"]


def test_update_runs_on_the_stored_list_when_the_list_fetch_fails(con, spy, monkeypatch):
    refresher(con, spy).run()
    con.execute("DELETE FROM daily_bars WHERE date = ?", [TODAY])

    def unavailable():
        raise RuntimeError("No allstocks data")

    monkeypatch.setattr(spy, "list_instruments", unavailable)

    assert refresher(con, spy).run()

    assert [count(con, s) for s in ("AAA", "BBB", "CCC")] == [10, 10, 10]
    assert con.execute("SELECT bool_and(active) FROM instruments").fetchone() == (True,)


def newest_bar(symbol, close):
    return Bar(symbol, TODAY, close, close, close, close, None, 100)


def drop_newest_day(con, spy):
    refresher(con, spy).run()
    con.execute("DELETE FROM daily_bars WHERE date = ?", [TODAY])
    spy.calls.clear()


def stored_close(con, symbol):
    return con.execute(
        "SELECT arg_max(close, date) FROM daily_bars WHERE symbol = ?", [symbol]
    ).fetchone()[0]


def test_daily_file_replaces_the_bulk_quotes(con, spy):
    drop_newest_day(con, spy)
    price = stored_close(con, "AAA")
    files = {TODAY: [newest_bar(s, price) for s in ("AAA", "BBB", "CCC")]}

    assert refresher(con, spy, day_file=files.get).run()

    assert [count(con, s) for s in ("AAA", "BBB", "CCC")] == [10, 10, 10]
    assert "bulk" not in spy.calls


def test_unreadable_daily_file_falls_back_to_bulk_quotes(con, spy):
    drop_newest_day(con, spy)

    def broken(day):
        raise ConnectionError("blocked")

    assert refresher(con, spy, day_file=broken).run()

    assert "bulk" in spy.calls
    assert count(con, "AAA") == 10


@pytest.fixture
def unchecked_update(con, spy, monkeypatch):
    drop_newest_day(con, spy)
    price = stored_close(con, "AAA")
    files = {TODAY: [newest_bar("AAA", price * 1.1), newest_bar("BBB", price * 0.5)]}

    def down(*args):
        raise ConnectionError("down")

    r = refresher(con, spy, day_file=files.get)
    with monkeypatch.context() as patch:
        patch.setattr(spy, "fetch_corporate_actions", down)
        assert r.run()
    return r


def test_without_corporate_actions_only_a_large_move_is_held_back(con, spy, unchecked_update):
    assert (count(con, "AAA"), count(con, "BBB")) == (10, 9)
    expected = {"unchecked": 3, "held": 1}
    assert unchecked_update.status()["price_action_check"] == expected

    restarted = refresher(con, spy)
    assert restarted.status()["price_action_check"] == expected
    assert restarted.run()
    assert restarted.status()["price_action_check"] is None


def test_update_stopped_early_keeps_unchecked_counts(con, spy, unchecked_update, monkeypatch):
    def down(*args):
        raise ConnectionError("down")

    expected = unchecked_update.status()["price_action_check"]
    monkeypatch.setattr(spy, "fetch_latest_bars", down)
    monkeypatch.setattr("opentickertx.refresh.ABORT_MIN_STEPS", 1)
    monkeypatch.setattr("opentickertx.refresh.ABORT_FAILURE_RATIO", 0)

    r = refresher(con, spy)
    assert not r.run()
    assert "stopped early" in r.status()["last_error"]
    assert r.status()["price_action_check"] == expected
