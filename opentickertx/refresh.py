"""Refresh job: first-run backfill and daily update through one code path.

Each symbol's history is fetched whole, then written in one transaction, so an interrupted run
leaves a symbol either complete or absent. Symbols with no bars are fetched from the backfill
start; symbols with bars take the latest day in bulk, and a history call only when more than one
trading day is missing.
"""

import logging
import threading
import time
import unicodedata
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextvars import copy_context
from datetime import date, datetime, timedelta

import duckdb

from opentickertx.metrics import METRIC_COLUMNS, compute_metrics
from opentickertx.mood import write_mood
from opentickertx.nse_source import McpSessions
from opentickertx.scores import write_scores
from opentickertx.source import Bar, CorporateAction, MarketSource
from opentickertx.store import read_bars, replace_corporate_actions

SOURCE_FLOOR = date(2021, 11, 22)
MAX_YEARS = 5
BULK_SIZE = 50
ATTEMPTS = 3
BACKOFF_SECONDS = 1.0
PROGRESS_SECONDS = 30
ABORT_MIN_STEPS = 50
ABORT_FAILURE_RATIO = 0.10
logger = logging.getLogger(__name__)
INDEX_NAMES = [
    "Nifty 50",
    "Nifty Next 50",
    "Nifty Bank",
    "India VIX",
    "Nifty IT",
    "Nifty Auto",
    "Nifty Pharma",
    "Nifty FMCG",
    "Nifty Metal",
]

# (label, fetch, apply): fetch runs in a worker thread, apply on the calling thread with its
# result and may return follow-up items.
Item = tuple[str, Callable[[], object], Callable[[object], "list[Item] | None"]]


def weekdays_between(a: date, b: date) -> int:
    """Weekdays strictly between two dates: a trading-day gap proxy that ignores holidays."""
    return sum(1 for n in range(1, (b - a).days) if (a + timedelta(days=n)).weekday() < 5)


