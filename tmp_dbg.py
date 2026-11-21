import tempfile
from pathlib import Path

from opentickertx.mood import load_inputs
from opentickertx.store import open_store

con = open_store(Path(tempfile.mkdtemp()) / "a.duckdb")
con.execute("INSERT INTO instruments (symbol) VALUES ('A')")
con.execute("INSERT INTO daily_bars (symbol,date,close,high,low) VALUES ('A','2026-01-01',1,1,1)")
load_inputs(con)
