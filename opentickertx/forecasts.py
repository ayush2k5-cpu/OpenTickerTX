"""Two-year projections from log-linear fits to annual statement values."""

from datetime import date
from math import exp, expm1, isfinite, log
from statistics import linear_regression, mean
from typing import Literal

Reason = Literal["too_few_years", "non_positive", "poor_fit", "out_of_range"]
AnnualRow = tuple[date, str | None, float | None, float | None]


def _fit(
    observations: list[tuple[date, str | None, float]],
) -> tuple[dict | None, Reason | None]:
    if len(observations) < 4:
        return None, "too_few_years"
    if any(value <= 0 for _, _, value in observations):
        return None, "non_positive"

    times = range(len(observations))
    logs = [log(value) for _, _, value in observations]
    average = mean(logs)
    centered = [value - average for value in logs]
    slope, intercept = linear_regression(times, centered)
    total = sum(value**2 for value in centered)
    residual = sum((value - (intercept + slope * t)) ** 2 for t, value in enumerate(centered))
    r_squared = 1 - residual / total if total else 1.0
    if r_squared < 0.6:
        return None, "poor_fit"

    last_period, currency, _ = observations[-1]
    try:
        projected = [
            {
                "year": last_period.year + offset,
                "value": exp(average + (intercept + slope * (times[-1] + offset))),
            }
            for offset in (1, 2)
        ]
    except OverflowError:
        return None, "out_of_range"
    if any(point["value"] == 0 for point in projected):
        return None, "out_of_range"

    return {
        "financial_currency": currency,
        "past": [
            {"period_end": period.isoformat(), "value": value} for period, _, value in observations
        ],
        "projected": projected,
        "r_squared": r_squared,
        "yearly_growth": expm1(slope),
    }, None


def trend_forecast(rows: list[AnnualRow]) -> dict | None:
    """Fit revenue and EPS independently from annual rows ordered oldest first.

    None when there are no annual rows at all; otherwise each metric holds its series or None,
    and `reasons` says why a metric has no forecast.
    """
    if not rows:
        return None
    forecast: dict = {"reasons": {}}
    for column, metric in enumerate(("revenue", "eps"), start=2):
        values = [
            (row[0], row[1], value)
            for row in rows
            if (value := row[column]) is not None and isfinite(value)
        ]
        forecast[metric], forecast["reasons"][metric] = _fit(values[-5:])
    return forecast
