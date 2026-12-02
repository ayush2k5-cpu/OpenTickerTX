from fastapi import APIRouter

from opentickertx.routes import (
    backtest,
    health,
    market,
    portfolio,
    portfolio_import,
    refresh,
    screener,
    screens,
    settings,
    stocks,
    watchlist,
)

# One line per feature router; a new feature adds a module and an entry here.
ROUTERS: list[APIRouter] = [
    backtest.router,
    health.router,
    market.router,
    portfolio.router,
    portfolio_import.router,
    refresh.router,
    screener.router,
    screens.presets_router,
    screens.screens_router,
    settings.router,
    stocks.router,
    watchlist.router,
]
