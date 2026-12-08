import os
from asyncio import to_thread
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path, PureWindowsPath
from re import fullmatch
from threading import Lock

import duckdb
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from opentickertx import __version__
from opentickertx.amfi import Amfi
from opentickertx.bhavcopy import fetch_day
from opentickertx.nse_source import NseMcpSource
from opentickertx.quotes import DelayedQuotes, utc_now
from opentickertx.refresh import Refresher
from opentickertx.routes import ROUTERS
from opentickertx.yahoo_funds import yahoo_is_fund
from opentickertx.yahoo_index import yahoo_index_bars
from opentickertx.yahoo_shares import yahoo_share_bars
from opentickertx.zerodha import Zerodha, hide_callback_from_access_log

LOCAL_HOSTS = ["127.0.0.1", "localhost"]
DEV_ORIGINS = {"http://localhost:5173", "http://127.0.0.1:5173"}
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self'; font-src 'self'; object-src 'none'; "
        "base-uri 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}
DEVICE_NAMES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
DEVICE_NAMES |= {f"{port}{n}" for port in ("COM", "LPT") for n in "123456789¹²³"}


def is_plain_relative_path(path: str) -> bool:
    """True when no part of the path can name a network host, a drive or a Windows device."""
    asked = PureWindowsPath(path)
    return not asked.anchor and not any(
        part == ".." or ":" in part or part.split(".")[0].rstrip(" ").upper() in DEVICE_NAMES
        for part in asked.parts
    )


def create_app(
    con: duckdb.DuckDBPyConnection,
    web_dist: Path | None = None,
    refresher: Refresher | None = None,
    *,
    quote_clock: Callable[[], datetime] = utc_now,
    amfi: Amfi | None = None,
    zerodha: Zerodha | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            yield
        finally:
            await to_thread(app.state.quotes.close)

    # The Vite dev server is trusted only when a contributor asks for it.
    dev_origins = DEV_ORIGINS if os.environ.get("OPENTICKERTX_DEV") == "1" else set()
    app = FastAPI(
        title="OpenTickerTX",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,  # the docs pages load CDN scripts that the CSP blocks
        redoc_url=None,
    )
    # Local app: refuse other Host names, so a web page cannot reach the API by DNS rebinding.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=LOCAL_HOSTS)

    @app.middleware("http")
    async def refuse_cross_site_writes(request: Request, call_next):
        # A web page open in the same browser must not be able to start a refresh or change data.
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if "cross-site" in request.headers.getlist("sec-fetch-site"):
                return JSONResponse({"detail": "Cross-site request refused"}, status_code=403)

            origins = request.headers.getlist("origin")
            if origins:
                origin = origins[0].lower()
                host = request.headers.get("host", "").lower()
                if (
                    len(origins) != 1
                    or not fullmatch(r"http://(?:localhost|127\.0\.0\.1)(?::[0-9]{1,5})?", origin)
                    or (origin != f"http://{host}" and origin not in dev_origins)
                ):
                    return JSONResponse({"detail": "Cross-site request refused"}, status_code=403)
        return await call_next(request)

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response

    @app.exception_handler(Exception)
    async def internal_server_error(request: Request, exc: Exception):
        return PlainTextResponse("Internal Server Error", status_code=500, headers=SECURITY_HEADERS)

    app.state.con = con
    app.state.universe_lock = Lock()
    app.state.refresher = refresher or Refresher(
        con,
        NseMcpSource(older_index=yahoo_index_bars),
        fund_check=yahoo_is_fund,
        share_history=yahoo_share_bars,
        day_file=fetch_day,
    )
    app.state.quotes = DelayedQuotes(app.state.refresher.source, quote_clock)
    app.state.amfi = amfi or Amfi()
    # With no file given the key stays in memory only.
    app.state.zerodha = zerodha or Zerodha()
    hide_callback_from_access_log()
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
            # Check the text first: on Windows, resolving a network path contacts that host.
            if is_plain_relative_path(path):
                try:
                    candidate = (root / path).resolve()
                    if candidate.is_relative_to(root) and candidate.is_file():
                        return FileResponse(candidate)
                except (ValueError, OSError):
                    pass
            return FileResponse(root / "index.html")

    return app
