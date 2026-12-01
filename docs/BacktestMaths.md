# Backtest maths

The exact rules behind the Backtest button. The engine and its tests follow this note. Where this note is more detailed than `OpenTickerTxBacktestSpec.md`, this note decides.

## 1. Dates

- **Calendar**: the dates of the stored `Nifty 50` bars that have a close, oldest first. The last one is the **end date**. Days older than NSE's index history come from yfinance (see `DataSources.md`).
- **Signal date S**: the last calendar date of a calendar month, only when the calendar also has a date in a later month. The month that holds the end date therefore never has a signal date.
- **Trade date T**: the next calendar date after S.
- **Holding period**: from the close of one trade date to the close of the next trade date. It is **complete** when both trade dates exist.
- **Part period**: from the last trade date to the end date. It counts in the daily values, total gain and worst fall. It does not count in "months beating the average" or "usual number of stocks held". When the last trade date is the end date, the part period has no length and is still listed.

After each price refresh, missing share bars on this calendar can be filled from Yahoo when
nearby NSE closes match after reversing Yahoo's split and bonus adjustments. The backtest uses
these bars alongside the original bars and applies the same adjustment factors on read.
`daily_bars.source` records `yahoo` for filled share bars and the older Nifty 50 bars, and `nse`
for NSE bars. Days without a usable, matched bar stay missing. See `DataSources.md`.

## 2. First signal date

The first signal date is the first S where the calendar is long enough for **every** filter in the screen, and for the 20 bars that the traded value floor needs. With several filters, the strictest one decides.

| Filter ids | Calendar needed up to S |
|---|---|
| `last_close`, `day_change_pct`, `turnover` | 20 dates (the floor) |
| `avg_volume_20d`, `volume_spike_ratio` | 20 dates |
| `price_vs_sma_20_pct` | 20 dates |
| `rsi_14`, `atr_14` | 20 dates (they need 15) |
| `volatility_20d` | 21 dates |
| `macd` | 34 dates |
| `price_vs_sma_50_pct` | 50 dates |
| `price_vs_sma_200_pct` | 200 dates |
| `golden_cross`, `death_cross` | 210 dates |
| `return_1w`, `return_1m`, `return_3m`, `return_6m`, `return_1y` | 20 dates, and the period below is covered |
| `dist_high_52w_pct`, `dist_low_52w_pct` | 20 dates, and one year is covered |

A period is covered when the first calendar date is on or before `start + slack`, where `start` is S minus the period (7 days, or 1, 3, 6 or 12 calendar months), `slack = max(1, min(5, (S - start).days // 50))` days. This is the rule the daily metrics already use.

A screen needs at least **6 complete holding periods** counted from the first signal date. With fewer, the test is refused as short history.

A single stock with too little history of its own simply has no value for that filter, and so does not match.

## 3. What is known on a signal date

For signal date S, a stock's bars are its stored bars with date up to S that have a close.

Adjustment **as of S**: for a bar on date b, the factor is the product of the split and bonus factors with `b < ex_date <= S`. Prices (open, high, low, close, previous close) are multiplied by the factor, and volume is divided by it, the same way the app adjusts bars today. A split or bonus with an ex-date after S changes nothing.

- Ratio filters (returns, distances, price against an average, RSI, volatility, volume against average) are the same under any adjustment basis.
- Absolute filters (`last_close`, `avg_volume_20d`, `macd`, `atr_14`) are not. They must use the as-of-S basis, so `last_close` is the price a person saw that day.

**Indicator values** come from the existing metric functions, so each indicator has one definition. They must equal what the screener shows when S is the latest stored date, within a relative difference of 0.000001. The engine may compute only the filters in use, and may pass only the last 400 or more bars of each stock.

That equality assumes no stored split or bonus has an ex-date after the latest bar.

## 4. Testable stocks

A stock is testable on S when all of these hold:

