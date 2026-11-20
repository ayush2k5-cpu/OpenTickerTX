from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/api/refresh/status")
def refresh_status(request: Request) -> dict:
    return request.app.state.refresher.status()


@router.post("/api/refresh")
def refresh_now(request: Request) -> dict:
    refresher = request.app.state.refresher
    started = refresher.start_background()
    return {"started": started, **refresher.status()}
