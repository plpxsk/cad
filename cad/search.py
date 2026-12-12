import re

from cad import embeddings

SNIPPET_CHARS = 300
SYSTEM_CHARS = 160

BM25 = """
SELECT * FROM (
    SELECT pair_id, fts_main_QA_PAIRS.match_bm25(
        pair_id, $query, field_weights := map(['question', 'answer'], [2.0, 1.0])
    ) AS score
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
       question, answer, system
FROM QA_PAIRS JOIN ({ranking}) AS matches USING (pair_id)
QUALIFY row_number() OVER (PARTITION BY lower(trim(question)) ORDER BY matches.score DESC, pair_id) = 1
ORDER BY matches.score DESC, pair_id
LIMIT $hits
"""


def search_sql(mode: str) -> str:
    ranking = {"bm25": BM25, "vector": VECTOR, "hybrid": HYBRID}[mode]
    return SNIPPETS.format(ranking=ranking, decimals=2 if mode == "bm25" else 6)


def match_position(text: str, query: str) -> int:
    lower = text.lower()
    start = lower.find(query.lower())
    if start >= 0:
        return start
    for term in sorted(re.findall(r"\w{3,}", query.lower()), key=len, reverse=True):
        start = lower.find(term)
        if start >= 0:
            return start
    return -1


def snippet(text: str, position: int, size: int, *, keep_end=False) -> str:
    if len(text) <= size:
        return text
    if position < 0 and keep_end:
        # Long questions often paste context first and put the ask at the end.
        half = (size - 3) // 2
        return text[:half] + " … " + text[-half:]
    width = size - 4
    start = max(0, min(position - width // 2, len(text) - width))
    end = start + width
    return ("… " if start else "") + text[start:end] + (" …" if end < len(text) else "")


def search_hit(row: tuple, query: str) -> dict:
    pair_id, conversation_id, score, question, answer, system = row
    hit = {
        "pair_id": pair_id,
        "conversation_id": conversation_id,
        "score": score,
        "question": snippet(question, match_position(question, query), SNIPPET_CHARS, keep_end=True),
        "answer": snippet(answer, match_position(answer, query), SNIPPET_CHARS),
    }
    if system and (position := match_position(system, query)) >= 0:
        hit["system"] = snippet(system, position, SYSTEM_CHARS)
    return hit
