import pytest

from eval.check_gold import audit_markdown, check_quote, sample_pages
from eval.evaluate import question_groups

PAGE = "Net income  $ 16,240\n$ 14,612 Key ratios ROE 14.4% Net interest margin 1.54% " * 2
QUOTE = "Net income $ 16,240 $ 14,612 Key ratios ROE 14.4% Net interest margin 1.54%"


def test_quote_on_the_page_with_the_answer_passes():
    assert check_quote(QUOTE, PAGE, ["16,240"]) == "ok"


def test_quote_ignores_line_breaks_and_case():
    assert check_quote(QUOTE.upper(), PAGE, ["16,240"]) == "ok"


def test_quote_not_on_the_page_fails():
    bad = QUOTE.replace("16,240", "16,241") + " and then some"
    assert check_quote(bad, PAGE, ["16,241"]).startswith("FAIL: quote is not on")


def test_quote_without_an_answer_string_fails():
    assert check_quote(QUOTE, PAGE, ["2,171,582"]).startswith("FAIL: quote has no answer")


@pytest.mark.parametrize("quote", ["Net income $ 16,240", "x " * 200])
def test_quote_length_limits(quote):
    assert check_quote(quote, PAGE + quote, ["16,240", "x"]).startswith("FAIL: quote is")


def test_sample_is_seeded_and_uses_only_long_pages():
    pages = [{"page": i, "text": "a" * (2000 if i % 2 else 10)} for i in range(1, 41)]
    first = sample_pages(pages, 7, 1500, 5)
    assert first == sample_pages(pages, 7, 1500, 5)
    assert all(p % 2 == 1 for p in first)


def test_audit_file_lists_every_quoted_question_and_no_hand_ones():
    rows = [
        {"id": 1, "verified_by": "hand", "source_pages": [1], "answer": "a", "question": "q"},
        {
            "id": 2,
            "verified_by": "quote",
            "kind": "audit_sample",
            "source_pages": [5],
            "evidence_page": 5,
            "evidence_quote": "x | y",
            "question": "Q2?",
            "answer": "A2",
        },
    ]
    record = {
        "seed": 1,
        "rule": "r",
        "min_chars": 1500,
        "sample_size": 2,
        "order": [9, 5],
        "skipped": {"9": "table"},
    }
    md = audit_markdown(rows, record)
    assert "| 2 | Q2? | A2 | p5 |" in md
    assert r"x \| y" in md
    assert "| 1 | q |" not in md
    assert "skipped: table" in md
    assert "| [ ] |" in md


def test_hand_or_quote_group_adds_quote_questions_and_keeps_the_headline_group():
    gold = [
        {"id": 1, "verified": True, "verified_by": "hand"},
        {"id": 2, "verified": False, "verified_by": "quote"},
        {"id": 3, "verified": False, "verified_by": "script"},
    ]
    verified, everyone, hand_or_quote = question_groups(gold)
    assert verified == {1}
    assert hand_or_quote == {1, 2}
    assert everyone == {1, 2, 3}


def test_real_answer_key_never_claims_hand_without_being_verified():
    from eval.check_gold import load_rows

    for r in load_rows():
        if r.get("verified_by") == "quote":
            assert r["verified"] is False
            assert 40 <= len(r["evidence_quote"]) <= 300
            assert r["evidence_page"] in r["source_pages"]
        if r.get("verified"):
            assert r["verified_by"] == "hand"
