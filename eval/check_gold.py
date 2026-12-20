"""Script checks for the answer key. They catch wrong page numbers; they are not a reading.

Four checks, all on the pages each question proposes:

1. Answer text (all questions with `answer_any`): does the page's text contain one of
   the answer strings?
2. Label and figure together (questions with `check_label` and `check_figure`, i.e.
   11 to 30 and the audit sample): do a label (e.g. "Total PCL") and the figure (e.g.
   "3,232") appear in the same passage? A passage is one PyMuPDF layout block: a
   paragraph, a heading, or a table body. The result is "together" when they are in the
   same block and at most MAX_GAP characters apart, "same block, far apart" when the gap
   is larger, and "not together" otherwise. This rules out a page that has the figure
   somewhere unrelated to the question.
3. Evidence quote (questions with `evidence_quote`): the quote, after the whitespace
   and case normalization in eval.metrics.normalize, must be a verbatim piece of the
   stated page (`evidence_page`), be 40 to 300 characters long, and contain at least one
   `answer_any` string. This catches a quote that was retyped wrongly or moved to the
   wrong page. It does not read the page: the owner does that.

4. Answer span (questions with `answer_span`, the dev questions 45 and up): a verbatim
   piece of the page text that holds every answer string. It must be on every listed
   page, and the row must list every page that has it. The pytest suite repeats this
   check when the PDF is on disk (tests/test_gold_spans.py).

A question that passes the checks keeps "verified": false and "verified_by": "script" or
"quote" until the owner reads the page and sets "verified_by": "hand".

The new questions (kind "audit_sample") are picked from pages drawn with a fixed seed.
`eval/audit_sample.json` records the seed, the drawn order and the skipped pages. The
draw is recomputed from the PDF on every run and must match that record.

Run:  python -m eval.check_gold --pdf data/raw/rbc_2024.pdf
Writes eval/gold_check.md and eval/hand_check_audit.md. Exits with status 1 if any page
check, quote check or sample check fails.
"""

from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

from bank_filings_rag import ingest
from eval.metrics import contains_answer, normalize

GOLD = Path(__file__).parent / "gold_qa.jsonl"
AUDIT_SAMPLE = Path(__file__).parent / "audit_sample.json"
AUDIT_FILE = Path(__file__).parent / "hand_check_audit.md"
MAX_GAP = 200
QUOTE_MIN, QUOTE_MAX = 40, 300


def figure_pattern(figure: str) -> str:
    """Match a figure without matching inside a longer number: "729" must not match
    "1,729" or "7290". A figure that contains letters ("net-zero emissions by 2050") only
    gets the leading guard, because the PDF text often runs a footnote marker straight
    into the last word ("20503" is "2050" followed by footnote 3)."""
    core = re.escape(normalize(figure))
    lead = r"(?<![\d.,])"
    if re.search(r"[a-z]", figure, re.I):
        return lead + core
    return lead + core + r"(?!\d|[.,]\d)"


def label_figure_gap(blocks: list[str], labels, figures) -> int | None:
    """Smallest character gap between a label and a figure in the same block."""
    best = None
    for block in blocks:
        text = normalize(block)
        lab = [m.start() for lab_ in labels for m in re.finditer(re.escape(normalize(lab_)), text)]
        fig = [m.start() for f in figures for m in re.finditer(figure_pattern(f), text)]
        for a in lab:
            for b in fig:
                if best is None or abs(a - b) < best:
                    best = abs(a - b)
    return best


def describe(gap):
    if gap is None:
        return "not together"
    return f"together ({gap} chars)" if gap <= MAX_GAP else f"same block, far apart ({gap} chars)"


def check_quote(quote: str, page_text: str, answer_any) -> str:
    """ "ok", or the reason the evidence quote fails."""
    q = normalize(quote)
    if not QUOTE_MIN <= len(q) <= QUOTE_MAX:
        return f"FAIL: quote is {len(q)} characters, must be {QUOTE_MIN} to {QUOTE_MAX}"
    if q not in normalize(page_text):
        return "FAIL: quote is not on the stated page"
    if not contains_answer(quote, answer_any or []):
        return "FAIL: quote has no answer string"
    return "ok"


def check_span(span: str, page_texts: dict, answer_any) -> str:
    """ "ok", or the reason an `answer_span` fails.

    The span is a verbatim piece of the page text (after the whitespace and case
    normalization in eval.metrics.normalize) and it holds every answer string. It must be
    on every page the row lists, and the row must list every page that has it, so the
    answer key does not depend on how a retriever cuts the page into chunks.
    """
    ns = normalize(span)
    if not all(contains_answer(span, [a]) for a in answer_any or []) or not answer_any:
        return "FAIL: span does not hold every answer string"
    missing = [p for p, t in page_texts["listed"].items() if ns not in normalize(t)]
    if missing:
        return f"FAIL: span is not on page {missing[0]}"
    extra = [
        p
        for p, t in page_texts["all"].items()
        if p not in page_texts["listed"] and ns in normalize(t)
    ]
    if extra:
        return f"FAIL: span is also on page {extra[0]}, which the row does not list"
    return "ok"


