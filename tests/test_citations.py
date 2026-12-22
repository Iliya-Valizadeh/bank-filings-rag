import pytest

from bank_filings_rag.citations import (
    check_citations,
    cited_pages_in,
    figures_in,
    is_refusal,
)

CHUNKS = [
    {"page": 23, "text": "Net income $ 16,240 $ 14,612\nTotal assets $ 2,171,582"},
    {"page": 21, "text": "CET1 ratio of 13.2%\nReturn on equity 14.4%"},
]


@pytest.mark.parametrize(
    ("answer", "pages"),
    [
        ("Net income was $16,240 million (p. 23).", [23]),
        ("It was 13.2% (p. 21) and ROE was 14.4% (p. 21).", [21]),
        ("Both pages agree (pp. 21, 23).", [21, 23]),
        ("Spans two pages (p. 21-23).", [21, 22, 23]),
        ("Spans two pages (pp. 21–23).", [21, 22, 23]),
        ("Echoes the prompt label [p. 7].", [7]),
        ("PP. 5 in capitals (P. 5).", [5]),
        ("No citation here, and (see the 2024 report) is not one.", []),
        ("A page number in prose, page 23, is not a citation.", []),
    ],
)
def test_cited_pages_in(answer, pages):
    assert cited_pages_in(answer) == pages


def test_a_very_wide_range_is_read_as_its_two_ends():
    assert cited_pages_in("(pp. 3-200)") == [3, 200]


def test_figures_skip_small_counts_and_years():
    assert figures_in("In 2024 there were 3 segments, 98,000 staff and 13.2% CET1.") == [
        "98,000",
        "13.2",
    ]


def test_good_answer_passes():
    answer = "Net income was $16,240 million (p. 23). The CET1 ratio was 13.2% (p. 21)."
    res = check_citations(answer, CHUNKS)
    assert res["status"] == "ok"
    assert res["answer_pages"] == [21, 23]


def test_citing_a_page_that_was_not_retrieved_fails():
    res = check_citations("Net income was $16,240 million (p. 99).", CHUNKS)
    assert res["status"] == "bad_page"
    assert res["bad_pages"] == [99]


def test_a_figure_that_is_not_on_the_cited_page_fails():
    # 13.2% is on page 21, but the answer cites page 23.
    res = check_citations("The CET1 ratio was 13.2% (p. 23).", CHUNKS)
    assert res["status"] == "bad_figure"
    assert res["bad_figures"] == ["13.2"]


def test_an_invented_figure_fails_even_with_a_valid_citation():
    res = check_citations("Net income was $17,000 million (p. 23).", CHUNKS)
    assert res["status"] == "bad_figure"
    assert res["bad_figures"] == ["17,000"]


def test_a_figure_does_not_match_inside_a_longer_number():
    chunks = [{"page": 1, "text": "ROE was 14.4% and assets were 114 billion"}]
    assert check_citations("ROE was 14% (p. 1).", chunks)["status"] == "bad_figure"
    assert check_citations("Assets were 14 billion (p. 1).", chunks)["status"] == "bad_figure"
    assert check_citations("ROE was 14.4% (p. 1).", chunks)["status"] == "ok"


def test_commas_in_figures_do_not_matter():
    chunks = [{"page": 1, "text": "Total assets 2171582"}]
    assert check_citations("Assets were $2,171,582 million (p. 1).", chunks)["status"] == "ok"


def test_an_answer_with_no_citation_fails_and_names_unsupported_figures():
    res = check_citations("Net income was $16,240 million.", CHUNKS)
    assert res["status"] == "no_citation"
    assert res["bad_figures"] == []
    res = check_citations("Net income was $99,999 million.", CHUNKS)
    assert res["bad_figures"] == ["99,999"]


def test_a_sentence_with_a_figure_and_no_citation_is_flagged():
    answer = "Net income was $16,240 million (p. 23). Total assets were $2,171,582 million."
    res = check_citations(answer, CHUNKS)
    assert res["status"] == "uncited_claim"
    assert res["uncited_sentences"] == ["Total assets were $2,171,582 million."]


def test_a_citation_placed_after_the_full_stop_still_covers_its_sentence():
    res = check_citations("Net income was $16,240 million. (p. 23)", CHUNKS)
    assert res["status"] == "ok"


def test_refusal_is_not_a_citation_failure():
    from bank_filings_rag.generate import REFUSAL

    assert is_refusal(REFUSAL)
    assert check_citations(REFUSAL, [])["status"] == "refusal"
    assert check_citations("The excerpts do not contain this.", CHUNKS)["status"] == "refusal"


def test_a_refusal_phrase_next_to_a_citation_is_still_checked():
    res = check_citations("The excerpts do not contain the dividend, but see (p. 99).", CHUNKS)
    assert res["status"] == "bad_page"


def test_a_page_split_into_several_chunks_is_pooled():
    chunks = [{"page": 5, "text": "Net income 16,240"}, {"page": 5, "text": "ROE 14.4%"}]
    assert check_citations("Net income 16,240 and ROE 14.4% (p. 5).", chunks)["status"] == "ok"


def test_a_figure_must_appear_on_the_page_cited_in_its_own_sentence():
    # 13.2 is on page 21, not page 23; citing page 21 in another sentence must not hide that.
    answer = "Net income was $13.2 million (p. 23). The CET1 ratio was 13.2% (p. 21)."
    res = check_citations(answer, CHUNKS)
    assert res["status"] == "bad_figure"
    assert res["bad_figures"] == ["13.2"]
