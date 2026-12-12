from unittest.mock import Mock

import duckdb
import pytest

from cad import embeddings
from scripts.data import vectors


def test_cache_survives_rebuild_and_refreshes_changed_inputs(tmp_path, monkeypatch, capsys):
    encoding = Mock()
    encoding.encode_ordinary.return_value = [1] * 9000
    monkeypatch.setattr(vectors.tiktoken, "encoding_for_model", lambda model: encoding)
    embed = Mock(return_value=[[1.0] * embeddings.DIMENSIONS])
    monkeypatch.setattr(embeddings, "embed", embed)
    cache = tmp_path / "cache.duckdb"
    for question in ["first", "first", "changed"]:
        with duckdb.connect() as conn:
            conn.execute("CREATE TABLE QA_PAIRS AS SELECT 'a' pair_id, ? question, 'answer' AS answer", [question])
            vectors.prepare(conn, cache, 1)
            vectors.build(conn, None)
            assert conn.execute("SELECT pair_id, embedding[1] FROM QA_VECTORS").fetchall() == [("a", 1)]
    assert embed.call_count == 2
    assert len(embed.call_args.args[1][0]) == vectors.TOKEN_LIMIT
    assert "using first" in capsys.readouterr().out


def test_partial_build_resumes_from_cached_batches(tmp_path, monkeypatch):
    encoding = Mock()
    encoding.encode_ordinary.return_value = [1, 2]
    monkeypatch.setattr(vectors.tiktoken, "encoding_for_model", lambda model: encoding)
    monkeypatch.setattr(vectors, "BATCH_TOKENS", 2)
    batch = [[1.0] * embeddings.DIMENSIONS]
    embed = Mock(side_effect=[batch, RuntimeError("interrupted"), batch])
    monkeypatch.setattr(embeddings, "embed", embed)
    with duckdb.connect() as conn:
        conn.execute("CREATE TABLE QA_PAIRS AS SELECT range::VARCHAR AS pair_id, 'q' AS question, 'a' AS answer FROM range(2)")
        vectors.prepare(conn, tmp_path / "cache.duckdb", 2)
        with pytest.raises(RuntimeError, match="interrupted"):
            vectors.build(conn, None)
        assert conn.execute("SELECT count(*) FROM missing").fetchone() == (1,)
        vectors.build(conn, None)
        assert conn.execute("SELECT count(*) FROM QA_VECTORS").fetchone() == (2,)
