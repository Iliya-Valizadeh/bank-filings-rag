"""The router evaluation end to end on tiny fakes: no models, no PDFs, no network."""

import json

import numpy as np
import pytest

from bank_filings_rag.router import RouterConfig
from eval import build_verified, make_probes, route_eval

Q = "What was the CET1 ratio in 2024?"
BANK = [{"id": "e1", "question": Q, "answer": "13.2%", "quote": "q", "page": 1}]
BANKS = {"rbc": (BANK, np.asarray([[1.0, 0.0]], "float32"))}


def probe(kind, text, qvec, conf=1.0, target=None, nli=0.1, report="rbc"):
    return {
        "id": text,
        "split": "dev",
        "report": report,
        "kind": kind,
        "text": text,
        "qvec": np.asarray(qvec, "float32"),
        "hits": [{"page": 1, "text": ""}],
        "conf": conf,
        "target": target,
        "gold_pages": [1],
        "nli": {Q: nli},
    }


PREPPED = [
    probe("paraphrase", "CET1 2024 ratio?", [0.95, 0.31], target="e1", nli=0.999),
    probe("near_miss", "What was the CET1 ratio in 2023?", [0.99, 0.1], target="e1"),
    probe("unseen", "How many branches?", [0.2, 0.9], conf=4.0, target="e1"),
    probe("out_of_scope", "Who won the cup?", [0.0, 1.0], conf=-6.0),
    probe("out_of_scope", "What was TD's CET1 ratio?", [0.9, 0.1], report="rbc"),
]


@pytest.fixture
def rig(monkeypatch, tmp_path):
    monkeypatch.setattr(route_eval, "FROZEN_ROUTER", tmp_path / "frozen_router.json")
    monkeypatch.setattr(route_eval, "REPORTS", tmp_path)
    monkeypatch.setattr(route_eval, "SIMS", [0.5, 0.8, 0.9])
    monkeypatch.setattr(route_eval, "setup", lambda split, kinds=None: (PREPPED, BANKS, None, {}))
    return tmp_path


def test_dev_then_test_write_frozen_thresholds_and_a_report(rig):
    route_eval.tune()
    fr = json.loads(route_eval.FROZEN_ROUTER.read_text(encoding="utf-8"))
    assert fr["dev_summary"]["false_verified_all"] == 0
    assert set(fr["router"]) >= {"sim_threshold", "nli_threshold", "abstain_below", "bank_guard"}
    route_eval.test()
    out = json.loads((rig / "router_test.json").read_text(encoding="utf-8"))
    assert {"router", "previous_router", "no_nli", "no_bank_guard", "never_abstain"} <= set(out)
    assert "verified_coverage" in out["paired_vs_previous"]
    assert out["router"]["metrics"]["false_verified_near_miss"]["k"] == 0
    md = (rig / "router_test.md").read_text(encoding="utf-8")
    assert "verified_precision" in md and "Clopper-Pearson" in md


def test_the_bank_guard_catches_a_question_that_names_another_bank():
    rows = route_eval.run_config(PREPPED, BANKS, RouterConfig(0.9, False, 0.0, None, True, 0.9))
    other = rows[-1]["result"]
    assert other.route == "abstain" and "another bank" in other.reason


def test_cfg_from_reads_every_frozen_field():
    cfg = route_eval.cfg_from(
        {
            "sim_threshold": 0.9,
            "use_slots": True,
            "use_structured_slots": True,
            "min_overlap": 0.3,
            "abstain_below": 1.5,
            "bank_guard": False,
            "nli_threshold": 0.97,
        }
    )
    assert (cfg.sim_threshold, cfg.nli_threshold, cfg.bank_guard, cfg.use_structured_slots) == (
        0.9,
        0.97,
        False,
        True,
    )


class FakeBuilder:
    def __init__(self, encoder):
        self._enc = encoder

    def encoder(self, name):
        return self._enc

    def index(self, report, spec):
        class Idx:
            def search(self, q, k=5):
                return [{"page": 1, "text": "page text"}]

        return Idx()


class FakeCross:
    def predict(self, pairs):
        return [2.0 for _ in pairs]


