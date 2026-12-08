import json

import pytest

from eval.summarize import build_metrics, main

TOY_GOLD = [{"id": i, "source_pages": [i], "verified": i <= 4} for i in range(1, 11)]


def toy_eval_results():
    """A miniature eval_results.json: just the two configurations summarize.py
    treats specially (the headline and the baseline), so the shape logic can be
    checked without the full nine-way grid."""

    def block(hit, mrr, lenient, median_ms):
        return {
            "n": 4,
            "hit": hit,
            "hit_ci": [hit - 0.1, hit + 0.1],
            "mrr": mrr,
            "mrr_ci": [mrr - 0.1, mrr + 0.1],
            "lenient": lenient,
            "lenient_ci": [lenient - 0.1, lenient + 0.1],
            "median_ms": median_ms,
        }

    # Per-question hits for ids 1 to 10. Ids 1 to 4 are the hand-checked ones (see TOY_GOLD).
    # The summary blocks below are copied through untouched, so they need not match these.
    headline_hits = [1, 1, 1, 0, 1, 1, 0, 0, 1, 0]
    baseline_hits = [0, 0, 1, 0, 1, 0, 0, 0, 0, 1]

    def per_question(hits):
        return [{"id": i, "hit": h, "ms": 1.0} for i, h in enumerate(hits, start=1)]

    return {
        "k": 5,
        "n_verified": 4,
        "n_all": 10,
        "results": [
            {
                "strategy": "fixed_words",
                "retriever": "dense",
                "n_chunks": 100,
                "verified": block(0.25, 0.2, 0.5, 17.0),
                "all": block(0.3, 0.25, 0.4, 18.0),
                "per_question": per_question(baseline_hits),
            },
            {
                "strategy": "whole_page",
                "retriever": "hybrid",
                "n_chunks": 20,
                "verified": block(0.75, 0.6, 0.9, 19.0),
                "all": block(0.8, 0.65, 0.85, 20.0),
                "per_question": per_question(headline_hits),
            },
        ],
    }


def test_build_metrics_has_the_top_level_shape():
    metrics = build_metrics(toy_eval_results(), TOY_GOLD)
    assert metrics["k"] == 5
    assert metrics["n_questions"] == {"verified": 4, "all": 10}
    assert metrics["interval"] == {
        "method": "percentile_bootstrap",
        "resamples": 1000,
        "level": 0.95,
    }
    assert "Do not edit by hand" in metrics["about"]


def test_headline_is_whole_page_hybrid_against_fixed_dense_on_every_question():
    headline = build_metrics(toy_eval_results(), TOY_GOLD)["headline"]
    assert headline["question_set"] == "all"
    assert headline["metric"] == "hit_at_k"
    assert headline["model"] == {
        "strategy": "whole_page",
        "retriever": "hybrid",
        "value": 0.8,
        "ci_low": pytest.approx(0.7),
        "ci_high": pytest.approx(0.9),
    }
    assert headline["baseline"] == {
        "strategy": "fixed_words",
        "retriever": "dense",
        "value": 0.3,
        "ci_low": pytest.approx(0.2),
        "ci_high": pytest.approx(0.4),
    }


def test_the_hand_checked_group_is_reported_beside_the_headline():
    hand = build_metrics(toy_eval_results(), TOY_GOLD)["hand_checked"]
    assert hand["question_set"] == "verified"
    assert hand["model"]["value"] == 0.75
    assert hand["baseline"]["value"] == 0.25


def test_paired_gap_counts_the_questions_where_only_one_setup_hit():
    metrics = build_metrics(toy_eval_results(), TOY_GOLD)
    everyone = metrics["headline"]["paired_gap"]
    assert (everyone["n"], everyone["gap"]) == (10, pytest.approx(0.3))
    assert everyone["only_model"] == 4 and everyone["only_baseline"] == 1
    assert everyone["both"] == 2 and everyone["neither"] == 3
    assert everyone["p_value"] == pytest.approx(0.375)
    assert everyone["ci_low"] <= everyone["gap"] <= everyone["ci_high"]
    hand = metrics["hand_checked"]["paired_gap"]
    assert (hand["n"], hand["only_model"], hand["only_baseline"]) == (4, 2, 0)
    assert hand["p_value"] == pytest.approx(0.5)


