from bank_filings_rag import generate


def test_empty_context_refuses_without_calling_the_model(monkeypatch):
    # A key is set, so the only thing stopping a model call is the refusal path.
    monkeypatch.setattr(generate, "GEMINI_API_KEY", "set-but-must-not-be-used")

    def fail(*_, **__):
        raise AssertionError("the model must not be called with no context")

    import google.genai

    monkeypatch.setattr(google.genai, "Client", fail)
    for chunks in ([], [{"page": 3, "text": "   "}]):
        res = generate.answer("What was net income?", chunks)
        assert res["answer"] == generate.REFUSAL
        assert res["llm"] is False and res["cited_pages"] == []


def test_without_api_key_returns_evidence_and_pages(monkeypatch):
    monkeypatch.setattr(generate, "GEMINI_API_KEY", "")
    chunks = [{"page": 23, "text": "Net income 16,240"}, {"page": 7, "text": "$16.2 billion"}]
    res = generate.answer("What was net income?", chunks)
    assert res["llm"] is False
    assert res["cited_pages"] == [7, 23]


def test_prompt_labels_every_excerpt_with_its_page():
    prompt = generate.build_prompt("q", [{"page": 5, "text": "a"}, {"page": 9, "text": "b"}])
    assert "[p. 5] a" in prompt and "[p. 9] b" in prompt
    assert "do not guess" in prompt


class _FakeClient:
    """Stands in for google.genai.Client. Returns a fixed reply and counts the calls."""

    calls = 0
    reply = ""

    def __init__(self, **_):
        self.models = self

    def generate_content(self, model, contents):
        type(self).calls += 1

        class Resp:
            text = type(self).reply

        return Resp()


def _with_model_reply(monkeypatch, reply):
    import google.genai

    _FakeClient.calls, _FakeClient.reply = 0, reply
    monkeypatch.setattr(generate, "GEMINI_API_KEY", "fake-key-for-the-test")
    monkeypatch.setattr(google.genai, "Client", _FakeClient)


CHUNKS = [{"page": 23, "text": "Net income $ 16,240"}, {"page": 7, "text": "$16.2 billion"}]


def test_a_model_answer_is_checked_against_the_retrieved_pages(monkeypatch):
    _with_model_reply(monkeypatch, "Net income was $16,240 million (p. 23).")
    res = generate.answer("What was net income?", CHUNKS)
    assert _FakeClient.calls == 1 and res["llm"] is True
    assert res["cited_pages"] == [7, 23]  # what was retrieved
    assert res["answer_pages"] == [23]  # what the answer itself cites
    assert res["citation_check"]["status"] == "ok"


def test_a_model_answer_citing_an_unretrieved_page_is_flagged(monkeypatch):
    _with_model_reply(monkeypatch, "Net income was $16,240 million (p. 150).")
    res = generate.answer("What was net income?", CHUNKS)
    assert res["answer_pages"] == [150]
    assert res["citation_check"]["status"] == "bad_page"
    assert res["citation_check"]["bad_pages"] == [150]


def test_an_empty_model_reply_is_flagged_not_a_crash(monkeypatch):
    _with_model_reply(monkeypatch, None)
    res = generate.answer("What was net income?", CHUNKS)
    assert res["answer"] == ""
    assert res["citation_check"]["status"] == "no_citation"


def test_refusal_and_no_key_paths_carry_a_citation_check(monkeypatch):
    monkeypatch.setattr(generate, "GEMINI_API_KEY", "")
    assert generate.answer("q", [])["citation_check"]["status"] == "refusal"
    res = generate.answer("q", CHUNKS)
    assert res["citation_check"]["status"] == "not_checked" and res["answer_pages"] == []


def test_repair_rewrites_a_bad_figure_answer_when_enabled(monkeypatch):
    import google.genai

    replies = iter(
        [
            "Net income was $17,000 million (p. 23).",
            "Net income was $16,240 million (p. 23).",
        ]
    )

    class _SeqClient:
        calls = 0

        def __init__(self, **_):
            self.models = self

        def generate_content(self, model, contents):
            type(self).calls += 1
            nxt = next(replies)

            class Resp:
                text = nxt

            return Resp()

    monkeypatch.setattr(generate, "GEMINI_API_KEY", "fake-key")
    monkeypatch.setattr(google.genai, "Client", _SeqClient)
    res = generate.answer("What was net income?", CHUNKS, max_repairs=1)
    assert _SeqClient.calls == 2 and res["repaired"] is True
    assert res["citation_check"]["status"] == "ok"
    assert "16,240" in res["answer"]


def test_build_repair_prompt_describes_each_citation_problem():
    p = generate.build_repair_prompt(
        "q",
        CHUNKS,
        "draft",
        {
            "status": "no_citation",
            "bad_pages": [99],
            "bad_figures": ["17,000"],
            "uncited_sentences": ["Net income was 17,000."],
        },
    )
    assert "99" in p and "17,000" in p and "no (p. N) citation" in p and "missing" in p
