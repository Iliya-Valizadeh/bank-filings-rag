"""Score a written answer against a verified entry: numeric accuracy and citations.

Numeric accuracy asks one thing: does the answer contain the gold answer's headline figure?
The headline figure is the first number in the gold answer that is not a bare year. This
does not judge units or wording, so it is a floor on correctness, not proof of it.
"""

from __future__ import annotations

import re

from bank_filings_rag.citations import is_refusal
from eval import verified

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def clean_number(token: str) -> str:
    return token.replace(",", "").rstrip(".")


def numbers_in(text: str) -> list[str]:
    return [clean_number(t) for t in _NUM.findall(text)]


def headline_number(answer: str) -> str | None:
    nums = numbers_in(answer)
    non_year = [n for n in nums if not (len(n) == 4 and n.startswith(("19", "20")))]
    pool = non_year or nums
    return pool[0] if pool else None


def numeric_correct(gold_answer: str, generated: str) -> bool:
    head = headline_number(gold_answer)
    return head is not None and head in numbers_in(generated)


def score_answer(entry: dict, res: dict) -> dict:
    """`res` is the dict returned by bank_filings_rag.generate.answer."""
    text = res["answer"]
    refused = is_refusal(text)
    return {
        "refused": refused,
        "correct": (not refused) and numeric_correct(entry["answer"], text),
        "cites_gold_page": bool(set(res["answer_pages"]) & set(verified.gold_pages(entry))),
        "citation_ok": res["citation_check"]["status"] == "ok",
        "answer": text,
    }