def sample_pages(pages, seed: int, min_chars: int, size: int) -> list[int]:
    """The seeded draw of pages that have at least `min_chars` characters of text."""
    eligible = sorted(p["page"] for p in pages if len(p["text"]) >= min_chars)
    return random.Random(seed).sample(eligible, size)


def check_sample(pages, record: dict) -> str:
    drawn = sample_pages(pages, record["seed"], record["min_chars"], record["sample_size"])
    if drawn != record["order"]:
        return "FAIL: the recorded page order differs from the seeded draw"
    return "ok"


def load_rows(path=GOLD) -> list[dict]:
    text = Path(path).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def check(pdf_path) -> list[dict]:
    pages = {p["page"]: p for p in ingest.load_pages(pdf_path)}
    out = []
    for r in load_rows():
        rec = {
            "id": r["id"],
            "split": r.get("split", "test"),
            "verified_by": r.get("verified_by"),
            "pages": {},
            "strict": {},
        }
        if r.get("answer_any"):
            rec["pages"] = {
                p: contains_answer(pages.get(p, {}).get("text", ""), r["answer_any"])
                for p in r["source_pages"]
            }
            rec["status"] = "ok" if any(rec["pages"].values()) else "FAIL"
        else:
            rec["status"] = "no answer strings, not checkable"
        if r.get("evidence_quote"):
            page = r.get("evidence_page")
            if page not in r["source_pages"]:
                rec["quote_status"] = "FAIL: evidence_page is not in source_pages"
            else:
                rec["quote_status"] = check_quote(
                    r["evidence_quote"], pages.get(page, {}).get("text", ""), r.get("answer_any")
                )
            rec["quote_page"] = page
        if r.get("answer_span"):
            listed = {p: pages.get(p, {}).get("text", "") for p in r["source_pages"]}
            rec["span_status"] = check_span(
                r["answer_span"],
                {"listed": listed, "all": {p: v["text"] for p, v in pages.items()}},
                r.get("answer_any"),
            )
        if r.get("check_label"):
            gaps = {
                p: label_figure_gap(
                    pages.get(p, {}).get("blocks", []), r["check_label"], r["check_figure"]
                )
                for p in r["source_pages"]
            }
            rec["strict"] = gaps
            ok = any(g is not None and g <= MAX_GAP for g in gaps.values())
            if ok:
                rec["strict_status"] = "ok"
            elif r.get("verified_by") == "hand":
                rec["strict_status"] = "far apart, read by hand"
            elif r.get("evidence_quote"):
                rec["strict_status"] = "far apart, quote on file"
            else:
                rec["strict_status"] = "CHECK BY HAND"
            rec["label"] = r["check_label"][0]
            rec["figure"] = r["check_figure"][0]
        out.append(rec)
    return out