1. It is in the universe. "All stocks" means every stored instrument that is not an index, **including ones no longer listed**. An index universe means its latest stored member list. **ETFs and other funds are left out** (see section 4a). This applies to the average stock line too.
2. It has a bar with a close on S.
3. It has at least 20 bars up to S, and the mean traded value of the last 20 is at least 10,000,000 rupees (Rs 1 crore). Traded value is the stored turnover. When a bar has no stored turnover, use raw close times raw volume. When that is also missing, use 0.
4. It has a bar with a close on the trade date T.

**Matches** are the testable stocks that satisfy every condition. The operators are the screener's: greater than and less than are strict, between includes both ends. A value that cannot be computed satisfies nothing. The screen's sort and limit are ignored.

The **average stock line** treats every testable stock as a match.

### 4a. Which symbols are funds

NSE's data does not say. After a price refresh the app asks yfinance once about each symbol it has not checked. A symbol is a fund when Yahoo gives it **no sector** and its name contains `ETF`, `BeES`, `Exchange Traded`, `Mutual Fund` or an `AMC -` prefix. A symbol Yahoo types as `ETF`, `MUTUALFUND` or `INDEX` is also a fund: Yahoo sometimes names a listed fund after the index it tracks (NV20 came back as "NIFTY50 VALUE 20", type `INDEX`). A symbol Yahoo cannot name stays unchecked, is tested like a share, and is asked about again. The result reports how many are unchecked in `etf_unchecked`.

## 5. Money

Cost rate c = 0.0025. Both the screen line and the average line follow these formulas.

- **Price of a holding on day d**: the stock's last close on or before d.
- **Value of a holding on day d**: `value at T × price(d) / price(T) / F`, where F is the product of split and bonus factors with ex-date after T and on or before the date of the price used.
- **Portfolio value on d**: the sum of holding values, plus cash. Cash earns nothing.

At each trade date T:

1. `V_pre` = portfolio value at T with the old holdings. At the first trade date it is 100.
2. Target weight = 1 / number of matches for each match, 0 for every other stock.
3. `traded` = sum over all stocks of `|target weight × V_pre - current value|`. Cash is not a stock.
4. `cost = c × traded`.
5. `V_post = V_pre - cost`.
6. New holding value = `target weight × V_post`. With no matches, everything is cash: `V_post`.

A held stock with no bar on a day, including a trade date, is valued at its last close, and is sold at that value. It cannot be a match then, because it is not testable. This flatters a stock that stops trading for good.

Nothing is charged for a final sale at the end date.

**Daily series**, one value per calendar date from the first trade date to the end date:

- On the first trade date: 100 (before costs).
- On every later trade date: `V_post`.
- On other dates: the portfolio value.
- Nifty 50 line: `100 × close(d) / close(first trade date)`. No costs.

Dividends are not counted in any line.

## 6. Result numbers

- **Total gain** (each line): `last value - 100`, in percent.
- **Worst fall** (each line): the largest `(peak - value) / peak × 100` over the series, where peak is the highest value on or before that date. It is a positive number, 0 when the line never fell.
- **Period return**: `V_pre(next trade date) / V_pre(this trade date) - 1`. It includes the cost paid at the start of the period.
- **Months beating the average**: the number of complete periods where the screen's period return is strictly higher than the average line's, out of the number of complete periods.
- **Usual number of stocks held**: the median number of matches over complete periods. With an even count it is the mean of the two middle values.

## 7. API

`POST /api/backtest`, body: the screen definition that the screener takes.

```json
{
  "start": "2025-02-03",
  "end": "2025-08-28",
  "dates": ["2025-02-03", "..."],
  "etf_unchecked": 0,
  "series": {"screen": [100.0], "average": [100.0], "nifty50": [100.0]},
  "summary": {
    "screen": {"total_gain_pct": -20.05, "worst_fall_pct": 35.07},
    "average": {"total_gain_pct": 37.11, "worst_fall_pct": 34.33},
    "nifty50": {"total_gain_pct": 21.0, "worst_fall_pct": 18.18},
    "months_beat_average": 2,
    "months_total": 6,
    "median_held": 1.5
  },
  "periods": [
    {"signal_date": "2025-01-28", "trade_date": "2025-02-03", "end_date": "2025-03-03",
     "complete": true, "symbols": ["AAA", "CCC"]}
  ]
}
```

