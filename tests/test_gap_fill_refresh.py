import json
from datetime import date, timedelta

import pytest

from opentickertx.fake_source import FakeMarketSource
from opentickertx.gap_fill import REQUEST_MARGIN
from opentickertx.refresh import GAP_FILL_GIVE_UP, Refresher
from opentickertx.source import Bar, HistoryRateLimitError

TODAY = date(2026, 11, 20)


def day(n):
    return date(2026, 10, 1) + timedelta(days=n)


def nse_row(n, close=100, source="nse"):
    return {
        "date": day(n).isoformat(),
        "open": close,
        "high": close,
        "low": close,
        "close": close,
        "prev_close": close,
        "volume": 100,
        "source": source,
    }


def yahoo_row(symbol, n, close=100, volume=200):
    return Bar(symbol, day(n), close, close, close, close, None, volume, source="yahoo")


def source(tmp_path, **fixtures):
    for name, data in fixtures.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
    return FakeMarketSource(tmp_path)


def seed_gaps(con, seed, *symbols):
    seed.instruments(*symbols)
    con.execute("INSERT INTO instruments (symbol, is_index) VALUES ('Nifty 50', true)")
    seed.daily_bars("Nifty 50", [nse_row(n) for n in range(3)])
    for symbol in symbols:
        seed.daily_bars(symbol, [nse_row(0), nse_row(2)])


def keep_order(candidates):
    """Ask in symbol order, so a test can say who is asked first."""


def coverage(con):
    return con.execute("SELECT * FROM gap_fill_coverage ORDER BY symbol").fetchall()


def test_backfill_recovers_bond_only_days_across_split_and_recomputes_metrics(con, tmp_path):
    # The market adapter already discarded NSE's bonds on days 2 and 3.
    market = source(
        tmp_path,
        instruments=[{"symbol": "AAA"}],
        bars={
            "AAA": [nse_row(n, 200 if n < 3 else 100) for n in range(22) if n not in (2, 3, 9, 10)]
        },
        index_bars={"Nifty 50": [nse_row(n) for n in range(22) if n != 9]},
        corporate_actions=[
            {
                "symbol": "AAA",
                "ex_date": day(3).isoformat(),
                "kind": "split",
                "adjustment_factor": 0.5,
            }
        ],
    )
    asked = []
    during_fetch = []

    def fetch(symbol, start, end):
        asked.append((symbol, start, end))
        during_fetch.append(
            con.execute(
                "SELECT sma_20, is_fund FROM metrics_latest JOIN instruments USING (symbol)"
            ).fetchone()
        )
        return [yahoo_row(symbol, n, volume=0 if n == 10 else 200) for n in range(-1, 23)]

    refresher = Refresher(
        con, market, today=lambda: TODAY, fund_check=lambda _: True, share_history=fetch
    )
    assert refresher.run(), refresher.status()["last_error"]
    assert during_fetch == [None]
    assert con.execute("SELECT sma_20 FROM metrics_latest").fetchone() == (100,)
    assert con.execute(
        "SELECT date, close, prev_close, volume, turnover FROM daily_bars"
        " WHERE symbol = 'AAA' AND source = 'yahoo' ORDER BY date"
    ).fetchall() == [(day(2), 200, 200, 100, 20000), (day(3), 100, 100, 200, 20000)]
    assert coverage(con) == [("AAA", day(0), day(21))]

    assert refresher.run()
    assert asked == [("AAA", day(2) - REQUEST_MARGIN, day(10) + REQUEST_MARGIN)]


def count_metric_builds(monkeypatch):
    builds = []
    original = Refresher._write_metrics

    def counting(self, cur):
        builds.append(1)
        original(self, cur)

    monkeypatch.setattr(Refresher, "_write_metrics", counting)
    return builds


def test_update_with_gap_fill_builds_metrics_once(con, seed, tmp_path, monkeypatch):
    seed_gaps(con, seed, "AAA")
    builds = count_metric_builds(monkeypatch)

    def fetch(symbol, start, end):
        return [yahoo_row(symbol, n) for n in range(3)]

    refresher = Refresher(con, source(tmp_path), today=lambda: TODAY, share_history=fetch)
    assert refresher.run()
    assert len(builds) == 1
    assert con.execute("SELECT count(*) FROM metrics_latest").fetchone() == (1,)


@pytest.mark.parametrize("error", [HistoryRateLimitError("rate limit"), OSError("offline")])
def test_metrics_exist_when_gap_fill_fails(con, seed, tmp_path, monkeypatch, error):
    seed_gaps(con, seed, "AAA")
    builds = count_metric_builds(monkeypatch)

    def fetch(symbol, start, end):
        raise error

    refresher = Refresher(con, source(tmp_path), today=lambda: TODAY, share_history=fetch)
    assert refresher.run()
    assert len(builds) == 1
    assert con.execute("SELECT count(*) FROM metrics_latest").fetchone() == (1,)


def test_a_failed_metrics_build_still_fails_the_run(con, seed, tmp_path, monkeypatch):
    seed_gaps(con, seed, "AAA")

    def broken(self, cur):
        raise RuntimeError("no metrics")

    monkeypatch.setattr(Refresher, "_write_metrics", broken)
    refresher = Refresher(con, source(tmp_path), today=lambda: TODAY, share_history=lambda *_: [])
    assert refresher.run() is False
    assert "no metrics" in refresher.status()["last_error"]


