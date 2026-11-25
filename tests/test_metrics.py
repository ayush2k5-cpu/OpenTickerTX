from datetime import date, timedelta
from math import exp, sqrt

import pytest

from opentickertx.metrics import (
    atr,
    compute_metrics,
    crosses,
    macd,
    months_back,
    rsi,
    sma,
    volatility,
)
from opentickertx.signals import signals
from opentickertx.store import read_bars

# StockCharts' worked RSI example: 20 closes, 14-period.
RSI_CLOSES = [
    44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08,
    45.89, 46.03, 45.61, 46.28, 46.28, 46.00, 46.03, 46.41, 46.22, 45.64,
]  # fmt: skip


def test_sma_is_the_mean_of_the_last_n_and_none_when_short():
    assert sma([1, 2, 3, 4, 5], 3) == 4
    assert sma([1, 2], 3) is None


def test_rsi_matches_the_worked_example_and_the_edges():
    assert rsi(RSI_CLOSES[:15]) == pytest.approx(70.46, abs=0.01)
    assert rsi(RSI_CLOSES[:16]) == pytest.approx(66.25, abs=0.01)
    assert rsi(RSI_CLOSES[:14]) is None
    assert rsi([1.0 + i for i in range(15)]) == 100.0
    assert rsi([5.0] * 15) == 50.0


def test_macd_of_a_straight_line_is_the_lag_difference():
    # On a slope-1 line an EMA of period n trails by (n - 1) / 2, so MACD = 12.5 - 5.5 = 7.
    line, signal = macd([float(i) for i in range(1, 41)])
    assert line == pytest.approx(7.0)
    assert signal == pytest.approx(7.0)
    assert macd([float(i) for i in range(1, 34)]) is None


def test_volatility_of_alternating_returns():
    a = 0.01
    closes = [100.0]
    for i in range(20):
        closes.append(closes[-1] * exp(a if i % 2 == 0 else -a))
    # Twenty returns of +-a: mean 0, sample variance 20a^2 / 19.
    assert volatility(closes) == pytest.approx(a * sqrt(20 / 19) * sqrt(252) * 100)
    assert volatility(closes[:20]) is None


def test_atr_uses_wilder_smoothing_over_true_range():
    # True ranges 2, 3, 3, 4: seed (2 + 3 + 3) / 3, then (8/3 * 2 + 4) / 3.
    hlc = [(10, 8, 9), (11, 9, 10), (12, 9, 11), (13, 10, 12), (15, 11, 14)]
    bars = [{"high": h, "low": low, "close": c} for h, low, c in hlc]
    assert atr(bars, 3) == pytest.approx(28 / 9)
    assert atr(bars[:3], 3) is None


def test_crosses_need_a_move_inside_the_window_and_enough_history():
    assert crosses([100.0] * 205 + [200.0] * 5) == (True, False)
    assert crosses([100.0] * 205 + [50.0] * 5) == (False, True)
    assert crosses([100.0] * 210) == (False, False)
    assert crosses([100.0] * 209) is None


def test_months_back_clamps_to_month_end():
    assert months_back(date(2026, 3, 31), 1) == date(2026, 2, 28)
    assert months_back(date(2026, 11, 20), 12) == date(2025, 11, 20)


def series(n: int, last: date = date(2026, 11, 20)) -> list[dict]:
    days = [last - timedelta(days=i) for i in range(n)][::-1]
    return [
        {"date": d, "open": 1, "high": 101 + i, "low": 99 + i, "close": 100.0 + i,
         "prev_close": 99.0 + i, "volume": 1000, "turnover": 5.0, "trades": 1}
        for i, d in enumerate(days)
    ]  # fmt: skip


def test_compute_metrics_on_a_long_rising_series():
    m = compute_metrics(series(400))

    assert m["last_close"] == 499.0
    assert m["day_change_pct"] == pytest.approx((499 / 498 - 1) * 100)
    assert m["sma_20"] == 489.5
    assert m["return_1w"] == pytest.approx((499 / 492 - 1) * 100)
    assert m["return_3m"] == pytest.approx((499 / 407 - 1) * 100)
    assert m["return_1y"] == pytest.approx((499 / 134 - 1) * 100)
    assert m["high_52w"] == 500.0 and m["low_52w"] == 133.0
    assert m["volume_spike_ratio"] == 1.0 and m["turnover"] == 5.0
    assert m["rsi_14"] == 100.0
    assert m["golden_cross"] is False and m["death_cross"] is False


def test_short_history_gives_nulls_not_wrong_numbers():
    m = compute_metrics(series(10))

    assert m["last_close"] == 109.0
    for field in (
        "return_1m", "return_1y", "high_52w", "sma_20", "sma_200", "ema_20", "rsi_14",
        "macd", "avg_volume_20d", "volume_spike_ratio", "volatility_20d", "atr_14",
        "golden_cross",
    ):  # fmt: skip
        assert m[field] is None, field
    assert compute_metrics([]) is None


def test_three_sessions_do_not_cover_weekly_return():
    bars = series(5, last=date(2026, 11, 17))
    trading_bars = [bar for bar in bars if bar["date"].weekday() < 5]

    assert len(trading_bars) == 3
    assert compute_metrics(trading_bars)["return_1w"] is None


def test_three_month_return_needs_more_than_three_months_minus_two_days():
    last = date(2026, 11, 20)
    start = months_back(last, 3) + timedelta(days=2)
    bars = series((last - start).days + 1, last)

    assert compute_metrics(bars)["return_3m"] is None


def test_metrics_read_adjusted_bars(con, seed):
    seed.instruments("ABC")
    seed.daily_bars("ABC", [{"date": b["date"], "close": 100.0, "volume": 10} for b in series(30)])
    seed.adjustment_factors("ABC", {date(2026, 11, 10): 0.5})

    m = compute_metrics(read_bars(con, "ABC", None, None))

    # Of the last 20 bars, the 9 before the ex-date are halved and the 11 from it on are not.
    assert m["sma_20"] == pytest.approx(100.0 * 11 / 20 + 50.0 * 9 / 20)
    assert m["avg_volume_20d"] == pytest.approx((11 * 10 + 9 * 20) / 20)


def test_signals_describe_state_without_advice():
    row = {
        "price_vs_sma_50_pct": 4.2, "price_vs_sma_200_pct": -3.0, "rsi_14": 75.0,
        "macd": 1.0, "macd_signal": 2.0, "dist_high_52w_pct": -1.0, "dist_low_52w_pct": 40.0,
        "volume_spike_ratio": 3.0, "golden_cross": True, "death_cross": False,
    }  # fmt: skip
    text = signals(row)

    assert "Trading above its 50-day average (4.2% above)." in text
    assert "Trading below its 200-day average (3.0% below)." in text
    assert "RSI (14) is 75, in overbought territory." in text
    assert "The MACD line is below its signal line." in text
    assert "Within 2% of its 52-week high." in text
    assert signals({}) == []
    for sentence in text:
        assert not {"buy", "sell", "target"} & set(sentence.lower().replace(".", "").split())
