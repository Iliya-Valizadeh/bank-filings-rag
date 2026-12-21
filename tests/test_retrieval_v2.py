"""eval/retrieval_v2.py on toy pages with a fake encoder and a fake cross-encoder."""

import json

import numpy as np
import pytest

from eval import retrieval_v2 as rv

TEXTS = {
    4: "Royal Bank of Canada has 98,000 employees in 29 countries and a clear purpose",
    21: "Capital strength: CET1 ratio of 13.2% and return on equity of 14.4% this year",
    23: "Selected financial highlights: net income 16,240 and total assets 2,171,582",
    30: "Risk management overview with top and emerging risks and limits",
}


def entry(i, q, page, split, **kw):
    return {
        "id": i,
        "source": "rbc",
        "question": q,
        "page": page,
        "also_on_pages": [],
        "split": split,
        "auto_verified": True,
        **kw,
    }


ENTRIES = [
    entry("a", "What is the CET1 ratio?", 21, "dev"),
    entry("b", "How many employees work there?", 4, "dev"),
    entry("c", "What was net income?", 23, "test"),
    entry("d", "What are total assets?", 23, "test"),
    entry("e", "Where are top and emerging risks?", 30, "test"),
]


class FakeCross:
    def predict(self, pairs, batch_size=8):
        return [len(set(q.lower().split()) & set(t.lower().split())) for q, t in pairs]


@pytest.fixture
def rig(monkeypatch, tmp_path, encoder):
    class FakeBuilder(rv.Builder):
        def __init__(self):
            self.sources = {"rbc": {}}
            self.pages = {"rbc": rv.to_pages(TEXTS)}
            self.encoders = {"minilm": encoder, "bge-small": encoder}
            self.built, self.cross, self.rerank_cache = {}, {}, {}

        def cross_encoder(self, name):
            return FakeCross()

    monkeypatch.setattr(rv, "Builder", FakeBuilder)
    monkeypatch.setattr(rv.verified, "load", lambda: ENTRIES)
    monkeypatch.setattr(rv, "FROZEN", tmp_path / "frozen.json")
    monkeypatch.setattr(rv, "REPORTS", tmp_path)
    monkeypatch.setattr(rv, "CHUNKS", ("whole_page", "fixed_w6_o0"))
    monkeypatch.setattr(rv, "WEIGHTS", (0.35, 0.65))
    monkeypatch.setattr(rv, "N_BOOT", 50)
    return tmp_path


def test_tune_freezes_five_setups_then_test_scores_each_once(rig):
    rv.tune()
    frozen = json.loads(rv.FROZEN.read_text(encoding="utf-8"))
    assert [s["name"] for s in frozen["setups"]] == [
        "baseline",
        "current",
        "dense_and_chunks",
        "hybrid",
        "previous_final",
        "final",
    ]
    assert frozen["dev_ids"] == ["a", "b"]
    rv.test()
    out = json.loads((rig / "retrieval_test_v2.json").read_text(encoding="utf-8"))
    assert out["n_test"] == 3 and "current" not in out["gaps"] and "final" in out["gaps"]
    assert "rbc/final" in out["by_source"]
    md = (rig / "retrieval_test_v2.md").read_text(encoding="utf-8")
    assert "| final |" in md and "By report" in md


def test_better_needs_more_hits_or_a_clear_mrr_gain():
    old = {"hit": 0.8, "mrr": 0.5}
    assert rv.better({"hit": 0.85, "mrr": 0.1}, old)
    assert rv.better({"hit": 0.8, "mrr": 0.52}, old)
    assert not rv.better({"hit": 0.8, "mrr": 0.505}, old)


def test_describe_names_every_part():
    spec = {
        "embed": "bge-small",
        "chunk": "fixed_w100_o0",
        "weight": 0.5,
        "dedupe": True,
        "rerank": {"model": "minilm-l6", "depth": 20, "header": True, "blend": 0.75},
    }
    text = rv.describe(spec)
    assert "bge-small" in text and "hybrid" in text and "one chunk per page" in text
    assert "minilm-l6 on top 20 (page headers, blend 0.75)" in text
    assert "dense" in rv.describe(rv.BASELINE)


def test_cached_encoder_reuses_the_batch_but_not_single_queries(tmp_path, encoder):
    calls = []

    class Counting:
        def encode(self, texts, **kw):
            calls.append(len(texts))
            return encoder.encode(texts, **kw)

    c = rv.CachedEncoder(Counting(), "m", tmp_path)
    a = c.encode(["x y", "y z"])
    b = c.encode(["x y", "y z"])
    assert np.allclose(a, b) and calls == [2]
    c.encode(["x"])
    c.encode(["x"])
    assert calls == [2, 1, 1]


def test_make_chunks_reads_size_and_overlap_from_the_name():
    pages = rv.to_pages(TEXTS)
    chunks = rv.make_chunks("fixed_w6_o0", pages)
    assert chunks and all(len(c["text"].split()) <= 6 for c in chunks)
    assert len(rv.make_chunks("whole_page", pages)) == len(TEXTS)
