from datetime import date, timedelta

import pytest

HEATMAP = "/api/sector-heatmap"
SESSION = date(2026, 11, 19)
PREVIOUS = SESSION - timedelta(days=1)


def test_heatmap_counts_only_active_shares_with_a_sector_and_a_change(client, con, seed):
    stocks = [
        ("TECHUP", "Technology", 9, SESSION, 100),
        ("TECHDOWN", "Technology", -3, SESSION, 100_000),
        ("TECHFLAT", "Technology", 0, SESSION, 100),
        ("TECHNEW", "Technology", None, SESSION, 100),
        ("STALE", "Technology", 70, PREVIOUS, 100),
        ("NO_METRIC_TODAY", "Technology", 75, PREVIOUS, 100),
        ("BANK", "Financial Services", -4, SESSION, 100),
        ("UNKNOWN", None, 80, SESSION, 100),
        ("BLANK", " ", 90, SESSION, 100),
        ("INACTIVE", "Technology", 40, SESSION, 100),
        ("INDEX", "Technology", 60, SESSION, 100),
    ]
    for symbol, sector, change, day, volume in stocks:
        seed.instruments(symbol)
        con.execute(
            "UPDATE instruments SET sector = ?, active = ?, is_index = ? WHERE symbol = ?",
            [sector, symbol != "INACTIVE", symbol == "INDEX", symbol],
        )
        seed.daily_bars(symbol, [{"date": day, "close": 100, "volume": volume}])
        seed.metrics_latest(symbol, as_of=day, day_change_pct=change)

    seed.daily_bars("NO_METRIC_TODAY", [{"date": SESSION, "close": 100, "volume": 100}])
    seed.daily_bars("INDEX", [{"date": SESSION + timedelta(days=1), "close": 90, "volume": 100}])

    overview = client.get("/api/market/overview").json()
    assert overview["as_of"] == SESSION.isoformat()
    response = client.get(HEATMAP, params={"as_of": overview["as_of"]})
    assert response.status_code == 200
    assert response.json() == {
        "as_of": SESSION.isoformat(),
        "sectors": [
            {"sector": "Financial Services", "day_change_pct": -4, "stock_count": 1},
            {"sector": "Technology", "day_change_pct": pytest.approx(2), "stock_count": 3},
        ],
    }
    assert client.get(HEATMAP).json() == response.json()

    previous = client.get(HEATMAP, params={"as_of": PREVIOUS.isoformat()})
    assert previous.json() == {
        "as_of": PREVIOUS.isoformat(),
        "sectors": [{"sector": "Technology", "day_change_pct": 72.5, "stock_count": 2}],
    }


def test_heatmap_is_empty_without_prices_or_sector_labels(client, seed):
    assert client.get(HEATMAP).json() == {"as_of": None, "sectors": []}

    seed.instruments("UNKNOWN")
    seed.daily_bars("UNKNOWN", [{"date": SESSION, "close": 100, "volume": 100}])
    seed.metrics_latest("UNKNOWN", as_of=SESSION, day_change_pct=3)

    response = client.get(HEATMAP)
    assert response.status_code == 200
    assert response.json() == {"as_of": SESSION.isoformat(), "sectors": []}
