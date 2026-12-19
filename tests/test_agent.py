import json

from bank_filings_rag.agent import parse_action, run_agent
from bank_filings_rag.generate import REFUSAL
from bank_filings_rag.retrieve import BM25Index

CHUNKS = [
    {"page": 1, "text": "Net income was 16,000 million dollars this year."},
    {"page": 2, "text": "The CET1 ratio was 13.2 percent at year end."},
    {"page": 3, "text": "Retail banking revenue was 20,000 million dollars."},
]


def index():
    return BM25Index().build(CHUNKS)


def scripted(*replies):
    it = iter(replies)
    return lambda prompt: next(it)


def act(**kw):
    return json.dumps(kw)


def test_parse_action_accepts_search_and_answer_and_rejects_junk():
    assert parse_action('noise {"action": "search", "query": "cet1"} noise')["query"] == "cet1"
    assert parse_action('{"action": "answer", "text": "x (p. 1)"}')["action"] == "answer"
    assert parse_action("not json")["action"] == "error"
    assert parse_action('{"action": "search", "query": " "}')["action"] == "error"
    assert parse_action('{"action": "dance"}')["action"] == "error"


def test_search_again_then_answer_with_a_valid_citation():
    llm = scripted(
        act(action="search", query="CET1 ratio"),
        act(action="answer", text="The CET1 ratio was 13.2 percent (p. 2)."),
    )
    out = run_agent(index(), "How strong is the capital position?", llm, k=1)
    assert out["answer"].startswith("The CET1 ratio")
    assert out["citation_check"]["status"] == "ok"
    assert out["searches"] == 2 and out["rejected_answer"] is None


def test_answer_citing_a_page_that_was_never_retrieved_is_rejected():
    llm = scripted(act(action="answer", text="Net income was 16,000 million (p. 9)."))
    out = run_agent(index(), "What was net income?", llm, k=1)
    assert out["answer"] == REFUSAL
    assert "p. 9" in out["rejected_answer"]
    assert out["citation_check"]["status"] == "bad_page"


def test_answer_with_an_invented_figure_is_rejected():
    llm = scripted(act(action="answer", text="Net income was 99,999 million (p. 1)."))
    out = run_agent(index(), "What was net income?", llm, k=1)
    assert out["answer"] == REFUSAL and out["citation_check"]["status"] == "bad_figure"


def test_bad_json_fails_closed_to_the_refusal():
    out = run_agent(index(), "What was net income?", scripted("I think it was a lot"), k=1)
    assert out["answer"] == REFUSAL and out["rejected_answer"] is None


def test_the_search_limit_forces_an_answer_step():
    llm = scripted(
        act(action="search", query="a"),
        act(action="search", query="b"),
        act(action="search", query="c"),
    )
    out = run_agent(index(), "What was net income?", llm, k=1, max_steps=3)
    assert out["searches"] == 3 and out["answer"] == REFUSAL
