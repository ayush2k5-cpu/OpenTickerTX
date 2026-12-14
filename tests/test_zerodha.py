import hashlib
import json
import logging
import os
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from opentickertx.api import create_app
from opentickertx.fake_source import FakeMarketSource
from opentickertx.refresh import Refresher
from opentickertx.source import IST
from opentickertx.zerodha import (
    KiteError,
    Zerodha,
    hide_callback_from_access_log,
    parse_funds,
    parse_shares,
    token_ends_at,
)

KEY, SECRET = "madeupkey1234567", "madeupsecret0123456789abcdefghij"
CODE, TOKEN = "madeuprequesttoken", "madeupaccesstoken"
FUND = "INF000000009"
TODAY = date.today()
START = datetime(2026, 12, 8, 10, 0, tzinfo=IST)
SECRETS = (KEY, SECRET, CODE, TOKEN)

SHARES = {
    "status": "success",
    "data": [
        {
            "tradingsymbol": "INFY",
            "isin": "INE000A01011",
            "quantity": 10,
            "t1_quantity": 2,
            "collateral_quantity": 3,
            "average_price": 1400,
            "last_price": 9999,
            "day_change_percentage": 5,
        },
        {
            "tradingsymbol": "NEWCO",
            "isin": "INE000B01012",
            "quantity": 4,
            "t1_quantity": 0,
            "collateral_quantity": 0,
            "average_price": 50,
            "last_price": 60,
            "day_change_percentage": 10,
        },
    ],
}
FUNDS = {
    "status": "success",
    "data": [
        {
            "tradingsymbol": FUND,
            "fund": "Live Example Fund - Growth",
            "quantity": 20.5,
            "average_price": 100,
            "last_price": 120,
            "last_price_date": "2026-12-05",
        }
    ],
}


class FakeKite:
    """Stands in for Kite: made-up replies, every call recorded."""

    def __init__(self):
        self.calls: list[tuple[str, str, dict, dict | None]] = []
        self.exchange = (200, {"status": "success", "data": {"access_token": TOKEN}})
        self.holdings = (200, SHARES)
        self.mf = (200, FUNDS)
        self.logout = (200, {"status": "success", "data": True})
        self.down = False

    def __call__(self, method, url, headers, form):
        self.calls.append((method, url, headers, form))
        if self.down:
            raise OSError(f"cannot reach Kite with {TOKEN} {SECRET}")
        path = urlparse(url).path
        if path == "/session/token":
            return self.exchange if method == "POST" else self.logout
        return {"/portfolio/holdings": self.holdings, "/mf/holdings": self.mf}[path]

    def paths(self) -> list[str]:
        return [f"{m} {urlparse(u).path}" for m, u, _, _ in self.calls]


class Clock:
    def __init__(self):
        self.now = START
        self.tick = 0.0


@pytest.fixture
def kite():
    return FakeKite()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def zerodha(tmp_path, kite, clock):
    return Zerodha(
        tmp_path / "data" / "zerodha.json",
        http=kite,
        now=lambda: clock.now,
        clock=lambda: clock.tick,
    )


@pytest.fixture
def client(con, web_dist, zerodha):
    source = FakeMarketSource(Path(__file__).parent / "fixtures")
    app = create_app(con, web_dist, Refresher(con, source), zerodha=zerodha)
    return TestClient(app, base_url="http://127.0.0.1", follow_redirects=False)


def save_key(client):
    return client.put("/api/zerodha/key", json={"api_key": KEY, "api_secret": SECRET})


def connect(client):
    """Log in the callback way, as the browser does."""
    login = client.get("/api/zerodha/login")
    redirect_params = parse_qs(urlparse(login.headers["location"]).query)["redirect_params"][0]
    state = parse_qs(redirect_params)["state"][0]
    return client.get(
        "/api/zerodha/callback",
        params={"state": state, "request_token": CODE, "status": "success", "action": "login"},
    )


def linked(client):
    assert save_key(client).status_code == 204
    assert connect(client).status_code == 303


