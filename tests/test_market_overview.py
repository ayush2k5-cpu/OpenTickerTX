import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from opentickertx.api import create_app
from opentickertx.fake_source import FakeMarketSource
from opentickertx.refresh import Refresher

SESSION = date(2026, 11, 19)
YEAR_AGO = SESSION - timedelta(days=364)
OVERVIEW = "/api/market/overview"


def bar(day, close=100, **fields):
    return {
        "date": day.isoformat(),
        "close": close,
        "open": close,
        "high": close,
        "low": close,
        "prev_close": None,
        "volume": 10,
        **fields,
    }


@pytest.fixture
def market_client(con, tmp_path):
    bars = {}
    for n in range(1, 12):
        for prefix, close in (("UP", 100 + n), ("DOWN", 100 - n)):
            bars[f"{prefix}{n:02}"] = [
                bar(YEAR_AGO, high=150, low=50),
                bar(
                    SESSION,
                    close,
                    high=160 if close == 111 else close,
                    low=40 if close == 89 else close,
                    volume=1000 + close,
                    turnover=2000 - close,
                ),
            ]
    bars["FLAT"] = [bar(SESSION, prev_close=100, volume=5000)]
    bars["NEW"] = [bar(SESSION, turnover=9000)]
    bars["STALE"] = [bar(YEAR_AGO, 500, prev_close=1, volume=100000, turnover=1000000)]
    (tmp_path / "instruments.json").write_text(json.dumps([{"symbol": s} for s in bars]))
    (tmp_path / "bars.json").write_text(json.dumps(bars))
    indices = {
        "Nifty 50": [
            bar(SESSION - timedelta(days=2), 204),
            bar(SESSION - timedelta(days=1), 200),
            bar(SESSION, 210),
            bar(SESSION + timedelta(days=1), 220),
        ],
        "India VIX": [bar(SESSION, 15, prev_close=20, volume=1000000)],
        "Nifty IT": [bar(YEAR_AGO)],
    }
    (tmp_path / "index_bars.json").write_text(json.dumps(indices))
    source = FakeMarketSource(tmp_path)
    # The last session in the fixture has an index bar but no share bars.
    refresh = Refresher(con, source, today=lambda: SESSION + timedelta(days=1))
    assert refresh.run()
    with TestClient(create_app(con, refresher=refresh), base_url="http://127.0.0.1") as client:
        yield client


@pytest.fixture
def market(market_client):
    response = market_client.get(OVERVIEW)
    assert response.status_code == 200
    return response.json()


def test_overview_uses_latest_share_session_for_indices_and_trends(market, market_client):
    health = market_client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["data_as_of"] == SESSION.isoformat()
    assert market["as_of"] == SESSION.isoformat()
    assert market["indices"] == [
        {
            "symbol": "Nifty 50",
            "last_close": 210,
            "day_change_pct": pytest.approx(5),
            "trend": [204, 200, 210],
        },
        {"symbol": "India VIX", "last_close": 15, "day_change_pct": -25, "trend": [15]},
    ]


def test_overview_ranks_ten_equities_per_list_and_counts_the_full_market(market):
    winners = [f"UP{n:02}" for n in range(11, 1, -1)]
    losers = [f"DOWN{n:02}" for n in range(11, 1, -1)]
    assert [row["symbol"] for row in market["gainers"]] == winners
    assert [row["symbol"] for row in market["losers"]] == losers
    assert [row["symbol"] for row in market["most_active_by_volume"]] == ["FLAT", *winners[:9]]
    assert [row["symbol"] for row in market["most_active_by_turnover"]] == ["NEW", *losers[:9]]
    assert market["gainers"][0]["day_change_pct"] == pytest.approx(11)
    assert market["losers"][0]["day_change_pct"] == pytest.approx(-11)
    assert market["most_active_by_volume"][0]["volume"] == 5000
    assert market["most_active_by_turnover"][0]["turnover"] == 9000
    assert market["breadth"] == {"advances": 11, "declines": 11, "unchanged": 1}
    assert market["highs_lows_52w"] == {"highs": 1, "lows": 1, "eligible": 22}


def test_overview_of_empty_store(client):
    response = client.get(OVERVIEW)
    assert response.status_code == 200
    assert response.json() == {
        "as_of": None,
        "indices": [],
        "gainers": [],
        "losers": [],
        "most_active_by_volume": [],
        "most_active_by_turnover": [],
        "breadth": {"advances": 0, "declines": 0, "unchanged": 0},
        "highs_lows_52w": {"highs": 0, "lows": 0, "eligible": 0},
        "mood": None,
    }
