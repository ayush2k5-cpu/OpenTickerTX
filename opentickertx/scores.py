"""Six-pillar scorecard and Piotroski red flags, exactly as docs/ScorecardMaths.md sets them.

`write_scores` rebuilds scores_latest for every covered stock (one with a fundamentals row). It
runs after each fundamentals refresh and each price update, because performance and entry point
read metrics_latest.
"""

import json
import math
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from threading import Lock

PEER_MIN = 5
PIOTROSKI_MIN = 6
OVERALL_MIN = 4
_write_scores_lock = Lock()

# pillar id: [(input, lower is better)]
RANKED: dict[str, list[tuple[str, bool]]] = {
    "performance": [("return_1y", False), ("return_3m", False)],
    "valuation": [("pe", True), ("pb", True), ("ev_ebitda", True), ("dividend_yield", False)],
    "growth": [
        ("revenue_cagr_3y", False),
        ("eps_cagr_3y", False),
        ("net_profit_growth_1y", False),
    ],
    "profitability": [("roe", False), ("roce", False), ("net_margin", False)],
}
PILLARS = [*RANKED, "entry_point", "red_flags"]
CHECKS = [
    "positive_net_income",
    "positive_operating_cash_flow",
    "roa_up",
    "cash_flow_above_profit",
    "leverage_down",
    "current_ratio_up",
    "no_new_shares",
    "gross_margin_up",
    "asset_turnover_up",
]
COLUMNS = [
    *PILLARS,
    "overall",
    "piotroski_healthy",
    "piotroski_checked",
    "peer_level",
    "peer_group",
    "peer_count",
    "details",
]