def seed_saved(con, seed):
    """Saved Zerodha lines the live ones must hide, and one in another account that stays."""
    seed.instruments("INFY", "TCS")
    con.execute("UPDATE instruments SET isin = 'INE000A01011' WHERE symbol = 'INFY'")
    seed.metrics_latest("INFY", last_close=1500.0, day_change_pct=2.0)
    seed.metrics_latest("TCS", last_close=3000.0, day_change_pct=1.0)
    for account, symbol in (("zerodha", "INFY"), ("Zerodha", "TCS"), ("Other", "TCS")):
        con.execute(
            "INSERT INTO holdings (account, symbol, quantity, average_price, source, entered_on)"
            " VALUES (?, ?, 1, 100, 'manual', ?)",
            [account, symbol, TODAY],
        )
    con.execute(
        "INSERT INTO fund_holdings (account, isin, quantity, average_price, source, entered_on)"
        " VALUES ('ZERODHA', ?, 7, 90, 'manual', ?), ('Other', 'INF000000001', 3, 90, 'manual', ?)",
        [FUND, TODAY, TODAY],
    )
    con.execute(
        "INSERT INTO fund_navs VALUES (?, 'Saved Name', 50, ?, 49, ?)",
        [FUND, TODAY, TODAY - timedelta(days=1)],
    )


def dump(con) -> dict:
    tables = [r[0] for r in con.execute("SHOW TABLES").fetchall()]
    return {t: con.execute(f"SELECT * FROM {t}").fetchall() for t in tables}


def test_saving_a_key_writes_the_local_file_and_replies_without_it(client, tmp_path):
    reply = save_key(client)

    assert reply.status_code == 204
    assert reply.text == ""
    assert client.get("/api/zerodha").json() == {"state": "off"}
    saved = (tmp_path / "data" / "zerodha.json").read_text()
    assert KEY in saved and SECRET in saved
    if os.name == "posix":
        assert (tmp_path / "data" / "zerodha.json").stat().st_mode & 0o077 == 0


def test_a_bad_key_is_refused_without_echoing_it(client):
    reply = client.put("/api/zerodha/key", json={"api_key": KEY + " !", "api_secret": SECRET})

    assert reply.status_code == 422
    assert KEY not in reply.text and SECRET not in reply.text
    assert client.get("/api/zerodha").json() == {"state": "no_key"}


def test_login_needs_a_saved_key(client):
    assert client.get("/api/zerodha/login").status_code == 409


def test_login_sends_the_browser_to_kite_with_a_one_time_value(client):
    save_key(client)

    reply = client.get("/api/zerodha/login")

    assert reply.status_code == 303
    target = urlparse(reply.headers["location"])
    query = parse_qs(target.query)
    assert (target.scheme, target.netloc, target.path) == (
        "https",
        "kite.zerodha.com",
        "/connect/login",
    )
    assert query["v"] == ["3"] and query["api_key"] == [KEY]
    assert SECRET not in reply.headers["location"]
    assert len(parse_qs(query["redirect_params"][0])["state"][0]) >= 32


def test_callback_exchanges_the_token_and_leaves_it_out_of_the_address(client, kite, tmp_path):
    save_key(client)

    reply = connect(client)

    assert reply.status_code == 303
    assert reply.headers["location"] == "/portfolio?zerodha=connected"
    method, url, headers, form = kite.calls[0]
    assert (method, url) == ("POST", "https://api.kite.trade/session/token")
    assert headers["X-Kite-Version"] == "3"
    assert form == {
        "api_key": KEY,
        "request_token": CODE,
        "checksum": hashlib.sha256((KEY + CODE + SECRET).encode()).hexdigest(),
    }
    assert client.get("/api/zerodha").json() == {"state": "live"}
    assert TOKEN in (tmp_path / "data" / "zerodha.json").read_text()


@pytest.mark.parametrize("state", ["", "wrong", "x" * 43])
def test_callback_rejects_a_wrong_one_time_value(client, kite, tmp_path, state):
    save_key(client)
    client.get("/api/zerodha/login")

    reply = client.get("/api/zerodha/callback", params={"state": state, "request_token": CODE})

    assert reply.status_code == 400
    assert kite.calls == []
    assert CODE not in reply.text
    assert TOKEN not in (tmp_path / "data" / "zerodha.json").read_text()


def test_a_wrong_value_also_spends_the_pending_one(client, kite):
    save_key(client)
    login = client.get("/api/zerodha/login")
    redirect_params = parse_qs(urlparse(login.headers["location"]).query)["redirect_params"][0]
    state = parse_qs(redirect_params)["state"][0]

    client.get("/api/zerodha/callback", params={"state": "wrong", "request_token": CODE})
    reply = client.get("/api/zerodha/callback", params={"state": state, "request_token": CODE})

    assert reply.status_code == 400
    assert kite.calls == []


