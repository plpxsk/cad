# Hybrid search: BM25 + embeddings

- Status: implemented and compared on a deterministic 50,000-pair sample. See the [report](../reports/improvements.md).
- The agent defaults to BM25. `cad agent --hybrid` combines BM25 with semantic search.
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
| Embeddings | [text-embedding-3-small](https://developers.openai.com/api/docs/models/text-embedding-3-small), $0.02 per million input tokens, [shortened to 512 dimensions](https://developers.openai.com/api/docs/guides/embeddings) to limit storage and scan cost |
| Storage | A `QA_VECTORS(pair_id, embedding FLOAT[512])` table in `data/hermes3.duckdb` |
| Similarity | Exact `array_cosine_similarity` at first; add DuckDB `vss` (HNSW) only if too slow |
| Fusion | Reciprocal rank fusion: `score = Σ 1 / (60 + rank)` over the BM25 and vector top 50 |
| Tool | `search` keeps its name and output; fusion is internal |

## Cost and caching

- `make estimate` counts uncached tokens. The default sample takes the first 50,000 pairs ordered by the hash of `pair_id`.
- The separate cache keys vectors by `pair_id`, model, dimensions and SHA-256 of the input.
- Inputs start with the question followed by a newline and the answer. The builder logs the id and original length for each input clipped to 8,191 tokens.
- Only `make vectors` requests document embeddings.

## Check

- Compare BM25, vector and fused results with the `search` eval suite (`python -m evals.run search --compare`) on 10 exact-term and 10 paraphrase queries.
- Fusion improved paraphrase retrieval but lost some exact-term precision, so it remains opt-in.
