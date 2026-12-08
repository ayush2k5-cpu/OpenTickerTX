import io
import urllib.error
import urllib.request
import urllib.response
from datetime import date
from email.message import Message
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from opentickertx import cli, universes
from opentickertx.config import CONFIG_PATH_ENV, DATA_DIR_ENV
from opentickertx.fake_source import FakeMarketSource
from opentickertx.refresh import Refresher
from opentickertx.settings import set_fetch_universes
from opentickertx.store import open_store
from opentickertx.universes import parse_constituents, refresh_universes

HEADER = "Company Name,Industry,Symbol,Series,ISIN Code\n"
NIFTY50 = HEADER + "Alpha Ltd.,Metals,AAA,EQ,INE000A01001\nBeta Ltd.,IT,BBB,EQ,INE000B01002\n"
NIFTY100 = NIFTY50 + "Gamma Ltd.,Auto,CCC,EQ,INE000C01003\n"
NIFTY500 = NIFTY100 + "Delta Ltd.,Pharma,DDD,EQ,INE000D01004\n"
FILES = {
    "ind_nifty50list.csv": NIFTY50,
    "ind_nifty100list.csv": NIFTY100,
    "ind_nifty500list.csv": NIFTY500,
}


def fake_fetch(url: str) -> str:
    return FILES[url.rsplit("/", 1)[1]]


def test_fetch_csv_rejects_oversized_index_list(monkeypatch):
    def open_index(request, *, timeout):
        assert timeout == 30
        return io.BytesIO(b"x" * (2 * 1024 * 1024 + 2))

    monkeypatch.setattr(
        urllib.request, "build_opener", lambda handler: SimpleNamespace(open=open_index)
    )

    with pytest.raises(ValueError, match="^Index list too large$"):
        universes.fetch_csv(universes.BASE_URL + "ind_nifty50list.csv")


@pytest.mark.parametrize("target", ["https://example.com/list.csv", "http://www.niftyindices.com/"])
def test_fetch_csv_refuses_unsafe_redirect(monkeypatch, target):
    url = universes.BASE_URL + "ind_nifty50list.csv"

    def redirect(handler, request):
        assert request.full_url == url
        headers = Message()
        headers["Location"] = target
        response = urllib.response.addinfourl(io.BytesIO(), headers, url, 302)
        response.msg = "Found"
        return response

    monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open", redirect)
    monkeypatch.setattr(urllib.request.HTTPHandler, "http_open", redirect)

    with pytest.raises(urllib.error.HTTPError, match="Index list redirect refused"):
        universes.fetch_csv(url)


@pytest.fixture
def fetch_enabled(con):
    set_fetch_universes(con, "on")


@pytest.fixture
def fetch_calls(monkeypatch):
    calls = []

    def fetch(url):
        calls.append(url)
        return fake_fetch(url)

    monkeypatch.setattr(universes, "fetch_csv", fetch)
    return calls


@pytest.fixture
def stocks(seed):
    seed.instruments("AAA", "BBB", "CCC", "DDD", "EEE")
    for symbol, close in [("AAA", 100), ("BBB", 200), ("CCC", 300), ("DDD", 400), ("EEE", 500)]:
        seed.metrics_latest(symbol, last_close=close)


def run(client, **definition):
    return client.post("/api/screener/run", json=definition)


def symbols(response):
    assert response.status_code == 200, response.text
    return [row["symbol"] for row in response.json()["rows"]]


def test_parse_reads_symbol_name_isin_and_industry():
    rows = parse_constituents(NIFTY50)

    assert [(r.symbol, r.name, r.isin, r.industry) for r in rows] == [
        ("AAA", "Alpha Ltd.", "INE000A01001", "Metals"),
        ("BBB", "Beta Ltd.", "INE000B01002", "IT"),
    ]


def test_parse_rejects_a_file_without_symbols():
    with pytest.raises(ValueError):
        parse_constituents("<html>blocked</html>")


def test_refresh_stores_members_with_as_of_and_fills_names(con, stocks, fetch_enabled):
    counts = refresh_universes(con, fake_fetch, lambda: date(2026, 11, 21))

    assert counts == {"Nifty 50": 2, "Nifty 100": 3, "Nifty 500": 4}
    as_of = con.execute("SELECT DISTINCT as_of FROM index_members").fetchall()
    assert as_of == [(date(2026, 11, 21),)]
    names = dict(con.execute("SELECT symbol, name FROM instruments").fetchall())
    assert names["AAA"] == "Alpha Ltd."
    assert names["EEE"] == "EEE"  # not in any file: left alone
    assert con.execute("SELECT sector FROM instruments WHERE symbol = 'DDD'").fetchone() == (
        "Pharma",
    )


def test_refresh_twice_replaces_instead_of_duplicating(con, stocks, fetch_enabled):
    refresh_universes(con, fake_fetch)
    refresh_universes(con, fake_fetch)

    assert con.execute("SELECT count(*) FROM index_members").fetchone() == (9,)


def test_failed_fetch_keeps_the_old_members(con, stocks, fetch_enabled):
    refresh_universes(con, fake_fetch)

    def broken(url: str) -> str:
        if "500" in url:
            raise OSError("network down")
        return fake_fetch(url)

    with pytest.raises(OSError):
        refresh_universes(con, broken)
    assert con.execute("SELECT count(*) FROM index_members").fetchone() == (9,)


def test_index_universes_restrict_results(client, con, stocks, fetch_enabled):
    refresh_universes(con, fake_fetch)

    assert symbols(run(client, universe="nifty50", sort={"field": "symbol"})) == ["AAA", "BBB"]
    assert symbols(run(client, universe="nifty100")) == ["AAA", "BBB", "CCC"]
    assert symbols(run(client, universe="nifty500")) == ["AAA", "BBB", "CCC", "DDD"]
    assert symbols(run(client, universe="all")) == ["AAA", "BBB", "CCC", "DDD", "EEE"]


