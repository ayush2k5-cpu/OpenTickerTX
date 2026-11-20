# OpenTickerTX — Spec (Week 1 slice + Week 2 outline)
*Written 2026-11-20 from three grilling rounds with Ayush (Q1 to Q23, all in `research.md`). Nothing is built. Items marked **SETTLE** are unverified facts: a spike ticket confirms them before dependent work starts.*

## Problem Statement

Ayush (and any student who clones the repo) wants a beginner-friendly screener for Indian stocks with the depth of a paid product like Tickertape Pro. Paid tools cost Rs 399 a month, hide useful features behind a login, and send data to someone else's server. Free tools are either cluttered, built for traders who already know the jargon, or do not let you build your own screens. There is no open-source, local, free option with a clean, youth-friendly interface.

## Solution

OpenTickerTX is a local web app. You clone the repo, run one command, and it opens in your browser. On first run it fetches end-of-day NSE price history into a local database file on your machine. After that, one update command (or a daily scheduled job after market close) keeps it current. Delayed quotes (1 to 3 minutes) show during market hours.

Week 1 gives four screens:
- **Market overview** (home): main indices, top gainers and losers, most active stocks, market breadth, and the OpenTickerTX Market Mood Index with its history.
- **Screener**: about 20 price, volume and technical filters, combined with AND, a universe picker, saved screens, and 5 ready-made presets with youth-style names.
- **Stock page**: price chart with ranges, key stats, returns, and technical signals in plain English.
- **Watchlist**: stocks you follow, with delayed price and day change.

The app shows scores and signals only. It never says "buy this" and never gives price targets. Every page carries a footer: "Not investment advice. Not SEBI registered." The look is dark, bold and original: own name, colours, icons and copy. It follows Tickertape's information structure only, with no copied assets, text or code.

The repo is public under MIT and ships no NSE data. Each user fetches their own data, for personal, informational use, per NSE terms.

## User Stories

### Setup and data
1. As a new user, I want to start the app with one command after cloning, so that I do not fight with setup.
2. As a new user, I want the first run to fetch price history on its own, so that the screener works without manual steps.
3. As a new user, I want to see backfill progress (done, remaining, errors), so that I know the app is working and not stuck.
4. As a new user, I want the app to stay usable while the backfill runs, showing what data it has so far, so that I can explore early.
5. As a user, I want the backfill to resume after a crash or a closed laptop, so that I never restart from zero.
6. As a user, I want one update command that fetches everything new since the last run, so that I can refresh in one step.
7. As a user, I want a daily scheduled update after market close, so that data is fresh each morning without me remembering.
8. As a user, I want to see "data as of" on every page, so that I know how fresh the numbers are.
9. As a user, I want a failed refresh to show a clear message and keep yesterday's data, so that one bad day does not break the app.
10. As a user, I want prices adjusted for splits and bonuses, so that charts and returns do not show fake crashes.
11. As a user, I want my data stored in one local file outside the repo, so that I can delete or back it up easily and never commit it by accident.
12. As a contributor, I want the data source behind an adapter, so that a broken or blocked source can be swapped without touching the rest.

### Market overview
13. As a user, I want to see Nifty 50, Nifty Next 50, Nifty Bank, India VIX and a few sector indices with day change, so that I get the market in five seconds.
14. As a user, I want top gainers and top losers of the day, so that I see what moved.
15. As a user, I want the most active stocks by volume and by turnover, so that I see where money is flowing.
16. As a user, I want market breadth (advances, declines, unchanged), so that I know if a move is broad or narrow.
17. As a user, I want a Market Mood Index gauge from 0 to 100 with a zone label, so that I get the market's temperature at a glance.
18. As a user, I want a plain-English line explaining what drove today's mood score, so that I learn what the number means.
19. As a user, I want the mood history as a line chart, so that I see whether fear or greed is building.
20. As a user, I want 52-week highs and lows counts, so that I see how many stocks are breaking out or breaking down.

