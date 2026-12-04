import argparse
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data" / "raw" / "default" / "train"
DB_PATH = ROOT / "data" / "hermes3.duckdb"

# Row numbers are 1-based to match the ids in the Snowflake load.
LOAD_SQL = """
CREATE OR REPLACE TABLE RAW_CONVERSATIONS AS
SELECT parse_filename(filename, true) || '-' || lpad((file_row_number + 1)::VARCHAR, 6, '0') AS id,
       conversations
FROM read_parquet(?, filename = true, file_row_number = true)
ORDER BY id
"""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("glob", nargs="?", default="*.parquet")
    args = parser.parse_args()

    files = sorted(RAW_DIR.glob(args.glob))
    if not files:
        parser.error(f"no files match {args.glob!r} in {RAW_DIR}")

    with duckdb.connect(DB_PATH) as conn:
        conn.execute(LOAD_SQL, [[str(f) for f in files]])
        (rows,) = conn.execute("SELECT count(*) FROM RAW_CONVERSATIONS").fetchone()

    print(f"RAW_CONVERSATIONS: {rows:,} rows from {len(files)} files -> {DB_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
