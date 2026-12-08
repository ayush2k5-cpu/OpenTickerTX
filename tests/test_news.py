from datetime import UTC, date, datetime, timedelta
from email.utils import format_datetime
from urllib.request import Request

import pytest

from opentickertx import news
from opentickertx.source import IST

NOW = datetime(2026, 12, 8, 6, 0)  # naive UTC, 11:30 in India


def rss(*items: str) -> bytes:
    return f"<rss><channel>{''.join(items)}</channel></rss>".encode()


def filing(company: str, subject: str, file: str, when: str = "08-Dec-2026 07:00:00") -> str:
    link = f"https://nsearchives.nseindia.in/corporate/{file}" if file else ""
    return (
        f"<item><title>{company}</title><link>{link}</link><pubDate>{when}</pubDate>"
        f"<description>{company} |SUBJECT: {subject}</description></item>"
    )


def story(headline: str, publisher: str, link: str, when: datetime) -> str:
    return (
        f"<item><title>{headline} - {publisher}</title><link>{link}</link>"
        f"<pubDate>{format_datetime(when.replace(tzinfo=UTC))}</pubDate>"
        f"<source>{publisher}</source></item>"
    )


def action(company: str, purpose: str, ex: str) -> str:
    return (
        f"<item><title>{company} - Ex-Date: {ex}</title>"
        f"<description>{company} |PURPOSE:{purpose}</description></item>"
    )


@pytest.fixture
def feeds(monkeypatch):
    served: dict[str, bytes | Exception] = {}
    asked: list[str] = []

    def fake(url, opener=None):
        asked.append(url)
        for start, body in served.items():
            if url.startswith(start):
                if isinstance(body, Exception):
                    raise body
                return body
        raise AssertionError(f"unexpected request {url}")

    monkeypatch.setattr(news, "fetch_feed", fake)
    fake.served = served
    fake.asked = asked
    return fake


def stocks(seed, con):
    seed.instruments("ALPHA", "BETA")
    con.execute("UPDATE instruments SET name = 'Alpha Industries Limited' WHERE symbol = 'ALPHA'")
    con.execute("UPDATE instruments SET name = NULL WHERE symbol = 'BETA'")


def rows(con, table="news_items"):
    return con.execute(f"SELECT * FROM {table} ORDER BY 1, 2, 3").fetchall()


def test_filings_match_by_file_symbol_then_name_and_drop_the_rest(seed, con, feeds):
    stocks(seed, con)
    feeds.served[news.FILINGS_URL] = rss(
        filing("Someone Else", "Board meeting", "ALPHA_081220260700.pdf"),
        filing("Alpha Industries Ltd.", "Results", "X123_1.pdf", "08-Dec-2026 09:30:00"),
        filing("Alpha Industries Limited", "No link", ""),
        filing("Unknown Company", "Ignored", "ZZZ_1.pdf"),
        filing("Alpha Industries Limited", "Plain link", "ALPHA_2.pdf").replace("https", "http"),
    )
    news.refresh_filings(con, NOW)
    got = rows(con)
    assert [(r[0], r[1], r[2], r[3]) for r in got] == [
        ("ALPHA", "filing", "Board meeting", "NSE"),
        ("ALPHA", "filing", "Results", "NSE"),
    ]
    # 07:00 India time is 01:30 UTC
    assert got[0][5] == datetime(2026, 12, 8, 1, 30)


def test_google_query_drops_limited_and_no_name_means_no_request(seed, con, feeds, client):
    stocks(seed, con)
    feeds.served[news.FILINGS_URL] = rss()
    feeds.served[news.EVENTS_URL] = rss()
    feeds.served[news.GOOGLE_URL.split("?")[0]] = rss()
    assert client.get("/api/news/stock/ALPHA").status_code == 200
    google = [u for u in feeds.asked if u.startswith("https://news.google.com/")]
    assert len(google) == 1
    assert "%22Alpha+Industries%22+when%3A30d" in google[0]
    assert "hl=en-IN&gl=IN&ceid=IN:en" in google[0]

    before = len(feeds.asked)
    body = client.get("/api/news/stock/BETA").json()
    assert body["news"] == [] and body["news_note"] == news.NO_NAME_NOTE
    assert all(not u.startswith("https://news.google.com/") for u in feeds.asked[before:])


