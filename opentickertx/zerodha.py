"""Live Zerodha holdings through the user's own Kite Connect app. Nothing from Kite is saved."""

import hashlib
import hmac
import json
import logging
import math
import os
import re
import secrets
import threading
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from opentickertx.source import IST

LOGIN_URL = "https://kite.zerodha.com/connect/login"
API_URL = "https://api.kite.trade"
LIVE_ACCOUNT = "Zerodha (live)"
CALLBACK_PATH = "/api/zerodha/callback"
TIMEOUT_SECONDS = 15
MAX_BYTES = 5_000_000
LIVE_SECONDS = 300
LOGIN_SECONDS = 600
TOKEN_ENDS_AT_HOUR = 6
CODE = re.compile(r"[A-Za-z0-9]{1,64}")

# (method, url, headers, form fields) -> (HTTP status, decoded JSON). Tests replace it.
Http = Callable[[str, str, dict[str, str], dict[str, str] | None], tuple[int, object]]


class KiteError(Exception):
    """Kite could not be read. The message never holds a key, secret or token."""


class TokenRefused(KiteError):
    """Kite no longer accepts the access token."""


class BadLogin(Exception):
    """The login callback did not carry the one-time value this app issued."""


class LiveShare(NamedTuple):
    isin: str
    symbol: str
    quantity: float
    average_price: float
    last_price: float | None
    day_change_pct: float | None


class LiveFund(NamedTuple):
    isin: str
    name: str
    quantity: float
    average_price: float
    nav: float | None
    nav_date: date | None


class Live(NamedTuple):
    shares: list[LiveShare]
    funds: list[LiveFund]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def kite_http(
    method: str, url: str, headers: dict[str, str], form: dict[str, str] | None
) -> tuple[int, object]:
    data = urlencode(form).encode() if form is not None else None
    request = Request(url, data=data, headers=headers, method=method)
    try:
        with build_opener(_NoRedirect).open(request, timeout=TIMEOUT_SECONDS) as response:
            status, raw = response.status, response.read(MAX_BYTES + 1)
    except HTTPError as exc:
        status, raw = exc.code, exc.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise KiteError("Kite sent too much data")
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, None


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) else None


def _positive(value: object) -> float | None:
    number = _number(value)
    return number if number is not None and number > 0 else None


