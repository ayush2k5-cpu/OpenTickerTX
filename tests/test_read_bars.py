from datetime import date

import pytest

from opentickertx.source import CorporateAction
from opentickertx.store import read_bars, replace_corporate_actions

BARS = [
    {"date": date(2026, 1, 1), "close": 100.0, "volume": 1000},
    {"date": date(2026, 1, 2), "close": 110.0, "volume": 1200},
    {"date": date(2026, 1, 5), "close": 55.0, "volume": 2400},
]


def test_no_factors_returns_raw(con, seed):
    seed.daily_bars("ABC", BARS)
    bars = read_bars(con, "ABC", date(2026, 1, 1), date(2026, 1, 5))
    assert [b["close"] for b in bars] == [100.0, 110.0, 55.0]
    assert [b["volume"] for b in bars] == [1000, 1200, 2400]


def test_half_factor_adjusts_earlier_bars(con, seed):
    seed.daily_bars("ABC", BARS)
    seed.adjustment_factors("ABC", {date(2026, 1, 5): 0.5})
    bars = read_bars(con, "ABC", date(2026, 1, 1), date(2026, 1, 5))
    assert [b["close"] for b in bars] == [50.0, 55.0, 55.0]
    assert [b["volume"] for b in bars] == [2000, 2400, 2400]
    raw = read_bars(con, "ABC", None, None, adjusted=False)
    assert [b["close"] for b in raw] == [100.0, 110.0, 55.0]


@pytest.mark.parametrize(("kind", "purpose"), [("split", "Split 1:2"), ("bonus", "Bonus 1:1")])
def test_share_count_doubling_keeps_adjusted_price_and_volume_continuous(con, seed, kind, purpose):
    ex_date = date(2026, 1, 5)
    seed.daily_bars("ABC", [*BARS[:-1], {**BARS[-1], "prev_close": 110.0}])
    replace_corporate_actions(
        con,
        "ABC",
        date(2026, 1, 1),
        ex_date,
        [CorporateAction("ABC", ex_date, kind, purpose=purpose, adjustment_factor=0.5)],
    )

    bars = read_bars(con, "ABC", None, None)
    assert [b["close"] for b in bars] == [50.0, 55.0, 55.0]
    assert [b["volume"] for b in bars] == [2000, 2400, 2400]
    assert read_bars(con, "ABC", ex_date, ex_date)[0]["prev_close"] == 55.0
    assert read_bars(con, "ABC", ex_date, ex_date, adjusted=False)[0]["prev_close"] == 110.0


def test_range_limits_bars(con, seed):
    seed.daily_bars("ABC", BARS)
    got = [b["date"] for b in read_bars(con, "ABC", date(2026, 1, 2), None)]
    assert got == [date(2026, 1, 2), date(2026, 1, 5)]
