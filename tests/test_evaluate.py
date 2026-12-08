"""Tests for eval/evaluate.py, the loop that produces every number in the README.

The scoring functions it calls (eval/metrics.py) are tested in test_metrics.py. These
tests cover what is left: reading the answer key, pairing each question with its
results, grouping, the comparison tables and the report files. They use the toy pages
and the fake encoder from conftest.py, so they need neither the PDF nor the embedding
model.
"""

import json

import pytest

from bank_filings_rag.embed_index import VectorIndex
from eval import evaluate

GOLD_ROWS = [
    {
        "id": 1,
        "question": "What was net income?",
        "source_pages": [23],
        "answer_any": ["16,240"],
        "verified": True,
        "verified_by": "hand",
    },
    {
        "id": 2,
        "question": "What was the CET1 ratio of capital?",
        "source_pages": [21],
        "answer_any": ["13.2%"],
        "verified": False,
        "verified_by": "quote",
    },
    {
        "id": 3,
        "question": "How many employees does Royal Bank of Canada have in countries?",
        "source_pages": [4],
        "answer_any": ["98,000"],
        "verified": False,
    },
    {"id": 4, "question": "Row with no page is not a question", "source_pages": []},
]


@pytest.fixture
def gold_file(tmp_path):
    path = tmp_path / "gold.jsonl"
    text = "\n".join(json.dumps(r) for r in GOLD_ROWS)
    path.write_text(text + "\n\n", encoding="utf-8")
    return path


class FixedIndex:
    """Returns canned hits, so a test controls exactly what each question gets back."""

    def __init__(self, by_question):
        self.by_question = by_question
        self.asked = []

    def search(self, query, k=5):
        self.asked.append((query, k))
        return self.by_question[query][:k]


def hit(page, text="x"):
    return {"page": page, "text": text, "chunk_id": f"c{page}", "score": 1.0}


def test_load_gold_keeps_only_rows_with_pages_and_ignores_blank_lines(gold_file):
    rows = evaluate.load_gold(gold_file)
    assert [r["id"] for r in rows] == [1, 2, 3]


def test_the_committed_answer_key_loads_and_every_row_has_pages():
    rows = evaluate.load_gold()
    assert rows and all(r["source_pages"] for r in rows)


def test_question_groups_split_hand_quote_and_all():
    verified, everyone, hand_or_quote = evaluate.question_groups(GOLD_ROWS[:3])
    assert verified == {1}
    assert hand_or_quote == {1, 2}
    assert everyone == {1, 2, 3}


def test_run_questions_pairs_each_question_with_its_own_gold_pages():
    gold = GOLD_ROWS[:3]
    index = FixedIndex(
        {
            gold[0]["question"]: [hit(9), hit(23)],  # right page at rank 2
            gold[1]["question"]: [hit(21)],  # right page at rank 1
            gold[2]["question"]: [hit(9), hit(8)],  # miss
        }
    )
    per_q = evaluate.run_questions(index, gold, k=5)
    assert [(r["id"], r["hit"], r["rr"]) for r in per_q] == [(1, 1, 0.5), (2, 1, 1.0), (3, 0, 0.0)]
    assert [r["pages"] for r in per_q] == [[9, 23], [21], [9, 8]]
    assert all(k == 5 for _, k in index.asked)
    assert all(r["ms"] >= 0 for r in per_q)


def test_run_questions_scores_a_lenient_hit_when_the_answer_text_is_on_another_page():
    gold = [GOLD_ROWS[0]]
    index = FixedIndex({gold[0]["question"]: [hit(9, "Net income 16,240 again")]})
    (row,) = evaluate.run_questions(index, gold, k=5)
    assert row["hit"] == 0 and row["lenient"] == 1


def test_run_questions_handles_an_empty_result_list():
    gold = [GOLD_ROWS[0]]
    (row,) = evaluate.run_questions(FixedIndex({gold[0]["question"]: []}), gold, k=5)
    assert (row["hit"], row["rr"], row["lenient"], row["top_text"]) == (0, 0.0, 0, "")