### Screener
21. As a user, I want to pick a universe (all NSE equities, Nifty 50, Nifty 100, Nifty 500, my watchlist), so that I screen the stocks I care about.
22. As a user, I want filters grouped by price, volume and technical, so that I find the one I need fast.
23. As a beginner, I want each filter to have a one-line plain-English explanation, so that I know what I am filtering on.
24. As a user, I want to add several filters combined with AND, so that I narrow the list.
25. As a user, I want to set a filter with a simple operator and value (above, below, between), so that building a screen feels easy.
26. As a user, I want results in a sortable table with the filtered fields as columns, so that I compare matches quickly.
27. As a user, I want the match count to update as I change filters, so that I see the effect of each filter.
28. As a user, I want 5 presets with fun, youth-style names, so that I get a useful screen in one click.
29. As a user, I want to open a preset and then edit it, so that I learn by tweaking.
30. As a user, I want to save my own screens locally with a name, so that I rerun them tomorrow.
31. As a user, I want to rename and delete saved screens, so that my list stays tidy.
32. As a user, I want to click a result to open its stock page, so that I go from screen to detail in one step.
33. As a user, I want to add a result to my watchlist from the table, so that I track it.

### Stock page
34. As a user, I want to search a stock by symbol or name from any page, so that I find it fast.
35. As a user, I want a price chart with 1D (delayed snapshot), 1W, 1M, 6M, 1Y, 5Y ranges, so that I see the trend at my time frame.
36. As a user, I want a line chart by default and a candle chart option, so that it stays simple but has depth.
37. As a user, I want volume bars under the chart, so that I see interest behind the move.
38. As a user, I want key stats: last price, day change, day range, 52-week range, average volume, volatility, so that I get the basics on one card.
39. As a user, I want returns over 1W, 1M, 3M, 6M, 1Y, so that I see momentum at a glance.
40. As a user, I want technical signals in plain English (for example "trading above its 200-day average"), so that I understand them without jargon.
41. As a user, I want to see recent corporate actions (splits, bonuses, dividends), so that I understand jumps in the chart.
42. As a user, I want a watchlist toggle on the stock page, so that I follow it in one click.
43. As a user, I want a delayed price label with the quote time during market hours, so that I never mistake it for a live price.

### Watchlist
44. As a user, I want to add and remove stocks from my watchlist, so that I track what I care about.
45. As a user, I want the watchlist to show price, day change and 52-week position, so that I review it fast.
46. As a user, I want to reorder or sort the watchlist, so that the important ones sit on top.
47. As a user, I want the watchlist saved locally across restarts, so that I never lose it.

### Trust, tone and safety
48. As a user, I want a standing "Not investment advice. Not SEBI registered." footer, so that the app's limits are always clear.
49. As a young user, I want bold, punchy wording and visuals, so that the app feels made for me and not for a bank.
50. As a user, I want the app to never say "buy" or give price targets, so that I make my own decisions.
51. As a user, I want a short in-app note on NSE data terms (personal, informational, non-commercial), so that I know how I may use the data.
52. As a contributor, I want a README that explains setup, update, scheduling and data terms, so that I can run and contribute without asking.

## Implementation Decisions

### Stack and layout
- Backend: Python 3.12, FastAPI, DuckDB (single local file). Frontend: React, Vite, TypeScript. Licence MIT.
- One Python package with a command-line entry point offering `start` (serve API plus built UI, open the browser, begin backfill in the background when the database is empty) and `update` (incremental refresh, safe to run from a scheduler).
- `start` builds the UI if no built copy exists and Node is installed; otherwise it stops with a clear message. Built UI and data files are git-ignored.
- Data lives in a per-user data folder (configurable, default outside the repo). Config is one small file plus environment overrides; no secrets are needed (NSE MCP has no auth).