def test_prepare_adds_vectors_hits_confidence_and_meaning_scores(encoder):
    probes = [
        {
            "id": "p",
            "split": "dev",
            "report": "rbc",
            "kind": "paraphrase",
            "text": Q,
            "target": "e1",
            "gold_pages": [1],
        }
    ]
    banks = route_eval.banks_for([{**BANK[0], "source": "rbc", "split": "dev"}], "dev", encoder)
    monkey_in_bank = route_eval.in_bank
    route_eval.in_bank = lambda i: True
    try:
        banks = route_eval.banks_for([{**BANK[0], "source": "rbc", "split": "dev"}], "dev", encoder)
    finally:
        route_eval.in_bank = monkey_in_bank
    out = route_eval.prepare(probes, {}, FakeBuilder(encoder), FakeCross(), lambda a, b: 0.8, banks)
    assert out[0]["conf"] == 2.0 and out[0]["hits"][0]["page"] == 1
    assert out[0]["nli"] == {Q: 0.8} and out[0]["qvec"].shape == (64,)


def test_load_probes_filters_by_split_and_attach_gold_uses_entry_pages(monkeypatch, tmp_path):
    f = tmp_path / "p.jsonl"
    rows = [
        {"id": "a", "split": "dev", "kind": "unseen", "target": "e1"},
        {"id": "b", "split": "test", "kind": "unseen", "target": None},
    ]
    f.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    monkeypatch.setattr(route_eval, "PROBES", f)
    dev = route_eval.load_probes("dev")
    assert [p["id"] for p in dev] == ["a"]
    route_eval.attach_gold(dev, {"e1": {"page": 3, "also_on_pages": [5]}})
    assert dev[0]["gold_pages"] == [3, 5]


def test_summarize_answers_counts_numeric_citations_and_refusals():
    rows = [
        {
            "type": "numeric",
            "correct": True,
            "cites_gold_page": True,
            "citation_ok": True,
            "refused": False,
        },
        {
            "type": "text",
            "correct": False,
            "cites_gold_page": False,
            "citation_ok": False,
            "refused": True,
        },
    ]
    s = route_eval.summarize_answers(rows)
    assert s == {
        "n_answered": 2,
        "n_numeric": 1,
        "numeric_correct": 1,
        "cited_gold_page": 1,
        "citation_check_ok": 1,
        "refused": 1,
    }


def test_answer_with_retry_waits_after_an_error_then_returns(monkeypatch):
    import time

    monkeypatch.setattr(time, "sleep", lambda s: None)
    calls = []

    class Gen:
        def answer(self, q, hits):
            calls.append(1)
            if len(calls) < 3:
                raise RuntimeError("429")
            return {"answer": "ok"}

    assert route_eval._answer_with_retry(Gen(), "q", []) == {"answer": "ok"} and len(calls) == 3

    class Bad:
        def answer(self, q, hits):
            raise RuntimeError("down")

    with pytest.raises(RuntimeError):
        route_eval._answer_with_retry(Bad(), "q", [], tries=2)


