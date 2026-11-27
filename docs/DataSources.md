# Data Sources

Every outside data source the app reads, what it gives, and what its terms say. Checked 2026-11-21; yfinance added 2026-11-28.

## NSE MCP (prices, corporate actions, index history)

Used for daily bars, corporate actions and index history. See `NseMcpNotes.md` for the tools.
Bulk-update bars approximate turnover as close × volume because `get_bulk_quote` omits it.
Backfill and gap fills use the reported `totalTradedValue` from stock history.
NSE terms of use: https://www.nseindia.in/nse-terms-of-use

## yfinance (company fundamentals, Nifty 500 only)

- Library: `yfinance` (Apache-2.0), an unofficial open-source wrapper around Yahoo Finance. Symbols use the `.NS` suffix
- Gives: annual and quarterly income statement, balance sheet and cash flow (4 to 5 fiscal years, 2 to 7 quarters), plus market cap, trailing P/E, P/B, EV/EBITDA, dividend yield, sector and industry labels
- Used for: fundamentals filters, the scorecard, red flags, peer compare and forecasts. Fetched by `opentickertx/yfinance_source.py` behind the `FundamentalsSource` seam, so another source can replace it
- Quirks: banks and other lenders have no operating income, EBIT, current assets or current liabilities, and no EV/EBITDA. Some companies report statements in another currency (Infosys in USD), so the app uses only ratios within the statements. Checked on 20 stocks on 2026-11-28 (findings in the project research notes)

### What the terms say

- The `yfinance` README says it is not affiliated with, endorsed or vetted by Yahoo, uses Yahoo's publicly available APIs, and is intended for research and educational purposes
- The README points to Yahoo's terms of use and says the Yahoo Finance API is intended for personal use only
- Yahoo's own terms pages were not read in detail for this note

### Decision

Personal, local use only, the same stance as the NSE data: each user fetches into their own local file, nothing is redistributed, no fundamentals data is committed to the repository (only small trimmed test fixtures). It is an unofficial source and can break or change without warning; the adapter seam is the way out.

## Nifty Indices constituent files (index members, company names)

- Files: `https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv`, `ind_nifty100list.csv`, `ind_nifty500list.csv`
- Columns: Company Name, Industry, Symbol, Series, ISIN Code
- Used for: the Nifty 50, Nifty 100 and Nifty 500 screener universes, and `instruments.name`, `isin` and `sector` for those stocks. Stocks outside the Nifty 500 keep no company name
- Fetched by `opentickertx/universes.py`, a separate adapter from the NSE MCP one. It runs on `start` when no members are stored, and on every `update`. A failed fetch keeps the old data
- Terms page: https://www.niftyindices.com/terms-of-use (NSE Indices Limited)

### What the terms say

- The site is for lawful, personal, non-commercial use only
- No systematic or automated data collection, including scraping and data extraction, without express written consent
- No copying or duplicating of site content or information without prior written permission

### Decision

Automated fetching of these three files is **against the literal wording** of those terms. The project owner chose on 2026-11-21 to fetch them anyway for personal, local use, the same stance as the NSE backfill. Mitigations: three small requests per run, nothing redistributed, no files committed to the repository.

Before the repository goes public this decision should be revisited. Safer options at that point: ask NSE Indices for written consent, or switch to a file the user downloads by hand and drops into the data folder.
