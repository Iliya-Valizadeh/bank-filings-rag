"""Answer generation with page-level citations (free-tier Gemini, google-genai SDK).

Fail-closed: if no API key, returns the retrieved evidence so the pipeline is still
demonstrable and testable without spending anything.
"""

from __future__ import annotations

from .citations import check_citations, cited_pages_in
from .config import GEMINI_API_KEY, GEMINI_MODEL

SYSTEM = (
    "You answer questions about a bank's annual report using ONLY the provided excerpts. "
    "Cite the page number(s) in parentheses after each claim, e.g. (p. 42). "
    "If the excerpts do not contain the answer, say so and do not guess."
)


def build_prompt(question: str, chunks: list[dict]) -> str:
    ctx = "\n\n".join(f"[p. {c['page']}] {c['text']}" for c in chunks)
    return f"{SYSTEM}\n\nEXCERPTS:\n{ctx}\n\nQUESTION: {question}\n\nANSWER (with page citations):"


REFUSAL = "The retrieved pages do not contain enough to answer this question."


NOT_CHECKED = {"status": "not_checked", "answer_pages": [], "bad_pages": [], "bad_figures": []}


def answer(question: str, chunks: list[dict]) -> dict:
    """Return the answer plus two page lists that mean different things.

    `cited_pages` is every page that was retrieved and sent to the model. `answer_pages`
    is the pages the answer itself cites, read back out of its text, and `citation_check`
    says whether those citations hold up (see citations.py). Without a model call the
    last two are empty.
    """
    # Nothing retrieved (or only empty text): refuse without calling the model at all,
    # so it has no chance to answer from memory.
    chunks = [c for c in chunks if c.get("text", "").strip()]
    if not chunks:
        return {
            "answer": REFUSAL,
            "cited_pages": [],
            "answer_pages": [],
            "citation_check": check_citations(REFUSAL, []),
            "chunks": [],
            "llm": False,
        }
    prompt = build_prompt(question, chunks)
    cited_pages = sorted({c["page"] for c in chunks})
    if not GEMINI_API_KEY:
        return {
            "answer": "[no API key, showing retrieved evidence only]",
            "cited_pages": cited_pages,
            "answer_pages": [],
            "citation_check": NOT_CHECKED,
            "chunks": chunks,
            "llm": False,
        }
    from google import genai

    client = genai.Client(api_key=GEMINI_API_KEY)
    resp = client.models.generate_content(model=GEMINI_MODEL, contents=prompt)
    text = resp.text or ""
    return {
        "answer": text,
        "cited_pages": cited_pages,
        "answer_pages": cited_pages_in(text),
        "citation_check": check_citations(text, chunks),
        "chunks": chunks,
        "llm": True,
    }
