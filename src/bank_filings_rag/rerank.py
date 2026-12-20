"""Re-rank the top hits of any index with a small cross-encoder.

A cross-encoder reads the question and one passage together and gives a relevance score.
It is slower than the vector search, so it only sees the first `depth` hits. It runs on
CPU. `model` is any object with `predict(pairs)` that returns one score per
(question, passage) pair, which is how the tests avoid downloading a model.
"""

from __future__ import annotations

DEFAULT_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
MAX_LENGTH = 512  # word pieces per (question, passage) pair; longer passages are cut


def load_cross_encoder(name: str = DEFAULT_MODEL):
    from sentence_transformers import CrossEncoder

    return CrossEncoder(name, max_length=MAX_LENGTH, device="cpu")


class Reranker:
    def __init__(self, index, model, depth: int = 20, batch_size: int = 8, cache=None):
        self.index, self.model, self.depth, self.batch_size = index, model, depth, batch_size
        self.chunks = index.chunks
        # Scores by (question, chunk id). Pass one dict to several rerankers to share it.
        self._cache: dict[tuple[str, str], float] = {} if cache is None else cache

    def search(self, query: str, k=5) -> list[dict]:
        hits = self.index.search(query, max(self.depth, k))[: self.depth]
        todo = [h for h in hits if (query, h["chunk_id"]) not in self._cache]
        if todo:
            scores = self.model.predict(
                [(query, h["text"]) for h in todo], batch_size=self.batch_size
            )
            for h, sc in zip(todo, scores, strict=True):
                self._cache[(query, h["chunk_id"])] = float(sc)
        ranked = sorted(hits, key=lambda h: -self._cache[(query, h["chunk_id"])])
        return [dict(h, score=self._cache[(query, h["chunk_id"])]) for h in ranked[:k]]
