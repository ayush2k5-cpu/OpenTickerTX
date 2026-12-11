from datetime import date, timedelta

import pytest

PORTFOLIO = "/api/portfolio"
HOLDINGS = f"{PORTFOLIO}/holdings"


def add(client, symbol="FIRST", account="Zerodha", quantity=2, average_price=80):
    return client.post(
        HOLDINGS,
        json={
            "account": account,
            "symbol": symbol,
            "quantity": quantity,
            "average_price": average_price,
        },
    )


def portfolio(client):
    response = client.get(PORTFOLIO)
    assert response.status_code == 200
    return response.json()


def test_portfolio_combines_accounts_and_excludes_unpriced_stocks_from_totals(client, seed, con):
    seed.instruments("FIRST", "FUND", "EMPTY")
    con.execute("UPDATE instruments SET is_fund = TRUE WHERE symbol = 'FUND'")
    seed.metrics_latest("FIRST", last_close=110, day_change_pct=10)
    seed.metrics_latest("FUND", last_close=45, day_change_pct=-10)
    con.execute("INSERT INTO scores_latest (symbol, overall) VALUES ('FIRST', 6.5)")

    assert add(client, " first ", " Zerodha ").status_code == 201
    assert add(client, "FIRST", "Other", quantity=3, average_price=100).status_code == 201
    assert add(client, "FUND", quantity=4, average_price=50).status_code == 201
    assert add(client, "EMPTY").status_code == 201
    assert add(client, "EMPTY", "Other").status_code == 201

    result = portfolio(client)
    assert result["accounts"] == ["Other", "Zerodha"]
    assert result["totals"] == {
        "invested": 660,
        "value": 730,
        "gain": 70,
        "gain_pct": pytest.approx(100 * 70 / 660),
        "day_change": pytest.approx(30),
        "day_change_pct": pytest.approx(100 * 30 / 700),
        "unpriced": 1,
        "funds_without_day_change": 0,
    }
    first, fund, unpriced = result["rows"]
    lines = first.pop("lines")
    assert first == {
        "symbol": "FIRST",
        "name": "FIRST",
        "quantity": 5,
        "average_price": 92,
        "invested": 460,
        "price": 110,
        "value": 550,
        "gain": 90,
        "gain_pct": pytest.approx(100 * 90 / 460),
        "day_change": pytest.approx(50),
        "share_pct": pytest.approx(100 * 550 / 730),
        "score": 6.5,
    }
    assert [line["account"] for line in lines] == ["Other", "Zerodha"]
    assert lines[1] == {
        "id": lines[1]["id"],
        "account": "Zerodha",
        "quantity": 2,
        "average_price": 80,
        "source": "manual",
        "entered_on": date.today().isoformat(),
        "adjustment": None,
    }
    assert fund["symbol"] == "FUND"
    assert fund["day_change"] == pytest.approx(-20)
    assert unpriced["symbol"] == "EMPTY"
    assert unpriced["invested"] == 320
    for key in ("price", "value", "gain", "gain_pct", "day_change", "share_pct", "score"):
        assert unpriced[key] is None


def test_add_holding_rejects_unknown_symbols_indices_and_duplicates(client, seed, con):
    seed.instruments("FIRST", "INDEX")
    con.execute("UPDATE instruments SET is_index = TRUE WHERE symbol = 'INDEX'")
    assert add(client, "MISSING").status_code == 404
    assert add(client, " index ").status_code == 404
    assert add(client).status_code == 201
    assert add(client, " first ", " Zerodha ", quantity=9).status_code == 409
    assert portfolio(client)["rows"][0]["quantity"] == 2


@pytest.mark.parametrize(
    "fields",
    [
        {"account": "  "},
        {"account": "A" * 41},
        {"quantity": 0},
        {"quantity": "Infinity"},
        {"average_price": -1},
        {"average_price": "NaN"},
    ],
)
def test_add_holding_rejects_invalid_fields(client, seed, fields):
    seed.instruments("FIRST")
    assert add(client, **fields).status_code == 422
    assert portfolio(client)["rows"] == []