def test_callback_rejects_a_reused_one_time_value(client, kite):
    save_key(client)
    login = client.get("/api/zerodha/login")
    redirect_params = parse_qs(urlparse(login.headers["location"]).query)["redirect_params"][0]
    params = {"state": parse_qs(redirect_params)["state"][0], "request_token": CODE}
    assert client.get("/api/zerodha/callback", params=params).status_code == 303
    kite.calls.clear()

    again = client.get("/api/zerodha/callback", params=params)

    assert again.status_code == 400
    assert kite.calls == []


def test_callback_without_a_login_is_rejected(client, kite):
    save_key(client)

    reply = client.get("/api/zerodha/callback", params={"state": "any", "request_token": CODE})

    assert reply.status_code == 400
    assert kite.calls == []


def test_an_old_one_time_value_is_rejected(client, kite, clock):
    save_key(client)
    login = client.get("/api/zerodha/login")
    redirect_params = parse_qs(urlparse(login.headers["location"]).query)["redirect_params"][0]
    clock.tick = 601

    reply = client.get(
        "/api/zerodha/callback",
        params={"state": parse_qs(redirect_params)["state"][0], "request_token": CODE},
    )

    assert reply.status_code == 400
    assert kite.calls == []


def test_a_cancelled_login_connects_nothing(client, kite):
    save_key(client)
    login = client.get("/api/zerodha/login")
    redirect_params = parse_qs(urlparse(login.headers["location"]).query)["redirect_params"][0]

    reply = client.get(
        "/api/zerodha/callback",
        params={"state": parse_qs(redirect_params)["state"][0], "status": "cancelled"},
    )

    assert reply.headers["location"] == "/portfolio?zerodha=failed"
    assert kite.calls == []


def test_a_refused_exchange_goes_back_to_portfolio_and_keeps_no_token(client, kite):
    save_key(client)
    kite.exchange = (403, {"status": "error", "error_type": "InputException", "message": "bad"})

    reply = connect(client)

    assert reply.headers["location"] == "/portfolio?zerodha=failed"
    assert client.get("/api/zerodha").json() == {"state": "off"}


def test_pasting_the_request_token_connects_too(client, kite):
    save_key(client)

    reply = client.post("/api/zerodha/token", json={"request_token": f" {CODE} "})

    assert reply.status_code == 204
    assert kite.calls[0][3]["request_token"] == CODE
    assert client.get("/api/zerodha").json() == {"state": "live"}


def test_a_pasted_token_that_kite_refuses_is_a_plain_error(client, kite):
    save_key(client)
    kite.exchange = (403, {"status": "error", "error_type": "TokenException", "message": "x"})

    reply = client.post("/api/zerodha/token", json={"request_token": CODE})

    assert reply.status_code == 502
    assert CODE not in reply.text and KEY not in reply.text and SECRET not in reply.text


def test_a_pasted_token_must_look_like_one(client, kite):
    save_key(client)

    for bad in ("", "has space", "a" * 80, 5):
        assert client.post("/api/zerodha/token", json={"request_token": bad}).status_code == 422
    assert kite.calls == []


def test_live_holdings_replace_the_saved_zerodha_account_on_screen(client, con, seed, kite):
    seed_saved(con, seed)
    before = dump(con)
    linked(client)

    reply = client.get("/api/portfolio").json()

    assert reply["zerodha"] == "live"
    rows = {row["symbol"]: row for row in reply["rows"]}
    # Saved TCS in the Zerodha account is hidden; the one in Other stays.
    assert [line["account"] for line in rows["TCS"]["lines"]] == ["Other"]
    # Stored close prices the share; quantity is quantity + t1 + collateral; Kite's price is unused.
    infy = rows["INFY"]
    assert (infy["quantity"], infy["average_price"], infy["price"]) == (15, 1400, 1500)
    assert infy["value"] == 22500 and infy["day_change"] == pytest.approx(22500 - 22500 / 1.02)
    assert infy["lines"] == [
        {
            "id": None,
            "account": "Zerodha (live)",
            "quantity": 15,
            "average_price": 1400,
            "source": "live",
            "entered_on": TODAY.isoformat(),
            "adjustment": None,
            "live": True,
        }
    ]
    # A share the app does not store uses Kite's own last price and day change.
    assert (rows["NEWCO"]["price"], rows["NEWCO"]["value"]) == (60, 240)
    assert rows["NEWCO"]["day_change"] == pytest.approx(240 - 240 / 1.1)
    assert "Zerodha (live)" not in reply["accounts"] and reply["accounts"] == ["Other"]
    assert dump(con) == before


