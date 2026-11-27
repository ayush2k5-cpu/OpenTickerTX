"""Fundamentals refresh: weekly pull of Nifty 500 statements and snapshots into the store.

Field rules follow docs/ScorecardMaths.md section 1. Ratios are stored as fractions. Each symbol
is written in one transaction, so a failed fetch keeps that symbol's old rows. Symbols fetched in
the last FRESH_DAYS are skipped, so a stopped run resumes where it left off.
"""

import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import fields
from datetime import UTC, datetime, timedelta

import duckdb

from opentickertx.fundamentals_source import (
    FundamentalsSnapshot,
    FundamentalsSource,
    StatementPeriod,
)
from opentickertx.scores import write_scores

COVERAGE_INDEX = "Nifty 500"
FRESH_DAYS = 6
ATTEMPTS = 3
BACKOFF_SECONDS = 2.0
FAILURE_RATIO = 0.10
PROGRESS_EVERY = 50
KIND = "fundamentals"
logger = logging.getLogger(__name__)

PERIOD_COLUMNS = [f.name for f in fields(StatementPeriod) if f.name != "symbol"]
SNAPSHOT_COLUMNS = ["market_cap", "pe", "pb", "ev_ebitda", "dividend_yield"]
DERIVED_COLUMNS = [
    "revenue_growth_1y",
    "revenue_cagr_3y",
    "eps_growth_1y",
    "eps_cagr_3y",
    "net_profit_growth_1y",
    "roe",
    "roce",
    "net_margin",
    "operating_margin",
    "debt_to_equity",
]
LATEST_COLUMNS = [
    "fetched_at",
    "latest_period",
    "financial_currency",
    *SNAPSHOT_COLUMNS,
    "yf_sector",
    "yf_industry",
    *DERIVED_COLUMNS,
]


