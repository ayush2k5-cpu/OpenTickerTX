# OpenTickerTX

A free, open-source stock screener for Indian markets (NSE) that runs locally on your machine. OpenTickerTX itself requires no account or subscription and runs without a hosted server.

It screens on price, volume, technical and fundamental filters, with stock charts, a six-pillar scorecard, red flags, peer compare, and simple revenue and EPS trend estimates. The Market page includes a sector heatmap. The Watchlist shows filings, news and upcoming events. The Portfolio tracks shares, ETFs and mutual funds with optional read-only Zerodha linking. Fundamentals cover the Nifty 500.

OpenTickerTX shows scores and signals only. It never gives investment advice or price targets.

---

## Requirements

- **Python 3.12+**
- **Node.js** 20.19 or a later 20.x, or 22.12 and newer (with `npm`). The web tests need 22.12 or a later 22.x, 24.x, or 26 and newer

---

## Installation

Clone the repository and create a virtual environment from the checkout.

```bash
git clone https://github.com/ayush2k5-cpu/OpenTickerTX.git
cd OpenTickerTX
python -m venv .venv
```

On Windows, use `py -3.12 -m venv .venv` if the Python Launcher is how you access Python 3.12.

Install in editable mode so the app can find `web/` next to the Python package.

On Windows (PowerShell):

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\opentickertx.exe start
```

On Linux or macOS:

```sh
. .venv/bin/activate
python -m pip install -e .
opentickertx start
```

Run the remaining `opentickertx` commands with the virtual environment active, or use the executable in `.venv\Scripts\` on Windows or `.venv/bin/` on Linux and macOS.

If `web/dist/index.html` is missing, `start` runs `npm ci --ignore-scripts` and `npm run build` in `web/`. Installing dependencies and fetching market data require internet access.

### Upgrading

Stop the app and [back up your database](#backup) before starting the new version. Database migrations are forward-only. Reinstall with `python -m pip install -e .` using your virtual environment's Python. If you have an existing UI build, run `npm ci --ignore-scripts` and `npm run build` in `web/` to refresh it. See the [release notes](CHANGELOG.md).

---

## Running the App

### Start the Web Application

The app opens the UI at `http://127.0.0.1:8000/` by default. The `start` command accepts two flags.

- `--port <PORT>`: Port to listen on (default: `8000`).
- `--no-browser`: Start the server without opening the browser automatically.

On first launch, if the database has not been seeded, a background backfill fetches historical NSE end-of-day data into your local database.

### Update Data

To incrementally refresh market data with the latest end-of-day figures:

```bash
opentickertx update
```

The update command checks for missing trading dates and fetches the latest bhavcopy quotes, updates adjustment factors, and recomputes metrics. It also refreshes NAVs for saved mutual fund holdings.

To extend price history backwards for longer backtests (up to 5 years):
```bash
opentickertx update --history 5
```
Or use the **Download older history** button in the app.

### Nifty Index Lists

