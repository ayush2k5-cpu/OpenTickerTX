import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from opentickertx import nse_source
from opentickertx.nse_source import LIST_CAP, LIVE_URL, NseError, NseMcpSource
from opentickertx.refresh import Refresher
from opentickertx.source import Bar, Quote

NSE = Path(__file__).parent / "fixtures" / "nse"


def fixture(name: str) -> dict:
    return json.loads((NSE / f"{name}.json").read_text(encoding="utf-8"))["content"]


class Replies:
    """Caller that answers from a function and records every call."""

    def __init__(self, answer):
        self.answer = answer
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url, tool, args):
        self.calls.append((tool, args))
        return self.answer(tool, args)


def source(answer, sleeps=None) -> tuple[NseMcpSource, Replies]:
    replies = Replies(answer)
    sleeps = [] if sleeps is None else sleeps
    return NseMcpSource(replies, sleep=sleeps.append), replies


def test_refresh_closes_its_sessions_without_closing_web_session(con, monkeypatch):
    opened = []

    async def serve(session, queue, ready):
        opened.append(session)
        ready.set_result(None)
        while True:
            tool, _, reply = await queue.get()
            data = fixture("live_stock_quote") if tool == "cm_get_stock_quote" else {}
            reply.set_result(
                SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps(data))])
            )

    monkeypatch.setattr(nse_source._McpSession, "_serve", serve)
    src = NseMcpSource()
    refresh = Refresher(con, src, today=lambda: date(2026, 11, 20))

    with ThreadPoolExecutor(max_workers=1) as web:
        try:
            quotes = web.submit(src.fetch_quotes, ["ACME"]).result()
            assert quotes
            web_session = opened[0]

            assert refresh.run()
            refresh_sessions = opened[1:]
            assert len(refresh_sessions) >= 2
            assert all(session.closed for session in refresh_sessions)
            assert not web_session.closed
            assert web.submit(src.fetch_quotes, ["ACME"]).result() == quotes
            assert opened == [web_session, *refresh_sessions]
        finally:
            web.submit(src.close).result()


def test_history_maps_fields_and_stops_at_start():
    src, replies = source(lambda tool, args: fixture("eod_stock_history"))

    bars = src.fetch_bars("ACME", date(2026, 8, 13), date(2026, 11, 13))

    assert len(bars) == 63
    first = bars[0]
    assert (first.symbol, first.date, first.close, first.prev_close) == (
        "ACME",
        date(2026, 8, 13),
        500.0,
        495.0,
    )
    assert (first.volume, first.turnover) == (100000, 50000000.0)
    assert len(replies.calls) == 1
    assert replies.calls[0][1] == {"symbol": "ACME", "months": 3, "endDate": "2026-11-13"}


def test_history_drops_t0_settlement_rows():
    data = fixture("eod_stock_history")
    data["data"][1] = dict(data["data"][1], series="T0", volume=1)
    src, _ = source(lambda tool, args: data)

    bars = src.fetch_bars("ACME", date(2026, 8, 13), date(2026, 11, 13))

    assert len(bars) == 62
    assert all(b.volume > 1 for b in bars)


def test_history_and_latest_quotes_drop_other_securities_of_the_same_company():
    data = fixture("eod_stock_history")
    for i, series in enumerate(("N5", "P1", "BE")):
        data["data"][i] = dict(data["data"][i], series=series)
    src, _ = source(lambda tool, args: data)

    assert len(src.fetch_bars("ACME", date(2026, 8, 13), date(2026, 11, 13))) == 61

    day = {"date": "2026-11-13", "open": 5, "high": 6, "low": 4, "close": 5, "volume": 1}
    quotes = [
        day | {"symbol": "BOND", "series": "N1"},
        day | {"symbol": "SHARE", "series": "EQ"},
        day | {"symbol": "PLAIN"},
    ]
    src, _ = source(lambda tool, args: {"quotes": quotes})

    assert [b.symbol for b in src.fetch_latest_bars(["BOND", "SHARE", "PLAIN"])] == [
        "SHARE",
        "PLAIN",
    ]


