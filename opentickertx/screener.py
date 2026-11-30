"""Screener field registry and engine: validates a screen definition and builds parameterised SQL.

Column names reach the SQL text only from FIELDS, never from the client. Values are bound
parameters.
"""

from dataclasses import dataclass
from typing import Literal

import duckdb
from pydantic import BaseModel, ConfigDict, Field

from opentickertx.settings import get_fetch_universes
from opentickertx.universes import INDEX_NAME_BY_ID, INDEXES

Group = Literal["price", "volume", "technical", "valuation", "growth", "profitability", "score"]


@dataclass(frozen=True)
class ScreenField:
    id: str
    label: str
    group: Group
    type: Literal["number", "boolean"]
    unit: str
    description: str
    # SQL expression over the m (metrics_latest) or f (fundamentals_latest) alias. Fundamentals
    # are stored as fractions; percent fields scale them so users type 15 for 15 percent.
    sql: str = ""

    @property
    def column(self) -> str:
        return self.sql or f"m.{self.id}"


def _f(id, label, group, unit, description, type="number") -> ScreenField:
    return ScreenField(id, label, group, type, unit, description)


def _fund(id, label, group, unit, description, scale: float = 1) -> ScreenField:
    sql = f"f.{id}" if scale == 1 else f"(f.{id} * {scale:g})"
    return ScreenField(id, label, group, "number", unit, description, sql)


