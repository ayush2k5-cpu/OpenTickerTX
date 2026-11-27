"""In-memory FundamentalsSource fed from one fixture file. Tests above the adapter use this.

Fixture file `fundamentals.json`:
    {symbol: {"snapshot": {fetched_at, market_cap?, pe?, ...} | null,
              "periods": [{period_end, period_type, revenue?, ...}]}}
Symbols listed in `"fail"` (a top-level list) raise, to test per-symbol failure handling.
"""

import json
from datetime import date, datetime
from pathlib import Path

from opentickertx.fundamentals_source import FundamentalsSnapshot, StatementPeriod


class FakeFundamentalsSource:
    def __init__(self, fixture_dir: Path, file_name: str = "fundamentals.json"):
        path = Path(fixture_dir) / file_name
        self._data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        self.calls: list[tuple[str, str]] = []

    def _entry(self, symbol: str, call: str) -> dict:
        self.calls.append((call, symbol))
        if symbol in self._data.get("fail", []):
            raise RuntimeError(f"fake fetch failure for {symbol}")
        return self._data.get(symbol) or {}

    def fetch_statements(self, symbol: str) -> list[StatementPeriod]:
        rows = self._entry(symbol, "statements").get("periods", [])
        periods = [
            StatementPeriod(
                symbol=symbol, **{**r, "period_end": date.fromisoformat(r["period_end"])}
            )
            for r in rows
        ]
        return sorted(periods, key=lambda p: (p.period_type, p.period_end), reverse=True)

    def fetch_snapshot(self, symbol: str) -> FundamentalsSnapshot | None:
        snap = self._entry(symbol, "snapshot").get("snapshot")
        if not snap:
            return None
        return FundamentalsSnapshot(
            symbol=symbol, **{**snap, "fetched_at": datetime.fromisoformat(snap["fetched_at"])}
        )
