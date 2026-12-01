"""Tell ETFs and other funds apart from company shares, using yfinance. See docs/DataSources.md."""

import re
from collections.abc import Callable
from typing import Any

# Yahoo types Indian ETFs as ordinary equity. Their names say what they are, and they have no
# sector. Requiring both keeps a company with such a word in its name.
FUND_NAME = re.compile(r"\bETF\b|\bBeES\b|exchange traded|mutual fund|AMC\s*-", re.IGNORECASE)
# Yahoo sometimes types a listed fund as the index it tracks, under the index's name.
FUND_TYPES = {"ETF", "MUTUALFUND", "INDEX"}


def _default_ticker(symbol: str):
    import yfinance

    return yfinance.Ticker(f"{symbol}.NS")


def yahoo_is_fund(symbol: str, ticker: Callable[[str], Any] = _default_ticker) -> bool | None:
    """True for a fund, False for anything else Yahoo can name, None when Yahoo cannot say."""
    info = ticker(symbol).info or {}
    name = info.get("longName") or info.get("shortName")
    if not name:
        return None
    if info.get("quoteType") in FUND_TYPES:
        return True
    return not info.get("sector") and bool(FUND_NAME.search(name))
