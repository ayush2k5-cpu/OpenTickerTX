# Portfolio spec

Holdings you type or import, saved only in your local data file. No broker linking in this version.

## Rules
- One line per account and stock: quantity and average price. No buy dates, sold stocks, dividends, history chart or yearly return.
- NSE shares and ETFs the app already stores (`instruments`, not an index). Anything else is listed as "not imported" with a reason, never dropped silently.
- The same stock in two accounts shows as one row that opens to show each account.
- Importing a file replaces all holdings of the chosen account, after a preview of added, changed and removed lines. Other accounts are untouched.
- Wording gives facts only: never buy or sell advice.

## Storage
Table `holdings`: `id`, `account` (1 to 40 characters, trimmed), `symbol`, `quantity` (> 0), `average_price` (> 0), `source` (`manual` or `import`), `entered_on` (date the quantity was true). Unique on (`account`, `symbol`).

`entered_on` is today for a manual add or edit, and the file's "as on" date for an import (today when the file has none).

## Split or bonus
When `corporate_actions` holds split or bonus factors for a stock with an ex-date after `entered_on` and not after today, the line carries `adjustment`: `factor` (product), `new_quantity` = quantity / factor, `new_average_price` = average_price * factor. Numbers change only when the user applies it; applying sets `entered_on` to today.

## API
All money values are numbers in rupees. A value that cannot be computed is `null`.

`GET /api/portfolio`
```json
{"totals": {"invested": 0, "value": 0, "gain": 0, "gain_pct": 0, "day_change": 0, "day_change_pct": 0, "unpriced": 0},
 "accounts": ["Zerodha"],
 "rows": [{"symbol": "INFY", "name": "Infosys", "quantity": 15, "average_price": 1450, "invested": 21750,
   "price": 1560, "value": 23400, "gain": 1650, "gain_pct": 7.59, "day_change": 120, "share_pct": 100, "score": 6.5,
   "lines": [{"id": 1, "account": "Zerodha", "quantity": 15, "average_price": 1450, "source": "manual",
     "entered_on": "2026-12-02", "adjustment": null}]}]}
```
- Price is `metrics_latest.last_close`; `day_change` uses `day_change_pct`; `score` is `scores_latest.overall`.
- A stock without a price is counted in `totals.unpriced` and left out of every total.
- A row's `average_price` is weighted by quantity. Rows are sorted by value, largest first, unpriced last.

| Call | Body | Result |
|---|---|---|
| `POST /api/portfolio/holdings` | `{account, symbol, quantity, average_price}` | 201; 404 unknown symbol; 409 account already holds it |
| `PUT /api/portfolio/holdings/{id}` | `{quantity, average_price}` | 204; 404 |
| `POST /api/portfolio/holdings/{id}/apply-adjustment` | none | 204; 404; 409 nothing to apply |
| `DELETE /api/portfolio/holdings/{id}` | none | 204; 404 |
| `DELETE /api/portfolio` | none | 204, removes every holding |

## Import
Files: `.csv` and `.xlsx`, at most 2 MB and 5,000 rows. The file is sent as the raw request body (no multipart) and is not kept.

`POST /api/portfolio/import/preview?filename=h.xlsx&account=Zerodha`, optionally with `symbol_column`, `quantity_column`, `average_column`.
```json
{"format": "zerodha", "needs_mapping": false, "columns": ["Symbol", "ISIN"], "as_of": "2026-12-02",
 "lines": [{"symbol": "INFY", "quantity": 15, "average_price": 1450, "change": "added"}],
 "removed": ["TCS"],
 "not_imported": [{"label": "ABC-X", "reason": "not an NSE stock the app stores"}]}
```
- `format` is `zerodha` or `other`. `change` is `added`, `changed` or `same`.
- `other` without all three column names returns `needs_mapping: true`, the file's `columns` and empty lists.
- A file that cannot be read returns 422 with a plain message.

`POST /api/portfolio/import/commit` with `{account, as_of, lines: [{symbol, quantity, average_price}]}` replaces the account's holdings in one transaction. 204; 404 unknown symbol; 422 empty or repeated lines.

### Zerodha file (Console holdings export)
- Sheets `Equity`, `Mutual Funds`, `Combined`. Read `Equity`. Each `Mutual Funds` line is listed as not imported ("mutual funds are not supported yet"). Ignore `Combined`.
- The header row is the first row holding `Symbol`, `ISIN` and `Average Price`; rows above it are ignored except an "as on YYYY-MM-DD" date.
- Quantity = `Quantity Available` + `Quantity Pledged (Margin)` + `Quantity Pledged (Loan)`. This is our reading of the column names. Do not add `Quantity Long Term`.
- Match by symbol, then by `ISIN`.
- Repeated symbols in one file are combined, with a weighted average price. Rows with quantity 0 are skipped.

### Other files
First sheet or the CSV. The header row is the first row holding the chosen column names (for `needs_mapping`, the first row with at least three filled text cells). An `ISIN` column, when present, is used as above.

## Page
`/portfolio`, nav label "Portfolio", between Watchlist and Settings.
- Totals: invested, value now, gain, today's change. Say how many stocks have no price.
- One row per stock: symbol (links to its stock page), name, quantity, average price, value, gain, share of portfolio, score. Opening a row shows each account line with edit and delete, and the split or bonus notice with an apply button.
- Add a holding by hand. Import a file: pick account and file, map columns when asked, check the preview, then save.
- "Delete all" asks for confirmation. A line of text says holdings stay in the local data file.
- Empty state explains both ways to add.
