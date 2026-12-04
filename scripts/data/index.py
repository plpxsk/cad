from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "data" / "hermes3.duckdb"


def build_search_index(conn: duckdb.DuckDBPyConnection) -> None:
    conn.execute("INSTALL fts")
    conn.execute("LOAD fts")
    conn.execute("PRAGMA create_fts_index('QA_PAIRS', 'pair_id', 'question', 'answer', overwrite = 1)")


def main() -> None:
    with duckdb.connect(DB_PATH) as conn:
        build_search_index(conn)
    print("QA_PAIRS: full-text index on question, answer")


if __name__ == "__main__":
    main()
