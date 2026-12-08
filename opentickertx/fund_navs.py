"""NAVs of the mutual funds a portfolio holds, and the page's fund rows."""

import logging
import threading
from collections.abc import Callable
from datetime import date, datetime, timedelta
from itertools import groupby
from operator import itemgetter

import duckdb

from opentickertx.amfi import Amfi, Scheme
from opentickertx.metrics import pct_change
from opentickertx.source import IST
from opentickertx.zerodha import LIVE_ACCOUNT, LiveFund

REFRESH_AFTER = timedelta(hours=6)
RETRY_AFTER = timedelta(hours=1)
CHECK_SECONDS = 300
OLD_AFTER_DAYS = 7
logger = logging.getLogger(__name__)

# Held by whoever writes fund_navs, so a refresh never meets a half-saved import.
nav_lock = threading.Lock()


def held_isins(con: duckdb.DuckDBPyConnection) -> list[str]:
    return [r[0] for r in con.execute("SELECT DISTINCT isin FROM fund_holdings").fetchall()]


def store_navs(con: duckdb.DuckDBPyConnection, schemes: dict[str, Scheme], isins) -> None:
    """Save the NAV of each listed ISIN found in schemes. Callers hold nav_lock."""
    for isin in isins:
        scheme = schemes.get(isin)
        if scheme is None:
            continue
        stored = con.execute(
            "SELECT nav, nav_date FROM fund_navs WHERE isin = ?", [isin]
        ).fetchone()
        if stored is None:
            con.execute(
                "INSERT INTO fund_navs (isin, name, nav, nav_date) VALUES (?, ?, ?, ?)",
                [isin, scheme.name, scheme.nav, scheme.nav_date],
            )
        elif scheme.nav_date > stored[1]:
            con.execute(
                """
                UPDATE fund_navs SET name = ?, nav = ?, nav_date = ?,
                    previous_nav = ?, previous_date = ?
                WHERE isin = ?
                """,
                [scheme.name, scheme.nav, scheme.nav_date, stored[0], stored[1], isin],
            )
        elif scheme.nav_date == stored[1]:
            con.execute(
                "UPDATE fund_navs SET name = ?, nav = ? WHERE isin = ?",
                [scheme.name, scheme.nav, isin],
            )


def prune_navs(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("DELETE FROM fund_navs WHERE isin NOT IN (SELECT isin FROM fund_holdings)")


def refresh_held(con: duckdb.DuckDBPyConnection, amfi: Amfi) -> bool:
    """Save today's NAV of every held fund. False, with no request, when none is held."""
    if not held_isins(con):
        return False
    schemes = amfi.schemes()
    with nav_lock:
        # Read again: a holding can be deleted while the file downloads.
        store_navs(con, schemes, held_isins(con))
    return True


class FundNavUpdater:
    """Keeps held funds' NAVs fresh while the app runs."""

    def __init__(
        self,
        con: duckdb.DuckDBPyConnection,
        amfi: Amfi,
        clock: Callable[[], datetime] = lambda: datetime.now(IST),
    ):
        # Its own cursor, made here: the shared connection refuses calls from two threads.
        self._cur = con.cursor()
        self._amfi = amfi
        self._clock = clock
        self._next: datetime | None = None

    def check(self) -> bool:
        """Refresh if due. True when held funds were refreshed."""
        now = self._clock()
        if self._next is not None and now < self._next:
            return False
        try:
            done = refresh_held(self._cur, self._amfi)
        except Exception as e:
            logger.warning("Fund NAV update failed: %s", e)
            self._next = now + RETRY_AFTER
            return False
        if done:
            self._next = now + REFRESH_AFTER
        return done

    def start(self) -> None:
        def loop() -> None:
            pause = threading.Event()
            while True:
                try:
                    self.check()
                except Exception as e:
                    logger.warning("Fund NAV update check failed: %s", e)
                pause.wait(CHECK_SECONDS)

        threading.Thread(target=loop, daemon=True).start()


def fund_rows(
    con: duckdb.DuckDBPyConnection, today: date, live: list[LiveFund] | None = None
) -> list[tuple[dict, float | None]]:
    """Each held fund, without share_pct, with its value at the previous NAV (None if unknown).

    A live list stands in for the saved Zerodha account on screen only. Its lines carry
    Kite's NAV and date and no previous NAV.
    """
    holdings = con.execute(
        f"""
        SELECT h.isin, coalesce(n.name, h.isin), n.nav, n.nav_date, n.previous_nav,
            h.id, h.account, h.quantity, h.average_price, h.source, h.entered_on
        FROM fund_holdings h LEFT JOIN fund_navs n USING (isin)
        {"WHERE lower(h.account) <> 'zerodha'" if live is not None else ""}
        """
    ).fetchall()
    for fund in live or []:
        holdings.append(
            (fund.isin, fund.name, fund.nav, fund.nav_date, None)
            + (None, LIVE_ACCOUNT, fund.quantity, fund.average_price, "live", today)
        )
    holdings.sort(key=itemgetter(0, 6))
    result = []
    for isin, group in groupby(holdings, key=itemgetter(0)):
        group = list(group)
        # Kite's NAV and date win for a fund it holds.
        _, name, nav, nav_date, previous_nav = next((h for h in group if h[9] == "live"), group[0])[
            :5
        ]
        lines = []
        quantity = invested = 0.0
        for holding in group:
            line_id, account, qty, avg, source, entered = holding[5:]
            quantity += qty
            invested += qty * avg
            lines.append(
                {
                    "id": line_id,
                    "account": account,
                    "quantity": qty,
                    "average_price": avg,
                    "source": source,
                    "entered_on": entered,
                }
                | ({"live": True} if source == "live" else {})
            )
        value = gain = gain_pct = day_change = previous_value = None
        if nav is not None:
            value = nav * quantity
            gain = value - invested
            gain_pct = pct_change(value, invested)
            if previous_nav is not None:
                previous_value = previous_nav * quantity
                day_change = value - previous_value
        result.append(
            (
                {
                    "isin": isin,
                    "name": name,
                    "quantity": quantity,
                    "average_price": invested / quantity,
                    "invested": invested,
                    "nav": nav,
                    "nav_date": nav_date,
                    "old": nav_date is not None and (today - nav_date).days > OLD_AFTER_DAYS,
                    "value": value,
                    "gain": gain,
                    "gain_pct": gain_pct,
                    "day_change": day_change,
                    "lines": lines,
                },
                previous_value,
            )
        )
    return result
