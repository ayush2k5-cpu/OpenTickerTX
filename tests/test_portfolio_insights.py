from datetime import date

import pytest

from tests.test_portfolio import add, portfolio


def seed_fund(con, isin, value):
    today = date.today()
    con.execute(
        """
        INSERT INTO fund_holdings (account, isin, quantity, average_price, source, entered_on)
        VALUES ('Test', ?, 1, 100, 'manual', ?)
        """,
        [isin, today],
    )
    con.execute(
        "INSERT INTO fund_navs (isin, name, nav, nav_date) VALUES (?, 'Example fund', ?, ?)",
        [isin, value, today],
    )


def test_insights_use_nifty_then_mapped_yahoo_and_value_weight_scores(client, seed, con):
    values = {"PRIMARY": 110, "FALLBACK": 190, "UNMAPPED": 90, "MISSING": 20}
    seed.instruments(*values, "UNPRICED")
    con.execute("UPDATE instruments SET sector = ' Information Technology ' WHERE symbol='PRIMARY'")
    con.execute("UPDATE instruments SET sector = ' ' WHERE symbol = 'FALLBACK'")
    con.execute(
        """
        INSERT INTO fundamentals_latest (symbol, yf_sector) VALUES
            ('PRIMARY', 'Healthcare'), ('FALLBACK', 'Technology'), ('UNMAPPED', 'Industrials')
        """
    )
    con.execute(
        """
        INSERT INTO scores_latest (symbol, overall) VALUES
            ('PRIMARY', 8), ('UNMAPPED', 0), ('UNPRICED', 10)
        """
    )
    for symbol, value in values.items():
        seed.metrics_latest(symbol, last_close=value)
        assert add(client, symbol, quantity=1).status_code == 201
    assert add(client, "PRIMARY", account="Other", quantity=1).status_code == 201
    assert add(client, "UNPRICED").status_code == 201
    seed_fund(con, "INF000000001", 200)
    seed_fund(con, "INF000000002", 280)

    assert portfolio(client)["insights"] == {
        "sector_split": [
            {"sector": "Mutual funds", "share_pct": 48},
            {"sector": "Information Technology", "share_pct": 41},
            {"sector": "Unclassified", "share_pct": 11},
        ],
        "concentration_notices": [
            "PRIMARY is 22% of your portfolio.",
            "Information Technology is 41% of your portfolio.",
        ],
        "weighted_score": pytest.approx((220 * 8 + 90 * 0) / 310),
        "score_coverage_pct": pytest.approx(100 * 310 / 520),
    }


@pytest.mark.parametrize(
    ("value", "fund_value", "expected"),
    [
        (199, 601, []),
        (200, 600, []),
        (201, 599, ["FIRST is 20.1% of your portfolio.", "Healthcare is 40.1% of your portfolio."]),
    ],
)
def test_concentration_limits_use_total_portfolio_value(
    client, seed, con, value, fund_value, expected
):
    seed.instruments("FIRST", "SECOND")
    con.execute("UPDATE instruments SET sector = 'Healthcare'")
    for symbol, price in [("FIRST", value), ("SECOND", 200)]:
        seed.metrics_latest(symbol, last_close=price)
        assert add(client, symbol, quantity=1).status_code == 201
    seed_fund(con, "INF000000001", fund_value)

    assert portfolio(client)["insights"]["concentration_notices"] == expected


def test_one_unscored_stock_can_trigger_a_stock_notice_but_not_unclassified(client, seed):
    seed.instruments("FIRST")
    seed.metrics_latest("FIRST", last_close=100)
    assert add(client).status_code == 201

    assert portfolio(client)["insights"] == {
        "sector_split": [{"sector": "Unclassified", "share_pct": 100}],
        "concentration_notices": ["FIRST is 100% of your portfolio."],
        "weighted_score": None,
        "score_coverage_pct": 0,
    }


def test_funds_only_have_a_split_without_score_coverage_or_notices(client, con):
    seed_fund(con, "INF000000001", 100)

    assert portfolio(client)["insights"] == {
        "sector_split": [{"sector": "Mutual funds", "share_pct": 100}],
        "concentration_notices": [],
        "weighted_score": None,
        "score_coverage_pct": None,
    }
