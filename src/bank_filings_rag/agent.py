"""A small agent loop on top of the retriever.

The plain pipeline searches once with the question as typed. Here a language model sees
what the first search found and decides: search again with a better query, or answer.
It gets at most `max_steps` searches, counting the first one. Every answer is read back
through citations.py. An answer that cites a page it was never shown, or states a figure
that is not on a cited page, is replaced by the refusal text. The rejected text is kept
in the result.

The model runs locally through Ollama (default `qwen3.5:4b`), so no key is needed and no
page leaves the machine. Pass any function `llm(prompt) -> str` to use another model or a
scripted one in tests.

What this does not show: that the loop beats a single search. It was run on a made up
filing and tested with a scripted model, not scored on the 30 question answer key.
"""

from __future__ import annotations

import json
import re
import urllib.request
from collections.abc import Callable

from .citations import check_citations
from .generate import REFUSAL
from .retrieve import retrieve

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "qwen3.5:4b"

INSTRUCTIONS = (
    "You answer questions about a bank's annual report using ONLY the excerpts below. "
    "Reply with one JSON object and nothing else. "
    'To look for more, reply {"action": "search", "query": "<short search words>"}. '
    'To answer, reply {"action": "answer", "text": "<answer>"} and cite the page after each '
    "claim like (p. 42). If the excerpts do not contain the answer, answer with: "
    f'"{REFUSAL}"'
)


def ollama_llm(
    model: str = OLLAMA_MODEL, url: str = OLLAMA_URL, timeout: int = 300
) -> Callable[[str], str]:
    def call(prompt: str) -> str:
        body = json.dumps(
            {
                "model": model,
                "prompt": prompt,
                "stream": False,
                "think": False,
                "format": "json",
                "options": {"temperature": 0},
            }
        ).encode()
        req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (local URL)
            return json.loads(r.read())["response"]

    return call


def gemini_llm() -> Callable[[str], str]:
    """The hosted Gemini model the plain pipeline already uses. Needs GEMINI_API_KEY, and
    the excerpts in each prompt leave the machine."""
    from google import genai

    from .config import GEMINI_API_KEY, GEMINI_MODEL

    if not GEMINI_API_KEY:
        raise RuntimeError("Set GEMINI_API_KEY to use Gemini (free key from Google AI Studio).")
    client = genai.Client(api_key=GEMINI_API_KEY)

    def call(prompt: str) -> str:
        resp = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config={"response_mime_type": "application/json", "temperature": 0},
        )
        return resp.text or ""

    return call


def parse_action(text: str) -> dict:
    """Read the model's JSON reply. Anything that is not a valid action becomes an error."""
    m = re.search(r"\{.*\}", text, re.DOTALL)
    try:
        obj = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        obj = {}
    if obj.get("action") == "search" and str(obj.get("query", "")).strip():
        return {"action": "search", "query": str(obj["query"]).strip()}
    if obj.get("action") == "answer" and str(obj.get("text", "")).strip():
        return {"action": "answer", "text": str(obj["text"]).strip()}
    return {"action": "error"}


def _add(seen: dict, hits: list[dict]) -> list[int]:
    for h in hits:
        seen.setdefault((h["page"], h["text"]), h)
    return sorted({h["page"] for h in hits})


def _prompt(question: str, seen: dict, steps_left: int) -> str:
    ctx = "\n\n".join(f"[p. {h['page']}] {h['text']}" for h in seen.values())
    last = (
        "This is your last step, so you must answer."
        if steps_left <= 0
        else (f"You can search {steps_left} more time(s).")
    )
    return f"{INSTRUCTIONS}\n\nEXCERPTS:\n{ctx}\n\nQUESTION: {question}\n{last}\nJSON:"


def run_agent(
    index, question: str, llm: Callable[[str], str], k: int = 4, max_steps: int = 3
) -> dict:
    seen: dict = {}
    steps = [
        {"action": "search", "query": question, "pages": _add(seen, retrieve(index, question, k=k))}
    ]
    text = REFUSAL
    for step in range(max_steps):
        act = parse_action(llm(_prompt(question, seen, max_steps - 1 - step)))
        if act["action"] == "search" and step < max_steps - 1:
            pages = _add(seen, retrieve(index, act["query"], k=k))
            steps.append({"action": "search", "query": act["query"], "pages": pages})
            continue
        if act["action"] == "answer":
            text = act["text"]
            steps.append({"action": "answer"})
        else:  # invalid reply, or still searching on the last step: fail closed
            steps.append({"action": "no_answer"})
        break
    chunks = list(seen.values())
    check = check_citations(text, chunks)
    ok = check["status"] in ("ok", "refusal")
    return {
        "answer": text if ok else REFUSAL,
        "rejected_answer": None if ok else text,
        "citation_check": check,
        "steps": steps,
        "searches": sum(1 for s in steps if s["action"] == "search"),
        "chunks": chunks,
    }


def main() -> None:
    import argparse

    from . import chunking, ingest
    from .demo import DEMO_PDF
    from .retrieve import BM25Index

    ap = argparse.ArgumentParser(description="Ask the demo filing a question with the agent loop.")
    ap.add_argument("question")
    ap.add_argument("--model", default=OLLAMA_MODEL)
    a = ap.parse_args()
    index = BM25Index().build(chunking.whole_page(ingest.load_pages(DEMO_PDF, with_blocks=False)))
    out = run_agent(index, a.question, ollama_llm(a.model))
    print(
        json.dumps(
            {k: out[k] for k in ("answer", "rejected_answer", "steps", "searches")}, indent=2
        )
    )


if __name__ == "__main__":
    main()
