"""Check an answer's page citations against the pages it was given.

`generate.answer` asks the model to cite pages like "(p. 42)". Nothing used to read
those citations back. This module does, with plain string checks and no model call:

- every page the answer cites must be one of the pages that were retrieved;
- every figure in the answer must appear on a cited page (or, if the answer cites
  none, on a retrieved page);
- an answer that is not a refusal must cite at least one page.

What it cannot do: tell whether the cited page answers the question. A figure can sit
on a page for an unrelated reason, the same limit the lenient score has (see
eval/metrics.py). A pass means "nothing here is invented or mis-cited", not "correct".
"""

from __future__ import annotations

import re

# "(p. 42)", "(pp. 42, 45)", "(p. 42-44)", "[p. 7]". The excerpts in the prompt are
# labelled "[p. N]", so a model may echo that form.
_GROUP = re.compile(r"[(\[]\s*pp?\.\s*(\d[^()\[\]]*)[)\]]", re.IGNORECASE)
_RANGE = re.compile(r"(\d+)\s*[-–]\s*(\d+)")
_INT = re.compile(r"\d+")
_FIGURE = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z$])")
_MAX_RANGE = 10  # "pp. 40-44" lists five pages; a range wider than this is read as two ends

REFUSAL_PHRASES = ("do not contain", "does not contain", "not enough", "cannot answer")


def cited_pages_in(answer: str) -> list[int]:
    """Pages named by "(p. N)" style citations, sorted, with ranges expanded."""
    pages: set[int] = set()
    for group in _GROUP.finditer(answer):
        body = group.group(1)
        for lo, hi in _RANGE.findall(body):
            lo_n, hi_n = int(lo), int(hi)
            if lo_n < hi_n <= lo_n + _MAX_RANGE:
                pages.update(range(lo_n, hi_n + 1))
        pages.update(int(n) for n in _INT.findall(body))
    return sorted(pages)


def strip_citations(answer: str) -> str:
    return _GROUP.sub("", answer)


def _normalize_figure(figure: str) -> str:
    return figure.replace(",", "")


def figures_in(text: str) -> list[str]:
    """Figures worth checking: skips whole numbers up to 10 (counts like "two
    segments", often written as words on the page) and years."""
    out = []
    for f in _FIGURE.findall(text):
        if "," not in f and "." not in f:
            n = int(f)
            if n <= 10 or 1900 <= n <= 2099:
                continue
        out.append(f)
    return out


def _on_page(figure: str, page_text: str) -> bool:
    """True if the figure appears whole: "14" does not match inside "14.4" or "114"."""
    pattern = r"(?<![\d.])" + re.escape(_normalize_figure(figure)) + r"(?!\d|\.\d)"
    return re.search(pattern, _normalize_figure(page_text)) is not None


def is_refusal(answer: str) -> bool:
    low = answer.lower()
    return any(p in low for p in REFUSAL_PHRASES) and not _GROUP.search(answer)


def check_citations(answer: str, chunks: list[dict]) -> dict:
    """Return {"status", "answer_pages", "bad_pages", "bad_figures", "uncited_sentences"}.

    status is one of: "ok", "refusal", "no_citation", "bad_page", "bad_figure",
    "uncited_claim" (a sentence with a figure and no citation). When several problems
    apply, the first in that order wins; the lists show all of them.
    """
    retrieved = {c["page"]: c["text"] for c in chunks}
    for c in chunks:  # a page can come back as several chunks
        retrieved[c["page"]] = retrieved.get(c["page"], "") + "\n" + c["text"]
    answer_pages = cited_pages_in(answer)
    bad_pages = [p for p in answer_pages if p not in retrieved]

    if not answer_pages and is_refusal(answer):
        return {
            "status": "refusal",
            "answer_pages": [],
            "bad_pages": [],
            "bad_figures": [],
            "uncited_sentences": [],
        }

    # Figures must appear on the page(s) cited by their own sentence. When a sentence has
    # no valid citation, fall back to the answer's valid cited pages (or everything retrieved)
    # so "no_citation" and "uncited_claim" still report unsupported figures.
    pool_pages = [p for p in answer_pages if p in retrieved] or list(retrieved)
    pool = "\n".join(retrieved[p] for p in pool_pages)
    bad_fig_set: set[str] = set()
    uncited: list[str] = []
    for sent in _SENTENCE_END.split(answer):
        sent_figs = figures_in(strip_citations(sent))
        if not sent_figs:
            continue
        sent_pages = [p for p in cited_pages_in(sent) if p in retrieved]
        if not cited_pages_in(sent):
            uncited.append(sent.strip())
        target_text = "\n".join(retrieved[p] for p in sent_pages) if sent_pages else pool
        for f in sent_figs:
            if not _on_page(f, target_text):
                bad_fig_set.add(f)
    bad_figures = sorted(bad_fig_set)

    if not answer_pages:
        status = "no_citation"
    elif bad_pages:
        status = "bad_page"
    elif bad_figures:
        status = "bad_figure"
    elif uncited:
        status = "uncited_claim"
    else:
        status = "ok"
    return {
        "status": status,
        "answer_pages": answer_pages,
        "bad_pages": bad_pages,
        "bad_figures": bad_figures,
        "uncited_sentences": uncited,
    }
