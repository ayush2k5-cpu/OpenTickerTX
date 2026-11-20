from pathlib import Path

import duckdb
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from opentickertx import __version__
from opentickertx.store import schema_version


def create_app(con: duckdb.DuckDBPyConnection, web_dist: Path | None = None) -> FastAPI:
    app = FastAPI(title="OpenTickerTX", version=__version__)

    @app.get("/api/health")
    def health() -> dict:
        as_of = con.execute("SELECT max(date) FROM daily_bars").fetchone()[0]
        return {
            "app_version": __version__,
            "schema_version": schema_version(con),
            "data_as_of": as_of.isoformat() if as_of else None,
        }

    # Mounted last so it never shadows /api routes.
    if web_dist and web_dist.is_dir():
        app.mount("/", StaticFiles(directory=web_dist, html=True), name="ui")
    return app
