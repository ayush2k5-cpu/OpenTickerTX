from datetime import date

import pytest


def test_search_ranks_symbol_prefixes_before_name_substrings(client, seed, con):
    seed.instruments("ARL", "RELIANCE", "RELAXO", "XREL", "IRRELEVANT")
    con.execute("UPDATE instruments SET name = 'Apex Reliance Limited' WHERE symbol = 'ARL'")
    con.execute(
        "UPDATE instruments SET name = 'Example Company' WHERE symbol IN ('XREL', 'IRRELEVANT')"
    )
    con.execute("UPDATE instruments SET name = 'Example Industries' WHERE symbol = 'RELIANCE'")
    con.execute("UPDATE instruments SET name = 'Example Footwear' WHERE symbol = 'RELAXO'")

    response = client.get("/api/search", params={"q": "  rel  "})

    assert response.status_code == 200
    assert response.json() == [
        {"symbol": "RELAXO", "name": "Example Footwear"},
        {"symbol": "RELIANCE", "name": "Example Industries"},
        {"symbol": "ARL", "name": "Apex Reliance Limited"},
    ]


def test_search_caps_results_and_handles_empty_or_literal_queries(client, seed):
    seed.instruments(*(f"STOCK{i:02}" for i in range(25)), "A_B")

    results = client.get("/api/search", params={"q": "STOCK"}).json()
    assert [result["symbol"] for result in results] == [f"STOCK{i:02}" for i in range(20)]
    assert client.get("/api/search", params={"q": " "}).json() == []
    assert client.get("/api/search", params={"q": "%"}).json() == []
    assert client.get("/api/search", params={"q": "_"}).json() == [{"symbol": "A_B", "name": "A_B"}]


DATES = [
    "2019-03-29",
    "2025-03-30",
    "2025-03-31",
    "2025-09-29",
    "2025-09-30",
    "2026-02-27",
    "2026-02-28",
    "2026-03-23",
    "2026-03-24",
    "2026-03-31",
]


@pytest.mark.parametrize(
    ("range_name", "first"), [("1W", 8), ("1M", 6), ("6M", 4), ("1Y", 2), ("5Y", 0)]
)
def test_stock_bars_uses_calendar_ranges_and_adjusted_bars(client, seed, range_name, first):
    seed.instruments("ABC", "XYZ")
    seed.daily_bars(
        "ABC", [{"date": date.fromisoformat(d), "close": 100, "volume": 1000} for d in DATES]
    )
    seed.daily_bars("XYZ", [{"date": date(2026, 4, 1), "close": 1, "volume": 1}])
    seed.adjustment_factors("ABC", {date(2026, 3, 31): 0.5})

    response = client.get("/api/stocks/abc/bars", params={"range": range_name})

    assert response.status_code == 200
    data = response.json()
    assert (data["symbol"], data["name"]) == ("ABC", "ABC")
    assert [b["date"] for b in data["bars"]] == DATES[first:]
    assert [b["close"] for b in data["bars"]] == [50] * (len(DATES) - first - 1) + [100]
    assert [b["volume"] for b in data["bars"]] == [2000] * (len(DATES) - first - 1) + [1000]


def test_stock_bars_distinguishes_unknown_symbol_from_empty_history(client, seed):
    seed.instruments("ABC")

    assert client.get("/api/stocks/MISSING/bars?range=1Y").status_code == 404
    assert client.get("/api/stocks/ABC/bars?range=1Y").json() == {
        "symbol": "ABC",
        "name": "ABC",
        "bars": [],
    }
    assert client.get("/api/stocks/ABC/bars?range=2W").status_code == 422


def test_stock_detail_returns_stats_returns_signals_and_actions(client, seed, con):
    seed.instruments("ABC")
    seed.metrics_latest(
        "ABC",
        as_of=date(2026, 3, 31),
        last_close=105.0,
        day_change_pct=1.5,
        return_1m=4.0,
        price_vs_sma_200_pct=12.0,
        rsi_14=72.0,
    )
    con.execute("INSERT INTO corporate_actions VALUES ('ABC', '2026-01-10', 'split', 2.0, NULL)")
    con.execute("INSERT INTO corporate_actions VALUES ('ABC', '2026-02-10', 'dividend', NULL, 5.0)")

    data = client.get("/api/stocks/abc").json()

    assert (data["symbol"], data["as_of"]) == ("ABC", "2026-03-31")
    assert data["stats"]["last_close"] == 105.0 and data["stats"]["sma_50"] is None
    assert data["returns"] == {"1W": None, "1M": 4.0, "3M": None, "6M": None, "1Y": None}
    assert "Trading above its 200-day average (12.0% above)." in data["signals"]
    assert "RSI (14) is 72, in overbought territory." in data["signals"]
    assert data["corporate_actions"] == [
        {"ex_date": "2026-02-10", "kind": "dividend", "ratio": None, "amount": 5.0},
        {"ex_date": "2026-01-10", "kind": "split", "ratio": 2.0, "amount": None},
    ]


def test_stock_detail_without_metrics_is_empty_and_unknown_is_404(client, seed):
    seed.instruments("ABC")

    data = client.get("/api/stocks/ABC").json()

    assert data["as_of"] is None and data["signals"] == [] and data["corporate_actions"] == []
    assert all(v is None for v in data["stats"].values())
    assert client.get("/api/stocks/MISSING").status_code == 404
