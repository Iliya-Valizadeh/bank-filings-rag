"""The trusted router: slots, verified matching, abstaining and the bank guard."""

import numpy as np
import pytest

from bank_filings_rag import router
from bank_filings_rag.router import NOT_FOUND, Router, RouterConfig, slots

BANK = [
    {
        "id": "v1",
        "question": "What was RBC's CET1 ratio at October 31, 2024?",
        "answer": "13.2%",
        "quote": "CET1 ratio of 13.2%",
        "page": 21,
    },
    {
        "id": "v2",
        "question": "What was Wealth Management net income in fiscal 2024?",
        "answer": "$3,422 million",
        "quote": "Wealth Management 3,422",
        "page": 23,
    },
]


class FakeIndex:
    def __init__(self, hits):
        self.hits = hits
        self.calls = 0

    def search(self, query, k=5):
        self.calls += 1
        return self.hits[:k]


HITS = [{"page": 23, "text": "net income table"}, {"page": 21, "text": "capital"}]


def make(encoder, **cfg):
    conf = lambda q, h: 5.0 if "net income" in h["text"] else -5.0  # noqa: E731
    index = FakeIndex(HITS)
    r = Router(
        "rbc",
        BANK,
        encoder,
        index,
        confidence=conf,
        generate=lambda q, h: "written answer",
        config=RouterConfig(**{"sim_threshold": 0.6, "abstain_below": 0.0, **cfg}),
    )
    return r, index


def test_slots_keep_numbers_acronyms_and_names_but_not_the_first_word_or_bank():
    s = slots("What was RBC's CET1 ratio at October 31, 2024 in Capital Markets?")
    assert {"cet1", "october", "31", "2024", "capital", "markets"} <= s
    assert "what" not in s and "rbc" not in s


def test_exact_question_is_verified_with_its_quote_and_page(encoder):
    r, index = make(encoder)
    res = r.route(BANK[0]["question"])
    assert (res.route, res.answer, res.pages, res.quote) == (
        "verified",
        "13.2%",
        [21],
        "CET1 ratio of 13.2%",
    )
    assert index.calls == 0  # a verified answer needs no retrieval


def test_a_different_year_is_not_verified(encoder):
    r, _ = make(encoder)
    res = r.route("What was RBC's CET1 ratio at October 31, 2023?")
    assert res.route == "unverified"


def test_without_the_slot_rule_the_same_question_is_verified(encoder):
    r, _ = make(encoder, use_slots=False)
    assert r.route("What was RBC's CET1 ratio at October 31, 2023?").route == "verified"


def test_a_different_segment_is_not_verified(encoder):
    r, _ = make(encoder)
    res = r.route("What was Capital Markets net income in fiscal 2024?")
    assert res.route != "verified"


def test_unverified_route_returns_pages_as_citations_and_written_answer(encoder):
    r, _ = make(encoder)
    res = r.route("How is net income reported by segment?")
    assert res.route == "unverified"
    assert res.pages == [21, 23] and res.answer == "written answer"
    assert res.hits and res.confidence == 5.0


def test_low_confidence_abstains_with_not_found(encoder):
    r, _ = make(encoder, abstain_below=10.0)
    res = r.route("How is net income reported by segment?")
    assert (res.route, res.answer) == ("abstain", NOT_FOUND)


def test_no_hits_abstains(encoder):
    r = Router("rbc", BANK, encoder, FakeIndex([]))
    assert r.route("anything at all").route == "abstain"


def test_question_naming_another_bank_abstains_unless_the_guard_is_off(encoder):
    r, index = make(encoder)
    res = r.route("What was TD's CET1 ratio at October 31, 2024?")
    assert res.route == "abstain" and "another bank" in res.reason and index.calls == 0
    r2, _ = make(encoder, bank_guard=False)
    assert r2.route("What was TD's CET1 ratio at October 31, 2024?").route != "abstain"


def test_min_overlap_blocks_a_loose_match(encoder):
    r, _ = make(encoder, min_overlap=0.99, use_slots=False)
    assert r.route("RBC CET1 ratio October 31, 2024 what was").route == "unverified"


def test_empty_bank_goes_straight_to_retrieval(encoder):
    r = Router("rbc", [], encoder, FakeIndex(HITS))
    assert r.route("What was the CET1 ratio?").route == "unverified"