def test_history_asks_again_until_the_share_row_appears():
    good = fixture("eod_stock_history")
    bond = dict(good, data=[dict(row) for row in good["data"]])
    bond["data"][0]["series"] = bond["data"][1]["series"] = "N5"
    second = dict(good, data=[dict(row) for row in good["data"]])
    second["data"][1]["series"] = "N5"
    answers = [bond, second, bond, bond]
    src, replies = source(lambda tool, args: answers.pop(0))

    bars = src.fetch_bars("ACME", date(2026, 8, 13), date(2026, 11, 13))

    # One day turns up on the second ask; the other never does and stays a gap.
    assert len(bars) == 62
    assert len(replies.calls) == 4


def test_index_history_fills_a_skipped_stretch_and_stops_where_data_ends():
    def row(day):
        return {"date": day, "open": 10, "high": 11, "low": 9, "close": 10}

    replies_by_end = {
        # The reply starts well after the window asked for, and next_end_date skips the rest.
        "2025-11-20": {"data": [row("2024-12-02")], "next_end_date": "2024-11-19"},
        "2024-12-01": {
            "data": [row("2024-11-29"), row("2024-10-07")],
            "next_end_date": "2023-12-01",
        },
        "2024-10-06": {"error": "No data for index 'Nifty 50' between 2023-10-06 and 2024-10-06"},
    }
    src, replies = source(lambda tool, args: replies_by_end[args["endDate"]])

    bars = src.fetch_index_bars("Nifty 50", date(2021, 12, 1), date(2025, 11, 20))

    assert [b.date for b in bars] == [date(2024, 10, 7), date(2024, 11, 29), date(2024, 12, 2)]
    assert [c[1]["endDate"] for c in replies.calls] == ["2025-11-20", "2024-12-01", "2024-10-06"]


def test_index_history_older_than_the_source_comes_from_the_second_source():
    def answer(tool, args):
        if args["endDate"] == "2025-11-20":
            row = {"date": "2024-10-07", "open": 10, "high": 11, "low": 9, "close": 10}
            return {"data": [row], "next_end_date": None}
        return {"error": "No data for index 'Nifty 50'"}

    asked = []

    def older(index, start, end):
        asked.append((index, start, end))
        return [Bar(index, start, 1, 1, 1, 1, None, 0)]

    src = NseMcpSource(lambda url, tool, args: answer(tool, args), older_index=older)

    bars = src.fetch_index_bars("Nifty 50", date(2021, 12, 1), date(2025, 11, 20))

    assert [b.date for b in bars] == [date(2021, 12, 1), date(2024, 10, 7)]
    assert asked == [("Nifty 50", date(2021, 12, 1), date(2024, 10, 6))]
    # A start that only misses a weekend and holidays asks no one else.
    src.fetch_index_bars("Nifty 50", date(2024, 10, 1), date(2025, 11, 20))
    assert len(asked) == 1


def test_history_chains_windows_with_next_end_date():
    window = fixture("eod_stock_history")

    def answer(tool, args):
        if args["endDate"] == "2026-11-13":
            return window
        return {"data": [], "next_end_date": None}

    src, replies = source(answer)
    bars = src.fetch_bars("ACME", date(2026, 1, 1), date(2026, 11, 13))

    assert len(bars) == 63
    assert [c[1]["endDate"] for c in replies.calls] == ["2026-11-13", "2026-08-12"]


def test_history_filters_rows_outside_the_range():
    src, _ = source(lambda tool, args: fixture("eod_stock_history"))

    bars = src.fetch_bars("ACME", date(2026, 11, 1), date(2026, 11, 10))

    assert bars and all(date(2026, 11, 1) <= b.date <= date(2026, 11, 10) for b in bars)


def test_symbol_not_found_means_no_bars():
    src, _ = source(lambda tool, args: {"error": "Symbol not found: NEWCO"})

    assert src.fetch_bars("NEWCO", date(2026, 1, 1), date(2026, 2, 1)) == []


