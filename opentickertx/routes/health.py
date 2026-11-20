from fastapi import APIRouter

from opentickertx import __version__
from opentickertx.routes.deps import Con
from opentickertx.store import schema_version

router = APIRouter()


@router.get("/api/health")
def health(con: Con) -> dict:
    as_of = con.execute("SELECT max(date) FROM daily_bars").fetchone()[0]
    return {
        "app_version": __version__,
        "schema_version": schema_version(con),
        "data_as_of": as_of.isoformat() if as_of else None,
    }
