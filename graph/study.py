"""Quiz, flashcards and mind map made from the chosen files, each item tied to the excerpt it came from."""

from __future__ import annotations

import asyncio
import random
import re
from collections.abc import Sequence
from difflib import SequenceMatcher
from xml.sax.saxutils import escape
from typing import Literal, NamedTuple

from pydantic import BaseModel, Field, OnErrorOmit

from config.errors import ExternalServiceError
from graph.builder import _format_pdf_context_xml, _share_overview_batches, _spread
from graph.glossary import vietnamese_names
from prompts.loader import load_prompt
from retrieval.interfaces import BM25CorpusReader, StructuredChatProvider
from retrieval.models import SMALL_MODEL_OVERVIEW, OverviewBudget, PersistedBM25Chunk, SearchFilters

StudyKind = Literal["quiz", "flashcards", "mindmap"]
# Items asked for when the request names no count, and the most a request may ask for.
DEFAULT_COUNT: dict[str, int] = {"quiz": 5, "flashcards": 10, "mindmap": 6}
MAX_COUNT: dict[str, int] = {"quiz": 10, "flashcards": 20, "mindmap": 8}
_READ_LIMIT = 400  # chunks read per file; the excerpts are then spread over the whole file
_SECTIONS = 4  # a quiz reads each file in up to this many consecutive parts to find its concepts
_SUPPORT = 3  # chunks shown with a concept when its question is written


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


class ConceptDraft(BaseModel):
    name: str
    definition: str
    chunk_id: str


class ConceptsPayload(BaseModel):
    concepts: list[ConceptDraft]


class Concept(NamedTuple):
    name: str
    definition: str
    chunk: PersistedBM25Chunk


class CardsPayload(BaseModel):
    items: list[OnErrorOmit[CardDraft]]


class MindmapPayload(BaseModel):
    title: str = ""
    branches: list[BranchDraft]


class StudySource(BaseModel):
    filename: str
    page_number: int
    page_end: int | None = None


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
    requested_count: int | None = None
    title: str = ""
    excerpts: int  # how many excerpts the model read, spread over the chosen files
    quiz: list[QuizQuestion] = Field(default_factory=list)
    cards: list[Flashcard] = Field(default_factory=list)
    branches: list[MindmapBranch] = Field(default_factory=list)


_CHUNK_MENTION = re.compile(r"\b(?:(?:theo|trong|từ|ở) )?C\d{1,3}\b[,:]? ?", re.IGNORECASE)


def _clean(text: str) -> str:
    """One line of text, without the ids the model may copy from the excerpts ("Theo C2, ...")."""
    return " ".join(_CHUNK_MENTION.sub("", text).split())


def _evidence(excerpts: Sequence[PersistedBM25Chunk], budget: OverviewBudget) -> dict[str, PersistedBM25Chunk]:
    # One call has to fit the model's window, so a long excerpt is cut to its share of the character budget.
    room = budget.chars // len(excerpts)
    return {f"C{index}": chunk.model_copy(update={"content": vietnamese_names(chunk.content)[:room]})
            for index, chunk in enumerate(excerpts, start=1)}


# Said again after the excerpts: a small model follows the language of the text it just read.
_IN_VIETNAMESE = "\n\nWrite every field in Vietnamese, even when the excerpts are in English."


def _source(evidence: dict[str, PersistedBM25Chunk], chunk_id: str) -> StudySource | None:
    chunk = evidence.get(chunk_id.strip())
    return StudySource(filename=chunk.filename, page_number=chunk.page_number, page_end=chunk.page_end) if chunk else None


_CARD_SYNTAX = re.compile(r"[^\w\s.,:;!?]|_|(?<=\d)!")


def _card_text(value: str) -> str:
    """Comparison key only. Keep mathematical operators, C# and C++ distinct."""
    value = " ".join(value.split())
    # LaTeX commands and code identifiers can be case-sensitive.
    if re.search(r"[\\$=(){}\x60_]|(?<=\d)!", value):
        return value.strip(" .?…")
    return re.sub(r"[,;:!?]+(?=\s|$)", "", value.casefold()).strip(" .?!,;:…")


