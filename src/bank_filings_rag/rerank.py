"""Re-rank the top hits of any index with a small cross-encoder.

A cross-encoder reads the question and one passage together and gives a relevance score.
It is slower than the vector search, so it only sees the first `depth` hits. It runs on
CPU. `model` is any object with `predict(pairs)` that returns one score per
(question, passage) pair, which is how the tests avoid downloading a model.
"""

from __future__ import annotations

DEFAULT_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
MAX_LENGTH = 512  # word pieces per (question, passage) pair; longer passages are cut
BLEND_K = 20  # rank-fusion constant when blending reranker rank with inner rank


def load_cross_encoder(name: str = DEFAULT_MODEL, max_length: int = MAX_LENGTH):
    from sentence_transformers import CrossEncoder

    return CrossEncoder(name, max_length=max_length, device="cpu")


class Reranker:
    def __init__(
        self,
        index,
        model,
        depth: int = 20,
        batch_size: int = 8,
        cache=None,
        text_field: str = "text",
        blend: float = 1.0,
    ):
        self.index, self.model, self.depth, self.batch_size = index, model, depth, batch_size
        self.text_field, self.blend = text_field, blend
        self.chunks = index.chunks
        # Scores by (question, chunk id, text_field). Pass one dict to share it.
        self._cache: dict[tuple[str, str, str], float] = {} if cache is None else cache

    def search(self, query: str, k=5) -> list[dict]:
        hits = self.index.search(query, max(self.depth, k))[: self.depth]
        tf = self.text_field
        todo = [h for h in hits if (query, h["chunk_id"], tf) not in self._cache]
        if todo:
            scores = self.model.predict(
                [(query, h.get(tf, h["text"])) for h in todo], batch_size=self.batch_size
            )
            for h, sc in zip(todo, scores, strict=True):
                self._cache[(query, h["chunk_id"], tf)] = float(sc)
        by_score = sorted(hits, key=lambda h: -self._cache[(query, h["chunk_id"], tf)])
        if self.blend < 1.0:
            rr_rank = {h["chunk_id"]: r for r, h in enumerate(by_score, start=1)}
            init_rank = {h["chunk_id"]: r for r, h in enumerate(hits, start=1)}
            ranked = sorted(
                hits,
                key=lambda h: (
                    -(
                        self.blend / (BLEND_K + rr_rank[h["chunk_id"]])
                        + (1.0 - self.blend) / (BLEND_K + init_rank[h["chunk_id"]])
                    )
                ),
            )
        else:
            ranked = by_score
        return [
            dict(
                h,
                score=self._cache[(query, h["chunk_id"], tf)],
                rerank_score=self._cache[(query, h["chunk_id"], tf)],
            )
            for h in ranked[:k]
        ]
