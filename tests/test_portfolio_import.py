import io
from datetime import date

import openpyxl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from opentickertx.amfi import Amfi
from opentickertx.portfolio_import import ImportFileError, read_holdings
from opentickertx.routes.deps import get_con
from opentickertx.routes.portfolio_import import router

HEADERS = [
    "Symbol",
    "ISIN",
    "Quantity Available",
    "Quantity Long Term",
    "Quantity Pledged (Margin)",
    "Quantity Pledged (Loan)",
    "Average Price",
]


def zerodha(rows, funds=()):
    book = openpyxl.Workbook()
    equity = book.active
    equity.title = "Equity"
    equity.append([None, "Equity Holdings Statement as on 2026-01-05"])
    equity.append([None, *HEADERS])
    for row in rows:
        equity.append([None, *row])
    mutual = book.create_sheet("Mutual Funds")
    mutual.append([None, "Symbol", "ISIN"])
    for name in funds:
        mutual.append([None, name, "INF0"])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


@pytest.fixture
def client(con):
    con.execute(
        """
        INSERT INTO instruments (symbol, isin, is_index) VALUES
            ('AAA', 'INE_A', FALSE), ('BBB', 'INE_B', FALSE), ('CCC', 'INE_C', FALSE),
            ('Nifty 50', NULL, TRUE)
        """
    )
    app = FastAPI()
    app.state.amfi = Amfi(lambda: "")
    app.include_router(router)
    app.dependency_overrides[get_con] = lambda: con.cursor()
    return TestClient(app)


def preview(client, data, name="h.xlsx", **params):
    return client.post(
        "/api/portfolio/import/preview",
        params={"filename": name, "account": "Z", **params},
        content=data,
    )


def commit(client, *lines, as_of="2026-01-05"):
    return client.post(
        "/api/portfolio/import/commit",
        json={
            "account": "Z",
            "as_of": as_of,
            "lines": [{"symbol": s, "quantity": q, "average_price": p} for s, q, p in lines],
        },
    )


def stored(con):
    return con.execute(
        "SELECT account, symbol, quantity, average_price FROM holdings ORDER BY account, symbol"
    ).fetchall()


def test_zerodha_preview_adds_pledged_matches_isin_and_lists_the_rest(client, con):
    data = zerodha(
        [
            ["AAA", "INE_A", 5, 5, 2, 1, 100],
            ["BBB-X", "INE_B", 1, 1, 0, 0, 50],
            ["ZZZ", "INE_Z", 1, 1, 0, 0, 10],
            ["CCC", "INE_C", 0, 0, 0, 0, 10],
        ],
    )

    body = preview(client, data).json()

    assert (body["format"], body["as_of"]) == ("zerodha", "2026-01-05")
    assert [(x["symbol"], x["quantity"], x["change"]) for x in body["lines"]] == [
        ("AAA", 8, "added"),
        ("BBB", 1, "added"),
    ]
    assert [x["label"] for x in body["not_imported"]] == ["ZZZ"]
    assert body["funds"] == []
    assert stored(con) == []


def test_commit_replaces_one_account_and_preview_shows_the_difference(client, con):
    con.execute(
        "INSERT INTO holdings (account, symbol, quantity, average_price, source, entered_on)"
        " VALUES ('Other', 'AAA', 1, 1, 'manual', '2026-01-01')"
    )
    assert commit(client, ("AAA", 5, 100), ("BBB", 2, 20)).status_code == 204

    body = preview(client, zerodha([["AAA", "", 6, 6, 0, 0, 100], ["CCC", "", 1, 1, 0, 0, 9]]))

    assert [x["change"] for x in body.json()["lines"]] == ["changed", "added"]
    assert body.json()["removed"] == ["BBB"]
    assert commit(client, ("AAA", 6, 100), ("CCC", 1, 9)).status_code == 204
    assert stored(con) == [("Other", "AAA", 1, 1), ("Z", "AAA", 6, 100), ("Z", "CCC", 1, 9)]


def test_commit_refuses_bad_lines_and_keeps_stored_ones(client, con):
    commit(client, ("AAA", 5, 100))

    assert commit(client).status_code == 422
    assert commit(client, ("AAA", 1, 1), ("aaa", 1, 1)).status_code == 422
    assert commit(client, ("Nifty 50", 1, 1)).status_code == 404
    assert commit(client, ("AAA", 0, 1)).status_code == 422
    assert commit(client, ("AAA", 1, 1), as_of=str(date(2999, 1, 1))).status_code == 422
    assert stored(con) == [("Z", "AAA", 5, 100)]


def test_other_csv_asks_for_columns_then_combines_repeated_stocks(client):
    data = b'My broker\nScrip,Qty,Avg cost,Note\nAAA,1,"1,000",x\naaa,3,2000,y\nBBB,x,5,z\n'

    asked = preview(client, data, "h.csv").json()
    assert asked["needs_mapping"] and asked["columns"] == ["Scrip", "Qty", "Avg cost", "Note"]

    body = preview(
        client,
        data,
        "h.csv",
        symbol_column="Scrip",
        quantity_column="Qty",
        average_column="Avg cost",
    ).json()
    assert body["lines"] == [
        {"symbol": "AAA", "quantity": 4, "average_price": 1750, "change": "added"}
    ]
    assert body["not_imported"] == [{"label": "BBB", "reason": "no usable quantity"}]


@pytest.mark.parametrize(
    ("name", "data"),
    [("h.pdf", b"x"), ("h.xlsx", b"not a zip"), ("h.csv", b""), ("h.csv", b"a" * 2_100_000)],
)
def test_unreadable_files_give_a_plain_error(client, name, data):
    assert preview(client, data, name).status_code == 422


def test_too_many_rows_are_refused():
    with pytest.raises(ImportFileError, match="more than"):
        read_holdings("h.csv", b"a,b,c\n" * 5001)
