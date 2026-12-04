from fastapi import APIRouter

from opentickertx import __version__
from opentickertx.routes.deps import Con
from opentickertx.store import schema_version

router = APIRouter()


@router.get("/api/health")
def health(con: Con) -> dict:
    as_of = con.execute(
        # Share prices only: index rows can arrive on a day when no share price did.
        "SELECT max(date) FROM daily_bars ANTI JOIN"
        " (SELECT symbol FROM instruments WHERE is_index) USING (symbol)"
    ).fetchone()[0]
    return {
        "app_version": __version__,
        "schema_version": schema_version(con),
        "data_as_of": as_of.isoformat() if as_of else None,
    }
