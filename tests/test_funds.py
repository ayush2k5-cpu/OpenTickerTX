import io
from datetime import date, datetime, timedelta
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from opentickertx import cli
from opentickertx.amfi import AmfiError, parse
from opentickertx.api import create_app
from opentickertx.fake_source import FakeMarketSource
from opentickertx.fund_navs import (
    REFRESH_AFTER,
    RETRY_AFTER,
    FundNavUpdater,
    refresh_held,
    store_navs,
)
from opentickertx.refresh import Refresher
from opentickertx.routes import portfolio_import
from opentickertx.source import IST
from tests.test_amfi import HEADER

PORTFOLIO = "/api/portfolio"
FUNDS = f"{PORTFOLIO}/funds"
ONE, TWO, THREE = "INF000000001", "INF000000002", "INF000000003"
TODAY = date.today()


def listing(*rows: tuple[str, str, float, date]) -> str:
    """AMFI-style text for (isin, name, nav, date) rows."""
    lines = [HEADER]
    for n, (isin, name, nav, day) in enumerate(rows):
        lines.append(f"{n};{isin};-;{name};;;{nav};{day:%d-%b-%Y}")
    return "\n".join(lines)


def standard(day: date = TODAY, one_nav: float = 110.0) -> str:
    return listing(
        (ONE, "Example Large Cap Fund", one_nav, day),
        (TWO, "Sample Bond Fund", 10.0, day),
        (THREE, "Sample Bond Fund Growth", 20.0, day),
    )


class FakeAmfi:
    def __init__(self, text: str | None = None):
        self.text = text or standard()
        self.calls = 0
        self.down = False

    def schemes(self):
        self.calls += 1
        if self.down:
            raise AmfiError("The AMFI NAV file could not be read")
        return parse(self.text)


@pytest.fixture
def amfi():
    return FakeAmfi()


@pytest.fixture
def client(con, web_dist, amfi):
    source = FakeMarketSource(Path(__file__).parent / "fixtures")
    app = create_app(con, web_dist, Refresher(con, source), amfi=amfi)
    return TestClient(app, base_url="http://127.0.0.1")


def add(client, isin=ONE, account="Zerodha", quantity=10, average_price=100):
    return client.post(
        FUNDS,
        json={
            "account": account,
            "isin": isin,
            "quantity": quantity,
            "average_price": average_price,
        },
    )


def portfolio(client):
    response = client.get(PORTFOLIO)
    assert response.status_code == 200
    return response.json()


def navs(con):
    return con.execute(
        "SELECT isin, nav, nav_date, previous_nav, previous_date FROM fund_navs ORDER BY isin"
    ).fetchall()


def test_search_waits_for_three_characters_and_needs_every_word(client, amfi):
    assert client.get(f"{FUNDS}/search", params={"q": "ex"}).status_code == 422
    assert client.get(f"{FUNDS}/search", params={"q": " e x "}).status_code == 422
    assert client.get(f"{FUNDS}/search").status_code == 422
    assert amfi.calls == 0

    found = client.get(f"{FUNDS}/search", params={"q": "LARGE exam"}).json()
    assert found == [
        {"isin": ONE, "name": "Example Large Cap Fund", "nav": 110.0, "nav_date": TODAY.isoformat()}
    ]
    assert [x["isin"] for x in client.get(f"{FUNDS}/search", params={"q": "bond"}).json()] == [
        TWO,
        THREE,
    ]
    assert client.get(f"{FUNDS}/search", params={"q": "bond large"}).json() == []


def test_search_returns_at_most_twenty(client, amfi):
    amfi.text = listing(*((f"INF{n:09d}", f"Made Up Fund {n:02d}", 1.0, TODAY) for n in range(25)))
    assert len(client.get(f"{FUNDS}/search", params={"q": "made"}).json()) == 20


def test_search_says_503_when_amfi_cannot_be_read(client, amfi):
    amfi.down = True
    assert client.get(f"{FUNDS}/search", params={"q": "bond"}).status_code == 503


def test_add_stores_the_holding_and_its_nav_at_once(client, con, amfi):
    assert add(client, " inf000000001 ", " Zerodha ").status_code == 201

    assert navs(con) == [(ONE, 110.0, TODAY, None, None)]
    fund = portfolio(client)["funds"][0]
    assert fund["lines"][0] == {
        "id": fund["lines"][0]["id"],
        "account": "Zerodha",
        "quantity": 10,
        "average_price": 100,
        "source": "manual",
        "entered_on": TODAY.isoformat(),
    }
    assert {k: v for k, v in fund.items() if k != "lines"} == {
        "isin": ONE,
        "name": "Example Large Cap Fund",
        "quantity": 10,
        "average_price": 100,
        "invested": 1000,
        "nav": 110,
        "nav_date": TODAY.isoformat(),
        "old": False,
        "value": 1100,
        "gain": 100,
        "gain_pct": pytest.approx(10),
        "day_change": None,
        "share_pct": 100,
    }
    assert portfolio(client)["accounts"] == ["Zerodha"]


