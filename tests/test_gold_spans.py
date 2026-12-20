"""Every gold answer string must be found in the source text.

The shape checks run everywhere. The checks against the report itself need the PDF,
which is not in the repository (data/README.md), so they skip when it is missing and run
on a machine that has it. `python -m eval.check_gold` runs the same checks.
"""

import json

import pytest

from bank_filings_rag import ingest
from eval import evaluate
from eval.check_gold import check_span
from eval.metrics import contains_answer, normalize

PDF = evaluate.GOLD.parent.parent / "data" / "raw" / "rbc_2024.pdf"


@pytest.fixture(scope="module")
def rows():
    text = evaluate.GOLD.read_text(encoding="utf-8")
    return [json.loads(x) for x in text.splitlines() if x.strip()]


@pytest.fixture(scope="module")
def source_pages():
    if not PDF.exists():
        pytest.skip("data/raw/rbc_2024.pdf is not on this machine")
    return {p["page"]: p["text"] for p in ingest.load_pages(PDF, with_blocks=False)}


def test_every_dev_span_row_has_a_span_that_holds_its_answer_strings(rows):
    spans = [r for r in rows if r.get("answer_span")]
    assert len(spans) >= 20
    for r in spans:
        assert contains_answer(r["answer_span"], r["answer_any"]), r["id"]
        assert all(contains_answer(r["answer_span"], [a]) for a in r["answer_any"]), r["id"]


def test_check_span_accepts_a_span_on_exactly_the_listed_pages():
    pages = {1: "Total revenue  rose $5 million.", 2: "Other text."}
    ok = {"listed": {1: pages[1]}, "all": pages}
    assert check_span("Total revenue rose $5 million", ok, ["$5 million"]) == "ok"


def test_check_span_rejects_a_missing_extra_or_unrelated_span():
    pages = {1: "Total revenue rose $5 million.", 2: "Total revenue rose $5 million."}
    only_one = {"listed": {1: pages[1]}, "all": pages}
    assert "also on page 2" in check_span("Total revenue rose $5 million", only_one, ["$5 million"])
    wrong = {"listed": {1: "Other."}, "all": {1: "Other."}}
    assert "not on page 1" in check_span("Total revenue rose $5 million", wrong, ["$5 million"])
    ok = {"listed": {1: pages[1]}, "all": {1: pages[1]}}
    assert check_span("Total revenue rose", ok, ["$5 million"]).startswith("FAIL")


def test_every_answer_string_is_found_on_a_listed_page(rows, source_pages):
    for r in rows:
        if not r.get("answer_any"):
            continue  # Q8 and Q10 have no short answer string
        found = any(contains_answer(source_pages[p], r["answer_any"]) for p in r["source_pages"])
        assert found, r["id"]


def test_every_answer_span_is_verbatim_on_exactly_the_pages_listed(rows, source_pages):
    for r in rows:
        if r.get("answer_span"):
            listed = {p: source_pages[p] for p in r["source_pages"]}
            got = check_span(
                r["answer_span"], {"listed": listed, "all": source_pages}, r["answer_any"]
            )
            assert got == "ok", (r["id"], got)
            assert normalize(r["answer_span"]) in normalize(source_pages[r["source_pages"][0]])
