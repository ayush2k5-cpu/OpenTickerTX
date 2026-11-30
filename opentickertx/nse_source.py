"""MarketSource backed by the two NSE MCP servers. Tool shapes are in docs/NseMcpNotes.md."""

import asyncio
import json
import logging
import math
import string
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from contextvars import ContextVar
from datetime import date, datetime, timedelta

from opentickertx.source import IST, Bar, CorporateAction, Instrument, Quote

EOD_URL = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
LIVE_URL = "https://mcp.nseindia.in/cmmkt/mcp"

TIMEOUT_SECONDS = 30
RETRIES = 3
BACKOFF_SECONDS = 1.0
LIST_CAP = 500
BULK_SIZE = 50
PREFIX_CHARS = string.ascii_uppercase + string.digits + "&-"
MAX_PREFIX_LEN = 4
# Share series. The history tool returns one row per day and sometimes picks another security of
# the same company (a bond, a partly paid share, a T+0 settlement trade) with an unrelated price.
EQUITY_SERIES = {"EQ", "BE", "BZ", "SM", "ST", "SZ"}
# The same request can answer with the share one time and the other security the next.
SERIES_ASKS = 4
# A shorter hole at the start of an index range is a weekend or holidays, not missing history.
OLDER_INDEX_GAP = timedelta(days=10)

Caller = Callable[[str, str, dict], dict]
OlderIndex = Callable[[str, date, date], list[Bar]]
logger = logging.getLogger(__name__)


class NseError(Exception):
    """The source answered, but with an error."""


def _is_share(row: dict) -> bool:
    return row.get("series") is None or row["series"] in EQUITY_SERIES


def _equity_rows(rows: Iterable[dict]) -> Iterator[dict]:
    """Rows for the share itself; any other series leaves that day as a gap."""
    return filter(_is_share, rows)


def _valid_bar_rows(
    rows: Iterable[dict], *, index: bool = False
) -> Iterator[tuple[dict, date, int]]:
    today = datetime.now(IST).date()
    skipped = 0
    for row in rows:
        volume = row.get("volume")
        if index and volume is None:
            volume = 0
        try:
            day = date.fromisoformat(row["date"])
            prices = [row.get(key) for key in ("open", "high", "low", "close")]
            valid = (
                day <= today
                and all(math.isfinite(price) and price > 0 for price in prices)
                and row["high"] >= row["low"]
                and math.isfinite(volume)
                and volume >= 0
            )
        except (KeyError, TypeError, ValueError, OverflowError):
            valid = False
        if valid:
            yield row, day, volume
        else:
            skipped += 1
    if skipped:
        logger.warning("Skipped %d invalid NSE bar rows", skipped)


class _DropSessionTermination(logging.Filter):
    """The server answers 501 when a session is closed; it is harmless, so it is not logged."""

    def filter(self, record: logging.LogRecord) -> bool:
        return "Session termination failed" not in record.getMessage()


logging.getLogger("mcp.client.streamable_http").addFilter(_DropSessionTermination())


class _McpSession:
    """One MCP connection kept open on its own event loop and used by a single worker thread.

    The connection lives inside one long-running task so it is opened and closed by the same task.
    """

    def __init__(self, url: str):
        self._url = url
        self._loop = asyncio.new_event_loop()
        self._queue: asyncio.Queue | None = None
        self._task: asyncio.Task | None = None

    def call(self, tool: str, args: dict) -> dict:
        try:
            res = self._loop.run_until_complete(self._call(tool, args))
        except Exception:
            self.close()
            raise
        texts = [c.text for c in res.content if getattr(c, "type", "") == "text"]
        try:
            return json.loads(texts[0])
        except (IndexError, ValueError) as e:
            raise NseError(f"{tool}: reply was not JSON") from e

    def close(self) -> None:
        if self.closed:
            return
        task, self._task = self._task, None
        try:
            if task is not None and not task.done():
                task.cancel()
                self._loop.run_until_complete(asyncio.gather(task, return_exceptions=True))
        except Exception as e:
            logger.debug("MCP session close failed: %s", e)
        finally:
            self._loop.close()

    @property
    def closed(self) -> bool:
        return self._loop.is_closed()

    async def _call(self, tool: str, args: dict):
        if self._task is None or self._task.done():
            self._queue = asyncio.Queue()
            ready = self._loop.create_future()
            self._task = self._loop.create_task(self._serve(self._queue, ready))
            await asyncio.wait_for(ready, TIMEOUT_SECONDS)
        reply = self._loop.create_future()
        await self._queue.put((tool, args, reply))
        return await asyncio.wait_for(reply, TIMEOUT_SECONDS)

    async def _serve(self, queue: asyncio.Queue, ready: asyncio.Future) -> None:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        current = None
        try:
            async with streamable_http_client(self._url) as streams:
                async with ClientSession(streams[0], streams[1]) as session:
                    await session.initialize()
                    ready.set_result(None)
                    while True:
                        tool, args, current = await queue.get()
                        try:
                            current.set_result(await session.call_tool(tool, args))
                        except Exception as e:
                            current.set_exception(e)
                        current = None
        except Exception as e:
            failure = ConnectionError(f"MCP session lost: {type(e).__name__}: {e}")
            for waiting in (ready, current):
                if waiting is not None and not waiting.done():
                    waiting.set_exception(failure)