def test_live_funds_use_the_fund_isin_and_kites_nav_without_a_day_change(client, con, seed):
    seed_saved(con, seed)
    linked(client)

    funds = {f["isin"]: f for f in client.get("/api/portfolio").json()["funds"]}

    live = funds[FUND]
    assert live["name"] == "Live Example Fund - Growth"
    assert (live["quantity"], live["average_price"]) == (20.5, 100)
    assert (live["nav"], live["nav_date"]) == (120, "2026-12-05")
    assert live["value"] == 2460 and live["day_change"] is None
    assert [line["account"] for line in live["lines"]] == ["Zerodha (live)"]
    assert live["lines"][0]["id"] is None and live["lines"][0]["live"] is True
    # The saved Zerodha line and its stored NAV are untouched and not shown.
    assert con.execute("SELECT nav FROM fund_navs WHERE isin = ?", [FUND]).fetchone() == (50,)
    assert con.execute("SELECT count(*) FROM fund_holdings WHERE isin = ?", [FUND]).fetchone() == (
        1,
    )
    assert "INF000000001" in funds


def test_the_saved_account_returns_after_disconnect(client, con, seed, kite):
    seed_saved(con, seed)
    linked(client)
    kite.calls.clear()

    assert client.post("/api/zerodha/disconnect").status_code == 204

    assert kite.paths() == ["DELETE /session/token"]
    method, url, headers, form = kite.calls[0]
    assert parse_qs(urlparse(url).query) == {"api_key": [KEY], "access_token": [TOKEN]}
    assert headers == {"X-Kite-Version": "3"} and form is None
    assert client.get("/api/zerodha").json() == {"state": "off"}
    reply = client.get("/api/portfolio").json()
    assert reply["zerodha"] == "off"
    rows = {row["symbol"]: row for row in reply["rows"]}
    assert "NEWCO" not in rows
    assert sorted(line["account"] for line in rows["TCS"]["lines"]) == ["Other", "Zerodha"]
    assert not any("live" in line for row in reply["rows"] for line in row["lines"])


def test_disconnect_drops_the_token_even_when_kite_cannot_log_out(client, kite, tmp_path):
    linked(client)
    kite.logout = (500, None)

    assert client.post("/api/zerodha/disconnect").status_code == 204

    saved = (tmp_path / "data" / "zerodha.json").read_text()
    assert TOKEN not in saved and KEY in saved
    assert client.get("/api/zerodha").json() == {"state": "off"}


def test_remove_key_deletes_the_file_after_logging_out(client, kite, tmp_path):
    linked(client)
    kite.calls.clear()

    assert client.delete("/api/zerodha/key").status_code == 204

    assert kite.paths() == ["DELETE /session/token"]
    assert not (tmp_path / "data" / "zerodha.json").exists()
    assert client.get("/api/zerodha").json() == {"state": "no_key"}
    assert client.get("/api/zerodha/login").status_code == 409


def test_delete_all_leaves_the_zerodha_file_alone(client, tmp_path):
    linked(client)

    assert client.delete("/api/portfolio").status_code == 204

    assert TOKEN in (tmp_path / "data" / "zerodha.json").read_text()
    assert client.get("/api/zerodha").json() == {"state": "live"}


def test_the_file_survives_a_restart(client, kite, tmp_path, clock):
    linked(client)

    again = Zerodha(tmp_path / "data" / "zerodha.json", http=kite, now=lambda: clock.now)

    assert again.state() == "live"


def test_a_token_ends_at_six_in_the_morning_india_time(client, kite, con, seed, clock):
    seed_saved(con, seed)
    linked(client)
    kite.calls.clear()
    clock.now = START.replace(hour=5, minute=59) + timedelta(days=1)
    assert client.get("/api/zerodha").json() == {"state": "live"}

    clock.now = START.replace(hour=6, minute=0) + timedelta(days=1)

    assert client.get("/api/zerodha").json() == {"state": "expired"}
    reply = client.get("/api/portfolio").json()
    assert reply["zerodha"] == "expired"
    assert sorted(line["account"] for line in reply["rows"][0]["lines"]) == ["Other", "Zerodha"]
    assert kite.calls == []


