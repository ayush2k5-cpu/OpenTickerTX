"""Time a five-year All stocks request with python -m scripts.TimeBacktest from the repo.

Measured on the development machine with Python 3.12 and DuckDB 2.0.1: 8.27 seconds
for 3,100 stocks, 1,305 weekdays and 50 swaps, including HTTP serialization.
Synthetic data generation is outside the timed interval.
"""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from fastapi.testclient import TestClient

from opentickertx.api import create_app
from opentickertx.fake_source import FakeMarketSource
from opentickertx.refresh import Refresher
from opentickertx.store import open_store


def main():
    with TemporaryDirectory(dir=".") as folder, open_store(Path(folder) / "made-up.duckdb") as con:
        con.execute("""
            CREATE TEMP TABLE calendar AS
            SELECT d::DATE AS day, row_number() OVER (ORDER BY d) AS n
            FROM generate_series(DATE '2020-01-01', DATE '2024-12-31', INTERVAL 1 DAY) days(d)
            WHERE isodow(d) <= 5
        """)
        con.execute("""
            INSERT INTO instruments (symbol) SELECT 'MADE' || i FROM range(3100) stocks(i)
        """)
        con.execute("""
            INSERT INTO daily_bars (symbol, date, close)
            SELECT 'Nifty 50', day, 1000 + n/10 FROM calendar
        """)
        con.execute("""
            INSERT INTO daily_bars
                (symbol, date, open, high, low, close, prev_close, volume, turnover)
            SELECT symbol, day, p, p+1, p-1, p, NULL, 200000, p*200000
            FROM (SELECT 'MADE' || i AS symbol, day,
                         100 + i%50 + (i%3-1)*n/50 + 4*sin((n+i)/12) AS p
                  FROM range(3100) stocks(i) CROSS JOIN calendar)
        """)
        days = con.execute("SELECT count(*) FROM calendar").fetchone()[0]
        source = FakeMarketSource(Path(folder))
        app = create_app(con, refresher=Refresher(con, source))
        definition = {
            "universe": "all",
            "conditions": [
                {"field": "return_3m", "op": "gt", "value": 0},
                {"field": "price_vs_sma_200_pct", "op": "gt", "value": 0},
                {"field": "rsi_14", "op": "gt", "value": 40},
            ],
        }
        with TestClient(app, base_url="http://127.0.0.1") as client:
            start = perf_counter()
            response = client.post("/api/backtest", json=definition)
            response.raise_for_status()
            elapsed = perf_counter() - start
        swaps = len(response.json()["periods"])
        print(f"3100 stocks x {days} weekdays, {swaps} swaps: {elapsed:.2f} s")


if __name__ == "__main__":
    main()
