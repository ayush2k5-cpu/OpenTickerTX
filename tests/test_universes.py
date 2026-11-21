from datetime import date

import pytest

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


def test_refresh_stores_members_with_as_of_and_fills_names(con, stocks):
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


def test_refresh_twice_replaces_instead_of_duplicating(con, stocks):
    refresh_universes(con, fake_fetch)
    refresh_universes(con, fake_fetch)

    assert con.execute("SELECT count(*) FROM index_members").fetchone() == (9,)


def test_failed_fetch_keeps_the_old_members(con, stocks):
    refresh_universes(con, fake_fetch)

    def broken(url: str) -> str:
        if "500" in url:
            raise OSError("network down")
        return fake_fetch(url)

    with pytest.raises(OSError):
        refresh_universes(con, broken)
    assert con.execute("SELECT count(*) FROM index_members").fetchone() == (9,)


def test_index_universes_restrict_results(client, con, stocks):
    refresh_universes(con, fake_fetch)

    assert symbols(run(client, universe="nifty50", sort={"field": "symbol"})) == ["AAA", "BBB"]
    assert symbols(run(client, universe="nifty100")) == ["AAA", "BBB", "CCC"]
    assert symbols(run(client, universe="nifty500")) == ["AAA", "BBB", "CCC", "DDD"]
    assert symbols(run(client, universe="all")) == ["AAA", "BBB", "CCC", "DDD", "EEE"]


def test_universe_combines_with_conditions(client, con, stocks):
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


def test_universe_list_has_counts_and_marks_unloaded_indexes(client, con, seed, stocks):
    seed.watchlist("AAA")
    before = {u["id"]: u["count"] for u in client.get("/api/screener/universes").json()}
    refresh_universes(con, fake_fetch)
    after = {u["id"]: u["count"] for u in client.get("/api/screener/universes").json()}

    assert before == {"all": 5, "nifty50": 0, "nifty100": 0, "nifty500": 0, "watchlist": 1}
    assert after == {"all": 5, "nifty50": 2, "nifty100": 3, "nifty500": 4, "watchlist": 1}