def test_add_status_codes(client, con, amfi):
    assert add(client, "INF999999999").status_code == 404
    assert add(client).status_code == 201
    assert add(client, quantity=99).status_code == 409
    assert add(client, account="Other").status_code == 201
    for fields in (
        {"account": "  "},
        {"account": "A" * 41},
        {"quantity": 0},
        {"average_price": -1},
        {"quantity": "NaN"},
    ):
        assert add(client, TWO, **fields).status_code == 422
    amfi.down = True
    assert add(client, TWO).status_code == 503
    assert [f["isin"] for f in portfolio(client)["funds"]] == [ONE]
    assert portfolio(client)["funds"][0]["quantity"] == 20


def test_edit_and_delete(client, con):
    add(client)
    add(client, TWO)
    first = portfolio(client)["funds"][0]["lines"][0]
    path = f"{FUNDS}/{first['id']}"
    con.execute(
        "UPDATE fund_holdings SET entered_on = ? WHERE id = ?", [date(2026, 1, 1), first["id"]]
    )

    assert client.put(path, json={"quantity": 0, "average_price": 1}).status_code == 422
    assert client.put(path, json={"quantity": 2.5, "average_price": 40}).status_code == 204
    edited = con.execute(
        "SELECT quantity, average_price, entered_on FROM fund_holdings WHERE id = ?", [first["id"]]
    ).fetchone()
    assert edited == (2.5, 40, TODAY)

    assert client.delete(path).status_code == 204
    assert client.delete(path).status_code == 404
    assert client.put(path, json={"quantity": 1, "average_price": 1}).status_code == 404
    assert [row[0] for row in navs(con)] == [TWO]  # a NAV with no holding left is deleted


def test_delete_portfolio_also_removes_funds_and_navs(client, con, seed):
    seed.instruments("AAA")
    client.post(
        f"{PORTFOLIO}/holdings",
        json={"account": "Z", "symbol": "AAA", "quantity": 1, "average_price": 1},
    )
    add(client)

    assert client.delete(PORTFOLIO).status_code == 204

    assert con.execute("SELECT count(*) FROM fund_holdings").fetchone() == (0,)
    assert navs(con) == []
    assert portfolio(client)["funds"] == []


def stored_nav(con, day, nav=110.0):
    con.execute("DELETE FROM fund_navs")
    con.execute(
        "INSERT INTO fund_navs (isin, name, nav, nav_date) VALUES (?, 'Old', ?, ?)", [ONE, nav, day]
    )


def test_newer_same_and_older_nav_dates(con):
    day = date(2026, 12, 4)
    stored_nav(con, day)

    store_navs(con, parse(standard(day + timedelta(days=1), 120)), [ONE])
    assert navs(con) == [(ONE, 120, day + timedelta(days=1), 110, day)]

    store_navs(con, parse(standard(day + timedelta(days=1), 125)), [ONE])
    assert navs(con) == [(ONE, 125, day + timedelta(days=1), 110, day)]

    store_navs(con, parse(standard(day, 90)), [ONE])
    assert navs(con) == [(ONE, 125, day + timedelta(days=1), 110, day)]


def test_only_held_isins_are_stored(con, client):
    add(client)
    refresh_held(con, FakeAmfi())
    assert [row[0] for row in navs(con)] == [ONE]


def test_failed_download_keeps_stored_navs(client, con, amfi):
    add(client)
    amfi.down = True
    with pytest.raises(AmfiError):
        refresh_held(con, amfi)
    assert navs(con) == [(ONE, 110, TODAY, None, None)]


def test_refresh_requests_nothing_when_no_fund_is_held(con, amfi):
    assert not refresh_held(con, amfi)
    assert amfi.calls == 0


def hold(con, isin=ONE):
    con.execute(
        "INSERT INTO fund_holdings (account, isin, quantity, average_price, source, entered_on)"
        " VALUES ('Z', ?, 1, 1, 'manual', ?)",
        [isin, TODAY],
    )


