from datetime import date, timedelta

import pytest


@pytest.mark.parametrize(
    ("slope", "days", "benchmark_move", "expected"),
    [
        (0.7, 121, 0.01, "Low"),
        (1.0, 121, 0.01, "Medium"),
        (1.7, 121, 0.01, "High"),
        (1.7, 120, 0.01, None),
        (1.7, 121, 0.0, None),
    ],
)
def test_stock_beta_uses_adjusted_daily_returns(
    client, seed, slope, days, benchmark_move, expected
):
    seed.instruments("ABC", "Nifty 50")
    first = date(2025, 9, 1)
    split = first + timedelta(days=60)
    stock, benchmark = [], []
    stock_close = index_close = 100.0
    for offset in range(121):
        day = first + timedelta(days=offset)
        if offset:
            index_return = benchmark_move if offset % 2 else -benchmark_move
            index_close *= 1 + index_return
            stock_close *= 1 + 0.002 + slope * index_return
        stock.append({"date": day, "close": stock_close * (2 if day < split else 1), "volume": 1})
        if offset < days:
            benchmark.append({"date": day, "close": index_close, "volume": 1})
    seed.daily_bars("ABC", stock)
    seed.daily_bars("Nifty 50", benchmark)
    seed.adjustment_factors("ABC", {split: 0.5})

    response = client.get("/api/stocks/ABC")

    assert response.status_code == 200
    beta = response.json()["beta"]
    if expected is None:
        assert beta is None
    else:
        assert beta["value"] == pytest.approx(slope)
        assert beta["label"] == expected
