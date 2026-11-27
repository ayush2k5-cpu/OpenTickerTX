from dataclasses import asdict

from fastapi import APIRouter, HTTPException

from opentickertx.routes.deps import Con
from opentickertx.screener import (
    FIELDS,
    ScreenDefinition,
    ScreenError,
    list_universes,
    run_screen,
)

router = APIRouter(prefix="/api/screener")


@router.get("/fields")
def screener_fields() -> list[dict]:
    return [{k: v for k, v in asdict(f).items() if k != "sql"} for f in FIELDS]


@router.get("/universes")
def screener_universes(con: Con) -> list[dict]:
    return list_universes(con)


@router.post("/run")
def screener_run(con: Con, definition: ScreenDefinition) -> dict:
    try:
        return run_screen(con, definition)
    except ScreenError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
