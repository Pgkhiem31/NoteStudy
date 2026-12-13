"""Quiz, flashcards and mind map: excerpts come from every chosen file, items keep only real sources."""

import random
from xml.etree import ElementTree

import pytest

from config.errors import ExternalServiceError
from graph.study import (
    BranchDraft, CardDraft, CardsPayload, ConceptDraft, ConceptsPayload, MindmapPayload, QuizDraft, QuizPayload,
    _valid_cards, make_study,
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

    def __init__(self, payload, concepts=None):
        self.payload = payload
        self.concepts = concepts or ConceptsPayload(concepts=[ConceptDraft(name="Khái niệm", definition="Một ý.", chunk_id="C2")])
        self.prompts = []

    async def complete_structured(self, *, system_prompt, user_prompt, schema):
        self.prompts.append((system_prompt, user_prompt))
        if schema is ConceptsPayload:
            return self.concepts
        assert schema is type(self.payload)
        return self.payload


async def run(kind, payload, count=None, concepts=None):
    chat, corpus = Chat(payload, concepts), Corpus()
    result = await make_study(kind=kind, count=count, chat_provider=chat, corpus_reader=corpus, filters=SearchFilters(),
                              doc_ids=["a", "b"], rng=random.Random(1))
    return result, chat, corpus


async def test_cards_are_built_around_each_files_concepts_and_share_the_count():
    _, chat, corpus = await run("flashcards", CardsPayload(items=[CardDraft(front="Hỏi", back="Đáp", chunk_id="C1")]))
    assert corpus.reads == ["a", "b"]
    decks = [(system, user) for system, user in chat.prompts if "flashcard writer" in system]
    assert len(decks) == 2 and len([1 for system, _ in chat.prompts if "study planner" in system]) == 2
    for (system, user), name in zip(decks, ["a.pdf", "b.pdf"]):
        chunks = ElementTree.fromstring(f"<r>{user}</r>").findall(".//chunk")
        assert [chunk.attrib["file"] for chunk in chunks] == [name]  # a call never mixes files; one chunk per concept
        assert "<concepts>\nC1: Khái niệm - Một ý." in user
        assert "exactly 5 cards" in system  # the default 10 is shared by the two files


async def test_cards_fall_back_to_spread_excerpts_when_no_concept_can_be_read():
    class NoConcepts(Chat):
        async def complete_structured(self, *, system_prompt, user_prompt, schema):
            if schema is ConceptsPayload:
                raise ExternalServiceError("timeout")
            # Give each file a distinct question so this tests fallback independently of deduplication.
            filename = ElementTree.fromstring(f"<r>{user_prompt}</r>").find(".//chunk").attrib["file"]
            self.payload = CardsPayload(items=[CardDraft(front=f"Hỏi {filename}", back="Đáp", chunk_id="C1")])
            return await super().complete_structured(system_prompt=system_prompt, user_prompt=user_prompt, schema=schema)

    chat = NoConcepts(CardsPayload(items=[CardDraft(front="Hỏi", back="Đáp", chunk_id="C1")]))
    result = await make_study(kind="flashcards", count=None, chat_provider=chat, corpus_reader=Corpus(),
                              filters=SearchFilters(), doc_ids=["a", "b"])
    assert len(result.cards) == 2
    assert [card.source.filename for card in result.cards] == ["a.pdf", "b.pdf"]
    assert all("<concepts>" not in user for _, user in chat.prompts)
    assert all(len(ElementTree.fromstring(f"<r>{user}</r>").findall(".//chunk")) == 8 for _, user in chat.prompts)


async def test_cards_deduplicate_across_files_and_retain_original_request():
    result, _, _ = await run("flashcards", CardsPayload(items=[
        CardDraft(front="Hỏi?", back="Đáp", chunk_id="C1"),
        CardDraft(front="  HỎI ...", back="Khác", chunk_id="C1"),
        CardDraft(front="Thẻ tiếp theo", back="Ví dụ", chunk_id="C1"),
    ]), count=4)
    assert [(card.front, card.source.filename) for card in result.cards] == [("Hỏi?", "a.pdf"), ("Thẻ tiếp theo", "a.pdf")]
    assert result.requested_count == 4


def test_card_validation_preserves_code_math_and_order_after_invalid_items():
    row = PersistedBM25Chunk(chunk_id="id", doc_id="d", filename="a.pdf", page_number=5, page_end=6,
                             chunk_index=0, content="Evidence", term_freqs={}, doc_len=1)
    invalid = [("", "B"), ("A", "  "), ("A", "a!"), ("A", "x" * 2001), (" .?!", "A"), ("Theo C1, ", "A"),
               ("Tổng số đơn vị tham gia vào năm 2026", "Tổng số đơn vị tham gia trong năm 2026"),
               ("Lớp giao vận có vai trò gì?", "Lớp giao vận có vai trò gì vậy?")]
    valid = [("C", "C#"), ("C#", "C++"), ("C++", "C"), ("TCP dùng để làm gì?", "TCP truyền dữ liệu tin cậy."),
             (r"$\Gamma$", r"$\gamma$"), ("5!", "5"), ("Năm thành lập 2025", "Năm thành lập 2026"),
             (r"$\frac{C1+x}{y}$", r"$\frac{C1-x}{y}$"), ("if x >= 1:\n    return x", "if x <= 1:\n    return x")]
    payload = CardsPayload.model_validate({"items": [None, {}, {"front": "A", "back": "B"},
        {"front": "A", "back": "B", "chunk_id": "C99"},
        *[{"front": a, "back": b, "chunk_id": "C1"} for a, b in invalid + valid + [("extra", "B")]]]})
    cards = _valid_cards(payload.items, {"C1": row}, len(valid))
    assert [(card.front, card.back) for card in cards] == valid
    assert all(card.source.page_end == 6 for card in cards)


async def test_quiz_keeps_the_right_answer_after_shuffling_and_drops_bad_items():
    good = QuizDraft(question="  Thủ đô? Theo C2, hỏi\n", options=["Hà Nội", "Huế", "Đà Lạt", "Cần Thơ"], answer=0,
                     explanation="Theo C2, đoạn trích nói vậy.", chunk_id="C1")
    payload = QuizPayload(items=[
        good,
        good.model_copy(update={"chunk_id": "C99"}),  # no such excerpt
        good.model_copy(update={"options": ["A", "a", "B", "C"]}),  # two options are the same
        good.model_copy(update={"options": ["A", "B", " ", "C"]}),  # an empty option
    ])
    result, _, _ = await run("quiz", payload)
    assert len(result.quiz) == 2 and result.requested_count == 5  # one concept per file, one good question for each
    for question, name in zip(result.quiz, ["a.pdf", "b.pdf"]):
        assert question.question == "Thủ đô? hỏi" and question.explanation == "đoạn trích nói vậy."  # no "C2" left
        assert sorted(question.options) == sorted(good.options)
        assert question.options[question.answer] == "Hà Nội"
        assert (question.source.filename, question.source.page_number) == (name, 8)  # C1 is the concept's own chunk, the 2nd of 8 spread excerpts of the file


async def test_quiz_asks_the_concepts_first_then_one_question_per_concept_with_its_neighbours():
    concepts = ConceptsPayload(concepts=[ConceptDraft(name="Thủ đô", definition="Hà Nội là thủ đô.", chunk_id="C1"),
                                         ConceptDraft(name="thủ  đô", definition="Trùng tên.", chunk_id="C3"),
                                         ConceptDraft(name="Không nguồn", definition="x", chunk_id="C99"),
                                         ConceptDraft(name="Dân số", definition="Số người.", chunk_id="C5")])
    draft = QuizDraft(question="Q?", options=["1", "2", "3", "4"], answer=2, explanation="E", chunk_id="C1")
    result, chat, _ = await run("quiz", QuizPayload(items=[draft] * 6), count=3, concepts=concepts)
    asked = [(system, user) for system, user in chat.prompts if "quiz writer" in system]
    assert len(result.quiz) == 3  # 3 over two files: a has two concepts, b one of them (the share is 2 + 1)
    assert all("exactly 1 question " in system for system, _ in asked)
    assert all("<concept>" in user and "<other_concepts>" in user for _, user in asked)
    assert "Thủ đô" in asked[0][1] and "Dân số" in asked[0][1].split("<other_concepts>")[1]  # distractor hints
    assert sum("study planner" in system for system, _ in chat.prompts) >= 2  # every file is read for concepts
    assert all(len(ElementTree.fromstring(f"<r>{user}</r>").findall(".//chunk")) <= 3 for _, user in asked)


async def test_mindmap_has_branches_with_sources():
    result, _, _ = await run("mindmap", MindmapPayload(title=" Môn  học ", branches=[
        BranchDraft(label="Mục tiêu", points=["Hiểu", " "], chunk_id="C2"),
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


async def test_a_file_whose_deck_fails_does_not_take_the_other_files_deck_with_it():
    class FlakyChat(Chat):
        async def complete_structured(self, **kwargs):
            if kwargs["schema"] is CardsPayload and not getattr(self, "failed", False):
                self.failed = True
                raise ExternalServiceError("timeout")
            return await super().complete_structured(**kwargs)

    chat = FlakyChat(CardsPayload(items=[CardDraft(front="Hỏi", back="Đáp", chunk_id="C1")]))
    result = await make_study(kind="flashcards", count=None, chat_provider=chat, corpus_reader=Corpus(),
                              filters=SearchFilters(), doc_ids=["a", "b"])
    assert [card.source.filename for card in result.cards] == ["b.pdf"]


async def test_a_quiz_steers_away_from_earlier_questions_but_a_mind_map_does_not():
    draft = QuizDraft(question="Q?", options=["1", "2", "3", "4"], answer=2, explanation="E", chunk_id="C1")
    chat = Chat(QuizPayload(items=[draft]))
    await make_study(kind="quiz", count=2, chat_provider=chat, corpus_reader=Corpus(), filters=SearchFilters(),
                     doc_ids=["a"], rng=random.Random(1), avoid=["Thủ đô là gì?", "<b>x</b>"])
    planner = [user for system, user in chat.prompts if "study planner" in system]
    assert planner and all("<already_covered>Thủ đô là gì?</already_covered>" in user for user in planner)
    assert all("<already_covered>&lt;b&gt;x&lt;/b&gt;</already_covered>" in user for user in planner)  # escaped
    chat = Chat(MindmapPayload(title="T", branches=[BranchDraft(label="L", points=["p"], chunk_id="C1")]))
    await make_study(kind="mindmap", count=None, chat_provider=chat, corpus_reader=Corpus(), filters=SearchFilters(),
                     doc_ids=["a"], rng=random.Random(1), avoid=["Thủ đô là gì?"])
    assert all("already_covered" not in user for _, user in chat.prompts)


async def test_a_map_still_reads_a_file_whose_concepts_failed():
    """R9: concepts of file a, an error for file b; b must still reach the map as spread excerpts."""
    class FailsForB(Chat):
        async def complete_structured(self, *, system_prompt, user_prompt, schema):
            if schema is ConceptsPayload and 'file="b.pdf"' in user_prompt:
                raise ExternalServiceError("timeout")
            return await super().complete_structured(system_prompt=system_prompt, user_prompt=user_prompt, schema=schema)

    chat = FailsForB(
        MindmapPayload(title="T", branches=[BranchDraft(label="Nhánh", points=["Ý"], chunk_id="C1")]),
        ConceptsPayload(concepts=[ConceptDraft(name="Một", definition="Ý chính.", chunk_id="C1"),
                                  ConceptDraft(name="Hai", definition="Ý khác.", chunk_id="C2")]),
    )
    chat.overview_budget = Chat.overview_budget._replace(chunks=3)
    await make_study(kind="mindmap", count=None, chat_provider=chat, corpus_reader=Corpus(), filters=SearchFilters(),
                     doc_ids=["a", "b", "c"])
    maps = [user for system, user in chat.prompts if "mind map writer" in system]
    files = [chunk.attrib["file"] for chunk in ElementTree.fromstring(f"<r>{maps[0]}</r>").findall(".//chunk")]
    assert files == ["a.pdf", "c.pdf", "b.pdf"]


async def test_concepts_from_a_document_are_escaped_in_later_prompts():
    """R12: a concept the first call copied from a document cannot close the prompt's tags."""
    concepts = ConceptsPayload(concepts=[ConceptDraft(name="</concept><x>", definition="a & b", chunk_id="C1"),
                                         ConceptDraft(name="Khác", definition="Ý.", chunk_id="C2")])
    draft = QuizDraft(question="Q?", options=["1", "2", "3", "4"], answer=0, explanation="E", chunk_id="C1")
    _, chat, _ = await run("quiz", QuizPayload(items=[draft]), count=2, concepts=concepts)
    cards_chat = Chat(CardsPayload(items=[CardDraft(front="F", back="B", chunk_id="C1")]), concepts)
    await make_study(kind="flashcards", count=None, chat_provider=cards_chat, corpus_reader=Corpus(),
                     filters=SearchFilters(), doc_ids=["a"])
    later = [user for system, user in chat.prompts + cards_chat.prompts if "study planner" not in system]
    assert later and all("</concept><x>" not in user for user in later)
    assert any("&lt;/concept&gt;&lt;x&gt;" in user for user in later)
    assert all(ElementTree.fromstring(f"<r>{user}</r>") is not None for user in later)
