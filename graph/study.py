"""Quiz, flashcards and mind map made from the chosen files, each item tied to the excerpt it came from."""

from __future__ import annotations

import asyncio
import random
import re
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, Field

from config.errors import ExternalServiceError
from graph.builder import _format_pdf_context_xml, _spread
from graph.glossary import vietnamese_names
from prompts.loader import load_prompt
from retrieval.interfaces import BM25CorpusReader, StructuredChatProvider
from retrieval.models import SMALL_MODEL_OVERVIEW, OverviewBudget, PersistedBM25Chunk, SearchFilters

StudyKind = Literal["quiz", "flashcards", "mindmap"]
# Items asked for when the request names no count, and the most a request may ask for.
DEFAULT_COUNT: dict[str, int] = {"quiz": 5, "flashcards": 10, "mindmap": 6}
MAX_COUNT: dict[str, int] = {"quiz": 10, "flashcards": 20, "mindmap": 8}
_READ_LIMIT = 400  # chunks read per file; the excerpts are then spread over the whole file


class QuizDraft(BaseModel):
    question: str
    options: list[str] = Field(min_length=4, max_length=4)
    answer: int = Field(ge=0, le=3)
    explanation: str
    chunk_id: str


class CardDraft(BaseModel):
    front: str
    back: str
    chunk_id: str


class BranchDraft(BaseModel):
    label: str
    points: list[str] = Field(min_length=1)
    chunk_id: str


class QuizPayload(BaseModel):
    items: list[QuizDraft]


class CardsPayload(BaseModel):
    items: list[CardDraft]


class MindmapPayload(BaseModel):
    title: str = ""
    branches: list[BranchDraft]


class StudySource(BaseModel):
    filename: str
    page_number: int


class QuizQuestion(BaseModel):
    question: str
    options: list[str]
    answer: int
    explanation: str
    source: StudySource


class Flashcard(BaseModel):
    front: str
    back: str
    source: StudySource


class MindmapBranch(BaseModel):
    label: str
    points: list[str]
    source: StudySource


class StudyResult(BaseModel):
    kind: StudyKind
    title: str = ""
    excerpts: int  # how many excerpts the model read, spread over the chosen files
    quiz: list[QuizQuestion] = Field(default_factory=list)
    cards: list[Flashcard] = Field(default_factory=list)
    branches: list[MindmapBranch] = Field(default_factory=list)


_CHUNK_MENTION = re.compile(r"\b(?:(?:theo|trong|từ|ở) )?C\d{1,3}\b[,:]? ?", re.IGNORECASE)


def _clean(text: str) -> str:
    """One line of text, without the ids the model may copy from the excerpts ("Theo C2, ...")."""
    return " ".join(_CHUNK_MENTION.sub("", text).split())


async def _generate(
    *,
    kind: StudyKind,
    count: int,
    chat_provider: StructuredChatProvider,
    budget: OverviewBudget,
    excerpts: Sequence[PersistedBM25Chunk],
    rng: random.Random,
) -> StudyResult:
    """One model call over the given excerpts; items whose source is not one of them are dropped."""
    # One call has to fit the model's window, so a long excerpt is cut to its share of the character budget.
    room = budget.chars // len(excerpts)
    evidence = {f"C{index}": chunk.model_copy(update={"content": vietnamese_names(chunk.content)[:room]})
                for index, chunk in enumerate(excerpts, start=1)}
    schema = {"quiz": QuizPayload, "flashcards": CardsPayload, "mindmap": MindmapPayload}[kind]
    payload = await chat_provider.complete_structured(
        system_prompt=load_prompt(f"study_{kind}").replace("{{count}}", str(count)),
        # Said again after the excerpts: a small model follows the language of the text it just read.
        user_prompt=_format_pdf_context_xml(evidence) + "\n\nWrite every field in Vietnamese, even when the excerpts are in English.",
        schema=schema,
    )

    def source(chunk_id: str) -> StudySource | None:
        chunk = evidence.get(chunk_id.strip())
        return StudySource(filename=chunk.filename, page_number=chunk.page_number) if chunk else None

    result = StudyResult(kind=kind, excerpts=len(excerpts))
    if isinstance(payload, QuizPayload):
        for draft in payload.items[:count]:
            options = [_clean(option) for option in draft.options]
            origin = source(draft.chunk_id)
            if not origin or not all(options) or len({option.casefold() for option in options}) < 4:
                continue
            order = list(range(4))
            rng.shuffle(order)  # models tend to put the right answer in the same place
            result.quiz.append(QuizQuestion(
                question=_clean(draft.question), options=[options[index] for index in order],
                answer=order.index(draft.answer), explanation=_clean(draft.explanation), source=origin))
    elif isinstance(payload, CardsPayload):
        result.cards = [Flashcard(front=_clean(draft.front), back=_clean(draft.back), source=origin)
                        for draft in payload.items[:count] if (origin := source(draft.chunk_id))
                        and _clean(draft.front) and _clean(draft.back)]
    else:
        result.title = _clean(payload.title)
        result.branches = [MindmapBranch(label=_clean(draft.label), points=[p for p in map(_clean, draft.points) if p],
                                         source=origin)
                           for draft in payload.branches[:count] if (origin := source(draft.chunk_id))
                           and _clean(draft.label) and any(map(_clean, draft.points))]
    return result


