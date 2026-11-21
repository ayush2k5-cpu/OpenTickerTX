import argparse
import shutil
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn

from opentickertx.api import create_app
from opentickertx.config import Config, load_config
from opentickertx.nse_source import NseMcpSource
from opentickertx.refresh import Refresher
from opentickertx.store import open_store
from opentickertx.universes import refresh_universes

HOST = "127.0.0.1"
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


def ensure_ui_built() -> Path:
    dist = WEB_DIR / "dist"
    if (dist / "index.html").is_file():
        return dist
    npm = shutil.which("npm")
    if npm is None:
        sys.exit(
            "No built UI found and npm (Node.js) is not installed. "
            "Install Node.js, then run start again."
        )
    print("Building the UI (first run only)...")
    for step in (["install"], ["run", "build"]):
        if subprocess.run([npm, *step], cwd=WEB_DIR).returncode != 0:
            sys.exit(f"UI build failed at 'npm {' '.join(step)}'.")
    return dist


def make_refresher(config: Config, con) -> Refresher:
    return Refresher(con, NseMcpSource(), config.backfill_years, config.workers)


def load_universes(con) -> None:
    """Index members and company names; a failure keeps the old data and never stops the app."""
    try:
        counts = refresh_universes(con)
        print("Index members loaded: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    except Exception as e:
        print(f"Could not load index members ({e}). The 'all' and watchlist universes still work.")


def start(port: int, open_browser: bool) -> None:
    config = load_config()
    dist = ensure_ui_built()
    con = open_store(config.db_path)
    refresher = make_refresher(config, con)
    if refresher.needs_backfill():
        print("Fetching price history in the background. The app stays usable meanwhile.")
        refresher.start_background()
    if not con.execute("SELECT count(*) FROM index_members").fetchone()[0]:
        threading.Thread(target=load_universes, args=(con.cursor(),), daemon=True).start()
    url = f"http://{HOST}:{port}/"
    if open_browser:
        threading.Timer(1.0, webbrowser.open, args=[url]).start()
    print(f"Data folder: {config.data_dir}\nServing {url}")
    uvicorn.run(create_app(con, dist, refresher), host=HOST, port=port)


def update() -> None:
    config = load_config()
    con = open_store(config.db_path)
    refresher = make_refresher(config, con)
    if not refresher.run():
        error = refresher.status()["last_error"]
        sys.exit(f"Update failed: {error}\nYour existing data was kept.")
    load_universes(con)
    print("Update finished.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="opentickertx")
    sub = parser.add_subparsers(dest="command", required=True)
    start_p = sub.add_parser("start", help="serve the app and open the browser")
    start_p.add_argument("--port", type=int, default=8000)
    start_p.add_argument("--no-browser", action="store_true")
    sub.add_parser("update", help="fetch new data since the last run")
    args = parser.parse_args(argv)

    if args.command == "start":
        start(args.port, not args.no_browser)
    else:
        update()


if __name__ == "__main__":
    main()
