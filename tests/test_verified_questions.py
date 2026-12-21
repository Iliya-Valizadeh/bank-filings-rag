"""The verified question bank: structure always, and quotes on pages when the PDFs exist."""

import pytest

from eval import verified
from eval.sources import load_sources, pdf_path

ENTRIES = verified.load()
SOURCES = load_sources()
REQUIRED = {
    "id",
    "source",
    "question",
    "answer",
    "answer_type",
    "quote",
    "page",
    "also_on_pages",
    "split",
    "origin",
    "auto_verified",
    "human_reviewed",
}


def test_every_entry_has_every_field_and_a_known_source():
    for e in ENTRIES:
        assert REQUIRED <= set(e), e["id"]
        assert e["source"] in SOURCES
        assert e["split"] in ("dev", "test")
        assert e["answer_type"] in ("numeric", "text")
        assert isinstance(e["auto_verified"], bool) and isinstance(e["human_reviewed"], bool)


def test_ids_and_questions_are_unique():
    ids = [e["id"] for e in ENTRIES]
    assert len(ids) == len(set(ids))
    qs = [(e["source"], e["question"].lower()) for e in ENTRIES]
    assert len(qs) == len(set(qs))


def test_pages_are_inside_the_report():
    for e in ENTRIES:
        n = SOURCES[e["source"]]["pages"]
        assert all(1 <= p <= n for p in verified.gold_pages(e)), e["id"]


def test_only_the_twelve_hand_checked_questions_are_human_reviewed():
    reviewed = [e for e in ENTRIES if e["human_reviewed"]]
    assert len(reviewed) == 12
    assert all(e["origin"] == "original_30" and e["source"] == "rbc" for e in reviewed)


def test_the_old_answer_key_is_dev_and_test_has_only_new_questions():
    assert all(e["split"] == "dev" for e in ENTRIES if e["origin"] != "drafted")
    assert any(e["split"] == "test" for e in ENTRIES)


def test_quotes_are_the_right_length():
    for e in ENTRIES:
        if e["auto_verified"]:
            assert verified.QUOTE_MIN <= len(" ".join(e["quote"].split())) <= verified.QUOTE_MAX


def test_at_least_150_auto_verified_questions():
    assert sum(e["auto_verified"] for e in ENTRIES) >= 150


@pytest.mark.skipif(
    not all(pdf_path(s).exists() for s in SOURCES.values()),
    reason="needs the report PDFs: python -m eval.sources fetch",
)
def test_every_auto_verified_quote_is_on_its_page():
    bad = verified.check_all(ENTRIES)
    assert not bad, bad[:5]


def test_check_entry_finds_a_quote_and_names_the_failure():
    texts = {3: "The CET1   ratio was 13.2% at year end, up from last year."}
    ok = {"quote": "CET1 ratio was 13.2% at year end", "page": 3}
    assert verified.check_entry(ok, texts) == "ok"
    assert "not on page 3" in verified.check_entry(
        {**ok, "quote": "CET1 ratio was 14.9% at end"}, texts
    )
    assert "not in the report" in verified.check_entry({**ok, "page": 9}, texts)
    assert "characters" in verified.check_entry({**ok, "quote": "short"}, texts)


def test_pages_with_quote_lists_every_page():
    texts = {1: "alpha beta gamma delta epsilon", 2: "x", 3: "Alpha  Beta gamma delta epsilon"}
    assert verified.pages_with_quote("alpha beta gamma delta epsilon", texts) == [1, 3]


def test_gold_pages_merges_page_and_also_on_pages():
    assert verified.gold_pages({"page": 5, "also_on_pages": [2, 5]}) == [2, 5]
    assert verified.gold_pages({"page": 5}) == [5]


def test_check_all_and_refresh_use_the_page_text(monkeypatch):
    texts = {4: "Net income was $16,240 million for the year in total."}
    monkeypatch.setattr(verified, "load_sources", lambda: {"rbc": {}})
    monkeypatch.setattr(verified, "page_texts", lambda sid, s: texts)
    good = {
        "id": "a",
        "source": "rbc",
        "page": 4,
        "auto_verified": True,
        "quote": "Net income was $16,240 million for the year",
    }
    bad = {**good, "id": "b", "quote": "Net income was $99,999 million for the year"}
    assert verified.check_all([good, bad]) == [("b", "quote is not on page 4")]
    out = verified.refresh([dict(good, auto_verified=False), dict(bad)])
    assert [e["auto_verified"] for e in out] == [True, False]


def test_save_and_load_round_trip(tmp_path):
    e = {k: "x" for k in verified.FIELDS}
    e.update(page=1, also_on_pages=[], auto_verified=True, human_reviewed=False)
    p = tmp_path / "v.yaml"
    verified.save([e], p, header="# note\n")
    assert verified.load(p) == [e]
