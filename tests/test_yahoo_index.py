from datetime import date, datetime

import pytest

from opentickertx.yahoo_index import yahoo_index_bars


class Frame:
    def __init__(self, rows):
        self.rows = rows

    def iterrows(self):
        return iter(self.rows)


class Ticker:
    def __init__(self, rows):
        self.rows, self.asked = rows, []

    def __call__(self, symbol):
        self.asked.append(symbol)
        return self

    def history(self, **kwargs):
        self.asked.append((kwargs["start"], kwargs["end"]))
        return Frame(self.rows)


def row(day, close, volume=5.0):
    values = {"Open": close, "High": close, "Low": close, "Close": close, "Volume": volume}
    return datetime.fromisoformat(day), values


def test_maps_rows_in_range_and_skips_bad_ones():
    ticker = Ticker(
        [
            row("2024-01-03", 12.0, float("nan")),
            row("2024-01-02", 11.0),
            row("2024-01-04", float("nan")),
            row("2024-01-05", 14.0),
        ]
    )

    bars = yahoo_index_bars("Nifty 50", date(2024, 1, 1), date(2024, 1, 4), ticker)

    assert [(b.symbol, b.date, b.close, b.volume) for b in bars] == [
        ("Nifty 50", date(2024, 1, 2), 11.0, 5),
        ("Nifty 50", date(2024, 1, 3), 12.0, 0),
    ]
    assert ticker.asked == ["^NSEI", ("2024-01-01", "2024-01-05")]
    assert all(bar.source == "yahoo" for bar in bars)


def test_other_indices_are_not_asked_for():
    ticker = Ticker([])

    assert yahoo_index_bars("India VIX", date(2024, 1, 1), date(2024, 2, 1), ticker) == []
    assert ticker.asked == []


def test_an_empty_answer_is_a_failure():
    with pytest.raises(RuntimeError, match="no Nifty 50 history"):
        yahoo_index_bars("Nifty 50", date(2024, 1, 1), date(2024, 2, 1), Ticker([]))