`start` is the first trade date. `symbols` is sorted. Numbers are not rounded by the API.

A refusal is status 422 with `{"detail": {"code": "...", "message": "...", "fields": []}}`. The message is plain English. Checks run in this order:

| code | When |
|---|---|
| `watchlist` | the universe is the watchlist |
| `no_conditions` | the screen has no conditions |
| `unsupported_fields` | a condition is not in the price, volume or technical group; `fields` lists the ids |
| `invalid_screen` | an unknown field or a bad operator or value, as the screener judges it |
| `no_members` | an index universe with no stored members |
| `no_index_history` | no stored Nifty 50 bars |
| `short_history` | fewer than 6 complete holding periods |

## 8. Worked example

All numbers are made up. Universe: all stocks. One condition: `last_close` greater than 100.

### Data

20 January dates (2025-01-01, 02, 03, 06, 07, 08, 09, 10, 13, 14, 15, 16, 17, 20, 21, 22, 23, 24, 27, 28) carry the same closes on every date. Every bar of AAA, BBB and CCC has a turnover of 20,000,000. Every bar of TINY has a turnover of 5,000,000. AAA has a 1:2 split (factor 0.5) with ex-date 2025-06-27. Closes are raw.

| Date | AAA | BBB | CCC | TINY | Nifty 50 |
|---|---|---|---|---|---|
| January (all 20) | 120 | 80 | 200 | 500 | 1000 |
| 2025-02-03 | 120 | 80 | 200 | 500 | 1000 |
| 2025-02-27 | 132 | 110 | 190 | 500 | 1050 |
| 2025-03-03 | 132 | 110 | 180 | 500 | 1100 |
| 2025-03-14 | 99 | 88 | 144 | 1500 | 990 |
| 2025-03-28 | 90 | 90 | 90 | 1500 | 900 |
| 2025-04-01 | 99 | 99 | 108 | 1500 | 950 |
| 2025-04-28 | 150 | 99 | 100 | 1500 | 1000 |
| 2025-05-02 | 150 | 99 | 100 | 1500 | 1000 |
| 2025-05-29 | 180 | 120 | 100 | 1500 | 1100 |
| 2025-06-02 | 180 | 120 | 100 | 1500 | 1100 |
| 2025-06-27 | 99 | 120 | 100 | 1500 | 1150 |
| 2025-07-01 | 99 | 120 | 100 | 1500 | 1200 |
| 2025-07-30 | 110 | 90 | 130 | 1500 | 1150 |
| 2025-08-01 | 110 | none | 130 | 1500 | 1100 |
| 2025-08-28 | 121 | none | 156 | 1500 | 1210 |

### Periods of the screen line

| Signal | Trade | Held | V_pre | traded | cost | V_post |
|---|---|---|---|---|---|---|
| 01-28 | 02-03 | AAA, CCC | 100.000000 | 100.000000 | 0.250000 | 99.750000 |
| 02-27 | 03-03 | AAA, BBB, CCC | 99.750000 | 66.500000 | 0.166250 | 99.583750 |
| 03-28 | 04-01 | none | 74.687812 | 74.687812 | 0.186720 | 74.501093 |
| 04-28 | 05-02 | AAA | 74.501093 | 74.501093 | 0.186253 | 74.314840 |
| 05-29 | 06-02 | AAA, BBB | 89.177808 | 89.177808 | 0.222945 | 88.954864 |
| 06-27 | 07-01 | BBB | 93.402607 | 97.850350 | 0.244626 | 93.157981 |
| 07-30 | 08-01 | AAA, CCC | 69.868486 | 139.736972 | 0.349342 | 69.519143 |

