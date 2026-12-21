"""Draft candidate questions from sampled report pages with an LLM, then keep only those
whose quote is on the page.

  python -m eval.draft_questions --source td --pages 60 --seed 20261221

The model sees one page at a time and proposes up to 2 questions, each with a short answer
and a quote copied from the page. The model's output is never trusted: `keep_candidate`
drops any question whose quote is not found on the page after whitespace and case
normalization, or whose numeric answer is not in the quote. Drafts are appended to
eval/drafts/<source>.jsonl, one line per page, so a stopped run can resume.
"""

from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

from eval import llm
from eval.metrics import normalize
from eval.sources import load_sources, page_texts

DRAFTS = Path(__file__).parent / "drafts"
MIN_CHARS = 1500
MAX_PAGE_CHARS = 7000
QUOTE_MIN, QUOTE_MAX = 40, 300

PROMPT = """You write test questions for a search system over {title}. Below is the text of one \
page (PDF page {page}).

Write up to 2 questions that this page answers and that a reader could ask without seeing the \
page. Rules:
- Each question must name the bank ({bank}), and the fiscal year or period, and the exact \
metric, segment or business it is about, so only one figure or fact answers it.
- Prefer questions with a number as the answer (a ratio, a dollar amount, a count, a date). \
At most one question may have a text answer.
- Prefer facts stated in a sentence or a labelled highlight. Skip table rows whose columns
  you cannot name from the page, and anything that needs the reader to guess a column.
- Do not ask about page layout, headings or the table of contents.
- "answer" is short (under 25 words).
- "quote" must be copied character for character from the page text below: one contiguous \
piece of 40 to 300 characters that contains the answer. Do not fix spacing or typos.
- If the page has no clean fact, return [].

Reply with JSON only: [{{"question": "...", "answer": "...", "quote": "...", \
"answer_type": "numeric" or "text"}}]

PAGE TEXT:
{text}
"""


def numbers(text: str) -> list[str]:
    """Digit strings in a text, with thousands commas kept: '16,240', '13.2', '2024'."""
    return re.findall(r"\d[\d,]*(?:\.\d+)?", text)


def keep_candidate(cand: dict, page_text: str) -> str:
    """'ok', or the reason a drafted question is dropped."""
    for key in ("question", "answer", "quote"):
        if not isinstance(cand.get(key), str) or not cand[key].strip():
            return f"missing {key}"
    quote = normalize(cand["quote"])
    if not QUOTE_MIN <= len(quote) <= QUOTE_MAX:
        return "quote length"
    if quote not in normalize(page_text):
        return "quote not on page"
    if cand.get("answer_type") == "numeric":
        nums = numbers(cand["answer"])
        if not nums or not all(n.rstrip(",.") in cand["quote"] for n in nums):
            return "numeric answer not in quote"
    return "ok"


def eligible_pages(texts: dict[int, str]) -> list[int]:
    return sorted(p for p, t in texts.items() if len(t) >= MIN_CHARS and p > 5)


def sample(texts: dict[int, str], n: int, seed: int, skip: set[int]) -> list[int]:
    pool = [p for p in eligible_pages(texts) if p not in skip]
    random.Random(seed).shuffle(pool)
    return sorted(pool[:n])


def draft_page(source_id: str, source: dict, page: int, text: str) -> list[dict]:
    reply = llm.ask(
        PROMPT.format(
            title=source["title"], bank=source["bank"], page=page, text=text[:MAX_PAGE_CHARS]
        )
    )
    items = llm.parse_json(reply)
    if not isinstance(items, list):
        return []
    out = []
    for c in items:
        if isinstance(c, dict) and keep_candidate(c, text) == "ok":
            out.append(
                {
                    "source": source_id,
                    "page": page,
                    "question": c["question"].strip(),
                    "answer": c["answer"].strip(),
                    "quote": " ".join(c["quote"].split()),
                    "answer_type": c.get("answer_type", "text"),
                }
            )
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--pages", type=int, required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument(
        "--skip-pages", default="", help="comma list of pages that already have questions"
    )
    a = ap.parse_args()
    sources = load_sources()
    source = sources[a.source]
    texts = page_texts(a.source, source)
    skip = {int(x) for x in a.skip_pages.split(",") if x}
    DRAFTS.mkdir(exist_ok=True)
    out = DRAFTS / f"{a.source}.jsonl"
    done = set()
    if out.exists():
        done = {json.loads(line)["page"] for line in out.read_text("utf-8").splitlines() if line}
    todo = [p for p in sample(texts, a.pages, a.seed, skip) if p not in done]
    print(f"{len(todo)} pages to draft", flush=True)
    for page in todo:
        try:
            cands = draft_page(a.source, source, page, texts[page])
        except Exception as e:  # keep going: one bad page must not stop a long run
            print(f"page {page}: {type(e).__name__} {str(e)[:80]}", flush=True)
            continue
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"page": page, "model": llm.MODEL, "cands": cands}) + "\n")
        print(f"page {page}: kept {len(cands)}", flush=True)


if __name__ == "__main__":
    main()
