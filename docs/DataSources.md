# Data Sources

Data sources, how OpenTickerTX uses them, and the project's local-use policy.

## NSE MCP (prices, corporate actions, index history)

Used for daily bars, corporate actions and index history. See `NseMcpNotes.md` for the tools.
Bulk-update bars approximate turnover as close × volume because `get_bulk_quote` omits it.
NSE stock history uses the reported `totalTradedValue`.
The historical price download (`opentickertx update --history N` and the in-app history button) extends stored history backwards up to five years, making many more requests than a routine daily update. It runs under the same personal, local-use terms: data stays on the user's machine and is not redistributed.
NSE terms of use: https://www.nseindia.in/nse-terms-of-use

## yfinance (company fundamentals for the Nifty 500, and older Nifty 50 days)

- Library: `yfinance` (Apache-2.0), an unofficial open-source wrapper around Yahoo Finance. Symbols use the `.NS` suffix
- Gives: annual and quarterly income statement, balance sheet and cash flow (4 to 5 fiscal years, 2 to 7 quarters), plus market cap, trailing P/E, P/B, EV/EBITDA, dividend yield, sector and industry labels
- Used for: fundamentals filters, the scorecard, red flags, peer compare and forecasts. Fetched by `opentickertx/yfinance_source.py` behind the `FundamentalsSource` seam, so another source can replace it
- Also used to tell ETFs and other funds apart from shares (`opentickertx/yahoo_funds.py`): one name and sector lookup per symbol after a price refresh, about 10 minutes the first time for the whole market, then only new symbols. On 2026-12-01 the rule marked 367 of 2,957 symbols as funds; none had a sector, and the 8 other symbols without a sector were companies
- Also used by the history download for Nifty 50 days older than NSE's index history (before 2024-10-07), fetched by `opentickertx/yahoo_index.py` as `^NSEI`. On 2026-12-01 its closes equalled NSE's on all 250 days compared, and its days matched the stored market days. Other indices are not taken from Yahoo
- Quirks: banks and other lenders have no operating income, EBIT, current assets or current liabilities, and no EV/EBITDA. Some companies report statements in another currency (Infosys in USD), so the app uses only ratios within the statements. Checked on 20 stocks on 2026-11-28 (findings in the project research notes)

### Filling missing share price days

After a price refresh and ETF check, the app requests Yahoo share history for missing Nifty 50
trading days between each symbol's first and last stored bars. Each request adds 20 calendar days
on either side for comparison. The app reverses Yahoo's split and bonus adjustments using stored
NSE factors, and fills a stretch only when the nearest comparable NSE closes agree within 0.5%.
It checks up to five comparable days on each side and requires at least one comparison.
Days without trades stay missing, and turnover for filled days is close times volume. Successful
coverage is saved so future refreshes can target newly eligible days, including older history.
Requests run one at a time. A rate limit, or 20 failed requests in a row, stops the fill until
the next update.

On a five-year file on 2026-12-01 the fill added 7,220 of 23,437 missing days in about 3 minutes.
Most of the rest showed volume 0 on Yahoo. That usually means no trade, but not always: IRFC
traded on 2024-01-15 and Yahoo shows volume 0, so that day stays missing.

The `daily_bars.source` column records `nse` for NSE bars and `yahoo` for filled share days and
the older Nifty 50 bars. Existing bars are kept.

### What the terms say

- The `yfinance` README says it is not affiliated with, endorsed or vetted by Yahoo, uses Yahoo's publicly available APIs, and is intended for research and educational purposes
- The README points to Yahoo's terms of use and says the Yahoo Finance API is intended for personal use only
- Yahoo's own terms pages were not read in detail for this note

### Decision

Personal, local use only, the same stance as the NSE data: each user fetches into their own local file, nothing is redistributed, no fundamentals data is committed to the repository (test fixtures are made up). It is an unofficial source and can break or change without warning; the adapter seam is the way out.

## Nifty Indices constituent files (index members, company names)