def _div(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None or b == 0 else a / b


def _growth(new: float | None, old: float | None) -> float | None:
    return None if new is None or old is None or old <= 0 else new / old - 1


def _cagr(new: float | None, old: float | None, years: int) -> float | None:
    if new is None or old is None or new <= 0 or old <= 0:
        return None
    return (new / old) ** (1 / years) - 1


def _positive(value: float | None) -> float | None:
    return value if value is not None and value > 0 else None


def compute_fundamentals(
    periods: list[StatementPeriod], snapshot: FundamentalsSnapshot | None
) -> dict:
    """One fundamentals_latest row (without fetched_at) from annual periods and the snapshot."""
    annual = sorted(
        (p for p in periods if p.period_type == "annual"), key=lambda p: p.period_end, reverse=True
    )
    row: dict = dict.fromkeys(LATEST_COLUMNS[1:])
    if snapshot is not None:
        row.update(
            market_cap=snapshot.market_cap,
            pe=_positive(snapshot.pe),
            pb=snapshot.pb,
            ev_ebitda=snapshot.ev_ebitda,
            dividend_yield=snapshot.dividend_yield,
            yf_sector=snapshot.sector,
            yf_industry=snapshot.industry,
            financial_currency=snapshot.financial_currency,
        )
    if not annual:
        return row
    y0 = annual[0]
    y1 = annual[1] if len(annual) > 1 else None
    y3 = annual[3] if len(annual) > 3 else None
    equity = _positive(y0.equity)
    capital = (
        y0.total_assets - y0.current_liabilities
        if y0.total_assets is not None and y0.current_liabilities is not None
        else None
    )
    row.update(
        latest_period=y0.period_end,
        financial_currency=row["financial_currency"] or y0.financial_currency,
        revenue_growth_1y=_growth(y0.revenue, y1 and y1.revenue),
        revenue_cagr_3y=_cagr(y0.revenue, y3 and y3.revenue, 3),
        eps_growth_1y=_growth(y0.eps, y1 and y1.eps),
        eps_cagr_3y=_cagr(y0.eps, y3 and y3.eps, 3),
        net_profit_growth_1y=_growth(y0.net_income, y1 and y1.net_income),
        roe=_div(y0.net_income, equity),
        roce=_div(y0.ebit, _positive(capital)),
        net_margin=_div(y0.net_income, y0.revenue),
        operating_margin=_div(y0.operating_income, y0.revenue),
        debt_to_equity=_div(y0.total_debt, equity),
    )
    return row


def coverage(cur) -> list[str]:
    """Symbols in the latest stored Nifty 500 list that are known instruments."""
    return [
        r[0]
        for r in cur.execute(
            "SELECT m.symbol FROM index_members m JOIN instruments i USING (symbol)"
            " WHERE m.index_name = ? AND m.as_of ="
            " (SELECT max(as_of) FROM index_members WHERE index_name = ?)"
            " ORDER BY m.symbol",
            [COVERAGE_INDEX, COVERAGE_INDEX],
        ).fetchall()
    ]


def write_symbol(
    cur,
    symbol: str,
    periods: list[StatementPeriod],
    snapshot: FundamentalsSnapshot | None,
    fetched_at: datetime,
) -> None:
    """Replace one symbol's periods and latest row in one transaction."""
    row = compute_fundamentals(periods, snapshot)
    row["fetched_at"] = fetched_at
    cur.execute("BEGIN")
    try:
        cur.execute("DELETE FROM fundamental_periods WHERE symbol = ?", [symbol])
        if periods:
            marks = ", ".join("?" * (len(PERIOD_COLUMNS) + 1))
            cur.executemany(
                f"INSERT OR REPLACE INTO fundamental_periods (symbol, {', '.join(PERIOD_COLUMNS)})"
                f" VALUES ({marks})",
                [[symbol, *(getattr(p, c) for c in PERIOD_COLUMNS)] for p in periods],
            )
        marks = ", ".join("?" * (len(LATEST_COLUMNS) + 1))
        cur.execute(
            f"INSERT OR REPLACE INTO fundamentals_latest (symbol, {', '.join(LATEST_COLUMNS)})"
            f" VALUES ({marks})",
            [symbol, *(row[c] for c in LATEST_COLUMNS)],
        )
        cur.execute("COMMIT")
    except Exception:
        cur.execute("ROLLBACK")
        raise


class FundamentalsRefresher:
    def __init__(
        self,
        con: duckdb.DuckDBPyConnection,
        source: FundamentalsSource,
        workers: int = 2,
        now: Callable[[], datetime] = lambda: datetime.now(UTC).replace(tzinfo=None),
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._con = con
        self._source = source
        self._workers = max(1, workers)
        self._now = now
        self._sleep = sleep
        self._lock = threading.Lock()
        self.progress = {"done": 0, "total": 0, "errors": 0, "skipped": 0}

    def run(self) -> bool:
        """Blocking run for the CLI. True unless more than 10 percent of fetches failed."""
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("a fundamentals refresh is already running")
        try:
            return self._execute()
        finally:
            self._lock.release()

    def start_background(self) -> bool:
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
        """A Nifty 500 list exists but no fundamentals are stored yet."""
        cur = self._con.cursor()
        has_any = cur.execute("SELECT count(*) FROM fundamentals_latest").fetchone()[0]
        return not has_any and bool(coverage(cur))

    def last_error(self) -> str | None:
        row = (
            self._con.cursor()
            .execute(
                "SELECT error FROM refresh_runs WHERE kind = ? AND status <> 'running'"
                " ORDER BY id DESC LIMIT 1",
                [KIND],
            )
            .fetchone()
        )
        return row[0] if row else None

    def _execute(self) -> bool:
        cur = self._con.cursor()
        started = self._now()
        cur.execute(
            "UPDATE refresh_runs SET status = 'interrupted', finished = ?"
            " WHERE status = 'running' AND kind = ?",
            [started, KIND],
        )
        run_id = cur.execute(
            "INSERT INTO refresh_runs (started, kind, status, rows) VALUES (?, ?, 'running', 0)"
            " RETURNING id",
            [started, KIND],
        ).fetchone()[0]
        try:
            written, errors, total = self._refresh(cur)
            if written:
                write_scores(cur)
            if total == 0 and not coverage(cur):
                status, error = "failed", "No Nifty 500 list stored yet, so nothing to fetch."
            else:
                too_many = len(errors) > FAILURE_RATIO * max(total, 1)
                status = "failed" if too_many else "success"
                error = (
                    f"{len(errors)} of {total} symbols failed; first errors: "
                    + "; ".join(errors[:3])
                    if errors
                    else None
                )
        except Exception as e:
            written, status, error = 0, "failed", f"{type(e).__name__}: {e}"
        cur.execute(
            "UPDATE refresh_runs SET finished = ?, status = ?, rows = ?, error = ? WHERE id = ?",
            [self._now(), status, written, error, run_id],
        )
        return status == "success"

    def _refresh(self, cur) -> tuple[int, list[str], int]:
        cutoff = self._now() - timedelta(days=FRESH_DAYS)
        fresh = {
            r[0]
            for r in cur.execute(
                "SELECT symbol FROM fundamentals_latest WHERE fetched_at >= ?", [cutoff]
            ).fetchall()
        }
        symbols = [s for s in coverage(cur) if s not in fresh]
        self.progress = {"done": 0, "total": len(symbols), "errors": 0, "skipped": len(fresh)}
        errors: list[str] = []
        written = 0
        with ThreadPoolExecutor(max_workers=self._workers) as pool:
            futures = {pool.submit(self._fetch, s): s for s in symbols}
            for future in as_completed(futures):
                symbol = futures[future]
                try:
                    periods, snapshot = future.result()
                    if periods or snapshot:
                        write_symbol(cur, symbol, periods, snapshot, self._now())
                        written += 1
                except Exception as e:
                    errors.append(f"{symbol}: {e}")
                    self.progress["errors"] += 1
                self.progress["done"] += 1
                if self.progress["done"] % PROGRESS_EVERY == 0:
                    self._report()
        self._report()
        return written, errors, len(symbols)

    def _fetch(self, symbol: str) -> tuple[list[StatementPeriod], FundamentalsSnapshot | None]:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return self._source.fetch_statements(symbol), self._source.fetch_snapshot(symbol)
            except Exception:
                if attempt == ATTEMPTS:
                    raise
                self._sleep(BACKOFF_SECONDS * attempt)
        raise AssertionError("unreachable")

    def _report(self) -> None:
        p = self.progress
        line = (
            f"fundamentals: {p['done']} of {p['total']} symbols done, {p['errors']} failed,"
            f" {p['skipped']} skipped (fetched in the last {FRESH_DAYS} days)"
        )
        logger.info(line)
        print(line, flush=True)
