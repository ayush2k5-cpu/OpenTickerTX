from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from opentickertx.api import create_app
from opentickertx.fake_source import FakeMarketSource
from opentickertx.refresh import Refresher
from opentickertx.store import open_store


class Seeder:
    def __init__(self, con):
        self.con = con

    def instruments(self, *symbols: str) -> None:
        for s in symbols:
            self.con.execute(
                "INSERT INTO instruments (symbol, name, series) VALUES (?, ?, 'EQ')", [s, s]
            )

    def daily_bars(self, symbol: str, bars: list[dict]) -> None:
        """Each bar needs date, close and volume; other prices default to close."""
        for b in bars:
            c = b["close"]
            self.con.execute(
                "INSERT INTO daily_bars (symbol, date, open, high, low, close, prev_close, volume)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    symbol,
                    b["date"],
                    b.get("open", c),
                    b.get("high", c),
                    b.get("low", c),
                    c,
                    b.get("prev_close", c),
                    b["volume"],
                ],
            )

    def adjustment_factors(self, symbol: str, factors: dict[date, float]) -> None:
        for d, f in factors.items():
            self.con.execute("INSERT INTO adjustment_factors VALUES (?, ?, ?)", [symbol, d, f])

    def metrics_latest(self, symbol: str, **fields) -> None:
        cols = ["symbol", *fields]
        marks = ", ".join("?" * len(cols))
        self.con.execute(
            "INSERT INTO metrics_latest (" + ", ".join(cols) + ") VALUES (" + marks + ")",
            [symbol, *fields.values()],
        )

    def watchlist(self, *symbols: str) -> None:
        for i, s in enumerate(symbols):
            self.con.execute("INSERT INTO watchlist (symbol, position) VALUES (?, ?)", [s, i])


@pytest.fixture
def con(tmp_path):
    con = open_store(tmp_path / "data" / "test.duckdb")
    yield con
    con.close()


@pytest.fixture
def seed(con) -> Seeder:
    return Seeder(con)


@pytest.fixture
def web_dist(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>OpenTickerTX UI</html>")
    return dist


@pytest.fixture
def client(con, web_dist) -> TestClient:
    source = FakeMarketSource(Path(__file__).parent / "fixtures")
    return TestClient(
        create_app(con, web_dist, Refresher(con, source)), base_url="http://127.0.0.1"
    )
