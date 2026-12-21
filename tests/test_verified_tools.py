"""Drafting, building, probes, answer scoring and the helpers around the verified bank."""

import json

import numpy as np
import pytest

from eval import (
    answer_scoring,
    build_verified,
    draft_questions,
    llm,
    make_probes,
    route_eval,
    sources,
)

PAGE = "RBC reported net income of $16,240 million in fiscal 2024, up 11.1% from the year before."


def cand(**kw):
    base = {
        "question": "What was RBC's net income in fiscal 2024?",
        "answer": "$16,240 million",
        "quote": "net income of $16,240 million in fiscal 2024, up 11.1%",
        "answer_type": "numeric",
    }
    return {**base, **kw}


def test_keep_candidate_accepts_a_quote_from_the_page():
    assert draft_questions.keep_candidate(cand(), PAGE) == "ok"


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"quote": "net income of $99,999 million in fiscal 2024, up 11.1%"}, "not on page"),
        ({"quote": "net income"}, "length"),
        ({"answer": "$17,000 million"}, "not in quote"),
        ({"question": " "}, "missing"),
    ],
)
def test_keep_candidate_names_the_reason_it_drops_a_question(change, why):
    assert why in draft_questions.keep_candidate(cand(**change), PAGE)


def test_numbers_keeps_commas_and_decimals():
    assert draft_questions.numbers("$16,240 million, 13.2% and 2024") == ["16,240", "13.2", "2024"]


def test_sample_is_seeded_and_skips_pages():
    texts = {p: "x" * 2000 for p in range(1, 40)}
    a = draft_questions.sample(texts, 5, 1, set())
    assert a == draft_questions.sample(texts, 5, 1, set()) and len(a) == 5
    assert not set(draft_questions.sample(texts, 5, 1, set(a))) & set(a)
    assert all(p > 5 for p in a)


def test_draft_page_keeps_only_verbatim_questions(monkeypatch):
    reply = json.dumps([cand(), cand(quote="invented quote that is not on the page at all, no")])
    monkeypatch.setattr(draft_questions.llm, "ask", lambda prompt: reply)
    out = draft_questions.draft_page("rbc", {"title": "T", "bank": "RBC"}, 7, PAGE)
    assert len(out) == 1 and out[0]["page"] == 7 and out[0]["source"] == "rbc"


def test_draft_page_survives_a_reply_that_is_not_a_list(monkeypatch):
    monkeypatch.setattr(draft_questions.llm, "ask", lambda prompt: "no json here")
    assert draft_questions.draft_page("rbc", {"title": "T", "bank": "RBC"}, 7, PAGE) == []


def test_parse_json_strips_code_fences_and_finds_objects():
    assert llm.parse_json("```json\n[1, 2]\n```") == [1, 2]
    assert llm.parse_json('text {"a": 1} more') == {"a": 1}
    assert llm.parse_json("nothing") is None
    assert llm.parse_json("[broken") is None


def test_split_is_deterministic_and_close_to_the_share():
    ids = [f"N{i:03d}" for i in range(1, 501)]
    assert [build_verified.split_of(i) for i in ids] == [build_verified.split_of(i) for i in ids]
    share = sum(build_verified.split_of(i) == "test" for i in ids) / len(ids)
    assert abs(share - build_verified.TEST_SHARE) < 0.08


def test_window_returns_text_around_the_match_on_word_boundaries():
    text = "word " * 60 + "NET INCOME 16,240 here " + "tail " * 60
    w = build_verified.window(text, "16,240")
    assert "16,240" in w and len(w) < 260 and not w.startswith("ord")
    assert build_verified.window("nothing", "16,240") is None


def test_legacy_entries_cover_the_old_key_and_only_twelve_are_human_reviewed():
    rows = [json.loads(x) for x in build_verified.GOLD.read_text("utf-8").splitlines() if x]
    assert len(rows) == 66
    assert sum(r.get("verified_by") == "hand" for r in rows) == 12


def test_bank_membership_is_stable_and_about_half():
    ids = [f"N{i:03d}" for i in range(400)]
    share = sum(make_probes.in_bank(i) for i in ids) / len(ids)
    assert 0.4 < share < 0.6


