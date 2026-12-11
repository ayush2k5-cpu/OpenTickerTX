"""NSE filings, Google News headlines and upcoming ex-dates, kept in news_items and upcoming_events.

Only headline, publisher, date and link are stored. Nothing here touches prices or adjustments.
"""

import logging
import re
import threading
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree
from xml.parsers import expat

import duckdb

from opentickertx.source import IST

FILINGS_URL = "https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml"
EVENTS_URL = "https://nsearchives.nseindia.com/content/RSS/Corporate_action.xml"
GOOGLE_URL = "https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; OpenTickerTX)"}
TIMEOUT_SECONDS = 20
MAX_BYTES = 5_000_000
MAX_ITEMS = 500
CACHE = timedelta(hours=1)
KEEP = timedelta(days=30)
HOURLY_SECONDS = 3600
FETCH_LIMIT = 20
HIDDEN = (
    "price target",
    "target price",
    "share price target",
    "share price prediction",
    "share price forecast",
)
NO_NAME_NOTE = "No company name is stored for this stock, so its news cannot be searched."
logger = logging.getLogger(__name__)
# One NSE read at a time, whether the hourly job or a page asked for it.
nse_lock = threading.Lock()


class FeedError(Exception):
    pass


class _SameHostRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urlparse(req.full_url), urlparse(newurl)
        if new.scheme != "https" or new.hostname != old.hostname:
            raise FeedError("Feed redirected to another host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_feed(url: str, opener=None) -> bytes:
    """The feed body. HTTPS only, no redirect to another host, at most MAX_BYTES."""
    if urlparse(url).scheme != "https":
        raise FeedError("Feeds are read over HTTPS only")
    opener = opener or build_opener(_SameHostRedirect)
    with opener.open(Request(url, headers=HEADERS), timeout=TIMEOUT_SECONDS) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise FeedError("Feed is larger than the size limit")
    return data


def _refuse_dtd(*_args) -> None:
    raise FeedError("Feed declares a DTD")


def parse_feed(data: bytes) -> list[ElementTree.Element]:
    """The feed's items. A feed that declares a DTD is refused."""
    try:
        # Ask the XML parser itself: a byte search misses a DTD written in UTF-16.
        checker = expat.ParserCreate()
        checker.StartDoctypeDeclHandler = _refuse_dtd
        checker.Parse(data, True)
        root = ElementTree.fromstring(data)
    except (ElementTree.ParseError, expat.ExpatError, ValueError, LookupError) as e:
        raise FeedError(f"Feed is not valid XML: {e}") from e
    return root.findall(".//item")[:MAX_ITEMS]


def _text(item: ElementTree.Element, tag: str) -> str:
    return (item.findtext(tag) or "").strip()


def is_hidden(headline: str) -> bool:
    lowered = headline.lower()
    return any(phrase in lowered for phrase in HIDDEN)


def normalise_name(name: str) -> str:
    """Lower case letters and digits only, without a trailing Limited or Ltd."""
    name = re.sub(r"\s+(limited|ltd\.?)\s*$", "", name.strip(), flags=re.IGNORECASE)
    return re.sub(r"[^a-z0-9]", "", name.lower())


def search_name(name: str | None) -> str | None:
    cleaned = re.sub(r"\s+(limited|ltd\.?)\s*$", "", (name or "").strip(), flags=re.IGNORECASE)
    return cleaned.strip() or None


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def today_in_india(now: datetime) -> date:
    return now.replace(tzinfo=UTC).astimezone(IST).date()


def _stocks(con: duckdb.DuckDBPyConnection) -> tuple[set[str], dict[str, list[str]]]:
    symbols: set[str] = set()
    names: dict[str, list[str]] = {}
    for symbol, name in con.execute(
        "SELECT symbol, name FROM instruments WHERE NOT coalesce(is_index, false)"
    ).fetchall():
        symbols.add(symbol)
        if name and normalise_name(name):
            names.setdefault(normalise_name(name), []).append(symbol)
    return symbols, names


def _https(link: str) -> bool:
    return urlparse(link).scheme == "https"


def _stamp(con: duckdb.DuckDBPyConnection, scope: str, now: datetime) -> None:
    con.execute(
        "INSERT INTO news_fetches VALUES (?, ?)"
        " ON CONFLICT (scope) DO UPDATE SET fetched_at = excluded.fetched_at",
        [scope, now],
    )


def is_stale(con: duckdb.DuckDBPyConnection, scope: str, now: datetime) -> bool:
    row = con.execute("SELECT fetched_at FROM news_fetches WHERE scope = ?", [scope]).fetchone()
    return row is None or now - row[0] >= CACHE


def prune(con: duckdb.DuckDBPyConnection, now: datetime) -> None:
    con.execute("DELETE FROM news_items WHERE published_at < ?", [now - KEEP])
    con.execute("DELETE FROM upcoming_events WHERE ex_date < ?", [today_in_india(now)])


def _store_item(
    con: duckdb.DuckDBPyConnection,
    symbol: str,
    kind: str,
    headline: str,
    publisher: str,
    link: str,
    published: datetime,
    now: datetime,
) -> None:
    if (
        not headline
        or not _https(link)
        or is_hidden(headline)
        or published < now - KEEP
        or published > now + timedelta(days=1)
    ):
        return
    con.execute(
        "INSERT INTO news_items VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (symbol, link) DO NOTHING",
        [symbol, kind, headline[:300], publisher[:100], link, published],
    )


def _ist_naive_to_utc(text: str) -> datetime | None:
    try:
        local = datetime.strptime(text, "%d-%b-%Y %H:%M:%S").replace(tzinfo=IST)
    except ValueError:
        return None
    return local.astimezone(UTC).replace(tzinfo=None)


def refresh_filings(con: duckdb.DuckDBPyConnection, now: datetime | None = None) -> int:
    """Read NSE's announcements feed and store the ones that match a stock. Returns rows seen."""
    now = now or _now()
    items = parse_feed(fetch_feed(FILINGS_URL))
    symbols, names = _stocks(con)
    stored = 0
    for item in items:
        link = _text(item, "link")
        if not link or not _https(link):
            continue
        matched: list[str] = []
        prefix = urlparse(link).path.rsplit("/", 1)[-1].split("_", 1)[0]
        if prefix in symbols:
            matched = [prefix]
        else:
            matched = names.get(normalise_name(_text(item, "title")), [])
        published = _ist_naive_to_utc(_text(item, "pubDate"))
        if not matched or published is None:
            continue
        description = _text(item, "description")
        subject = (
            description.rsplit("|SUBJECT:", 1)[1].strip() if "|SUBJECT:" in description else ""
        )
        headline = subject or description.split("|", 1)[0].strip()
        for symbol in matched:
            _store_item(con, symbol, "filing", headline, "NSE", link, published, now)
            stored += 1
    prune(con, now)
    _stamp(con, "nse_filings", now)
    return stored


def event_kind(purpose: str) -> str:
    lowered = purpose.lower()
    if "split" in lowered or "sub-division" in lowered or "sub division" in lowered:
        return "split"
    if "bonus" in lowered:
        return "bonus"
    if "dividend" in lowered:
        return "dividend"
    return "other"


EVENT_TITLE = re.compile(r"^(.*?)\s*-\s*Ex-Date:\s*(\d{1,2}-[A-Za-z]{3}-\d{4})\s*$")


def refresh_events(con: duckdb.DuckDBPyConnection, now: datetime | None = None) -> int:
    """Read NSE's corporate actions feed and store future ex-dates for matched stocks."""
    now = now or _now()
    today = today_in_india(now)
    items = parse_feed(fetch_feed(EVENTS_URL))
    _, names = _stocks(con)
    stored = 0
    for item in items:
        found = EVENT_TITLE.match(_text(item, "title"))
        if not found:
            continue
        try:
            ex_date = datetime.strptime(found.group(2), "%d-%b-%Y").date()
        except ValueError:
            continue
        description = _text(item, "description")
        purpose = description.split("|PURPOSE:", 1)[1].strip() if "|PURPOSE:" in description else ""
        if ex_date < today or not purpose:
            continue
        for symbol in names.get(normalise_name(found.group(1)), []):
            con.execute(
                "INSERT INTO upcoming_events VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT (symbol, ex_date, purpose) DO UPDATE SET fetched_at = ?",
                [symbol, event_kind(purpose), ex_date, purpose[:300], now, now],
            )
            stored += 1
    con.execute("DELETE FROM upcoming_events WHERE ex_date < ?", [today])
    _stamp(con, "nse_events", now)
    return stored


def google_scope(symbol: str) -> str:
    return f"google:{symbol}"


def refresh_google(
    con: duckdb.DuckDBPyConnection, symbol: str, name: str, now: datetime | None = None
) -> int:
    now = now or _now()
    query = quote_plus(f'"{search_name(name)}" when:30d')
    items = parse_feed(fetch_feed(GOOGLE_URL.format(query=query)))
    stored = 0
    for item in items:
        title = _text(item, "title")
        publisher = _text(item, "source") or "Google News"
        suffix = f" - {publisher}"
        headline = title[: -len(suffix)] if title.endswith(suffix) else title
        try:
            published = parsedate_to_datetime(_text(item, "pubDate")).astimezone(UTC)
        except (TypeError, ValueError):
            continue
        _store_item(
            con,
            symbol,
            "news",
            headline,
            publisher,
            _text(item, "link"),
            published.replace(tzinfo=None),
            now,
        )
        stored += 1
    prune(con, now)
    _stamp(con, google_scope(symbol), now)
    return stored


def read_nse_if_stale(con: duckdb.DuckDBPyConnection, now: datetime | None = None) -> bool:
    """Read both NSE feeds when the last read is over an hour old. False when a read failed."""
    now = now or _now()
    ok = True
    with nse_lock:
        for scope, read in (("nse_filings", refresh_filings), ("nse_events", refresh_events)):
            if is_stale(con, scope, now):
                try:
                    read(con, now)
                except Exception as e:
                    logger.warning("NSE feed read failed (%s): %s", scope, e)
                    ok = False
    return ok


def start_hourly(con: duckdb.DuckDBPyConnection) -> None:
    """Read the NSE feeds every hour while the app runs. NSE keeps only a few hours of them."""
    cur = con.cursor()  # made here: the shared connection refuses calls from two threads

    def loop() -> None:
        pause = threading.Event()
        while True:
            try:
                read_nse_if_stale(cur)
            except Exception as e:
                logger.warning("Hourly NSE feed read failed: %s", e)
            pause.wait(HOURLY_SECONDS)

    threading.Thread(target=loop, daemon=True).start()


def watched_and_held(con: duckdb.DuckDBPyConnection) -> list[tuple[str, str | None]]:
    """(symbol, name) for stocks on the watchlist or in saved holdings, each once."""
    return con.execute(
        """
        SELECT i.symbol, i.name FROM instruments i
        WHERE i.symbol IN (SELECT symbol FROM watchlist UNION SELECT symbol FROM holdings)
        ORDER BY i.symbol
        """
    ).fetchall()


def upcoming(con: duckdb.DuckDBPyConnection, today: date) -> list[tuple]:
    return con.execute(
        """
        SELECT e.symbol, i.name, e.kind, e.ex_date, e.purpose
        FROM upcoming_events e JOIN instruments i USING (symbol)
        WHERE e.ex_date >= ?
            AND e.symbol IN (SELECT symbol FROM watchlist UNION SELECT symbol FROM holdings)
        ORDER BY e.ex_date, e.symbol, e.purpose
        """,
        [today],
    ).fetchall()