def test_price_target_and_prediction_headlines_are_hidden(seed, con, feeds):
    stocks(seed, con)
    when = NOW - timedelta(hours=2)
    feeds.served[news.GOOGLE_URL.split("?")[0]] = rss(
        story("Alpha Share Price Target raised", "Wire", "https://e.test/1", when),
        story("ALPHA SHARE PRICE PREDICTION 2027", "Wire", "https://e.test/2", when),
        story("Brokers set a Target Price", "Wire", "https://e.test/3", when),
        story("Share price forecast for Alpha", "Wire", "https://e.test/4", when),
        story("Alpha opens a plant", "Wire", "https://e.test/5", when),
    )
    news.refresh_google(con, "ALPHA", "Alpha Industries Limited", NOW)
    assert [r[2] for r in rows(con)] == ["Alpha opens a plant"]


def test_only_https_links_are_kept_and_stories_older_than_30_days_are_dropped(seed, con, feeds):
    stocks(seed, con)
    feeds.served[news.GOOGLE_URL.split("?")[0]] = rss(
        story("Plain link", "Wire", "http://e.test/1", NOW),
        story("Script link", "Wire", "javascript:alert(1)", NOW),
        story("Too old", "Wire", "https://e.test/2", NOW - timedelta(days=31)),
        story("Fine", "Wire", "https://e.test/3", NOW - timedelta(days=29)),
    )
    news.refresh_google(con, "ALPHA", "Alpha", NOW)
    assert [r[2] for r in rows(con)] == ["Fine"]
    assert rows(con)[0][3] == "Wire"


def test_rows_older_than_30_days_are_removed_on_the_next_read(seed, con, feeds):
    stocks(seed, con)
    feeds.served[news.GOOGLE_URL.split("?")[0]] = rss(
        story("Ageing", "Wire", "https://e.test/1", NOW - timedelta(days=29))
    )
    news.refresh_google(con, "ALPHA", "Alpha", NOW)
    assert len(rows(con)) == 1
    feeds.served[news.GOOGLE_URL.split("?")[0]] = rss()
    news.refresh_google(con, "ALPHA", "Alpha", NOW + timedelta(days=2))
    assert rows(con) == []


def test_one_hour_cache_and_failed_fetch_keeps_stored_rows(seed, con, feeds, client):
    stocks(seed, con)
    feeds.served[news.FILINGS_URL] = rss()
    feeds.served[news.EVENTS_URL] = rss()
    now = datetime.now(UTC).replace(tzinfo=None)
    google = news.GOOGLE_URL.split("?")[0]
    feeds.served[google] = rss(story("Alpha news", "Wire", "https://e.test/1", now))
    first = client.get("/api/news/stock/ALPHA").json()
    assert [h["headline"] for h in first["news"]] == ["Alpha news"]
    count = len(feeds.asked)
    client.get("/api/news/stock/ALPHA")
    assert len(feeds.asked) == count  # fresh: no new request

    con.execute("UPDATE news_fetches SET fetched_at = ?", [now - timedelta(hours=2)])
    feeds.served[google] = news.FeedError("down")
    feeds.served[news.FILINGS_URL] = news.FeedError("down")
    failed = client.get("/api/news/stock/ALPHA").json()
    assert failed["news_failed"] and failed["filings_failed"]
    assert [h["headline"] for h in failed["news"]] == ["Alpha news"]


def test_feed_safety_limits(monkeypatch):
    with pytest.raises(news.FeedError):
        news.fetch_feed("http://news.google.com/rss")

    class Opener:
        def __init__(self, body):
            self.body = body

        def open(self, request, timeout):
            assert isinstance(request, Request) and timeout == news.TIMEOUT_SECONDS
            return self

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, size):
            return self.body[:size]

    assert news.fetch_feed("https://e.test/x", Opener(b"ok")) == b"ok"
    with pytest.raises(news.FeedError):
        news.fetch_feed("https://e.test/x", Opener(b"x" * (news.MAX_BYTES + 1)))

    for dtd in (
        b'<!DOCTYPE rss [<!ENTITY a "b">]><rss><channel></channel></rss>',
        b"<!DOCTYPE rss><rss></rss>",
        '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE rss><rss></rss>'.encode("utf-16"),
    ):
        with pytest.raises(news.FeedError):
            news.parse_feed(dtd)
    with pytest.raises(news.FeedError):
        news.parse_feed(b"<rss><channel>")
    many = rss(*["<item><title>x</title></item>"] * (news.MAX_ITEMS + 5))
    assert len(news.parse_feed(many)) == news.MAX_ITEMS