def test_build_probes_makes_every_kind(monkeypatch):
    monkeypatch.setattr(make_probes, "load_sources", lambda: {"rbc": {}, "td": {}})
    ids = [f"N{i:03d}" for i in range(40)]
    entries = [
        {
            "id": i,
            "source": "rbc" if k % 2 else "td",
            "split": "dev",
            "question": f"What was RBC's metric {k} in 2024?",
        }
        for k, i in enumerate(ids)
    ]
    pairs = {
        i: {
            "paraphrases": [f"Tell me metric {i}", entries[0]["question"]],
            "near_misses": [{"text": f"metric {i} in 2023", "change": "year"}],
        }
        for i in ids
    }
    probes = make_probes.build_probes(entries, pairs, {"rbc": ["Who won the cup?"]}, seed=1)
    kinds = {p["kind"] for p in probes}
    assert kinds == {"paraphrase", "near_miss", "unseen", "out_of_scope"}
    assert all(p["target"] for p in probes if p["kind"] in ("paraphrase", "near_miss", "unseen"))
    assert len({p["id"] for p in probes}) == len(probes)


def test_numeric_scoring_uses_the_headline_figure_not_the_year():
    assert answer_scoring.headline_number("In 2024 net income was $16,240 million.") == "16240"
    assert answer_scoring.numeric_correct("13.2%", "The ratio was 13.2% (p. 21).")
    assert not answer_scoring.numeric_correct("13.2%", "The ratio was 14.4%.")
    assert answer_scoring.headline_number("no figures") is None


def test_score_answer_checks_refusal_citations_and_gold_page():
    entry = {"answer": "13.2%", "page": 21, "also_on_pages": [7]}
    res = {
        "answer": "CET1 was 13.2% (p. 21).",
        "answer_pages": [21],
        "citation_check": {"status": "ok"},
    }
    s = answer_scoring.score_answer(entry, res)
    assert s["correct"] and s["cites_gold_page"] and s["citation_ok"] and not s["refused"]
    refused = {
        **res,
        "answer": "The retrieved pages do not contain enough to answer.",
        "answer_pages": [],
    }
    r = answer_scoring.score_answer(entry, refused)
    assert r["refused"] and not r["correct"]


def test_clopper_pearson_known_values():
    lo, hi = route_eval.clopper_pearson(0, 30)
    assert lo == 0.0 and 0.11 < hi < 0.12  # about 3 / n
    lo, hi = route_eval.clopper_pearson(30, 30)
    assert hi == 1.0 and 0.88 < lo < 0.89
    lo, hi = route_eval.clopper_pearson(5, 10)
    assert 0.18 < lo < 0.20 and 0.80 < hi < 0.82
    assert route_eval.clopper_pearson(0, 0) == (0.0, 1.0)


def test_summarize_counts_each_failure_kind():
    from bank_filings_rag.router import RouteResult

    def row(kind, route, entry_id=None, target=None, hits=None, gold=None):
        return {
            "probe": {"kind": kind, "target": target, "gold_pages": gold or []},
            "result": RouteResult(route, "", entry_id=entry_id, hits=hits or []),
        }

    rows = [
        row("paraphrase", "verified", "a", "a"),
        row("paraphrase", "verified", "b", "a"),
        row("near_miss", "verified", "a", "a"),
        row("near_miss", "unverified"),
        row("unseen", "unverified", hits=[{"page": 3}], gold=[3]),
        row("unseen", "abstain"),
        row("out_of_scope", "abstain"),
        row("out_of_scope", "unverified"),
    ]
    s = route_eval.summarize(rows)
    assert (s["verified_total"], s["verified_correct"]) == (3, 1)
    assert s["false_verified_near_miss"] == 1 and s["false_verified_all"] == 2
    assert (s["abstained"], s["abstained_correct"], s["false_abstain"]) == (2, 1, 1)
    assert (s["unseen_answered"], s["unseen_cited_right"]) == (1, 1)
    m = route_eval.metrics_block(s)
    assert m["verified_precision"]["rate"] == pytest.approx(1 / 3)
    assert "0." in route_eval._fmt(m["verified_precision"])
    assert "n/a" in route_eval._fmt({"rate": None, "n": 0, "k": 0, "ci": [0, 1]})