FIELDS: list[ScreenField] = [
    _f("last_close", "Last close", "price", "INR", "Latest closing price."),
    _f(
        "day_change_pct",
        "Day change",
        "price",
        "%",
        "How much the price moved since the previous close.",
    ),
    _f("return_1w", "1-week return", "price", "%", "Price change over the last week."),
    _f("return_1m", "1-month return", "price", "%", "Price change over the last month."),
    _f("return_3m", "3-month return", "price", "%", "Price change over the last three months."),
    _f("return_6m", "6-month return", "price", "%", "Price change over the last six months."),
    _f("return_1y", "1-year return", "price", "%", "Price change over the last year."),
    _f(
        "dist_high_52w_pct",
        "From 52-week high",
        "price",
        "%",
        "Distance from the 52-week high; 0 is right at the high, -10 is 10 percent below it.",
    ),
    _f(
        "dist_low_52w_pct",
        "From 52-week low",
        "price",
        "%",
        "How far the price sits above its 52-week low.",
    ),
    _f(
        "avg_volume_20d",
        "Average volume (20d)",
        "volume",
        "shares",
        "Average shares traded per day over the last 20 days.",
    ),
    _f(
        "volume_spike_ratio",
        "Volume vs average",
        "volume",
        "x",
        "Latest volume as a multiple of the 20-day average; 3 means three times the usual.",
    ),
    _f("turnover", "Turnover", "volume", "INR", "Value of shares traded on the latest day."),
    _f(
        "price_vs_sma_20_pct",
        "Vs 20-day average",
        "technical",
        "%",
        "How far the price is above or below its 20-day average.",
    ),
    _f(
        "price_vs_sma_50_pct",
        "Vs 50-day average",
        "technical",
        "%",
        "How far the price is above or below its 50-day average.",
    ),
    _f(
        "price_vs_sma_200_pct",
        "Vs 200-day average",
        "technical",
        "%",
        "How far the price is above or below its 200-day average.",
    ),
    _f(
        "rsi_14",
        "RSI (14)",
        "technical",
        "0-100",
        "Momentum gauge: under 30 is often called oversold, over 70 overbought.",
    ),
    _f(
        "macd",
        "MACD",
        "technical",
        "INR",
        "Gap between the 12-day and 26-day averages; above 0 means short-term momentum is up.",
    ),
    _f(
        "volatility_20d",
        "Volatility (20d)",
        "technical",
        "% a year",
        "How much the price swings day to day, scaled to a year.",
    ),
    _f(
        "atr_14",
        "ATR (14)",
        "technical",
        "INR",
        "Average distance the price travels in a day over 14 days.",
    ),
    _f(
        "golden_cross",
        "Golden cross",
        "technical",
        "",
        "The 50-day average crossed above the 200-day average in the last 10 sessions.",
        "boolean",
    ),
    _f(
        "death_cross",
        "Death cross",
        "technical",
        "",
        "The 50-day average crossed below the 200-day average in the last 10 sessions.",
        "boolean",
    ),
]
FIELDS += [
    _fund(
        "market_cap",
        "Market cap",
        "valuation",
        "INR crore",
        "Total value of all the company's shares, in crore rupees.",
        1e-7,
    ),
    _fund(
        "pe",
        "P/E",
        "valuation",
        "x",
        "Price divided by yearly earnings per share: how many years of profit the price pays for.",
    ),
    _fund(
        "pb",
        "P/B",
        "valuation",
        "x",
        "Price divided by book value per share: 1 means the price equals the company's net assets.",
    ),
    _fund(
        "ev_ebitda",
        "EV/EBITDA",
        "valuation",
        "x",
        "Company value including debt, divided by operating earnings. Not given for banks.",
    ),
    _fund(
        "dividend_yield",
        "Dividend yield",
        "valuation",
        "%",
        "Yearly dividend as a percent of the share price.",
        100,
    ),
    _fund(
        "revenue_growth_1y",
        "Revenue growth (1y)",
        "growth",
        "%",
        "How much yearly revenue grew in the latest financial year.",
        100,
    ),
    _fund(
        "revenue_cagr_3y",
        "Revenue growth (3y a year)",
        "growth",
        "%",
        "Average yearly revenue growth over the last three financial years.",
        100,
    ),
    _fund(
        "eps_growth_1y",
        "EPS growth (1y)",
        "growth",
        "%",
        "How much earnings per share grew in the latest financial year.",
        100,
    ),
    _fund(
        "eps_cagr_3y",
        "EPS growth (3y a year)",
        "growth",
        "%",
        "Average yearly growth in earnings per share over the last three financial years.",
        100,
    ),
    _fund(
        "net_profit_growth_1y",
        "Profit growth (1y)",
        "growth",
        "%",
        "How much net profit grew in the latest financial year.",
        100,
    ),
    _fund(
        "roe",
        "ROE",
        "profitability",
        "%",
        "Return on equity: yearly profit as a percent of the shareholders' money in the business.",
        100,
    ),
    _fund(
        "roce",
        "ROCE",
        "profitability",
        "%",
        "Return on capital employed: operating profit per rupee of long-term capital."
        " Not given for banks.",
        100,
    ),
    _fund(
        "net_margin",
        "Net margin",
        "profitability",
        "%",
        "Net profit as a percent of revenue: what the company keeps from each rupee of sales.",
        100,
    ),
    _fund(
        "operating_margin",
        "Operating margin",
        "profitability",
        "%",
        "Operating profit as a percent of revenue, before interest and tax. Not given for banks.",
        100,
    ),
    _fund(
        "debt_to_equity",
        "Debt to equity",
        "profitability",
        "x",
        "Total debt divided by shareholders' money; above 1 means more debt than equity.",
    ),
]
FIELDS.append(
    ScreenField(
        "score",
        "Score",
        "score",
        "number",
        "0-10",
        "Overall scorecard from 0 to 10: six pillars ranked against industry peers."
        " Nifty 500 only.",
        "s.overall",
    )
)
FIELD_BY_ID = {f.id: f for f in FIELDS}

DEFAULT_COLUMNS = ["last_close", "day_change_pct"]
MAX_LIMIT = 500


class ScreenError(ValueError):
    """The screen definition is not valid against the registry."""


