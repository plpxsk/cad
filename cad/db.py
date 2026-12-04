from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "hermes3.duckdb"


def connect(path: Path = DB_PATH) -> duckdb.DuckDBPyConnection:
    conn = duckdb.connect(path, read_only=True)
    conn.execute("LOAD fts")
    # Blocks read_csv('/any/file'), URLs and extension installs; DuckDB won't let it be turned back on.
    conn.execute("SET enable_external_access = false")
    return conn
