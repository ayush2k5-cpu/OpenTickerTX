from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from opentickertx import cli
from opentickertx.fake_fundamentals import FakeFundamentalsSource
from opentickertx.fundamentals import FundamentalsRefresher
from opentickertx.store import open_store

FIXTURES = Path(__file__).parent / "fixtures" / "scorecard"
NOW = datetime(2026, 11, 28, 18, 0)
COVERED = ["ALFA", "BRAVO", "CHARLIE", "DELTA", "ECHO", "LENDCO"]


def nifty500(con, symbols, as_of=date(2026, 11, 27)) -> None:
    for s in symbols:
        con.execute("INSERT OR IGNORE INTO instruments (symbol, name) VALUES (?, ?)", [s, s])
        con.execute("INSERT INTO index_members VALUES ('Nifty 500', ?, ?)", [s, as_of])


def refresher(con, now=NOW, source=None) -> FundamentalsRefresher:
    return FundamentalsRefresher(
        con, source or FakeFundamentalsSource(FIXTURES), now=lambda: now, sleep=lambda s: None
    )


def latest(con, symbol) -> dict | None:
    cur = con.execute("SELECT * FROM fundamentals_latest WHERE symbol = ?", [symbol])
    row = cur.fetchone()
    return dict(zip([c[0] for c in cur.description], row, strict=True)) if row else None


