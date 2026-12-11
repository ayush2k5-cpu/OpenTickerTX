"""AMFI's daily mutual fund NAV file, read into memory and never saved whole."""

import math
import threading
import time
from collections.abc import Callable
from datetime import date
from typing import NamedTuple
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

URL = "https://portal.amfiindia.com/spages/NAVAll.txt"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; OpenTickerTX)"}
TIMEOUT_SECONDS = 30
MAX_BYTES = 5_000_000
CACHE_SECONDS = 6 * 3600
MONTHS = {
    name: number
    for number, name in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1
    )
}


class AmfiError(Exception):
    """The NAV file could not be downloaded or holds no usable row."""


class Scheme(NamedTuple):
    isin: str
    name: str
    nav: float
    nav_date: date


class _SameHostRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlparse(newurl)
        if target.scheme != "https" or target.hostname != urlparse(req.full_url).hostname:
            raise URLError("redirect to another host refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url: str = URL) -> str:
    with build_opener(_SameHostRedirects).open(
        Request(url, headers=HEADERS), timeout=TIMEOUT_SECONDS
    ) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise AmfiError("The NAV file is larger than 5 MB")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _day(text: str) -> date | None:
    try:
        day, month, year = text.strip().split("-")
        return date(int(year), MONTHS[month.strip().casefold()[:3]], int(day))
    except (ValueError, KeyError):
        return None


def _nav(text: str) -> float | None:
    try:
        nav = float(text.strip().replace(",", ""))
    except ValueError:
        return None
    return nav if math.isfinite(nav) and nav > 0 else None


def parse(text: str) -> dict[str, Scheme]:
    """Every usable scheme by ISIN; a scheme with two ISINs is listed under both."""
    columns: dict[str, int] = {}
    isin_columns: list[int] = []
    result: dict[str, Scheme] = {}
    width = 0
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.split(";")]
        if not columns:
            names = [cell.casefold() for cell in cells]
            if {"scheme name", "net asset value", "date"} <= set(names):
                columns = {name: at for at, name in enumerate(names)}
                isin_columns = [at for at, name in enumerate(names) if name.startswith("isin")]
                width = len(cells)
            continue
        if len(cells) < width:  # blank line, section heading or fund house name
            continue
        isins = [cells[at].upper() for at in isin_columns if cells[at] not in ("", "-")]
        nav = _nav(cells[columns["net asset value"]])
        nav_date = _day(cells[columns["date"]])
        if not isins or nav is None or nav_date is None:
            continue
        parts = [cells[columns["scheme name"]]]
        parts += [cells[columns[key]] for key in ("plan", "option") if key in columns]
        name = " - ".join(part for part in parts if part)
        for isin in isins:
            kept = result.get(isin)
            if kept is None or nav_date >= kept.nav_date:
                result[isin] = Scheme(isin, name, nav, nav_date)
    if not columns:
        raise AmfiError("The NAV file has no header row")
    if not result:
        raise AmfiError("The NAV file has no usable row")
    return result


class Amfi:
    """The parsed file, kept for 6 hours. A failed download is never kept."""

    def __init__(
        self,
        fetch: Callable[[], str] = download,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._fetch = fetch
        self._clock = clock
        self._lock = threading.Lock()
        self._schemes: dict[str, Scheme] = {}
        self._at = 0.0

    def schemes(self) -> dict[str, Scheme]:
        with self._lock:
            now = self._clock()
            if not self._schemes or now - self._at >= CACHE_SECONDS:
                try:
                    schemes = parse(self._fetch())
                except AmfiError:
                    raise
                except Exception as exc:
                    raise AmfiError("The AMFI NAV file could not be read") from exc
                self._schemes, self._at = schemes, now
            return self._schemes
