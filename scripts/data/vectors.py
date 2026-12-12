import argparse
from pathlib import Path

import duckdb
import tiktoken
from dotenv import load_dotenv
from openai import OpenAI

from cad import db, embeddings

CACHE = db.DB_PATH.with_name("embeddings.duckdb")
PRICE_PER_MILLION = 0.02
TOKEN_LIMIT = 8191
BATCH_TOKENS = 250_000


def prepare(conn, cache: Path, pairs: int):
    conn.execute(f"ATTACH '{cache}' AS cache")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS cache.vectors (
            pair_id VARCHAR, digest VARCHAR, model VARCHAR, dimensions INTEGER, embedding FLOAT[],
            PRIMARY KEY (pair_id, digest, model, dimensions)
        )
    """)
    conn.execute("""
        CREATE TEMP TABLE sample AS
        SELECT pair_id, question || chr(10) || answer AS document, sha256(document) AS digest,
               $model AS model, $dimensions AS dimensions
        FROM QA_PAIRS
        WHERE pair_id IN (SELECT pair_id FROM QA_PAIRS ORDER BY hash(pair_id), pair_id LIMIT $pairs)
    """, {"model": embeddings.MODEL, "dimensions": embeddings.DIMENSIONS, "pairs": pairs})
    conn.execute("""
        CREATE TEMP VIEW missing AS
        SELECT * FROM sample ANTI JOIN cache.vectors USING (pair_id, digest, model, dimensions)
    """)


def batches(conn):
    encoding = tiktoken.encoding_for_model(embeddings.MODEL)
    rows = conn.execute("SELECT pair_id, digest, document FROM missing")
    batch = []
    total = 0
    while chunk := rows.fetchmany(512):
        for pair_id, digest, document in chunk:
            tokens = encoding.encode_ordinary(document)
            if len(tokens) > TOKEN_LIMIT:
                print(f"{pair_id}: using first {TOKEN_LIMIT} of {len(tokens)} tokens")
                tokens = tokens[:TOKEN_LIMIT]
            if total + len(tokens) > BATCH_TOKENS or len(batch) == 512:
                yield batch, total
                batch, total = [], 0
            batch.append((pair_id, digest, tokens))
            total += len(tokens)
    if batch:
        yield batch, total


def build(conn, client):
    # A second cursor lets each paid batch commit while the first streams the sample.
    with conn.cursor() as writer:
        for batch, count in batches(conn):
            ids, digests, inputs = zip(*batch)
            vectors = embeddings.embed(client, list(inputs))
            writer.execute("""
                INSERT INTO cache.vectors
                SELECT unnest(?), unnest(?), ?, ?, unnest(?)
            """, [ids, digests, embeddings.MODEL, embeddings.DIMENSIONS, vectors])
            print(f"Cached {len(ids)} pairs ({count:,} tokens)", flush=True)
    conn.execute(f"""
        CREATE OR REPLACE TABLE QA_VECTORS AS
        SELECT pair_id, embedding::FLOAT[{embeddings.DIMENSIONS}] AS embedding
        FROM sample JOIN cache.vectors USING (pair_id, digest, model, dimensions)
    """)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pairs", type=int, default=50_000)
    parser.add_argument("--build", action="store_true")
    args = parser.parse_args()
    load_dotenv(db.ROOT / ".env")
    with duckdb.connect(db.DB_PATH) as conn:
        prepare(conn, CACHE, args.pairs)
        tokens = sum(count for _, count in batches(conn))
        print(f"{tokens:,} uncached tokens, estimated cost ${tokens * PRICE_PER_MILLION / 1e6:.4f}", flush=True)
        if args.build:
            build(conn, OpenAI() if tokens else None)


if __name__ == "__main__":
    main()
