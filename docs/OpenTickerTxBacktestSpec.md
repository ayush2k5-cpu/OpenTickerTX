# OpenTickerTX: Spec for backtesting a screen

Decisions come from the backtest grilling (2026-11-30, four rounds, all answered by the project owner). Deadline 2026-12-12.

## Problem Statement

The screener shows which stocks match a rule today. It never says whether the rule has been any good. A preset such as "Rocket Fuel" sounds exciting, but a beginner has no way to see how buying its matches would have gone, how far the value would have fallen on the way, or whether picking with no rule at all would have done better.

The data on a user's machine usually covers one year, which is too short to judge most rules.

## Solution

A "Backtest" button on the Screener page replays the current filters over the stored price history. Once a month the app finds the stocks that matched at that time, pretends to buy them in equal amounts, and holds them until the next month. The result shows how the value moved, beside Nifty 50 and beside the average testable stock, with four plain numbers: total gain, worst fall, months that beat the average stock, and the usual number of stocks held.

A user who wants a longer test downloads up to five years of price history, from a button in the app or with one command.

No real money moves. The app states what the test leaves out, next to every result. It still gives signals only and never says buy or sell.

## User Stories

### Older history
1. As a user, I want to download up to five years of price history, so that a backtest covers enough time to mean something.
2. As a user, I want to start that download from a button in the app, so that I do not need a terminal.
3. As a user, I want to start it with one command, so that I can run it while the app is closed.
4. As a user, I want to be told the rough time and disk space before it starts, so that I can choose a good moment.
5. As a user, I want to see progress while it runs, so that I know it is working.
6. As a user, I want an interrupted download to resume where it stopped, so that I never begin again from zero.
7. As a user, I want my watchlist, saved screens, settings and fundamentals untouched, so that getting more history costs me nothing.
8. As a user, I want a failure for one stock to keep that stock's existing data, so that one bad response never damages it.
9. As a user, I want older prices adjusted for splits and bonuses, so that a split never looks like a crash.
10. As a user, I want the daily update to keep working as before afterwards, so that nothing else changes.
11. As a user, I want the app to stay usable during the download, so that I can keep browsing.

### Running a backtest
12. As a user, I want a Backtest button on the Screener page, so that I can test the filters in front of me.
13. As a user, I want it to work for presets, saved screens and filters I have not saved, so that I can try ideas freely.
14. As a user, I want the test to use only what was known at each past date, so that the result is not flattered by hindsight.
15. As a user, I want the stocks bought on the trading day after the signal, so that the test does not assume an impossible trade.
16. As a user, I want trading costs taken off, so that a rule that swaps a lot is not flattered.
17. As a user, I want thinly traded stocks skipped, so that the test does not rely on stocks I could not really trade.
18. As a user, I want a month with no matches held as cash, so that the result reflects the rule honestly.
19. As a user, I want a filter that cannot be tested named in a clear message, so that I know what to remove.
20. As a user, I want a clear message when the history is too short, with a way to get more, so that I know what to do next.
21. As a user, I want the result within half a minute on five years of data, so that testing feels usable.

### Reading the result
22. As a user, I want a chart of the value over time, so that I can see the good and bad stretches.
23. As a user, I want a Nifty 50 line, so that I can compare with the number everyone quotes.
24. As a user, I want an average stock line, so that I can see whether the rule beat picking with no rule.
25. As a user, I want the total gain for all three lines, so that I can compare at a glance.
26. As a user, I want the worst fall along the way, so that I understand the risk.
27. As a user, I want to see in how many months the rule beat the average stock, so that I can tell a steady rule from one lucky month.
28. As a user, I want the usual number of stocks held, so that I know whether the rule rests on very few stocks.
29. As a user, I want the dates the test covers shown, so that I know how much history stands behind it.
30. As a user, I want a visible warning that missing delisted and dropped companies make results look better than reality, so that I do not over-trust them.
31. As a user, I want the result to say that dividends, tax on profits and demergers are not handled, so that I know the limits.
32. As a user, I want the "not investment advice, not SEBI registered" note beside the result, so that the limits are clear.

## Implementation Decisions

### Order
- A short maths note with worked examples is written before the engine. The engine is checked against it.

### Older history download
- Command: `opentickertx update --history N`, with N from 1 to 5. It extends stored history backwards; it does not fetch new days.
- The same job is started from the app. A new write endpoint starts it in the background and the existing refresh status reports its progress. It is refused while another price refresh runs, and a daily update is refused while it runs.
- The job is a new refresh kind, recorded like the others.
- Each stock commits on its own: older bars and a re-fetched set of corporate actions for the whole stored window are written in one transaction, and the adjustment factors are rebuilt.
- The store records how far back each instrument has been checked, so a stock listed later than the target date is not fetched again and a stopped run resumes. This needs one appended migration.
- Index history (Nifty 50 and the other stored indices) is extended too.
- Metrics, mood and scores are recomputed at the end, as after any refresh.
- The existing source limit applies: nothing before 2021-11-22.