def test_refused_stretch_is_logged_and_retried_while_other_stretch_is_filled(
    con, seed, tmp_path, caplog
):
    seed.instruments("AAA")
    con.execute("INSERT INTO instruments (symbol, is_index) VALUES ('Nifty 50', true)")
    con.execute("UPDATE instruments SET active = false, is_fund = true WHERE symbol = 'AAA'")
    seed.daily_bars("Nifty 50", [nse_row(n) for n in range(30)])
    seed.daily_bars("AAA", [nse_row(n) for n in range(30) if n not in (5, 25, 26)])
    asked = []

    def fetch(symbol, start, end):
        asked.append((symbol, start, end))
        return [yahoo_row(symbol, n, close=90 if n == 24 else 100) for n in range(30)]

    refresher = Refresher(con, source(tmp_path), today=lambda: TODAY, share_history=fetch)
    assert refresher.run()
    assert coverage(con) == []
    assert con.execute("SELECT date FROM daily_bars WHERE source = 'yahoo'").fetchall() == [
        (day(5),)
    ]
    assert f"AAA from {day(25)} to {day(26)}: close differs on {day(24)}" in caplog.text

    assert refresher.run()
    assert asked == [
        ("AAA", day(5) - REQUEST_MARGIN, day(26) + REQUEST_MARGIN),
        ("AAA", day(25) - REQUEST_MARGIN, day(26) + REQUEST_MARGIN),
    ]


@pytest.mark.parametrize("error", [HistoryRateLimitError("rate limit"), OSError("offline")])
def test_request_failure_leaves_refresh_successful_and_rate_limit_stops_immediately(
    con, seed, tmp_path, error
):
    seed_gaps(con, seed, "AAA", "BBB")
    asked = []
    progress = []

    def fetch(symbol, start, end):
        asked.append(symbol)
        progress.append(refresher.status())
        if symbol == "AAA":
            raise error
        return [yahoo_row(symbol, n) for n in range(3)]

    refresher = Refresher(
        con, source(tmp_path), today=lambda: TODAY, share_history=fetch, shuffle=keep_order
    )
    assert refresher.run()
    assert refresher.status()["last_error"] is None
    assert progress[0]["kind"] == "gaps" and progress[0]["remaining"] == 2
    if isinstance(error, HistoryRateLimitError):
        assert asked == ["AAA"]
        assert coverage(con) == []
    else:
        assert asked == ["AAA", "BBB"]
        assert progress[1]["done"] == progress[1]["errors"] == 1
        assert coverage(con) == [("BBB", day(0), day(2))]


def test_twenty_consecutive_failed_requests_stop_gap_fill(con, seed, tmp_path):
    symbols = [f"S{n:02d}" for n in range(2 * GAP_FILL_GIVE_UP + 1)]
    seed_gaps(con, seed, *symbols)
    succeeds = symbols[GAP_FILL_GIVE_UP - 1]
    asked = []

    def fetch(symbol, start, end):
        asked.append(symbol)
        if symbol == succeeds:
            return [yahoo_row(symbol, n) for n in range(3)]
        raise OSError("offline")

    refresher = Refresher(
        con, source(tmp_path), today=lambda: TODAY, share_history=fetch, shuffle=keep_order
    )
    assert refresher.run()
    assert asked == symbols[:-1]
    assert coverage(con) == [(succeeds, day(0), day(2))]


def test_symbols_yahoo_cannot_answer_do_not_block_the_same_stock_every_run(con, seed, tmp_path):
    unknown = [f"S{n:02d}" for n in range(GAP_FILL_GIVE_UP)]
    seed_gaps(con, seed, *unknown, "ZZZ")

    def fetch(symbol, start, end):
        if symbol != "ZZZ":
            raise OSError("no timezone found")
        return [yahoo_row(symbol, n) for n in range(3)]

    # In symbol order the failures come first and stop the fill before ZZZ. A new order reaches it.
    orders = iter([keep_order, list.reverse])
    refresher = Refresher(
        con,
        source(tmp_path),
        today=lambda: TODAY,
        share_history=fetch,
        shuffle=lambda candidates: next(orders)(candidates),
    )
    assert refresher.run()
    assert coverage(con) == []
    assert refresher.run()
    assert coverage(con) == [("ZZZ", day(0), day(2))]


def test_history_download_makes_earlier_gaps_eligible(con, seed, tmp_path):
    seed.instruments("AAA")
    con.execute("INSERT INTO instruments (symbol, is_index) VALUES ('Nifty 50', true)")
    seed.daily_bars("AAA", [nse_row(4), nse_row(6)])
    seed.daily_bars("Nifty 50", [nse_row(n) for n in (4, 5, 6)])
    market = source(
        tmp_path,
        bars={"AAA": [nse_row(0), nse_row(2)]},
        index_bars={"Nifty 50": [nse_row(n, source="yahoo") for n in range(4)]},
    )
    asked = []

    def fetch(symbol, start, end):
        asked.append((start, end))
        return [yahoo_row(symbol, n, volume=0 if n == 5 else 200) for n in range(7)]

    refresher = Refresher(con, market, today=lambda: TODAY, share_history=fetch)
    assert refresher.run(), refresher.status()["last_error"]
    assert coverage(con) == [("AAA", day(4), day(6))]
    assert refresher.run(history_years=1)
    assert coverage(con) == [("AAA", day(0), day(6))]
    assert refresher.run()
    assert asked == [
        (day(5) - REQUEST_MARGIN, day(5) + REQUEST_MARGIN),
        (day(1) - REQUEST_MARGIN, day(3) + REQUEST_MARGIN),
    ]
    assert con.execute(
        "SELECT date FROM daily_bars WHERE symbol = 'AAA' AND source = 'yahoo' ORDER BY date"
    ).fetchall() == [(day(1),), (day(3),)]
