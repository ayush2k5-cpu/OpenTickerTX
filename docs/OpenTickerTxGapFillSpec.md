# OpenTickerTX: Spec for filling share price gaps

Decisions come from the project owner (2026-12-01).

## Problem

On some days NSE's price history answers only with a company's bond. The app drops that row, so the share has no price for the day. Charts, metrics and backtests then see one big jump across the gap, and a screen cannot pick the stock during it. Asking NSE again does not help.

## Solution

After a price refresh, the app takes the missing days from yfinance, turns the prices back into raw prices, checks them against NSE, and stores them marked `source = 'yahoo'`.

## Measured on 2026-12-01

Clean five-year copy, one Yahoo request for each stock with missing days.

| Item | Count |
|---|---|
| Missing days, stocks | 23,437 days in 469 stocks |
| Yahoo has a traded row | 7,233 days |
| Of those, pass the match check below | 7,220 days |
| Yahoo row with volume 0 (stays a gap) | 15,934 days |
| No Yahoo row | 270 days |
| Time for 469 requests, one at a time | 136 seconds, no rate limit |

Undoing Yahoo's split correction gave NSE's values on days before a split or bonus: price is divided by the factor, volume is multiplied by it (volume matched in 51 of 51 stocks compared).

## Rules

### Missing day
- A date with a stored Nifty 50 close, no stored bar for the stock, between the stock's first and last stored bars.
- All instruments that are not indexes, including funds and stocks no longer listed.

### Request
- One request per stock, from 20 calendar days before its first missing day to 20 after its last.
- Only days not covered by an earlier successful fill count as missing.

### Conversion
- `factor` for day d is the product of stored split and bonus factors with an ex-date after d.
- Open, high, low and close: Yahoo value divided by `factor`, rounded to 2 decimals.
- Volume: Yahoo volume times `factor`, rounded to a whole number.
- Turnover: close times volume. Previous close: close of the stored bar before, counting days filled in the same run, times the factors with an ex-date after that bar and up to day d. Trades: empty.
- A row is skipped when a price is not a positive number, high is below low, or volume is 0.

### Match check
- A compare day has both a bar from NSE and a usable Yahoo row.
- A compare day matches when the converted close is within 0.5% of NSE.
- A stretch is a run of missing days with no stored bar between them. It is filled only when the 5 nearest compare days before it and the 5 nearest after it all match. Fewer than 5 on a side is enough, as long as there is at least one compare day in total.
- A refused stretch is logged with the symbol, its dates and an example day. Other stretches of the same stock are still filled.
- A stretch with no usable Yahoo row is neither filled nor refused.

### Progress
- A new table keeps, for each stock, the first and last day already covered. Both ends are needed: a history download adds older days later.
- A stock is marked covered (its first to its last stored bar) only after an answer with at least one compare day and no refused stretch. Anything else is asked again on the next update.

### When it runs
- After the ETF check, in the same background job, for the daily update, the first download and the history download. It is skipped when the price refresh stopped early.
- Requests run one at a time, in a new random order on each run, so symbols Yahoo cannot answer do not block the same later stocks.
- A rate limit stops the fill at once. 20 failed requests in a row also stop it. The next update continues. An empty answer is one where Yahoo itself says it has no data; any other error body is a failed request.
- A failed fill never changes the result of the price refresh.
- When any day was filled, metrics, mood and scores are computed again.
- The refresh banner and Settings show "Filling missing price days" with progress, as the ETF check does.

### Storage
- One migration: `daily_bars.source` (`nse` by default) and the progress table.
- A stored bar is never replaced.
- Nifty 50 days taken from yfinance are marked `yahoo` too. The migration marks the stored `Nifty 50` bars dated before 2024-10-07, where NSE's index history starts.
- Nothing on screen shows the source.

## Acceptance
- Every missing day that has a traded Yahoo row and passes the match check is filled. The days left are counted by reason.
- Tests: bond-only days filled; a split inside a gap; a refused stretch; a zero-volume row; a rate limit; a second run asks nothing; a history download makes older days eligible.
- On a copy of the clean five-year file, the large-jump check shows no new jumps.
- `DataSources.md` and `BacktestMaths.md` are updated.

## Out of scope
- Any other source for days Yahoo lacks.
- Showing the source on screen.
- Changing how the daily update treats a stock whose history answer holds no share row.