def test_a_key_that_disagrees_with_the_saved_run_is_refused():
    gold = [dict(r, verified=r["id"] <= 5) for r in TOY_GOLD]  # 5 hand-checked, run says 4
    with pytest.raises(ValueError, match="saved run says 4 of 10"):
        build_metrics(toy_eval_results(), gold)


def test_results_block_carries_every_configuration_without_timing_keys():
    metrics = build_metrics(toy_eval_results(), TOY_GOLD)
    assert len(metrics["results"]) == 2
    for row in metrics["results"]:
        assert set(row) == {"strategy", "retriever", "n_chunks", "verified", "all"}
        for question_set in (row["verified"], row["all"]):
            assert set(question_set) == {"hit_at_k", "mrr", "lenient_hit_at_k"}
            for score in question_set.values():
                assert set(score) == {"value", "ci_low", "ci_high"}

    dumped = json.dumps(metrics)
    assert "median_ms" not in dumped
    assert '"ms"' not in dumped


def test_main_writes_metrics_json_from_eval_results_json(tmp_path):
    eval_results_path = tmp_path / "eval_results.json"
    metrics_path = tmp_path / "metrics.json"
    eval_results_path.write_text(json.dumps(toy_eval_results()), encoding="utf-8")

    gold_path = tmp_path / "gold.jsonl"
    gold_path.write_text("\n".join(json.dumps(r) for r in TOY_GOLD), encoding="utf-8")

    main(
        [
            "--eval-results",
            str(eval_results_path),
            "--gold",
            str(gold_path),
            "--out",
            str(metrics_path),
        ]
    )

    written = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert written["headline"]["model"]["value"] == 0.8
    assert written["headline"]["paired_gap"]["only_model"] == 4


def test_real_eval_results_json_produces_the_documented_headline():
    """Guards against the shape drifting from docs/decisions/0001-....md section 7,
    using the real, committed reports/eval_results.json (the file the ADR names)."""
    from bank_filings_rag.config import REPORTS

    path = REPORTS / "eval_results.json"
    if not path.exists():
        return  # only present once `make eval` has run at least once
    eval_results = json.loads(path.read_text(encoding="utf-8"))
    metrics = build_metrics(eval_results)
    headline = metrics["headline"]
    assert headline["question_set"] == "all"
    assert headline["model"]["strategy"] == "whole_page"
    assert headline["model"]["retriever"] == "hybrid"
    assert headline["baseline"]["strategy"] == "fixed_words"
    assert headline["baseline"]["retriever"] == "dense"
    assert 0 <= headline["model"]["value"] <= 1


def test_hand_or_quote_group_is_added_when_present_and_headline_is_unchanged():
    data = toy_eval_results()
    data["n_hand_or_quote"] = 6
    for r in data["results"]:
        r["hand_or_quote"] = dict(r["all"])
    metrics = build_metrics(data, TOY_GOLD)
    assert metrics["n_questions"] == {"verified": 4, "all": 10, "hand_or_quote": 6}
    assert metrics["headline"]["question_set"] == "all"
    assert metrics["headline"]["model"]["value"] == 0.8
    for row in metrics["results"]:
        assert set(row["hand_or_quote"]) == {"hit_at_k", "mrr", "lenient_hit_at_k"}


def test_the_committed_metrics_file_is_what_summarize_makes_from_the_committed_run():
    """If someone edits the answer key's flags, or hand-edits metrics.json, this fails."""
    from bank_filings_rag.config import REPORTS

    run = json.loads((REPORTS / "eval_results.json").read_text(encoding="utf-8"))
    committed = json.loads((REPORTS / "metrics.json").read_text(encoding="utf-8"))
    assert build_metrics(run) == committed