### Module 1: MarketSource adapter (deep module, one interface)
- Interface (names indicative): list instruments; fetch end-of-day bars for a date range; fetch index bars; fetch corporate actions; fetch delayed quote snapshot for a set of symbols; fetch index constituents for a named index.
- Implementation 1: NSE MCP client using the Python `mcp` SDK over streamable HTTP to `https://mcp.nseindia.in/bhavcopy/cm/mcp` (end of day, about 5 years) and `https://mcp.nseindia.in/cmmkt/mcp` (snapshot quotes, indices, breadth).
- Implementation 2: in-memory fake fed from fixture files, used by all tests above the adapter.
- The adapter handles source limits: at most 3 months of history per call (it splits longer ranges), polite rate limit (configurable, default about 1 call per second), retries with backoff, and maps source fields to our own record types. Nothing above the adapter knows the source's field names.
- **SETTLE (spike):** the Python SDK call works; the real tool names, inputs and outputs on both servers; whether bulk "whole market for a date" calls exist (decides backfill cost); India VIX availability; index constituent availability; sector or industry field availability; rate limits; bhavcopy and MCP terms text.

### Module 2: Store (DuckDB)
- Tables (shape, not final DDL): `instruments` (symbol, ISIN, name, series, sector nullable, is_index, active), `daily_bars` (symbol, date, open, high, low, close, prev_close, volume, turnover, trades), `corporate_actions` (symbol, ex_date, kind, ratio or amount), `adjustment_factors` (symbol, date, factor), `index_members` (index, symbol, as_of), `metrics_latest` (one row per symbol: every screener field), `market_mood` (date, score, component scores), `quotes_cache` (symbol, price, change, time), `watchlist` (symbol, position, added_at), `saved_screens` (id, name, definition, updated_at), `refresh_runs` (started, finished, kind, status, rows, error).
- Raw bars are stored unadjusted, exactly as fetched. Split and bonus adjustment is a factor table applied on read. Dividends do not adjust prices.
- Schema version number stored in the database; migrations are forward-only scripts run at start.

### Module 3: Refresh job
- One function drives both first-run backfill and daily update: find the last stored date per data kind, fetch the gap, write in one transaction per chunk, record progress in `refresh_runs`, then recompute adjustment factors, `metrics_latest` and `market_mood`.
- Default backfill depth 1 year (enough for 52-week and 200-day figures); configurable up to 5 years. Resumable after interruption.
- Scheduling: README gives the Windows Task Scheduler and cron lines for `update` at about 18:30 IST on trading days. The app does not install schedulers itself.
- Delayed quotes are fetched on demand when a page asks, cached about 60 seconds, only during market hours. No streaming, no live ticks.

### Module 4: Metrics (pure maths)
- Pure functions over adjusted daily bars. Week 1 fields: last close, day change percent, returns (1W, 1M, 3M, 6M, 1Y), 52-week high and low, distance from each, SMA 20/50/200, price vs each SMA, EMA 20, RSI 14, MACD and signal, average volume 20-day, volume spike ratio (today vs 20-day average), 20-day volatility (annualised), ATR 14, turnover, golden-cross and death-cross flags.
- Results written to `metrics_latest` after each refresh, so the screener reads one table.

### Module 5: Screener engine
- A field registry: each field has id, label, group (price, volume, technical in week 1; valuation, growth, profitability arrive in week 2), type, unit, and a one-line plain-English description. The UI renders from this registry.
- A screen definition is plain data: universe, list of conditions (field, operator, value or range), sort field and direction, limit. Operators: greater than, less than, between, is true. Conditions combine with AND only.
- The engine validates the definition against the registry and builds parameterised SQL on `metrics_latest` joined with the universe. Only registry fields are allowed; no raw SQL from the client.
- Five presets ship as screen definitions. Working names (copy may change in the UI ticket): "Rocket Fuel" (strong 3-month momentum, above 50 and 200-day averages), "Breakout Squad" (within 2 percent of 52-week high), "Volume Bomb" (volume over 3 times its 20-day average), "Comeback Kids" (RSI under 35, near 52-week low), "Steady Stackers" (above 200-day average, low volatility, positive 1-year return).
- Saved screens are stored in `saved_screens` with the same definition shape.

### Module 6: Market Mood Index (own model)
- Score 0 to 100, computed daily from five components, each scaled to 0 to 100 against its own trailing 1-year distribution: breadth (advance-decline ratio, 5-day smoothed), new 52-week highs vs lows, India VIX (inverted), momentum (Nifty 50 vs its 125-day average), and market turnover vs its 20-day average. Equal weights in v1. If a component is missing (for example VIX not available), the score uses the rest and the UI says so.
- Zones with own labels (copy decided in the UI ticket), four bands: below 30, 30 to 50, 50 to 70, above 70.
- Stored daily in `market_mood`, so history builds itself and the backfill computes past values.

