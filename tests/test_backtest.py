"""HTTP examples for the monthly-swap rules in BacktestMaths.md."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Event

import pytest

from opentickertx.fake_source import FakeMarketSource
from opentickertx.refresh import Refresher
from opentickertx.routes import backtest as backtest_route
from opentickertx.routes.deps import get_con

SCREEN = {"conditions": [{"field": "last_close", "op": "gt", "value": 100}]}
SYMBOLS = ("AAA", "BBB", "CCC", "TINY", "Nifty 50")
# Date, raw closes from the worked example.
ROWS = [
    ("02-03", 120, 80, 200, 500, 1000),
    ("02-27", 132, 110, 190, 500, 1050),
    ("03-03", 132, 110, 180, 500, 1100),
    ("03-14", 99, 88, 144, 1500, 990),
    ("03-28", 90, 90, 90, 1500, 900),
    ("04-01", 99, 99, 108, 1500, 950),
    ("04-28", 150, 99, 100, 1500, 1000),
    ("05-02", 150, 99, 100, 1500, 1000),
    ("05-29", 180, 120, 100, 1500, 1100),
    ("06-02", 180, 120, 100, 1500, 1100),
    ("06-27", 99, 120, 100, 1500, 1150),
    ("07-01", 99, 120, 100, 1500, 1200),
    ("07-30", 110, 90, 130, 1500, 1150),
    ("08-01", 110, None, 130, 1500, 1100),
    ("08-28", 121, None, 156, 1500, 1210),
]


@pytest.fixture
def example(tmp_path, con):
    jan = [date(2025, 1, i) for i in range(1, 29) if date(2025, 1, i).weekday() < 5]
    rows = [(d.strftime("%m-%d"), *ROWS[0][1:]) for d in jan] + ROWS
    bars = {s: [] for s in SYMBOLS}
    for day, *closes in rows:
        for s, c in zip(SYMBOLS, closes, strict=True):
            if c is not None:
                bars[s].append(
                    {
                        "date": "2025-" + day,
                        "open": c,
                        "high": c,
                        "low": c,
                        "close": c,
                        "volume": 100_000,
                        "prev_close": None,
                        "turnover": 5_000_000 if s == "TINY" else 20_000_000,
                    }
                )
    files = {
        "index_bars.json": {"Nifty 50": bars.pop("Nifty 50")},
        "instruments.json": [{"symbol": s} for s in bars],
        "bars.json": bars,
        "corporate_actions.json": [
            {"symbol": "AAA", "ex_date": "2025-06-27", "kind": "split", "adjustment_factor": 0.5}
        ],
    }
    for name, value in files.items():
        (tmp_path / name).write_text(json.dumps(value))
    assert Refresher(con, FakeMarketSource(tmp_path), today=lambda: date(2025, 8, 28)).run()


def backtest(client, body=SCREEN):
    response = client.post("/api/backtest", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_concurrent_backtest_is_refused(client, example, monkeypatch):
    started = Event()
    finish = Event()
    run_backtest = backtest_route.run_backtest

    def paused_run(con, definition):
        started.set()
        assert finish.wait(10)
        return run_backtest(con, definition)

    monkeypatch.setattr(backtest_route, "run_backtest", paused_run)
    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(backtest, client)
        try:
            assert started.wait(10)
            second = client.post("/api/backtest", json=SCREEN)
            assert second.status_code == 409
            assert second.json()["detail"] == (
                "A backtest is already running. Try again when it finishes."
            )
        finally:
            finish.set()
        assert first.result(timeout=10)["periods"]


def test_failed_backtest_releases_lock(client, example, monkeypatch):
    def fail(con, definition):
        raise RuntimeError("Backtest failed")

    with monkeypatch.context() as patch:
        patch.setattr(backtest_route, "run_backtest", fail)
        with pytest.raises(RuntimeError, match="Backtest failed"):
            client.post("/api/backtest", json=SCREEN)

    assert backtest(client)["periods"]


def test_worked_example(client, example):
    result = backtest(client, {**SCREEN, "sort": {"field": "score"}, "limit": 1})
    assert result["dates"] == ["2025-" + r[0] for r in ROWS]
    assert (result["start"], result["end"]) == ("2025-02-03", "2025-08-28")
    expected = {
        "screen": [
            100,
            102.243750,
            99.583750,
            78.007271,
            66.389167,
            74.501093,
            74.501093,
            74.314840,
            89.177808,
            88.954864,
            93.402607,
            93.157981,
            69.868486,
            69.519143,
            79.947015,
        ],
        "average": [
            100,
            113.881250,
            112.177188,
            87.872130,
            74.784792,
            84.104846,
            96.470430,
            96.418828,
            109.664243,
            109.642167,
            113.296906,
            113.284723,
            119.368533,
            119.226927,
            137.110966,
        ],
        "nifty50": [100, 105, 110, 99, 90, 95, 100, 100, 110, 110, 115, 120, 115, 110, 121],
    }
    summary = result["summary"]
    for (line, values), gain, fall in zip(
        expected.items(),
        [-20.052985, 37.110966, 21],
        [35.067751, 34.330900, 18.181818],
        strict=True,
    ):
        assert result["series"][line] == pytest.approx(values, abs=0.00001)
        assert summary[line] == pytest.approx(
            {"total_gain_pct": gain, "worst_fall_pct": fall}, abs=0.00001
        )
    assert (summary["months_beat_average"], summary["months_total"], summary["median_held"]) == (
        2,
        6,
        1.5,
    )
    matches = [
        ["AAA", "CCC"],
        ["AAA", "BBB", "CCC"],
        [],
        ["AAA"],
        ["AAA", "BBB"],
        ["BBB"],
        ["AAA", "CCC"],
    ]
    signals = ["01-28", "02-27", "03-28", "04-28", "05-29", "06-27", "07-30"]
    trades = ["02-03", "03-03", "04-01", "05-02", "06-02", "07-01", "08-01"]
    for i, p in enumerate(result["periods"]):
        assert p == {
            "signal_date": "2025-" + signals[i],
            "trade_date": "2025-" + trades[i],
            "end_date": "2025-" + (trades + ["08-28"])[i + 1],
            "complete": i < 6,
            "symbols": matches[i],
            "count": len(matches[i]),
        }
    assert len(result["periods"]) == 7


def test_later_price_move_and_bonus_preserve_earlier_picks(client, example, con):
    before = backtest(client)
    con.execute("UPDATE daily_bars SET close = 900 WHERE date >= '2025-07-30' AND symbol = 'BBB'")
    con.execute("INSERT INTO adjustment_factors VALUES ('CCC', '2025-07-30', 0.125)")
    after = backtest(client)
    assert after["periods"][:-1] == before["periods"][:-1]
    assert after["series"]["screen"][:12] == before["series"]["screen"][:12]
    assert after["series"]["screen"][-1] != before["series"]["screen"][-1]


def test_floor_uses_raw_fallback_and_includes_unlisted(client, con, example):
    con.execute("UPDATE instruments SET active = false WHERE symbol = 'CCC'")
    con.execute("UPDATE daily_bars SET turnover = NULL, volume = 50000 WHERE symbol = 'CCC'")
    assert backtest(client)["periods"][0]["symbols"] == ["AAA", "CCC"]  # exactly one crore
    con.execute("UPDATE daily_bars SET volume = NULL WHERE symbol = 'CCC' AND date = '2025-01-01'")
    assert backtest(client)["periods"][0]["symbols"] == ["AAA"]


def test_split_while_suspended_applies_only_when_another_close_arrives(client, con, example):
    before = backtest(client)
    con.execute("INSERT INTO adjustment_factors VALUES ('BBB', '2025-07-31', 0.5)")
    assert backtest(client) == before
    # July 31 has no Nifty bar. Its stock close still determines the value at the August swap.
    con.execute("INSERT INTO daily_bars (symbol, date, close) VALUES ('BBB', '2025-07-31', 45)")
    assert backtest(client) == before
    con.execute("UPDATE daily_bars SET close = 50 WHERE symbol = 'BBB' AND date = '2025-07-31'")
    after = backtest(client)
    assert after["periods"] == before["periods"]
    assert after["series"]["screen"][:-2] == before["series"]["screen"][:-2]
    assert after["series"]["screen"][-2] > before["series"]["screen"][-2]


def test_latest_index_members_and_empty_part_period(client, con, example):
    con.execute("""INSERT INTO index_members VALUES
        ('Nifty 50', 'CCC', '2025-01-01'), ('Nifty 50', 'AAA', '2025-08-01')""")
    con.execute(
        "UPDATE daily_bars SET close = NULL WHERE date = '2025-08-28' AND symbol = 'Nifty 50'"
    )
    result = backtest(client, {**SCREEN, "universe": "nifty50"})
    assert result["periods"][0]["symbols"] == ["AAA"]
    last = result["periods"][-1]
    assert last["trade_date"] == last["end_date"] == result["end"] == "2025-08-01"
    assert last["complete"] is False


@pytest.mark.parametrize(
    ("body", "code", "fields"),
    [
        ({"universe": "watchlist"}, "watchlist", []),
        ({}, "no_conditions", []),
        (
            {
                "conditions": [
                    {"field": "pe", "op": "bad"},
                    {"field": "score"},
                    {"field": "unknown"},
                ]
            },
            "unsupported_fields",
            ["pe", "score"],
        ),
        ({"conditions": [{"field": "unknown", "op": "is_true"}]}, "invalid_screen", []),
        ({"conditions": [{"field": "last_close", "op": "bad"}]}, "invalid_screen", []),
        ({"conditions": [{"field": "last_close", "op": "gt"}]}, "invalid_screen", []),
        ({**SCREEN, "universe": "nifty500"}, "no_members", []),
        (SCREEN, "no_index_history", []),
    ],
)
def test_refusals_in_order(client, body, code, fields):
    response = client.post("/api/backtest", json=body)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == code and detail["fields"] == fields
    assert detail["message"] and all(f in detail["message"] for f in fields)


def test_funds_are_left_out_and_unchecked_symbols_are_counted(client, con, example):
    before = backtest(client)
    assert before["etf_unchecked"] == 4

    con.execute("UPDATE instruments SET is_fund = symbol = 'CCC' WHERE NOT is_index")
    after = backtest(client)

    assert after["etf_unchecked"] == 0
    assert any("CCC" in p["symbols"] for p in before["periods"])
    assert not any("CCC" in p["symbols"] for p in after["periods"])
    assert after["series"]["average"] != before["series"]["average"]


def test_five_complete_months_refused(client, con, example):
    con.execute("DELETE FROM daily_bars WHERE date >= '2025-08-01'")
    response = client.post("/api/backtest", json=SCREEN)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "short_history"


def test_commit_during_read_is_visible_only_to_the_next_run(client, con, example):
    before = backtest(client)
    reader = con.cursor()

    class ReadDuringCommit:
        committed = False

        def execute(self, *args):
            reader.execute(*args)
            return self

        def fetchall(self):
            rows = reader.fetchall()
            if not self.committed:
                con.execute("UPDATE daily_bars SET close = close * 3 WHERE symbol = 'BBB'")
                self.committed = True
            return rows

        def fetchmany(self, size):
            return reader.fetchmany(size)

    client.app.dependency_overrides[get_con] = ReadDuringCommit
    try:
        assert backtest(client) == before
    finally:
        client.app.dependency_overrides.clear()
        reader.close()
    assert backtest(client)["periods"][0]["symbols"] == ["AAA", "BBB", "CCC"]


def test_latest_signal_matches_screener_for_every_supported_field(client, con, tmp_path):
    first, signal = date(2023, 1, 2), date(2024, 12, 31)
    dates = [first + timedelta(days=i) for i in range((signal - first).days + 1)]
    dates = [d for d in dates if d.weekday() < 5]
    bars = {}
    for symbol, direction in [("UP", 1), ("DOWN", -1), ("THIN", 1)]:
        bars[symbol] = []
        for i, day in enumerate(dates):
            close = 100 + direction * (10 + i % 3 if i >= len(dates) - 7 else 0)
            if day < signal:
                close *= 2
            if day < dates[-10]:
                close *= 1.5
            bars[symbol].append(
                {
                    "date": day.isoformat(),
                    "open": close,
                    "high": close + 2,
                    "low": close - 3,
                    "close": close,
                    "prev_close": None,
                    "volume": 200003 + i,
                    "turnover": 5_000_000 if symbol == "THIN" else 15_000_000,
                }
            )
    actions = [
        {"symbol": s, "kind": kind, "adjustment_factor": factor, "ex_date": d.isoformat()}
        for s in bars
        for kind, factor, d in [("bonus", 2 / 3, dates[-10]), ("split", 0.5, signal)]
    ]
    for name, rows in {
        "bars": bars,
        "index_bars": {"Nifty 50": bars["UP"]},
        "instruments": [{"symbol": s} for s in bars],
        "corporate_actions": actions,
    }.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(rows))

    assert Refresher(con, FakeMarketSource(tmp_path), today=lambda: signal, years=2).run()
    # The screener now reflects S. Only add the execution bars needed to replay that signal.
    con.execute(
        """INSERT INTO daily_bars (symbol, date, close)
                   SELECT symbol, DATE '2025-01-02', close FROM daily_bars WHERE date = ?""",
        [signal],
    )
    registry = client.get("/api/screener/fields").json()
    for f in registry:
        if f["group"] not in ("price", "volume", "technical"):
            continue
        field = f["id"]
        if f["type"] == "boolean":
            condition = {"field": field, "op": "is_true"}
        else:
            definition = {"sort": {"field": field}}
            rows = client.post("/api/screener/run", json=definition).json()["rows"]
            value = next(r[field] for r in rows if r["symbol"] == "UP")
            tolerance = max(abs(value) * 1e-6, 1e-12)
            condition = {
                "field": field,
                "op": "between",
                "value": value - tolerance,
                "value_to": value + tolerance,
            }
        definition = {"conditions": [condition]}
        latest = client.post("/api/screener/run", json=definition).json()["rows"]
        expected = sorted(r["symbol"] for r in latest if r["symbol"] != "THIN")
        assert expected, field
        period = backtest(client, definition)["periods"][-1]
        assert period["signal_date"] == signal.isoformat()
        assert period["symbols"] == expected, field


def test_calendar_warmup_depends_on_all_filters_even_without_equities(client, con):
    # Twenty January dates cover the floor. February brings 21, March 34.
    con.execute("""
        INSERT INTO daily_bars (symbol, date, close)
        SELECT 'Nifty 50', d::DATE, 1000 FROM
            generate_series(DATE '2024-01-04', DATE '2025-12-31', INTERVAL 1 DAY) t(d)
        WHERE isodow(d) <= 5 AND (d NOT BETWEEN '2024-02-01' AND '2024-02-29'
                                 OR d = '2024-02-01')
    """)
    for field, first_signal in [
        ("last_close", "2024-01-31"),
        ("volatility_20d", "2024-02-01"),
        ("macd", "2024-03-29"),
        ("price_vs_sma_50_pct", "2024-04-30"),
        ("price_vs_sma_200_pct", "2024-11-29"),
        ("golden_cross", "2024-11-29"),
        ("return_3m", "2024-04-30"),
        ("return_1y", "2024-12-31"),
        ("dist_high_52w_pct", "2024-12-31"),
    ]:
        condition = {"field": field, "op": "gt", "value": 0}
        if field == "golden_cross":
            condition = {"field": field, "op": "is_true"}
        body = {"conditions": [*SCREEN["conditions"], condition]}
        result = backtest(client, body)
        assert result["periods"][0]["signal_date"] == first_signal, field
        assert (
            result["series"]["screen"]
            == result["series"]["average"]
            == [100] * len(result["dates"])
        )