def test_token_ends_at_six_am_on_the_next_day():
    assert token_ends_at(START) == datetime(2026, 12, 9, 6, 0, tzinfo=IST)
    early = datetime(2026, 12, 8, 3, 0, tzinfo=IST)
    assert token_ends_at(early) == datetime(2026, 12, 9, 6, 0, tzinfo=IST)


def test_a_token_kite_refuses_counts_as_expired_and_is_dropped(client, kite, con, seed, tmp_path):
    seed_saved(con, seed)
    linked(client)
    kite.holdings = (403, {"status": "error", "error_type": "TokenException", "message": "x"})

    reply = client.get("/api/portfolio").json()

    assert reply["zerodha"] == "expired"
    assert sorted(line["account"] for line in reply["rows"][0]["lines"]) == ["Other", "Zerodha"]
    saved = (tmp_path / "data" / "zerodha.json").read_text()
    assert TOKEN not in saved and KEY in saved
    assert client.get("/api/zerodha").json() == {"state": "off"}


@pytest.mark.parametrize(
    "failure", [(500, {"status": "error"}), (200, None), (200, {"status": "error"}), "down"]
)
def test_a_kite_failure_shows_the_saved_lines_and_says_so(client, kite, con, seed, failure):
    seed_saved(con, seed)
    linked(client)
    if failure == "down":
        kite.down = True
    else:
        kite.holdings = failure

    reply = client.get("/api/portfolio").json()

    assert reply["zerodha"] == "unavailable"
    assert sorted(line["account"] for line in reply["rows"][0]["lines"]) == ["Other", "Zerodha"]
    assert not any("live" in line for row in reply["rows"] for line in row["lines"])
    # The token is kept: a later try can work.
    assert client.get("/api/zerodha").json() == {"state": "live"}


def test_a_failure_in_the_fund_call_alone_also_shows_saved_lines(client, kite, con, seed):
    seed_saved(con, seed)
    linked(client)
    kite.mf = (502, None)

    assert client.get("/api/portfolio").json()["zerodha"] == "unavailable"


def test_live_holdings_are_kept_five_minutes_in_memory_only(client, kite, clock):
    linked(client)
    kite.calls.clear()

    client.get("/api/portfolio")
    clock.tick = 299
    client.get("/api/portfolio")
    assert kite.paths() == ["GET /portfolio/holdings", "GET /mf/holdings"]
    assert kite.calls[0][2] == {"X-Kite-Version": "3", "Authorization": f"token {KEY}:{TOKEN}"}

    clock.tick = 301
    client.get("/api/portfolio")

    assert len(kite.calls) == 4


def test_no_key_secret_token_or_holding_reaches_logs_database_or_replies(
    client, con, seed, kite, caplog, tmp_path
):
    seed_saved(con, seed)
    caplog.set_level(logging.DEBUG)
    replies = [
        save_key(client),
        client.get("/api/zerodha/login"),
        client.get("/api/zerodha/callback", params={"state": "wrong", "request_token": CODE}),
        client.get("/api/zerodha"),
    ]
    login = client.get("/api/zerodha/login")
    redirect_params = parse_qs(urlparse(login.headers["location"]).query)["redirect_params"][0]
    replies.append(
        client.get(
            "/api/zerodha/callback",
            params={"state": parse_qs(redirect_params)["state"][0], "request_token": CODE},
        )
    )
    kite.holdings = (500, {"status": "error", "message": f"{TOKEN} {SECRET}"})
    client.get("/api/portfolio")
    kite.holdings = (200, SHARES)
    client.get("/api/portfolio")
    replies += [
        client.get("/api/zerodha"),
        client.post("/api/zerodha/token", json={"request_token": CODE}),
        client.post("/api/zerodha/disconnect"),
        client.delete("/api/zerodha/key"),
    ]

    for reply in replies:
        # The login redirect is the one place the key is allowed: it is part of Kite's address.
        text = reply.text + "".join(
            v for k, v in reply.headers.items() if k != "location" or "kite.zerodha.com" not in v
        )
        assert not any(s in text for s in (SECRET, TOKEN, CODE)), reply.url
        assert KEY not in text or "kite.zerodha.com" in reply.headers.get("location", "")
    # The test client logs the addresses it requests itself; only the app's own lines count.
    logged = " | ".join(r.getMessage() for r in caplog.records if not r.name.startswith("httpx"))
    assert not any(s in logged for s in SECRETS)
    assert "NEWCO" not in logged and "INE000B01012" not in logged
    stored = str(dump(con))
    assert not any(s in stored for s in SECRETS)
    assert not any(s in stored for s in ("NEWCO", "INE000B01012", "Live Example Fund"))


