"""Price refresh jobs for first-run backfill, daily updates and older history.

Each symbol's history is fetched whole, then written in one transaction, so an interrupted run
leaves a symbol either complete or absent. Symbols with no bars are fetched from the backfill
start; symbols with bars take the latest day in bulk, and a history call only when more than one
trading day is missing.
"""

import contextlib
import json
import logging
import random
import threading
import time
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
from contextvars import copy_context
from datetime import date, datetime, timedelta

import duckdb

from opentickertx.gap_fill import REQUEST_MARGIN, fill_missing
from opentickertx.metrics import METRIC_COLUMNS, compute_metrics
from opentickertx.mood import write_mood
from opentickertx.nse_source import McpSessions
from opentickertx.scores import write_scores
from opentickertx.source import Bar, CorporateAction, HistoryRateLimitError, MarketSource
from opentickertx.store import (
    insert_bars,
    read_bars,
    replace_corporate_actions,
    replace_corporate_actions_bulk,
)

SOURCE_FLOOR = date(2021, 11, 22)
MAX_YEARS = 5
BULK_SIZE = 50
WRITE_BATCH = 100  # stocks saved per transaction; an interrupted update loses at most one batch
PROGRESS_SECONDS = 30
FUND_CHECK_WORKERS = 2
# This many lookups failing one after another means the source is down or throttling.
FUND_CHECK_GIVE_UP = 20
GAP_FILL_GIVE_UP = 20
ABORT_MIN_STEPS = 50
ABORT_FAILURE_RATIO = 0.10
# How far back daily files are read; an older gap is filled stock by stock from history.
DAY_FILE_LIMIT = 10
# This many failed action lookups in a row means the service is down: stop asking this run.
ACTIONS_GIVE_UP = 20
# With splits and bonuses unknown, a bigger one-day move could be one of them.
UNCHECKED_MOVE = 0.25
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
        fund_check: Callable[[str], bool | None] | None = None,
        share_history: Callable[[str, date, date], list[Bar]] | None = None,
        shuffle: Callable[[list], None] = random.shuffle,
        day_file: Callable[[date], list[Bar] | None] | None = None,
    ):
        self._day_file = day_file
        self._fund_check = fund_check
        self._share_history = share_history
        self._shuffle = shuffle
        self._con = con
        self._source = source
        self._years = max(1, min(years, MAX_YEARS))
        self._workers = max(1, workers)
        self._today = today
        self._lock = threading.Lock()
        self._aborted = False
        self._analytics_stale = False
        self._progress = self._new_progress(None)
        self._phases: dict[str, float] = {}

    @contextlib.contextmanager
    def _phase(self, name: str):
        """Add the wall time of a block to the update's timing summary."""
        started = time.monotonic()
        try:
            yield
        finally:
            self._phases[name] = self._phases.get(name, 0.0) + time.monotonic() - started

    @staticmethod
    def _new_progress(kind: str | None) -> dict:
        return {"kind": kind, "done": 0, "total": 0, "errors": 0}

    @property
    def source(self) -> MarketSource:
        return self._source

    def run(self, *, history_years: int | None = None) -> bool:
        """Blocking run for the CLI. True when every step succeeded."""
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("a refresh is already running")
        try:
            return self._execute(history_years)
        finally:
            self._lock.release()

    def start_background(self, *, history_years: int | None = None) -> bool:
        """Start a run on a thread. False when one is already running."""
        if not self._lock.acquire(blocking=False):
            return False
        self._progress = self._new_progress("history" if history_years is not None else None)

        def target() -> None:
            try:
                self._execute(history_years)
            finally:
                self._lock.release()

        try:
            threading.Thread(target=target, daemon=True).start()
        except Exception:
            self._lock.release()
            raise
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
        running = self._lock.locked()
        p = self._progress
        cur = self._con.cursor()
        last_success = cur.execute(
            "SELECT max(finished) FROM refresh_runs WHERE status = 'success'"
        ).fetchone()[0]
        last = cur.execute(
            "SELECT status, error FROM refresh_runs WHERE status <> 'running'"
            " ORDER BY id DESC LIMIT 1"
        ).fetchone()
        history_start = cur.execute(
            "SELECT min(b.date) FROM daily_bars b JOIN instruments i USING (symbol)"
            " WHERE NOT i.is_index"
        ).fetchone()[0]
        action_check = cur.execute(
            "SELECT value FROM app_settings WHERE key = 'price_action_check'"
        ).fetchone()
        return {
            "state": "running" if running else "idle",
            "kind": p["kind"] if running else None,
            "done": p["done"] if running else 0,
            "remaining": max(p["total"] - p["done"], 0) if running else 0,
            "errors": p["errors"] if running else 0,
            "total": p["total"] if running else 0,
            "failure_percent": round(100 * p["errors"] / p["done"], 1)
            if running and p["done"]
            else 0.0,
            "progress": self.progress_line() if running else None,
            "last_success": last_success.isoformat() if last_success else None,
            "last_error": last[1] if last and last[0] == "failed" else None,
            "history_start": history_start.isoformat() if history_start else None,
            "price_action_check": json.loads(action_check[0]) if action_check else None,
        }

    def _execute(self, history_years: int | None) -> bool:
        cur = self._con.cursor()
        now = datetime.now()
        cur.execute(
            "UPDATE refresh_runs SET status = 'interrupted', finished = ?"
            " WHERE status = 'running' AND kind IN ('backfill', 'update', 'history')",
            [now],
        )
        kind = "history"
        if history_years is None:
            has_bars = cur.execute(
                "SELECT 1 FROM daily_bars b JOIN instruments i USING (symbol)"
                " WHERE NOT i.is_index LIMIT 1"
            ).fetchone()
            kind = "update" if has_bars else "backfill"
        self._progress = self._new_progress(kind)
        self._phases = {}
        self._aborted = False
        self._analytics_stale = False
        run_id = cur.execute(
            "INSERT INTO refresh_runs (started, kind, status, rows) VALUES (?, ?, 'running', 0)"
            " RETURNING id",
            [now, kind],
        ).fetchone()[0]
        rows = 0
        action_check = None
        sessions = McpSessions()
        try:
            try:
                if history_years is None:
                    rows, errors, action_check = sessions.run(self._refresh, cur)
                else:
                    rows, errors = sessions.run(self._download_history, cur, history_years)
            finally:
                try:
                    close = getattr(self._source, "close", None)
                    if close:
                        sessions.run(close)
                finally:
                    sessions.close()
            if not self._aborted or kind == "history":
                if self._share_history is not None and not self._aborted:
                    # Gap fill runs next and rebuilds these; it still does if it fails.
                    self._analytics_stale = True
                else:
                    self._write_analytics(cur)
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
            action_check = None
        else:
            if not self._aborted:
                try:
                    with self._phase("fund check"):
                        self._check_funds(cur)
                    with self._phase("price gap fill"):
                        self._fill_gaps(cur)
                finally:
                    failure = self._build_deferred_analytics(cur)
                if failure:
                    status, error = "failed", error or failure
        self._print_timing()
        if error is not None:
            error = "".join(c for c in error if c == "\t" or unicodedata.category(c) != "Cc")[:500]
        cur.execute("BEGIN")
        try:
            cur.execute(
                "UPDATE refresh_runs SET finished = ?, status = ?, rows = ?, error = ?"
                " WHERE id = ?",
                [datetime.now(), status, rows, error, run_id],
            )
            if action_check is not None and not self._aborted:
                if action_check["unchecked"]:
                    cur.execute(
                        "INSERT OR REPLACE INTO app_settings VALUES ('price_action_check', ?)",
                        [json.dumps(action_check)],
                    )
                else:
                    cur.execute("DELETE FROM app_settings WHERE key = 'price_action_check'")
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
        return status == "success"

    def _print_timing(self) -> None:
        if self._phases:
            parts = ", ".join(f"{name.strip()} {sec:.1f}s" for name, sec in self._phases.items())
            print(f"Timing: {parts}", flush=True)

    def _check_funds(self, cur) -> None:
        """Mark which symbols are funds, once each. Never fails the price refresh."""
        if self._fund_check is None:
            return
        try:
            symbols = [
                r[0]
                for r in cur.execute(
                    "SELECT symbol FROM instruments i WHERE NOT is_index AND is_fund IS NULL"
                    " AND EXISTS (SELECT 1 FROM daily_bars b WHERE b.symbol = i.symbol)"
                    " ORDER BY symbol"
                ).fetchall()
            ]
            if not symbols:
                return
            progress = self._new_progress("funds")
            progress["total"] = len(symbols)
            self._progress = progress
            failures = 0
            last_report = time.monotonic()
            with ThreadPoolExecutor(max_workers=FUND_CHECK_WORKERS) as pool:
                # Small batches, so giving up leaves the rest unasked.
                for at in range(0, len(symbols), FUND_CHECK_GIVE_UP):
                    batch = symbols[at : at + FUND_CHECK_GIVE_UP]
                    jobs = {pool.submit(self._fund_check, symbol): symbol for symbol in batch}
                    for job in as_completed(jobs):
                        progress["done"] += 1
                        try:
                            is_fund = job.result()
                        except Exception as e:
                            logger.warning("Could not check %s for ETF: %s", jobs[job], e)
                            progress["errors"] += 1
                            failures += 1
                            continue
                        failures = 0
                        cur.execute(
                            "UPDATE instruments SET is_fund = ? WHERE symbol = ?",
                            [is_fund, jobs[job]],
                        )
                    if failures >= FUND_CHECK_GIVE_UP:
                        logger.warning("Stopping the ETF check; the next update tries again")
                        break
                    if time.monotonic() - last_report >= PROGRESS_SECONDS:
                        self._report()
                        last_report = time.monotonic()
            self._report()
        except Exception as e:
            logger.warning("ETF check failed: %s", e)

    def _fill_gaps(self, cur) -> None:
        """Fill missing share bars after the price job. Keep its result even if Yahoo fails."""
        fetch = self._share_history
        if fetch is None:
            return
        filled = refused = no_row = no_volume = unusable = 0
        try:
            candidates = cur.execute(
                """
                WITH spans AS (
                    SELECT symbol, min(b.date) AS first_day, max(b.date) AS last_day
                    FROM daily_bars b JOIN instruments i USING (symbol)
                    WHERE NOT i.is_index GROUP BY symbol
                ),
                calendar AS (
                    SELECT date FROM daily_bars WHERE symbol = 'Nifty 50' AND close IS NOT NULL
                )
                SELECT s.symbol, s.first_day, s.last_day, list(c.date ORDER BY c.date)
                FROM spans s
                JOIN calendar c ON c.date BETWEEN s.first_day AND s.last_day
                LEFT JOIN gap_fill_coverage g ON g.symbol = s.symbol
                LEFT JOIN daily_bars b ON b.symbol = s.symbol AND b.date = c.date
                WHERE b.symbol IS NULL
                  AND (g.symbol IS NULL OR c.date NOT BETWEEN g.first_day AND g.last_day)
                GROUP BY s.symbol, s.first_day, s.last_day
                ORDER BY s.symbol
                """
            ).fetchall()
            if not candidates:
                return
            # A new order each run: stocks Yahoo cannot answer must not stop the fill
            # in front of the same later stocks every time.
            self._shuffle(candidates)
            remaining_days = sum(len(missing) for _, _, _, missing in candidates)
            progress = self._new_progress("gaps")
            progress["total"] = len(candidates)
            self._progress = progress
            failures = 0
            last_report = time.monotonic()
            for symbol, first, last, missing in candidates:
                try:
                    rows = fetch(symbol, missing[0] - REQUEST_MARGIN, missing[-1] + REQUEST_MARGIN)
                except HistoryRateLimitError as e:
                    progress["errors"] += 1
                    logger.warning("Stopping the price gap fill at %s: %s", symbol, e)
                    break
                except Exception as e:
                    progress["errors"] += 1
                    failures += 1
                    logger.warning("Could not get Yahoo price history for %s: %s", symbol, e)
                    if failures >= GAP_FILL_GIVE_UP:
                        logger.warning(
                            "Stopping the price gap fill after %d failed requests", failures
                        )
                        break
                    continue
                finally:
                    progress["done"] += 1
                    if time.monotonic() - last_report >= PROGRESS_SECONDS:
                        self._report()
                        last_report = time.monotonic()
                failures = 0
                try:
                    result = self._fill_stock_gaps(cur, symbol, first, last, missing, rows)
                except Exception as e:
                    progress["errors"] += 1
                    logger.warning("Could not fill price gaps for %s: %s", symbol, e)
                    continue
                filled += len(result.bars)
                remaining_days -= len(missing)
                refused_days = set()
                for stretch in result.refusals:
                    logger.warning(
                        "Refused price gap for %s from %s to %s: %s",
                        symbol,
                        stretch.first,
                        stretch.last,
                        stretch.reason,
                    )
                    start = bisect_left(missing, stretch.first)
                    end = bisect_right(missing, stretch.last)
                    refused_days.update(missing[start:end])
                returned = {bar.date: bar.volume for bar in rows}
                unfilled = set(missing) - refused_days - {bar.date for bar in result.bars}
                absent = len(unfilled - returned.keys())
                zero_volume = sum(returned.get(day) == 0 for day in unfilled)
                refused += len(refused_days)
                no_row += absent
                no_volume += zero_volume
                unusable += len(unfilled) - absent - zero_volume
            self._report()
            line = (
                f"Price gap fill: {filled} days filled. Left: {refused} in refused stretches,"
                f" {no_row} with no Yahoo row, {no_volume} with zero volume,"
                f" {unusable} with unusable rows, {remaining_days} not answered"
            )
            logger.info(line)
            print(line, flush=True)
        except Exception as e:
            logger.warning("Price gap fill failed: %s", e)
        if filled:
            try:
                self._write_analytics(cur)
            except Exception as e:
                logger.warning("Recomputing analytics after filling price gaps failed: %s", e)

    def _fill_stock_gaps(self, cur, symbol, first, last, missing, rows):
        stored = {
            day: (close, source)
            for day, close, source in cur.execute(
                "SELECT date, close, source FROM daily_bars WHERE symbol = ?", [symbol]
            ).fetchall()
        }
        factors = cur.execute(
            "SELECT date, factor FROM adjustment_factors WHERE symbol = ?", [symbol]
        ).fetchall()
        result = fill_missing(rows, missing, stored, factors)
        cur.execute("BEGIN")
        try:
            insert_bars(cur, result.bars)
            if result.covered:
                cur.execute(
                    "INSERT OR REPLACE INTO gap_fill_coverage VALUES (?, ?, ?)",
                    [symbol, first, last],
                )
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
        return result

    def _refresh(self, cur) -> tuple[int, list[str], dict[str, int]]:
        today = self._today()
        floor = max(SOURCE_FLOOR, today - timedelta(days=365 * self._years))
        with self._phase("stock list sync"):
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
        rows = 0
        pending_bars: list[Bar] = []
        pending_snapshots: list[tuple[str, date, list[CorporateAction]]] = []
        pending_stocks = [0]

        def write(
            bars: list[Bar],
            snapshot: tuple[str, date, list[CorporateAction]] | None = None,
        ) -> None:
            fresh = [b for b in bars if b.date > last.get(b.symbol, date.min)]
            if not fresh and snapshot is None:
                return
            pending_bars.extend(fresh)
            if snapshot is not None:
                pending_snapshots.append(snapshot)
            pending_stocks[0] += 1
            if pending_stocks[0] >= WRITE_BATCH:
                flush()

        def flush() -> None:
            """Save the collected stocks in one transaction; a failure drops only this batch."""
            nonlocal rows
            batch, snapshots = pending_bars[:], pending_snapshots[:]
            pending_bars.clear()
            pending_snapshots.clear()
            pending_stocks[0] = 0
            if not batch and not snapshots:
                return
            cur.execute("BEGIN")
            try:
                replace_corporate_actions_bulk(cur, snapshots, today)
                insert_bars(cur, batch)
                cur.execute("COMMIT")
            except Exception:
                cur.execute("ROLLBACK")
                raise
            for b in batch:
                last[b.symbol] = max(b.date, last.get(b.symbol, date.min))
            rows += len(batch)

        newest_close = dict(
            cur.execute(
                "SELECT symbol, arg_max(close, date) FROM daily_bars WHERE close IS NOT NULL"
                " GROUP BY symbol"
            ).fetchall()
        )
        filed_from, filed = self._read_day_files(cur, today)
        action_failures = 0
        unchecked: list[str] = []
        held: list[str] = []

        def corporate_actions(symbol: str, start: date) -> list[CorporateAction] | None:
            """None when they cannot be had now; a later run fetches the same window again."""
            nonlocal action_failures
            if action_failures >= ACTIONS_GIVE_UP:
                return None
            try:
                actions = self._source.fetch_corporate_actions(symbol, start, today)
            except Exception as e:
                logger.debug("No corporate actions for %s: %s", symbol, e)
                action_failures += 1
                return None
            action_failures = 0
            return actions

        def equity(symbol: str, latest: Bar | None = None, days: list[Bar] | None = None) -> Item:
            previous = last.get(symbol)
            action_start = action_starts.get(symbol, floor)

            def fetch():
                if previous is None:
                    bars = self._source.fetch_bars(symbol, floor, today)
                    if not bars:
                        return None
                    return bars, self._source.fetch_corporate_actions(symbol, action_start, today)
                elif days is not None:
                    bars = days
                elif latest is None or latest.date <= previous:
                    bars = []
                elif weekdays_between(previous, latest.date) > 0:
                    start = previous + timedelta(days=1)
                    bars = self._source.fetch_bars(symbol, start, latest.date)
                    if not bars:
                        raise RuntimeError(f"no history returned for gap {start} to {latest.date}")
                else:
                    bars = [latest]
                return bars, corporate_actions(symbol, action_start)

            def apply(result):
                if result is None:
                    cur.execute(
                        "UPDATE instruments SET history_checked = TRUE WHERE symbol = ?", [symbol]
                    )
                    return
                bars, actions = result
                if actions is not None:
                    write(bars, (symbol, action_start, actions))
                    return
                unchecked.append(symbol)
                close = newest_close.get(symbol)
                for bar in sorted(bars, key=lambda b: b.date):
                    if bar.date <= previous:
                        continue
                    if close and abs(bar.close / close - 1) > UNCHECKED_MOVE:
                        held.append(symbol)
                        return
                    close = bar.close
                write(bars)

            return symbol, fetch, apply

        def index_history(name: str, start: date) -> Item:
            return name, lambda: self._source.fetch_index_bars(name, start, today), write

        def bulk(chunk: list[str]) -> Item:
            def apply(bars):
                quotes = {bar.symbol: bar for bar in bars}
                return [equity(symbol, quotes.get(symbol)) for symbol in chunk]

            return f"{chunk[0]}..", lambda: self._source.fetch_latest_bars(chunk), apply

        items: list[Item] = [equity(s) for s in equities if s not in last]
        have = []
        for symbol in equities:
            if symbol not in last:
                continue
            # A stock that stopped before the files begin takes the stock-by-stock route.
            if filed and last[symbol] >= filed_from:
                days = [
                    bars[symbol] for day, bars in filed if day > last[symbol] and symbol in bars
                ]
                items.append(equity(symbol, days=days))
            else:
                have.append(symbol)
        items += [bulk(have[i : i + BULK_SIZE]) for i in range(0, len(have), BULK_SIZE)]
        for name in INDEX_NAMES:
            start = last[name] + timedelta(days=1) if name in last else floor
            if start <= today:
                items.append(index_history(name, start))

        with self._phase("fetching and saving prices and actions"):
            errors = self._run_items(items)
            flush()
        if unchecked:
            line = (
                f"Splits and bonuses could not be checked for {len(unchecked)} stocks."
                f" Prices held back after a large move: {', '.join(held) or 'none'}"
            )
            logger.warning(line)
            print(line, flush=True)
        return rows, errors, {"unchecked": len(unchecked), "held": len(held)}

    def _read_day_files(self, cur, today: date) -> tuple[date, list[tuple[date, dict]]]:
        """The newest stored share day, and the daily files after it, oldest first.

        An empty list sends the update the stock-by-stock way.
        """
        (newest,) = cur.execute(
            "SELECT max(date) FROM daily_bars ANTI JOIN"
            " (SELECT symbol FROM instruments WHERE is_index) USING (symbol)"
        ).fetchone()
        if self._day_file is None or newest is None:
            return today, []
        if (today - newest).days > DAY_FILE_LIMIT:
            return today, []
        found = []
        for n in range(1, (today - newest).days + 1):
            day = newest + timedelta(days=n)
            if day.weekday() >= 5:
                continue
            try:
                bars = self._day_file(day)
            except Exception as e:
                logger.warning("Could not read the daily price file for %s: %s", day, e)
                return today, []
            if bars:
                found.append((day, {bar.symbol: bar for bar in bars}))
        return newest, found

    def _download_history(self, cur, years: int) -> tuple[int, list[str]]:
        floor = max(SOURCE_FLOOR, self._today() - timedelta(days=365 * years))
        spans = cur.execute(
            """
            SELECT b.symbol, i.is_index, min(b.date), max(b.date), h.checked_from
            FROM daily_bars b
            JOIN instruments i USING (symbol)
            LEFT JOIN history_coverage h USING (symbol)
            GROUP BY b.symbol, i.is_index, h.checked_from
            HAVING least(min(b.date), h.checked_from) > ?
            ORDER BY b.symbol
            """,
            [floor],
        ).fetchall()
        rows = 0

        def history(
            symbol: str, is_index: bool, first: date, last: date, checked: date | None
        ) -> Item:
            # The checked range can start before the first bar for a newer listing.
            end = min(first, checked or first) - timedelta(days=1)

            def fetch():
                fetch_bars = self._source.fetch_index_bars if is_index else self._source.fetch_bars
                bars = [
                    b
                    for b in fetch_bars(symbol, floor, end)
                    if b.symbol == symbol and floor <= b.date <= end
                ]
                action_start = min((b.date for b in bars), default=first)
                actions = (
                    None
                    if is_index
                    else self._source.fetch_corporate_actions(symbol, action_start, last)
                )
                return bars, action_start, actions

            def apply(result):
                nonlocal rows
                bars, action_start, actions = result
                cur.execute("BEGIN")
                try:
                    insert_bars(cur, bars)
                    if actions is not None:
                        replace_corporate_actions(cur, symbol, action_start, last, actions)
                    cur.execute(
                        "INSERT OR REPLACE INTO history_coverage VALUES (?, ?)", [symbol, floor]
                    )
                    cur.execute("COMMIT")
                except BaseException:
                    cur.execute("ROLLBACK")
                    raise
                rows += len(bars)

            return symbol, fetch, apply

        errors = self._run_items([history(*span) for span in spans])
        return rows, errors

    def _run_items(self, items: list[Item]) -> list[str]:
        errors = []
        failed = []
        p = self._progress
        pending: dict = {}
        last_report = time.monotonic()
        pool = ThreadPoolExecutor(max_workers=self._workers)
        try:
            while items or pending:
                p["total"] += len(items)
                for label, fetch, apply in items:
                    pending[pool.submit(copy_context().run, fetch)] = (label, apply)
                items = []
                finished, _ = wait(pending, timeout=PROGRESS_SECONDS, return_when=FIRST_COMPLETED)
                for f in finished:
                    label, apply = pending.pop(f)
                    try:
                        result = f.result()
                        with self._phase("  of which saving results"):
                            items += apply(result) or []
                    except Exception as e:
                        errors.append(f"{label}: {e}")
                        p["errors"] += 1
                        failed.append(label)
                    p["done"] += 1
                    if (
                        p["done"] >= ABORT_MIN_STEPS
                        and p["errors"] > p["done"] * ABORT_FAILURE_RATIO
                    ):
                        self._aborted = True
                        break
                if self._aborted:
                    break
                if time.monotonic() - last_report >= PROGRESS_SECONDS:
                    self._report()
                    last_report = time.monotonic()
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
        self._report()
        self._summarize(failed)
        return errors

    def progress_line(self) -> str:
        p = self._progress
        pct = 100 * p["errors"] / p["done"] if p["done"] else 0.0
        return (
            f"{p['kind']}: {p['done']} of {p['total']} steps done, "
            f"{p['errors']} failed ({pct:.1f}%)"
        )

    def _report(self) -> None:
        line = self.progress_line()
        logger.info(line)
        print(line, flush=True)

    def _summarize(self, failed: list[str]) -> None:
        p = self._progress
        ok = p["done"] - p["errors"]
        names = ", ".join(failed) if failed else "none"
        line = f"summary: {ok} ok, {p['errors']} failed. Failed: {names}"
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

    def _build_deferred_analytics(self, cur) -> str | None:
        """Build what the price job left for gap fill to build; return why it failed, if it did."""
        if not self._analytics_stale:
            return None
        try:
            self._write_analytics(cur)
        except Exception as e:
            logger.warning("Writing analytics after the price job failed: %s", e)
            return f"{type(e).__name__}: {e}"
        return None

    def _write_analytics(self, cur) -> None:
        with self._phase("metrics"):
            self._write_metrics(cur)
        with self._phase("mood"):
            write_mood(cur)
        with self._phase("scores"):
            write_scores(cur)
        self._analytics_stale = False

    def _sync_instruments(self, cur) -> None:
        try:
            listed = self._source.list_instruments()
        except Exception as e:
            # The list comes from the live feed, which can be empty while closing prices exist.
            if not cur.execute("SELECT 1 FROM instruments WHERE NOT is_index LIMIT 1").fetchone():
                raise
            logger.warning("Keeping the stored stock list, could not fetch a new one: %s", e)
            listed = []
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
