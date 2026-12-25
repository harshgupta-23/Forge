"""semantic_search.py — Hybrid vector + keyword RRF search over attached documents."""

import asyncio
import concurrent.futures
from typing import Optional
from langchain_core.tools import tool


def _run_async(coro):
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop and loop.is_running():
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, coro).result()
    return asyncio.run(coro)


@tool
def semantic_search(query: str, top_k: int = 5, session_id: Optional[str] = None) -> str:
    """
    Hybrid vector similarity and keyword search (RRF) over attached documents.
    Use this to locate relevant functions, sections, or passages in large attached files.
    """
    if not query or not query.strip():
        return "ERROR: Please provide a valid non-empty search query."

    from rag.embeddings import embedding_manager
    from rag.vector_store import get_vector_store
    from storage.session_manager import session_manager

    active_sess = session_id or session_manager.current_thread_id

    async def _search():
        query_vec = await embedding_manager.embed_query(query)
        return await get_vector_store().hybrid_search(
            query=query, query_vector=query_vec, session_id=active_sess, top_k=top_k
        )

    try:
        results = _run_async(_search())
    except Exception as exc:
        return f"[semantic_search Error]: {exc}"

    if not results:
        return f"No relevant document chunks found matching query '{query}'. Attach a file first."

    lines = [f"Found {len(results)} relevant excerpt(s) for query: {query!r}\n"]
    for idx, item in enumerate(results, 1):
        score = f" (RRF: {item['rrf_score']:.4f})" if "rrf_score" in item else ""
        lines.append(f"--- [Excerpt {idx}: {item.get('filename', 'unknown')} (Chunk #{item.get('chunk_index', 0)})]{score} ---")
        lines.append(f"Path: {item.get('file_path', '')}")
        lines.append(item.get("content", "").strip())
        lines.append("")
    return "\n".join(lines).strip()
