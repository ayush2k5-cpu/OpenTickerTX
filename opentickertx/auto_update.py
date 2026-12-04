"""Start the price update when stored prices fall behind the last closed trading day."""

import logging
import threading
from collections.abc import Callable
from datetime import date, datetime, time, timedelta

import duckdb

from opentickertx.quotes import TRADING_HOLIDAYS
from opentickertx.refresh import Refresher
from opentickertx.source import IST

# NSE publishes the day's closing file some time after the 15:30 close.
CLOSE_PUBLISHED = time(18, 0)
CHECK_SECONDS = 300
RETRY_AFTER = timedelta(hours=1)
logger = logging.getLogger(__name__)


def last_closed_trading_day(now: datetime) -> date:
    local = now.astimezone(IST)
    day = local.date()
    if local.time() < CLOSE_PUBLISHED:
        day -= timedelta(days=1)
    while day.weekday() >= 5 or (day.month, day.day) in TRADING_HOLIDAYS.get(day.year, ()):
        day -= timedelta(days=1)
    return day


class AutoUpdater:
    def __init__(
        self,
        con: duckdb.DuckDBPyConnection,
        refresher: Refresher,
        clock: Callable[[], datetime] = lambda: datetime.now(IST),
    ):
        # Its own cursor, made here: the shared connection refuses calls from two threads.
        self._cur = con.cursor()
        self._refresher = refresher
        self._clock = clock
        self._last_attempt: datetime | None = None

    def check(self) -> bool:
        """Start an update if one is due. True when it was started."""
        now = self._clock()
        if self._last_attempt is not None and now - self._last_attempt < RETRY_AFTER:
            return False
        (newest,) = self._cur.execute(
            "SELECT max(b.date) FROM daily_bars b JOIN instruments i USING (symbol)"
            " WHERE NOT i.is_index"
        ).fetchone()
        # An empty store belongs to the first-run backfill that start launches itself.
        if newest is None:
            return False
        # A failed run can leave some stocks a day behind the newest one, so it is retried too.
        last = self._cur.execute(
            "SELECT status FROM refresh_runs WHERE kind IN ('backfill', 'update')"
            " AND status <> 'running' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        incomplete = last is not None and last[0] != "success"
        if newest >= last_closed_trading_day(now) and not incomplete:
            return False
        if not self._refresher.start_background():
            return False
        self._last_attempt = now
        return True

    def start(self) -> None:
        def loop() -> None:
            pause = threading.Event()
            while True:
                try:
                    self.check()
                except Exception as e:
                    logger.warning("Automatic price update check failed: %s", e)
                pause.wait(CHECK_SECONDS)

        threading.Thread(target=loop, daemon=True).start()
