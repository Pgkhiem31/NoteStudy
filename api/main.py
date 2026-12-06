"""Default server entrypoint wiring the available chat providers."""

from __future__ import annotations

import uvicorn

from api.account_routes import build_account_router
from api.app import create_app
from api.note_service import NoteService
from config.settings import get_settings
from graph.service import GraphService
from ingest.service import IngestService
from retrieval.fusion import ReciprocalRankFusion
from retrieval.gemini_clients import GeminiChatClient, GeminiEmbeddingClient
from retrieval.ollama_client import OllamaChatClient
from retrieval.reranker import CohereReranker, LocalReranker, NoOpReranker
from retrieval.supabase_store import (
    SupabaseBM25Retriever,
    SupabaseStore,
    SupabaseVectorRetriever,
)

settings = get_settings()

# Initialize external service clients
embed_client = GeminiEmbeddingClient(settings=settings)
fusion = ReciprocalRankFusion(k=settings.rrf_k)

# Reorder candidates by relevance with Cohere or a local cross-encoder when configured; otherwise keep RRF order.
if settings.cohere_api_key:
    reranker = CohereReranker(settings=settings)
elif settings.local_rerank_model:
    reranker = LocalReranker(settings=settings)
else:
    reranker = NoOpReranker()


def build_graph_service(provider: str, corpus: SupabaseStore) -> GraphService:
    return GraphService(
        settings=settings,
        chat_provider=providers[provider],
        router_provider=router_providers[provider],
        embedder=embed_client,
        vector_retriever=SupabaseVectorRetriever(corpus),
        keyword_retriever=SupabaseBM25Retriever(corpus),
        fusion_strategy=fusion,
        reranker=reranker,
        corpus_reader=corpus,
    )


providers = {"gemini": GeminiChatClient(settings=settings), "ollama": OllamaChatClient(settings=settings)}
router_providers = {
    **providers,
    "ollama": OllamaChatClient(settings=settings.model_copy(
        update={"ollama_chat_model": settings.ollama_router_model or settings.ollama_chat_model}
    )),
}

if settings.notestudy_local_mode:
    store = SupabaseStore(settings=settings)
    ingest_service = IngestService(settings=settings, repository=store, embedder=embed_client)
    app = create_app(
        settings=settings,
        ingest_service=ingest_service,
        graph_service=build_graph_service("gemini", store),
        ollama_graph_service=build_graph_service("ollama", store),
        repository=store,
        notes=NoteService(settings, store, ingest_service),
    )
else:
    account_router = build_account_router(
        settings, embed_client, build_graph_service,
    )
    app = create_app(settings=settings, account_router=account_router)

if __name__ == "__main__":
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        reload=False,
    )
