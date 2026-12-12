from cad import embeddings

BM25 = """
SELECT * FROM (
    SELECT pair_id, fts_main_QA_PAIRS.match_bm25(pair_id, $query) AS score
    FROM QA_PAIRS
)
WHERE score IS NOT NULL
ORDER BY score DESC, pair_id
LIMIT 50
"""

VECTOR = f"""
SELECT pair_id, array_cosine_similarity(embedding, $vector::FLOAT[{embeddings.DIMENSIONS}]) AS score
FROM QA_VECTORS
ORDER BY score DESC, pair_id
LIMIT 50
"""

HYBRID = f"""
WITH keywords AS ({BM25}), neighbors AS ({VECTOR}),
ranks AS (
    SELECT pair_id, row_number() OVER (ORDER BY score DESC, pair_id) AS position FROM keywords
    UNION ALL
    SELECT pair_id, row_number() OVER (ORDER BY score DESC, pair_id) AS position FROM neighbors
)
SELECT pair_id, sum(1.0 / (60 + position)) AS score
FROM ranks
GROUP BY pair_id
"""

SNIPPETS = """
SELECT pair_id, conversation_id, round(score, {decimals}) AS score,
       -- Long questions often paste context first and put the ask at the end.
       CASE WHEN length(question) <= $chars THEN question
            ELSE left(question, $chars // 2) || ' … ' || right(question, $chars // 2) END AS question,
       left(answer, $chars) AS answer
FROM QA_PAIRS JOIN ({ranking}) AS matches USING (pair_id)
ORDER BY matches.score DESC, pair_id
LIMIT $hits
"""


def search_sql(mode: str) -> str:
    ranking = {"bm25": BM25, "vector": VECTOR, "hybrid": HYBRID}[mode]
    return SNIPPETS.format(ranking=ranking, decimals=2 if mode == "bm25" else 6)
