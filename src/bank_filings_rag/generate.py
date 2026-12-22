"""Answer generation with page-level citations (free-tier Gemini, google-genai SDK).

Fail-closed: if no API key, returns the retrieved evidence so the pipeline is still
demonstrable and testable without spending anything.
"""

from __future__ import annotations

from .citations import check_citations, cited_pages_in
from .config import GEMINI_API_KEY, GEMINI_MODEL

SYSTEM = (
    "You answer questions about a bank's annual report using ONLY the provided excerpts. "
    "Copy figures and units verbatim from the page (do not round or rescale millions to "
    "billions unless both forms appear on that page). "
    "Cite the page number(s) in parentheses after each claim, e.g. (p. 42). "
    "Answer concisely in one or two sentences. "
    "If the excerpts do not contain the answer, say so and do not guess."
)


def build_prompt(question: str, chunks: list[dict]) -> str:
    ctx = "\n\n".join(f"[p. {c['page']}] {c['text']}" for c in chunks)
    return f"{SYSTEM}\n\nEXCERPTS:\n{ctx}\n\nQUESTION: {question}\n\nANSWER (with page citations):"


def build_repair_prompt(question: str, chunks: list[dict], draft: str, check: dict) -> str:
    """Prompt asking the model to fix a draft whose numbers or citations failed verification."""
    issues = []
    if check.get("bad_pages"):
        issues.append(f"cited pages not in excerpts: {check['bad_pages']}")
    if check.get("bad_figures"):
        issues.append(f"figures not found verbatim on the cited page: {check['bad_figures']}")
    if check.get("uncited_sentences"):
        issues.append("at least one sentence with a figure had no (p. N) citation")
    if check.get("status") == "no_citation":
        issues.append("missing (p. N) page citation")
    detail = "; ".join(issues) or check.get("status", "citation error")
    return (
        f"{build_prompt(question, chunks)}\n\n"
        f"PREVIOUS DRAFT:\n{draft}\n\n"
        f"PROBLEM: {detail}. Rewrite the answer so every number appears verbatim on the exact "
        "page cited in its sentence, and every sentence with a figure cites (p. N). "
        "If the excerpts do not contain the answer, state that they do not contain it."
    )


REFUSAL = "The retrieved pages do not contain enough to answer this question."


NOT_CHECKED = {"status": "not_checked", "answer_pages": [], "bad_pages": [], "bad_figures": []}


def answer(question: str, chunks: list[dict], max_repairs: int = 0) -> dict:
    """Return the answer plus two page lists that mean different things.

    `cited_pages` is every page that was retrieved and sent to the model. `answer_pages`
    is the pages the answer itself cites, read back out of its text, and `citation_check`
    says whether those citations hold up (see citations.py). Without a model call the
    last two are empty. When `max_repairs > 0`, a reply that fails the number or citation
    check gets up to `max_repairs` rewrite attempts against the same excerpts.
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
    check = check_citations(text, chunks)
    repaired = False
    for _ in range(max_repairs):
        if check["status"] in ("ok", "refusal"):
            break
        fix_prompt = build_repair_prompt(question, chunks, text, check)
        fix_resp = client.models.generate_content(model=GEMINI_MODEL, contents=fix_prompt)
        text = fix_resp.text or ""
        check = check_citations(text, chunks)
        repaired = True
    return {
        "answer": text,
        "cited_pages": cited_pages,
        "answer_pages": cited_pages_in(text),
        "citation_check": check,
        "chunks": chunks,
        "llm": True,
        "repaired": repaired,
    }
