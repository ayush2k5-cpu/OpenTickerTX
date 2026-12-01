"""Pure indicator maths over daily bars (oldest first, adjusted).

Every function returns None when the series is too short, never a number built on partial data.
Percent fields are percents (5.0 means 5 percent).
"""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cached_property, lru_cache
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


def _wilder_series(values: list[float], n: int) -> list[float]:
    if len(values) < n:
        return []
    result = [sum(values[:n]) / n]
    for value in values[n:]:
        result.append((result[-1] * (n - 1) + value) / n)
    return result


def _rsi_series(closes: list[float], n: int) -> list[float]:
    moves = [b - a for a, b in zip(closes, closes[1:], strict=False)]
    gains = _wilder_series([max(m, 0) for m in moves], n)
    losses = _wilder_series([max(-m, 0) for m in moves], n)
    return [
        100 - 100 / (1 + gain / loss) if loss else (100.0 if gain else 50.0)
        for gain, loss in zip(gains, losses, strict=True)
    ]


def rsi(closes: list[float], n: int = 14) -> float | None:
    """Wilder's RSI seeded with the mean gains and losses of the first n moves."""
    values = _rsi_series(closes, n)
    return values[-1] if values else None


def _macd_line(closes: list[float], fast: int, slow: int) -> list[float]:
    fast_ema = ema_series(closes, fast)[slow - fast :]
    return [f - s for f, s in zip(fast_ema, ema_series(closes, slow), strict=True)]


def macd(
    closes: list[float], fast: int = 12, slow: int = 26, signal: int = 9
) -> tuple[float, float] | None:
    """MACD line (fast EMA minus slow EMA) and its signal-period EMA."""
    if len(closes) < slow + signal - 1:
        return None
    line = _macd_line(closes, fast, slow)
    return line[-1], ema(line, signal)


def volatility(closes: list[float], n: int = 20) -> float | None:
    """Annualised percent standard deviation of the last n daily log returns."""
    if len(closes) < n + 1 or min(closes[-n - 1 :]) <= 0:
        return None
    window = closes[-n - 1 :]
    returns = [log(b / a) for a, b in zip(window, window[1:], strict=False)]
    return stdev(returns) * sqrt(TRADING_DAYS) * 100


def _atr_series(highs: list, lows: list, closes: list, n: int) -> list[float]:
    ranges = [
        max(h - low, abs(h - prev), abs(low - prev))
        for h, low, prev in zip(highs[1:], lows[1:], closes, strict=False)
    ]
    return _wilder_series(ranges, n)


def atr(bars: list[dict], n: int = 14) -> float | None:
    """Wilder's average true range over moves from the previous close."""
    values = _atr_series(
        [b["high"] for b in bars], [b["low"] for b in bars], [b["close"] for b in bars], n
    )
    return values[-1] if values else None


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


RETURN_MONTHS = {"return_1m": 1, "return_3m": 3, "return_6m": 6, "return_1y": 12}
YEAR_FIELDS = {"high_52w", "low_52w", "dist_high_52w_pct", "dist_low_52w_pct"}


@lru_cache(maxsize=8192)
def period_start(field: str, as_of: date) -> date | None:
    if field == "return_1w":
        return as_of - timedelta(days=7)
    months = 12 if field in YEAR_FIELDS else RETURN_MONTHS.get(field)
    return months_back(as_of, months) if months else None


def covers_period(first: date, as_of: date, start: date) -> bool:
    slack = max(1, min(5, (as_of - start).days // 50))
    return first <= start + timedelta(days=slack)


@dataclass
class MetricHistory:
    """Oldest-first columns on one adjustment basis. Each value uses only its prefix."""

    dates: list[date]
    closes: list[float]
    highs: list[float]
    lows: list[float]
    previous: list
    volumes: list
    turnovers: list

    @cached_property
    def _rsi(self):
        return _rsi_series(self.closes, 14)

    @cached_property
    def _atr(self):
        return _atr_series(self.highs, self.lows, self.closes, 14)

    @cached_property
    def _macd(self):
        return _macd_line(self.closes, 12, 26)

    def value(self, field: str, i: int):
        end = i + 1
        as_of, close = self.dates[i], self.closes[i]
        if field == "as_of":
            return as_of
        if field == "last_close":
            return close
        if field == "day_change_pct":
            prev = self.previous[i] or (self.closes[i - 1] if i else None)
            return pct_change(close, prev) if prev else None
        if field == "turnover":
            return self.turnovers[i]

        start = period_start(field, as_of)
        if start is not None:
            if not covers_period(self.dates[0], as_of, start):
                return None
            if field.startswith("return_"):
                j = max(0, bisect_right(self.dates, start, 0, end) - 1)
                return pct_change(close, self.closes[j])
            j = bisect_left(self.dates, start, 0, end)
            extreme = max(self.highs[j:end]) if "high" in field else min(self.lows[j:end])
            return pct_change(close, extreme) if field.startswith("dist_") else extreme

        if field.startswith(("sma_", "price_vs_sma_")):
            n = int(field.removesuffix("_pct").rsplit("_", 1)[1])
            mean = sma(self.closes[max(0, end - n) : end], n)
            if field.startswith("sma_"):
                return mean
            return pct_change(close, mean) if mean else None
        if field == "ema_20":
            return ema(self.closes[:end], 20)
        if field == "rsi_14":
            return self._rsi[i - 14] if i >= 14 else None
        if field == "atr_14":
            return self._atr[i - 14] if i >= 14 else None
        if field in ("macd", "macd_signal"):
            if end < 34:
                return None
            return self._macd[end - 26] if field == "macd" else ema(self._macd[: end - 25], 9)
        if field in ("avg_volume_20d", "volume_spike_ratio"):
            window = self.volumes[max(0, end - 20) : end]
            mean = sma(window, 20) if None not in window else None
            if field == "avg_volume_20d":
                return mean
            return window[-1] / mean if mean else None
        if field == "volatility_20d":
            return volatility(self.closes[max(0, end - 21) : end])
        if field in ("golden_cross", "death_cross"):
            pair = crosses(self.closes[max(0, end - 200 - CROSS_WINDOW) : end])
            return pair[field == "death_cross"] if pair else None
        raise KeyError(field)


def compute_metrics(bars: list[dict]) -> dict | None:
    """One metrics_latest row (without symbol) from adjusted bars, or None when there are none."""
    bars = [b for b in bars if b["close"] is not None]
    if not bars:
        return None
    history = MetricHistory(
        [b["date"] for b in bars],
        [b["close"] for b in bars],
        [b["close"] if b.get("high") is None else b["high"] for b in bars],
        [b["close"] if b.get("low") is None else b["low"] for b in bars],
        [b.get("prev_close") for b in bars],
        [b["volume"] for b in bars],
        [b.get("turnover") for b in bars],
    )
    return {field: history.value(field, len(bars) - 1) for field in METRIC_COLUMNS}
