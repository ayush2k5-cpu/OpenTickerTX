import json
from datetime import date

import pytest

from opentickertx import refresh
from opentickertx.source import CorporateAction
from opentickertx.store import open_store, replace_corporate_actions, replace_corporate_actions_bulk
from tests import test_refresh
from tests.test_refresh import DAYS, TODAY, Spy, refresher

START = date(2026, 1, 1)
source_dir = test_refresh.source_dir

SNAPSHOTS = [
    (
        "AAA",
        START,
        [
            CorporateAction("AAA", date(2026, 3, 2), "split", ratio=2.0, adjustment_factor=0.5),
            CorporateAction("AAA", date(2026, 5, 4), "dividend", amount=3.0, purpose="Final"),
        ],
    ),
    (
        "BBB",
        date(2026, 2, 1),
        [CorporateAction("BBB", date(2026, 4, 6), "bonus", ratio=1.0, adjustment_factor=0.5)],
    ),
    ("CCC", START, []),
]


def seed_old_rows(con):
    con.execute(
        "INSERT INTO corporate_actions VALUES ('AAA', '2026-02-02', 'split', 5, NULL, '', 0.2),"
        " ('CCC', '2026-06-01', 'bonus', 1, NULL, '', 0.5), ('BBB', '2025-12-01', 'dividend',"
        " NULL, 1, '', NULL)"
    )
    con.execute(
        "INSERT INTO adjustment_factors VALUES ('AAA', '2026-02-02', 0.2),"
        " ('CCC', '2026-06-01', 0.5)"
    )


def stored(con):
    return (
        con.execute("SELECT * FROM corporate_actions ORDER BY ALL").fetchall(),
        con.execute("SELECT * FROM adjustment_factors ORDER BY ALL").fetchall(),
    )


def test_bulk_corporate_actions_match_one_by_one(con):
    seed_old_rows(con)
    for symbol, start, actions in SNAPSHOTS:
        replace_corporate_actions(con, symbol, start, TODAY, actions)
    one_by_one = stored(con)
    con.execute("DELETE FROM corporate_actions")
    con.execute("DELETE FROM adjustment_factors")
    seed_old_rows(con)

    replace_corporate_actions_bulk(con, SNAPSHOTS, TODAY)

    assert stored(con) == one_by_one
    assert len(one_by_one[0]) == 4 and len(one_by_one[1]) == 2


def run_update(con, source, batch, monkeypatch):
    monkeypatch.setattr(refresh, "WRITE_BATCH", batch)
    assert refresher(con, source).run()


def dump(con):
    return (
        con.execute("SELECT * FROM daily_bars ORDER BY ALL").fetchall(),
        *stored(con),
    )


@pytest.fixture
def with_actions(source_dir):
    (source_dir / "corporate_actions.json").write_text(
        json.dumps(
            [
                {
                    "symbol": "AAA",
                    "ex_date": DAYS[3].isoformat(),
                    "kind": "split",
                    "ratio": 2.0,
                    "adjustment_factor": 0.5,
                },
                {"symbol": "BBB", "ex_date": DAYS[4].isoformat(), "kind": "dividend", "amount": 2},
            ]
        )
    )


def test_batched_update_saves_what_one_stock_per_transaction_saves(
    tmp_path, con, source_dir, with_actions, monkeypatch
):
    run_update(con, Spy(source_dir), 1, monkeypatch)
    single = dump(con)
    other = open_store(tmp_path / "other.duckdb")
    run_update(other, Spy(source_dir), 100, monkeypatch)

    assert dump(other) == single
    assert len(single[1]) == 2 and len(single[2]) == 1


def test_interrupted_update_loses_one_batch_and_resumes_to_the_same_data(
    tmp_path, con, source_dir, with_actions, monkeypatch
):
    reference = open_store(tmp_path / "reference.duckdb")
    run_update(reference, Spy(source_dir), 100, monkeypatch)

    real = refresh.insert_bars
    calls = []

    def dies_on_second_batch(cur, bars_):
        calls.append(len(bars_))
        if len(calls) == 2:
            raise OSError("disk went away")
        real(cur, bars_)

    monkeypatch.setattr(refresh, "WRITE_BATCH", 2)
    monkeypatch.setattr(refresh, "insert_bars", dies_on_second_batch)
    assert not refresher(con, Spy(source_dir)).run()
    kept = con.execute("SELECT count(DISTINCT symbol) FROM daily_bars").fetchone()[0]
    assert 0 < kept < 4

    monkeypatch.setattr(refresh, "insert_bars", real)
    assert refresher(con, Spy(source_dir)).run()

    assert dump(con) == dump(reference)