class Condition(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    field: str
    op: Literal["gt", "lt", "between", "is_true"]
    value: float | None = Field(default=None, allow_inf_nan=False)
    value_to: float | None = Field(default=None, allow_inf_nan=False)


class Sort(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    field: str
    ascending: bool = True


class ScreenDefinition(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    universe: Literal["all", "nifty50", "nifty100", "nifty500", "watchlist"] = "all"
    conditions: list[Condition] = Field(default_factory=list, max_length=50)
    sort: Sort | None = None
    limit: int = Field(default=100, ge=1, le=MAX_LIMIT)


def universe_clause(universe: str) -> tuple[list[str], list[str]]:
    if universe == "all":
        return [], []
    if universe == "watchlist":
        return ["i.symbol IN (SELECT symbol FROM watchlist)"], []
    name = INDEX_NAME_BY_ID[universe]
    latest = "SELECT max(as_of) FROM index_members WHERE index_name = ?"
    clause = (
        "i.symbol IN (SELECT symbol FROM index_members"
        f" WHERE index_name = ? AND as_of = ({latest}))"
    )
    return [clause], [name, name]


def condition_clauses(conditions: list[Condition]) -> tuple[list[str], list[float]]:
    clauses, params = [], []
    for c in conditions:
        field = FIELD_BY_ID.get(c.field)
        if field is None:
            raise ScreenError(f"Unknown field: {c.field[:40]!r}")
        col = field.column
        if c.op == "is_true":
            if field.type != "boolean":
                raise ScreenError(f"{field.id} is not a yes/no field")
            clauses.append(f"{col} IS TRUE")
            continue
        if field.type != "number":
            raise ScreenError(f"{field.id} only supports is true")
        if c.value is None:
            raise ScreenError(f"{c.op} needs a value")
        if c.op == "between":
            if c.value_to is None or c.value > c.value_to:
                raise ScreenError("between needs a low value and a high value, low first")
            clauses.append(f"{col} BETWEEN ? AND ?")
            params += [c.value, c.value_to]
        else:
            clauses.append(f"{col} {'>' if c.op == 'gt' else '<'} ?")
            params.append(c.value)
    return clauses, params


def run_screen(con: duckdb.DuckDBPyConnection, definition: ScreenDefinition) -> dict:
    universe, members = universe_clause(definition.universe)
    conditions, values = condition_clauses(definition.conditions)
    where = " AND ".join(
        ["NOT coalesce(i.is_index, FALSE)", "coalesce(i.active, TRUE)", *universe, *conditions]
    )
    params = [*members, *values]

    columns = list(dict.fromkeys(c.field for c in definition.conditions)) or list(DEFAULT_COLUMNS)
    order = "i.symbol"
    if definition.sort:
        sort = definition.sort
        if sort.field in ("symbol", "name"):
            order = f"i.{sort.field} {'ASC' if sort.ascending else 'DESC'}, i.symbol"
        elif sort.field in FIELD_BY_ID:
            if sort.field not in columns:
                columns.append(sort.field)
            direction = "ASC" if sort.ascending else "DESC"
            order = f"{FIELD_BY_ID[sort.field].column} {direction} NULLS LAST, i.symbol"
        else:
            raise ScreenError(f"Unknown sort field: {sort.field[:40]!r}")

    # Every result shows the overall score last, so any screen can be sorted by quality.
    if "score" not in columns:
        columns.append("score")
    source = (
        "FROM instruments i JOIN metrics_latest m USING (symbol)"
        " LEFT JOIN fundamentals_latest f USING (symbol)"
        " LEFT JOIN scores_latest s USING (symbol)"
    )
    count = con.execute(f"SELECT count(*) {source} WHERE {where}", params).fetchone()[0]
    select = ", ".join(["i.symbol", "i.name", *(FIELD_BY_ID[c].column for c in columns)])
    rows = con.execute(
        f"SELECT {select} {source} WHERE {where} ORDER BY {order} LIMIT ?",
        [*params, definition.limit],
    ).fetchall()
    keys = ["symbol", "name", *columns]
    return {
        "count": count,
        "columns": columns,
        "rows": [dict(zip(keys, row, strict=True)) for row in rows],
    }


def list_universes(con: duckdb.DuckDBPyConnection) -> list[dict]:
    """Pickable universes with the number of stocks each holds now (0 means not loaded yet)."""
    counts = {
        name: n
        for name, n in con.execute(
            "SELECT index_name, count(i.symbol)"
            " FROM index_members m LEFT JOIN instruments i USING (symbol)"
            " WHERE m.as_of ="
            " (SELECT max(as_of) FROM index_members WHERE index_name = m.index_name)"
            " GROUP BY index_name"
        ).fetchall()
    }
    everything = con.execute(
        "SELECT count(*) FROM instruments WHERE NOT coalesce(is_index, FALSE)"
    ).fetchone()[0]
    watched = con.execute(
        "SELECT count(*) FROM watchlist JOIN instruments USING (symbol)"
    ).fetchone()[0]
    fetching = get_fetch_universes(con) == "on"
    return [
        {"id": "all", "label": "All stocks", "count": everything},
        *(
            {"id": uid, "label": name, "count": counts.get(name, 0)}
            for uid, name, _ in INDEXES
            if fetching or name in counts
        ),
        {"id": "watchlist", "label": "Watchlist", "count": watched},
    ]