def test_the_callback_address_stays_out_of_the_access_log(caplog):
    hide_callback_from_access_log()
    hide_callback_from_access_log()
    access = logging.getLogger("uvicorn.access")
    caplog.set_level(logging.INFO, logger="uvicorn.access")

    access.info(
        '%s - "%s %s HTTP/%s" %d',
        "127.0.0.1:1",
        "GET",
        f"/api/zerodha/callback?request_token={CODE}&state=s",
        "1.1",
        303,
    )
    access.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:1", "GET", "/api/portfolio", "1.1", 200)

    assert CODE not in caplog.text and "callback" not in caplog.text
    assert "/api/portfolio" in caplog.text
    assert len([f for f in access.filters if type(f).__name__ == "_HideCallback"]) == 1


def test_a_key_in_memory_only_works_without_a_file(kite, clock):
    zerodha = Zerodha(None, http=kite, now=lambda: clock.now)

    zerodha.save_key(KEY, SECRET)
    zerodha.exchange(CODE)

    assert zerodha.state() == "live"


def test_a_damaged_file_means_no_key(tmp_path):
    path = tmp_path / "zerodha.json"
    path.write_text("{not json")

    assert Zerodha(path).state() == "no_key"


def test_exchange_refuses_without_a_key_and_never_calls_kite(kite, clock):
    zerodha = Zerodha(None, http=kite, now=lambda: clock.now)

    with pytest.raises(KiteError):
        zerodha.exchange(CODE)
    assert kite.calls == []


def test_share_lines_count_all_quantity_fields_and_merge_by_isin():
    rows = [
        {"tradingsymbol": "A", "isin": "I1", "quantity": 2, "average_price": 10, "last_price": 11},
        {
            "tradingsymbol": "A",
            "isin": "I1",
            "quantity": 0,
            "t1_quantity": 2,
            "collateral_quantity": 4,
            "average_price": 20,
        },
        {"tradingsymbol": "Z", "isin": "I2", "quantity": 0, "average_price": 5},
        {"tradingsymbol": "Y", "isin": "", "quantity": 1, "average_price": 5},
        {"tradingsymbol": "X", "isin": "I3", "quantity": 1, "average_price": 0},
        "junk",
    ]

    (merged,) = parse_shares(rows)

    assert merged.isin == "I1" and merged.quantity == 8
    assert merged.average_price == pytest.approx((2 * 10 + 6 * 20) / 8)
    assert parse_shares(None) == []


def test_fund_lines_read_the_isin_from_the_trading_symbol():
    (fund,) = parse_funds(
        [
            {
                "tradingsymbol": "inf000000009",
                "fund": "Name",
                "quantity": 3,
                "average_price": 10,
                "last_price": 12,
                "last_price_date": "2026-12-05",
            },
            {"tradingsymbol": "INF000000010", "quantity": 0, "average_price": 10},
        ]
    )

    assert (fund.isin, fund.nav, fund.nav_date) == ("INF000000009", 12, date(2026, 12, 5))


class Gate:
    """Holds chosen Kite calls open until released."""

    def __init__(self, kite, method):
        self.kite, self.method = kite, method
        self.reached, self.release = threading.Event(), threading.Event()

    def __call__(self, method, url, headers, form):
        if method == self.method:
            self.reached.set()
            assert self.release.wait(5)
        return self.kite(method, url, headers, form)


def gated(tmp_path, kite, clock, method):
    zerodha = Zerodha(
        tmp_path / "zerodha.json",
        http=kite,
        now=lambda: clock.now,
        clock=lambda: clock.tick,
    )
    zerodha.save_key(KEY, SECRET)
    zerodha.exchange(CODE)
    gate = Gate(kite, method)
    zerodha._http = gate
    return zerodha, gate


def in_thread(call):
    thread = threading.Thread(target=call)
    thread.start()
    return thread


def test_state_answers_while_a_holdings_call_is_open(tmp_path, kite, clock):
    zerodha, gate = gated(tmp_path, kite, clock, "GET")
    thread = in_thread(zerodha.live)
    assert gate.reached.wait(5)

    assert zerodha.state() == "live"

    gate.release.set()
    thread.join(5)


