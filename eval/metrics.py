"""Scoring functions for retrieval, kept separate so they can be tested on toy examples."""

from __future__ import annotations

import math

import numpy as np


def normalize(text: str) -> str:
    """Collapse runs of whitespace, so line breaks from PDF extraction do not block a match."""
    return " ".join(text.split()).lower()


def hit_and_rank(hits, gold_pages) -> tuple[int, float]:
    """Strict score: (1, 1/rank) for the first hit on a gold page, else (0, 0)."""
    gold = set(gold_pages)
    for rank, h in enumerate(hits, start=1):
        if h["page"] in gold:
            return 1, 1.0 / rank
    return 0, 0.0


def contains_answer(text: str, answer_any) -> bool:
    t = normalize(text)
    return any(normalize(a) in t for a in answer_any)


def lenient_hit(hits, gold_pages, answer_any) -> int:
    """1 if a retrieved chunk is on a gold page OR contains one of the answer strings.

    The answer key lists the page(s) I checked, but the same figure often appears on
    other pages too (net income 16,240 is on 13 pages). A chunk from one of those pages
    has the answer even though the strict score counts it as a miss. Questions with no
    answer strings (answer_any is None) fall back to the strict score.
    """
    if hit_and_rank(hits, gold_pages)[0]:
        return 1
    if not answer_any:
        return 0
    return int(any(contains_answer(h["text"], answer_any) for h in hits))


def bootstrap_ci(values, n_boot=1000, seed=0) -> tuple[float, float]:
    """95% percentile interval for the mean, resampling questions with replacement."""
    v = np.asarray(values, dtype=float)
    rng = np.random.default_rng(seed)
    means = v[rng.integers(0, len(v), (n_boot, len(v)))].mean(axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return float(lo), float(hi)


def mcnemar_exact(a, b) -> dict:
    """Exact McNemar test on paired 0/1 results (one pair per question).

    Only the questions where the two setups disagree carry information. If setups had
    the same chance of winning a disagreement, the number `a` wins out of all the
    disagreements would follow a Binomial(n, 0.5). The two-sided p-value doubles the
    smaller tail, capped at 1. With no disagreements the p-value is 1.
    """
    pairs = list(zip(a, b, strict=True))
    only_a = sum(1 for x, y in pairs if x and not y)
    only_b = sum(1 for x, y in pairs if y and not x)
    both = sum(1 for x, y in pairs if x and y)
    n = only_a + only_b
    if n == 0:
        p = 1.0
    else:
        tail = sum(math.comb(n, i) for i in range(min(only_a, only_b) + 1))
        p = min(1.0, 2 * tail / 2**n)
    return {
        "only_a": only_a,
        "only_b": only_b,
        "both": both,
        "neither": len(pairs) - n - both,
        "p_value": p,
    }


def paired_gap(a, b, n_boot=1000, seed=0) -> dict:
    """The gap in hit rate between two setups scored on the same questions.

    `a` and `b` are per-question 0/1 hits, in the same question order. The interval is a
    95% percentile bootstrap over the per-question differences, so a question that both
    setups get right or wrong adds nothing. With only a handful of questions where the
    setups disagree, this interval is too narrow, so the exact test is the one to trust.
    """
    diffs = [x - y for x, y in zip(a, b, strict=True)]
    lo, hi = bootstrap_ci(diffs, n_boot, seed)
    t = mcnemar_exact(a, b)
    return {
        "n": len(diffs),
        "gap": float(np.mean(diffs)),
        "ci_low": lo,
        "ci_high": hi,
        "only_model": t["only_a"],
        "only_baseline": t["only_b"],
        "both": t["both"],
        "neither": t["neither"],
        "p_value": t["p_value"],
    }
