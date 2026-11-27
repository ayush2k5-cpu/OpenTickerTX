# OpenTickerTX — Spec (Week 2: fundamentals, scorecard, peer compare)

Decisions come from the week 2 grilling (2026-11-27 and 2026-11-28, three rounds, all answered by the project owner). Deadline 2026-12-05.

## Problem Statement

After week 1 the app answers "what has the price done?" well. It cannot answer "is this business any good, and is it cheap or expensive next to its rivals?". A young investor who opens a stock page sees a chart, returns and technical signals, but nothing about revenue, profit, debt or valuation. The screener can only filter on price, volume and technicals, so "profitable, growing, not too expensive" is not a screen anyone can build. There is no single number or short verdict that tells a beginner where a stock stands, and no way to see a stock beside its peers.

## Solution

The app pulls company fundamentals for the Nifty 500 once a week from a free source (`yfinance`, behind a swappable adapter). Fundamentals are stored locally beside the price data. On top of that data:

- The screener gains three filter groups (valuation, growth, profitability, about 15 filters) and a sortable overall Score.
- Every Nifty 500 stock page shows a scorecard. It has six pillars (performance, valuation, growth, profitability, entry point, red flags), each scored 0 to 10 against sector peers. Each pillar has a plain-English "why" on tap.
- Red flags come from the 9 Piotroski checks and show as "x of 9 healthy" plus the failed checks in plain words.
- A peer compare table shows the stock beside its sector peers.
- Watchlist rows show the overall score.
- Stretch: a model forecast of revenue and EPS, clearly labelled "model estimate, not analyst view".

Separately, the automatic download of the Nifty index member lists becomes a user choice. It is off by default, the app asks once, and the user can turn it on or off at any time. This lets the repository go public without shipping code that fetches against a site's terms by default.

The app still gives signals and scores only. It never says buy or sell and never gives price targets.

## User Stories

### Fundamentals data
1. As a user, I want fundamentals for every Nifty 500 stock stored on my machine, so that pages and screens load without waiting on the internet.
2. As a user, I want to refresh fundamentals with one command, so that new quarterly results show up when I want them.
3. As a user, I want fundamentals to refresh on their own once a week, so that I never have to remember.
4. As a user, I want the daily price update to stay as fast as it is now, so that fundamentals never slow my evening refresh.
5. As a user, I want a failed fundamentals fetch for one stock to keep that stock's old data, so that one bad response never wipes good numbers.
6. As a user, I want the first fundamentals pull to run in the background with progress, so that the app stays usable while it runs.
7. As a user, I want the first fundamentals pull to resume where it stopped if I close the app, so that I never start the 500 stocks again from zero.
8. As a user, I want each stock's fundamentals to show the date they were fetched and the latest period they cover, so that I know how fresh they are.
9. As a user, I want stocks outside the Nifty 500 to say "No fundamentals for this stock" instead of showing blanks or zeros, so that I am not misled.
10. As a user, I want missing single fields (for example a bank with no operating margin) to show as "not available", so that a gap never looks like a real zero.
11. As a developer, I want fundamentals to come through one adapter interface, so that I can swap `yfinance` for another source later without touching the rest of the app.
12. As a developer, I want tests to run on a fake fundamentals source with fixtures, so that tests never hit the network.

### Screener
13. As a user, I want valuation filters (P/E, P/B, EV/EBITDA, dividend yield, market cap), so that I can find stocks that are cheap or expensive.
14. As a user, I want growth filters (revenue growth over 1 year and 3 years, EPS growth over 1 year and 3 years, net profit growth over 1 year), so that I can find growing companies.
15. As a user, I want profitability filters (ROE, ROCE, net margin, operating margin, debt to equity), so that I can find strong businesses.
16. As a user, I want a filter on the overall Score, so that I can screen for high-scoring stocks only.
17. As a user, I want each new filter to have a one-line plain-English description, so that I learn what P/E or ROE means without leaving the app.
18. As a user, I want to mix price filters and fundamentals filters in one screen, so that I can build "profitable and near its 52-week low".
19. As a user, I want stocks without fundamentals to drop out of any screen that uses a fundamentals filter, and to stay in screens that use price filters only, so that results stay honest.
20. As a user, I want a sortable Score column in screener results, so that I can rank matches by quality.
21. As a user, I want to save screens that use the new filters, so that they work like my existing saved screens.
22. As a user, I want a few new presets that use fundamentals, so that I can start from a good example.

