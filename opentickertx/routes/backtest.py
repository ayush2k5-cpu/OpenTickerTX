from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException

from opentickertx.backtest import BacktestError, run_backtest
from opentickertx.routes.deps import Con

router = APIRouter(prefix="/api/backtest")


@router.post("")
def backtest(con: Con, definition: Annotated[Any, Body()] = None) -> dict:
    try:
        return run_backtest(con, definition)
    except BacktestError as e:
        raise HTTPException(status_code=422, detail=e.detail) from e
