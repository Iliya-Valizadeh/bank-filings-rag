import pytest

from bank_filings_rag import agent
from eval.agent_eval import contains_answer, exact_p, score


def test_exact_p_matches_known_mcnemar_values():
    assert exact_p(6, 1) == pytest.approx(0.125)
    assert exact_p(0, 0) == 1.0
    assert exact_p(3, 3) == 1.0
    assert exact_p(8, 2) == pytest.approx(0.109375)


def test_contains_answer_ignores_case_and_thousands_commas():
    assert contains_answer("Net income was $16240 million (p. 23)", ["16,240"])
    assert contains_answer("A record $16.2 Billion", ["16.2 billion"])
    assert not contains_answer("Net income rose", ["16,240"])
    assert not contains_answer("anything", [])


def _out(status, answer="x", rejected=None, pages=(1,), searches=1):
    return {
        "answer": answer,
        "rejected_answer": rejected,
        "citation_check": {"status": status},
        "searches": searches,
        "chunks": [{"page": p, "text": ""} for p in pages],
    }


def test_score_needs_a_clean_citation_and_the_answer_string():
    q = {"answer_any": ["16,240"], "source_pages": [23]}
    good = score(_out("ok", "It was 16,240 (p. 23)", pages=(23,)), q)
    assert good["correct"] and good["saw_gold_page"] and not good["rejected"]
    bad_cite = score(_out("bad_page", "refusal", rejected="It was 16,240 (p. 9)"), q)
    assert not bad_cite["correct"] and bad_cite["rejected"]
    refused = score(_out("refusal"), q)
    assert refused["refused"] and not refused["correct"]


def test_gemini_llm_fails_clearly_without_a_key(monkeypatch):
    pytest.importorskip("google.genai")
    monkeypatch.setattr("bank_filings_rag.config.GEMINI_API_KEY", "", raising=False)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        agent.gemini_llm()


def test_main_writes_the_report_with_a_scripted_model(tmp_path, monkeypatch):
    import json

    import eval.agent_eval as ae
    from bank_filings_rag.retrieve import BM25Index

    chunks = [
        {"page": 1, "text": "Net income was 16,240 million dollars."},
        {"page": 2, "text": "The CET1 ratio was 13.2 percent."},
    ]
    (tmp_path / "eval").mkdir()
    (tmp_path / "reports").mkdir()
    gold = [
        {"id": 1, "question": "What was net income?", "source_pages": [1], "answer_any": ["16,240"]}
    ]
    (tmp_path / "eval" / "gold_qa.jsonl").write_text(json.dumps(gold[0]) + "\n")
    monkeypatch.setattr(ae, "ROOT", tmp_path)
    monkeypatch.setattr(ae.ingest, "load_pages", lambda *a, **k: [])
    monkeypatch.setattr(ae.chunking, "fixed_words", lambda pages: chunks)
    monkeypatch.setattr(ae, "build_index", lambda kind, ch, model: BM25Index().build(ch))
    reply = '{"action": "answer", "text": "Net income was 16,240 million (p. 1)."}'
    monkeypatch.setattr(ae, "ollama_llm", lambda: lambda prompt: reply)
    ae.main()
    res = json.loads((tmp_path / "reports" / "agent_eval.json").read_text())
    assert res["correct_one"] == 1.0 and res["correct_loop"] == 1.0
    assert (
        "Agent loop against a single search" in (tmp_path / "reports" / "agent_eval.md").read_text()
    )