The first six periods are complete. The seventh is the part period.

By hand:

- **First swap (02-03).** AAA 120 and CCC 200 are above 100. BBB 80 is not. TINY is below the floor. Each holding starts at 99.75 / 2 = 49.875.
- **Second swap (03-03).** AAA is worth 49.875 × 132/120 = 54.8625 and CCC 49.875 × 180/200 = 44.8875, so V_pre = 99.75. Targets are 33.25 each. traded = 21.6125 + 11.6375 + 33.25 = 66.5.
- **No match (03-28 signal).** All three closes are 90. The portfolio goes to cash and stays at 74.501093 until 05-02.
- **Strict operator (04-28).** CCC closes at exactly 100 and does not match.
- **Split inside a period.** AAA is bought at 180 on 06-02. On 07-01 it trades at 99 after the 0.5 factor: 99 / 180 / 0.5 = 1.1, so 44.477432 becomes 48.925175.
- **Look-ahead trap.** On 01-28 and 05-29 AAA matches at 120 and 180. A fully adjusted series would show 60 and 90 and wrongly drop it. On 06-27, after the split, it closes at 99 and does not match. On 07-30 it closes at 110 and matches again.
- **Held stock with no bar.** BBB is held from 07-01. It has no bar on 08-01, so it is sold at its 07-30 close of 90: 93.157981 × 90/120 = 69.868486. On the 07-30 signal BBB is not testable.
- **Part period.** 69.519143 × (121/110 + 156/130) / 2 = 79.947015.

The average line holds AAA, BBB and CCC at each of the first six swaps, and AAA and CCC at the last. TINY is never testable, so its jump to 1500 changes nothing.

### Daily series

| Date | screen | average | nifty50 |
|---|---|---|---|
| 2025-02-03 | 100.000000 | 100.000000 | 100.000000 |
| 2025-02-27 | 102.243750 | 113.881250 | 105.000000 |
| 2025-03-03 | 99.583750 | 112.177188 | 110.000000 |
| 2025-03-14 | 78.007271 | 87.872130 | 99.000000 |
| 2025-03-28 | 66.389167 | 74.784792 | 90.000000 |
| 2025-04-01 | 74.501093 | 84.104846 | 95.000000 |
| 2025-04-28 | 74.501093 | 96.470430 | 100.000000 |
| 2025-05-02 | 74.314840 | 96.418828 | 100.000000 |
| 2025-05-29 | 89.177808 | 109.664243 | 110.000000 |
| 2025-06-02 | 88.954864 | 109.642167 | 110.000000 |
| 2025-06-27 | 93.402607 | 113.296906 | 115.000000 |
| 2025-07-01 | 93.157981 | 113.284723 | 120.000000 |
| 2025-07-30 | 69.868486 | 119.368533 | 115.000000 |
| 2025-08-01 | 69.519143 | 119.226927 | 110.000000 |
| 2025-08-28 | 79.947015 | 137.110966 | 121.000000 |

The calendar has 35 dates: 20 in January and the 15 listed. The series starts on 02-03.

### Result

| | screen | average | nifty50 |
|---|---|---|---|
| Total gain % | -20.052985 | 37.110966 | 21.000000 |
| Worst fall % | 35.067751 | 34.330900 | 18.181818 |

| Complete period | screen return % | average return % | beat |
|---|---|---|---|
| 1 | -0.250000 | 12.218750 | no |
| 2 | -25.125000 | -25.027778 | no |
| 3 | -0.250000 | 14.664347 | no |
| 4 | 19.700000 | 13.676536 | yes |
| 5 | 4.737500 | 3.312532 | yes |
| 6 | -25.196429 | 5.359040 | no |

Months beating the average: **2 of 6**. Matches over complete periods are 2, 3, 0, 1, 2, 1, so the usual number held is **1.5**.

Dropping the two August dates leaves 5 complete periods, and the test is refused as `short_history`.

Tests compare these numbers with an absolute tolerance of 0.00001.
