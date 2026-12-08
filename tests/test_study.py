"""Quiz, flashcards and mind map: excerpts come from every chosen file, items keep only real sources."""

import random
from xml.etree import ElementTree

import pytest

from config.errors import ExternalServiceError
from graph.study import (
    BranchDraft, CardDraft, CardsPayload, MindmapPayload, QuizDraft, QuizPayload, make_study,
)
from retrieval.models import OverviewBudget, PersistedBM25Chunk, SearchFilters


class Corpus:
    """Two files, 40 chunks each, one page per chunk; records which scopes were read."""

    def __init__(self):
        self.reads = []

    async def list_filtered_bm25_chunks(self, *, filters, limit, offset):
        self.reads.append(filters.doc_id)
        return [PersistedBM25Chunk(chunk_id=f"{filters.doc_id}-{i}", doc_id=filters.doc_id, filename=f"{filters.doc_id}.pdf",
                                   page_number=i + 1, chunk_index=0, content=f"Nội dung {filters.doc_id} số {i + 1}.",
                                   term_freqs={"x": 1}, doc_len=1) for i in range(40)][offset:offset + limit]


class Chat:
    overview_budget = OverviewBudget(batches=1, chunks=8, chars=2_000, parallel=1)

    def __init__(self, payload):
        self.payload = payload
        self.prompts = []

    async def complete_structured(self, *, system_prompt, user_prompt, schema):
        assert schema is type(self.payload)
        self.prompts.append((system_prompt, user_prompt))
        return self.payload


async def run(kind, payload, count=None):
    chat, corpus = Chat(payload), Corpus()
    result = await make_study(kind=kind, count=count, chat_provider=chat, corpus_reader=corpus, filters=SearchFilters(),
                              doc_ids=["a", "b"], rng=random.Random(1))
    return result, chat, corpus


async def test_quiz_and_cards_ask_once_per_file_over_its_whole_length_and_share_the_count():
    _, chat, corpus = await run("flashcards", CardsPayload(items=[CardDraft(front="Hỏi", back="Đáp", chunk_id="C1")]))
    assert corpus.reads == ["a", "b"]
    assert len(chat.prompts) == 2
    for (system, user), name in zip(chat.prompts, ["a.pdf", "b.pdf"]):
        chunks = ElementTree.fromstring(f"<r>{user}</r>").findall(".//chunk")
        assert len(chunks) == 8 and {chunk.attrib["file"] for chunk in chunks} == {name}  # a call never mixes files
        pages = [int(chunk.attrib["page"]) for chunk in chunks]
        assert pages == sorted(pages) and pages[0] < 8 and pages[-1] > 33  # from the start to the end of the file
        assert "exactly 5 cards" in system  # the default 10 is shared by the two files


async def test_quiz_keeps_the_right_answer_after_shuffling_and_drops_bad_items():
    good = QuizDraft(question="  Thủ đô? Theo C2, hỏi\n", options=["Hà Nội", "Huế", "Đà Lạt", "Cần Thơ"], answer=0,
                     explanation="Theo C2, đoạn trích nói vậy.", chunk_id="C2")
    payload = QuizPayload(items=[
        good,
        good.model_copy(update={"chunk_id": "C99"}),  # no such excerpt
        good.model_copy(update={"options": ["A", "a", "B", "C"]}),  # two options are the same
        good.model_copy(update={"options": ["A", "B", " ", "C"]}),  # an empty option
    ])
    result, _, _ = await run("quiz", payload)
    assert len(result.quiz) == 2  # the one good question of each file
    for question, name in zip(result.quiz, ["a.pdf", "b.pdf"]):
        assert question.question == "Thủ đô? hỏi" and question.explanation == "đoạn trích nói vậy."  # no "C2" left
        assert sorted(question.options) == sorted(good.options)
        assert question.options[question.answer] == "Hà Nội"
        assert (question.source.filename, question.source.page_number) == (name, 8)  # C2 = 2nd of 8 spread excerpts


async def test_quiz_never_returns_more_than_asked_and_mindmap_has_branches_with_sources():
    draft = QuizDraft(question="Q?", options=["1", "2", "3", "4"], answer=2, explanation="E", chunk_id="C1")
    result, chat, _ = await run("quiz", QuizPayload(items=[draft] * 6), count=3)
    assert len(result.quiz) == 3
    assert ["exactly 2 questions" in system for system, _ in chat.prompts] == [True, False]  # 3 over two files: 2 + 1
    assert "exactly 1 questions" in chat.prompts[1][0]
    result, _, _ = await run("mindmap", MindmapPayload(title=" Môn  học ", branches=[
        BranchDraft(label="Mục tiêu", points=["Hiểu", " "], chunk_id="C5"),
        BranchDraft(label="Không nguồn", points=["x"], chunk_id="C0"),
    ]))
    assert result.title == "Môn học"
    assert [(b.label, b.points, b.source.filename) for b in result.branches] == [("Mục tiêu", ["Hiểu"], "b.pdf")]


async def test_an_answer_without_a_usable_item_is_an_error_not_an_empty_deck():
    with pytest.raises(ExternalServiceError) as error:
        await run("flashcards", CardsPayload(items=[CardDraft(front="Hỏi", back="Đáp", chunk_id="C99")]))
    assert error.value.status_code == 502


async def test_a_note_without_text_is_reported():
    class Empty:
        async def list_filtered_bm25_chunks(self, **_):
            return []

    with pytest.raises(ExternalServiceError) as error:
        await make_study(kind="quiz", count=None, chat_provider=Chat(QuizPayload(items=[])), corpus_reader=Empty(),
                         filters=SearchFilters(), doc_ids=["a"])
    assert error.value.status_code == 422


async def test_a_file_that_fails_does_not_take_the_other_files_deck_with_it():
    class FlakyChat(Chat):
        async def complete_structured(self, **kwargs):
            if not self.prompts:
                self.prompts.append(kwargs)
                raise ExternalServiceError("timeout")
            return await super().complete_structured(**kwargs)

    chat = FlakyChat(CardsPayload(items=[CardDraft(front="Hỏi", back="Đáp", chunk_id="C1")]))
    result = await make_study(kind="flashcards", count=None, chat_provider=chat, corpus_reader=Corpus(),
                              filters=SearchFilters(), doc_ids=["a", "b"])
    assert [card.source.filename for card in result.cards] == ["b.pdf"]