def round1(x: float | None) -> float | None:
    """Half-up rounding to one decimal (Python's round would turn 6.25 into 6.2)."""
    if x is None:
        return None
    return float(Decimal(repr(x)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def _clamp(x: float) -> float:
    return max(0.0, min(10.0, x))


def _div(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None or b == 0 else a / b


def _gt(a: float | None, b: float | None) -> bool | None:
    return None if a is None or b is None else a > b


def rank(values: dict[str, float | None], symbol: str, lower_is_better: bool) -> float | None:
    """Mid-rank percentile in the group, 0 worst to 1 best; None when not rankable."""
    vals = {s: round(v, 6) for s, v in values.items() if v is not None}
    if symbol not in vals or len(vals) < 2:
        return None
    x = vals[symbol]
    below = sum(1 for v in vals.values() if v < x)
    equal = sum(1 for v in vals.values() if v == x) - 1
    p = (below + equal / 2) / (len(vals) - 1)
    return 1 - p if lower_is_better else p


def entry_point(rsi: float | None, from_high: float | None, vs_sma_200: float | None) -> dict:
    subs: dict[str, float | None] = {"rsi_14": None, "dist_high_52w_pct": None}
    subs["price_vs_sma_200_pct"] = None
    if rsi is not None:
        d = abs(rsi - 50)
        subs["rsi_14"] = 10.0 if d <= 10 else _clamp(10 - (d - 10) / 2)
    if from_high is not None:
        a = abs(from_high)
        subs["dist_high_52w_pct"] = _clamp(a / 2) if a <= 20 else _clamp(10 - (a - 20) / 3)
    if vs_sma_200 is not None:
        v = vs_sma_200
        if 0 <= v <= 10:
            subs["price_vs_sma_200_pct"] = 10.0
        elif v < 0:
            subs["price_vs_sma_200_pct"] = _clamp(10 + v / 2)
        else:
            subs["price_vs_sma_200_pct"] = _clamp(10 - (v - 10) / 2)
    have = [s for s in subs.values() if s is not None]
    return {"score": sum(have) / len(have) if len(have) >= 2 else None, "subscores": subs}


def piotroski(y0: dict | None, y1: dict | None) -> dict[str, bool | None]:
    """The nine checks, latest year vs the year before; None means not checked."""
    a, b = y0 or {}, y1 or {}

    def ratio(p: dict, x: str, y: str) -> float | None:
        return _div(p.get(x), p.get(y))

    ni, ocf = a.get("net_income"), a.get("operating_cash_flow")
    shares0, shares1 = a.get("shares"), b.get("shares")
    return {
        "positive_net_income": None if ni is None else ni > 0,
        "positive_operating_cash_flow": None if ocf is None else ocf > 0,
        "roa_up": _gt(
            ratio(a, "net_income", "total_assets"), ratio(b, "net_income", "total_assets")
        ),
        "cash_flow_above_profit": _gt(ocf, ni),
        "leverage_down": _gt(
            ratio(b, "total_debt", "total_assets"), ratio(a, "total_debt", "total_assets")
        ),
        "current_ratio_up": _gt(
            ratio(a, "current_assets", "current_liabilities"),
            ratio(b, "current_assets", "current_liabilities"),
        ),
        "no_new_shares": None if shares0 is None or shares1 is None else shares0 <= shares1,
        "gross_margin_up": _gt(
            ratio(a, "gross_profit", "revenue"), ratio(b, "gross_profit", "revenue")
        ),
        "asset_turnover_up": _gt(
            ratio(a, "revenue", "total_assets"), ratio(b, "revenue", "total_assets")
        ),
    }


def peer_groups(stocks: dict[str, dict]) -> dict[str, tuple[str, str, list[str]]]:
    """symbol: (level, group name, members) with the industry, sector, all fallback."""
    by_industry: dict[str, list[str]] = {}
    by_sector: dict[str, list[str]] = {}
    for s, row in stocks.items():
        if row.get("industry"):
            by_industry.setdefault(row["industry"], []).append(s)
        if row.get("yf_sector"):
            by_sector.setdefault(row["yf_sector"], []).append(s)
    everyone = sorted(stocks)
    out = {}
    for s, row in stocks.items():
        members = by_industry.get(row.get("industry") or "", [])
        if len(members) >= PEER_MIN:
            out[s] = ("industry", row["industry"], members)
            continue
        members = by_sector.get(row.get("yf_sector") or "", [])
        if len(members) >= PEER_MIN:
            out[s] = ("sector", row["yf_sector"], members)
            continue
        out[s] = ("all", "All covered stocks", everyone)
    return out


def score_all(stocks: dict[str, dict], years: dict[str, tuple[dict | None, dict | None]]) -> dict:
    """Score every stock. `stocks` rows hold the ranked inputs plus entry-point metrics."""
    groups = peer_groups(stocks)
    results = {}
    for s, row in stocks.items():
        level, name, members = groups[s]
        pillars: dict[str, float | None] = {}
        details: dict = {"pillars": {}}
        for pillar, inputs in RANKED.items():
            ranks, info = [], []
            for key, lower in inputs:
                values = {m: stocks[m].get(key) for m in members}
                r = rank(values, s, lower)
                present = [v for v in values.values() if v is not None]
                own = row.get(key)
                worse = None
                if r is not None:
                    worse = sum(
                        1
                        for v in present
                        if (round(v, 6) > round(own, 6) if lower else round(v, 6) < round(own, 6))
                    )
                info.append(
                    {
                        "id": key,
                        "value": own,
                        "median": median(present) if present else None,
                        "rank": r,
                        "better_than": worse,
                        "compared": len(present) - 1 if own is not None else len(present),
                        "lower_is_better": lower,
                    }
                )
                if r is not None:
                    ranks.append(r)
            need = math.ceil(len(inputs) / 2)
            pillars[pillar] = sum(ranks) / len(ranks) * 10 if len(ranks) >= need else None
            details["pillars"][pillar] = info
        entry = entry_point(
            row.get("rsi_14"), row.get("dist_high_52w_pct"), row.get("price_vs_sma_200_pct")
        )
        pillars["entry_point"] = entry["score"]
        details["entry_point"] = {
            "subscores": entry["subscores"],
            "values": {k: row.get(k) for k in entry["subscores"]},
        }
        checks = piotroski(*years.get(s, (None, None)))
        checked = [v for v in checks.values() if v is not None]
        healthy = sum(checked)
        pillars["red_flags"] = (
            healthy / len(checked) * 10 if len(checked) >= PIOTROSKI_MIN else None
        )
        details["checks"] = checks
        available = [v for v in pillars.values() if v is not None]
        overall = sum(available) / len(available) if len(available) >= OVERALL_MIN else None
        results[s] = {
            **{p: round1(v) for p, v in pillars.items()},
            "overall": round1(overall),
            "piotroski_healthy": healthy,
            "piotroski_checked": len(checked),
            "peer_level": level,
            "peer_group": name,
            "peer_count": len(members),
            "details": details,
        }
    return results


RANKED_SOURCES = {
    "return_1y": "m",
    "return_3m": "m",
    "rsi_14": "m",
    "dist_high_52w_pct": "m",
    "price_vs_sma_200_pct": "m",
}
FUND_INPUTS = sorted({k for inputs in RANKED.values() for k, _ in inputs} - set(RANKED_SOURCES))
PERIOD_FIELDS = [
    "net_income",
    "operating_cash_flow",
    "total_assets",
    "total_debt",
    "current_assets",
    "current_liabilities",
    "shares",
    "gross_profit",
    "revenue",
]


def write_scores(cur) -> int:
    """Rebuild scores_latest for every stock with fundamentals. Returns rows written."""
    with _write_scores_lock:
        cols = [f"f.{k}" for k in FUND_INPUTS] + [f"m.{k}" for k in RANKED_SOURCES]
        rows = cur.execute(
            f"SELECT f.symbol, i.sector, f.yf_sector, {', '.join(cols)}"
            " FROM fundamentals_latest f LEFT JOIN instruments i USING (symbol)"
            " LEFT JOIN metrics_latest m USING (symbol)"
        ).fetchall()
        keys = ["industry", "yf_sector", *FUND_INPUTS, *RANKED_SOURCES]
        stocks = {r[0]: dict(zip(keys, r[1:], strict=True)) for r in rows}
        years: dict[str, list[dict]] = {}
        for r in cur.execute(
            f"SELECT symbol, {', '.join(PERIOD_FIELDS)} FROM fundamental_periods"
            " WHERE period_type = 'annual' ORDER BY symbol, period_end DESC"
        ).fetchall():
            bucket = years.setdefault(r[0], [])
            if len(bucket) < 2:
                bucket.append(dict(zip(PERIOD_FIELDS, r[1:], strict=True)))
        pairs = {s: (y[0], y[1] if len(y) > 1 else None) for s, y in years.items()}
        results = score_all(stocks, pairs)
        marks = ", ".join("?" * (len(COLUMNS) + 1))
        cur.execute("BEGIN")
        try:
            cur.execute("DELETE FROM scores_latest")
            if results:
                cur.executemany(
                    f"INSERT INTO scores_latest (symbol, {', '.join(COLUMNS)}) VALUES ({marks})",
                    [
                        [s, *(json.dumps(r[c]) if c == "details" else r[c] for c in COLUMNS)]
                        for s, r in results.items()
                    ],
                )
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
        return len(results)