def _valid_cards(drafts: Sequence[CardDraft], evidence: dict[str, PersistedBM25Chunk], count: int) -> list[Flashcard]:
    cards = []
    seen = set()
    for draft in drafts:
        source = _source(evidence, draft.chunk_id)
        if not source or max(len(draft.front), len(draft.back)) > 2000:
            continue
        # Strip citation prefixes without rewriting identifiers like C1 in formulas or code indentation.
        front, back = (re.sub(r"^(?:theo|trong|từ|ở) C\d{1,3}\b[,:]?\s*", "", text.strip(), flags=re.I)
                       for text in (draft.front, draft.back))
        a, b = _card_text(front), _card_text(back)
        if not a or not b or a in seen or a == b or any(_CHUNK_MENTION.fullmatch(s) for s in (front, back)):
            continue
        # One operator or digit can change the answer completely. Fuzzy matching is for prose only.
        if (not _CARD_SYNTAX.search(a + b) and re.findall(r"\d+", a) == re.findall(r"\d+", b)
                and SequenceMatcher(None, a, b).ratio() >= 0.9):
            continue
        seen.add(a)
        cards.append(Flashcard(front=front, back=back, source=source))
        if len(cards) == count:
            break
    return cards


async def _generate(
    *,
    kind: StudyKind,
    count: int,
    chat_provider: StructuredChatProvider,
    budget: OverviewBudget,
    excerpts: Sequence[PersistedBM25Chunk],
    concepts: Sequence[Concept] = (),
) -> StudyResult:
    """Flashcards or mind map: one model call over the given excerpts; items whose source is not one of them are dropped.

    With concepts, excerpts[i] is the chunk of concepts[i] (spread excerpts of files without concepts follow) and the
    model is told to build the deck or map around them."""
    evidence = _evidence(excerpts, budget)
    # Concepts were read from the documents by a model, so they are data like the excerpts.
    plan = "".join(f"C{index}: {escape(c.name)} - {escape(c.definition)}\n" for index, c in enumerate(concepts, start=1))
    schema = {"flashcards": CardsPayload, "mindmap": MindmapPayload}[kind]
    payload = await chat_provider.complete_structured(
        system_prompt=load_prompt(f"study_{kind}").replace("{{count}}", str(count)),
        user_prompt=(f"<concepts>\n{plan}</concepts>\n" if plan else "") + _format_pdf_context_xml(evidence) + _IN_VIETNAMESE,
        schema=schema,
    )
    result = StudyResult(kind=kind, excerpts=len(excerpts))
    if isinstance(payload, CardsPayload):
        result.cards = _valid_cards(payload.items, evidence, count)
    else:
        result.title = _clean(payload.title)
        result.branches = [MindmapBranch(label=_clean(draft.label), points=[p for p in map(_clean, draft.points) if p],
                                         source=origin)
                           for draft in payload.branches[:count] if (origin := _source(evidence, draft.chunk_id))
                           and _clean(draft.label) and any(map(_clean, draft.points))]
    return result


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w{3,}", text.casefold()))


def _pick_concepts(found: Sequence[Concept], count: int) -> list[Concept]:
    """Same concept named in several parts counts once and ranks higher; the pick keeps the order of the material."""
    groups: dict[str, list[Concept]] = {}
    for concept in found:
        groups.setdefault(" ".join(sorted(_words(concept.name))) or concept.name.casefold(), []).append(concept)
    ranked = sorted(groups.values(), key=lambda group: -len(group))[:count]  # stable: ties keep material order
    chosen = [group[0] for group in ranked]
    return sorted(chosen, key=lambda c: (c.chunk.page_number, c.chunk.chunk_index))


def _support(concept: Concept, rows: Sequence[PersistedBM25Chunk]) -> list[PersistedBM25Chunk]:
    """The chunk the concept came from plus the chunks of the file that share the most words with it."""
    words = _words(f"{concept.name} {concept.definition}")
    others = [(len(words & _words(row.content)), row) for row in rows if row.chunk_id != concept.chunk.chunk_id]
    best = [row for score, row in sorted(others, key=lambda pair: -pair[0])[:_SUPPORT - 1] if score]
    return sorted([concept.chunk, *best], key=lambda c: (c.page_number, c.chunk_index))


