from datetime import date

import pytest

from opentickertx.mood import NIFTY


def add_prices(seed, symbol, prices):
    seed.daily_bars(
        symbol,
        [
            {"date": date.fromisoformat(day), "close": close, "volume": 100}
            for day, close in prices.items()
        ],
    )


def test_comparison_rebases_adjusted_prices_on_first_shared_day(client, seed):
    seed.instruments("ABC", "PEER", "NEW", "EMPTY")
    add_prices(
        seed,
        "ABC",
        {"2026-01-01": 180, "2026-01-02": 200, "2026-01-05": 220, "2026-01-06": 125},
    )
    seed.adjustment_factors("ABC", {date(2026, 1, 6): 0.5})
    add_prices(seed, "PEER", {"2026-01-01": 40, "2026-01-02": 50, "2026-01-06": 45})
    add_prices(seed, "NEW", {"2026-01-02": 20, "2026-01-05": 22, "2026-01-06": 24})
    add_prices(seed, NIFTY, {"2026-01-01": 190, "2026-01-02": 200, "2026-01-05": 210})

    response = client.get("/api/stocks/abc/comparison", params={"peers": ["peer", "NEW", "EMPTY"]})

    assert response.status_code == 200
    result = response.json()
    assert result["dates"] == ["2026-01-02", "2026-01-05", "2026-01-06"]
    series = {line["symbol"]: line["values"] for line in result["series"]}
    assert series["ABC"] == pytest.approx([100, 110, 125])
    assert series["PEER"] == [100, None, 90]
    assert series["NEW"] == pytest.approx([100, 110, 120])
    assert series["EMPTY"] == [None, None, None]
    assert series[NIFTY][:2] == pytest.approx([100, 105])
    assert series[NIFTY][2] is None


@pytest.mark.parametrize(
    ("range_name", "first"),
    [
        ("3M", "2026-01-10"),
        ("6M", "2025-10-10"),
        ("1Y", "2025-04-10"),
        ("3Y", "2023-04-10"),
        ("ALL", "2021-04-10"),
    ],
)
def test_comparison_ranges_end_on_latest_stock_bar(client, seed, range_name, first):
    seed.instruments("ABC")
    prices = {
        "2021-04-10": 10,
        "2023-04-10": 11,
        "2025-04-10": 12,
        "2025-10-10": 13,
        "2026-01-10": 14,
        "2026-04-10": 15,
    }
    add_prices(seed, "ABC", prices)
    add_prices(seed, NIFTY, {**prices, "2026-04-13": 16})

    response = client.get("/api/stocks/ABC/comparison", params={"range": range_name})

    assert response.status_code == 200
    assert response.json()["dates"] == [day for day in prices if day >= first]


def test_comparison_defaults_to_first_three_listed_peers(client, seed, con):
    symbols = ["ABC", "A", "B", "C", "D"]
    seed.instruments(*symbols)
    con.execute("UPDATE instruments SET sector = 'IT'")
    for symbol, cap in zip(symbols, [100, 150, 90, 80, 105], strict=True):
        con.execute(
            "INSERT INTO fundamentals_latest (symbol, market_cap) VALUES (?, ?)", [symbol, cap]
        )

    listed = client.get("/api/stocks/ABC/peers").json()["peers"]
    expected = [row["symbol"] for row in listed if row["symbol"] != "ABC"][:3]
    assert expected == ["D", "B", "C"]
    result = client.get("/api/stocks/ABC/comparison").json()
    assert [row["symbol"] for row in result["series"]] == ["ABC", NIFTY, *expected]
    assert result["dates"] == []


def test_comparison_requires_a_shared_start_for_available_series(client, seed):
    seed.instruments("ABC", "PEER")
    add_prices(seed, "ABC", {"2026-02-02": 100, "2026-02-04": 110})
    add_prices(seed, "PEER", {"2026-02-03": 50})
    add_prices(seed, NIFTY, {"2026-02-02": 200, "2026-02-04": 220})

    result = client.get("/api/stocks/ABC/comparison?peers=PEER").json()

    assert result["dates"] == []
    assert all(line["values"] == [] for line in result["series"])


def test_comparison_validates_inputs(client, seed):
    seed.instruments("ABC", "A", "B", "C", "D")
    url = "/api/stocks/ABC/comparison"
    assert client.get("/api/stocks/UNKNOWN/comparison").status_code == 404
    assert client.get(url, params={"peers": "UNKNOWN"}).status_code == 404
    assert client.get(url, params={"peers": ["A", "B", "C", "D"]}).status_code == 422
    assert client.get(url, params={"range": "1W"}).status_code == 422
    result = client.get(url, params={"peers": ["abc", "A", "a"]}).json()
    assert [line["symbol"] for line in result["series"]] == ["ABC", NIFTY, "A"]
