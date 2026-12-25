"""test_rag.py — Recursive chunking, fallback embeddings, SQLite hybrid RRF search, and session isolation."""

import asyncio
from rag.embeddings import _hash_to_embedding, cosine_similarity
from rag.ingestion import _recursive_split_text, ingest_file
from rag.vector_store import VectorStore, _apply_rrf
import rag.ingestion as ingestion_mod


def test_recursive_split_and_cosine():
    text = ("Alpha paragraph about LangGraph checkpoints.\n\n" * 30).strip()
    chunks = _recursive_split_text(text, chunk_size=200, chunk_overlap=30)
    assert len(chunks) > 2
    assert all(len(c) <= 260 for c in chunks)

    v1 = _hash_to_embedding("langgraph sqlite checkpoint")
    v2 = _hash_to_embedding("langgraph sqlite checkpoint branching")
    v3 = _hash_to_embedding("banana smoothie recipe")
    assert cosine_similarity(v1, v2) > cosine_similarity(v1, v3)


def test_rrf_merges_vector_and_keyword_ranks():
    c1 = {"id": "a", "content": "alpha"}
    c2 = {"id": "b", "content": "beta"}
    c3 = {"id": "c", "content": "gamma"}
    fused = _apply_rrf([("a", c1), ("b", c2)], [("b", c2), ("c", c3)], top_k=3)
    # "b" appears in both lists, so it wins RRF
    assert fused[0]["id"] == "b"


def test_sqlite_vector_store_ingest_search_and_isolation(tmp_db_path, tmp_work_dir, monkeypatch):
    store = VectorStore(db_path=tmp_db_path)
    monkeypatch.setattr(ingestion_mod, "get_vector_store", lambda: store)

    doc_a = tmp_work_dir / "auth.py"
    doc_a.write_text("def verify_jwt_signature(token):\n    # Validates HMAC-SHA256 JWT tokens\n    return True\n", encoding="utf-8")
    doc_b = tmp_work_dir / "notes.txt"
    doc_b.write_text("Grocery list: apples, milk, bread.\n", encoding="utf-8")

    async def _run():
        await store.initialize()
        res_a = await ingest_file(str(doc_a), session_id="sess_A")
        res_b = await ingest_file(str(doc_b), session_id="sess_B")
        assert res_a["chunks_count"] >= 1 and res_b["chunks_count"] >= 1

        q = "verify_jwt_signature HMAC"
        qvec = _hash_to_embedding(q)
        hits_a = await store.hybrid_search(q, qvec, session_id="sess_A", top_k=3)
        assert hits_a and "verify_jwt_signature" in hits_a[0]["content"]
        assert all(h["session_id"] == "sess_A" for h in hits_a)

        await store.delete_session_chunks("sess_A")
        assert await store.hybrid_search(q, qvec, session_id="sess_A", top_k=3) == []

    asyncio.run(_run())
