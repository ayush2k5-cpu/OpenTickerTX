from datetime import date, datetime

import pytest

from opentickertx.fundamentals import write_symbol
from opentickertx.fundamentals_source import StatementPeriod


def seed_periods(con, seed, revenues, eps_values):
    seed.instruments("TREND")
    annual = [
        StatementPeriod("TREND", date(year, 3, 31), "annual", "USD", revenue=revenue, eps=eps)
        for year, (revenue, eps) in enumerate(zip(revenues, eps_values, strict=True), start=2021)
    ]
    latest_year = annual[-1].period_end.year
    quarterly = StatementPeriod(
        "TREND", date(latest_year, 6, 30), "quarterly", "USD", revenue=-1, eps=-1
    )
    with con.cursor() as cursor:
        write_symbol(cursor, "TREND", [quarterly, *reversed(annual)], None, datetime(2026, 11, 28))


@pytest.mark.parametrize("years", [4, 6])
def test_forecast_projects_each_annual_trend_two_years(con, seed, client, years):
    revenue = [100 * 1.2**i for i in range(6)]
    eps = [10 * 0.9**i for i in range(6)]
    seed_periods(con, seed, revenue[:years], eps[:years])

    response = client.get("/api/stocks/trend")

    assert response.status_code == 200
    detail = response.json()
    forecast = detail["forecast"]
    assert forecast["reasons"] == {"revenue": None, "eps": None}
    used = min(years, 5)
    for metric, values, growth in (("revenue", revenue, 0.2), ("eps", eps, -0.1)):
        series = forecast[metric]
        assert series["financial_currency"] == "USD"
        assert [point["period_end"] for point in series["past"]] == [
            f"{2021 + i}-03-31" for i in range(years - used, years)
        ]
        assert [point["value"] for point in series["past"]] == pytest.approx(
            values[years - used : years]
        )
        assert [point["year"] for point in series["projected"]] == [2021 + years, 2022 + years]
        assert [point["value"] for point in series["projected"]] == pytest.approx(
            [values[years - 1] * (1 + growth) ** i for i in (1, 2)]
        )
        assert series["r_squared"] == pytest.approx(1)
        assert series["yearly_growth"] == pytest.approx(growth)


@pytest.mark.parametrize(
    ("eps", "reason"),
    [
        ([10, 12, 14, None], "too_few_years"),
        ([10, -1, 14, 16], "non_positive"),
        ([10, 0, 14, 16], "non_positive"),
        ([10, 100, 10, 100], "poor_fit"),
    ],
)
def test_forecast_explains_why_it_is_unavailable(con, seed, client, eps, reason):
    seed_periods(con, seed, [100, 120, 144, 172.8], eps)

    response = client.get("/api/stocks/TREND")

    assert response.status_code == 200
    forecast = response.json()["forecast"]
    # EPS has no forecast, but revenue still does: the two are fitted separately.
    assert forecast["eps"] is None
    assert forecast["reasons"] == {"revenue": None, "eps": reason}
    assert len(forecast["revenue"]["projected"]) == 2


def test_no_annual_data_means_no_forecast(con, seed, client):
    seed.instruments("BARE")

    assert client.get("/api/stocks/BARE").json()["forecast"] is None
