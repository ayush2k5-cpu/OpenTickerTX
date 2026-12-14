import pytest


def test_stock_detail_sector_averages_use_latest_nifty_500_and_count_each_metric(client, con, seed):
    seed.instruments("A", "B", "C", "D", "OTHER", "OLD", "OUTSIDE", "UNKNOWN")
    con.execute(
        """
        UPDATE instruments SET sector = 'Information Technology'
        WHERE symbol IN ('A', 'C', 'D', 'OLD', 'OUTSIDE')
        """
    )
    con.execute("UPDATE instruments SET sector = 'Realty' WHERE symbol = 'OTHER'")
    con.execute(
        """
        INSERT INTO index_members VALUES
            ('Nifty 500', 'A', '2026-01-01'), ('Nifty 500', 'A', '2026-02-01'),
            ('Nifty 500', 'B', '2026-02-01'), ('Nifty 500', 'C', '2026-02-01'),
            ('Nifty 500', 'D', '2026-02-01'), ('Nifty 500', 'OTHER', '2026-02-01'),
            ('Nifty 500', 'OLD', '2026-01-01'), ('Nifty 500', 'UNKNOWN', '2026-02-01'),
            ('Nifty 100', 'OUTSIDE', '2026-02-01')
        """
    )
    con.execute(
        """
        INSERT INTO fundamentals_latest (symbol, yf_sector, pe, pb, dividend_yield) VALUES
            ('A', 'Real Estate', 10, 1, 0),
            ('B', ' Technology ', 20, 2, 0.02),
            ('C', NULL, 30, NULL, 0.04),
            ('D', NULL, 40, NULL, NULL),
            ('OTHER', 'Technology', 100, 10, 0.5),
            ('OLD', NULL, 100, 10, 0.5),
            ('OUTSIDE', NULL, 100, 10, 0.5),
            ('UNKNOWN', 'Unmapped sector', 100, 10, 0.5)
        """
    )

    for symbol in ("A", "B"):
        response = client.get(f"/api/stocks/{symbol}")
        assert response.status_code == 200
        detail = response.json()
        assert detail["sector"] == "Information Technology"
        assert detail["fundamentals"]["sector_averages"] == {
            "pe": {"average": 25, "count": 4},
            "dividend_yield": {"average": pytest.approx(0.02), "count": 3},
        }

    detail = client.get("/api/stocks/UNKNOWN").json()
    assert detail["sector"] is None
    assert detail["fundamentals"]["sector_averages"] == {}
