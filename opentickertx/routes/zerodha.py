import re
from typing import Annotated

from fastapi import APIRouter, Body, HTTPException, Query, Response
from fastapi.responses import RedirectResponse

from opentickertx.routes.deps import ZerodhaDep
from opentickertx.zerodha import BadLogin, KiteError

router = APIRouter(prefix="/api/zerodha")

CREDENTIAL = re.compile(r"[A-Za-z0-9]{1,64}")
NO_STORE = {"Cache-Control": "no-store"}


def _text(payload: dict, name: str) -> str:
    # Read by hand: FastAPI's own 422 reply would send the secret back inside it.
    value = payload.get(name)
    if not isinstance(value, str) or not CREDENTIAL.fullmatch(value.strip()):
        raise HTTPException(status_code=422, detail=f"Enter a valid {name.replace('_', ' ')}")
    return value.strip()


@router.get("")
def get_status(zerodha: ZerodhaDep) -> dict:
    return {"state": zerodha.state()}


@router.put("/key", status_code=204)
def save_key(zerodha: ZerodhaDep, payload: Annotated[dict, Body()]) -> Response:
    zerodha.save_key(_text(payload, "api_key"), _text(payload, "api_secret"))
    return Response(status_code=204)


@router.delete("/key", status_code=204)
def remove_key(zerodha: ZerodhaDep) -> Response:
    zerodha.remove_key()
    return Response(status_code=204)


@router.get("/login")
def login(zerodha: ZerodhaDep) -> RedirectResponse:
    # The key is part of Kite's login address, so it reaches the browser only as this redirect.
    url = zerodha.login_url()
    if url is None:
        raise HTTPException(status_code=409, detail="Save your API key and secret first")
    return RedirectResponse(url, status_code=303, headers=NO_STORE)


@router.get("/callback")
def callback(
    zerodha: ZerodhaDep,
    state: Annotated[str, Query()] = "",
    request_token: Annotated[str, Query()] = "",
    status: Annotated[str, Query()] = "",
) -> RedirectResponse:
    try:
        # A cancelled login still spends the value, then fails on the empty token.
        zerodha.finish_login(state, request_token if status in ("", "success") else "")
    except BadLogin:
        raise HTTPException(
            status_code=400, detail="This login link is not valid. Connect again from Portfolio."
        ) from None
    except KiteError:
        return RedirectResponse("/portfolio?zerodha=failed", status_code=303, headers=NO_STORE)
    return RedirectResponse("/portfolio?zerodha=connected", status_code=303, headers=NO_STORE)


@router.post("/token", status_code=204)
def paste_token(zerodha: ZerodhaDep, payload: Annotated[dict, Body()]) -> Response:
    token = payload.get("request_token")
    if not isinstance(token, str) or not CREDENTIAL.fullmatch(token.strip()):
        raise HTTPException(status_code=422, detail="Enter the request token")
    try:
        zerodha.exchange(token.strip())
    except KiteError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    return Response(status_code=204)


@router.post("/disconnect", status_code=204)
def disconnect(zerodha: ZerodhaDep) -> Response:
    zerodha.disconnect()
    return Response(status_code=204)