def test_summarise_uses_only_the_requested_ids():
    per_q = [
        {"id": 1, "hit": 1, "rr": 1.0, "lenient": 1, "ms": 2.0},
        {"id": 2, "hit": 0, "rr": 0.0, "lenient": 1, "ms": 4.0},
        {"id": 3, "hit": 0, "rr": 0.0, "lenient": 0, "ms": 100.0},
    ]
    s = evaluate.summarise(per_q, {1, 2})
    assert s["n"] == 2
    assert s["hit"] == 0.5 and s["mrr"] == 0.5 and s["lenient"] == 1.0
    assert s["median_ms"] == 3.0
    assert 0.0 <= s["hit_ci"][0] <= s["hit"] <= s["hit_ci"][1] <= 1.0


def _result(strategy, retriever, hits):
    per_q = [{"id": i, "hit": h, "rr": float(h), "lenient": h, "ms": 1.0} for i, h in hits]
    return {
        "strategy": strategy,
        "retriever": retriever,
        "n_chunks": 3,
        "verified": evaluate.summarise(per_q, {i for i, _ in hits}),
        "all": evaluate.summarise(per_q, {i for i, _ in hits}),
        "hand_or_quote": evaluate.summarise(per_q, {i for i, _ in hits}),
        "per_question": per_q,
    }


def test_paired_counts_the_questions_where_hybrid_and_dense_disagree():
    res = {
        "results": [
            _result("whole_page", "hybrid", [(1, 1), (2, 1), (3, 0), (4, 0)]),
            _result("whole_page", "dense", [(1, 1), (2, 0), (3, 1), (4, 0)]),
        ]
    }
    assert evaluate.paired(res) == [
        {"strategy": "whole_page", "only_hybrid": 1, "only_dense": 1, "both": 1}
    ]


def test_best_config_ranks_by_hit_then_mrr():
    low = _result("a", "dense", [(1, 1), (2, 0)])
    tie_but_lower_mrr = _result("b", "dense", [(1, 1), (2, 1)])
    tie_but_lower_mrr["all"]["mrr"] = 0.5
    best = _result("c", "dense", [(1, 1), (2, 1)])
    best["all"]["mrr"] = 0.9
    assert evaluate.best_config({"results": [low, tie_but_lower_mrr, best]})["strategy"] == "c"


@pytest.fixture
def toy_run(monkeypatch, pages, encoder):
    """evaluate.evaluate() on the toy pages, with the fake encoder in place of the model."""
    monkeypatch.setattr(evaluate.ingest, "load_pages", lambda _path: pages)
    monkeypatch.setattr(evaluate, "load_gold", lambda: [r for r in GOLD_ROWS if r["source_pages"]])
    monkeypatch.setattr(evaluate, "VectorIndex", lambda _model: VectorIndex(encoder=encoder))
    return evaluate.evaluate("unused.pdf", k=2)


def test_evaluate_runs_every_strategy_and_retriever_over_every_question(toy_run):
    combos = {(r["strategy"], r["retriever"]) for r in toy_run["results"]}
    assert len(combos) == 9 and len(toy_run["results"]) == 9
    assert (toy_run["n_verified"], toy_run["n_hand_or_quote"], toy_run["n_all"]) == (1, 2, 3)
    for r in toy_run["results"]:
        assert [q["id"] for q in r["per_question"]] == [1, 2, 3]
        assert (r["verified"]["n"], r["hand_or_quote"]["n"], r["all"]["n"]) == (1, 2, 3)


def test_evaluate_finds_the_right_toy_page_for_keyword_search(toy_run):
    # Each toy question shares its words with exactly one page, so whole-page keyword
    # search must rank that page first. A swapped question-to-gold pairing would fail.
    bm25 = next(
        r for r in toy_run["results"] if (r["strategy"], r["retriever"]) == ("whole_page", "bm25")
    )
    assert [(q["id"], q["hit"], q["rr"]) for q in bm25["per_question"]] == [
        (1, 1, 1.0),
        (2, 1, 1.0),
        (3, 1, 1.0),
    ]
    assert [q["pages"][0] for q in bm25["per_question"]] == [23, 21, 4]


