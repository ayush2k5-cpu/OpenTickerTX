from datetime import date

from fastapi import APIRouter
from pydantic import BaseModel

from opentickertx import news
from opentickertx.routes.deps import Con

router = APIRouter(prefix="/api/upcoming-events")


class UpcomingEvent(BaseModel):
    symbol: str
    name: str | None
    kind: str
    ex_date: date
    purpose: str


class UpcomingEvents(BaseModel):
    events: list[UpcomingEvent]
    failed: bool


@router.get("")
def list_upcoming_events(con: Con) -> UpcomingEvents:
    now = news._now()
    failed = not news.read_nse_if_stale(con, now)
    rows = news.upcoming(con, news.today_in_india(now))
    return UpcomingEvents(
        events=[
            UpcomingEvent(symbol=symbol, name=name, kind=kind, ex_date=ex_date, purpose=purpose)
            for symbol, name, kind, ex_date, purpose in rows
        ],
        failed=failed,
    )
