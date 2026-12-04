# NSE MCP notes
*Tested live on 2026-11-20 against both NSE MCP servers. Recorder: `scripts/RecordNseFixtures.py`. Test fixtures in `tests/fixtures/nse/` are made up.*

## Connection
- Python `mcp` SDK 2.3.0 works. Use `mcp.client.streamable_http.streamable_http_client(url)` (older name `streamablehttp_client` is gone) and `ClientSession(streams[0], streams[1])`. `InitializeResult.server_info` (snake case in 2.x). Closing logs a harmless "Session termination failed: 501"
- Responses: one text content item holding JSON. Errors come back as normal JSON with an `error` key (for example `Symbol not found` for dates outside the window), not as MCP errors. One call raised `MCPError` once and the same calls then passed: treat it as transient and retry
- Speed: 30 sequential `get_stock_history` calls in 16 s (about 0.5 s each), no throttling seen. `get_top_by_volume` took 15 s once; `cm_get_stock_quote` 6 s once. Use a 30 s timeout
- Recorder: `scripts/RecordNseFixtures.py` (manual, network, output stays local). Fixtures in `tests/fixtures/nse/` copy the response shape with made-up values
## Tools (bhavcopy server `nse-bhavcopy-redis-mcp`, 21 tools; live server, 14 tools)
- History: `get_stock_history(symbol, months<=3, endDate)` per symbol only, returns `next_end_date` for chaining. Window starts about 2021-11-22 (5 years). Fields: series, open, high, low, close, prevClose, ltp, volume, totalTradedValue; `deliveryQty` and `ch52WeekHigh/Low` read 0
- **No whole-market-for-a-date call.** Backfill cost: about 3,100 equity symbols x 4 calls per year = about 12,500 calls, about 1.75 h at 0.5 s each sequential (about 30 min with 4 parallel). 5 years = 5 times that
- Daily update: `get_bulk_quote(symbols, max 50)` returns that day's official EOD OHLCV (date field). About 63 calls for the whole market, under a minute. The quote omits turnover, so bulk-update bars approximate it as close × volume. Backfill and gap fills use the reported `totalTradedValue` from history
- Corporate actions: `get_corporate_actions(symbol, fromDate, toDate)` gives exDate, actionType (SPLIT, BONUS, DIVIDEND, OTHER) and `adjustmentFactor` (1:1 bonus = 0.5). Demergers are OTHER with factor 1.0, so they stay unadjusted: show a warning, do not fake a factor
- `get_stock_history` returns one row per day and has no series argument. For companies with listed bonds or partly paid shares, some days come back as that other security (series `N1` to `N6`, `P1`, `T0`) with an unrelated price. The same request can answer differently the next time (seen 2026-12-01), so the adapter asks a window up to 4 times while any day is another security, keeps only share series (`EQ`, `BE`, `BZ`, `SM`, `ST`, `SZ`), and leaves days that never show a share row as gaps
- Indices: `get_index_history(indexName, months<=12)` with OHLC, volume, turnover, P/E, P/B, dividend yield. `get_index_snapshot(date, filter)` gives about 151 to 170 indices for a date. India VIX is available through `get_index_history("India VIX")`
- Index history starts around 2024-10-07 (seen 2026-12-01), much later than stock history; older windows answer `No data for index`. A reply can also stop short of the window asked for while `next_end_date` jumps past the rest, so the adapter continues from the oldest row received
- Breadth: `get_market_breadth(date)` (advances, declines, unchanged, A/D ratio, total volume). NSE also has its own `get_market_mood` (VIX, index and stock breadth). Our Mood Index stays our own model, but these feed it
- Gainers, losers, most active per date: `get_top_movers` and `get_top_by_volume`, max 50 each
- Live server: `cm_get_equity_stocks(limit<=500, symbolFilter prefix)` for all equity quotes (LTP, OHLC, 52-week range, 30-day change, timestamp), `cm_get_stock_quote(symbol)`, `cm_get_live_indices(group)`, `cm_get_index_quote(name)`, `cm_get_allstocks_status` (EQUITY 3,145, SME 590). Live index names differ from EOD names ("NIFTY 50" vs "Nifty 50")
## Daily closing file (added 2026-12-04, not part of MCP)
- `nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_<yyyymmdd>_F_0000.csv.zip`: every security for one day, about 200 KB. 404 on holidays and until published. On 2026-12-02 its open, close and volume matched the stored MCP rows for all 2,954 stocks compared
- The daily update reads these first and uses `get_bulk_quote` only when they cannot be had
- When `get_corporate_actions` fails, prices are still saved, except for a stock that moved more than 25% in a day
- Terms: this is a download from the NSE website, whose general Terms of Use bar systematic automated collection. Owner's decision (2026-12-04) to use it for personal local use

## Gaps (not in either server)
- **Instrument list:** no list-all tool. Build it by walking `cm_get_equity_stocks` with one-letter prefixes (and two letters where a prefix returns 500)
- **Company names:** no tool returns them (lookup and search return symbols only). Needs another source, for example NSE's equity list CSV, terms to check
- **Sector or industry:** not available
- **Index constituents:** not available (live movers filter only NIFTY, BANKNIFTY, NIFTYNEXT50). Nifty 100 and 500 members need another source
## Terms (read 2026-11-20 on nseindia.in/nse-mcp and /static/nse-terms-of-use)
- MCP disclaimer: data is for informational use, not commercial use; access grants no right to commercially exploit, train or fine-tune AI models with it; use is also subject to NSE's general Terms of Use
- MCP page also says developers can build apps and dashboards on the data, but not for real-time trading, investment advice or commercial products
- General Terms of Use bar storing content in an electronic retrieval system without NSE's written permission and bar systematic automated data collection on the website. **Open risk:** a local backfill of the whole market is storage plus systematic collection. The MCP page invites app building, so the two texts conflict. Decision: this project is a personal, local tool. Each user fetches and keeps data in their own local file; nothing is shipped or shared