def test_overlapping_live_calls_store_the_result_once(tmp_path, kite, clock):
    zerodha, gate = gated(tmp_path, kite, clock, "GET")
    results = []
    threads = [in_thread(lambda: results.append(zerodha.live())) for _ in range(2)]
    assert gate.reached.wait(5)
    gate.release.set()
    for thread in threads:
        thread.join(5)

    assert [state for state, _ in results] == ["live", "live"]
    assert results[0][1] is results[1][1] is zerodha._live[1]


@pytest.mark.parametrize("action", ["disconnect", "remove_key"])
def test_the_lock_is_free_during_the_logout_call(tmp_path, kite, clock, action):
    zerodha, gate = gated(tmp_path, kite, clock, "DELETE")
    thread = in_thread(getattr(zerodha, action))
    assert gate.reached.wait(5)

    assert zerodha.state() == "live"

    gate.release.set()
    thread.join(5)
    assert zerodha.state() == ("off" if action == "disconnect" else "no_key")


@pytest.mark.parametrize("action", ["disconnect", "remove_key"])
def test_a_new_token_saved_during_the_logout_is_kept(tmp_path, kite, clock, action):
    zerodha, gate = gated(tmp_path, kite, clock, "DELETE")
    thread = in_thread(getattr(zerodha, action))
    assert gate.reached.wait(5)
    kite.exchange = (200, {"status": "success", "data": {"access_token": "newaccesstoken"}})

    zerodha.exchange(CODE)

    gate.release.set()
    thread.join(5)
    assert zerodha.state() == "live"
    assert json.loads((tmp_path / "zerodha.json").read_text())["access_token"] == "newaccesstoken"


class NthCall(Gate):
    """Holds only the n-th call of the chosen method open."""

    def __init__(self, kite, method, n):
        super().__init__(kite, method)
        self.n, self.seen = n, 0

    def __call__(self, method, url, headers, form):
        if method == self.method:
            self.seen += 1
            if self.seen == self.n:
                self.reached.set()
                assert self.release.wait(5)
        return self.kite(method, url, headers, form)


def test_the_retry_after_a_credential_change_does_not_hold_the_lock(tmp_path, kite, clock):
    zerodha, first = gated(tmp_path, kite, clock, "GET")
    thread = in_thread(zerodha.live)
    assert first.reached.wait(5)
    kite.exchange = (200, {"status": "success", "data": {"access_token": "newaccesstoken"}})
    zerodha.exchange(CODE)
    retry = NthCall(kite, "GET", 2)
    zerodha._http = retry
    first.release.set()
    assert retry.reached.wait(5)

    answers = []
    asker = in_thread(lambda: answers.append(zerodha.state()))
    asker.join(2)
    stalled = asker.is_alive()

    retry.release.set()
    thread.join(5)
    asker.join(5)
    assert not stalled
    assert answers == ["live"]


@pytest.mark.parametrize(("action", "expected"), [("remove_key", "no_key"), ("save_key", "off")])
def test_a_token_dropped_during_the_logout_does_not_cancel_the_change(
    tmp_path, kite, clock, action, expected
):
    zerodha, gate = gated(tmp_path, kite, clock, "DELETE")
    args = ("newkey", "newsecret") if action == "save_key" else ()
    thread = in_thread(lambda: getattr(zerodha, action)(*args))
    assert gate.reached.wait(5)

    zerodha._drop_token()  # what live() does when Kite refuses the token being logged out

    gate.release.set()
    thread.join(5)
    assert zerodha.state() == expected
    if action == "save_key":
        assert json.loads((tmp_path / "zerodha.json").read_text())["api_key"] == "newkey"


def test_a_new_key_is_saved_even_if_a_new_token_arrives_during_the_logout(tmp_path, kite, clock):
    zerodha, gate = gated(tmp_path, kite, clock, "DELETE")
    thread = in_thread(lambda: zerodha.save_key("newkey", "newsecret"))
    assert gate.reached.wait(5)
    kite.exchange = (200, {"status": "success", "data": {"access_token": "newaccesstoken"}})

    zerodha.exchange(CODE)

    gate.release.set()
    thread.join(5)
    assert zerodha.state() == "off"
    assert json.loads((tmp_path / "zerodha.json").read_text())["api_key"] == "newkey"