def test_redirects_stay_on_the_same_https_host():
    handler = news._SameHostRedirect()
    request = Request("https://news.google.com/rss/search")
    for target in ("https://evil.test/x", "http://news.google.com/x"):
        with pytest.raises(news.FeedError):
            handler.redirect_request(request, None, 302, "Found", {}, target)
    assert handler.redirect_request(request, None, 302, "Found", {}, "https://news.google.com/y")


def test_watchlist_list_covers_watched_and_held_once_and_fetches_oldest_first(
    seed, con, feeds, client
):
    seed.instruments("AAA", "BBB", "CCC", "DDD")
    con.execute("UPDATE instruments SET name = symbol || ' Corp'")
    seed.watchlist("AAA", "BBB")
    for symbol in ("BBB", "CCC"):
        con.execute(
            "INSERT INTO holdings (account, symbol, quantity, average_price, source, entered_on)"
            " VALUES ('Z', ?, 1, 1, 'manual', '2026-12-01')",
            [symbol],
        )
    now = datetime.now(UTC).replace(tzinfo=None)
    feeds.served[news.FILINGS_URL] = rss()
    feeds.served[news.EVENTS_URL] = rss()
    for symbol, link in (("AAA", "a"), ("BBB", "b"), ("CCC", "c"), ("DDD", "d")):
        con.execute(
            "INSERT INTO news_items VALUES (?, 'news', ?, 'Wire', ?, ?)",
            [symbol, f"{symbol} story", f"https://e.test/{link}", now - timedelta(hours=1)],
        )
    con.execute("INSERT INTO news_fetches VALUES ('google:AAA', ?)", [now - timedelta(hours=1)])
    con.execute("INSERT INTO news_fetches VALUES ('google:CCC', ?)", [now - timedelta(hours=5)])

    body = client.get("/api/news/watchlist").json()
    assert body["to_fetch"] == ["BBB", "CCC", "AAA"]  # never fetched, then oldest first
    assert sorted(h["symbol"] for h in body["items"]) == ["AAA", "BBB", "CCC"]  # no DDD, no repeats


def test_watchlist_fetches_at_most_20_stocks(seed, con, feeds, client):
    names = [f"S{i:02d}" for i in range(25)]
    seed.instruments(*names)
    con.execute("UPDATE instruments SET name = symbol || ' Corp'")
    seed.watchlist(*names)
    feeds.served[news.FILINGS_URL] = rss()
    feeds.served[news.EVENTS_URL] = rss()
    assert len(client.get("/api/news/watchlist").json()["to_fetch"]) == news.FETCH_LIMIT


def test_a_failed_stock_does_not_empty_the_watchlist_list(seed, con, feeds, client):
    seed.instruments("AAA")
    con.execute("UPDATE instruments SET name = 'Aaa Corp'")
    seed.watchlist("AAA")
    now = datetime.now(UTC).replace(tzinfo=None)
    con.execute(
        "INSERT INTO news_items VALUES ('AAA', 'news', 'Kept', 'Wire', 'https://e.test/k', ?)",
        [now - timedelta(hours=3)],
    )
    feeds.served[news.FILINGS_URL] = rss()
    feeds.served[news.EVENTS_URL] = rss()
    feeds.served[news.GOOGLE_URL.split("?")[0]] = news.FeedError("down")
    assert client.get("/api/news/stock/AAA").json()["news_failed"]
    items = client.get("/api/news/watchlist").json()["items"]
    assert [h["headline"] for h in items] == ["Kept"]


def test_stock_news_unknown_symbol_is_404(client):
    assert client.get("/api/news/stock/NOPE").status_code == 404