Automatic downloads of Nifty 50, Nifty 100, and Nifty 500 member lists are off by default. The Market page asks once. You can change your choice in Settings anytime. The Nifty Indices site terms bar automated fetching without written consent. [Nifty Indices Terms of Use](https://www.niftyindices.com/terms-of-use)

To load lists manually, leave automatic downloads off and put any of `ind_nifty50list.csv`, `ind_nifty100list.csv`, or `ind_nifty500list.csv` in your data folder (default `~/.opentickertx/`). Keep the original filenames and restart the app or run `opentickertx update`. [Data sources](docs/DataSources.md)

From the command line, run `opentickertx --fetch-universes on` or `opentickertx --fetch-universes off` to save the choice and exit.

### Update Fundamentals

Company fundamentals (statements, valuation and profitability ratios) cover the Nifty 500 and come from `yfinance`. They change only when results come out, so refresh them once a week:

```bash
opentickertx update --fundamentals
```

The app pulls them in the background at startup when the Nifty 500 list is available and needs its first fundamentals backfill (about 10 minutes). A rerun skips stocks fetched in the last 6 days, so a stopped run picks up where it left off, and a failed stock keeps its old numbers. Fundamentals use a separate refresh from the regular price and NAV update.

### Sector Heatmap

On the Market page, each sector tile shows the equal-weight average daily percentage change and the number of stocks included. The heatmap uses the latest stored share session and includes stocks with both a sector label and a daily change for that session. Load the optional Nifty index lists to populate sector labels.

### Backtesting and Older History

The Screener page includes a **Backtest** button to test the current filters against historical market data. It replays the screen month-by-month, investing equally across matching stocks on the next trading day with 0.25% trading cost, and compares performance against Nifty 50 and the average testable stock.

Backtests require at least six complete holding months of history and support price, volume, and technical filters.

To test over longer horizons, you can download up to 5 years of historical price data (extending back to November 2021):

- **In the app:** Click **Download older history** in Settings or inside the Backtest panel when history is short.
- **From the terminal:** Run:
  ```bash
  opentickertx update --history 5
  ```
  (`--history` takes any whole number of years from 1 to 5).

**Time and storage estimates:**
- Downloading 5 years of history takes **about 40 minutes** and grows the database from about 45 MB to **about 120 MB** (measured once, on one machine).
- ETFs and other funds are left out of backtests. The app tells them apart with `yfinance` after a price update; the first check of the whole market takes about 10 minutes.
- NSE index history begins in October 2024. The download takes older Nifty 50 days from Yahoo Finance through `yfinance`; other indices stay shorter.
- NSE sometimes returns a company's bond in place of its share. The app asks again; days that never show the share price are left empty.
- If interrupted, rerunning resumes where it stopped; finished stocks are kept.

**Limits of backtest results:**
- Results will look better than reality: companies delisted or dropped from an index before the data was stored are missing (survivorship bias).
- Dividends, profit taxes, and corporate demergers are not handled.
- Past results do not promise future performance. Backtests show signals only and never constitute investment advice or price targets.

---

## Daily Scheduling

While the app is running it updates prices by itself: when you start it, and after that whenever the closing prices of a newer trading day should be out (from 18:00 IST). If the source has nothing yet, it tries again an hour later. Closing prices come from NSE's daily price file. If NSE's split and bonus service is down, prices are still saved, except for a stock that moved more than 25% in a day.

Scheduling is optional. It only saves you the wait at startup. To schedule it, run `opentickertx update` every weekday evening after market close (around 18:30 IST / 13:00 UTC), while the app is closed.

### Windows Task Scheduler

Create a scheduled task on Windows for Monday through Friday at 18:30 IST. Replace `C:\path\to\OpenTickerTX` with your checkout path.

```cmd
schtasks /create /tn "OpenTickerTX_DailyUpdate" /tr "\"C:\path\to\OpenTickerTX\.venv\Scripts\opentickertx.exe\" update" /sc weekly /d MON,TUE,WED,THU,FRI /st 18:30
```

To remove the scheduled task:
```cmd
schtasks /delete /tn "OpenTickerTX_DailyUpdate" /f
```

### Linux / macOS (cron)

On systems with `cron`, edit your crontab using `crontab -e` and add the following entry (assuming the system timezone is set to IST):

```cron
30 18 * * 1-5 /path/to/venv/bin/opentickertx update >> /path/to/.opentickertx/update.log 2>&1
```

*(If your machine runs on UTC, schedule for `13:00 UTC`: `0 13 * * 1-5 ...`)*

### Weekly Fundamentals

Add a second job once a week, for example Saturday morning:

```cmd
schtasks /create /tn "OpenTickerTX_WeeklyFundamentals" /tr "\"C:\path\to\OpenTickerTX\.venv\Scripts\opentickertx.exe\" update --fundamentals" /sc weekly /d SAT /st 09:00
```

```cron
0 9 * * 6 /path/to/venv/bin/opentickertx update --fundamentals >> /path/to/.opentickertx/fundamentals.log 2>&1
```

---

## Portfolio

The Portfolio page shows invested amount, value, gain, day change and each holding's share of the portfolio. It values saved shares and ETFs at the latest stored closing price and saved mutual funds at the latest stored NAV. Saved holdings stay in your local database.

- **Add by hand:** account name, NSE symbol, quantity and average price.
- **Import a file.** Upload a `.csv` or `.xlsx` up to 2 MB. The app recognises Zerodha Console holdings exports, including their **Mutual Funds** sheet in supported workbooks. For other files, choose the share symbol, quantity and average price columns. Review the preview before saving. Saving replaces the account's share lines and replaces its fund lines when the import includes a recognised fund sheet with available AMFI data. Unsupported rows, such as BSE-only stocks, appear in the preview.
- **Split or bonus:** when one happens after you entered a holding, the page flags it and changes your numbers only when you apply it.

### Mutual Funds

In Portfolio, search for a scheme, select its plan and option, and enter the account, units and average NAV. The app identifies schemes by ISIN, including during import. NAVs come from AMFI for personal use and show their publication date. OpenTickerTX saves NAVs only for funds you hold and refreshes them while the app is running or when you run `opentickertx update`.

### Link Zerodha

1. Open the app's **Settings → Zerodha linking**. Create your own Kite Connect app and set its redirect URL to the address shown in Settings. With the default port it is `http://127.0.0.1:8000/api/zerodha/callback`.
2. Enter your own API key and secret in **Zerodha linking** and select **Save key**.
3. Go to **Portfolio**, select **Connect Zerodha**, and finish signing in on Zerodha. If the browser fails to return to OpenTickerTX, copy the `request_token` value from the redirect address and use **Connect with this token** under **Zerodha did not return you to this app?** in Settings.

The read-only connection displays live share and fund holdings in Portfolio. Live holdings are kept in memory and take the place of the saved account named `Zerodha` on screen while connected. The session expires at 6:00 AM IST the next day. Use **Disconnect Zerodha** in Portfolio to end the session and **Remove key** in Settings to delete the local credentials file.

## Filings, News and Upcoming Events

Stock pages show company filings from NSE and headlines from Google News. The Watchlist brings them together for watched stocks and stocks in saved holdings. OpenTickerTX is a personal, local feed reader. It shows headlines, publishers, dates and source links. Google News searches use the stored company name.

The Watchlist also shows upcoming NSE ex-dates for those stocks, including dividends, bonuses and splits. NSE typically announces them a few days ahead. The list reflects announcements the app has received and depends on stored company names.

---

## Data Storage, Backup, and Reset

OpenTickerTX stores saved holdings, market data and app settings in a local DuckDB database outside the repository by default. Zerodha linking stores its key, secret and session token separately in `zerodha.json` in the same data directory.

- **Default data directory:** `~/.opentickertx/`
- **Database file:** `~/.opentickertx/opentickertx.duckdb`

### Backup
To back up your saved screens, watchlists, holdings, and cached market history, copy the `opentickertx.duckdb` file when the application is not running:
```bash
cp ~/.opentickertx/opentickertx.duckdb ~/.opentickertx/opentickertx.duckdb.bak
```

### Delete / Reset
To reset the database and trigger a clean backfill on the next run, stop the app and remove the database file:
```bash
rm ~/.opentickertx/opentickertx.duckdb
```

---

## Configuration

OpenTickerTX loads configuration with the following priority:
1. Environment variables
2. Configuration file at `~/.opentickertx.toml`
3. Defaults (`~/.opentickertx`)

### Environment Variables
- `OPENTICKERTX_DATA_DIR`: Custom path to directory containing `opentickertx.duckdb`.
- `OPENTICKERTX_CONFIG`: Custom path to a `.toml` configuration file.

### Configuration File (`~/.opentickertx.toml`)
Example configuration:
```toml
data_dir = "~/.opentickertx"
```

---

## Data Terms and Usage

This repository ships **no NSE market data**. Each user fetches data directly onto their personal machine.

- **Informational and Personal Use:** NSE data accessed via NSE MCP endpoints and bhavcopy feeds, and the Nifty Indices constituent files, are for personal, informational, and non-commercial use only.
- **No AI Training:** NSE terms explicitly prohibit using market data to commercially exploit, train, or fine-tune AI models.
- **No Redistribution:** Do not redistribute, re-host, or publish market data fetched by the application.
- **Source References:**
  - [NSE India MCP](https://mcp.nseindia.in/)
  - [NSE Terms of Use](https://www.nseindia.com/static/nse-terms-of-use)
  - [Nifty Indices Terms of Use](https://www.niftyindices.com/terms-of-use) (index members and company names, see `docs/DataSources.md`)
  - `yfinance` (fundamentals and older Nifty 50 days) is an unofficial Yahoo Finance wrapper meant for personal use.

See [Data Sources](docs/DataSources.md) for AMFI NAVs, NSE and Google News feeds, heatmap inputs and Zerodha's read-only holdings connection.

---

## Disclaimer

**Not investment advice. Not SEBI registered.**

OpenTickerTX is an analytical tool that calculates indicators, filters, and market signals. It does not provide buy or sell advice, price targets, or financial recommendations. Always conduct your own research before making investment decisions.

---

## Contributing and Development

Contributions are welcome! Please ensure code quality and test compliance before submitting pull requests:

### Running Tests
Install the development dependencies with your virtual environment's Python first. By default, Python tests use fake adapters and local fixtures.

```bash
python -m pip install -e ".[dev]"
python -m pytest
```

Run the frontend type check, tests and production build.

```bash
cd web
npm ci --ignore-scripts
npm run check
```

### Frontend Dev Server

Start the API with `OPENTICKERTX_DEV=1 opentickertx start --no-browser` (PowerShell: `$env:OPENTICKERTX_DEV=1` first), then run `npm run dev` in `web/` and open `http://localhost:5173`. Without that variable the API refuses writes from the dev server.

### Code Formatting and Linting
Python code must adhere to Ruff formatting and lint rules:
```bash
ruff format .
ruff check .
```

---

## Licence

MIT for OpenTickerTX's own code. See [LICENSE](LICENSE). The React Bits files in `web/src/vendor/react-bits/` are MIT + Commons Clause. See [THIRD_PARTY.md](THIRD_PARTY.md).