def test_edit_and_delete_holdings(client, seed, con):
    seed.instruments("FIRST", "SECOND")
    assert add(client).status_code == 201
    assert add(client, "SECOND").status_code == 201
    holding = portfolio(client)["rows"][0]["lines"][0]
    path = f"{HOLDINGS}/{holding['id']}"
    yesterday = date.today() - timedelta(days=1)
    con.execute("UPDATE holdings SET entered_on = ? WHERE id = ?", [yesterday, holding["id"]])

    assert client.put(path, json={"quantity": 9, "average_price": 0}).status_code == 422
    assert client.put(path, json={"quantity": 7.5, "average_price": 40}).status_code == 204
    edited = portfolio(client)["rows"][0]["lines"][0]
    assert edited == {
        **holding,
        "quantity": 7.5,
        "average_price": 40,
        "entered_on": date.today().isoformat(),
    }

    assert client.delete(path).status_code == 204
    assert client.delete(path).status_code == 404
    assert client.put(path, json={"quantity": 7.5, "average_price": 40}).status_code == 404
    assert [row["symbol"] for row in portfolio(client)["rows"]] == ["SECOND"]

    assert client.delete(PORTFOLIO).status_code == 204
    assert portfolio(client) == {
        "accounts": [],
        "rows": [],
        "funds": [],
        "insights": {
            "sector_split": [],
            "concentration_notices": [],
            "weighted_score": None,
            "score_coverage_pct": None,
        },
        "zerodha": "no_key",
        "totals": {
            "invested": 0,
            "value": 0,
            "gain": 0,
            "gain_pct": None,
            "day_change": 0,
            "day_change_pct": None,
            "unpriced": 0,
            "funds_without_day_change": 0,
        },
    }


def test_apply_adjustment_uses_product_in_the_holding_date_window(client, seed, con):
    seed.instruments("FIRST")
    today = date.today()
    entered = today - timedelta(days=5)
    (holding_id,) = con.execute(
        """
        INSERT INTO holdings (account, symbol, quantity, average_price, source, entered_on)
        VALUES ('Other', 'FIRST', 8, 200, 'import', ?) RETURNING id
        """,
        [entered],
    ).fetchone()
    assert add(client).status_code == 201
    con.executemany(
        """
        INSERT INTO corporate_actions (symbol, ex_date, kind, adjustment_factor)
        VALUES ('FIRST', ?, ?, ?)
        """,
        [
            (entered - timedelta(days=1), "split", 0.2),
            (entered, "bonus", 0.5),
            (today - timedelta(days=2), "bonus", 0.5),
            (today - timedelta(days=1), "dividend", 0.1),
            (today, "split", 0.25),
            (today + timedelta(days=1), "bonus", 0.5),
        ],
    )

    row = portfolio(client)["rows"][0]
    imported, manual = row["lines"]
    path = f"{HOLDINGS}/{holding_id}/apply-adjustment"
    assert row["quantity"] == 10
    assert imported["quantity"] == 8
    assert imported["average_price"] == 200
    assert imported["adjustment"] == {"factor": 0.125, "new_quantity": 64, "new_average_price": 25}
    assert manual["adjustment"] is None
    assert client.post(f"{HOLDINGS}/{manual['id']}/apply-adjustment").status_code == 409

    assert client.post(path).status_code == 204
    updated = portfolio(client)["rows"][0]
    assert updated["quantity"] == 66
    assert updated["invested"] == row["invested"]
    assert updated["lines"] == [
        {
            **imported,
            "quantity": 64,
            "average_price": 25,
            "entered_on": today.isoformat(),
            "adjustment": None,
        },
        manual,
    ]
    assert client.post(path).status_code == 409
    assert client.delete(f"{HOLDINGS}/{holding_id}").status_code == 204
    assert client.post(path).status_code == 404


def test_priced_holding_without_previous_close_has_no_day_change(client, seed):
    seed.instruments("FIRST", "SECOND")
    seed.metrics_latest("FIRST", last_close=100, day_change_pct=5)
    seed.metrics_latest("SECOND", last_close=110)
    assert add(client).status_code == 201
    assert add(client, "SECOND").status_code == 201
    result = portfolio(client)
    assert [row["symbol"] for row in result["rows"]] == ["SECOND", "FIRST"]
    assert result["rows"][0]["day_change"] is None
    assert result["totals"]["day_change"] is None
    assert result["totals"]["day_change_pct"] is None
