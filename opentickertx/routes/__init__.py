from fastapi import APIRouter

from opentickertx.routes import health, refresh, stocks, watchlist

# One line per feature router; a new feature adds a module and an entry here.
ROUTERS: list[APIRouter] = [
    health.router,
    refresh.router,
    stocks.router,
    watchlist.router,
]
