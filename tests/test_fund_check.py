import json

from opentickertx.fake_source import FakeMarketSource
from opentickertx.refresh import FUND_CHECK_GIVE_UP, Refresher


def make_source(tmp_path, symbols):
    bar = {
        "date": "2026-11-19",
        "open": 10,
        "high": 10,
        "low": 10,
        "close": 10,
        "prev_close": 10,
        "volume": 1,
    }
    files = {
        "instruments": [{"symbol": s, "series": "EQ"} for s in symbols],
        "bars": {s: [bar] for s in symbols},
    }
    for name, value in files.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")
    return FakeMarketSource(tmp_path)


def flags(con):
    return dict(
        con.execute("SELECT symbol, is_fund FROM instruments WHERE NOT is_index").fetchall()
    )


def test_refresh_marks_funds_once_and_asks_again_only_about_unknown_ones(tmp_path, con):
    asked = []
    answers = {"FUND": True, "SHARE": False, "MYSTERY": None}

    def check(symbol):
        asked.append(symbol)
        if symbol == "BROKEN":
            raise RuntimeError("no answer")
        return answers[symbol]

    source = make_source(tmp_path, ["BROKEN", "FUND", "MYSTERY", "SHARE"])
    refresher = Refresher(con, source, fund_check=check)

    assert refresher.run() is True
    assert flags(con) == {"BROKEN": None, "FUND": True, "MYSTERY": None, "SHARE": False}

    asked.clear()
    assert refresher.run() is True
    assert sorted(asked) == ["BROKEN", "MYSTERY"]


def test_fund_check_gives_up_when_every_lookup_fails_and_the_refresh_still_succeeds(tmp_path, con):
    asked = []

    def check(symbol):
        asked.append(symbol)
        raise RuntimeError("throttled")

    symbols = [f"S{n:03d}" for n in range(FUND_CHECK_GIVE_UP * 4)]
    refresher = Refresher(con, make_source(tmp_path, symbols), fund_check=check)

    assert refresher.run() is True
    assert len(asked) < len(symbols)
    assert set(flags(con).values()) == {None}
    assert refresher.status()["last_error"] is None