def _cell(text) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def audit_markdown(rows: list[dict], record: dict) -> str:
    """The owner's checklist, built from the answer key so it cannot drift from it."""
    quoted = [r for r in rows if r.get("evidence_quote")]
    new = [r for r in quoted if r.get("kind") == "audit_sample"]
    old = [r for r in quoted if r.get("kind") != "audit_sample"]
    n_hand = sum(1 for r in rows if r.get("verified_by") == "hand")
    skipped = record.get("skipped", {})
    used = [
        p for p in record["order"] if str(p) in skipped or p in {r["source_pages"][0] for r in new}
    ]
    last = max((record["order"].index(p) for p in used), default=-1)
    walked = record["order"][: last + 1]
    lines = [
        "# Hand-check audit",
        "",
        f"{len(quoted)} answer-key questions have a quote from the page instead of a hand "
        "check. A script confirmed each quote is on the page the key names.",
        f"{len(old)} were drafted earlier (questions 11 to 30). {len(new)} are new, written "
        f"from pages drawn with seed {record['seed']} (sampling record at the end).",
        "To finish: open the PDF at the page, compare the quote with the page, and check the "
        "expected answer.",
        'Then set `"verified_by": "hand"` and `"verified": true` for that question in '
        "`eval/gold_qa.jsonl`, and tick the box here.",
        "Regenerate this file with "
        f"`uv run python -m eval.check_gold --pdf data/raw/rbc_2024.pdf`. {n_hand} questions "
        "are already marked hand.",
        "",
        "Pages are 1-based PDF page numbers, as the PDF viewer counts them, not the number "
        "printed on the page.",
        "",
    ]

    def table(title, group):
        out = [
            f"## {title}",
            "",
            "| id | question | expected answer | PDF page | evidence quote | read by me |",
            "|---|---|---|---|---|---|",
        ]
        for r in group:
            page = f"p{r['evidence_page']}"
            others = [p for p in r["source_pages"] if p != r["evidence_page"]]
            if others:
                page += " (key also lists " + ", ".join(f"p{p}" for p in others) + ")"
            out.append(
                f"| {r['id']} | {_cell(r['question'])} | {_cell(r['answer'])} | {page} | "
                f'"{_cell(r["evidence_quote"])}" | [ ] |'
            )
        return [*out, ""]

    lines += table("Questions 11 to 30 that had only a script check", old)
    lines += table("New questions from the seeded page sample", new)
    by_page = {r["source_pages"][0]: r["id"] for r in new}
    lines += [
        "## Sampling record",
        "",
        f"Seed {record['seed']}. Rule: {record['rule']}.",
        f"Sample size {record['sample_size']}. Pages with at least {record['min_chars']} "
        "characters of text are eligible. The script redraws the sample from the PDF on "
        "every run and fails if it differs from the order below.",
        "",
        "Drawn order: " + ", ".join(str(p) for p in record["order"]) + ".",
        "",
        f"The first {len(walked)} drawn pages were walked, which gave {len(new)} questions "
        f"and {len(skipped)} skipped pages. The other "
        f"{len(record['order']) - len(walked)} drawn pages were not needed.",
        "",
        "| drawn position | page | outcome |",
        "|---|---|---|",
    ]
    for pos, page in enumerate(walked, start=1):
        if str(page) in skipped:
            outcome = f"skipped: {_cell(skipped[str(page)])}"
        else:
            outcome = f"question {by_page[page]}" if page in by_page else "no question"
        lines.append(f"| {pos} | {page} | {outcome} |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    a = ap.parse_args()
    res = check(a.pdf)
    record = json.loads(AUDIT_SAMPLE.read_text(encoding="utf-8"))
    sample_status = check_sample(ingest.load_pages(a.pdf, with_blocks=False), record)
    lines = [
        "# Answer-key page checks",
        "",
        "Generated by `python -m eval.check_gold`. These are script checks. They catch a "
        "wrong page number but are no substitute for reading the page.",
        "",
        "## Check 1: the page contains the answer text",
        "",
        "| id | verified by | status | pages (contains answer?) |",
        "|---|---|---|---|",
    ]
    for r in res:
        pages = ", ".join(f"p{p}: {'yes' if ok else 'no'}" for p, ok in r["pages"].items())
        lines.append(f"| {r['id']} | {r.get('verified_by') or '-'} | {r['status']} | {pages} |")
    lines += [
        "",
        "## Check 2: label and figure in the same passage (questions 11 to 44)",
        "",
        'A passage is one layout block from PyMuPDF. "Together" means the label and the '
        f"figure are in the same block and at most {MAX_GAP} characters apart.",
        "",
        "| id | label | figure | status | per page |",
        "|---|---|---|---|---|",
    ]
    for r in res:
        if not r["strict"]:
            continue
        per = ", ".join(f"p{p}: {describe(g)}" for p, g in r["strict"].items())
        lines.append(f"| {r['id']} | {r['label']} | {r['figure']} | {r['strict_status']} | {per} |")
    lines += [
        "",
        "## Check 3: the evidence quote is on the stated page",
        "",
        "The quote, normalized the same way as the other checks, must sit on `evidence_page`, "
        f"be {QUOTE_MIN} to {QUOTE_MAX} characters long, and contain an answer string.",
        "",
        "| id | verified by | evidence page | status |",
        "|---|---|---|---|",
    ]
    for r in res:
        if "quote_status" in r:
            lines.append(
                f"| {r['id']} | {r.get('verified_by') or '-'} | p{r['quote_page']} | "
                f"{r['quote_status']} |"
            )
    lines += [
        "",
        "## Check 4: the answer span is verbatim on every listed page, and only there",
        "",
        "| id | split | status |",
        "|---|---|---|",
    ]
    for r in res:
        if "span_status" in r:
            lines.append(f"| {r['id']} | {r['split']} | {r['span_status']} |")
    lines += [
        "",
        f"Seeded page sample (seed {record['seed']}) matches the recorded order: {sample_status}",
    ]
    Path(__file__).with_name("gold_check.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    AUDIT_FILE.write_text(audit_markdown(load_rows(), record), encoding="utf-8")
    print("\n".join(lines))
    failed = any(r["status"] == "FAIL" for r in res)
    failed |= any(r.get("quote_status", "ok") != "ok" for r in res)
    failed |= any(r.get("span_status", "ok") != "ok" for r in res)
    failed |= sample_status != "ok"
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