def test_write_report_writes_the_tables_the_json_and_the_figure(toy_run, tmp_path, monkeypatch):
    monkeypatch.setattr(evaluate, "REPORTS", tmp_path / "reports")
    evaluate.write_report(toy_run)
    out = tmp_path / "reports"
    text = (out / "chunking_comparison.md").read_text(encoding="utf-8")
    assert "## Headline: all 3 questions" in text and "## The 1 questions I checked by hand" in text
    assert "Hybrid vs dense" in text and "whole_page" in text
    saved = json.loads((out / "eval_results.json").read_text(encoding="utf-8"))
    assert saved["n_all"] == 3 and len(saved["results"]) == 9
    assert (out / "figures" / "hit_at_5.png").stat().st_size > 0


def _run_with_hits(headline_hits, baseline_hits):
    """A saved run with just the two setups the paired gap compares."""

    def result(strategy, retriever, hits):
        per_q = [{"id": i, "hit": h, "rr": float(h), "lenient": h, "ms": 1.0} for i, h in hits]
        return {"strategy": strategy, "retriever": retriever, "per_question": per_q}

    ids = range(1, len(headline_hits) + 1)
    return {
        "n_verified": 2,
        "n_all": len(headline_hits),
        "results": [
            result(*evaluate.HEADLINE, list(zip(ids, headline_hits, strict=True))),
            result(*evaluate.BASELINE, list(zip(ids, baseline_hits, strict=True))),
        ],
    }


KEY = [{"id": i, "source_pages": [i], "verified": i <= 2} for i in range(1, 7)]


def test_scored_groups_limits_the_key_to_the_questions_the_run_scored():
    run = _run_with_hits([1, 1, 0, 0], [0, 1, 0, 1])  # a run of 4; the key has grown to 6
    verified, scored = evaluate.scored_groups(run, KEY)
    assert verified == {1, 2} and scored == {1, 2, 3, 4}


def test_scored_groups_refuses_a_key_whose_flags_changed_since_the_run():
    run = _run_with_hits([1, 1, 0, 0], [0, 1, 0, 1])  # the run counted 2 hand-checked
    three_flagged = [dict(r, verified=r["id"] <= 3) for r in KEY]
    with pytest.raises(ValueError, match="saved run says 2 of 4"):
        evaluate.scored_groups(run, three_flagged)


def test_paired_gaps_pair_the_same_question_on_both_sides():
    # Question 1: only headline. Question 2: both. Question 3: neither. Question 4: only baseline.
    run = _run_with_hits([1, 1, 0, 0], [0, 1, 0, 1])
    gaps = evaluate.paired_gaps(run, KEY)
    assert gaps["all"]["n"] == 4 and gaps["verified"]["n"] == 2
    assert (gaps["all"]["only_model"], gaps["all"]["only_baseline"]) == (1, 1)
    assert (gaps["verified"]["only_model"], gaps["verified"]["only_baseline"]) == (1, 0)
    assert gaps["all"]["gap"] == 0 and gaps["verified"]["gap"] == pytest.approx(0.5)


def test_the_report_leads_with_all_questions_and_the_paired_gap(toy_run, tmp_path, monkeypatch):
    monkeypatch.setattr(evaluate, "REPORTS", tmp_path)
    monkeypatch.setattr(evaluate, "load_gold", lambda: [r for r in GOLD_ROWS if r["source_pages"]])
    evaluate.write_report(toy_run, rerender=True)
    text = (tmp_path / "chunking_comparison.md").read_text(encoding="utf-8")
    assert text.index("## Headline: all 3 questions") < text.index("paired by question")
    assert text.index("paired by question") < text.index("## The 1 questions I checked by hand")
    assert "picked on these same 3 questions" in text and "Exact p" in text
    assert not (tmp_path / "eval_results.json").exists()  # a re-render leaves the run alone
    assert not (tmp_path / "figures").exists()