def _prepped(kind, text, qvec, report="rbc", conf=1.0, target=None):
    return {
        "kind": kind,
        "text": text,
        "qvec": np.asarray(qvec, "float32"),
        "report": report,
        "hits": [{"page": 1, "text": ""}],
        "conf": conf,
        "target": target,
        "gold_pages": [1],
        "nli": {"What was the CET1 ratio in 2024?": 0.95 if kind == "paraphrase" else 0.1},
    }


def test_tuning_picks_the_zero_false_verified_config_and_an_abstain_cut():
    bank = [
        {
            "id": "e1",
            "question": "What was the CET1 ratio in 2024?",
            "answer": "a",
            "quote": "q",
            "page": 1,
        }
    ]
    banks = {"rbc": (bank, np.asarray([[1.0, 0.0]], "float32"))}
    prepped = [
        _prepped("paraphrase", "CET1 ratio 2024 value?", [0.95, 0.31], target="e1"),
        _prepped("near_miss", "What was the CET1 ratio in 2023?", [0.99, 0.1], target="e1"),
        _prepped("out_of_scope", "Who won the cup?", [0.0, 1.0], conf=-6.0),
        _prepped("unseen", "How many branches?", [0.2, 0.9], conf=4.0),
    ]
    cfg, grid = route_eval.tune_router(prepped, banks)
    s = route_eval.summarize(route_eval.run_config(prepped, banks, cfg))
    assert s["false_verified_all"] == 0 and grid
    thr, table = route_eval.tune_abstain(prepped, banks, cfg)
    assert -6.0 < thr < 4.0 and table


def test_load_sources_lists_the_three_reports():
    s = sources.load_sources()
    assert set(s) == {"rbc", "td", "bmo"}
    assert all(v["url"].startswith("https://") for v in s.values())


def test_sha256_of_and_fetch_report_a_mismatch(tmp_path):
    f = tmp_path / "r.pdf"
    f.write_bytes(b"abc")
    assert sources.sha256_of(f).startswith("ba7816bf")
    src = {"x": {"file": str(f), "url": "https://example.com/x.pdf", "sha256": "0" * 64}}
    import eval.sources as mod

    orig = mod.pdf_path
    mod.pdf_path = lambda s: f  # type: ignore[assignment]
    try:
        assert sources.fetch(src) == ["x: SHA-256 differs from eval/sources.yaml"]
    finally:
        mod.pdf_path = orig


def test_format_result_labels_each_route():
    from bank_filings_rag.router import RouteResult
    from eval import ask_trusted

    v = RouteResult("verified", "13.2%", pages=[21], quote="CET1 ratio of 13.2%")
    assert ask_trusted.format_result(v).startswith("[VERIFIED] 13.2%")
    assert "Page: 21" in ask_trusted.format_result(v)
    u = RouteResult("unverified", "", pages=[3], hits=[{"page": 3, "text": "abc"}])
    assert "nobody has checked" in ask_trusted.format_result(u)
    a = RouteResult("abstain", "Not found in the report.", reason="low confidence")
    assert ask_trusted.format_result(a).startswith("[NOT FOUND]")
    cfg = ask_trusted.config_from(
        {
            "router": {
                "sim_threshold": 0.8,
                "use_slots": True,
                "min_overlap": 0.2,
                "abstain_below": -1.0,
                "bank_guard": True,
            }
        }
    )
    assert cfg.sim_threshold == 0.8 and cfg.abstain_below == -1.0


def test_counts_group_by_split_report_and_probe_kind(tmp_path):
    from eval import verified

    es = [
        {
            "source": "rbc",
            "split": "dev",
            "auto_verified": True,
            "human_reviewed": True,
            "answer_type": "numeric",
            "origin": "original_30",
        },
        {
            "source": "td",
            "split": "test",
            "auto_verified": True,
            "human_reviewed": False,
            "answer_type": "text",
            "origin": "drafted",
        },
    ]
    p = tmp_path / "p.jsonl"
    p.write_text(json.dumps({"split": "dev", "kind": "unseen"}) + "\n", encoding="utf-8")
    c = verified.counts(es, p)
    assert (c["all"], c["dev"], c["test"], c["human_reviewed"], c["numeric"]) == (2, 1, 1, 1, 1)
    assert c["by_report_split"] == {"rbc/dev": 1, "td/test": 1} and c["probes"] == {"dev/unseen": 1}
