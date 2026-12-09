# Hybrid search: BM25 + embeddings

- Status: planned, not started.
- Today: the agent's `search` tool is keyword-only (DuckDB `fts`, BM25 over `QA_PAIRS` question + answer).
- Goal: also find pairs that match the meaning of a query, not only its words.

## Why

Keyword search misses paraphrases and matches words out of context.
For example, "creative writing" finds questions that are *about* creative writing, not pieces of creative writing.
Embeddings handle intent; BM25 stays better for exact terms, names and code identifiers. Fusing both keeps each strength.

## Design

```text
QA_PAIRS ──> BM25 index (exists) ──┐
         └─> embeddings ──> vectors ┴─> rank fusion ──> search tool
```

| Part | Decision |
|---|---|
| Unit | Same as BM25: one document per `QA_PAIRS` row, question + answer |
| Embeddings | OpenAI embeddings API; check the model, dimensions and price first |
| Storage | A `QA_VECTORS(pair_id, embedding FLOAT[n])` table in `data/hermes3.duckdb` |
| Similarity | Exact `array_cosine_similarity` at first; add DuckDB `vss` (HNSW) only if too slow |
| Fusion | Reciprocal rank fusion: `score = Σ 1 / (60 + rank)` over the BM25 and vector top 50 |
| Tool | `search` keeps its name and output; fusion is internal |

## Cost and caching

- About 1M pairs. Estimate tokens and cost before any bulk run; start with a sample (e.g. 50k pairs, chosen by hashing `pair_id`).
- Cache vectors by `pair_id`, model and input hash in a file outside the database, so `make data` can rebuild without paying again.
- Long pairs exceed the embedding input limit: split them or embed the question plus the start of the answer. Never truncate silently.
- Embedding runs are paid work: keep them out of `make data` by default, behind their own target.

## Check

- Compare BM25, vector and fused results with the `search` eval suite (`python -m evals.run search`), which has exact-term and paraphrase queries; grow it towards 20 queries.
- Keep the fused search only if it is clearly better on those queries.