def _day(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def parse_shares(rows: object) -> list[LiveShare]:
    """Kite's equity holdings, one line per ISIN with a weighted average price."""
    merged: dict[str, list] = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        isin = str(row.get("isin") or "").strip().upper()
        # Our reading of Kite's field names: held, settling and pledged units all count.
        quantity = sum(
            _positive(row.get(key)) or 0.0
            for key in ("quantity", "t1_quantity", "collateral_quantity")
        )
        average = _positive(row.get("average_price"))
        if not isin or quantity <= 0 or average is None:
            continue
        kept = merged.setdefault(
            isin,
            [
                str(row.get("tradingsymbol") or isin),
                0.0,
                0.0,
                _positive(row.get("last_price")),
                _number(row.get("day_change_percentage")),
            ],
        )
        kept[1] += quantity
        kept[2] += quantity * average
    return [
        LiveShare(isin, symbol, quantity, invested / quantity, last, change)
        for isin, (symbol, quantity, invested, last, change) in merged.items()
    ]


def parse_funds(rows: object) -> list[LiveFund]:
    """Kite's mutual fund holdings; the ISIN is the trading symbol. One line per ISIN."""
    merged: dict[str, list] = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        isin = str(row.get("tradingsymbol") or "").strip().upper()
        quantity = _positive(row.get("quantity"))
        average = _positive(row.get("average_price"))
        if not isin or quantity is None or average is None:
            continue
        kept = merged.setdefault(
            isin,
            [
                str(row.get("fund") or isin),
                0.0,
                0.0,
                _positive(row.get("last_price")),
                _day(row.get("last_price_date")),
            ],
        )
        kept[1] += quantity
        kept[2] += quantity * average
    return [
        LiveFund(isin, name, quantity, invested / quantity, nav, nav_date)
        for isin, (name, quantity, invested, nav, nav_date) in merged.items()
    ]


def token_ends_at(obtained: datetime) -> datetime:
    """Kite ends an access token at 6 AM India time on the next day.

    Should Kite refuse it sooner, the refusal drops the token.
    """
    next_day = obtained.astimezone(IST) + timedelta(days=1)
    return next_day.replace(hour=TOKEN_ENDS_AT_HOUR, minute=0, second=0, microsecond=0)


class Zerodha:
    """The key, secret and token live in one local file, or in memory when no path is given."""

    def __init__(
        self,
        path: Path | None = None,
        http: Http = kite_http,
        now: Callable[[], datetime] = lambda: datetime.now(IST),
        clock: Callable[[], float] = time.monotonic,
    ):
        self._path = path
        self._http = http
        self._now = now
        self._clock = clock
        self._lock = threading.RLock()
        self._login: tuple[str, float] | None = None
        self._live: tuple[float, Live] | None = None
        self._saved = self._read()

    def _read(self) -> dict[str, str]:
        if self._path is None or not self._path.is_file():
            return {}
        try:
            saved = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(saved, dict) or not all(isinstance(v, str) for v in saved.values()):
            return {}
        return saved if saved.get("api_key") and saved.get("api_secret") else {}

    def _store(self) -> None:
        path = self._path
        if path is None:
            return
        if not self._saved:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            json.dump(self._saved, file)
        os.replace(temporary, path)

    def _token_live(self) -> bool:
        if not self._saved.get("access_token"):
            return False
        try:
            obtained = datetime.fromisoformat(self._saved.get("obtained_at", ""))
        except ValueError:
            return False
        return obtained.tzinfo is not None and self._now() < token_ends_at(obtained)

    def state(self) -> str:
        """no_key, off (key saved, not connected), live or expired."""
        with self._lock:
            if not self._saved:
                return "no_key"
            if not self._saved.get("access_token"):
                return "off"
            return "live" if self._token_live() else "expired"

    def _kite(
        self,
        method: str,
        path: str,
        token: bool,
        form: dict | None = None,
        saved: dict[str, str] | None = None,
    ) -> object:
        headers = {"X-Kite-Version": "3"}
        if token:
            saved = saved or self._saved
            headers["Authorization"] = f"token {saved['api_key']}:{saved['access_token']}"
        try:
            status, body = self._http(method, API_URL + path, headers, form)
        except KiteError:
            raise
        except Exception:
            raise KiteError("Kite could not be reached") from None
        if not isinstance(body, dict):
            raise KiteError(f"Kite sent an unreadable reply (HTTP {status})")
        if status == 403 and body.get("error_type") == "TokenException":
            raise TokenRefused("Kite no longer accepts the login")
        if status != 200 or body.get("status") != "success":
            raise KiteError(f"Kite refused the request (HTTP {status})")
        return body.get("data")

    def _newer_login(self, before: dict[str, str]) -> bool:
        """True if another call saved a token after `before` was copied. Call with the lock."""
        return self._saved.get("access_token") not in (None, before.get("access_token"))

    def save_key(self, api_key: str, api_secret: str) -> None:
        while True:
            with self._lock:
                before = dict(self._saved)
            self._logout_quietly(before)
            with self._lock:
                if self._newer_login(before):
                    continue  # that token belongs to the old key: log it out too
                self._saved = {"api_key": api_key, "api_secret": api_secret}
                self._login = self._live = None
                self._store()
                return

    def remove_key(self) -> None:
        with self._lock:
            before = dict(self._saved)
        self._logout_quietly(before)
        with self._lock:
            if self._newer_login(before):
                return
            self._saved = {}
            self._login = self._live = None
            self._store()

    def login_url(self) -> str | None:
        """The Kite login address, with a fresh one-time value that only the callback accepts."""
        with self._lock:
            if not self._saved:
                return None
            nonce = secrets.token_urlsafe(32)
            self._login = (nonce, self._clock() + LOGIN_SECONDS)
            query = {
                "v": "3",
                "api_key": self._saved["api_key"],
                "redirect_params": urlencode({"state": nonce}),
            }
            return f"{LOGIN_URL}?{urlencode(query)}"

    def finish_login(self, state: str, request_token: str) -> None:
        """Callback: the one-time value is spent whether or not it matches."""
        with self._lock:
            pending, self._login = self._login, None
            if (
                pending is None
                or self._clock() > pending[1]
                or not hmac.compare_digest(pending[0].encode(), state.encode())
            ):
                raise BadLogin
        self.exchange(request_token)

    def exchange(self, request_token: str) -> None:
        """Trade a request token for the day's access token and keep it in the local file."""
        if not CODE.fullmatch(request_token):
            raise KiteError("That is not a request token")
        with self._lock:
            if not self._saved:
                raise KiteError("Save your API key first")
            key, secret = self._saved["api_key"], self._saved["api_secret"]
            checksum = hashlib.sha256((key + request_token + secret).encode()).hexdigest()
            data = self._kite(
                "POST",
                "/session/token",
                False,
                {"api_key": key, "request_token": request_token, "checksum": checksum},
            )
            token = data.get("access_token") if isinstance(data, dict) else None
            if not isinstance(token, str) or not token:
                raise KiteError("Kite sent no access token")
            self._saved = {
                "api_key": key,
                "api_secret": secret,
                "access_token": token,
                "obtained_at": self._now().isoformat(),
            }
            self._live = None
            self._store()

    def _drop_token(self) -> None:
        self._saved = {k: v for k, v in self._saved.items() if k in ("api_key", "api_secret")}
        self._live = None
        self._store()

    def _logout_quietly(self, saved: dict[str, str]) -> None:
        """Call without the lock: Kite can be slow."""
        if not saved.get("access_token"):
            return
        query = urlencode({"api_key": saved["api_key"], "access_token": saved["access_token"]})
        try:
            self._kite("DELETE", f"/session/token?{query}", False)
        except KiteError:
            pass

    def disconnect(self) -> None:
        with self._lock:
            before = dict(self._saved)
        self._logout_quietly(before)
        with self._lock:
            if not self._newer_login(before):
                self._drop_token()

    def live(self) -> tuple[str, Live | None]:
        """(live, holdings) while linked; otherwise no_key, off, expired or unavailable, None."""
        while True:
            with self._lock:
                state = self.state()
                if state != "live":
                    return state, None
                if self._live is not None and self._clock() - self._live[0] < LIVE_SECONDS:
                    return "live", self._live[1]
                before = dict(self._saved)
            try:
                shares = self._kite("GET", "/portfolio/holdings", True, saved=before)
                funds = self._kite("GET", "/mf/holdings", True, saved=before)
            except TokenRefused:
                with self._lock:
                    if self._saved != before:
                        continue
                    self._drop_token()
                return "expired", None
            except KiteError as exc:
                logging.getLogger(__name__).warning("Zerodha holdings not read: %s", exc)
                return "unavailable", None
            with self._lock:
                if self._saved != before:
                    continue
                fresh = self._live
                if fresh is not None and self._clock() - fresh[0] < LIVE_SECONDS:
                    return "live", fresh[1]
                self._live = (self._clock(), Live(parse_shares(shares), parse_funds(funds)))
                return "live", self._live[1]


class _HideCallback(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return CALLBACK_PATH not in record.getMessage()


def hide_callback_from_access_log() -> None:
    """The callback's address holds the request token, so the access log never gets it."""
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, _HideCallback) for f in access.filters):
        access.addFilter(_HideCallback())
