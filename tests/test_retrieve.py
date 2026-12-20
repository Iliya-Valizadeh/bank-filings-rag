import pytest

from bank_filings_rag import chunking
from bank_filings_rag.retrieve import RETRIEVERS, build_index, tokenize


def test_tokenize_keeps_figures_and_acronyms_whole():
    assert tokenize("CET1 ratio of 13.2%, net income $16,240") == [
        "cet1",
        "ratio",
        "of",
        "13.2",
        "net",
        "income",
        "16,240",
    ]


@pytest.mark.parametrize("kind", RETRIEVERS)
@pytest.mark.parametrize("k", [1, 2, 3])
def test_search_returns_k_items_with_pages(pages, encoder, kind, k):
    index = build_index(kind, chunking.whole_page(pages), encoder=encoder)
    hits = index.search("CET1 ratio", k=k)
    assert len(hits) == k
    assert all("page" in h and "score" in h for h in hits)


@pytest.mark.parametrize("kind", RETRIEVERS)
def test_k_larger_than_index_returns_everything_once(pages, encoder, kind):
    index = build_index(kind, chunking.whole_page(pages), encoder=encoder)
    hits = index.search("net income", k=50)
    assert len(hits) == len(pages)
    assert len({h["chunk_id"] for h in hits}) == len(pages)


@pytest.mark.parametrize("kind", RETRIEVERS)
def test_exact_term_question_finds_its_page(pages, encoder, kind):
    index = build_index(kind, chunking.whole_page(pages), encoder=encoder)
    assert index.search("What was the CET1 ratio?", k=1)[0]["page"] == 21


def test_hybrid_weight_one_matches_dense_and_zero_matches_keyword(pages, encoder):
    chunks = chunking.whole_page(pages)
    dense = build_index("dense", chunks, encoder=encoder)
    bm25 = build_index("bm25", chunks, encoder=encoder)
    from bank_filings_rag.retrieve import HybridIndex

    q = "Return on equity"
    all_dense = HybridIndex.from_built(dense, bm25, dense_weight=1.0).search(q, k=3)
    all_keyword = HybridIndex.from_built(dense, bm25, dense_weight=0.0).search(q, k=3)
    assert [h["chunk_id"] for h in all_dense] == [h["chunk_id"] for h in dense.search(q, 3)]
    assert [h["chunk_id"] for h in all_keyword][0] == bm25.search(q, 3)[0]["chunk_id"]


def test_page_dedup_returns_distinct_pages(pages, encoder):
    from bank_filings_rag.retrieve import PageDedup

    chunks = chunking.fixed_words(pages, size=3, overlap=1)
    index = PageDedup(build_index("bm25", chunks, encoder=encoder), pool=30)
    got = [h["page"] for h in index.search("ratio", k=3)]
    assert len(got) == len(set(got))