class McpSessions:
    """Own the MCP sessions used by an operation and its worker threads."""

    def __init__(self):
        self._sessions: dict[tuple[threading.Thread, str], _McpSession] = {}
        self._lock = threading.Lock()

    def run[**P, T](self, operation: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
        token = _owner.set(self)
        try:
            return operation(*args, **kwargs)
        finally:
            _owner.reset(token)

    def call(self, url: str, tool: str, args: dict) -> dict:
        key = (threading.current_thread(), url)
        with self._lock:
            session = self._sessions.get(key)
            if session is None or session.closed:
                session = self._sessions[key] = _McpSession(url)
        return session.call(tool, args)

    def close(self) -> None:
        """Close this owner's sessions once its workers are idle or gone."""
        with self._lock:
            opened = list(self._sessions.values())
            self._sessions.clear()
        for session in opened:
            session.close()


_local = threading.local()
_owner: ContextVar[McpSessions | None] = ContextVar("mcp_session_owner", default=None)


def mcp_caller(url: str, tool: str, args: dict) -> dict:
    owner = _owner.get()
    if owner is None:
        owner = getattr(_local, "sessions", None)
        if owner is None:
            owner = _local.sessions = McpSessions()
    return owner.call(url, tool, args)


def close_sessions() -> None:
    """Close the current operation's sessions, or the calling thread's own sessions."""
    owner = _owner.get() or _local.__dict__.pop("sessions", None)
    if owner is not None:
        owner.close()


class NseMcpSource:
    def __init__(
        self,
        caller: Caller = mcp_caller,
        sleep: Callable[[float], None] = time.sleep,
        older_index: OlderIndex | None = None,
    ):
        self._caller = caller
        self._sleep = sleep
        self._older_index = older_index

    def close(self) -> None:
        close_sessions()

    def _call(self, url: str, tool: str, args: dict) -> dict:
        """One tool call. Transient failures retry with backoff; a JSON `error` key is final."""
        for attempt in range(RETRIES):
            try:
                data = self._caller(url, tool, args)
            except NseError:
                raise
            except Exception as e:
                if attempt == RETRIES - 1:
                    raise NseError(f"{tool}: {type(e).__name__}: {e}") from e
                self._sleep(BACKOFF_SECONDS * 2**attempt)
                continue
            if "error" in data:
                raise NseError(f"{tool}: {data['error']}")
            return data
        raise AssertionError("unreachable")

    def list_instruments(self) -> list[Instrument]:
        found: dict[str, Instrument] = {}
        pending = list(string.ascii_uppercase + string.digits)
        while pending:
            prefix = pending.pop(0)
            data = self._call(
                LIVE_URL, "cm_get_equity_stocks", {"limit": LIST_CAP, "symbolFilter": prefix}
            )
            stocks = data.get("stocks", [])
            for s in stocks:
                found[s["symbol"]] = Instrument(symbol=s["symbol"], series=s.get("series"))
            if len(stocks) >= LIST_CAP and len(prefix) < MAX_PREFIX_LEN:
                pending.extend(prefix + c for c in PREFIX_CHARS)
        return sorted(found.values(), key=lambda i: i.symbol)

    def _history(self, tool: str, key: str, name: str, months: int, start: date, end: date):
        """Read history windows backwards from `end` through `start`."""
        rows: list[dict] = []
        cursor = end
        while cursor >= start:
            args = {key: name, "months": months, "endDate": cursor.isoformat()}
            try:
                data = self._call(EOD_URL, tool, args)
            except NseError as e:
                message = str(e).lower()
                # Both mean there is nothing this old: a newer listing, or an older index window.
                if "not found" in message or "no data for index" in message:
                    break
                raise
            window = data.get("data", [])
            if key == "symbol":
                window = self._prefer_shares(tool, args, window)
            rows.extend(window)
            nxt = data.get("next_end_date")
            if not nxt or date.fromisoformat(nxt) >= cursor:
                break
            nxt = date.fromisoformat(nxt)
            if key == "indexName" and window:
                # An index reply can stop short of the window asked for, and next_end_date then
                # jumps over the missing days. Continue from the oldest day actually received.
                oldest = min(date.fromisoformat(row["date"]) for row in window)
                nxt = min(cursor, oldest) - timedelta(days=1)
            cursor = nxt
        return rows

    def _prefer_shares(self, tool: str, args: dict, window: list[dict]) -> list[dict]:
        """Ask again while some days came back as another security, and swap in any share row."""
        for _ in range(SERIES_ASKS - 1):
            if all(map(_is_share, window)):
                break
            try:
                again = self._call(EOD_URL, tool, args).get("data", [])
            except NseError as e:
                logger.warning("Could not ask again for share prices: %s", e)
                break
            shares = {row.get("date"): row for row in again if _is_share(row)}
            window = [r if _is_share(r) else shares.get(r.get("date"), r) for r in window]
        return window

    def fetch_bars(self, symbol: str, start: date, end: date) -> list[Bar]:
        rows = self._history("get_stock_history", "symbol", symbol, 3, start, end)
        bars = [
            Bar(
                symbol=symbol,
                date=day,
                open=r["open"],
                high=r["high"],
                low=r["low"],
                close=r["close"],
                prev_close=r.get("prevClose"),
                volume=volume,
                turnover=r.get("totalTradedValue"),
            )
            for r, day, volume in _valid_bar_rows(_equity_rows(rows))
            if start <= day <= end
        ]
        return sorted(bars, key=lambda bar: bar.date)

    def fetch_index_bars(self, index: str, start: date, end: date) -> list[Bar]:
        rows = self._history("get_index_history", "indexName", index, 12, start, end)
        bars = [
            Bar(
                symbol=index,
                date=day,
                open=r["open"],
                high=r["high"],
                low=r["low"],
                close=r["close"],
                prev_close=round(r["close"] - r["pointsChange"], 4)
                if r.get("pointsChange") is not None
                else None,
                volume=volume,
                turnover=r["turnoverCr"] * 1e7 if r.get("turnoverCr") is not None else None,
            )
            for r, day, volume in _valid_bar_rows(rows, index=True)
            if start <= day <= end
        ]
        bars.sort(key=lambda bar: bar.date)
        before = bars[0].date - timedelta(days=1) if bars else end
        if self._older_index and before - start > OLDER_INDEX_GAP:
            bars = self._older_index(index, start, before) + bars
        return bars

    def fetch_latest_bars(self, symbols: list[str]) -> list[Bar]:
        rows = []
        for i in range(0, len(symbols), BULK_SIZE):
            data = self._call(EOD_URL, "get_bulk_quote", {"symbols": symbols[i : i + BULK_SIZE]})
            rows.extend(data.get("quotes", []))
        return [
            Bar(
                symbol=q["symbol"],
                date=day,
                open=q["open"],
                high=q["high"],
                low=q["low"],
                close=q["close"],
                prev_close=q.get("prev_close"),
                volume=volume,
                turnover=q["close"] * volume,
            )
            for q, day, volume in _valid_bar_rows(_equity_rows(rows))
        ]

    def fetch_quotes(self, symbols: list[str]) -> list[Quote]:
        quotes = []
        for symbol in dict.fromkeys(symbols):
            try:
                data = self._call(LIVE_URL, "cm_get_stock_quote", {"symbol": symbol})
                stock = data["stock"]
                if stock["symbol"] != symbol:
                    continue
                price = float(stock["lastTradedPrice"])
                change = float(stock["change"])
                timestamp = datetime.fromisoformat(stock["latestTimestamp"])
            except (NseError, KeyError, TypeError, ValueError) as exc:
                logger.debug("Quote unavailable for %s: %s", symbol, exc)
                continue
            if price > 0 and math.isfinite(price) and math.isfinite(change):
                if timestamp.tzinfo is None:
                    timestamp = timestamp.replace(tzinfo=IST)
                quotes.append(Quote(symbol, price, change, timestamp))
        return quotes

    def fetch_corporate_actions(self, symbol: str, start: date, end: date) -> list[CorporateAction]:
        data = self._call(
            EOD_URL,
            "get_corporate_actions",
            {"symbol": symbol, "fromDate": start.isoformat(), "toDate": end.isoformat()},
        )
        actions = []
        for row in data["actions"]:
            ex_date = date.fromisoformat(row["exDate"])
            if not start <= ex_date <= end:
                continue
            kind = row["actionType"].lower()
            if kind not in {"split", "bonus", "dividend"}:
                kind = "other"
            factor = row.get("adjustmentFactor")
            if kind in {"split", "bonus"} and (factor is None or not 0.001 <= factor <= 1000):
                raise NseError(f"{symbol}: invalid {kind} adjustment factor for {ex_date}")
            actions.append(
                CorporateAction(
                    symbol,
                    ex_date,
                    kind,
                    purpose=row.get("purpose") or "",
                    adjustment_factor=factor,
                )
            )
        return actions