def test_events_keep_future_ex_dates_for_matched_stocks(seed, con, feeds):
    stocks(seed, con)
    feeds.served[news.EVENTS_URL] = rss(
        action("Alpha Industries Limited", "Dividend - Rs 5 Per Share", "09-Dec-2026"),
        action("Alpha Industries Ltd.", "Bonus 1:1", "15-Dec-2026"),
        action(
            "Alpha Industries Limited",
            "Face Value Split (Sub-Division) - From Rs 10",
            "20-Dec-2026",
        ),
        action("Alpha Industries Limited", "Annual General Meeting", "21-Dec-2026"),
        action("Alpha Industries Limited", "Dividend - old", "07-Dec-2026"),
        action("Nobody Limited", "Dividend", "10-Dec-2026"),
    )
    news.refresh_events(con, NOW)
    assert [(r[0], r[1], r[2]) for r in rows(con, "upcoming_events")] == [
        ("ALPHA", "bonus", date(2026, 12, 15)),
        ("ALPHA", "dividend", date(2026, 12, 9)),
        ("ALPHA", "other", date(2026, 12, 21)),
        ("ALPHA", "split", date(2026, 12, 20)),
    ]
    news.prune(con, NOW + timedelta(days=2))  # 10 Dec in India
    assert [r[2] for r in rows(con, "upcoming_events")] == [
        date(2026, 12, 15),
        date(2026, 12, 21),
        date(2026, 12, 20),
    ]


def test_events_route_lists_watched_and_held_soonest_first(seed, con, feeds, client):
    seed.instruments("AAA", "BBB", "CCC")
    con.execute("UPDATE instruments SET name = symbol || ' Corp'")
    seed.watchlist("AAA")
    con.execute(
        "INSERT INTO holdings (account, symbol, quantity, average_price, source, entered_on)"
        " VALUES ('Z', 'BBB', 1, 1, 'manual', '2026-12-01')"
    )
    today = datetime.now(UTC).astimezone(IST).date()
    for symbol, days in (("AAA", 5), ("BBB", 2), ("CCC", 1)):
        con.execute(
            "INSERT INTO upcoming_events VALUES (?, 'dividend', ?, 'Dividend', current_timestamp)",
            [symbol, today + timedelta(days=days)],
        )
    feeds.served[news.FILINGS_URL] = rss()
    feeds.served[news.EVENTS_URL] = rss()
    body = client.get("/api/upcoming-events").json()
    assert [e["symbol"] for e in body["events"]] == ["BBB", "AAA"]
    assert not body["failed"]


def test_events_route_reports_a_failed_read_and_keeps_stored_events(seed, con, feeds, client):
    seed.instruments("AAA")
    seed.watchlist("AAA")
    today = datetime.now(UTC).astimezone(IST).date()
    con.execute(
        "INSERT INTO upcoming_events VALUES ('AAA', 'split', ?, 'Split', current_timestamp)",
        [today + timedelta(days=3)],
    )
    feeds.served[news.FILINGS_URL] = news.FeedError("down")
    feeds.served[news.EVENTS_URL] = news.FeedError("down")
    body = client.get("/api/upcoming-events").json()
    assert body["failed"] and [e["kind"] for e in body["events"]] == ["split"]


def test_a_future_split_changes_no_price_factor_score_or_portfolio_number(seed, con, feeds, client):
    seed.instruments("AAA")
    con.execute("UPDATE instruments SET name = 'Aaa Corp'")
    seed.daily_bars("AAA", [{"date": date(2026, 12, 4), "close": 100, "volume": 10}])
    seed.metrics_latest("AAA", last_close=100, day_change_pct=1)
    seed.adjustment_factors("AAA", {date(2026, 12, 4): 1.0})
    seed.watchlist("AAA")
    client.post(
        "/api/portfolio/holdings",
        json={"account": "Z", "symbol": "AAA", "quantity": 2, "average_price": 80},
    )
    tables = ("daily_bars", "adjustment_factors", "corporate_actions", "metrics_latest")
    tables += ("scores_latest",)
    before = ({t: rows(con, t) for t in tables}, client.get("/api/portfolio").json())

    today = datetime.now(UTC).astimezone(IST).date() + timedelta(days=2)
    feeds.served[news.FILINGS_URL] = rss()
    feeds.served[news.EVENTS_URL] = rss(
        action("Aaa Corp", "Face Value Split (Sub-Division)", f"{today:%d-%b-%Y}")
    )
    body = client.get("/api/upcoming-events").json()
    assert [e["kind"] for e in body["events"]] == ["split"]

    after = ({t: rows(con, t) for t in tables}, client.get("/api/portfolio").json())
    assert after == before
