"""Live integration: the real Gemini, Cohere, Ollama and Supabase endpoints, a few calls each.

Skipped unless NOTESTUDY_LIVE=1, so a plain `pytest tests` never spends quota. Keys come from .env as in the app; a
service whose key is missing, or Ollama when it is not running, skips only its own tests.
Run: NOTESTUDY_LIVE=1 python -X utf8 -m pytest tests/test_live.py -v
"""

import os

import httpx
import pytest

from config.settings import Settings
from graph.service import GraphService
from graph.state import RouteDecision
from ingest.service import IngestService
from prompts.loader import load_prompt
from retrieval.fusion import ReciprocalRankFusion
from retrieval.gemini_clients import GeminiEmbeddingClient
from retrieval.models import RetrievedChunk, SearchFilters
from retrieval.ollama_client import OllamaChatClient
from retrieval.reranker import CohereReranker
from tests.conftest import InMemoryDocumentRepository
from tests.test_e2e import PDF_PATH, FixtureSearch

pytestmark = [pytest.mark.live,
              pytest.mark.skipif(os.environ.get("NOTESTUDY_LIVE") != "1", reason="set NOTESTUDY_LIVE=1 to call live services")]


@pytest.fixture(scope="module")
def settings() -> Settings:
    return Settings()  # reads .env


@pytest.fixture
def need_gemini(settings):
    if not settings.gemini_api_key:
        pytest.skip("no GEMINI_API_KEY")


@pytest.fixture
def need_cohere(settings):
    if not settings.cohere_api_key:
        pytest.skip("no COHERE_API_KEY")


@pytest.fixture
async def ollama(settings):
    try:
        async with httpx.AsyncClient(timeout=3) as http:
            tags = (await http.get(f"{settings.ollama_base_url}/api/tags")).json()
    except (httpx.HTTPError, ValueError):
        pytest.skip("Ollama is not running")
    if settings.ollama_chat_model not in {model["name"] for model in tags.get("models", [])}:
        pytest.skip(f"Ollama has no {settings.ollama_chat_model}")
    return OllamaChatClient(settings=settings)


async def test_supabase_auth_service_answers_to_the_publishable_key(settings):
    if not (settings.supabase_url and settings.supabase_publishable_key):
        pytest.skip("no Supabase settings")
    async with httpx.AsyncClient(timeout=10) as http:
        response = await http.get(f"{settings.supabase_url}/auth/v1/settings",
                                  headers={"apikey": settings.supabase_publishable_key})
    assert response.status_code == 200 and "external" in response.json()


async def test_gemini_embeds_a_vietnamese_query_to_a_fixed_size_vector(settings, need_gemini):
    first, second = await GeminiEmbeddingClient(settings=settings).embed_queries(["Hạn nộp học bổng?", "Cổng UDP nào?"])
    assert len(first) == len(second) > 100 and first != second


async def test_cohere_ranks_the_relevant_passage_first(settings, need_cohere):
    def chunk(index, text):
        return RetrievedChunk(chunk_id=f"c{index}", doc_id="d", filename="f.pdf", page_number=index, chunk_index=index,
                              content=text, score=0.5, source="vector")

    ranked = await CohereReranker(settings=settings).rerank(
        query="Hạn nộp hồ sơ học bổng là khi nào?", top_n=3,
        chunks=[chunk(1, "Nhà trường có thư viện mở cửa từ 7 giờ."), chunk(2, "Hạn nộp hồ sơ học bổng là ngày 15 tháng 9."),
                chunk(3, "Sinh viên đóng học phí theo từng học kỳ.")])
    assert ranked[0].chunk_id == "c2"


async def test_ollama_routes_a_greeting_and_a_document_question(ollama):
    async def route(question, scope_selected):  # the prompt and the user message are the ones the graph sends
        user = (f"\n\n<scope_selected>{str(scope_selected).lower()}</scope_selected>\n"
                f"<latest_user_question>\n{question}\n</latest_user_question>")
        return (await ollama.complete_structured(system_prompt=load_prompt("router"), user_prompt=user,
                                                 schema=RouteDecision)).route

    assert await route("Xin chào bạn", False) == "direct"
    assert await route("Hạn nộp hồ sơ học bổng là khi nào?", True) == "pdf"


async def test_a_real_pdf_is_indexed_and_answered_with_its_page_cited(settings, need_gemini, need_cohere, ollama):
    repo, embedder = InMemoryDocumentRepository(), GeminiEmbeddingClient(settings=settings)
    upload = await IngestService(settings=settings, repository=repo, embedder=embedder).ingest_document(
        content=PDF_PATH.read_bytes(), filename="Học bổng.pdf")
    graph = GraphService(settings=settings, chat_provider=ollama, embedder=embedder,
                         vector_retriever=FixtureSearch(repo, "vector"), keyword_retriever=FixtureSearch(repo, "keyword"),
                         fusion_strategy=ReciprocalRankFusion(), reranker=CohereReranker(settings=settings))
    result = await graph.run(question="Hạn nộp hồ sơ học bổng là khi nào?", history=None, documents=[upload.document],
                             filters=SearchFilters(doc_id=upload.document.doc_id))
    assert not result["insufficient_context"] and "15" in result["answer"]
    assert [(source.filename, source.page_number) for source in result["sources"]][:1] == [("Học bổng.pdf", 2)]