### Scorecard
23. As a user, I want six pillar scores from 0 to 10 on each Nifty 500 stock page, so that I see strengths and weaknesses at a glance.
24. As a user, I want each pillar ranked against peers in the same industry, so that a bank is compared with banks, not with IT companies.
25. As a user, I want to tap a pillar and read a short plain-English "why", so that I understand the score without knowing finance jargon.
26. As a user, I want the "why" to name the real numbers behind it (for example "P/E 18 vs industry median 26"), so that I can check the reasoning.
27. As a user, I want an overall score, so that I have one number to sort and compare by.
28. As a user, I want the scorecard to say which industry group it compared against and how many peers it used, so that I can judge how meaningful the rank is.
29. As a user, I want a pillar with too little data to say "not enough data" instead of a made-up score, so that I am not misled.
30. As a user, I want the scorecard wording to stay signals only, never "buy" or "sell", so that the app never pretends to be advice.
31. As a user, I want the standing "not investment advice, not SEBI registered" note near the scorecard, so that the limits are clear.

### Red flags
32. As a user, I want to see "x of 9 healthy" from the Piotroski checks, so that I get a quick health read.
33. As a user, I want each failed check in plain words (for example "Debt went up this year"), so that I know what to look into.
34. As a user, I want checks that lack data to be counted as "not checked", not as failed, so that missing data does not look like a warning.

### Peer compare
35. As a user, I want a peer table on the stock page with the stock and its closest industry peers, so that I can compare them side by side.
36. As a user, I want the peer table to show price, market cap, P/E, revenue growth, ROE, debt to equity and overall score, so that the main differences are visible.
37. As a user, I want the current stock highlighted in the peer table, so that I can find it fast.
38. As a user, I want to sort the peer table by any column, so that I can see who leads on each measure.
39. As a user, I want to open any peer's stock page from the table, so that I can dig in.

### Watchlist
40. As a user, I want my watchlist rows to show the overall score, so that I can spot weak holdings.

### Forecasts (stretch)
41. As a user, I want a projected revenue and EPS trend for the next two years, so that I see where the past trend points.
42. As a user, I want the forecast clearly labelled "model estimate, not analyst view", so that I never confuse it with expert opinion.
43. As a user, I want no forecast shown when the history is too short or too erratic, so that I never see a meaningless line.

### Nifty index list switch
44. As a user, I want the app to ask me once whether to fetch the Nifty index member lists automatically, so that I choose knowingly.
45. As a user, I want the prompt to tell me in one or two sentences that the Nifty Indices site terms bar automated fetching, with a link to the terms, so that I know the risk.
46. As a user, I want "Turn on" and "Not now" buttons on that prompt, so that the choice takes one click.
47. As a user, I want to change the choice later in settings or with a command flag, so that I am never locked in.
48. As a user, I want the app to use the three CSV files if I drop them into my data folder by hand, so that I can have index universes without automated fetching.
49. As a user with the switch off and no files, I want the screener to offer "All stocks" and "Watchlist" only, with a short note on how to get index universes, so that I know why Nifty 50 is missing.
50. As a user, I want fundamentals coverage to keep working when the switch is off, so that my fundamentals do not disappear. (Coverage uses the last stored Nifty 500 list; with no list ever stored, fundamentals say so.)

### Docs
51. As a person cloning the repo, I want the README to explain fundamentals, the weekly refresh and the Nifty switch, so that I can set it up alone.
52. As a person cloning the repo, I want the data sources document to cover `yfinance`, what it gives and its terms, so that I know where every number comes from.

## Implementation Decisions

### Step 0: spike (gate)
- Before any other fundamentals work, a spike pulls `yfinance` (`.NS` symbols) for 20 Nifty stocks. The mix covers banks, IT, PSUs, small caps and one conglomerate. It records which fields exist, how many years and quarters come back, gaps, sector labels and the time per stock.
- Output: a findings section in the project research notes, a go or no-go, the final field list for the store, and the measured time for 500 stocks. The spike also adds the `yfinance` dependency and the adapter skeleton.
- Due 2026-11-29. A no-go stops week 2 and reopens the grilling.
- The field lists in this spec are targets. The spike may drop fields `yfinance` does not carry reliably (ROCE and EV/EBITDA are the likely ones). Dropped fields are removed from the filter list and the scorecard inputs; they are not faked.

