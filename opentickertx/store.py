from pathlib import Path

import duckdb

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
]

SCHEMA_VERSION = len(MIGRATIONS)


def schema_version(con: duckdb.DuckDBPyConnection) -> int:
    row = con.execute("SELECT max(version) FROM schema_version").fetchone()
    return row[0] or 0


def migrate(con: duckdb.DuckDBPyConnection) -> int:
    con.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY)")
    current = schema_version(con)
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
    migrate(con)
    return con
