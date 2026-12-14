from datetime import date
from pathlib import Path

import duckdb

from opentickertx.source import Bar, CorporateAction

# Forward-only: each entry takes the schema from version N to N + 1. Never edit a shipped entry.
MIGRATIONS: list[str] = [
    """
    CREATE TABLE instruments (
        symbol VARCHAR PRIMARY KEY,
        isin VARCHAR,
        name VARCHAR,
        series VARCHAR,
        sector VARCHAR,
        is_index BOOLEAN DEFAULT FALSE,
        active BOOLEAN DEFAULT TRUE
    );
    CREATE TABLE daily_bars (
        symbol VARCHAR,
        date DATE,
        open DOUBLE,
        high DOUBLE,
        low DOUBLE,
        close DOUBLE,
        prev_close DOUBLE,
        volume BIGINT,
        turnover DOUBLE,
        trades BIGINT,
        PRIMARY KEY (symbol, date)
    );
    CREATE TABLE corporate_actions (
        symbol VARCHAR,
        ex_date DATE,
        kind VARCHAR,
        ratio DOUBLE,
        amount DOUBLE,
        PRIMARY KEY (symbol, ex_date, kind)
    );
    CREATE TABLE adjustment_factors (
        symbol VARCHAR,
        date DATE,
        factor DOUBLE,
        PRIMARY KEY (symbol, date)
    );
    CREATE TABLE index_members (
        index_name VARCHAR,
        symbol VARCHAR,
        as_of DATE,
        PRIMARY KEY (index_name, symbol, as_of)
    );
    CREATE TABLE metrics_latest (
        symbol VARCHAR PRIMARY KEY,
        as_of DATE,
        last_close DOUBLE,
        day_change_pct DOUBLE,
        return_1w DOUBLE,
        return_1m DOUBLE,
        return_3m DOUBLE,
        return_6m DOUBLE,
        return_1y DOUBLE,
        high_52w DOUBLE,
        low_52w DOUBLE,
        dist_high_52w_pct DOUBLE,
        dist_low_52w_pct DOUBLE,
        sma_20 DOUBLE,
        sma_50 DOUBLE,
        sma_200 DOUBLE,
        price_vs_sma_20_pct DOUBLE,
        price_vs_sma_50_pct DOUBLE,
        price_vs_sma_200_pct DOUBLE,
        ema_20 DOUBLE,
        rsi_14 DOUBLE,
        macd DOUBLE,
        macd_signal DOUBLE,
        avg_volume_20d DOUBLE,
        volume_spike_ratio DOUBLE,
        volatility_20d DOUBLE,
        atr_14 DOUBLE,
        turnover DOUBLE,
        golden_cross BOOLEAN,
        death_cross BOOLEAN
    );
    CREATE TABLE market_mood (
        date DATE PRIMARY KEY,
        score DOUBLE,
        breadth_score DOUBLE,
        highs_lows_score DOUBLE,
        vix_score DOUBLE,
        momentum_score DOUBLE,
        turnover_score DOUBLE
    );
    CREATE TABLE quotes_cache (
        symbol VARCHAR PRIMARY KEY,
        price DOUBLE,
        change DOUBLE,
        quote_time TIMESTAMP
    );
    CREATE TABLE watchlist (
        symbol VARCHAR PRIMARY KEY,
        position INTEGER,
        added_at TIMESTAMP DEFAULT current_timestamp
    );
    CREATE SEQUENCE saved_screens_id;
    CREATE TABLE saved_screens (
        id INTEGER PRIMARY KEY DEFAULT nextval('saved_screens_id'),
        name VARCHAR,
        definition VARCHAR,
        updated_at TIMESTAMP DEFAULT current_timestamp
    );
    CREATE SEQUENCE refresh_runs_id;
    CREATE TABLE refresh_runs (
        id INTEGER PRIMARY KEY DEFAULT nextval('refresh_runs_id'),
        started TIMESTAMP,
        finished TIMESTAMP,
        kind VARCHAR,
        status VARCHAR,
        rows BIGINT,
        error VARCHAR
    );
    """,
    """
    CREATE TABLE corporate_actions_v2 (
        symbol VARCHAR,
        ex_date DATE,
        kind VARCHAR,
        ratio DOUBLE,
        amount DOUBLE,
        purpose VARCHAR DEFAULT '',
        adjustment_factor DOUBLE,
        PRIMARY KEY (symbol, ex_date, kind, purpose),
        CHECK (kind NOT IN ('split', 'bonus') OR
               (isfinite(adjustment_factor) AND adjustment_factor > 0))
    );
    INSERT INTO corporate_actions_v2 (symbol, ex_date, kind, ratio, amount)
        SELECT symbol, ex_date, kind, ratio, amount FROM corporate_actions;
    DROP TABLE corporate_actions;
    ALTER TABLE corporate_actions_v2 RENAME TO corporate_actions;
    """,
    """
    ALTER TABLE quotes_cache ADD COLUMN fetched_at TIMESTAMP;
    """,
    """
    ALTER TABLE instruments ADD COLUMN history_checked BOOLEAN DEFAULT FALSE;
    """,
    """
    CREATE TABLE app_settings (
        key VARCHAR PRIMARY KEY,
        value VARCHAR NOT NULL
    );
    INSERT INTO app_settings VALUES ('fetch_universes', 'unset');
    """,
    """
    CREATE TABLE fundamental_periods (
        symbol VARCHAR,
        period_end DATE,
        period_type VARCHAR,
        financial_currency VARCHAR,
        revenue DOUBLE,
        gross_profit DOUBLE,
        operating_income DOUBLE,
        ebit DOUBLE,
        net_income DOUBLE,
        eps DOUBLE,
        total_assets DOUBLE,
        total_debt DOUBLE,
        current_assets DOUBLE,
        current_liabilities DOUBLE,
        equity DOUBLE,
        shares DOUBLE,
        operating_cash_flow DOUBLE,
        PRIMARY KEY (symbol, period_end, period_type)
    );
    CREATE TABLE fundamentals_latest (
        symbol VARCHAR PRIMARY KEY,
        fetched_at TIMESTAMP,
        latest_period DATE,
        financial_currency VARCHAR,
        market_cap DOUBLE,
        pe DOUBLE,
        pb DOUBLE,
        ev_ebitda DOUBLE,
        dividend_yield DOUBLE,
        yf_sector VARCHAR,
        yf_industry VARCHAR,
        revenue_growth_1y DOUBLE,
        revenue_cagr_3y DOUBLE,
        eps_growth_1y DOUBLE,
        eps_cagr_3y DOUBLE,
        net_profit_growth_1y DOUBLE,
        roe DOUBLE,
        roce DOUBLE,
        net_margin DOUBLE,
        operating_margin DOUBLE,
        debt_to_equity DOUBLE
    );
    """,
    """
    CREATE TABLE scores_latest (
        symbol VARCHAR PRIMARY KEY,
        performance DOUBLE,
        valuation DOUBLE,
        growth DOUBLE,
        profitability DOUBLE,
        entry_point DOUBLE,
        red_flags DOUBLE,
        overall DOUBLE,
        piotroski_healthy INTEGER,
        piotroski_checked INTEGER,
        peer_level VARCHAR,
        peer_group VARCHAR,
        peer_count INTEGER,
        details VARCHAR
    );
    """,
    """
    CREATE TABLE history_coverage (
        symbol VARCHAR PRIMARY KEY,
        checked_from DATE NOT NULL
    );
    """,
    """
    ALTER TABLE instruments ADD COLUMN is_fund BOOLEAN;
    """,
    """
    ALTER TABLE daily_bars ADD COLUMN source VARCHAR DEFAULT 'nse';
    CREATE TABLE gap_fill_coverage (
        symbol VARCHAR PRIMARY KEY,
        first_day DATE NOT NULL,
        last_day DATE NOT NULL
    );
    UPDATE daily_bars SET source = 'yahoo'
    WHERE symbol = 'Nifty 50' AND date < DATE '2024-10-07';
    """,
    """
    CREATE SEQUENCE holdings_id;
    CREATE TABLE holdings (
        id INTEGER PRIMARY KEY DEFAULT nextval('holdings_id'),
        account VARCHAR NOT NULL,
        symbol VARCHAR NOT NULL,
        quantity DOUBLE NOT NULL CHECK (quantity > 0),
        average_price DOUBLE NOT NULL CHECK (average_price > 0),
        source VARCHAR NOT NULL CHECK (source IN ('manual', 'import')),
        entered_on DATE NOT NULL,
        UNIQUE (account, symbol)
    );
    """,
    """
    CREATE SEQUENCE fund_holdings_id;
    CREATE TABLE fund_holdings (
        id INTEGER PRIMARY KEY DEFAULT nextval('fund_holdings_id'),
        account VARCHAR NOT NULL,
        isin VARCHAR NOT NULL,
        quantity DOUBLE NOT NULL CHECK (quantity > 0),
        average_price DOUBLE NOT NULL CHECK (average_price > 0),
        source VARCHAR NOT NULL CHECK (source IN ('manual', 'import')),
        entered_on DATE NOT NULL,
        UNIQUE (account, isin)
    );
    CREATE TABLE fund_navs (
        isin VARCHAR PRIMARY KEY,
        name VARCHAR NOT NULL,
        nav DOUBLE NOT NULL,
        nav_date DATE NOT NULL,
        previous_nav DOUBLE,
        previous_date DATE
    );
    """,
    """
    CREATE TABLE news_items (
        symbol VARCHAR NOT NULL,
        kind VARCHAR NOT NULL CHECK (kind IN ('filing', 'news')),
        headline VARCHAR NOT NULL,
        publisher VARCHAR NOT NULL,
        link VARCHAR NOT NULL,
        published_at TIMESTAMP NOT NULL,
        PRIMARY KEY (symbol, link)
    );
    CREATE TABLE news_fetches (
        scope VARCHAR PRIMARY KEY,
        fetched_at TIMESTAMP NOT NULL
    );
    """,
    """
    CREATE TABLE upcoming_events (
        symbol VARCHAR NOT NULL,
        kind VARCHAR NOT NULL CHECK (kind IN ('dividend', 'bonus', 'split', 'other')),
        ex_date DATE NOT NULL,
        purpose VARCHAR NOT NULL,
        fetched_at TIMESTAMP NOT NULL,
        PRIMARY KEY (symbol, ex_date, purpose)
    );
    """,
]