def test_drafted_entries_dedupe_and_assign_ids_and_a_split(monkeypatch, tmp_path):
    d = tmp_path / "drafts"
    d.mkdir()
    quote = "Net income was $16,240 million for the year in total, up on the year"
    cand = {
        "source": "rbc",
        "page": 2,
        "question": "What was net income?",
        "answer": "$16,240 million",
        "quote": quote,
        "answer_type": "numeric",
    }
    (d / "rbc.jsonl").write_text(
        json.dumps({"page": 2, "cands": [cand, cand, {**cand, "question": "Other?", "page": 9}]})
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(build_verified, "DRAFTS", d)
    texts = {"rbc": {2: quote + " and more words", 9: quote}}
    out = build_verified.drafted_entries(texts, set())
    assert [e["id"] for e in out] == ["N001"]
    assert out[0]["split"] in ("dev", "test") and out[0]["also_on_pages"] == [9]


def test_fetch_downloads_a_missing_report(monkeypatch, tmp_path):
    from eval import sources

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"abc"

    monkeypatch.setattr(sources.urllib.request, "urlopen", lambda req, timeout=0: Resp())
    target = tmp_path / "x.pdf"
    monkeypatch.setattr(sources, "pdf_path", lambda s: target)
    src = {
        "x": {
            "file": "x.pdf",
            "url": "https://example.com/x.pdf",
            "sha256": sources.hashlib.sha256(b"abc").hexdigest(),
        }
    }
    assert sources.fetch(src) == [] and target.read_bytes() == b"abc"


def test_page_texts_extracts_once_then_reads_the_cache(monkeypatch, tmp_path):
    from eval import sources

    monkeypatch.setattr(sources, "CACHE", tmp_path)
    monkeypatch.setattr(sources, "pdf_path", lambda s: tmp_path / "none.pdf")
    from bank_filings_rag import ingest

    monkeypatch.setattr(ingest, "load_pages", lambda *a, **k: [{"page": 2, "text": "hello"}])
    s = {"sha256": "abcdef1234567890"}
    assert sources.page_texts("rbc", s) == {2: "hello"}
    monkeypatch.setattr(ingest, "load_pages", lambda *a, **k: [])
    assert sources.page_texts("rbc", s) == {2: "hello"}


def test_make_probes_in_bank_hash_matches_the_build_salt():
    assert make_probes.SALT == build_verified.SALT


def test_expand_pages_dedupes_and_caps_full_page_text():
    hits = [{"page": 2, "text": "snippet"}, {"page": 2, "text": "dup"}, {"page": 5, "text": "s"}]
    pages = [{"page": 2, "text": "A" * 50}, {"page": 5, "text": "B" * 10}]
    out = route_eval.expand_pages(hits, pages, max_chars=20)
    assert out == [{"page": 2, "text": "A" * 20}, {"page": 5, "text": "B" * 10}]


def test_prepare_sequential_runs_all_three_stages_and_caches(monkeypatch, tmp_path, encoder):
    import sys
    import types

    class _FakeCross:
        def __init__(self, name, **kw):
            self.name = name

        def predict(self, pairs, **kw):
            if "nli" in self.name:
                return [[0.0, 5.0, 0.0] for _ in pairs]
            return [1.5 for _ in pairs]

    fake_st = types.ModuleType("sentence_transformers")
    fake_st.CrossEncoder = _FakeCross  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "sentence_transformers", fake_st)
    monkeypatch.setattr(route_eval, "CACHE", tmp_path)
    monkeypatch.setattr(route_eval, "in_bank", lambda _id: True)

    class _SeqBuilder:
        def __init__(self):
            self.pages = {
                "rbc": [
                    {"page": 1, "text": "CET1 ratio was 13.2% in fiscal 2024 at year end."},
                    {"page": 2, "text": "Total assets were 2,171,582 million in fiscal 2024."},
                ]
            }
            self.encoders = {"minilm": encoder}
            self.built = {}

        def encoder(self, name):
            return encoder

    entries = [{**BANK[0], "source": "rbc", "split": "dev", "auto_verified": True}]
    probes = [
        {
            "id": "p1",
            "split": "dev",
            "report": "rbc",
            "kind": "paraphrase",
            "text": Q,
            "target": "e1",
            "gold_pages": [1],
        }
    ]
    spec = {
        "embed": "minilm",
        "chunk": "fixed_w6_o0",
        "weight": 0.35,
        "dedupe": True,
        "rerank": {"model": "minilm-l6", "depth": 5, "header": True, "blend": 0.75},
    }
    prepped, banks = route_eval._prepare_sequential(probes, spec, _SeqBuilder(), entries, "dev")
    assert len(prepped) == 1 and prepped[0]["conf"] == 1.5
    assert prepped[0]["nli"][Q] > 0.9 and "rbc" in banks
    # Second call reads the disk cache without calling CrossEncoder again.
    prepped2, _ = route_eval._prepare_sequential(probes, spec, _SeqBuilder(), entries, "dev")
    assert prepped2[0]["conf"] == 1.5 and prepped2[0]["hits"] == prepped[0]["hits"]
