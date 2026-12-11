from fastapi import APIRouter

from opentickertx import __version__
from opentickertx.routes.deps import Con
from opentickertx.store import latest_share_date, schema_version

router = APIRouter()


@router.get("/api/health")
def health(con: Con) -> dict:
    as_of = latest_share_date(con)
    return {
        "app_version": __version__,
        "schema_version": schema_version(con),
        "data_as_of": as_of.isoformat() if as_of else None,
    }
