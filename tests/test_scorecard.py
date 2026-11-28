"""Scorecard maths through the API, against the worked example in docs/ScorecardMaths.md."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from threading import Barrier

import pytest

from opentickertx.fake_fundamentals import FakeFundamentalsSource
from opentickertx.fundamentals import FundamentalsRefresher
from opentickertx.scores import write_scores

FIXTURES = Path(__file__).parent / "fixtures" / "scorecard"
SEED = json.loads((FIXTURES / "seed.json").read_text(encoding="utf-8"))

# docs/ScorecardMaths.md section 8, "Expected results".
EXPECTED = {
    "ALFA": (10.0, 10.0, 5.0, 10.0, 10.0, 10.0, 9.2, 9, 9),
    "BRAVO": (7.5, 7.3, 7.5, 6.3, 2.8, 6.7, 6.3, 6, 9),
    "CHARLIE": (5.0, 4.6, 2.5, 6.3, 8.3, 3.3, 5.0, 3, 9),
    "DELTA": (2.5, 1.9, 10.0, 2.5, 5.0, 5.6, 4.6, 5, 9),
    "ECHO": (0.0, 0.0, 0.0, 0.0, 0.0, 2.2, 0.4, 2, 9),
    "LENDCO": (5.0, 6.7, 6.0, 6.5, 7.5, 10.0, 6.9, 7, 7),
}
PILLARS = ["performance", "valuation", "growth", "profitability", "entry_point", "red_flags"]


@pytest.fixture
def scored(con):
    for row in SEED["instruments"]:
        con.execute(
            "INSERT INTO instruments (symbol, name, sector) VALUES (?, ?, ?)",
            [row["symbol"], row["symbol"], row["sector"]],
        )
        con.execute(
            "INSERT INTO index_members VALUES ('Nifty 500', ?, ?)",
            [row["symbol"], date(2026, 11, 27)],
        )
    for symbol, metrics in SEED["metrics"].items():
        cols = ", ".join(["symbol", *metrics])
        marks = ", ".join("?" * (len(metrics) + 1))
        con.execute(
            f"INSERT INTO metrics_latest ({cols}) VALUES ({marks})", [symbol, *metrics.values()]
        )
    refresher = FundamentalsRefresher(
        con, FakeFundamentalsSource(FIXTURES), now=lambda: datetime(2026, 11, 28, 18)
    )
    assert refresher.run() is True
    return con


@pytest.mark.parametrize("symbol", list(EXPECTED))
def test_scores_match_the_maths_note(scored, client, symbol):
    body = client.get(f"/api/stocks/{symbol}").json()
    card, flags = body["scorecard"], body["red_flags"]
    *pillars, overall, healthy, checked = EXPECTED[symbol]

    assert [p["id"] for p in card["pillars"]] == PILLARS
    assert [p["score"] for p in card["pillars"]] == pillars
    assert card["overall"] == overall
    assert (flags["healthy"], flags["checked"], flags["total"]) == (healthy, checked, 9)


@pytest.mark.parametrize("details", ["{", "{}", '{"pillars": {}}', None])
def test_stock_with_corrupt_details_has_no_scorecard(client, seed, con, details):
    seed.instruments("ALFA")
    con.execute("INSERT INTO scores_latest (symbol, details) VALUES ('ALFA', ?)", [details])

    response = client.get("/api/stocks/ALFA")

    assert response.status_code == 200
    assert response.json()["scorecard"] is None
    assert response.json()["red_flags"] is None


def test_peer_group_falls_back_to_all_covered_stocks(scored, client):
    widgets = client.get("/api/stocks/ALFA").json()["scorecard"]["peer"]
    lender = client.get("/api/stocks/LENDCO").json()["scorecard"]["peer"]

    assert widgets == {"level": "industry", "name": "Widgets", "count": 5}
    assert lender == {"level": "all", "name": "All covered stocks", "count": 6}


def test_peers_are_the_ten_closest_by_market_cap(scored, client):
    market_cap = 50_000_000_000
    scored.execute("UPDATE metrics_latest SET last_close = 101.25 WHERE symbol = 'ALFA'")
    for distance in range(11, 0, -1):
        symbol = f"PEER{distance:02}"
        offset = distance if distance % 2 else -distance
        scored.execute("INSERT INTO instruments (symbol, sector) VALUES (?, 'Widgets')", [symbol])
        scored.execute(
            "INSERT INTO fundamentals_latest (symbol, market_cap) VALUES (?, ?)",
            [symbol, market_cap + offset * 1_000_000],
        )
    scored.execute(
        "UPDATE fundamentals_latest SET market_cap = ? WHERE symbol = 'LENDCO'", [market_cap]
    )
    write_scores(scored.cursor())

    response = client.get("/api/stocks/alfa/peers")

    assert response.status_code == 200
    body = response.json()
    assert body["reason"] is None
    rows = body["peers"]
    assert [row["symbol"] for row in rows] == ["ALFA", *(f"PEER{i:02}" for i in range(1, 11))]
    assert rows[0] == {
        "symbol": "ALFA",
        "name": "ALFA",
        "price": 101.25,
        "market_cap": market_cap,
        "pe": 10,
        "revenue_growth_1y": pytest.approx(0.1),
        "roe": pytest.approx(0.2),
        "debt_to_equity": pytest.approx(200 / 1331),
        "score": 9.2,
    }
    assert rows[1] == dict.fromkeys(rows[0]) | {
        "symbol": "PEER01",
        "market_cap": market_cap + 1_000_000,
    }


@pytest.mark.parametrize(
    ("symbol", "level", "expected"),
    [
        ("ALFA", "sector", ["ALFA", "BRAVO", "CHARLIE", "DELTA", "ECHO"]),
        ("LENDCO", "all", ["LENDCO", "ALFA", "BRAVO", "CHARLIE", "DELTA", "ECHO"]),
    ],
)
def test_peer_compare_uses_scorecard_fallback(scored, client, symbol, level, expected):
    scored.execute("UPDATE instruments SET sector = 'Machinery' WHERE symbol = 'ALFA'")
    scored.execute("UPDATE fundamentals_latest SET market_cap = NULL WHERE symbol = 'ECHO'")
    write_scores(scored.cursor())

    card = client.get(f"/api/stocks/{symbol}").json()["scorecard"]
    assert card["peer"]["level"] == level
    response = client.get(f"/api/stocks/{symbol}/peers")

    assert response.status_code == 200
    rows = response.json()["peers"]
    assert [row["symbol"] for row in rows] == expected
    assert rows[-1]["market_cap"] is None


def test_peer_compare_stock_without_fundamentals(client, seed):
    seed.instruments("PLAIN")

    response = client.get("/api/stocks/PLAIN/peers")

    assert response.status_code == 200
    assert response.json() == {"peers": [], "reason": "No fundamentals for this stock."}


def test_peer_compare_unknown_symbol(client):
    assert client.get("/api/stocks/UNKNOWN/peers").status_code == 404


def test_why_inputs_carry_value_median_and_peers_beaten(scored, client):
    card = client.get("/api/stocks/BRAVO").json()["scorecard"]
    valuation = next(p for p in card["pillars"] if p["id"] == "valuation")
    pe = next(i for i in valuation["inputs"] if i["id"] == "pe")
    ev = next(i for i in valuation["inputs"] if i["id"] == "ev_ebitda")

    assert pe == {
        "id": "pe",
        "value": 15,
        "median": 20,
        "rank": 0.75,
        "better_than": 3,
        "compared": 4,
        "lower_is_better": True,
    }
    # ECHO has no EV/EBITDA, so BRAVO is compared with 3 peers there.
    assert ev["compared"] == 3 and ev["better_than"] == 2
    entry = next(p for p in card["pillars"] if p["id"] == "entry_point")
    assert {i["id"]: i["subscore"] for i in entry["inputs"]} == {
        "rsi_14": 5.0,
        "dist_high_52w_pct": 1.0,
        "price_vs_sma_200_pct": 2.5,
    }


def test_red_flags_list_each_check(scored, client):
    flags = client.get("/api/stocks/LENDCO").json()["red_flags"]
    status = {c["id"]: c["status"] for c in flags["checks"]}

    assert status["current_ratio_up"] == "not_checked"
    assert status["gross_margin_up"] == "not_checked"
    assert list(status.values()).count("pass") == 7
    delta = client.get("/api/stocks/DELTA").json()["red_flags"]["checks"]
    failed = {c["id"] for c in delta if c["status"] == "fail"}
    assert failed == {"leverage_down", "current_ratio_up", "no_new_shares", "gross_margin_up"}


def test_thin_data_gives_no_pillar_and_no_overall(scored, client):
    scored.execute(
        "UPDATE fundamentals_latest SET revenue_cagr_3y = NULL, eps_cagr_3y = NULL"
        " WHERE symbol = 'ALFA'"
    )
    scored.execute("UPDATE metrics_latest SET rsi_14 = NULL, dist_high_52w_pct = NULL")
    scored.execute("DELETE FROM fundamental_periods WHERE symbol = 'BRAVO'")
    write_scores(scored.cursor())

    alfa = client.get("/api/stocks/ALFA").json()["scorecard"]
    by_id = {p["id"]: p["score"] for p in alfa["pillars"]}
    assert by_id["growth"] is None
    assert by_id["entry_point"] is None
    bravo = client.get("/api/stocks/BRAVO").json()
    assert bravo["red_flags"]["checked"] == 0
    assert {p["id"]: p["score"] for p in bravo["scorecard"]["pillars"]}["red_flags"] is None


def test_overall_needs_four_pillars(scored, client):
    scored.execute(
        "UPDATE fundamentals_latest SET pe = NULL, pb = NULL, ev_ebitda = NULL,"
        " dividend_yield = NULL, revenue_cagr_3y = NULL, eps_cagr_3y = NULL"
        " WHERE symbol = 'ECHO'"
    )
    scored.execute("UPDATE metrics_latest SET rsi_14 = NULL, dist_high_52w_pct = NULL")
    write_scores(scored.cursor())

    card = client.get("/api/stocks/ECHO").json()["scorecard"]
    assert sum(p["score"] is not None for p in card["pillars"]) == 3
    assert card["overall"] is None


def test_stock_without_fundamentals_has_no_scorecard(scored, client, seed):
    seed.instruments("PLAIN")
    body = client.get("/api/stocks/PLAIN").json()
    assert body["scorecard"] is None and body["red_flags"] is None


def test_score_in_screener_and_watchlist(scored, client, seed):
    seed.instruments("PLAIN")
    seed.metrics_latest("PLAIN", last_close=50)
    for s in SEED["metrics"]:
        scored.execute("UPDATE metrics_latest SET last_close = 100 WHERE symbol = ?", [s])

    res = client.post(
        "/api/screener/run",
        json={
            "universe": "all",
            "conditions": [{"field": "score", "op": "gt", "value": 6.0}],
            "sort": {"field": "score", "ascending": False},
        },
    ).json()
    assert [(r["symbol"], r["score"]) for r in res["rows"]] == [
        ("ALFA", 9.2),
        ("LENDCO", 6.9),
        ("BRAVO", 6.3),
    ]
    everyone = client.post("/api/screener/run", json={"universe": "all"}).json()
    assert everyone["columns"][-1] == "score"
    assert {r["symbol"]: r["score"] for r in everyone["rows"]}["PLAIN"] is None

    client.post("/api/watchlist", json={"symbol": "ALFA"})
    assert client.get("/api/watchlist?include_quotes=false").json()[0]["score"] == 9.2


def test_price_update_rescores(scored, client):
    scored.execute("UPDATE metrics_latest SET return_1y = 100 WHERE symbol = 'ECHO'")
    write_scores(scored.cursor())
    perf = client.get("/api/stocks/ECHO").json()["scorecard"]["pillars"][0]
    assert perf["score"] == 5.0


def test_concurrent_score_rebuilds_both_succeed(scored):
    start = Barrier(2)

    def rebuild():
        with scored.cursor() as cursor:
            start.wait(timeout=5)
            return write_scores(cursor)

    with ThreadPoolExecutor(max_workers=2) as pool:
        rebuilds = [pool.submit(rebuild) for _ in range(2)]
        assert [rebuild.result(timeout=5) for rebuild in rebuilds] == [len(EXPECTED)] * 2

    assert scored.execute("SELECT count(*) FROM scores_latest").fetchone() == (len(EXPECTED),)
