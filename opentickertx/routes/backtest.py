from threading import Lock
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException

from opentickertx.backtest import BacktestError, run_backtest
from opentickertx.routes.deps import Con

router = APIRouter(prefix="/api/backtest")
_backtest_lock = Lock()


@router.post("")
def backtest(con: Con, definition: Annotated[Any, Body()] = None) -> dict:
    if not _backtest_lock.acquire(blocking=False):
        raise HTTPException(
            status_code=409, detail="A backtest is already running. Try again when it finishes."
        )
    try:
        return run_backtest(con, definition)
    except BacktestError as e:
        raise HTTPException(status_code=422, detail=e.detail) from e
    finally:
        _backtest_lock.release()
