# Data Sources

Every outside data source the app reads, what it gives, and what its terms say. Checked 2026-11-21.

## NSE MCP (prices, corporate actions, index history)

Used for daily bars, corporate actions and index history. See `NseMcpNotes.md` for the tools.
Bulk-update bars approximate turnover as close × volume because `get_bulk_quote` omits it.
Backfill and gap fills use the reported `totalTradedValue` from stock history.
NSE terms of use: https://www.nseindia.in/nse-terms-of-use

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
