"""In-memory MarketSource fed from fixture files. Every test above the adapter uses this.

Fixture folder layout (all JSON, all optional):
    instruments.json          [{symbol, name, isin?, series?, sector?, is_index?}]
    bars.json                 {symbol: [{date, open, high, low, close, prev_close?, volume, ...}]}
    index_bars.json           same shape, keyed by index name
    corporate_actions.json    [{symbol, ex_date, kind, adjustment_factor?, purpose?, ...}]
    quotes.json               [{symbol, price, change, time}]
    index_constituents.json   {index: [symbol]}
"""

import json
from datetime import date, datetime
from pathlib import Path

from opentickertx.source import Bar, CorporateAction, Instrument, Quote


class FakeMarketSource:
    def __init__(self, fixture_dir: Path):
        self._dir = Path(fixture_dir)

    def _load(self, name: str, default):
        path = self._dir / name
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default

    @staticmethod
    def _bars(symbol: str, rows: list[dict], start: date, end: date) -> list[Bar]:
        bars = [Bar(symbol=symbol, **{**r, "date": date.fromisoformat(r["date"])}) for r in rows]
        return [b for b in bars if start <= b.date <= end]

    def list_instruments(self) -> list[Instrument]:
        return [Instrument(**r) for r in self._load("instruments.json", [])]

    def fetch_bars(self, symbol: str, start: date, end: date) -> list[Bar]:
        rows = self._load("bars.json", {}).get(symbol, [])
        return self._bars(symbol, rows, start, end)

    def fetch_latest_bars(self, symbols: list[str]) -> list[Bar]:
        all_bars = self._load("bars.json", {})
        latest = []
        for s in symbols:
            bars = self._bars(s, all_bars.get(s, []), date.min, date.max)
            if bars:
                latest.append(max(bars, key=lambda b: b.date))
        return latest

    def fetch_index_bars(self, index: str, start: date, end: date) -> list[Bar]:
        rows = self._load("index_bars.json", {}).get(index, [])
        return self._bars(index, rows, start, end)

    def fetch_corporate_actions(self, symbol: str, start: date, end: date) -> list[CorporateAction]:
        actions = [
            CorporateAction(**{**r, "ex_date": date.fromisoformat(r["ex_date"])})
            for r in self._load("corporate_actions.json", [])
            if r["symbol"] == symbol
        ]
        return [a for a in actions if start <= a.ex_date <= end]

    def fetch_quotes(self, symbols: list[str]) -> list[Quote]:
        return [
            Quote(**{**r, "time": datetime.fromisoformat(r["time"])})
            for r in self._load("quotes.json", [])
            if r["symbol"] in symbols
        ]

    def fetch_index_constituents(self, index: str) -> list[str]:
        return self._load("index_constituents.json", {}).get(index, [])
