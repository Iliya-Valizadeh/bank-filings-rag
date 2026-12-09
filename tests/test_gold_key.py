"""Shape checks on the answer key, and a check that the committed results match it.

`python -m eval.check_gold` checks the key against the PDF. These tests need no PDF, so
they run in CI. They catch a malformed row, a flipped `verified` flag and a headline
group that no longer matches the committed results.
"""

import json

import pytest

from eval import evaluate
from eval.check_gold import check_quote
from eval.metrics import normalize

REPORTS = evaluate.GOLD.parent.parent / "reports"
LAST_PAGE = 250  # RBC's 2024 Annual Report PDF has 250 pages


@pytest.fixture(scope="module")
def rows():
    return [
        json.loads(line)
        for line in evaluate.GOLD.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_ids_are_unique_and_run_from_one(rows):
    assert [r["id"] for r in rows] == list(range(1, len(rows) + 1))


def test_every_row_has_a_question_an_answer_and_valid_pages(rows):
    for r in rows:
        assert r["question"].strip().endswith("?"), r["id"]
        assert r["answer"].strip(), r["id"]
        pages = r["source_pages"]
        assert pages and pages == sorted(set(pages)), r["id"]
        assert all(isinstance(p, int) and 1 <= p <= LAST_PAGE for p in pages), r["id"]


def test_answer_strings_appear_in_the_answer_or_are_absent_on_purpose(rows):
    # Q8 and Q10 have no short answer string (CLAIMS.md, answer-text check row).
    for r in rows:
        if r["id"] in (8, 10):
            assert not r.get("answer_any")
            continue
        assert r["answer_any"] and all(a.strip() for a in r["answer_any"]), r["id"]


def test_hand_checked_means_verified_and_everything_else_carries_a_quote(rows):
    for r in rows:
        assert r["verified_by"] in ("hand", "quote"), r["id"]
        assert r["verified"] is (r["verified_by"] == "hand"), r["id"]
        if r["verified_by"] == "quote":
            assert r["evidence_page"] in r["source_pages"], r["id"]


def test_each_evidence_quote_is_the_right_length_and_holds_an_answer_string(rows):
    # The page-presence half of the check needs the PDF: python -m eval.check_gold.
    for r in rows:
        if r["verified_by"] == "quote":
            q = r["evidence_quote"]
            assert check_quote(q, normalize(q), r["answer_any"]) == "ok", r["id"]


def test_the_hand_checked_group_matches_the_committed_headline(rows):
    metrics = json.loads((REPORTS / "metrics.json").read_text(encoding="utf-8"))
    hand = [r for r in rows if r["verified"]]
    assert len(hand) == metrics["n_questions"]["verified"]


def test_the_committed_results_score_a_prefix_of_the_key(rows):
    """The key may grow after a run (it has: README, "The answer key"). It must not
    lose or renumber the questions the committed results were scored on."""
    results = json.loads((REPORTS / "eval_results.json").read_text(encoding="utf-8"))
    scored = [q["id"] for q in results["results"][0]["per_question"]]
    assert scored == list(range(1, len(scored) + 1))
    assert len(scored) <= len(rows)