### Fundamentals adapter
- New protocol `FundamentalsSource`, beside `MarketSource`, with the same rule: nothing above it knows a source's field names.
- Records (frozen dataclasses): a statement period (symbol, period end, period type annual or quarterly, revenue, operating income, net income, EPS, total assets, total debt, current assets, current liabilities, shareholder equity, operating cash flow, shares outstanding, gross profit) and a snapshot (symbol, fetched at, market cap, trailing P/E, P/B, EV/EBITDA, dividend yield, source sector and industry).
- Methods: fetch statements for one symbol; fetch the snapshot for one symbol.
- Implementations: the `yfinance` adapter and a fake that reads JSON fixtures, matching the existing fake market source.

### Store
- New migrations append to the existing migration list.
- `fundamental_periods`: one row per symbol, period end and period type. The primary key is the three of them, so a re-fetch replaces the row.
- `fundamentals_latest`: one row per symbol with every screener-facing fundamentals field computed (valuation from the snapshot; growth, margins, ROE, ROCE, debt to equity from the periods), plus `fetched_at` and `latest_period`.
- `scores_latest`: one row per symbol with the six pillar scores, the overall score, the Piotroski count, checks done, peer group name, peer count and the per-pillar inputs the "why" needs.
- `app_settings`: key and value. It holds the Nifty fetch choice (`unset`, `on`, `off`). The app writes it; the user-edited config file stays read-only to the app.
- `refresh_runs` records fundamentals runs too, with their own kind, so status and resume work as they do for prices.

### Refresh
- `update --fundamentals` runs the fundamentals refresh only. Plain `update` stays prices only.
- Coverage is the latest stored Nifty 500 member list.
- Per-symbol commits: a failure keeps that symbol's old rows and is logged. A rerun skips symbols fetched in the last 6 days, so a stopped run resumes.
- The same worker pool and pacing pattern as the price backfill. The spike sets the pace.
- After the fetch, the refresh recomputes `fundamentals_latest`, then `scores_latest` for every covered symbol. Scores also recompute after each daily price update, because performance and entry point use prices.
- The weekly scheduled job is documented in the README next to the existing daily job (the user registers it, same as now).
- First run: when fundamentals are empty and a Nifty 500 list exists, `start` runs the fundamentals pull in the background, the way it does the price backfill.

### Scorecard maths
- Peer group: the NSE Industry label stored in `instruments.sector`. When that group has fewer than 5 covered stocks, the group falls back to the `yfinance` sector label. When that group is also under 5, the pillar is ranked against all covered stocks and the "why" says so.
- Each pillar takes a few inputs. Each input becomes a percentile rank inside the peer group, flipped where lower is better (P/E, P/B, debt to equity). The pillar is the mean of its input ranks, scaled to 0 to 10 and rounded to one decimal. A pillar needs at least half its inputs, else "not enough data".
- Pillar inputs (final list set by the maths ticket after the spike):
  - Performance: 1-year and 3-month return.
  - Valuation: P/E, P/B, EV/EBITDA (lower is better); dividend yield.
  - Growth: 3-year revenue CAGR, 3-year EPS CAGR, 1-year net profit growth.
  - Profitability: ROE, ROCE, net margin.
  - Entry point: RSI 14 nearest the middle band, distance from the 52-week high, price vs 200-day average. This pillar uses its own rules, not peer ranks, and the maths ticket writes them down.
  - Red flags: the Piotroski count mapped to 0 to 10 (healthy checks / checks done × 10). Needs at least 6 checks done.
- Overall score: the mean of the available pillars. It needs at least 4 pillars, else no overall score.
- Piotroski checks (annual data, latest year vs the year before): positive net income; positive operating cash flow; ROA up; operating cash flow above net income; debt to assets ratio down (total debt, since long-term debt is missing for many companies); current ratio up; no new shares issued; gross margin up; asset turnover up.
- The maths is written as a short note with worked examples before the build. The build is checked against that note.

### "Why" text
- Built from templates, never free text from a model. Each pillar has a template that fills in the stock's value, the peer median and the rank, for example "P/E 18, industry median 26: cheaper than 7 of 10 peers".
- The templates live in the frontend beside the format helpers, so the wording changes without a backend change. The API sends the numbers, the frontend writes the sentence.
- Wording follows the existing tone rules: aggressive youth tone allowed, signals only, no buy or sell, no targets.

