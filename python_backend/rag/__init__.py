"""rag — Local SQLite hybrid RAG package (chunking, embeddings, RRF vector store)."""

from rag.embeddings import embedding_manager, EmbeddingManager, cosine_similarity
from rag.vector_store import vector_store, VectorStore, get_vector_store
from rag.ingestion import ingest_file

__all__ = [
    "embedding_manager",
    "EmbeddingManager",
    "cosine_similarity",
    "vector_store",
    "VectorStore",
    "get_vector_store",
    "ingest_file",
]
