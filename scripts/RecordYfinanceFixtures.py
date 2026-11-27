"""Record real yfinance responses as small test fixtures.

Run by hand only (needs network). Keeps only the rows and info keys the adapter reads, so the
fixtures stay small: they are for tests, not a data copy.
"""

import json
from pathlib import Path

import yfinance

from opentickertx.yfinance_source import BALANCE_ROWS, CASH_ROWS, INCOME_ROWS

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "yfinance"
SYMBOLS = ["HDFCBANK", "TCS", "INFY"]
INFO_KEYS = [
    "marketCap",
    "trailingPE",
    "priceToBook",
    "enterpriseToEbitda",
    "dividendYield",
    "sector",
    "industry",
    "financialCurrency",
]
FRAMES = {
    "income_stmt": INCOME_ROWS,
    "balance_sheet": BALANCE_ROWS,
    "cashflow": CASH_ROWS,
    "quarterly_income_stmt": INCOME_ROWS,
    "quarterly_balance_sheet": BALANCE_ROWS,
    "quarterly_cashflow": CASH_ROWS,
}


def frame_json(frame, rows: dict[str, str]) -> dict:
    """{row label: {period end: value}}, wanted rows only."""
    keep = frame.loc[[r for r in rows.values() if r in frame.index]]
    return {
        row: {str(col.date()): (None if v != v else float(v)) for col, v in keep.loc[row].items()}
        for row in keep.index
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for symbol in SYMBOLS:
        t = yfinance.Ticker(f"{symbol}.NS")
        data = {"info": {k: t.info.get(k) for k in INFO_KEYS}}
        for attr, rows in FRAMES.items():
            data[attr] = frame_json(getattr(t, attr), rows)
        path = OUT / f"{symbol.lower()}.json"
        path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
        print(f"{path.name}: {path.stat().st_size} bytes")


if __name__ == "__main__":
    main()
