"""NSE's daily closing price file: every share for one trading day in a single download."""

import csv
import io
import zipfile
from datetime import date
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from opentickertx.nse_source import _equity_rows, _valid_bar_rows
from opentickertx.source import Bar

URL = "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{:%Y%m%d}_F_0000.csv.zip"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; OpenTickerTX)"}
TIMEOUT_SECONDS = 30
# A day's file is about 200 KB zipped and under 1 MB open.
MAX_BYTES = 20_000_000


def _download(url: str) -> bytes:
    with urlopen(Request(url, headers=HEADERS), timeout=TIMEOUT_SECONDS) as response:
        return response.read(MAX_BYTES)


def _number(text: str | None) -> float | None:
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def parse(data: bytes, day: date) -> list[Bar]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        with archive.open(archive.namelist()[0]) as file:
            table = list(csv.DictReader(io.StringIO(file.read(MAX_BYTES).decode("utf-8-sig"))))
    rows = [
        {
            "symbol": r["TckrSymb"],
            "series": r["SctySrs"],
            "date": r["TradDt"],
            "open": _number(r["OpnPric"]),
            "high": _number(r["HghPric"]),
            "low": _number(r["LwPric"]),
            "close": _number(r["ClsPric"]),
            "prev_close": _number(r["PrvsClsgPric"]),
            "volume": _number(r["TtlTradgVol"]),
            "turnover": _number(r["TtlTrfVal"]),
            "trades": _number(r["TtlNbOfTxsExctd"]),
        }
        for r in table
    ]
    return [
        Bar(
            symbol=r["symbol"],
            date=traded,
            open=r["open"],
            high=r["high"],
            low=r["low"],
            close=r["close"],
            prev_close=r["prev_close"],
            volume=int(volume),
            turnover=r["turnover"],
            trades=None if r["trades"] is None else int(r["trades"]),
        )
        for r, traded, volume in _valid_bar_rows(_equity_rows(rows))
        if traded == day
    ]


def fetch_day(day: date, download=_download) -> list[Bar] | None:
    """Share bars for one day, or None when NSE has no file for it (holiday or not out yet)."""
    try:
        data = download(URL.format(day))
    except HTTPError as e:
        if e.code == 404:
            return None
        raise
    return parse(data, day)