async def _find_concepts(
    *, rows: Sequence[PersistedBM25Chunk], count: int, chat_provider: StructuredChatProvider,
    budget: OverviewBudget, gate: asyncio.Semaphore, avoid: Sequence[str] = (),
) -> tuple[list[Concept], int]:
    """Read the file part by part and name what a student must understand; returns the concepts and the chunks read."""
    parts = max(1, min(_SECTIONS, budget.batches, len(rows) // budget.chunks))
    size = -(-len(rows) // parts)
    sections = [_spread(rows[start:start + size], budget.chunks) for start in range(0, len(rows), size)]
    per_part = min(6, max(3, -(-count * 2 // len(sections))))
    # What an earlier deck of this note already asked, so "make again" brings new material.
    covered = "".join(f"<already_covered>{escape(item)}</already_covered>\n" for item in avoid)

    async def read(excerpts: Sequence[PersistedBM25Chunk]) -> list[Concept]:
        evidence = _evidence(excerpts, budget)
        async with gate:
            payload = await chat_provider.complete_structured(
                system_prompt=load_prompt("study_concepts").replace("{{count}}", str(per_part)),
                user_prompt=covered + _format_pdf_context_xml(evidence) + _IN_VIETNAMESE, schema=ConceptsPayload)
        whole = {label: next(c for c in excerpts if c.chunk_id == cut.chunk_id) for label, cut in evidence.items()}
        return [Concept(_clean(draft.name), _clean(draft.definition), whole[draft.chunk_id.strip()])
                for draft in payload.concepts[:per_part]
                if draft.chunk_id.strip() in whole and _clean(draft.name) and _clean(draft.definition)]

    outcomes = await asyncio.gather(*(read(section) for section in sections), return_exceptions=True)
    for outcome in outcomes:
        if not isinstance(outcome, (list, ExternalServiceError)):
            raise outcome  # a bug, not a model failure
    found = [concept for outcome in outcomes if isinstance(outcome, list) for concept in outcome]
    if not found:
        errors = [outcome for outcome in outcomes if isinstance(outcome, ExternalServiceError)]
        if errors:
            raise errors[0]
    return _pick_concepts(found, count), sum(len(section) for section in sections)


async def _guided(
    *, kind: StudyKind, files: Sequence[Sequence[PersistedBM25Chunk]], count: int, chat_provider: StructuredChatProvider,
    budget: OverviewBudget, gate: asyncio.Semaphore, avoid: Sequence[str] = (),
) -> StudyResult:
    """Flashcards or mind map built around the concepts of the files; without any concept it reads spread excerpts."""
    per_file = count if kind == "flashcards" else max(2, -(-count * 2 // len(files)))
    found = await asyncio.gather(*(_find_concepts(rows=rows, count=per_file, chat_provider=chat_provider, budget=budget,
                                                  gate=gate, avoid=avoid) for rows in files), return_exceptions=True)
    for outcome in found:
        if not isinstance(outcome, (tuple, ExternalServiceError)):
            raise outcome  # a bug, not a model failure
    # A file whose concepts could not be read still gets spread excerpts, after the concepts' own chunks.
    per_document = [outcome[0] if isinstance(outcome, tuple) else [] for outcome in found]
    shares = _share_overview_batches([len(group) or len(rows) for rows, group in zip(files, per_document)], budget.chunks)
    concepts = [concept for group, share in zip(per_document, shares) for concept in group[:share]]
    excerpts = [concept.chunk for concept in concepts]
    excerpts.extend(chunk for rows, group, share in zip(files, per_document, shares) if not group
                    for chunk in _spread(rows, share))
    async with gate:
        return await _generate(kind=kind, count=count, chat_provider=chat_provider, budget=budget,
                               excerpts=excerpts, concepts=concepts)


async def _quiz(
    *, rows: Sequence[PersistedBM25Chunk], count: int, chat_provider: StructuredChatProvider,
    budget: OverviewBudget, gate: asyncio.Semaphore, rng: random.Random, avoid: Sequence[str] = (),
) -> StudyResult:
    """Name the concepts of one file first, then write one question for each from the chunks that explain it."""
    concepts, read = await _find_concepts(rows=rows, count=count, chat_provider=chat_provider, budget=budget,
                                            gate=gate, avoid=avoid)
    result = StudyResult(kind="quiz", excerpts=read)

    async def ask(concept: Concept) -> list[QuizQuestion]:
        evidence = _evidence(_support(concept, rows), budget)
        related = "; ".join(escape(other.name) for other in concepts if other is not concept)
        async with gate:
            payload = await chat_provider.complete_structured(
                system_prompt=load_prompt("study_quiz").replace("{{count}}", "1"),
                user_prompt=(f"<concept>{escape(concept.name)}: {escape(concept.definition)}</concept>\n"
                             f"<other_concepts>{related}</other_concepts>\n" + _format_pdf_context_xml(evidence) + _IN_VIETNAMESE),
                schema=QuizPayload)
        questions = []
        for draft in payload.items[:1]:
            options = [_clean(option) for option in draft.options]
            origin = _source(evidence, draft.chunk_id)
            if not origin or not all(options) or len({option.casefold() for option in options}) < 4:
                continue
            order = list(range(4))
            rng.shuffle(order)  # models tend to put the right answer in the same place
            questions.append(QuizQuestion(
                question=_clean(draft.question), options=[options[index] for index in order],
                answer=order.index(draft.answer), explanation=_clean(draft.explanation), source=origin))
        return questions

    outcomes = await asyncio.gather(*(ask(concept) for concept in concepts), return_exceptions=True)
    for outcome in outcomes:
        if not isinstance(outcome, (list, ExternalServiceError)):
            raise outcome  # a bug, not a model failure
        if isinstance(outcome, list):
            result.quiz += outcome
    errors = [outcome for outcome in outcomes if isinstance(outcome, ExternalServiceError)]
    if errors and not result.quiz:
        raise errors[0]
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
    avoid: Sequence[str] = (),
) -> StudyResult:
    """avoid: questions, card fronts or topics of earlier items; a quiz or a deck steers away from them."""
    avoid = [] if kind == "mindmap" else list(avoid)[:30]  # one map must show the whole material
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
    gate = asyncio.Semaphore(budget.parallel)
    if kind == "quiz":
        # One quiz per file with its share of the questions, so a file cannot be left out.
        shares = [count // len(files) + (index < count % len(files)) for index in range(len(files))]
        jobs = [_quiz(rows=rows, count=share, chat_provider=chat_provider, budget=budget, gate=gate, rng=rng, avoid=avoid)
                for rows, share in zip(files, shares) if share]
    else:
        # One map shows the whole material, so all files go to one call; a deck is shared out file by file.
        shares = [count // len(files) + (index < count % len(files)) for index in range(len(files))]
        groups = [(files, count)] if kind == "mindmap" else [([rows], share) for rows, share in zip(files, shares) if share]
        jobs = [_guided(kind=kind, files=group, count=share, chat_provider=chat_provider, budget=budget, gate=gate, avoid=avoid)
                for group, share in groups]
    outcomes = await asyncio.gather(*jobs, return_exceptions=True)
    results = [outcome for outcome in outcomes if isinstance(outcome, StudyResult)]
    errors = [outcome for outcome in outcomes if isinstance(outcome, ExternalServiceError)]
    if not results and errors:
        raise errors[0]
    for outcome in outcomes:
        if not isinstance(outcome, (StudyResult, ExternalServiceError)):
            raise outcome  # a bug, not a model failure
    merged = StudyResult(kind=kind, title=results[0].title if results else "", excerpts=sum(r.excerpts for r in results))
    seen_fronts = set()
    for result in results:
        merged.quiz += result.quiz
        for card in result.cards:
            key = _card_text(card.front)
            if key not in seen_fronts:
                merged.cards.append(card)
                seen_fronts.add(key)
        merged.branches += result.branches
    if kind != "mindmap":
        merged.requested_count = count  # the page says so when fewer questions or cards came out valid
    if kind == "flashcards":
        if not merged.cards:
            raise ExternalServiceError("Chưa tạo được thẻ có nguồn hợp lệ. Hãy thử tạo lại hoặc chọn tài liệu khác.",
                                       log_message="No valid flashcards", status_code=502)
    if not (merged.quiz or merged.cards or merged.branches):
        raise ExternalServiceError("Chưa tạo được bài ôn tập từ tài liệu này. Vui lòng thử lại.",
                                   log_message=f"Study {kind} had no valid item", status_code=502)
    return merged