def test_index_history_maps_fields():
    src, replies = source(lambda tool, args: fixture("eod_index_history_nifty50"))

    bars = src.fetch_index_bars("Nifty 50", date(2026, 10, 13), date(2026, 11, 13))

    assert replies.calls[0][1] == {"indexName": "Nifty 50", "months": 12, "endDate": "2026-11-13"}
    assert len(bars) == 22
    first = bars[0]
    assert (first.symbol, first.close, first.prev_close) == ("Nifty 50", 10000.0, 9990.0)
    assert first.turnover == pytest.approx(2000.0 * 1e7)


def test_vix_without_volume_maps_to_zero():
    src, _ = source(lambda tool, args: fixture("eod_index_history_vix"))

    bars = src.fetch_index_bars("India VIX", date(2026, 10, 13), date(2026, 11, 13))

    assert bars[0].volume == 0 and bars[0].turnover is None


def test_quotes_map_cmmkt_fixture_and_skip_missing_symbols():
    calls = []

    def answer(url, tool, args):
        calls.append((url, tool, args))
        if args["symbol"] == "MISSING":
            return {"error": "Symbol not found"}
        return fixture("live_stock_quote")

    quotes = NseMcpSource(answer).fetch_quotes(["MISSING", "ACME", "ACME"])

    assert calls == [
        (LIVE_URL, "cm_get_stock_quote", {"symbol": "MISSING"}),
        (LIVE_URL, "cm_get_stock_quote", {"symbol": "ACME"}),
    ]
    assert quotes == [
        Quote("ACME", 505.0, 5.0, datetime.fromisoformat("2026-11-20T16:00:28+05:30"))
    ]


def test_bulk_quote_maps_latest_bars_and_batches_fifty():
    quote = fixture("eod_bulk_quote")
    src, replies = source(lambda tool, args: quote)

    bars = src.fetch_latest_bars([f"S{n}" for n in range(120)])

    assert [len(c[1]["symbols"]) for c in replies.calls] == [50, 50, 20]
    reliance = [b for b in bars if b.symbol == "ACME"][0]
    assert (reliance.date, reliance.close, reliance.prev_close, reliance.volume) == (
        date(2026, 11, 20),
        505.0,
        500.0,
        250000,
    )
    assert reliance.turnover == pytest.approx(505.0 * 250000)


@pytest.mark.parametrize(
    ("fixture_name", "rows_key"),
    [
        ("eod_stock_history", "data"),
        ("eod_index_history_vix", "data"),
        ("eod_bulk_quote", "quotes"),
    ],
)
def test_bar_paths_drop_invalid_rows_with_one_warning(fixture_name, rows_key, caplog):
    data = fixture(fixture_name)
    data["next_end_date"] = None
    valid = data[rows_key][0]
    data[rows_key] = [
        valid,
        dict(valid, open=0),
        dict(valid, high=float("inf")),
        dict(valid, low=-1),
        dict(valid, close=float("nan")),
        dict(valid, high=valid["low"] / 2),
        dict(valid, volume=-1),
        dict(valid, volume=float("nan")),
        dict(valid, date="2099-01-01"),
    ]
    src, _ = source(lambda tool, args: data)
    start, end = date(2026, 8, 13), date(2026, 11, 28)

    if fixture_name == "eod_stock_history":
        bars = src.fetch_bars("ACME", start, end)
    elif fixture_name == "eod_index_history_vix":
        bars = src.fetch_index_bars("India VIX", start, end)
        assert bars[0].volume == 0
    else:
        bars = src.fetch_latest_bars([f"S{n}" for n in range(51)])

    batches = 2 if rows_key == "quotes" else 1
    assert [bar.date.isoformat() for bar in bars] == [valid["date"]] * batches
    messages = [r.getMessage() for r in caplog.records if r.name == nse_source.__name__]
    assert messages == [f"Skipped {8 * batches} invalid NSE bar rows"]


