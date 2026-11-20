"""Record real NSE MCP responses as test fixtures.

Run by hand only (needs network). Writes one JSON file per call into
tests/fixtures/nse/ and prints the time each call took. Keep fixtures small:
they are for tests, not a data copy.
"""

import asyncio
import json
import sys
import time
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

EOD = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
LIVE = "https://mcp.nseindia.in/cmmkt/mcp"
OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "nse"

CALLS = {
    EOD: [
        (
            "eod_stock_history_reliance",
            "get_stock_history",
            {"symbol": "RELIANCE", "months": 3, "endDate": "2026-11-13"},
        ),
        (
            "eod_corporate_actions_reliance",
            "get_corporate_actions",
            {"symbol": "RELIANCE", "fromDate": "2021-11-01", "toDate": "2026-11-20"},
        ),
        ("eod_bulk_quote", "get_bulk_quote", {"symbols": ["RELIANCE", "TCS", "INFY"]}),
        (
            "eod_index_history_nifty50",
            "get_index_history",
            {"indexName": "Nifty 50", "months": 1, "endDate": "2026-11-13"},
        ),
        (
            "eod_index_history_vix",
            "get_index_history",
            {"indexName": "India VIX", "months": 1, "endDate": "2026-11-13"},
        ),
        (
            "eod_index_snapshot_nifty",
            "get_index_snapshot",
            {"date": "2026-11-13", "filter": "nifty 50"},
        ),
        ("eod_market_breadth", "get_market_breadth", {"date": "2026-11-13"}),
        (
            "eod_top_movers_gain",
            "get_top_movers",
            {"date": "2026-11-13", "n": 5, "direction": "gain"},
        ),
        (
            "eod_top_by_volume",
            "get_top_by_volume",
            {"date": "2026-11-13", "n": 5, "sortBy": "volume"},
        ),
        ("eod_lookup_symbol", "nse_lookup_symbol", {"query": "TATA"}),
        ("eod_search_symbols", "search_symbols", {"query": "HDFC"}),
        ("eod_market_mood", "get_market_mood", {"date": "2026-11-13"}),
    ],
    LIVE: [
        ("live_equity_stocks", "cm_get_equity_stocks", {"limit": 5, "symbolFilter": "RELI"}),
        ("live_stock_quote", "cm_get_stock_quote", {"symbol": "RELIANCE"}),
        ("live_indices_broad", "cm_get_live_indices", {"group": "broad", "nameFilter": ""}),
        ("live_allstocks_status", "cm_get_allstocks_status", {}),
    ],
}


async def record(url, calls):
    async with streamable_http_client(url) as streams:
        async with ClientSession(streams[0], streams[1]) as session:
            await session.initialize()
            for name, tool, args in calls:
                t0 = time.perf_counter()
                res = await session.call_tool(tool, args)
                ms = round((time.perf_counter() - t0) * 1000)
                texts = [c.text for c in res.content if getattr(c, "type", "") == "text"]
                parsed = []
                for t in texts:
                    try:
                        parsed.append(json.loads(t))
                    except ValueError:
                        parsed.append(t)
                is_error = bool(getattr(res, "is_error", getattr(res, "isError", False)))
                body = {
                    "tool": tool,
                    "args": args,
                    "is_error": is_error,
                    "content": parsed[0] if len(parsed) == 1 else parsed,
                }
                out_path = OUT / f"{name}.json"
                out_path.write_text(
                    json.dumps(body, indent=1, ensure_ascii=False),
                    encoding="utf-8",
                )
                print(f"{name}: {ms} ms, {sum(len(t) for t in texts)} chars")


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    only = set(sys.argv[1:])
    for url, calls in CALLS.items():
        await record(url, [c for c in calls if not only or c[0] in only])


if __name__ == "__main__":
    asyncio.run(main())
