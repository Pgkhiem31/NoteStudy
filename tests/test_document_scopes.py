"""Ticked documents are searched one by one and merged, since the search functions take one doc_id."""

from retrieval.models import SearchFilters
from retrieval.supabase_store import SupabaseStore


class PerDocumentStore(SupabaseStore):
    def __init__(self, settings, rows):
        super().__init__(settings=settings)
        self.rows, self.calls = rows, []

    async def _rpc(self, fn_name, payload):
        self.calls.append((fn_name, payload["filter_doc_id"]))
        found = [row for row in self.rows if payload["filter_doc_id"] in (None, row["doc_id"])]
        if fn_name == "match_chunks_vector":
            return sorted(found, key=lambda row: -row["similarity"])[:payload["match_count"]]
        return found[payload["page_offset"]:payload["page_offset"] + payload["page_limit"]]


def _row(doc_id, index, similarity, content="giới hạn hàm số"):
    return {"chunk_id": f"{doc_id}:c{index}", "doc_id": doc_id, "filename": doc_id + ".pdf", "page_number": 1,
            "chunk_index": index, "content": content, "similarity": similarity,
            "term_freqs": {"giới": 1, "hạn": 1}, "doc_len": 4}


async def test_vector_and_keyword_search_keep_to_the_ticked_documents(test_settings):
    rows = [_row("a", 0, 0.5), _row("a", 1, 0.2), _row("b", 0, 0.9), _row("c", 0, 0.99), _row("c", 1, 0.98)]
    rows[2]["page_end"] = 3
    store = PerDocumentStore(test_settings, rows)
    ticked = SearchFilters(doc_ids=["a", "b"], tags=["note"])

    found = await store.search_vector(query_embedding=[0.1] * 8, filters=ticked, top_k=2)
    assert [chunk.chunk_id for chunk in found] == ["b:c0", "a:c0"]
    assert [chunk.page_end for chunk in found] == [3, None]
    assert store.calls == [("match_chunks_vector", "a"), ("match_chunks_vector", "b")]

    keyword = await store.search_bm25(query_text="giới hạn", filters=ticked, top_k=10)
    assert {chunk.doc_id for chunk in keyword} == {"a", "b"}
    listed = await store.list_filtered_bm25_chunks(filters=ticked, limit=2, offset=1)
    assert [chunk.chunk_id for chunk in listed] == ["a:c1", "b:c0"]
    assert [chunk.page_end for chunk in listed] == [None, 3]
    assert {chunk.doc_id: chunk.page_end for chunk in keyword} == {"a": None, "b": 3}

    store.calls.clear()
    await store.search_vector(query_embedding=[0.1] * 8, filters=SearchFilters(doc_id="c", doc_ids=["a"]), top_k=2)
    assert store.calls == [("match_chunks_vector", "c")]



async def test_one_ticked_document_is_searched_alone(test_settings):
    """R1: doc_ids=[a] must reach the search functions as filter_doc_id=a, not as the whole note."""
    store = PerDocumentStore(test_settings, [_row("a", 0, 0.1), _row("b", 0, 0.9)])
    one = SearchFilters(doc_ids=["a"], tags=["note"])

    found = await store.search_vector(query_embedding=[0.1] * 8, filters=one, top_k=5)
    listed = await store.list_filtered_bm25_chunks(filters=one, limit=10, offset=0)

    assert [chunk.doc_id for chunk in found] == ["a"]
    assert [chunk.doc_id for chunk in listed] == ["a"]
    assert store.calls == [("match_chunks_vector", "a"), ("list_filtered_chunks_bm25", "a")]
async def test_one_question_reads_the_note_once_for_all_its_search_queries(test_settings):
    import asyncio

    import httpx

    from api.account_store import AccountIndex, AccountStore

    rows = [_row("a", index, 0.5) for index in range(150)] + [_row("b", index, 0.5) for index in range(30)]
    calls = []

    class CountingIndex(AccountIndex):
        async def _rpc(self, fn_name, payload):
            calls.append((payload["filter_doc_id"], payload["page_offset"]))
            await asyncio.sleep(0)  # let the other searches start before this read returns
            found = [row for row in rows if payload["filter_doc_id"] in (None, row["doc_id"])]
            return found[payload["page_offset"]:payload["page_offset"] + payload["page_limit"]]

    async with httpx.AsyncClient() as client:
        index = CountingIndex(AccountStore(test_settings, client, "token"), "note")
        filters = SearchFilters(doc_ids=["a", "b"])
        results = await asyncio.gather(*(
            index.search_bm25(query_text=query, filters=filters, top_k=5)
            for query in ["giới hạn", "giới hạn hàm số", "các giới hạn"]
        ))

    assert all(results)
    # a: two pages of 100, b: one page; the same for three queries instead of three times over
    assert sorted(calls) == [("a", 0), ("a", 100), ("b", 0)]