def test_universe_combines_with_conditions(client, con, stocks, fetch_enabled):
    refresh_universes(con, fake_fetch)

    response = run(
        client, universe="nifty100", conditions=[{"field": "last_close", "op": "gt", "value": 150}]
    )

    assert symbols(response) == ["BBB", "CCC"]
    assert response.json()["count"] == 2


def test_watchlist_universe_restricts_to_watched_stocks(client, seed, stocks):
    seed.watchlist("BBB", "EEE")

    assert symbols(run(client, universe="watchlist")) == ["BBB", "EEE"]


def test_empty_watchlist_gives_zero_rows_not_an_error(client, stocks):
    response = run(client, universe="watchlist")

    assert response.status_code == 200
    assert response.json()["count"] == 0
    assert response.json()["rows"] == []


def test_index_not_loaded_yet_gives_zero_rows(client, stocks):
    response = run(client, universe="nifty50")

    assert response.status_code == 200
    assert response.json()["count"] == 0


def test_unknown_universe_is_rejected(client, stocks):
    assert run(client, universe="nifty1000").status_code == 422


def test_universe_list_has_counts_and_marks_unloaded_indexes(
    client, con, seed, stocks, fetch_enabled
):
    seed.watchlist("AAA")
    before = {u["id"]: u["count"] for u in client.get("/api/screener/universes").json()}
    refresh_universes(con, fake_fetch)
    after = {u["id"]: u["count"] for u in client.get("/api/screener/universes").json()}

    assert before == {"all": 5, "nifty50": 0, "nifty100": 0, "nifty500": 0, "watchlist": 1}
    assert after == {"all": 5, "nifty50": 2, "nifty100": 3, "nifty500": 4, "watchlist": 1}


def test_api_settings_default_off_and_opt_in(client, con, stocks, fetch_calls, tmp_path):
    assert client.get("/api/settings").json() == {"fetch_universes": "unset"}
    refresh_universes(con, data_dir=tmp_path)
    assert client.put("/api/settings", json={"fetch_universes": "off"}).json() == {
        "fetch_universes": "off"
    }
    refresh_universes(con, data_dir=tmp_path)
    assert fetch_calls == []
    assert [u["id"] for u in client.get("/api/screener/universes").json()] == ["all", "watchlist"]

    assert client.put("/api/settings", json={"fetch_universes": "on"}).json() == {
        "fetch_universes": "on"
    }
    assert fetch_calls == [universes.BASE_URL + file for file in FILES]
    assert symbols(run(client, universe="nifty50")) == ["AAA", "BBB"]

    for value in ("off", "unset"):
        assert client.put("/api/settings", json={"fetch_universes": value}).status_code == 200
        assert client.get("/api/settings").json() == {"fetch_universes": value}
        assert refresh_universes(con, data_dir=tmp_path) == {}
        assert symbols(run(client, universe="nifty100")) == ["AAA", "BBB", "CCC"]
    assert len(fetch_calls) == 3


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"unknown": "on"},
        {"fetch_universes": "on", "unknown": "off"},
        {"fetch_universes": True},
        {"fetch_universes": "yes"},
    ],
)
def test_api_rejects_bad_settings(client, fetch_calls, body):
    assert client.put("/api/settings", json=body).status_code == 422
    assert client.get("/api/settings").json() == {"fetch_universes": "unset"}
    assert fetch_calls == []


def test_cli_setting_and_manual_csv(tmp_path, monkeypatch, fetch_calls, web_dist):
    data_dir = tmp_path / "cli-data"
    config_path = tmp_path / "config.toml"
    config_path.write_text("backfill_years = 1\n", encoding="utf-8")
    monkeypatch.setenv(DATA_DIR_ENV, str(data_dir))
    monkeypatch.setenv(CONFIG_PATH_ENV, str(config_path))
    db_path = data_dir / "opentickertx.duckdb"
    with open_store(db_path) as con:
        con.execute("INSERT INTO instruments (symbol, name) VALUES ('AAA', 'AAA')")

    for value in ("on", "off"):
        cli.main(["--fetch-universes", value])
        with open_store(db_path) as con:
            assert con.execute("SELECT value FROM app_settings").fetchone() == (value,)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--fetch-universes", "unset"])
    assert exc.value.code == 2

    (data_dir / "ind_nifty50list.csv").write_text(NIFTY50, encoding="utf-8-sig")
    source = FakeMarketSource(Path(__file__).parent / "fixtures")
    monkeypatch.setattr(cli, "make_refresher", lambda config, con: Refresher(con, source))
    monkeypatch.setattr(Refresher, "needs_backfill", lambda self: False)
    monkeypatch.setattr(cli, "ensure_ui_built", lambda: web_dist)

    def serve(app, **kwargs):
        with TestClient(app, base_url="http://127.0.0.1") as client:
            assert client.get("/api/settings").json() == {"fetch_universes": "off"}
            assert client.get("/api/screener/universes").json() == [
                {"id": "all", "label": "All stocks", "count": 1},
                {"id": "nifty50", "label": "Nifty 50", "count": 1},
                {"id": "watchlist", "label": "Watchlist", "count": 0},
            ]
        app.state.con.close()

    monkeypatch.setattr(cli.uvicorn, "run", serve)
    monkeypatch.setattr(cli, "start_hourly_news", lambda con: None)
    cli.main(["start", "--no-browser"])
    assert fetch_calls == []
    assert config_path.read_text(encoding="utf-8") == "backfill_years = 1\n"
