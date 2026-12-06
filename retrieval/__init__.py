"""Retrieval models, swappable interfaces, exact BM25, RRF fusion, Cohere rerank, and service clients."""

from retrieval.bm25 import compute_exact_bm25_scores
from retrieval.fusion import ReciprocalRankFusion
from retrieval.gemini_clients import GeminiChatClient, GeminiEmbeddingClient
from retrieval.interfaces import (
    DocumentRepository,
    EmbeddingProvider,
    KeywordRetriever,
    RankFusionStrategy,
    Reranker,
    StructuredChatProvider,
    VectorRetriever,
)
from retrieval.models import (
    PersistedBM25Chunk,
    RerankedChunk,
    RetrievedChunk,
    SearchFilters,
)
from retrieval.reranker import CohereReranker, NoOpReranker
from retrieval.supabase_store import SupabaseStore

__all__ = [
    "CohereReranker",
    "DocumentRepository",
    "EmbeddingProvider",
    "GeminiChatClient",
    "GeminiEmbeddingClient",
    "KeywordRetriever",
    "NoOpReranker",
    "PersistedBM25Chunk",
    "RankFusionStrategy",
    "ReciprocalRankFusion",
    "RerankedChunk",
    "Reranker",
    "RetrievedChunk",
    "SearchFilters",
    "StructuredChatProvider",
    "SupabaseStore",
    "VectorRetriever",
    "compute_exact_bm25_scores",
]