def test_updater_waits_six_hours_after_success_and_an_hour_after_failure(con, amfi):
    now = [datetime(2026, 12, 4, 10, tzinfo=IST)]
    updater = FundNavUpdater(con, amfi, lambda: now[0])

    assert not updater.check()
    assert amfi.calls == 0
    hold(con)
    assert updater.check()
    now[0] += REFRESH_AFTER - timedelta(minutes=1)
    assert not updater.check()
    assert amfi.calls == 1
    now[0] += timedelta(minutes=1)
    amfi.down = True
    assert not updater.check()
    assert amfi.calls == 2
    now[0] += RETRY_AFTER - timedelta(minutes=1)
    assert not updater.check()
    assert amfi.calls == 2
    now[0] += timedelta(minutes=1)
    amfi.down = False
    assert updater.check()
    assert amfi.calls == 3


def test_command_line_update_refreshes_held_funds_and_survives_a_failure(
    con, amfi, monkeypatch, capsys
):
    monkeypatch.setattr(cli, "Amfi", lambda: amfi)
    hold(con)

    cli.update_fund_navs(con)
    assert [row[0] for row in navs(con)] == [ONE]

    amfi.down = True
    cli.update_fund_navs(con)
    assert "Could not update fund NAVs" in capsys.readouterr().out
    assert [row[0] for row in navs(con)] == [ONE]


def test_totals_and_shares_cover_shares_and_funds(client, con, seed):
    seed.instruments("AAA", "BBB")
    seed.metrics_latest("AAA", last_close=100, day_change_pct=10)
    for symbol in ("AAA", "BBB"):
        client.post(
            f"{PORTFOLIO}/holdings",
            json={"account": "Z", "symbol": symbol, "quantity": 2, "average_price": 50},
        )
    add(client, ONE, quantity=10, average_price=100)  # one NAV seen
    add(client, TWO, quantity=100, average_price=9)  # gets a previous NAV below
    add(client, THREE)  # no NAV: its row is removed below
    con.execute("DELETE FROM fund_navs WHERE isin = ?", [THREE])
    con.execute(
        "UPDATE fund_navs SET previous_nav = 8, previous_date = ?, nav_date = ? WHERE isin = ?",
        [TODAY - timedelta(days=10), TODAY - timedelta(days=9), TWO],
    )

    result = portfolio(client)

    # shares: AAA 200 priced (previous 181.82); funds: ONE 1100, TWO 1000 (previous 800)
    assert result["totals"]["invested"] == pytest.approx(100 + 1000 + 900)
    assert result["totals"]["value"] == pytest.approx(200 + 1100 + 1000)
    assert result["totals"]["unpriced"] == 2  # BBB share and THREE fund
    assert result["totals"]["funds_without_day_change"] == 1
    previous = 200 / 1.1 + 1100 + 800
    assert result["totals"]["day_change"] == pytest.approx(2300 - previous)
    one, two, three = result["funds"]
    assert [f["isin"] for f in (one, two, three)] == [ONE, TWO, THREE]
    assert two["old"] and two["day_change"] == pytest.approx(200)
    assert one["day_change"] is None and not one["old"]
    assert two["share_pct"] == pytest.approx(100 * 1000 / 2300)
    assert result["rows"][0]["share_pct"] == pytest.approx(100 * 200 / 2300)
    for key in ("nav", "value", "gain", "gain_pct", "day_change", "share_pct"):
        assert three[key] is None
    assert three["name"] == THREE


def fund_book(rows, shares=()):
    book = openpyxl.Workbook()
    equity = book.active
    equity.title = "Equity"
    equity.append(["Symbol", "ISIN", "Quantity Available", "Average Price"])
    for row in shares:
        equity.append(row)
    sheet = book.create_sheet("Mutual Funds")
    sheet.append(
        ["Symbol", "ISIN", "Quantity Available", "Quantity Pledged (Margin)", "Average Price"]
    )
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def preview(client, data):
    return client.post(
        f"{PORTFOLIO}/import/preview", params={"filename": "h.xlsx", "account": "Z"}, content=data
    )


def commit(client, lines=(), funds=None, **extra):
    body = {
        "account": "Z",
        "as_of": "2026-12-01",
        "lines": [{"symbol": s, "quantity": q, "average_price": p} for s, q, p in lines],
        **extra,
    }
    if funds is not None:
        body["funds"] = [{"isin": i, "quantity": q, "average_price": p} for i, q, p in funds]
    return client.post(f"{PORTFOLIO}/import/commit", json=body)


def held(con):
    return con.execute(
        "SELECT account, isin, quantity, average_price, source FROM fund_holdings ORDER BY 1, 2"
    ).fetchall()


