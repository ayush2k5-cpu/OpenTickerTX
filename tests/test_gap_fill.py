from datetime import date, timedelta
from math import nan

from opentickertx.gap_fill import fill_missing
from opentickertx.source import Bar


def day(n: int) -> date:
    return date(2024, 1, 1) + timedelta(days=n)


def row(n: int, close: float = 100.0, volume: float = 1000, **changes) -> Bar:
    """A row as Yahoo gives it."""
    values = {"open": close, "high": close, "low": close, "close": close} | changes
    return Bar("ACME", day(n), prev_close=None, volume=volume, **values)


def nse(*days: int, close: float = 100.0) -> dict:
    return {day(n): (close, "nse") for n in days}


def dates(bars: list[Bar]) -> list[date]:
    return [bar.date for bar in bars]


def test_missing_days_become_raw_yahoo_bars():
    yahoo = [row(0), row(1, 101.0), row(2, 102.0, 500), row(3)]

    result = fill_missing(yahoo, [day(1), day(2)], nse(0, 3), [])

    assert result.bars == [
        Bar("ACME", day(1), 101, 101, 101, 101, 100, 1000, 101000, source="yahoo"),
        Bar("ACME", day(2), 102, 102, 102, 102, 101, 500, 51000, source="yahoo"),
    ]
    assert result.refusals == []
    assert result.covered


def test_split_inside_a_gap_is_undone_for_the_days_before_it():
    # A 1 to 5 split on day 3: Yahoo divides every earlier price by 5 and multiplies volume by 5.
    yahoo = [row(n, 381.29, 5000) for n in range(5)]
    stored = {day(0): (1906.45, "nse"), day(4): (381.29, "nse")}

    result = fill_missing(yahoo, [day(1), day(2), day(3)], stored, [(day(3), 0.2)])

    assert [(b.close, b.volume) for b in result.bars] == [
        (1906.45, 1000),
        (1906.45, 1000),
        (381.29, 5000),
    ]
    assert result.bars[2].prev_close == 381.29  # restated on the ex-day
    assert result.covered


def test_previous_close_is_restated_on_a_filled_ex_day():
    yahoo = [row(n, 100.0) for n in range(3)]
    stored = {day(0): (500.0, "nse"), day(2): (100.0, "nse")}

    result = fill_missing(yahoo, [day(1)], stored, [(day(1), 0.2)])

    # A 1 to 5 split on the filled day is not a fall from 500 to 100.
    assert [(b.close, b.prev_close) for b in result.bars] == [(100, 100)]


def test_every_later_factor_applies():
    yahoo = [row(0, 10.0), row(1, 10.0), row(2, 10.0)]
    factors = [(day(2), 0.5), (day(9), 0.2)]
    stored = {day(0): (100.0, "nse"), day(2): (50.0, "nse")}

    result = fill_missing(yahoo, [day(1)], stored, factors)

    assert [b.close for b in result.bars] == [100.0]
    assert result.covered


def test_a_refused_stretch_leaves_the_other_stretch_filled():
    # Days 6 and 20 are missing; only the days around day 20 disagree.
    stored_days = [n for n in range(27) if n not in (6, 20)]
    yahoo = [row(n, 90.0 if n == 19 else 100.0) for n in range(27)]

    result = fill_missing(yahoo, [day(6), day(20)], nse(*stored_days), [])

    assert dates(result.bars) == [day(6)]
    [refusal] = result.refusals
    assert (refusal.first, refusal.last) == (day(20), day(20))
    assert refusal.reason == "close differs on 2024-01-20: Yahoo 90.00, NSE 100.00"
    assert result.compared
    assert not result.covered


def test_only_the_five_nearest_compare_days_on_each_side_are_checked():
    stored_days = [n for n in range(15) if n != 7]
    far = [row(n, 90.0 if n in (1, 13) else 100.0) for n in range(15)]
    near = [row(n, 90.0 if n == 12 else 100.0) for n in range(15)]

    assert dates(fill_missing(far, [day(7)], nse(*stored_days), []).bars) == [day(7)]
    assert fill_missing(near, [day(7)], nse(*stored_days), []).bars == []


def test_a_stretch_runs_until_a_stored_bar():
    # Day 2 has no Yahoo row but is part of the same stretch, so both ends are checked together.
    yahoo = [row(0), row(1), row(3), row(4, 90.0)]

    result = fill_missing(yahoo, [day(1), day(2), day(3)], nse(0, 4), [])

    assert result.bars == []
    assert [(r.first, r.last) for r in result.refusals] == [(day(1), day(3))]


def test_half_a_percent_is_allowed_and_more_is_not():
    at_the_limit = [row(0, 100.5), row(1), row(2, 99.5)]
    over = [row(0, 100.51), row(1), row(2)]

    assert fill_missing(at_the_limit, [day(1)], nse(0, 2), []).covered
    assert not fill_missing(over, [day(1)], nse(0, 2), []).covered


def test_nothing_is_filled_without_a_day_to_compare():
    result = fill_missing([row(1)], [day(1)], nse(0, 2), [])

    assert result.bars == []
    assert [r.reason for r in result.refusals] == ["no day to compare with NSE"]
    assert not result.compared
    assert not result.covered


def test_days_filled_from_yahoo_are_not_compare_days():
    stored = {day(0): (100.0, "yahoo"), day(2): (100.0, "yahoo")}

    result = fill_missing([row(0), row(1), row(2)], [day(1)], stored, [])

    assert result.bars == []
    assert not result.compared


def test_zero_volume_and_unusable_rows_are_skipped():
    yahoo = [
        row(0),
        row(1, volume=0),
        row(2, volume=nan),
        row(3, open=nan),
        row(4, low=0.0),
        row(5, high=99.0),
        row(6, close=0.001),
        row(7),
    ]
    missing = [day(n) for n in range(1, 7)]

    result = fill_missing(yahoo, missing, nse(0, 7), [])

    assert result.bars == []
    assert result.refusals == []
    assert result.covered


def test_raw_volume_that_rounds_to_zero_is_skipped():
    result = fill_missing(
        [row(0), row(1, volume=1), row(2)],
        [day(1)],
        {day(0): (500.0, "nse"), day(2): (100.0, "nse")},
        [(day(2), 0.2)],
    )

    assert result.bars == []
    assert result.covered
