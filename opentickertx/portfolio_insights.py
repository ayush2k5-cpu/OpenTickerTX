from collections import defaultdict

from duckdb import DuckDBPyConnection

UNCLASSIFIED = "Unclassified"
YAHOO_TO_NIFTY = {
    "consumer defensive": "Fast Moving Consumer Goods",
    "energy": "Oil Gas & Consumable Fuels",
    "financial services": "Financial Services",
    "healthcare": "Healthcare",
    "real estate": "Realty",
    "technology": "Information Technology",
}


def _sector_by_symbol(con: DuckDBPyConnection, symbols: list[str]) -> dict[str, str]:
    sectors = con.execute(
        """
        SELECT held.symbol, i.sector, f.yf_sector
        FROM (SELECT unnest(?) AS symbol) held
        LEFT JOIN instruments i USING (symbol)
        LEFT JOIN fundamentals_latest f USING (symbol)
        """,
        [symbols],
    ).fetchall()
    return {
        symbol: (nifty or "").strip()
        or YAHOO_TO_NIFTY.get((yahoo or "").strip().casefold(), UNCLASSIFIED)
        for symbol, nifty, yahoo in sectors
    }


def _biggest_first(values: dict[str, float]) -> list[tuple[str, float]]:
    return sorted(values.items(), key=lambda item: (-item[1], item[0]))


def _notice(label: str, share_pct: float) -> str:
    share = f"{share_pct:.2f}".rstrip("0").rstrip(".")
    return f"{label} is {share}% of your portfolio."


def build_insights(
    con: DuckDBPyConnection, stocks: list[dict], funds: list[dict], portfolio_value: float
) -> dict:
    priced = [stock for stock in stocks if stock["value"] is not None and stock["value"] > 0]
    stock_values: dict[str, float] = defaultdict(float)
    scored_value = weighted_sum = 0.0
    for stock in priced:
        value = stock["value"]
        stock_values[stock["symbol"]] += value
        if stock["score"] is not None:
            scored_value += value
            weighted_sum += value * stock["score"]

    sector_values: dict[str, float] = defaultdict(float)
    if stock_values:
        for symbol, sector in _sector_by_symbol(con, list(stock_values)).items():
            sector_values[sector] += stock_values[symbol]

    notices = []
    split = []
    if portfolio_value > 0:
        for symbol, value in _biggest_first(stock_values):
            share_pct = 100 * value / portfolio_value
            if share_pct > 20:
                notices.append(_notice(symbol, share_pct))

        for sector, value in _biggest_first(sector_values):
            share_pct = 100 * value / portfolio_value
            if sector != UNCLASSIFIED and share_pct > 40:
                notices.append(_notice(sector, share_pct))

        fund_value = sum(fund["value"] for fund in funds if fund["value"] is not None)
        if fund_value > 0:
            sector_values["Mutual funds"] = fund_value
        split = [
            {"sector": sector, "share_pct": 100 * value / portfolio_value}
            for sector, value in _biggest_first(sector_values)
        ]

    stock_value = sum(stock_values.values())
    return {
        "sector_split": split,
        "concentration_notices": notices,
        "weighted_score": weighted_sum / scored_value if scored_value else None,
        "score_coverage_pct": 100 * scored_value / stock_value if stock_value else None,
    }
