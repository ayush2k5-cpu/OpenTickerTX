from fastapi import APIRouter

from opentickertx.routes import health

# One line per feature router; a new feature adds a module and an entry here.
ROUTERS: list[APIRouter] = [
    health.router,
]
