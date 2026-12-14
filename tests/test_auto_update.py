import logging
from datetime import date, datetime, timedelta

import pytest

from opentickertx import quotes
from opentickertx.auto_update import AutoUpdater, last_closed_trading_day
from opentickertx.source import IST
from opentickertx.store import open_store


def at(day: int, hour: int) -> datetime:
    return datetime(2026, 12, day, hour, tzinfo=IST)


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (at(4, 14), date(2026, 12, 3)),  # Friday, market still open
        (at(4, 19), date(2026, 12, 4)),  # Friday, close published
        (at(6, 12), date(2026, 12, 4)),  # Sunday
        (at(7, 9), date(2026, 12, 4)),  # Monday morning
        (datetime(2026, 11, 24, 20, tzinfo=IST), date(2026, 11, 23)),  # holiday
    ],
)
def test_last_closed_trading_day(now, expected):
    assert last_closed_trading_day(now) == expected


def test_missing_holiday_year_warns_once_and_uses_weekdays(monkeypatch, caplog):
    monkeypatch.setattr(quotes, "TRADING_HOLIDAYS", {2040: {(1, 3)}})
    monkeypatch.setattr(quotes, "_warned_calendar_years", set())

    assert last_closed_trading_day(datetime(2040, 1, 3, 19, tzinfo=IST)) == date(2040, 1, 2)
    assert not caplog.records

    assert last_closed_trading_day(datetime(2041, 1, 4, 19, tzinfo=IST)) == date(2041, 1, 4)
    assert last_closed_trading_day(datetime(2041, 1, 5, 19, tzinfo=IST)) == date(2041, 1, 4)
    assert last_closed_trading_day(datetime(2042, 1, 3, 19, tzinfo=IST)) == date(2042, 1, 3)
    assert [(record.levelno, record.getMessage()) for record in caplog.records] == [
        (logging.WARNING, "Using weekday hours because 2041 has no holiday calendar"),
        (logging.WARNING, "Using weekday hours because 2042 has no holiday calendar"),
    ]


def test_holiday_table_covers_current_year():
    year = datetime.now(IST).year
    assert year in quotes.TRADING_HOLIDAYS, f"Add the NSE trading holiday calendar for {year}"


class FakeRefresher:
    def __init__(self):
        self.starts = 0
        self.busy = False

    def start_background(self) -> bool:
        if self.busy:
            return False
        self.starts += 1
        return True


def store_with_share_bar(tmp_path, day: date):
    con = open_store(tmp_path / "t.duckdb")
    con.execute("INSERT INTO instruments (symbol, is_index) VALUES ('ABC', false)")
    con.execute("INSERT INTO daily_bars (symbol, date, close) VALUES ('ABC', ?, 1)", [day])
    return con


def test_current_prices_start_nothing(tmp_path):
    refresher = FakeRefresher()
    con = store_with_share_bar(tmp_path, date(2026, 12, 3))
    assert not AutoUpdater(con, refresher, lambda: at(4, 14)).check()
    assert refresher.starts == 0


def test_old_prices_start_once_then_wait_an_hour(tmp_path):
    refresher = FakeRefresher()
    now = [at(4, 14)]
    updater = AutoUpdater(
        store_with_share_bar(tmp_path, date(2026, 12, 2)), refresher, lambda: now[0]
    )
    assert updater.check()
    now[0] += timedelta(minutes=59)
    assert not updater.check()
    now[0] += timedelta(minutes=1)
    assert updater.check()
    assert refresher.starts == 2


def test_busy_refresher_does_not_count_as_an_attempt(tmp_path):
    refresher = FakeRefresher()
    refresher.busy = True
    updater = AutoUpdater(
        store_with_share_bar(tmp_path, date(2026, 12, 2)), refresher, lambda: at(4, 14)
    )
    assert not updater.check()
    refresher.busy = False
    assert updater.check()


def test_empty_store_is_left_to_the_first_run_backfill(tmp_path):
    refresher = FakeRefresher()
    con = open_store(tmp_path / "empty.duckdb")
    assert not AutoUpdater(con, refresher, lambda: at(4, 14)).check()
    assert refresher.starts == 0


def test_failed_last_run_is_retried_even_with_a_current_date(tmp_path):
    refresher = FakeRefresher()
    con = store_with_share_bar(tmp_path, date(2026, 12, 3))
    con.execute(
        "INSERT INTO refresh_runs (started, kind, status, rows)"
        " VALUES (now(), 'update', 'failed', 0)"
    )
    assert AutoUpdater(con, refresher, lambda: at(4, 14)).check()
