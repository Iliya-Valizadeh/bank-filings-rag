from bank_filings_rag import chunking
from bank_filings_rag.rerank import Reranker
from bank_filings_rag.retrieve import build_index


class PrefersWord:
    """A fake cross-encoder: a passage scores by how often it holds the word `word`."""

    def __init__(self, word):
        self.word, self.calls = word, 0

    def predict(self, pairs, batch_size=8):
        self.calls += len(pairs)
        return [p[1].lower().count(self.word) for p in pairs]


def test_reranker_reorders_the_inner_hits_by_the_model_score(pages, encoder):
    inner = build_index("bm25", chunking.whole_page(pages), encoder=encoder)
    hits = Reranker(inner, PrefersWord("employees"), depth=3).search("ratio", k=3)
    assert hits[0]["page"] == 4
    assert len(hits) == 3


def test_reranker_only_scores_the_top_depth_and_caches_repeats(pages, encoder):
    inner = build_index("bm25", chunking.whole_page(pages), encoder=encoder)
    model = PrefersWord("ratio")
    rr = Reranker(inner, model, depth=2)
    rr.search("ratio", k=1)
    first = model.calls
    rr.search("ratio", k=1)
    assert first == 2
    assert model.calls == first


def test_reranker_supports_context_field_and_rank_blend(pages, encoder):
    chunks = chunking.with_page_headers(chunking.fixed_words(pages, size=8, overlap=0), pages)
    inner = build_index("bm25", chunks, encoder=encoder)
    rr = Reranker(inner, PrefersWord("cet1"), depth=4, text_field="context_text", blend=0.75)
    hits = rr.search("ratio", k=3)
    assert len(hits) == 3 and all("rerank_score" in h for h in hits)
