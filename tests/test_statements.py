from datetime import date


def period(con, symbol, end, kind, **fields):
    cols = ["symbol", "period_end", "period_type", "financial_currency", *fields]
    marks = ", ".join("?" * len(cols))
    con.execute(
        f"INSERT INTO fundamental_periods ({', '.join(cols)}) VALUES ({marks})",
        [symbol, end, kind, "INR", *fields.values()],
    )


def test_yearly_and_quarterly_come_oldest_first_and_capped(con, client, seed):
    seed.instruments("ALFA")
    for year in range(2015, 2027):
        period(con, "ALFA", date(year, 3, 31), "annual", revenue=year * 1e7)
    period(con, "ALFA", date(2026, 6, 30), "quarterly", revenue=5e7, eps=2.5)
    body = client.get("/api/stocks/ALFA/statements").json()
    ends = [p["period_end"] for p in body["yearly"]]
    assert len(ends) == 8 and ends == sorted(ends) and ends[-1] == "2026-03-31"
    assert [p["period_end"] for p in body["quarterly"]] == ["2026-06-30"]
    assert body["quarterly"][0]["eps"] == 2.5
    assert body["financial_currency"] == "INR"


def test_missing_values_stay_null_not_zero(con, client, seed):
    seed.instruments("ALFA")
    period(con, "ALFA", date(2026, 3, 31), "annual", revenue=1e9)
    row = client.get("/api/stocks/ALFA/statements").json()["yearly"][0]
    assert row["revenue"] == 1e9
    assert row["net_income"] is None and row["total_debt"] is None


def test_stock_without_data_is_empty_and_unknown_is_404(client, seed):
    seed.instruments("BARE")
    body = client.get("/api/stocks/BARE/statements").json()
    assert body == {"financial_currency": None, "yearly": [], "quarterly": []}
    assert client.get("/api/stocks/NOPE/statements").status_code == 404