def test_instrument_walk_splits_a_prefix_that_hits_the_cap():
    def stock(symbol):
        return {"symbol": symbol, "series": "EQ"}

    def answer(tool, args):
        assert args["limit"] == LIST_CAP
        prefix = args["symbolFilter"]
        if prefix == "A":
            return {"stocks": [stock(f"A{n:04d}") for n in range(LIST_CAP)]}
        if prefix == "AB":
            return {"stocks": [stock("ABC"), stock("ABD")]}
        if prefix == "T":
            return {"stocks": [stock("TCS")]}
        return {"stocks": []}

    src, replies = source(answer)
    instruments = src.list_instruments()

    symbols = {i.symbol for i in instruments}
    assert {"ABC", "ABD", "TCS", "A0000"} <= symbols
    assert len(symbols) == LIST_CAP + 3
    assert all(i.name is None and i.series == "EQ" for i in instruments)
    prefixes = [c[1]["symbolFilter"] for c in replies.calls]
    assert "AB" in prefixes and "ZZ" not in prefixes


def test_corporate_actions_maps_nse_response():
    src, replies = source(lambda tool, args: fixture("eod_corporate_actions"))

    actions = src.fetch_corporate_actions("ACME", date(2023, 6, 1), date(2024, 11, 1))

    assert replies.calls == [
        (
            "get_corporate_actions",
            {"symbol": "ACME", "fromDate": "2023-06-01", "toDate": "2024-11-01"},
        )
    ]
    assert [(a.symbol, a.ex_date, a.kind, a.purpose, a.adjustment_factor) for a in actions] == [
        ("ACME", date(2023, 6, 1), "other", "Demerger", 1.0),
        ("ACME", date(2023, 9, 1), "dividend", "Dividend - Rs 2 Per Share", 1.0),
        ("ACME", date(2024, 9, 2), "dividend", "Dividend - Rs 3 Per Share", 1.0),
        ("ACME", date(2024, 11, 1), "bonus", "Bonus 1:1", 0.5),
    ]


@pytest.mark.parametrize("kind", ["split", "bonus"])
@pytest.mark.parametrize("factor", [0.0009, 1001, float("nan")])
def test_corporate_actions_rejects_invalid_adjustment_factor(kind, factor):
    data = fixture("eod_corporate_actions")
    data["actions"] = [dict(data["actions"][0], actionType=kind, adjustmentFactor=factor)]
    src, _ = source(lambda tool, args: data)

    with pytest.raises(NseError, match=f"invalid {kind} adjustment factor"):
        src.fetch_corporate_actions("ACME", date(2023, 6, 1), date(2024, 11, 1))


def test_instrument_fixture_shape_maps_symbol_and_series():
    src, _ = source(lambda tool, args: fixture("live_equity_stocks"))

    got = {i.symbol: i.series for i in src.list_instruments()}

    assert got["ACME"] == "EQ" and got["ACMEINFRA"] == "BE"


def test_json_error_key_is_a_failed_call_and_is_not_retried():
    src, replies = source(lambda tool, args: {"error": "bad request"})

    with pytest.raises(NseError, match="bad request"):
        src.fetch_latest_bars(["TCS"])
    assert len(replies.calls) == 1


def test_transient_errors_retry_with_backoff_then_succeed():
    attempts = []
    quote = fixture("eod_bulk_quote")

    def answer(tool, args):
        attempts.append(1)
        if len(attempts) < 3:
            raise ConnectionError("dropped")
        return quote

    sleeps: list[float] = []
    src, _ = source(answer, sleeps)

    assert len(src.fetch_latest_bars(["TCS"])) == 3
    assert sleeps == [1.0, 2.0]


def test_transient_errors_give_up_after_the_retry_budget():
    def answer(tool, args):
        raise TimeoutError("slow")

    src, replies = source(answer)

    with pytest.raises(NseError, match="TimeoutError"):
        src.fetch_latest_bars(["TCS"])
    assert len(replies.calls) == 3


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("OTX_LIVE"), reason="set OTX_LIVE=1 to call NSE")
def test_live_smoke_bulk_quote_and_history():
    src = NseMcpSource()

    latest = src.fetch_latest_bars(["RELIANCE"])
    assert latest and latest[0].close > 0
    bars = src.fetch_bars("RELIANCE", latest[0].date.replace(day=1), latest[0].date)
    assert bars
