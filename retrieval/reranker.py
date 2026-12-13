"""Cohere v2 reranker, local cross-encoder reranker and swappable no-op reranker."""

from __future__ import annotations

import asyncio

import httpx

from config.errors import ConfigurationError
from config.logging import get_logger
from config.settings import Settings
from retrieval.models import RerankedChunk, RetrievedChunk
from retrieval.retry import TransientHTTPStatusError, with_retries


class CohereReranker:
    """Calls Cohere v2 /v2/rerank with rerank-v3.5 (configurable), bounded timeout, and retries."""

    def __init__(
        self,
        *,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(
            timeout=httpx.Timeout(settings.http_timeout_seconds)
        )
        self._logger = get_logger("notestudy.cohere", settings.log_level)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def rerank(
        self,
        *,
        query: str,
        chunks: list[RetrievedChunk],
        top_n: int,
        score_threshold: float | None = None,
    ) -> list[RerankedChunk]:
        if not chunks or top_n <= 0:
            return []
        if not self._settings.cohere_api_key:
            raise ConfigurationError(
                "Thiếu COHERE_API_KEY để xếp hạng lại kết quả tìm kiếm.",
                log_message="COHERE_API_KEY is not configured",
            )

        effective_top_n = min(top_n, len(chunks))
        url = f"{self._settings.cohere_base_url}/v2/rerank"
        headers = {
            "Authorization": f"Bearer {self._settings.cohere_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._settings.cohere_rerank_model,
            "query": query,
            "documents": [chunk.content for chunk in chunks],
            "top_n": effective_top_n,
        }

        async def _call() -> dict:
            response = await self._client.post(url, headers=headers, json=payload)
            if response.status_code in {408, 425, 429, 500, 502, 503, 504}:
                raise TransientHTTPStatusError(response.status_code)
            response.raise_for_status()
            return response.json()

        data = await with_retries(
            _call,
            service_label_vi="Cohere Rerank",
            service_name_en="cohere_rerank",
            max_retries=self._settings.max_retries,
            base_delay_seconds=self._settings.retry_base_delay_seconds,
            max_delay_seconds=self._settings.retry_max_delay_seconds,
            logger=self._logger,
        )

        reranked: list[RerankedChunk] = []
        for item in data.get("results", []):
            idx = item.get("index")
            relevance_score = float(item.get("relevance_score", 0.0))
            if not isinstance(idx, int) or idx < 0 or idx >= len(chunks):
                continue
            if score_threshold is not None and relevance_score < score_threshold:
                continue
            src = chunks[idx]
            reranked.append(
                RerankedChunk(
                    chunk_id=src.chunk_id,
                    doc_id=src.doc_id,
                    filename=src.filename,
                    page_number=src.page_number,
                    page_end=src.page_end,
                    chunk_index=src.chunk_index,
                    content=src.content,
                    rerank_score=relevance_score,
                    rrf_score=src.score,
                )
            )

        reranked.sort(key=lambda item: (-item.rerank_score, item.chunk_id))
        return reranked[:top_n]


class LocalReranker:
    """Scores (question, chunk) pairs with a local cross-encoder such as BAAI/bge-reranker-v2-m3."""

    def __init__(self, *, settings: Settings, model=None) -> None:
        if model is None:
            from sentence_transformers import CrossEncoder  # heavy optional dependency, loaded only when enabled

            # 1024 tokens covers an 800-character chunk plus the question and bounds GPU memory.
            model = CrossEncoder(settings.local_rerank_model, max_length=1024)
        self._model = model
        self._lock = asyncio.Lock()  # one batch at a time on the shared GPU model

    async def rerank(
        self,
        *,
        query: str,
        chunks: list[RetrievedChunk],
        top_n: int,
        score_threshold: float | None = None,
    ) -> list[RerankedChunk]:
        if not chunks or top_n <= 0:
            return []
        async with self._lock:
            scores = await asyncio.to_thread(self._model.predict, [(query, chunk.content) for chunk in chunks])
        reranked = [
            RerankedChunk(
                chunk_id=chunk.chunk_id,
                doc_id=chunk.doc_id,
                filename=chunk.filename,
                page_number=chunk.page_number,
                page_end=chunk.page_end,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                rerank_score=float(score),
                rrf_score=chunk.score,
            )
            for chunk, score in zip(chunks, scores)
            if score_threshold is None or score >= score_threshold
        ]
        reranked.sort(key=lambda item: (-item.rerank_score, item.chunk_id))
        return reranked[:top_n]


class NoOpReranker:
    """Deterministic pass-through reranker preserving RRF ordering."""

    async def rerank(
        self,
        *,
        query: str,
        chunks: list[RetrievedChunk],
        top_n: int,
        score_threshold: float | None = None,
    ) -> list[RerankedChunk]:
        del query
        results: list[RerankedChunk] = []
        for chunk in chunks[:top_n]:
            if score_threshold is not None and chunk.score < score_threshold:
                continue
            results.append(
                RerankedChunk(
                    chunk_id=chunk.chunk_id,
                    doc_id=chunk.doc_id,
                    filename=chunk.filename,
                    page_number=chunk.page_number,
                    page_end=chunk.page_end,
                    chunk_index=chunk.chunk_index,
                    content=chunk.content,
                    rerank_score=chunk.score,
                    rrf_score=chunk.score,
                )
            )
        return results