SCHEMA_VERSION = len(MIGRATIONS)


class NewerSchemaError(RuntimeError):
    pass


def latest_share_date(con: duckdb.DuckDBPyConnection) -> date | None:
    return con.execute(
        "SELECT max(date) FROM daily_bars ANTI JOIN"
        " (SELECT symbol FROM instruments WHERE is_index) USING (symbol)"
    ).fetchone()[0]


def schema_version(con: duckdb.DuckDBPyConnection) -> int:
    row = con.execute("SELECT max(version) FROM schema_version").fetchone()
    return row[0] or 0


def migrate(con: duckdb.DuckDBPyConnection) -> int:
    con.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY)")
    current = schema_version(con)
    if current > SCHEMA_VERSION:
        raise NewerSchemaError(
            f"The data file is from a newer OpenTickerTX version "
            f"(schema {current}; this version supports up to {SCHEMA_VERSION})."
        )
    for version, sql in enumerate(MIGRATIONS[current:], start=current + 1):
        con.execute("BEGIN")
        try:
            con.execute(sql)
            con.execute("INSERT INTO schema_version VALUES (?)", [version])
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
    return schema_version(con)


def open_store(db_path: Path) -> duckdb.DuckDBPyConnection:
    """Create the folder, open or create the database file, and bring it to the latest schema."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    try:
        migrate(con)
    except Exception:
        con.close()
        raise
    return con


# Column name and type, in table order.
BAR_INSERT_COLUMNS = {
    "symbol": "VARCHAR",
    "date": "DATE",
    "open": "DOUBLE",
    "high": "DOUBLE",
    "low": "DOUBLE",
    "close": "DOUBLE",
    "prev_close": "DOUBLE",
    "volume": "BIGINT",
    "turnover": "DOUBLE",
    "trades": "BIGINT",
    "source": "VARCHAR",
}


def insert_bars(con: duckdb.DuckDBPyConnection, bars: list[Bar]) -> None:
    """Add bars that are not stored yet; a stored bar is never replaced."""
    if not bars:
        return
    # One list per column in a single statement: row-by-row inserts are about 100 times slower.
    values = ", ".join(f"unnest(?::{kind}[])" for kind in BAR_INSERT_COLUMNS.values())
    con.execute(
        f"INSERT OR IGNORE INTO daily_bars ({', '.join(BAR_INSERT_COLUMNS)}) SELECT {values}",
        [[getattr(bar, name) for bar in bars] for name in BAR_INSERT_COLUMNS],
    )


def replace_corporate_actions(
    con: duckdb.DuckDBPyConnection,
    symbol: str,
    start: date,
    end: date,
    actions: list[CorporateAction],
) -> None:
    """Replace a fetched window and rebuild the symbol's factors in the caller's transaction."""
    con.execute(
        "DELETE FROM corporate_actions WHERE symbol = ? AND ex_date BETWEEN ? AND ?",
        [symbol, start, end],
    )
    if actions:
        con.executemany(
            "INSERT OR REPLACE INTO corporate_actions VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (a.symbol, a.ex_date, a.kind, a.ratio, a.amount, a.purpose, a.adjustment_factor)
                for a in actions
            ],
        )
    con.execute("DELETE FROM adjustment_factors WHERE symbol = ?", [symbol])
    con.execute(
        """
        INSERT INTO adjustment_factors
        SELECT symbol, ex_date, product(adjustment_factor)
        FROM corporate_actions
        WHERE symbol = ? AND kind IN ('split', 'bonus') AND adjustment_factor IS NOT NULL
        GROUP BY symbol, ex_date
        """,
        [symbol],
    )


def replace_corporate_actions_bulk(
    con: duckdb.DuckDBPyConnection,
    snapshots: list[tuple[str, date, list[CorporateAction]]],
    end: date,
) -> None:
    """Replace each symbol's window from its start to end and rebuild their factors at once."""
    if not snapshots:
        return
    symbols = [symbol for symbol, _, _ in snapshots]
    con.execute(
        "DELETE FROM corporate_actions USING"
        " (SELECT unnest(?::VARCHAR[]) AS symbol, unnest(?::DATE[]) AS start) AS w"
        " WHERE corporate_actions.symbol = w.symbol"
        " AND corporate_actions.ex_date BETWEEN w.start AND ?",
        [symbols, [start for _, start, _ in snapshots], end],
    )
    actions = [a for _, _, group in snapshots for a in group]
    if actions:
        columns = ("symbol", "ex_date", "kind", "ratio", "amount", "purpose", "adjustment_factor")
        kinds = ("VARCHAR", "DATE", "VARCHAR", "DOUBLE", "DOUBLE", "VARCHAR", "DOUBLE")
        values = ", ".join(f"unnest(?::{kind}[])" for kind in kinds)
        con.execute(
            f"INSERT OR REPLACE INTO corporate_actions SELECT {values}",
            [[getattr(a, name) for a in actions] for name in columns],
        )
    con.execute(
        "DELETE FROM adjustment_factors WHERE symbol IN (SELECT unnest(?::VARCHAR[]))", [symbols]
    )
    con.execute(
        """
        INSERT INTO adjustment_factors
        SELECT symbol, ex_date, product(adjustment_factor)
        FROM corporate_actions
        WHERE symbol IN (SELECT unnest(?::VARCHAR[]))
          AND kind IN ('split', 'bonus') AND adjustment_factor IS NOT NULL
        GROUP BY symbol, ex_date
        """,
        [symbols],
    )