async def make_study(
    *,
    kind: StudyKind,
    count: int | None,
    chat_provider: StructuredChatProvider,
    corpus_reader: BM25CorpusReader,
    filters: SearchFilters,
    doc_ids: Sequence[str],
    rng: random.Random | None = None,
) -> StudyResult:
    count = min(count or DEFAULT_COUNT[kind], MAX_COUNT[kind])
    budget = getattr(chat_provider, "overview_budget", SMALL_MODEL_OVERVIEW)
    rng = rng or random.Random()
    files: list[list[PersistedBM25Chunk]] = []
    for doc_id in dict.fromkeys(doc_ids):
        rows = await corpus_reader.list_filtered_bm25_chunks(
            filters=filters.model_copy(update={"doc_id": doc_id, "doc_ids": None}), limit=_READ_LIMIT, offset=0)
        if rows:
            rows.sort(key=lambda chunk: (chunk.page_number, chunk.chunk_index))
            files.append(rows)
    if not files:
        raise ExternalServiceError("Chưa có nội dung để tạo bài ôn tập từ các tài liệu đã chọn.",
                                   log_message="Study request found no chunks", status_code=422)
    if kind == "mindmap" or len(files) == 1:
        # One map shows the whole material; with one file there is nothing to share out.
        per_file = max(1, budget.chunks // len(files))
        calls = [([chunk for rows in files for chunk in _spread(rows, per_file)], count)]
    else:
        # One call per file with its share of the items, so a file cannot be left out of the quiz or the deck.
        shares = [count // len(files) + (index < count % len(files)) for index in range(len(files))]
        calls = [(_spread(rows, budget.chunks), share) for rows, share in zip(files, shares) if share]
    gate = asyncio.Semaphore(budget.parallel)

    async def one(excerpts: Sequence[PersistedBM25Chunk], share: int) -> StudyResult:
        async with gate:
            return await _generate(kind=kind, count=share, chat_provider=chat_provider, budget=budget,
                                   excerpts=excerpts, rng=rng)

    outcomes = await asyncio.gather(*(one(*call) for call in calls), return_exceptions=True)
    results = [outcome for outcome in outcomes if isinstance(outcome, StudyResult)]
    errors = [outcome for outcome in outcomes if isinstance(outcome, ExternalServiceError)]
    if not results and errors:
        raise errors[0]
    for outcome in outcomes:
        if not isinstance(outcome, (StudyResult, ExternalServiceError)):
            raise outcome  # a bug, not a model failure
    merged = StudyResult(kind=kind, title=results[0].title if results else "", excerpts=sum(r.excerpts for r in results))
    for result in results:
        merged.quiz += result.quiz
        merged.cards += result.cards
        merged.branches += result.branches
    if not (merged.quiz or merged.cards or merged.branches):
        raise ExternalServiceError("Chưa tạo được bài ôn tập từ tài liệu này. Vui lòng thử lại.",
                                   log_message=f"Study {kind} had no valid item", status_code=502)
    return merged
