"""Build eval/verified_questions.yaml from the old answer key and the drafted questions.

Run once, then commit the file and the split before any tuning:

  python -m eval.build_verified

The split rule (docs/decisions/0009):
- The 66 questions from the old answer key are all dev. They were already used to score or
  tune the earlier setups, so none of them can be a fresh test.
- Each newly drafted question goes to test with probability 0.6 and to dev otherwise, by
  the SHA-256 of its id with a fixed salt, so the split does not depend on any result.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from eval import verified
from eval.draft_questions import numbers
from eval.metrics import normalize
from eval.sources import load_sources, page_texts

HERE = Path(__file__).parent
GOLD = HERE / "gold_qa.jsonl"
DRAFTS = HERE / "drafts"
SALT = "bank-filings-rag-split-2026-12-21"
TEST_SHARE = 0.6

# Q8 and Q10 have no short answer string, so their quotes are chosen by hand.
MANUAL_QUOTES = {
    8: (
        23,
        "Personal Banking (5) $ 5,921 $ 5,418 $ 503 9.3% Commercial Banking (5) 2,818 2,582 236 "
        "9.1% Wealth Management (5) 3,422 2,693 729 27.1% Insurance 729 549 180 32.8%",
    ),
    10: (
        66,
        "An important component of our risk management approach is to seek to ensure that top "
        "and emerging risks, as they evolve, are identified, managed and incorporated",
    ),
}

HEADER = (
    "# The verified question bank. Built by `python -m eval.build_verified`.\n"
    "# auto_verified: a script found the quote on the stated page. human_reviewed: Iliya\n"
    "# checked the answer on the page himself (only the 12 hand-checked questions; he has read\n"
    "# all 30 original questions). Neither flag proves the answer is right.\n"
    "# See eval/verified.py.\n"
)


def split_of(entry_id: str) -> str:
    h = int(hashlib.sha256((SALT + entry_id).encode()).hexdigest(), 16) % 1000
    return "test" if h < TEST_SHARE * 1000 else "dev"


def window(text: str, needle: str, width: int = 110) -> str | None:
    """A readable piece of the page around the first (case-blind) match of the needle."""
    flat = " ".join(text.split())
    m = re.search(re.escape(needle), flat, flags=re.I)
    if not m:
        return None
    lo, hi = max(0, m.start() - width), min(len(flat), m.end() + width)
    piece = flat[lo:hi]
    if lo > 0:
        piece = piece.split(" ", 1)[-1]
    if hi < len(flat):
        piece = piece.rsplit(" ", 1)[0]
    return piece


def legacy_entries(texts: dict[int, str]) -> list[dict]:
    out = []
    for line in GOLD.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        pages = list(r["source_pages"])
        quote = r.get("evidence_quote") or r.get("answer_span")
        page = r.get("evidence_page") or pages[0]
        if r["id"] in MANUAL_QUOTES:
            page, quote = MANUAL_QUOTES[r["id"]]
        if not quote:
            for p in pages:
                for a in r.get("answer_any") or []:
                    quote = window(texts[p], a)
                    if quote:
                        page = p
                        break
                if quote:
                    break
        numeric = bool(r.get("answer_any")) and all(
            any(c.isdigit() for c in a) for a in r["answer_any"]
        )
        found = verified.pages_with_quote(quote or "", texts) if quote else []
        out.append(
            {
                "id": f"L{r['id']:03d}",
                "source": "rbc",
                "question": r["question"],
                "answer": r["answer"],
                "answer_type": "numeric" if numeric else "text",
                "quote": quote or "",
                "page": page,
                "also_on_pages": sorted({*pages, *found} - {page}),
                "split": "dev",
                "origin": "original_30" if r["id"] <= 30 else "dev_36",
                "auto_verified": False,
                "human_reviewed": r.get("verified_by") == "hand",
            }
        )
    return out


def drafted_entries(all_texts: dict[str, dict[int, str]], taken: set[str]) -> list[dict]:
    out = []
    for path in sorted(DRAFTS.glob("*.jsonl")):
        seen_q: set[str] = set()
        for line in path.read_text(encoding="utf-8").splitlines():
            for c in json.loads(line)["cands"]:
                qn = normalize(c["question"])
                key = normalize(c["quote"])
                if qn in seen_q or key in taken:
                    continue
                seen_q.add(qn)
                taken.add(key)
                texts = all_texts[c["source"]]
                found = verified.pages_with_quote(c["quote"], texts)
                if c["page"] not in found:
                    continue
                if c["answer_type"] == "numeric" and not numbers(c["answer"]):
                    continue
                out.append(
                    {
                        "source": c["source"],
                        "question": c["question"],
                        "answer": c["answer"],
                        "answer_type": c["answer_type"],
                        "quote": c["quote"],
                        "page": c["page"],
                        "also_on_pages": [p for p in found if p != c["page"]],
                        "origin": "drafted",
                        "auto_verified": False,
                        "human_reviewed": False,
                    }
                )
    for i, e in enumerate(out, start=1):
        e["id"] = f"N{i:03d}"
        e["split"] = split_of(e["id"])
    return out


def main() -> None:
    sources = load_sources()
    texts = {sid: page_texts(sid, s) for sid, s in sources.items()}
    legacy = legacy_entries(texts["rbc"])
    taken = {normalize(e["quote"]) for e in legacy if e["quote"]}
    entries = legacy + drafted_entries(texts, taken)
    verified.refresh(entries)
    # Order: ids in file order; the yaml keeps `also_on_pages` and flags as written.
    verified.save(entries, header=HEADER)
    n = len(entries)
    by: dict[tuple[str, str], int] = {}
    for e in entries:
        by[(e["source"], e["split"])] = by.get((e["source"], e["split"]), 0) + 1
    print(n, "entries;", sum(e["auto_verified"] for e in entries), "auto_verified;", by)


if __name__ == "__main__":
    main()
