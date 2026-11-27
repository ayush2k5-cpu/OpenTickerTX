from fastapi import APIRouter

from opentickertx.routes import (
    health,
    market,
    refresh,
    screener,
    screens,
    settings,
    stocks,
    watchlist,
)

# One line per feature router; a new feature adds a module and an entry here.
ROUTERS: list[APIRouter] = [
    health.router,
    market.router,
    refresh.router,
    screener.router,
    screens.presets_router,
    screens.screens_router,
    settings.router,
    stocks.router,
    watchlist.router,
]
