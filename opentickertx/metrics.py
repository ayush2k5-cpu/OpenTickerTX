"""Pure indicator maths over daily bars (oldest first, adjusted).

Every function returns None when the series is too short, never a number built on partial data.
Percent fields are percents (5.0 means 5 percent).
"""

from datetime import date, timedelta
from math import log, sqrt
from statistics import stdev

TRADING_DAYS = 252
CROSS_WINDOW = 10

METRIC_COLUMNS = [
    "as_of",
    "last_close",
    "day_change_pct",
    "return_1w",
    "return_1m",
    "return_3m",
    "return_6m",
    "return_1y",
    "high_52w",
    "low_52w",
    "dist_high_52w_pct",
    "dist_low_52w_pct",
    "sma_20",
    "sma_50",
    "sma_200",
    "price_vs_sma_20_pct",
    "price_vs_sma_50_pct",
    "price_vs_sma_200_pct",
    "ema_20",
    "rsi_14",
    "macd",
    "macd_signal",
    "avg_volume_20d",
    "volume_spike_ratio",
    "volatility_20d",
    "atr_14",
    "turnover",
    "golden_cross",
    "death_cross",
]


def pct_change(new: float, old: float) -> float | None:
    return (new / old - 1) * 100 if old else None


def sma(values: list[float], n: int) -> float | None:
    return sum(values[-n:]) / n if len(values) >= n else None


