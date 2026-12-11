import argparse
import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from tomllib import TOMLDecodeError

import uvicorn

from opentickertx.amfi import Amfi
from opentickertx.api import create_app
from opentickertx.auto_update import AutoUpdater
from opentickertx.bhavcopy import fetch_day
from opentickertx.config import Config, InvalidConfigError, load_config
from opentickertx.fund_navs import FundNavUpdater, refresh_held
from opentickertx.fundamentals import FundamentalsRefresher
from opentickertx.news import start_hourly as start_hourly_news
from opentickertx.nse_source import NseMcpSource
from opentickertx.refresh import MAX_YEARS, Refresher
from opentickertx.settings import get_fetch_universes, set_fetch_universes
from opentickertx.store import NewerSchemaError, open_store
from opentickertx.universes import refresh_universes
from opentickertx.yahoo_funds import yahoo_is_fund
from opentickertx.yahoo_index import yahoo_index_bars
from opentickertx.yahoo_shares import yahoo_share_bars
from opentickertx.yfinance_source import YFinanceSource
from opentickertx.zerodha import Zerodha

HOST = "127.0.0.1"
ZERODHA_FILE = "zerodha.json"
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


def load_cli_config() -> Config:
    try:
        return load_config()
    except TOMLDecodeError as exc:
        sys.exit(f"opentickertx: Invalid TOML in the config file: {exc}")
    except InvalidConfigError as exc:
        sys.exit(f"opentickertx: {exc}")


def open_cli_store(db_path: Path):
    try:
        return open_store(db_path)
    except NewerSchemaError as exc:
        sys.exit(f"opentickertx: {exc}")


def find_npm() -> str | None:
    """npm from an absolute PATH folder only: Windows would also search the current folder."""
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        if os.path.isabs(folder) and (npm := shutil.which(os.path.join(folder, "npm"))):
            return npm
    return None


def ensure_ui_built() -> Path:
    dist = WEB_DIR / "dist"
    if (dist / "index.html").is_file():
        return dist
    npm = find_npm()
    if npm is None:
        sys.exit(
            "No built UI found and npm (Node.js) is not installed. "
            "Install Node.js, then run start again."
        )
    print("Building the UI (first run only)...")
    # Exactly what the lock file pins, with no package install scripts.
    for step in (["ci", "--ignore-scripts"], ["run", "build"]):
        if subprocess.run([npm, *step], cwd=WEB_DIR).returncode != 0:
            sys.exit(f"UI build failed at 'npm {' '.join(step)}'.")
    return dist


def make_refresher(config: Config, con) -> Refresher:
    source = NseMcpSource(older_index=yahoo_index_bars)
    return Refresher(
        con,
        source,
        config.backfill_years,
        config.workers,
        fund_check=yahoo_is_fund,
        share_history=yahoo_share_bars,
        day_file=fetch_day,
    )


def make_fundamentals(con) -> FundamentalsRefresher:
    return FundamentalsRefresher(con, YFinanceSource())


def start_fundamentals_if_empty(con) -> None:
    fundamentals = make_fundamentals(con)
    if fundamentals.needs_backfill():
        print("Fetching Nifty 500 fundamentals in the background (about 10 minutes).")
        fundamentals.start_background()


