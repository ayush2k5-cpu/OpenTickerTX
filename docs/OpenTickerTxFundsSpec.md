# Mutual funds in Portfolio

Mutual fund holdings next to shares, priced with the daily NAV that AMFI publishes. Extends `OpenTickerTxPortfolioSpec.md`.

## Rules
- A fund is identified by its ISIN. Never match by name.
- Only NAVs of held funds are saved. The rest of AMFI's file is dropped after use and never written to disk.
- No AMFI data in the repo or releases. Tests use made-up schemes.
- No Score, SIPs, yearly return or chart. Wording gives facts only.

## AMFI source
File: `https://portal.amfiindia.com/spages/NAVAll.txt`. HTTPS only, no redirect to another host, at most 5 MB, with a timeout.

Semicolon separated, with this header:
```
Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Plan;Option;Net Asset Value;Date
```
- Blank lines, section headings and fund house names appear between rows. Skip them.
- Either ISIN column can be `-`. Both ISINs of a row point to that row.
- Date is `04-Dec-2026` style. Parse month names without depending on the system locale.
- Skip rows whose NAV is not a number above 0.
- Display name: scheme name, plan and option joined with " - ", leaving out empty parts.
- A missing header or no usable row is a failed download. Stored NAVs stay as they are.

The parsed list is held in memory for 6 hours, for search and import.

## Storage
- `fund_holdings`: `id`, `account`, `isin`, `quantity` (> 0), `average_price` (> 0), `source` (`manual` or `import`), `entered_on`. Unique on (`account`, `isin`).
- `fund_navs`: `isin` (key), `name`, `nav`, `nav_date`, `previous_nav`, `previous_date` (both empty until a newer date has been seen).

A newer NAV date moves the stored NAV to `previous_nav`. The same date overwrites. An older date is ignored. A `fund_navs` row with no holding left is deleted.

## Refresh
- While the app runs: only when a fund is held, at most once every 6 hours. A failed try waits 1 hour.
- Adding or importing a fund stores its NAV at once.
- The command line `update` refreshes held funds too. A failure there never fails the price update.
- With no fund held, nothing is requested unless the user searches for a fund or imports a file that lists one.

## API
`GET /api/portfolio` gains `funds`, a list sorted by value, largest first, unpriced last:
```json
{"isin": "INF000000001", "name": "Example Fund - Direct Plan - Growth", "quantity": 12.5, "average_price": 100,
 "invested": 1250, "nav": 110, "nav_date": "2026-12-04", "old": false, "value": 1375, "gain": 125, "gain_pct": 10,
 "day_change": 5, "share_pct": 16.7, "lines": [{"id": 1, "account": "Zerodha", "quantity": 12.5,
 "average_price": 100, "source": "manual", "entered_on": "2026-12-06"}]}
```
- `old`: the NAV date is more than 7 days before today. It still counts in totals.
- A fund with no NAV has `null` money values, is counted in `totals.unpriced` and left out of totals.
- Totals and every `share_pct`, shares and funds alike, cover the whole portfolio.
- A fund with only one NAV seen has `day_change: null`. In the total today's change it counts as no change, and `totals.funds_without_day_change` says how many there are. The share rule does not change.

| Call | Body | Result |
|---|---|---|
| `GET /api/portfolio/funds/search?q=` | none | up to 20 `{isin, name, nav, nav_date}`; every word of `q` must be in the name; `q` at least 3 characters; 503 when AMFI cannot be read |
| `POST /api/portfolio/funds` | `{account, isin, quantity, average_price}` | 201; 404 unknown ISIN; 409 account already holds it; 503 |
| `PUT /api/portfolio/funds/{id}` | `{quantity, average_price}` | 204; 404 |
| `DELETE /api/portfolio/funds/{id}` | none | 204; 404 |
| `DELETE /api/portfolio` | none | also removes fund holdings and NAVs |

## Import
- Zerodha file, sheet `Mutual Funds`: columns `Symbol`, `ISIN`, `Quantity Available`, `Quantity Pledged (Margin)`, `Quantity Pledged (Loan)`, `Average Price`. Quantity and repeated lines follow the same rules as shares.
- Preview gains `funds` (`isin`, `name`, `quantity`, `average_price`, `change`) and `removed_funds` (names). A line with no ISIN match goes to `not_imported` with the reason.
- `funds` is `null` when the file has no fund sheet, is another format, or AMFI cannot be read. In the last case each fund line is listed as not imported with that reason.
- Commit takes `funds`. A list, even empty, replaces the account's funds. `null` or left out keeps them. Shares and funds are saved in one transaction.
- A file with funds and no shares is allowed. A commit with neither is refused.

## Page
- Totals cover shares and funds, with a line when some funds have no day change yet.
- Two tables: shares, then funds. Fund columns: name, units, average NAV, value, gain, day change, share, NAV date with an "old" mark.
- Opening a fund row shows each account line with edit and delete.
- Add a fund: type part of the name, pick the scheme, enter account, units and average NAV.
- Import preview lists fund changes too.
- A line says NAVs come from AMFI, for personal use.