### Which screens can be tested
- Universes: All stocks, Nifty 50, Nifty 100, Nifty 500. The watchlist universe is refused, because its stocks were chosen knowing how they performed.
- Filters: the price, volume and technical groups. A condition from any other group is refused with a message naming the filters.
- A screen with no conditions is refused.
- The screen's sort order and result limit are ignored.

### Backtest rules
- The trading calendar is the stored Nifty 50 history.
- Signal date: the last trading day of each month. Trade date: the next trading day. All trades happen at the close.
- At the signal date, every indicator is computed only from bars up to that date, adjusted only for splits and bonuses with an ex-date on or before it. The values match what the screener would have shown had that date been the latest.
- The first signal date is the first month end at which the stored history is long enough for every filter used. Fewer than 6 complete holding months is refused as "not enough history".
- The last holding period runs to the latest stored date. A part month counts in the total gain and worst fall, not in the months count.
- Testable stock on a signal date: in the universe, has a bar that day, has an average daily traded value of at least Rs 1 crore over its last 20 bars, and has a bar on the trade date. Stocks no longer listed that have stored bars are included. Index universes use the latest stored member list.
- Matches are all testable stocks that satisfy every condition. A condition whose value cannot be computed is not satisfied.
- Holdings are equal amounts in every match, reset to equal at each trade date. No matches means cash, earning nothing.
- A held stock with no bar on a day keeps its last close.
- Cost: 0.25% of the value of every buy and every sell, charged on the amount actually traded to reach the new weights. Nothing is charged for a final sale at the end.
- Average stock line: all testable stocks, same dates, same weighting, same costs. Nifty 50 line: the index close from the first trade date, no costs.
- All three lines start at 100 on the first trade date, before costs, and are valued daily.
- Dividends are not counted in any line.

### Result numbers
- Total gain: end value minus 100, as a percent, for each line.
- Worst fall: the largest drop from an earlier daily high, as a percent, for each line.
- Months beating the average stock: complete holding months in which the screen's return was higher, shown as "x of y".
- Usual number of stocks held: the median across holding months.

### API
- A new endpoint takes the same screen definition the screener takes and returns the covered dates, the three daily series, the numbers above, and the count of stocks held in each month.
- Refusals are validation errors with a plain-English reason and, for unsupported filters, the field ids.
- Nothing is stored. No result tables.
- The whole run reads one consistent snapshot, so a refresh committing at the same time cannot mix data.

### Screen
- The Screener page gains a Backtest button and a result panel below the filters. Changing a filter or universe clears an old result.
- The chart uses the chart library already in the app.
- The warnings sit with the numbers and cannot be dismissed: survivorship, no dividends, no tax on profits, demergers unadjusted, past results do not promise future results, not investment advice.
- The history download control (button, time and size note, progress) appears in Settings, and in the backtest panel when stored history is shorter than five years.

### Speed
- Target: under 30 seconds for All stocks over five years on a mid-range laptop. No new dependencies.

## Testing Decisions

- A good test drives the app from outside: seed the store, then call the HTTP API or the CLI and check the response. No assertions on private helpers or SQL text.
- No new test seams. Both are existing: the HTTP API through FastAPI's test client, and the CLI, each with the fake market source.
- Backtest maths uses small made-up series with round numbers, matching the worked examples in the maths note, so expected values can be checked on paper.
- Cases to cover: a look-ahead trap (a later price move or split must not change an earlier pick); parity with the screener on the latest date; a split inside a holding month; a month with no matches; a stock that stops trading while held; the traded value floor; costs on a changed and an unchanged holding set; each refusal; the part month at the end.
- History download cases: extends backwards; resumes after a stop; skips a stock already checked; keeps old rows on a failure; keeps watchlist and saved screens; refused while another refresh runs.
- Frontend: Vitest on new format and message helpers. No component snapshots.
- The existing gate stays: ruff check, ruff format check, pytest, typecheck, Vitest, build.

## Out of Scope

- Backtesting valuation, growth, profitability or score filters.
- Choosing start and end dates.
- Choosing how often to swap, how many stocks to hold, or the cost rate.
- Saving or exporting results.
- Dividends, tax, demerger adjustment, delisted company data.
- The plain-English screener.

## Further Notes

- Results will look better than reality. Companies delisted before the data was first stored are missing, and index universes use today's members.
- Measured on 2026-12-01 on one machine: a download from one year to five took about 35 minutes and grew the data file from 45 MB to 120 MB.
- Found on real data: NSE index history starts 2024-10-07. Decision of the project owner (2026-12-01): the history download takes older Nifty 50 days from yfinance, and ETFs are left out of backtests when they can be identified reliably (rule in `BacktestMaths.md`). The history tool also returns another security of the same company on some days; the app asks again and leaves empty any day that never shows the share price.
- The download makes many more calls than a daily update. The existing early stop on a high failure rate applies.
- Data stays on the user's machine, under the terms already described in the data sources document.