class Refresher:
    def __init__(
        self,
        con: duckdb.DuckDBPyConnection,
        source: MarketSource,
        years: int = 1,
        workers: int = 4,
        today: Callable[[], date] = date.today,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._con = con
        self._source = source
        self._years = max(1, min(years, MAX_YEARS))
        self._workers = max(1, workers)
        self._today = today
        self._sleep = sleep
        self._lock = threading.Lock()
        self._aborted = False
        self._progress = self._new_progress(None)

    @staticmethod
    def _new_progress(kind: str | None) -> dict:
        return {"kind": kind, "done": 0, "total": 0, "errors": 0, "retried": 0}

    @property
    def source(self) -> MarketSource:
        return self._source

    def run(self) -> bool:
        """Blocking run for the CLI. True when every step succeeded."""
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("a refresh is already running")
        try:
            return self._execute()
        finally:
            self._lock.release()

    def start_background(self) -> bool:
        """Start a run on a thread. False when one is already running."""
        if not self._lock.acquire(blocking=False):
            return False

        def target() -> None:
            try:
                self._execute()
            finally:
                self._lock.release()

        threading.Thread(target=target, daemon=True).start()
        return True

    def needs_backfill(self) -> bool:
        cur = self._con.cursor()
        row = cur.execute(
            "SELECT count(*) FILTER (WHERE active AND NOT history_checked AND NOT EXISTS"
            " (SELECT 1 FROM daily_bars b WHERE b.symbol = i.symbol)), count(*)"
            " FROM instruments i WHERE NOT is_index"
        ).fetchone()
        return row[1] == 0 or row[0] > 0

    def status(self) -> dict:
        cur = self._con.cursor()
        last_success = cur.execute(
            "SELECT max(finished) FROM refresh_runs WHERE status = 'success'"
        ).fetchone()[0]
        last = cur.execute(
            "SELECT status, error FROM refresh_runs WHERE status <> 'running'"
            " ORDER BY id DESC LIMIT 1"
        ).fetchone()
        running = self._lock.locked()
        p = self._progress
        return {
            "state": "running" if running else "idle",
            "kind": p["kind"] if running else None,
            "done": p["done"] if running else 0,
            "remaining": max(p["total"] - p["done"], 0) if running else 0,
            "errors": p["errors"] if running else 0,
            "total": p["total"] if running else 0,
            "retried": p["retried"] if running else 0,
            "failure_percent": round(100 * p["errors"] / p["done"], 1)
            if running and p["done"]
            else 0.0,
            "progress": self.progress_line() if running else None,
            "last_success": last_success.isoformat() if last_success else None,
            "last_error": last[1] if last and last[0] == "failed" else None,
        }

    def _execute(self) -> bool:
        cur = self._con.cursor()
        now = datetime.now()
        cur.execute(
            "UPDATE refresh_runs SET status = 'interrupted', finished = ?"
            " WHERE status = 'running' AND kind IN ('backfill', 'update')",
            [now],
        )
        has_bars = cur.execute(
            "SELECT count(*) FROM daily_bars b JOIN instruments i USING (symbol)"
            " WHERE NOT i.is_index"
        ).fetchone()[0]
        kind = "update" if has_bars else "backfill"
        self._progress = self._new_progress(kind)
        self._aborted = False
        run_id = cur.execute(
            "INSERT INTO refresh_runs (started, kind, status, rows) VALUES (?, ?, 'running', 0)"
            " RETURNING id",
            [now, kind],
        ).fetchone()[0]
        rows = 0
        sessions = McpSessions()
        try:
            try:
                rows, errors = sessions.run(self._refresh, cur)
            finally:
                try:
                    close = getattr(self._source, "close", None)
                    if close:
                        sessions.run(close)
                finally:
                    sessions.close()
            if not self._aborted:
                self._write_metrics(cur)
                write_mood(cur)
                write_scores(cur)
            status = "failed" if errors else "success"
            error = None
            if errors:
                p = self._progress
                first = "; ".join(errors[:3])
                error = (
                    f"{len(errors)} of {p['done']} steps failed"
                    f"{', run stopped early (too many failures)' if self._aborted else ''}"
                    f"; first errors: {first}"
                )
        except Exception as e:
            status, error = "failed", f"{type(e).__name__}: {e}"
        if error is not None:
            error = "".join(c for c in error if c == "\t" or unicodedata.category(c) != "Cc")[:500]
        cur.execute(
            "UPDATE refresh_runs SET finished = ?, status = ?, rows = ?, error = ? WHERE id = ?",
            [datetime.now(), status, rows, error, run_id],
        )
        return status == "success"

    def _refresh(self, cur) -> tuple[int, list[str]]:
        today = self._today()
        floor = max(SOURCE_FLOOR, today - timedelta(days=365 * self._years))
        self._sync_instruments(cur)
        spans = cur.execute(
            "SELECT symbol, min(date), max(date) FROM daily_bars GROUP BY symbol"
        ).fetchall()
        action_starts = {symbol: min(floor, first) for symbol, first, _ in spans}
        last = {symbol: latest for symbol, _, latest in spans}
        equities = [
            r[0]
            for r in cur.execute(
                "SELECT symbol FROM instruments WHERE NOT is_index AND active ORDER BY symbol"
            ).fetchall()
        ]
        state = {"rows": 0, "errors": [], "failed": []}

        def write(
            bars: list[Bar],
            snapshot: tuple[str, date, list[CorporateAction]] | None = None,
        ) -> None:
            fresh = [b for b in bars if b.date > last.get(b.symbol, date.min)]
            if not fresh and snapshot is None:
                return
            cur.execute("BEGIN")
            try:
                if snapshot is not None:
                    symbol, action_start, actions = snapshot
                    replace_corporate_actions(cur, symbol, action_start, today, actions)
                if fresh:
                    cur.executemany(
                        "INSERT OR IGNORE INTO daily_bars VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        [
                            (
                                b.symbol,
                                b.date,
                                b.open,
                                b.high,
                                b.low,
                                b.close,
                                b.prev_close,
                                b.volume,
                                b.turnover,
                                b.trades,
                            )
                            for b in fresh
                        ],
                    )
                cur.execute("COMMIT")
            except Exception:
                cur.execute("ROLLBACK")
                raise
            for b in fresh:
                last[b.symbol] = max(b.date, last.get(b.symbol, date.min))
            state["rows"] += len(fresh)

        def equity(symbol: str, latest: Bar | None = None) -> Item:
            previous = last.get(symbol)
            action_start = action_starts.get(symbol, floor)

            def fetch():
                if previous is None:
                    bars = self._source.fetch_bars(symbol, floor, today)
                    if not bars:
                        return [], None
                elif latest is None or latest.date <= previous:
                    bars = []
                elif weekdays_between(previous, latest.date) > 0:
                    start = previous + timedelta(days=1)
                    bars = self._source.fetch_bars(symbol, start, latest.date)
                    if not bars:
                        raise RuntimeError(f"no history returned for gap {start} to {latest.date}")
                else:
                    bars = [latest]
                return bars, self._source.fetch_corporate_actions(symbol, action_start, today)

            def apply(result):
                bars, actions = result
                if actions is None:
                    cur.execute(
                        "UPDATE instruments SET history_checked = TRUE WHERE symbol = ?", [symbol]
                    )
                else:
                    write(bars, (symbol, action_start, actions))

            return symbol, fetch, apply

        def index_history(name: str, start: date) -> Item:
            return name, lambda: self._source.fetch_index_bars(name, start, today), write

        def bulk(chunk: list[str]) -> Item:
            def apply(bars):
                quotes = {bar.symbol: bar for bar in bars}
                return [equity(symbol, quotes.get(symbol)) for symbol in chunk]

            return f"{chunk[0]}..", lambda: self._source.fetch_latest_bars(chunk), apply

        items: list[Item] = [equity(s) for s in equities if s not in last]
        have = [s for s in equities if s in last]
        items += [bulk(have[i : i + BULK_SIZE]) for i in range(0, len(have), BULK_SIZE)]
        for name in INDEX_NAMES:
            start = last[name] + timedelta(days=1) if name in last else floor
            if start <= today:
                items.append(index_history(name, start))

        p = self._progress
        pending: dict = {}
        last_report = time.monotonic()
        with ThreadPoolExecutor(max_workers=self._workers) as pool:
            while items or pending:
                p["total"] += len(items)
                for label, fetch, apply in items:
                    pending[pool.submit(copy_context().run, self._attempt, fetch)] = (label, apply)
                items = []
                finished, _ = wait(pending, timeout=PROGRESS_SECONDS, return_when=FIRST_COMPLETED)
                for f in finished:
                    label, apply = pending.pop(f)
                    try:
                        result, attempts = f.result()
                        items += apply(result) or []
                        if attempts > 1:
                            p["retried"] += 1
                    except Exception as e:
                        state["errors"].append(f"{label}: {e}")
                        p["errors"] += 1
                        state["failed"].append(label)
                    p["done"] += 1
                    if (
                        p["done"] >= ABORT_MIN_STEPS
                        and p["errors"] > p["done"] * ABORT_FAILURE_RATIO
                    ):
                        self._aborted = True
                        break
                if self._aborted:
                    pool.shutdown(wait=True, cancel_futures=True)
                    break
                if time.monotonic() - last_report >= PROGRESS_SECONDS:
                    self._report()
                    last_report = time.monotonic()
        self._report()
        self._summarize(state["failed"])
        return state["rows"], state["errors"]

    def _attempt(self, fetch: Callable[[], object]) -> tuple[object, int]:
        """Run one fetch, retrying with a short backoff; returns the result and attempts used."""
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return fetch(), attempt
            except Exception:
                if attempt == ATTEMPTS:
                    raise
                self._sleep(BACKOFF_SECONDS * attempt)
        raise AssertionError("unreachable")

    def progress_line(self) -> str:
        p = self._progress
        pct = 100 * p["errors"] / p["done"] if p["done"] else 0.0
        return (
            f"{p['kind']}: {p['done']} of {p['total']} steps done, "
            f"{p['errors']} failed ({pct:.1f}%), {p['retried']} retried"
        )

    def _report(self) -> None:
        line = self.progress_line()
        logger.info(line)
        print(line, flush=True)

    def _summarize(self, failed: list[str]) -> None:
        p = self._progress
        ok = p["done"] - p["errors"] - p["retried"]
        names = ", ".join(failed) if failed else "none"
        line = f"summary: {ok} ok, {p['retried']} retried, {p['errors']} failed. Failed: {names}"
        logger.info(line)
        print(line, flush=True)

    def _write_metrics(self, cur) -> None:
        """Rebuild metrics_latest from adjusted bars: one row per equity that has bars."""
        symbols = [
            r[0]
            for r in cur.execute(
                "SELECT DISTINCT symbol FROM daily_bars b JOIN instruments i USING (symbol)"
                " WHERE NOT i.is_index ORDER BY symbol"
            ).fetchall()
        ]
        marks = ", ".join("?" * (len(METRIC_COLUMNS) + 1))
        cur.execute("BEGIN")
        try:
            cur.execute("DELETE FROM metrics_latest")
            for symbol in symbols:
                m = compute_metrics(read_bars(cur, symbol, None, None))
                if m:
                    cur.execute(
                        f"INSERT INTO metrics_latest (symbol, {', '.join(METRIC_COLUMNS)})"
                        f" VALUES ({marks})",
                        [symbol, *(m[c] for c in METRIC_COLUMNS)],
                    )
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise

    def _sync_instruments(self, cur) -> None:
        listed = self._source.list_instruments()
        cur.execute("BEGIN")
        try:
            if listed:
                cur.executemany(
                    "INSERT OR IGNORE INTO instruments"
                    " (symbol, isin, name, series, sector, is_index) VALUES (?, ?, ?, ?, ?, ?)",
                    [(i.symbol, i.isin, i.name, i.series, i.sector, i.is_index) for i in listed],
                )
            cur.executemany(
                "INSERT OR IGNORE INTO instruments (symbol, name, is_index) VALUES (?, ?, TRUE)",
                [(name, name) for name in INDEX_NAMES],
            )
            # An empty listing is a failed fetch, not a market with no stocks: keep the flags.
            if listed:
                cur.execute(
                    """
                    WITH listing AS (SELECT unnest(?::VARCHAR[]) AS symbol)
                    UPDATE instruments AS i
                    SET active = (i.symbol IN (SELECT symbol FROM listing))
                    WHERE NOT is_index
                      AND active IS DISTINCT FROM (i.symbol IN (SELECT symbol FROM listing))
                    """,
                    [[i.symbol for i in listed]],
                )
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