### API
- `GET /stocks/{symbol}` gains `fundamentals` (fields plus `fetched_at`, `latest_period`, or null), `scorecard` (pillars with score and inputs, overall, peer group, peer count, or null) and `red_flags` (count, checks done, list of checks with pass, fail or not checked).
- New `GET /stocks/{symbol}/peers`: the stock plus up to 10 peers from the same peer group, the ones closest in market cap, each with the peer table columns.
- `GET /screener/fields` returns the new fields with groups `valuation`, `growth`, `profitability` and the `score` field. The screener engine joins `fundamentals_latest` and `scores_latest` with a left join, so price-only screens keep every stock and fundamentals filters drop stocks with no value.
- Watchlist rows gain `score`.
- New `GET /settings` and `PUT /settings` for the Nifty fetch choice. Unknown keys are rejected.
- Field registry entries keep the existing shape: id, label, group, type, unit, one-line description.

### Nifty fetch switch
- The universes loader checks `app_settings` first. `on`: fetch as today. `unset` or `off`: no network call; read the three CSV files from the data folder if present (same parser), else leave the members as they are.
- `unset` makes the frontend show the one-time prompt on the Market page. "Turn on" sets `on` and triggers a universes load; "Not now" sets `off`.
- CLI flag `--fetch-universes on|off` sets the value and exits.
- Settings view: one toggle with the same short terms note and link.
- The data sources document is updated: default off, user choice, manual file option.

### Forecasts (stretch)
- A least-squares line through the log of the last 4 or 5 annual revenue and EPS values, projected 2 years. No forecast when fewer than 4 years exist, any value is zero or negative (EPS), or the fit is poor (the maths note sets the bar).
- Shown on the stock page with the label "Model estimate, not analyst view".

### Order
- Six pieces: spike and scorecard maths note; fundamentals refresh and filters; scorecard and red flags (with the "why" copy); peer compare; Nifty fetch switch; forecasts last (first to cut). The Nifty switch runs in parallel with the spike.
- New UI follows the round 2 look (colour blocks, hairline rows, no white cards, existing shared classes).

## Testing Decisions

- A good test drives the app from outside: seed the store, run the refresh with the fake sources, then call the HTTP API or the CLI and check the response. Tests never assert on internal function calls, private helpers or SQL text. A refactor that keeps behaviour must keep tests green.
- Main seam: the HTTP API through FastAPI's test client, with the fake market source and the new fake fundamentals source. This covers the store, refresh, scorecard maths, red flags, peers, screener and settings.
- Scorecard maths gets small hand-checkable fixtures: a peer group of 5 to 6 stocks with round numbers, so the expected ranks and scores can be worked out on paper and match the maths note's worked examples.
- Edge cases that need tests: a stock outside the Nifty 500; a bank with missing margins; a peer group under 5; a pillar under half its inputs; fewer than 6 Piotroski checks; a failed fetch for one symbol keeping old rows; a resumed run skipping fresh symbols; a price-only screen keeping stocks with no fundamentals; a fundamentals filter dropping them; the switch `unset`, `on`, `off`; a CSV dropped by hand being read.
- CLI: `update --fundamentals` and `--fetch-universes`, tested the way the existing refresh and CLI tests do.
- Frontend: Vitest on the "why" templates (numbers in, sentence out, no buy or sell words) and on any new format helpers. No component snapshots.
- The `yfinance` adapter itself gets one test against made-up fixtures (same pattern as the NSE fixtures), never live calls.
- Prior art: the shared test fixtures and seeder, the fake market source tests, the screener tests, the stock route tests, the universes tests, the refresh tests.
- The existing dispatcher gate stays: ruff check, ruff format check, pytest, npm ci, typecheck, Vitest, build.

## Out of Scope

- Fundamentals for stocks outside the Nifty 500.
- Shareholding, promoter pledge, analyst estimates, price targets, news.
- Backtesting a saved screen and a plain-English screener (queued right after week 2, backtest first).
- Portfolio, ETFs, mutual funds, BSE, F&O, IPOs (queue after week 2, unchanged order).
- Scraping NSE or BSE filings, or any other fundamentals source besides `yfinance`.
- Any model-written text in the app.
- Asking NSE Indices for written consent.
- Making the repository public (happens after week 2 is done and the switch is in).

## Further Notes

- `yfinance` is an unofficial wrapper around Yahoo Finance pages. Its terms and stability are weaker than NSE's. The data sources document should say so plainly: personal, local use; nothing redistributed; data can break without warning. The adapter seam is the escape hatch.
- Week 2 definition of done: Nifty 500 fundamentals stored and refreshed weekly; about 15 new filters in three groups; scorecard with six pillars and "why" on the stock page; Score in the screener and on the watchlist; Piotroski red flags; peer compare; the Nifty fetch switch; tests pass; README and the data sources document cover `yfinance` and its terms. Forecasts are not required.
- Deadline 2026-12-05. Spike result 2026-11-29.
