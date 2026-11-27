from asyncio import to_thread
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from threading import Lock

import duckdb
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse

from opentickertx import __version__
from opentickertx.nse_source import NseMcpSource
from opentickertx.quotes import DelayedQuotes, utc_now
from opentickertx.refresh import Refresher
from opentickertx.routes import ROUTERS


def create_app(
    con: duckdb.DuckDBPyConnection,
    web_dist: Path | None = None,
    refresher: Refresher | None = None,
    *,
    quote_clock: Callable[[], datetime] = utc_now,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            yield
        finally:
            await to_thread(app.state.quotes.close)

    app = FastAPI(title="OpenTickerTX", version=__version__, lifespan=lifespan)
    app.state.con = con
    app.state.universe_lock = Lock()
    app.state.refresher = refresher or Refresher(con, NseMcpSource())
    app.state.quotes = DelayedQuotes(app.state.refresher.source, quote_clock)
    for router in ROUTERS:
        app.include_router(router)

    # Registered last so it never shadows a feature route.
    if web_dist and web_dist.is_dir():
        root = web_dist.resolve()

        @app.get("/api/{path:path}", include_in_schema=False)
        def api_not_found(path: str) -> JSONResponse:
            return JSONResponse({"detail": "Not Found"}, status_code=404)

        @app.get("/{path:path}", include_in_schema=False)
        def ui(path: str) -> FileResponse:
            candidate = (root / path).resolve()
            if candidate.is_file() and candidate.is_relative_to(root):
                return FileResponse(candidate)
            return FileResponse(root / "index.html")

    return app
