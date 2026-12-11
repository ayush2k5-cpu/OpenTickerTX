from datetime import date

from fastapi import APIRouter

from opentickertx.routes.deps import Con
from opentickertx.store import latest_share_date

router = APIRouter(prefix="/api/sector-heatmap")


@router.get("")
def sector_heatmap(con: Con, as_of: date | None = None) -> dict:
    with con:
        con.begin()
        if as_of is None:
            as_of = latest_share_date(con)
        rows = con.execute(
            """
            SELECT trim(i.sector) AS sector, avg(m.day_change_pct), count(*)
            FROM daily_bars b
            JOIN instruments i USING (symbol)
            JOIN metrics_latest m ON m.symbol = b.symbol AND m.as_of = b.date
            WHERE b.date = ? AND i.active AND NOT i.is_index
              AND trim(i.sector) <> '' AND isfinite(m.day_change_pct)
            GROUP BY trim(i.sector)
            ORDER BY sector
            """,
            [as_of],
        ).fetchall()
        con.commit()

    return {
        "as_of": as_of,
        "sectors": [
            {"sector": sector, "day_change_pct": change, "stock_count": count}
            for sector, change, count in rows
        ],
    }
