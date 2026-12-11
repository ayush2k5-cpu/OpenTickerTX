from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from opentickertx import news
from opentickertx.routes.deps import Con

router = APIRouter(prefix="/api/news")
LIST_LIMIT = 50
WATCHLIST_LIMIT = 100


class Headline(BaseModel):
    symbol: str
    kind: str
    headline: str
    publisher: str
    link: str
    published_at: datetime


class StockNews(BaseModel):
    filings: list[Headline]
    news: list[Headline]
    filings_failed: bool
    news_failed: bool
    news_note: str | None


class WatchlistNews(BaseModel):
    # Stocks to fetch next, least recently fetched first, at most FETCH_LIMIT.
    to_fetch: list[str]
    items: list[Headline]


def _headlines(rows) -> list[Headline]:
    return [
        Headline(
            symbol=symbol,
            kind=kind,
            headline=headline,
            publisher=publisher,
            link=link,
            published_at=published.replace(tzinfo=UTC),
        )
        for symbol, kind, headline, publisher, link, published in rows
    ]


def _stored(con, symbols: list[str], kind: str | None, limit: int) -> list[Headline]:
    if not symbols:
        return []
    now = news._now()
    rows = con.execute(
        """
        SELECT symbol, kind, headline, publisher, link, published_at FROM news_items
        WHERE symbol IN (SELECT unnest(?::VARCHAR[])) AND (? IS NULL OR kind = ?)
            AND published_at >= ?
        ORDER BY published_at DESC, symbol, link LIMIT ?
        """,
        [symbols, kind, kind, now - news.KEEP, limit],
    ).fetchall()
    return _headlines(rows)


@router.get("/stock/{symbol}")
def stock_news(con: Con, symbol: str) -> StockNews:
    symbol = symbol.strip().upper()
    found = con.execute("SELECT name FROM instruments WHERE symbol = ?", [symbol]).fetchone()
    if found is None:
        raise HTTPException(status_code=404, detail="Symbol not found")
    now = news._now()
    filings_failed = not news.read_nse_if_stale(con, now)
    name = news.search_name(found[0])
    news_failed = False
    if name is not None and news.is_stale(con, news.google_scope(symbol), now):
        try:
            news.refresh_google(con, symbol, name, now)
        except Exception as e:
            news.logger.warning("Google News read failed for %s: %s", symbol, e)
            news_failed = True
    return StockNews(
        filings=_stored(con, [symbol], "filing", LIST_LIMIT),
        news=_stored(con, [symbol], "news", LIST_LIMIT) if name else [],
        filings_failed=filings_failed,
        news_failed=news_failed,
        news_note=None if name else news.NO_NAME_NOTE,
    )


@router.get("/watchlist")
def watchlist_news(con: Con) -> WatchlistNews:
    news.read_nse_if_stale(con)
    stocks = news.watched_and_held(con)
    symbols = [symbol for symbol, _ in stocks]
    named = [symbol for symbol, name in stocks if news.search_name(name)]
    fetched = dict(
        con.execute(
            "SELECT scope, fetched_at FROM news_fetches WHERE scope LIKE 'google:%'"
        ).fetchall()
    )
    named.sort(key=lambda s: (news.google_scope(s) in fetched, fetched.get(news.google_scope(s))))
    return WatchlistNews(
        to_fetch=named[: news.FETCH_LIMIT],
        items=_stored(con, symbols, None, WATCHLIST_LIMIT),
    )