def load_universes(con, data_dir: Path) -> None:
    """Index members and company names; a failure keeps the old data and never stops the app."""
    try:
        counts = refresh_universes(con, data_dir=data_dir)
        if counts:
            print("Index members loaded: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    except Exception as e:
        print(f"Could not load index members ({e}). The 'all' and watchlist universes still work.")


def start(port: int, open_browser: bool) -> None:
    config = load_cli_config()
    con = open_cli_store(config.db_path)
    dist = ensure_ui_built()
    refresher = make_refresher(config, con)
    app = create_app(con, dist, refresher, zerodha=Zerodha(config.data_dir / ZERODHA_FILE))

    def load_startup_universes() -> None:
        with app.state.universe_lock, con.cursor() as cur:
            if (
                get_fetch_universes(cur) != "on"
                or not cur.execute("SELECT 1 FROM index_members LIMIT 1").fetchone()
            ):
                load_universes(cur, config.data_dir)
        # Fundamentals cover the stored Nifty 500 list, so they start once the lists are in.
        start_fundamentals_if_empty(con)

    if get_fetch_universes(con) == "on":
        threading.Thread(target=load_startup_universes, daemon=True).start()
    else:
        load_startup_universes()
    if refresher.needs_backfill():
        print("Fetching price history in the background. The app stays usable meanwhile.")
        refresher.start_background()
    AutoUpdater(con, refresher).start()
    start_hourly_news(con)
    FundNavUpdater(con, app.state.amfi).start()
    url = f"http://{HOST}:{port}/"
    if open_browser:
        threading.Timer(1.0, webbrowser.open, args=[url]).start()
    print(f"Data folder: {config.data_dir}\nServing {url}")
    uvicorn.run(app, host=HOST, port=port)


def update_fundamentals() -> None:
    config = load_cli_config()
    con = open_cli_store(config.db_path)
    fundamentals = make_fundamentals(con)
    if not fundamentals.run():
        sys.exit(f"Fundamentals update failed: {fundamentals.last_error()}\nOld data was kept.")
    print("Fundamentals update finished.")


def update_fund_navs(con) -> None:
    """Held funds' NAVs; a failure keeps the old NAVs and never fails the price update."""
    try:
        refresh_held(con, Amfi())
    except Exception as e:
        print(f"Could not update fund NAVs ({e}). Old NAVs were kept.")


def update() -> None:
    config = load_cli_config()
    con = open_cli_store(config.db_path)
    refresher = make_refresher(config, con)
    prices_ok = refresher.run()
    update_fund_navs(con)
    if not prices_ok:
        error = refresher.status()["last_error"]
        sys.exit(f"Update failed: {error}\nYour existing data was kept.")
    load_universes(con, config.data_dir)
    print("Update finished.")


def update_history(years: int) -> None:
    config = load_cli_config()
    with open_cli_store(config.db_path) as con:
        refresher = make_refresher(config, con)
        print(f"Downloading up to {years} years of price history...", flush=True)
        if not refresher.run(history_years=years):
            sys.exit(f"History download failed: {refresher.status()['last_error']}")
    print("History download finished.")


def history_years(value: str) -> int:
    message = f"--history must be an integer from 1 to {MAX_YEARS}"
    try:
        years = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(message) from None
    if not 1 <= years <= MAX_YEARS:
        raise argparse.ArgumentTypeError(message)
    return years


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="opentickertx")
    parser.add_argument(
        "--fetch-universes", choices=("on", "off"), help="save the Nifty CSV fetch choice and exit"
    )
    sub = parser.add_subparsers(dest="command")
    start_p = sub.add_parser("start", help="serve the app and open the browser")
    start_p.add_argument("--port", type=int, default=8000)
    start_p.add_argument("--no-browser", action="store_true")
    update_p = sub.add_parser("update", help="fetch new data since the last run")
    mode = update_p.add_mutually_exclusive_group()
    mode.add_argument(
        "--fundamentals",
        action="store_true",
        help="fetch Nifty 500 fundamentals instead of prices (run weekly)",
    )
    mode.add_argument(
        "--history", metavar="N", type=history_years, help="extend stored price history backwards"
    )
    args = parser.parse_args(argv)

    if args.fetch_universes is not None:
        if args.command is not None:
            parser.error("--fetch-universes is used without a command")
        with open_cli_store(load_cli_config().db_path) as con:
            set_fetch_universes(con, args.fetch_universes)
    elif args.command == "start":
        start(args.port, not args.no_browser)
    elif args.command == "update" and args.fundamentals:
        update_fundamentals()
    elif args.command == "update" and args.history is not None:
        update_history(args.history)
    elif args.command == "update":
        update()
    else:
        parser.error("specify a command or --fetch-universes")


if __name__ == "__main__":
    main()