def test_refresh_stores_fields_by_the_maths_note(con):
    nifty500(con, COVERED)

    assert refresher(con).run() is True

    alfa = latest(con, "ALFA")
    assert alfa["latest_period"] == date(2026, 3, 31)
    assert alfa["fetched_at"] == NOW
    assert alfa["pe"] == 10 and alfa["dividend_yield"] == 0.04
    assert alfa["revenue_growth_1y"] == pytest.approx(0.10)
    assert alfa["revenue_cagr_3y"] == pytest.approx(0.10)
    assert alfa["roe"] == pytest.approx(0.20)
    assert alfa["roce"] == pytest.approx(399.3 / 1700)
    assert alfa["debt_to_equity"] == pytest.approx(200 / 1331)
    assert latest(con, "ECHO")["revenue_cagr_3y"] == pytest.approx(-0.10)
    lender = latest(con, "LENDCO")
    assert lender["roce"] is None and lender["operating_margin"] is None
    assert lender["ev_ebitda"] is None
    assert lender["debt_to_equity"] == pytest.approx(4000 / 800)
    periods = con.execute(
        "SELECT count(*) FROM fundamental_periods WHERE symbol = 'ALFA' AND period_type = 'annual'"
    ).fetchone()[0]
    assert periods == 4
    run = con.execute(
        "SELECT kind, status, rows FROM refresh_runs ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert run == ("fundamentals", "success", 6)


def test_only_the_latest_nifty_500_list_is_fetched(con):
    nifty500(con, ["ALFA", "BRAVO"], as_of=date(2026, 10, 1))
    nifty500(con, ["ALFA"])
    con.execute("INSERT INTO instruments (symbol, name) VALUES ('OUTSIDE', 'Outside')")
    source = FakeFundamentalsSource(FIXTURES)

    refresher(con, source=source).run()

    assert {s for _, s in source.calls} == {"ALFA"}


def test_failed_fetch_keeps_old_rows_and_is_reported(con):
    nifty500(con, [*COVERED, "FAILCO"])
    con.execute(
        "INSERT INTO fundamentals_latest (symbol, fetched_at, pe) VALUES ('FAILCO', ?, 42)",
        [NOW - timedelta(days=30)],
    )

    ok = refresher(con).run()

    assert latest(con, "FAILCO")["pe"] == 42
    assert latest(con, "ALFA") is not None
    status, error = con.execute(
        "SELECT status, error FROM refresh_runs ORDER BY id DESC LIMIT 1"
    ).fetchone()
    # 1 of 7 failed: over the 10 percent bar, so the run is marked failed but data is kept.
    assert ok is False and status == "failed"
    assert "FAILCO" in error


def test_rerun_skips_symbols_fetched_in_the_last_six_days(con):
    nifty500(con, COVERED)
    refresher(con).run()
    source = FakeFundamentalsSource(FIXTURES)
    con.execute(
        "UPDATE fundamentals_latest SET fetched_at = ? WHERE symbol = 'BRAVO'",
        [NOW - timedelta(days=7)],
    )

    refresher(con, now=NOW + timedelta(days=1), source=source).run()

    assert {s for _, s in source.calls} == {"BRAVO"}


def test_needs_backfill_only_with_a_list_and_no_fundamentals(con):
    assert refresher(con).needs_backfill() is False
    nifty500(con, COVERED)
    assert refresher(con).needs_backfill() is True
    refresher(con).run()
    assert refresher(con).needs_backfill() is False


def test_run_without_a_nifty_500_list_fails_with_a_reason(con):
    assert refresher(con).run() is False
    assert "Nifty 500" in refresher(con).last_error()


def test_stock_page_shows_fundamentals_or_null(con, client, seed):
    nifty500(con, ["ALFA"])
    seed.instruments("OUTSIDE")
    refresher(con).run()

    alfa = client.get("/api/stocks/ALFA").json()["fundamentals"]
    assert alfa["latest_period"] == "2026-03-31"
    assert alfa["fetched_at"].startswith("2026-11-28")
    assert alfa["roe"] == pytest.approx(0.20)
    assert client.get("/api/stocks/OUTSIDE").json()["fundamentals"] is None


def run_screen(client, conditions, sort=None) -> list[str]:
    body = {"universe": "all", "conditions": conditions}
    if sort:
        body["sort"] = sort
    res = client.post("/api/screener/run", json=body)
    assert res.status_code == 200, res.text
    return [r["symbol"] for r in res.json()["rows"]]


def test_screener_fundamentals_filters_in_percent(con, client, seed):
    nifty500(con, COVERED)
    seed.instruments("NOFUND")
    for s in [*COVERED, "NOFUND"]:
        seed.metrics_latest(s, last_close=100, return_1y=5)
    refresher(con).run()

    # Price-only screens keep stocks without fundamentals.
    assert "NOFUND" in run_screen(client, [{"field": "return_1y", "op": "gt", "value": 0.0}])
    # ROE is stored as 0.20; users filter in percent.
    high_roe = run_screen(client, [{"field": "roe", "op": "gt", "value": 16.0}])
    assert high_roe == ["ALFA"]
    # A fundamentals filter drops stocks with no value.
    cheap = run_screen(client, [{"field": "pe", "op": "lt", "value": 100.0}])
    assert "NOFUND" not in cheap and len(cheap) == 6
    # Market cap is in crore.
    big = run_screen(client, [{"field": "market_cap", "op": "gt", "value": 4500.0}])
    assert big == ["ALFA", "LENDCO"]
    by_margin = run_screen(
        client,
        [{"field": "net_margin", "op": "gt", "value": 0.0}],
        {"field": "net_margin", "ascending": False},
    )
    assert by_margin[:2] == ["ALFA", "LENDCO"]


def test_screener_row_values_are_scaled(con, client, seed):
    nifty500(con, ["ALFA"])
    seed.metrics_latest("ALFA", last_close=100)
    refresher(con).run()

    res = client.post(
        "/api/screener/run",
        json={"universe": "all", "conditions": [{"field": "roe", "op": "gt", "value": 0.0}]},
    ).json()
    assert res["rows"][0]["roe"] == pytest.approx(20.0)


def test_cli_update_fundamentals(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("OPENTICKERTX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OPENTICKERTX_CONFIG", str(tmp_path / "none.toml"))
    db = tmp_path / "opentickertx.duckdb"
    con = open_store(db)
    nifty500(con, COVERED)
    con.close()
    monkeypatch.setattr(cli, "make_fundamentals", lambda c: refresher(c))

    cli.main(["update", "--fundamentals"])

    assert "Fundamentals update finished." in capsys.readouterr().out
    con = open_store(db)
    assert con.execute("SELECT count(*) FROM fundamentals_latest").fetchone()[0] == 6
    con.close()


def test_cli_update_fundamentals_exits_on_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENTICKERTX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OPENTICKERTX_CONFIG", str(tmp_path / "none.toml"))
    monkeypatch.setattr(cli, "make_fundamentals", lambda c: refresher(c))

    with pytest.raises(SystemExit) as exc:
        cli.main(["update", "--fundamentals"])
    assert "Nifty 500" in str(exc.value)