def test_preview_matches_funds_by_isin_and_lists_the_rest(client, con):
    add(client, TWO, "Z")
    data = fund_book(
        [
            ["Whatever", ONE, 4, 1, 100],
            ["Whatever again", ONE, 6, 0, 120],
            ["Mystery Fund", "INF999999999", 1, 0, 5],
            ["Zero", THREE, 0, 0, 5],
            ["No Price", THREE, 1, 0, None],
        ]
    )

    body = preview(client, data).json()

    assert body["funds"] == [
        {
            "isin": ONE,
            "name": "Example Large Cap Fund",
            "quantity": 11,
            "average_price": pytest.approx(110.9091, abs=1e-4),
            "change": "added",
        }
    ]
    assert body["removed_funds"] == ["Sample Bond Fund"]
    assert body["not_imported"] == [
        {"label": "Mystery Fund", "reason": "no fund with this ISIN in AMFI's list"},
        {"label": "No Price", "reason": "no usable average price"},
    ]
    assert held(con) == [("Z", TWO, 10, 100, "manual")]


def test_preview_funds_is_null_without_a_fund_sheet_for_other_formats_and_when_amfi_is_down(
    client, amfi
):
    book = openpyxl.Workbook()
    book.active.title = "Equity"
    book.active.append(["Symbol", "ISIN", "Quantity Available", "Average Price"])
    out = io.BytesIO()
    book.save(out)
    assert preview(client, out.getvalue()).json()["funds"] is None

    csv = client.post(
        f"{PORTFOLIO}/import/preview",
        params={"filename": "h.csv", "account": "Z"},
        content=b"a,b,c\n",
    ).json()
    assert csv["funds"] is None

    amfi.down = True
    body = preview(client, fund_book([["Some Fund", ONE, 1, 0, 5]])).json()
    assert body["funds"] is None
    assert body["removed_funds"] == []
    assert body["not_imported"] == [
        {"label": "Some Fund", "reason": "The AMFI NAV file could not be read"}
    ]


def test_preview_of_an_empty_fund_sheet_asks_amfi_nothing(client, amfi):
    body = preview(client, fund_book([])).json()
    assert body["funds"] == []
    assert amfi.calls == 0


def test_commit_replaces_funds_only_when_a_list_is_given(client, con):
    assert add(client, TWO, "Z").status_code == 201
    assert add(client, TWO, "Other").status_code == 201

    assert commit(client, [], [(ONE, 3, 50)]).status_code == 204
    assert held(con) == [("Other", TWO, 10, 100, "manual"), ("Z", ONE, 3, 50, "import")]
    assert [row[0] for row in navs(con)] == [ONE, TWO]

    assert commit(client, [], [(ONE, 4, 60)]).status_code == 204
    assert held(con)[1] == ("Z", ONE, 4, 60, "import")

    seed_share = [("AAA", 1, 1)]
    con.execute("INSERT INTO instruments (symbol, is_index) VALUES ('AAA', FALSE)")
    assert commit(client, seed_share).status_code == 204  # funds left out: kept
    assert commit(client, seed_share, None).status_code == 204
    assert held(con)[1] == ("Z", ONE, 4, 60, "import")

    assert commit(client, seed_share, []).status_code == 204  # an empty list clears them
    assert held(con) == [("Other", TWO, 10, 100, "manual")]
    assert [row[0] for row in navs(con)] == [TWO]


def test_commit_with_nothing_to_save_is_refused(client, con):
    assert commit(client).status_code == 422
    assert commit(client, [], []).status_code == 422
    assert commit(client, [], [(ONE, 1, 1), (ONE.lower(), 2, 2)]).status_code == 422


def test_commit_refuses_unknown_funds_and_an_unreadable_list(client, con, amfi):
    assert commit(client, [], [("INF999999999", 1, 1)]).status_code == 404
    amfi.down = True
    assert commit(client, [], [(ONE, 1, 1)]).status_code == 503
    assert held(con) == []


def test_failed_commit_changes_nothing(client, con, monkeypatch):
    con.execute("INSERT INTO instruments (symbol, is_index) VALUES ('AAA', FALSE)")
    assert commit(client, [("AAA", 5, 10)], [(TWO, 1, 1)]).status_code == 204
    before = (held(con), navs(con), con.execute("SELECT * FROM holdings").fetchall())

    def fail(*args):
        raise RuntimeError("disk full")

    monkeypatch.setattr(portfolio_import, "store_navs", fail)
    with pytest.raises(RuntimeError):
        commit(client, [("AAA", 9, 99)], [(ONE, 7, 7)])

    assert (held(con), navs(con), con.execute("SELECT * FROM holdings").fetchall()) == before