def ema_series(values: list[float], n: int) -> list[float]:
    """EMA from the nth value on, seeded with the mean of the first n values."""
    if len(values) < n:
        return []
    k = 2 / (n + 1)
    out = [sum(values[:n]) / n]
    for v in values[n:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def ema(values: list[float], n: int) -> float | None:
    series = ema_series(values, n)
    return series[-1] if series else None


def rsi(closes: list[float], n: int = 14) -> float | None:
    """Wilder's RSI: first averages are plain means of n moves, then n-1 / n smoothing."""
    if len(closes) < n + 1:
        return None
    moves = [b - a for a, b in zip(closes, closes[1:], strict=False)]
    gain = sum(max(m, 0) for m in moves[:n]) / n
    loss = sum(max(-m, 0) for m in moves[:n]) / n
    for m in moves[n:]:
        gain = (gain * (n - 1) + max(m, 0)) / n
        loss = (loss * (n - 1) + max(-m, 0)) / n
    if loss == 0:
        return 100.0 if gain > 0 else 50.0
    return 100 - 100 / (1 + gain / loss)


def macd(
    closes: list[float], fast: int = 12, slow: int = 26, signal: int = 9
) -> tuple[float, float] | None:
    """MACD line (fast EMA minus slow EMA) and its signal-period EMA."""
    if len(closes) < slow + signal - 1:
        return None
    fast_ema = ema_series(closes, fast)[slow - fast :]
    line = [f - s for f, s in zip(fast_ema, ema_series(closes, slow), strict=True)]
    return line[-1], ema(line, signal)


def volatility(closes: list[float], n: int = 20) -> float | None:
    """Annualised percent standard deviation of the last n daily log returns."""
    if len(closes) < n + 1 or min(closes[-n - 1 :]) <= 0:
        return None
    window = closes[-n - 1 :]
    returns = [log(b / a) for a, b in zip(window, window[1:], strict=False)]
    return stdev(returns) * sqrt(TRADING_DAYS) * 100


def atr(bars: list[dict], n: int = 14) -> float | None:
    """Wilder's average true range, seeded with the mean of the first n true ranges."""
    if len(bars) < n + 1:
        return None
    ranges = [bars[0]["high"] - bars[0]["low"]]
    for prev, bar in zip(bars, bars[1:], strict=False):
        ranges.append(
            max(
                bar["high"] - bar["low"],
                abs(bar["high"] - prev["close"]),
                abs(bar["low"] - prev["close"]),
            )
        )
    value = sum(ranges[1 : n + 1]) / n
    for r in ranges[n + 1 :]:
        value = (value * (n - 1) + r) / n
    return value


def crosses(closes: list[float], window: int = CROSS_WINDOW) -> tuple[bool, bool] | None:
    """(golden, death): the 50-day average crossed the 200-day one within the last window bars."""
    if len(closes) < 200 + window:
        return None
    before = closes[:-window]
    now50, now200 = sma(closes, 50), sma(closes, 200)
    then50, then200 = sma(before, 50), sma(before, 200)
    return then50 <= then200 and now50 > now200, then50 >= then200 and now50 < now200


def months_back(d: date, months: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    m += 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, m, day)
        except ValueError:
            continue
    raise AssertionError("unreachable")


def _covers(bars: list[dict], start: date) -> bool:
    # Allow a calendar-date backfill to start on the next trading day while requiring
    # near-complete history. Limit the allowance to 2% of the period and at most five days.
    period_days = (bars[-1]["date"] - start).days
    slack = max(1, min(5, period_days // 50))
    return bars[0]["date"] <= start + timedelta(days=slack)


def _close_on_or_before(bars: list[dict], target: date) -> float | None:
    if not _covers(bars, target):
        return None
    past = [b for b in bars if b["date"] <= target]
    return (past[-1] if past else bars[0])["close"]


def compute_metrics(bars: list[dict]) -> dict | None:
    """One metrics_latest row (without symbol) from adjusted bars, or None when there are none."""
    bars = [b for b in bars if b["close"] is not None]
    if not bars:
        return None
    for b in bars:
        b["high"] = b["close"] if b.get("high") is None else b["high"]
        b["low"] = b["close"] if b.get("low") is None else b["low"]
    closes = [b["close"] for b in bars]
    last = bars[-1]
    as_of, close = last["date"], last["close"]
    m = dict.fromkeys(METRIC_COLUMNS)
    m["as_of"], m["last_close"] = as_of, close

    prev = last["prev_close"] if last.get("prev_close") else None
    if prev is None and len(bars) > 1:
        prev = closes[-2]
    m["day_change_pct"] = pct_change(close, prev) if prev else None

    for key, start in (
        ("return_1w", as_of - timedelta(days=7)),
        ("return_1m", months_back(as_of, 1)),
        ("return_3m", months_back(as_of, 3)),
        ("return_6m", months_back(as_of, 6)),
        ("return_1y", months_back(as_of, 12)),
    ):
        old = _close_on_or_before(bars, start)
        m[key] = pct_change(close, old) if old else None

    year_start = months_back(as_of, 12)
    if _covers(bars, year_start):
        window = [b for b in bars if b["date"] >= year_start]
        m["high_52w"] = max(b["high"] for b in window)
        m["low_52w"] = min(b["low"] for b in window)
        m["dist_high_52w_pct"] = pct_change(close, m["high_52w"])
        m["dist_low_52w_pct"] = pct_change(close, m["low_52w"])

    for n in (20, 50, 200):
        m[f"sma_{n}"] = sma(closes, n)
        if m[f"sma_{n}"]:
            m[f"price_vs_sma_{n}_pct"] = pct_change(close, m[f"sma_{n}"])
    m["ema_20"] = ema(closes, 20)
    m["rsi_14"] = rsi(closes, 14)
    m["macd"], m["macd_signal"] = macd(closes) or (None, None)

    volumes = [b["volume"] for b in bars]
    if len(bars) >= 20 and None not in volumes[-20:]:
        m["avg_volume_20d"] = sum(volumes[-20:]) / 20
        if m["avg_volume_20d"]:
            m["volume_spike_ratio"] = volumes[-1] / m["avg_volume_20d"]
    m["volatility_20d"] = volatility(closes, 20)
    m["atr_14"] = atr(bars, 14)
    m["turnover"] = last.get("turnover")
    m["golden_cross"], m["death_cross"] = crosses(closes) or (None, None)
    return m
