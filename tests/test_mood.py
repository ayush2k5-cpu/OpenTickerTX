import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from opentickertx.api import create_app
from opentickertx.fake_source import FakeMarketSource
from opentickertx.mood import COMPONENTS, mood_rows, percentile_scores, why, zone
from opentickertx.refresh import Refresher

START = date(2026, 1, 1)


def days(n: int) -> list[date]:
    return [START + timedelta(days=i) for i in range(n)]


def test_percentile_of_a_rising_series_ranks_the_last_value_near_the_top():
    raw = {d: float(i) for i, d in enumerate(days(25))}
    scores = percentile_scores(raw)
    assert scores[days(25)[-1]] == pytest.approx(98)
    assert scores[days(20)[-1]] == pytest.approx(97.5)
    assert len(scores) == 6
    assert percentile_scores(raw, invert=True)[days(25)[-1]] == pytest.approx(2)


def test_percentile_needs_history_and_centres_a_flat_series():
    assert percentile_scores({d: 1.0 for d in days(19)}) == {}
    assert set(percentile_scores({d: 1.0 for d in days(25)}).values()) == {50}


def test_percentile_ignores_values_older_than_a_year():
    old = {START - timedelta(days=400 + i): 1000.0 for i in range(30)}
    recent = {d: float(i) for i, d in enumerate(days(20))}
    assert percentile_scores({**old, **recent})[days(20)[-1]] == pytest.approx(97.5)


def test_score_is_the_equal_weight_mean_of_all_five_components():
    n = 150
    rows = mood_rows(
        advances_declines={d: (10 + i, 10) for i, d in enumerate(days(n))},
        highs_lows={d: (i + 1, 5) for i, d in enumerate(days(n))},
        turnover={d: 100.0 + i for i, d in enumerate(days(n))},
        vix={d: 30.0 - i * 0.1 for i, d in enumerate(days(n))},
        nifty={d: 100.0 + i for i, d in enumerate(days(n))},
    )
    last = rows[-1]
    parts = [last[key] for key in COMPONENTS]
    assert None not in parts
    assert last["date"] == days(n)[-1]
    assert last["score"] == pytest.approx(sum(parts) / 5)
    assert last["vix"] > 90


def test_missing_components_are_left_out_of_the_score():
    rows = mood_rows(
        advances_declines={},
        highs_lows={},
        turnover={},
        vix={d: float(i) for i, d in enumerate(days(25))},
        nifty={},
    )
    assert len(rows) == 6
    last = rows[-1]
    assert last["vix"] == pytest.approx(2)
    assert last["score"] == last["vix"]
    assert [key for key in COMPONENTS if last[key] is None] == [
        "breadth",
        "highs_lows",
        "momentum",
        "turnover",
    ]


def test_no_inputs_give_no_rows():
    assert mood_rows({}, {}, {}, {}, {}) == []


@pytest.mark.parametrize(
    "score, label",
    [(0, "Ice Cold"), (29.9, "Ice Cold"), (30, "Chill"), (49.9, "Chill")]
    + [(50, "Heating Up"), (69.9, "Heating Up"), (70, "On Fire"), (100, "On Fire")],
)
def test_zone_boundaries(score, label):
    assert zone(score) == label


def test_why_names_the_two_components_furthest_from_neutral():
    parts = {"breadth": 90, "highs_lows": 52, "vix": 15, "momentum": 50, "turnover": 60}
    assert why(60.0, parts) == (
        "Heating Up at 60. Biggest pushes: advancers outpacing decliners and elevated India VIX."
    )


def test_why_with_one_component_names_just_that_one():
    assert why(20.0, {"turnover": 20}) == "Ice Cold at 20. Biggest pushes: light market turnover."


@pytest.fixture
def overview(con, tmp_path):
    sessions = []
    day = date(2026, 11, 19)
    while len(sessions) < 40:
        if day.weekday() < 5:
            sessions.append(day)
        day -= timedelta(days=1)
    sessions.reverse()

    def bar(d, close, **fields):
        return {
            "date": d.isoformat(),
            "close": close,
            "open": close,
            "high": close,
            "low": close,
            "prev_close": None,
            "volume": 10,
            **fields,
        }

    bars = {}
    for j in range(4):
        close, series = 100.0, []
        for k, d in enumerate(sessions):
            close += -1 if (k + j) % 3 == 0 else 1
            series.append(bar(d, close, turnover=1000 + 10 * k))
        bars[f"S{j}"] = series
    (tmp_path / "instruments.json").write_text(json.dumps([{"symbol": s} for s in bars]))
    (tmp_path / "bars.json").write_text(json.dumps(bars))
    indices = {
        "Nifty 50": [bar(d, 100 + k) for k, d in enumerate(sessions)],
        "India VIX": [bar(d, 20 + k % 7) for k, d in enumerate(sessions)],
    }
    (tmp_path / "index_bars.json").write_text(json.dumps(indices))
    refresh = Refresher(
        con, FakeMarketSource(tmp_path), today=lambda: sessions[-1] + timedelta(days=1)
    )
    assert refresh.run()
    with TestClient(create_app(con, refresher=refresh), base_url="http://127.0.0.1") as client:
        return client.get("/api/market/overview").json(), sessions


def test_overview_mood_block_has_score_zone_components_why_and_history(overview):
    data, sessions = overview
    mood = data["mood"]
    assert mood["date"] == sessions[-1].isoformat()
    assert 0 <= mood["score"] <= 100
    assert mood["zone"] == zone(mood["score"])
    assert set(mood["components"]) == {"breadth", "vix", "turnover"}
    assert all(0 <= v <= 100 for v in mood["components"].values())
    assert mood["missing"] == ["highs_lows", "momentum"]
    assert mood["why"].startswith(f"{mood['zone']} at {mood['score']:.0f}. Biggest pushes: ")
    history = mood["history"]
    assert [h["date"] for h in history] == sorted(h["date"] for h in history)
    assert history[0]["date"] == sessions[19].isoformat()
    assert len(history) == 21
    assert history[-1] == {"date": mood["date"], "score": mood["score"]}