- Files [ind_nifty50list.csv](https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv), [ind_nifty100list.csv](https://www.niftyindices.com/IndexConstituent/ind_nifty100list.csv), and [ind_nifty500list.csv](https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv)
- Columns: Company Name, Industry, Symbol, Series, ISIN Code
- Used for: the Nifty 50, Nifty 100 and Nifty 500 screener universes, and `instruments.name`, `isin` and `sector` for those stocks. Stocks outside the Nifty 500 keep no company name
- Loaded by `opentickertx/universes.py`, a separate adapter from the NSE MCP one. A failed load keeps the old data
- Terms page: https://www.niftyindices.com/terms-of-use (NSE Indices Limited)

### What the terms say

- The site is for lawful, personal, non-commercial use only
- No systematic or automated data collection, including scraping and data extraction, without express written consent
- No copying or duplicating of site content or information without prior written permission

### Decision

Automatic downloads are off by default. The Market page asks once, and you can change your choice in Settings anytime. Turning downloads on in the app fetches the files immediately. With downloads on, `start` fetches the files if no members are stored and `update` fetches them each time. The CLI option `opentickertx --fetch-universes on` or `opentickertx --fetch-universes off` saves the choice and exits.

To use local files, leave automatic downloads off and place any of `ind_nifty50list.csv`, `ind_nifty100list.csv`, or `ind_nifty500list.csv` in your OpenTickerTX data folder (default `~/.opentickertx/`). Keep the original filenames. `start` and `update` read the files that are present and keep stored members for missing files. Keep your downloads and market data out of the repository.

### Sector heatmap

The heatmap combines stored daily price changes with sector labels loaded from the constituent files. It includes active stocks with a usable daily percentage change and a sector label for the latest stored share session. Each counted stock contributes equally to its sector's average. The heatmap uses the local database.

## AMFI (mutual fund NAVs)

Portfolio uses AMFI's [daily NAV file](https://portal.amfiindia.com/spages/NAVAll.txt) for personal use. Manual search and supported Zerodha workbook imports identify schemes by ISIN. The catalogue is cached in memory for six hours. The database keeps NAVs and dates only for held funds, plus the previous NAV and date when available.

With a saved fund holding, the running app checks for NAV updates at most every six hours after a successful fetch. A regular `opentickertx update` also checks held funds. Failed downloads keep stored NAVs. Without held funds, a search, addition or supported fund import can still request the catalogue. Keep AMFI data on your own machine.

## NSE RSS (filings and upcoming events)

- The [company announcements feed](https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml) supplies linked filings for stock pages and the Watchlist. The app matches announcements by symbol where possible, then by company name.
- The [corporate actions feed](https://nsearchives.nseindia.com/content/RSS/Corporate_action.xml) supplies announced ex-dates and purposes, including dividends, bonuses and splits. The app matches by stored company name and shows current and upcoming ex-dates on the Watchlist for watched stocks and saved share holdings. Price adjustments use separate historical corporate action data from NSE MCP.

The app checks both shared feeds hourly while running and on demand when the cache is stale. Their coverage is limited to announcements the app has seen. NSE's general terms restrict systematic automated collection. The project uses these feeds for personal, local reading, under the same policy as the daily price file. See [NSE MCP notes](NseMcpNotes.md#terms).

## Google News RSS (headlines)

The app sends a search for the stored company name to [Google News RSS](https://news.google.com/rss/search) using the India English edition and a 30-day lookback. Searches run on demand and use an hour-long cache per stock. Google News requires a stored company name. The app stores headline, publisher, date and link metadata locally for up to 30 days and filters headlines that mention price targets or price predictions. Article text and images stay with the original publishers.

Google News RSS is provided for rendering Google News results in a personal feed reader. OpenTickerTX uses it as a personal, local reader.

## Zerodha Kite Connect (live holdings)

The optional read-only connection uses the user's own Kite Connect app key and secret. It exchanges a login token and reads equity and mutual fund holdings. The key, secret and session token are stored locally in `zerodha.json` in the app's data folder. The session ends at 6:00 AM IST the day after login.

Live holdings are cached in memory for up to five minutes. Shares use stored closes when available and Kite's last price otherwise. Live mutual funds use Kite's last price and date. The app keeps broker holdings out of the saved portfolio, filings and upcoming events. See [Zerodha linking](OpenTickerTxZerodhaSpec.md).