BAR_COLUMNS = ["date", "open", "high", "low", "close", "prev_close", "volume", "turnover", "trades"]
PRICE_COLUMNS = ("open", "high", "low", "close", "prev_close")


def read_bars(
    con: duckdb.DuckDBPyConnection,
    symbol: str,
    start: date | None,
    end: date | None,
    adjusted: bool = True,
) -> list[dict]:
    """Daily bars, oldest first. Adjusted bars take every factor whose ex-date is after the bar."""
    cols = ", ".join("b." + c for c in BAR_COLUMNS)
    rows = con.execute(
        f"""
        WITH bars AS (
            SELECT *, lag(date) OVER w AS previous_date, lag(close) OVER w AS previous_close
            FROM daily_bars WHERE symbol = ?
            WINDOW w AS (ORDER BY date)
        )
        SELECT {cols}, coalesce(factors.price, 1.0), b.previous_close, factors.between_bars
        FROM bars b
        LEFT JOIN LATERAL (
            SELECT product(f.factor) FILTER (WHERE f.date > b.date) AS price,
                   product(f.factor) FILTER (WHERE f.date <= b.date) AS between_bars
            FROM adjustment_factors f
            WHERE f.symbol = b.symbol AND f.date > coalesce(b.previous_date, b.date)
        ) factors ON true
        WHERE (?::DATE IS NULL OR b.date >= ?) AND (?::DATE IS NULL OR b.date <= ?)
        ORDER BY b.date
        """,
        [symbol, start, start, end, end],
    ).fetchall()
    bars = []
    for *values, factor, previous_close, between_bars in rows:
        bar = dict(zip(BAR_COLUMNS, values, strict=True))
        if adjusted and factor != 1.0:
            for c in PRICE_COLUMNS:
                if bar[c] is not None:
                    bar[c] *= factor
            if bar["volume"] is not None:
                bar["volume"] = round(bar["volume"] / factor)
        if adjusted and between_bars is not None and previous_close is not None:
            bar["prev_close"] = previous_close * between_bars * factor
        bars.append(bar)
    return bars