### Module 7: HTTP API (FastAPI, JSON)
- Health and data freshness; refresh status and trigger.
- Search instruments by symbol or name.
- Stock detail (stats, returns, signals, corporate actions) and bars for a range (adjusted, with volume).
- Screener fields registry, run a screen definition, presets, saved screens (list, create, update, delete).
- Watchlist (list, add, remove, reorder) with delayed quotes.
- Market overview (indices, gainers, losers, most active, breadth, highs and lows counts, mood and mood history).
- Serves the built UI at the root. Binds to `127.0.0.1` by default. No accounts, no login.

### Module 8: UI (React, Vite, TypeScript)
- App shell with global search, dark theme with own palette and type scale, data-as-of badge, disclaimer footer.
- Pages: Market overview (home), Screener, Stock page, Watchlist.
- Chart library: TradingView `lightweight-charts` (open source, Apache 2.0, keep its attribution), line default with candle toggle, volume pane.
- Signal text and filter descriptions come from the API registry, so wording lives in one place and stays inside the "signals, not advice" rule.

## Testing Decisions

**What a good test is here:** it checks external behaviour (what the API returns, what the adapter maps) and never internal structure. A refactor that keeps behaviour must not break a test. Tests use the fake MarketSource and a temporary DuckDB file; no test hits the network by default.

**Proposed seams (confirm with Ayush before tickets):**
1. **HTTP API seam (main).** Seed a temp database through the real refresh job using the fake MarketSource fed by fixture bars, then call the API through FastAPI's test client. This one seam covers store, refresh, adjustment, metrics, screener, mood and watchlist.
2. **MarketSource contract seam.** The NSE MCP adapter is tested against recorded real responses saved as fixtures (recorded in the spike). One live smoke test, marked and skipped by default, calls the real servers on demand.
3. **Maths seam.** Metrics and mood functions are tested directly against small hand-checked series (for example a known RSI series), because a maths error can hide behind plausible API output.

- UI: Vitest only for pure UI logic (filter-builder state, number formatting). No end-to-end browser suite in week 1; a `/check verify` run drives the real app at the end of week 1.
- Tooling: pytest and ruff, matching the dispatcher gate (ruff and pytest with one repair round).
- Prior art: none in this repo yet. The first backend ticket sets the fixture and test-client pattern that later tickets copy.

## Out of Scope (week 1)

- Fundamentals of any kind, the six-pillar scorecard, red flags, forecasts, peer compare (week 2).
- Portfolio, news, ETFs, mutual funds, BSE, F&O, IPOs (queue after week 2, in the order in `research.md`).
- OR conditions in the screener, custom formula fields, alerts and notifications.
- Live ticks, intraday candles, broker linking, accounts, hosting, mobile app.
- Shipping any NSE data in the repo. Using the data for AI training or fine-tuning.
- Anything behind Tickertape's login. Copying Tickertape assets, text or code.

## Further Notes

### Week 2 outline (spec it in its own pass when week 1 works)
1. FundamentalsSource adapter with `yfinance` (`.NS` symbols) behind the same adapter pattern; **SETTLE** data quality for Indian financials on 20 sample stocks before building on it.
2. Store: quarterly and annual statements, ratios, shareholding where available.
3. Screener groups valuation, growth, profitability added to the registry.
4. Six-pillar scorecard (performance, valuation, growth, profitability, entry point, red flags), each 0 to 10, ranked against sector peers, with a plain-English "why" on tap. Piotroski-style red flags.
5. Forecasts: own growth-trend projection of revenue and EPS, labelled "model estimate, not analyst view".
6. Peer compare: side-by-side table of a stock and its sector peers.

### Week 1 definition of done (from Q23)
One command starts the app; first run backfills; about 20 filters and 5 presets work; stock page shows chart and key stats; watchlist works; market overview shows the Mood Index; tests pass; README written.
