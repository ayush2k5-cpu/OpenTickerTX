from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from opentickertx.refresh import MAX_YEARS

router = APIRouter()


class HistoryDownload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    years: int = Field(strict=True, ge=1, le=MAX_YEARS)


@router.get("/api/refresh/status")
def refresh_status(request: Request) -> dict:
    return request.app.state.refresher.status()


@router.post("/api/refresh")
def refresh_now(request: Request) -> dict:
    refresher = request.app.state.refresher
    started = refresher.start_background()
    return {"started": started, **refresher.status()}


@router.post("/api/refresh/history")
def refresh_history(download: HistoryDownload, request: Request) -> dict:
    refresher = request.app.state.refresher
    started = refresher.start_background(history_years=download.years)
    return {"started": started, **refresher.status()}
