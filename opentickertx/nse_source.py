"""MarketSource backed by the two NSE MCP servers. Tool shapes are in docs/NseMcpNotes.md."""

import asyncio
import json
import logging
import math
import string
import time
from collections.abc import Callable
from datetime import date, datetime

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

Caller = Callable[[str, str, dict], dict]
logger = logging.getLogger(__name__)


class NseError(Exception):
    """The source answered, but with an error."""


async def _call_tool(url: str, tool: str, args: dict) -> dict:
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async with streamable_http_client(url) as streams:
        async with ClientSession(streams[0], streams[1]) as session:
            await session.initialize()
            res = await session.call_tool(tool, args)
    texts = [c.text for c in res.content if getattr(c, "type", "") == "text"]
    try:
        return json.loads(texts[0])
    except (IndexError, ValueError) as e:
        raise NseError(f"{tool}: reply was not JSON") from e


def mcp_caller(url: str, tool: str, args: dict) -> dict:
    return asyncio.run(asyncio.wait_for(_call_tool(url, tool, args), TIMEOUT_SECONDS))


class NseMcpSource:
    def __init__(self, caller: Caller = mcp_caller, sleep: Callable[[float], None] = time.sleep):
        self._caller = caller
        self._sleep = sleep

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
        """Rows for [start, end], walking backwards from `end` one window at a time."""
        rows: list[dict] = []
        cursor = end
        while cursor >= start:
            try:
                data = self._call(
                    EOD_URL, tool, {key: name, "months": months, "endDate": cursor.isoformat()}
                )
            except NseError as e:
                if "not found" in str(e).lower():
                    break
                raise
            rows += [
                r for r in data.get("data", []) if start <= date.fromisoformat(r["date"]) <= end
            ]
            nxt = data.get("next_end_date")
            if not nxt or date.fromisoformat(nxt) >= cursor:
                break
            cursor = date.fromisoformat(nxt)
        return sorted(rows, key=lambda r: r["date"])

    def fetch_bars(self, symbol: str, start: date, end: date) -> list[Bar]:
        rows = self._history("get_stock_history", "symbol", symbol, 3, start, end)
        return [
            Bar(
                symbol=symbol,
                date=date.fromisoformat(r["date"]),
                open=r["open"],
                high=r["high"],
                low=r["low"],
                close=r["close"],
                prev_close=r.get("prevClose"),
                volume=r["volume"],
                turnover=r.get("totalTradedValue"),
            )
            for r in rows
            # NSE sometimes returns a tiny T+0 settlement trade (series T0) in place of the
            # day's normal row; it would corrupt the bar, so the day is left as a gap instead.
            if r.get("series") != "T0"
        ]

    def fetch_index_bars(self, index: str, start: date, end: date) -> list[Bar]:
        rows = self._history("get_index_history", "indexName", index, 12, start, end)
        return [
            Bar(
                symbol=index,
                date=date.fromisoformat(r["date"]),
                open=r["open"],
                high=r["high"],
                low=r["low"],
                close=r["close"],
                prev_close=round(r["close"] - r["pointsChange"], 4)
                if r.get("pointsChange") is not None
                else None,
                volume=r.get("volume") or 0,
                turnover=r["turnoverCr"] * 1e7 if r.get("turnoverCr") is not None else None,
            )
            for r in rows
        ]

    def fetch_latest_bars(self, symbols: list[str]) -> list[Bar]:
        bars = []
        for i in range(0, len(symbols), BULK_SIZE):
            data = self._call(EOD_URL, "get_bulk_quote", {"symbols": symbols[i : i + BULK_SIZE]})
            bars += [
                Bar(
                    symbol=q["symbol"],
                    date=date.fromisoformat(q["date"]),
                    open=q["open"],
                    high=q["high"],
                    low=q["low"],
                    close=q["close"],
                    prev_close=q.get("prev_close"),
                    volume=q["volume"],
                )
                for q in data.get("quotes", [])
            ]
        return bars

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
            if kind in {"split", "bonus"} and (
                factor is None or not math.isfinite(factor) or factor <= 0
            ):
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
