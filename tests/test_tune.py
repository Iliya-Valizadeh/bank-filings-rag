"""eval/tune.py on toy pages, a fake encoder and a fake cross-encoder."""

import json

import pytest

from eval import tune

GOLD = [
    {
        "id": 1,
        "question": "What was the CET1 ratio?",
        "source_pages": [21],
        "answer_any": ["13.2%"],
        "split": "test",
    },
    {
        "id": 2,
        "question": "What were total assets?",
        "source_pages": [23],
        "answer_any": ["2,171,582"],
        "split": "test",
    },
    {
        "id": 3,
        "question": "How many employees?",
        "source_pages": [4],
        "answer_any": ["98,000"],
        "split": "dev",
    },
    {
        "id": 4,
        "question": "What was net income?",
        "source_pages": [23],
        "answer_any": ["16,240"],
        "split": "dev",
    },
]


class FakeCross:
    def predict(self, pairs, batch_size=8):
        return [len(set(q.lower().split()) & set(t.lower().split())) for q, t in pairs]


@pytest.fixture
def rig(monkeypatch, tmp_path, pages, encoder):
    class FakeBuilder(tune.Builder):
        def __init__(self, pgs):
            super().__init__(pgs)
            self.encoder, self.model = encoder, FakeCross()

    monkeypatch.setattr(tune, "Builder", FakeBuilder)
    monkeypatch.setattr(tune.ingest, "load_pages", lambda *a, **k: pages)
    monkeypatch.setattr(
        tune, "load_gold", lambda split="test": [q for q in GOLD if q["split"] == split]
    )
    monkeypatch.setattr(tune, "FROZEN", tmp_path / "frozen.json")
    monkeypatch.setattr(tune, "REPORTS", tmp_path)
    monkeypatch.setattr(tune, "SIZES", (3, 6))
    monkeypatch.setattr(tune, "OVERLAPS", (0, 2))
    monkeypatch.setattr(tune, "WEIGHTS", (0.0, 0.5, 1.0))
    monkeypatch.setattr(tune, "N_BOOT", 50)
    return tmp_path


def test_chunk_configs_cover_whole_pages_and_every_size_and_overlap():
    names = tune.chunk_configs()
    assert names[0] == "whole_page"
    assert len(names) == 1 + len(tune.SIZES) * len(tune.OVERLAPS)
    assert "fixed_w180_o40" in names


def test_make_chunks_reads_size_and_overlap_from_the_name(pages):
    chunks = tune.make_chunks("fixed_w3_o1", pages)
    assert chunks and all(len(c["text"].split()) <= 3 for c in chunks)
    assert len(tune.make_chunks("whole_page", pages)) == len(pages)


def test_better_needs_more_hits_or_the_same_hits_and_a_clear_mrr_gain():
    old = {"hit": 0.8, "mrr": 0.5}
    assert tune.better({"hit": 0.85, "mrr": 0.1}, old)
    assert tune.better({"hit": 0.8, "mrr": 0.52}, old)
    assert not tune.better({"hit": 0.8, "mrr": 0.505}, old)
    assert not tune.better({"hit": 0.75, "mrr": 0.9}, old)


def test_describe_names_every_part_of_a_setup():
    spec = {
        "chunk": "fixed_w100_o0",
        "retriever": "hybrid",
        "weight": 0.5,
        "dedupe": True,
        "rerank": True,
    }
    text = tune.describe(spec)
    assert "hybrid" in text and "one chunk per page" in text and "reranker" in text


def test_tune_then_test_writes_frozen_setups_and_one_score_per_setup(rig):
    tune.tune("unused.pdf")
    frozen = json.loads(tune.FROZEN.read_text(encoding="utf-8"))
    names = [s["name"] for s in frozen["setups"]]
    assert names[:2] == ["baseline", "current"] and names[-1] == "reranker"
    assert frozen["dev_ids"] == [3, 4]
    assert frozen["final"] in names
    tune.test("unused.pdf")
    out = json.loads((rig / "ablation_test.json").read_text(encoding="utf-8"))
    assert out["n_test"] == 2
    assert set(out["setups"]) == set(names)
    assert "current" not in out["gaps"] and set(out["gaps"]) == set(names) - {"current"}
    md = (rig / "ablation_test.md").read_text(encoding="utf-8")
    assert "| baseline |" in md and "Dev scores that chose these setups" in md


def test_score_returns_hit_mrr_and_per_question_rows(rig, pages):
    builder = tune.Builder(pages)
    got = tune.score(builder, tune.CURRENT, [q for q in GOLD if q["split"] == "dev"])
    assert 0 <= got["hit"] <= 1 and 0 <= got["mrr"] <= 1
    assert [r["id"] for r in got["per_question"]] == [3, 4]
