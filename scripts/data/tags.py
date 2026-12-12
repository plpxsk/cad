import argparse
import json
from pathlib import Path

import duckdb
from dotenv import load_dotenv
from typesafe_sdk import Choice, TypeSafeClient

from cad import db
from cad.categories import CATEGORIES

MODEL = "jev-1.14.0"
CACHE = db.DB_PATH.with_name("tags.duckdb")
TASK = "Choose the main task requested at the start of this conversation. Prioritize the requested action over its topic."

SAMPLE = """
CREATE TEMP TABLE sample AS
WITH first_turn AS (
    SELECT conversation_id, coalesce(left(system, 300), '') AS prompt,
           CASE WHEN length(question) > 800
                THEN left(question, 400) || ' … ' || right(question, 400)
                ELSE question END AS request
    FROM QA_PAIRS
    QUALIFY row_number() OVER (PARTITION BY conversation_id ORDER BY idx) = 1
    ORDER BY hash(conversation_id), conversation_id
    LIMIT $size
)
SELECT *, sha256(to_json([$version, prompt, request])) AS digest FROM first_turn
"""


def build(conn, client, size: int, cache: Path = CACHE) -> int:
    version = json.dumps([MODEL, TASK, CATEGORIES])
    conn.execute(SAMPLE, {"version": version, "size": size})
    conn.execute(f"ATTACH '{cache}' AS tag_cache")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tag_cache.labels (
            conversation_id VARCHAR, digest VARCHAR, category VARCHAR, confidence DOUBLE, model VARCHAR,
            PRIMARY KEY (conversation_id, digest)
        )
    """)
    pending = conn.execute("""
        SELECT conversation_id, digest, prompt, request FROM sample
        ANTI JOIN tag_cache.labels USING (conversation_id, digest)
    """)
    questions = {"category": Choice(instructions=TASK, criteria=CATEGORIES)}
    count = 0
    # A separate cursor commits each paid label so an interrupted build can resume.
    with conn.cursor() as writer:
        while row := pending.fetchone():
            cid, digest, prompt, request = row
            response = client.system_one(state={"system_prompt": prompt, "request": request}, questions=questions)
            label = response.choices["category"]
            writer.execute(
                "INSERT INTO tag_cache.labels VALUES (?, ?, ?, ?, ?)",
                [cid, digest, label.choice, label.confidence, response.model],
            )
            count += 1
            if count % 100 == 0:
                print(f"Cached {count} new tags", flush=True)
    conn.execute("""
        CREATE OR REPLACE TABLE CONVERSATION_TAGS AS
        SELECT conversation_id, category, confidence, model
        FROM sample JOIN tag_cache.labels USING (conversation_id, digest)
    """)
    return count


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=100)
    args = parser.parse_args()
    load_dotenv(db.ROOT / ".env")
    with duckdb.connect(db.DB_PATH) as conn, TypeSafeClient(model=MODEL) as client:
        count = build(conn, client, args.size)
        print(f"{count} new Jev calls")
        counts = conn.execute("SELECT category, count(*) FROM CONVERSATION_TAGS GROUP BY 1 ORDER BY 2 DESC")
        for category, n in counts.fetchall():
            print(f"{category}: {n:,}")


if __name__ == "__main__":
    main()