def test_banks_named_and_helpers():
    assert router.banks_named("What did Royal Bank earn, and TD?") == {"rbc", "td"}
    assert router.banks_named("What is the CET1 ratio?") == set()
    assert router.jaccard(frozenset(), frozenset()) == 1.0
    assert router.content_words("What was the net income?") == {"net", "income"}


def test_match_verified_reports_best_similarity_when_nothing_passes(encoder):
    cfg = RouterConfig(sim_threshold=0.99)
    vecs = np.asarray(encoder.encode([b["question"] for b in BANK]), "float32")
    q = np.asarray(encoder.encode(["unrelated words only"]), "float32")[0]
    entry, sim = router.match_verified("unrelated words only", q, BANK, vecs, cfg)
    assert entry is None and 0.0 <= sim < 0.99
    assert router.match_verified("x", q, [], np.zeros((0, 1), "float32"), cfg) == (None, 0.0)


@pytest.mark.parametrize("text", ["", "?", "2024"])
def test_slots_handles_odd_input(text):
    assert isinstance(slots(text), frozenset)


def test_same_meaning_check_can_block_a_close_match(encoder):
    q = "What was the CET1 ratio of RBC at October 31, 2024?"
    r, _ = make(encoder, nli_threshold=0.9)
    r.same_meaning = lambda a, b: 0.2
    assert r.route(q).route == "unverified"
    r.same_meaning = lambda a, b: 0.99
    assert r.route(q).route == "verified"


def test_make_same_meaning_takes_the_weaker_direction():
    class Model:
        def predict(self, pairs):
            return [[0.0, 5.0, 0.0], [0.0, 0.0, 5.0]]  # entails one way, neutral the other

    score = router.make_same_meaning(Model())
    assert 0.0 < score("a", "b") < 0.1


def test_structured_slots_canonicalize_acronyms_and_catch_metric_or_year_swaps():
    a = "What was RBC's Common Equity Tier 1 ratio for fiscal year 2024?"
    b = "What was RBC's CET1 ratio in FY24?"
    assert router.structured_slots(a) == router.structured_slots(b)
    assert router.structured_slots(a) != router.structured_slots(
        "What was RBC's CET1 ratio in FY23?"
    )
    assert router.structured_slots(
        "What was RBC's total revenue in 2024?"
    ) != router.structured_slots("What was RBC's total profit in 2024?")
    assert router.structured_slots(
        "What was BMO's net interest margin in 2024?"
    ) != router.structured_slots("What was BMO's net interest income in 2024?")


def test_has_negation_clash_catches_prefix_antonyms():
    assert router.has_negation_clash(
        "What were RBC's unencumbered liquid assets?",
        "What were RBC's encumbered liquid assets?",
    )
    assert not router.has_negation_clash(
        "What was RBC's net income in 2024?",
        "How much net income did RBC report in 2024?",
    )


def test_structured_slots_config_blocks_metric_swap_even_with_high_nli(encoder):
    bank = [
        {
            "id": "v1",
            "question": "What was RBC's total revenue in fiscal 2024?",
            "answer": "$57B",
            "quote": "revenue $57B",
            "page": 23,
        }
    ]
    r = Router(
        "rbc",
        bank,
        encoder,
        FakeIndex(HITS),
        config=RouterConfig(
            sim_threshold=0.0,
            use_slots=False,
            use_structured_slots=True,
            nli_threshold=0.5,
        ),
        same_meaning=lambda a, b: 0.99,
    )
    assert r.route("What was RBC's total profit in fiscal 2024?").route == "unverified"
    assert r.route("What was RBC's total revenue in FY24?").route == "verified"


def test_the_same_words_as_a_checked_question_skip_the_meaning_check(encoder):
    r, index = make(encoder, nli_threshold=0.965)
    r.same_meaning = lambda a, b: 0.9637  # what the real model gives a question against itself
    res = r.route("what was  RBC's CET1 ratio at October 31, 2024? ")
    assert (res.route, res.entry_id, res.pages, index.calls) == ("verified", "v1", [21], 0)
    assert r.route("What was RBC's CET1 ratio at October 31, 2023?").route != "verified"
