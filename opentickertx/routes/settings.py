import logging

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict

from opentickertx.routes.deps import Con
from opentickertx.settings import FetchUniverses, get_fetch_universes, set_fetch_universes
from opentickertx.universes import refresh_universes

router = APIRouter(prefix="/api/settings")
logger = logging.getLogger(__name__)


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fetch_universes: FetchUniverses


class SettingsUpdate(Settings):
    load_error: str | None = None


@router.get("")
def get_settings(con: Con) -> Settings:
    return Settings(fetch_universes=get_fetch_universes(con))


@router.put("", response_model_exclude_none=True)
def put_settings(settings: Settings, con: Con, request: Request) -> SettingsUpdate:
    value = settings.fetch_universes
    result = SettingsUpdate(fetch_universes=value)
    with request.app.state.universe_lock:
        set_fetch_universes(con, value)
        if value == "on":
            try:
                refresh_universes(con)
            except Exception:
                logger.exception("Could not load index members")
                result.load_error = "Could not load index members. Existing members were kept."
    return result
