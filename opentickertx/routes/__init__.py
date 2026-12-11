from fastapi import APIRouter

from opentickertx.routes import (
    backtest,
    funds,
    health,
    market,
    news,
    portfolio,
    portfolio_import,
    refresh,
    screener,
    screens,
    sector_heatmap,
    settings,
    statements,
    stocks,
    upcoming_events,
    watchlist,
    zerodha,
)

# One line per feature router; a new feature adds a module and an entry here.
ROUTERS: list[APIRouter] = [
    backtest.router,
    funds.router,
    health.router,
    market.router,
    news.router,
    portfolio.router,
    portfolio_import.router,
    refresh.router,
    screener.router,
    screens.presets_router,
    screens.screens_router,
    sector_heatmap.router,
    settings.router,
    statements.router,
    stocks.router,
    upcoming_events.router,
    watchlist.router,
    zerodha.router,
]
