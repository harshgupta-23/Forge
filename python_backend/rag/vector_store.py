"""vector_store.py — Local SQLite vector + keyword hybrid store fused via Reciprocal Rank Fusion (RRF)."""

import json
import uuid
from typing import Any, Optional

import aiosqlite
from rag.embeddings import cosine_similarity
from server.dependencies import AGENT_HOME

LOCAL_DB_PATH = AGENT_HOME / "forge_checkpoints.db"


def _apply_rrf(vec_items: list[tuple[str, dict]], fts_items: list[tuple[str, dict]], top_k: int) -> list[dict[str, Any]]:
    """Reciprocal Rank Fusion (1 / (60 + rank)) merging vector and keyword rankings."""
    scores: dict[str, float] = {}
    chunks: dict[str, dict[str, Any]] = {}
    for rank, (cid, chunk) in enumerate(vec_items):
        scores[cid] = scores.get(cid, 0.0) + 1.0 / (60.0 + rank + 1)
        chunks.setdefault(cid, chunk)
    for rank, (cid, chunk) in enumerate(fts_items):
        scores[cid] = scores.get(cid, 0.0) + 1.0 / (60.0 + rank + 1)
        chunks.setdefault(cid, chunk)

    ranked = []
    for cid, score in sorted(scores.items(), key=lambda x: x[1], reverse=True)[:top_k]:
        item = chunks[cid]
        item["rrf_score"] = score
        ranked.append(item)
    return ranked


class VectorStore:
    """Stores document chunks in SQLite and runs hybrid vector + keyword RRF search."""

    def __init__(self, db_path=None):
        self.db_path = db_path

    @property
    def _path(self) -> str:
        return str(self.db_path or LOCAL_DB_PATH)

    async def initialize(self) -> None:
        AGENT_HOME.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self._path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS forge_document_chunks (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    embedding TEXT NOT NULL,
                    metadata TEXT DEFAULT '{}',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
            """)
            await db.execute("CREATE INDEX IF NOT EXISTS idx_chunks_session ON forge_document_chunks (session_id);")
            await db.commit()

    async def add_chunks(self, chunks: list[dict[str, Any]]) -> int:
        if not chunks:
            return 0
        async with aiosqlite.connect(self._path) as db:
            for ch in chunks:
                await db.execute(
                    """INSERT OR REPLACE INTO forge_document_chunks
                       (id, session_id, file_path, filename, chunk_index, content, embedding, metadata)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        ch.get("id") or f"chk_{uuid.uuid4().hex[:12]}",
                        ch.get("session_id", "global"),
                        ch.get("file_path", ""),
                        ch.get("filename", ""),
                        ch.get("chunk_index", 0),
                        ch.get("content", ""),
                        json.dumps(ch["embedding"]),
                        json.dumps(ch.get("metadata", {})),
                    ),
                )
            await db.commit()
        return len(chunks)

    async def hybrid_search(
        self,
        query: str,
        query_vector: list[float],
        session_id: Optional[str] = None,
        top_k: int = 5,
    ) -> list[dict[str, Any]]:
        """Retrieves bounded candidates from SQLite, scores by cosine similarity + keyword overlap, and fuses via RRF."""
        pool_limit = max(top_k * 3, 12)
        candidate_limit = min(500, max(50, pool_limit * 10))
        query_terms = [t.lower() for t in query.split() if len(t) > 1]

        async with aiosqlite.connect(self._path) as db:
            where = ["(session_id = ? OR session_id = 'global')"] if session_id else []
            params: list[Any] = [session_id] if session_id else []

            rows = []
            if query_terms:
                likes = " OR ".join("content LIKE ?" for _ in query_terms[:5])
                kw_where = f"{' AND '.join(where)} AND ({likes})" if where else likes
                kw_params = params + [f"%{t}%" for t in query_terms[:5]] + [candidate_limit]
                async with db.execute(
                    f"SELECT id, session_id, file_path, filename, chunk_index, content, embedding, metadata "
                    f"FROM forge_document_chunks WHERE {kw_where} LIMIT ?",
                    kw_params,
                ) as cur:
                    rows = list(await cur.fetchall())

            # Backfill remaining candidate slots for pure-semantic matches without exact keywords
            if len(rows) < candidate_limit:
                seen_ids = [r[0] for r in rows]
                bf_where = list(where)
                bf_params = list(params)
                if seen_ids:
                    bf_where.append(f"id NOT IN ({','.join('?' for _ in seen_ids)})")
                    bf_params.extend(seen_ids)
                clause = f" WHERE {' AND '.join(bf_where)}" if bf_where else ""
                bf_params.append(candidate_limit - len(rows))
                async with db.execute(
                    f"SELECT id, session_id, file_path, filename, chunk_index, content, embedding, metadata "
                    f"FROM forge_document_chunks{clause} LIMIT ?",
                    bf_params,
                ) as cur:
                    rows.extend(await cur.fetchall())

        if not rows:
            return []

        def _to_chunk(r, sim=None):
            return {
                "id": r[0],
                "session_id": r[1],
                "file_path": r[2],
                "filename": r[3],
                "chunk_index": r[4],
                "content": r[5],
                "vector_similarity": sim,
                "metadata": json.loads(r[7] or "{}"),
            }

        scored_vec = []
        scored_fts = []
        for r in rows:
            try:
                sim = cosine_similarity(query_vector, json.loads(r[6]))
            except Exception:
                sim = 0.0
            scored_vec.append((r[0], sim, r))
            c_lower = r[5].lower()
            overlap = sum(1 for term in query_terms if term in c_lower)
            if overlap > 0:
                scored_fts.append((r[0], overlap, r))

        scored_vec.sort(key=lambda x: x[1], reverse=True)
        scored_fts.sort(key=lambda x: x[1], reverse=True)

        vec_items = [(cid, _to_chunk(r, sim)) for cid, sim, r in scored_vec[:pool_limit]]
        fts_items = [(cid, _to_chunk(r)) for cid, _, r in scored_fts[:pool_limit]]
        return _apply_rrf(vec_items, fts_items, top_k)

    async def delete_session_chunks(self, session_id: str) -> None:
        async with aiosqlite.connect(self._path) as db:
            await db.execute("DELETE FROM forge_document_chunks WHERE session_id = ?;", (session_id,))
            await db.commit()


vector_store = VectorStore()


def get_vector_store() -> VectorStore:
    return vector_store
