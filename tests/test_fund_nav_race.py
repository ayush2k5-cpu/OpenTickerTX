from datetime import date

from opentickertx.amfi import Scheme
from opentickertx.fund_navs import refresh_held
from opentickertx.store import open_store


def test_a_fund_deleted_during_the_download_leaves_no_nav(tmp_path):
    isin = "INF000000001"
    with open_store(tmp_path / "race.duckdb") as con:
        con.execute(
            "INSERT INTO fund_holdings (account, isin, quantity, average_price, source, entered_on)"
            " VALUES ('A', ?, 1, 1, 'manual', ?)",
            [isin, date(2026, 12, 1)],
        )

        class DeletesWhileDownloading:
            def schemes(self):
                con.execute("DELETE FROM fund_holdings")
                return {isin: Scheme(isin, "Made Up Fund", 10.0, date(2026, 12, 4))}

        assert refresh_held(con, DeletesWhileDownloading())
        assert con.execute("SELECT count(*) FROM fund_navs").fetchone() == (0,)
