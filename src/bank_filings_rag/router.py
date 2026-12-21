"""Trusted router: a verified answer first, then retrieval, then an honest "not found".

A bank that lets staff ask questions of its own reports wants three outcomes kept apart.

1. Verified. The question matches one in a bank of questions whose answer and quote were
   checked against the report. The stored answer is returned with its page and quote.
2. Unverified. No verified question matches, so the best pages are retrieved and returned
   as citations. Nobody has checked this answer.
3. Abstain. The best retrieved page scores below a confidence threshold, or the question
   names another bank. The reply says the answer is not found in the report.

A wrong Verified answer is the worst failure, so a match needs two things. The question's
embedding must be close to a verified question's, and the two must agree on their slots:
the years and numbers, the acronyms and the capitalised names (a segment, a business). A
question that asks the same thing about 2023 instead of 2024, or about Capital Markets
instead of Wealth Management, sits very close in embedding space but fails the slot test.
Thresholds are tuned on dev questions only (eval/route_eval.py).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache

import numpy as np

NOT_FOUND = "Not found in the report."

STOPWORDS = frozenset(
    "a an the of in on at to for by and or is are was were be been what which who whom how "
    "much many does did do has have had its it this that these those as from with than "
    "per into about during over under between across report reported total".split()
)

# Names that identify a bank in a question, lowercase, mapped to a bank id.
BANK_NAMES = {
    "rbc": "rbc",
    "royal bank": "rbc",
    "td": "td",
    "td bank": "td",
    "toronto-dominion": "td",
    "bmo": "bmo",
    "bank of montreal": "bmo",
    "scotiabank": "scotiabank",
    "bank of nova scotia": "scotiabank",
    "cibc": "cibc",
    "national bank": "national",
}

_WORD = re.compile(r"[A-Za-z][A-Za-z0-9&'\-]*|\d[\d,]*(?:\.\d+)?%?")


def _tokens(text: str) -> list[str]:
    return _WORD.findall(text)


@cache
def slots(text: str) -> frozenset[str]:
    """Tokens that pin a question to one fact: numbers, acronyms, capitalised names.

    The first word of a question is capitalised by habit, so it is skipped unless it has
    a digit or is an acronym. Bank names are left out: the router handles those apart.
    """
    out = set()
    toks = _tokens(text)
    for i, t in enumerate(toks):
        low = re.sub(r"'s$", "", t.lower())
        if low in BANK_NAMES or low in {"bank"}:
            continue
        if any(c.isdigit() for c in t):
            out.add(t.lower().rstrip(".,%"))
        elif len(t) >= 2 and t.isupper():
            out.add(low)
        elif t[0].isupper() and i > 0 and low not in STOPWORDS:
            out.add(low)
    return frozenset(out)


@cache
def content_words(text: str) -> frozenset[str]:
    return frozenset(
        t.lower().rstrip(".,") for t in _tokens(text) if t.lower() not in STOPWORDS and len(t) > 1
    )


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 1.0


def banks_named(question: str) -> set[str]:
    q = " " + re.sub(r"[^a-z0-9\- ]", " ", question.lower()) + " "
    return {bid for name, bid in BANK_NAMES.items() if f" {name} " in q}


@dataclass
class RouterConfig:
    sim_threshold: float = 0.80  # minimum cosine between question embeddings
    use_slots: bool = True  # years, numbers, acronyms and names must agree
    min_overlap: float = 0.0  # minimum Jaccard overlap of content words
    abstain_below: float | None = None  # confidence needed to answer without verification
    bank_guard: bool = True  # abstain when the question names a different bank
    nli_threshold: float | None = None  # minimum chance two questions mean the same thing


@dataclass
class RouteResult:
    route: str  # "verified", "unverified" or "abstain"
    answer: str
    pages: list[int] = field(default_factory=list)
    quote: str | None = None
    entry_id: str | None = None
    similarity: float | None = None
    confidence: float | None = None
    reason: str = ""
    hits: list[dict] = field(default_factory=list)


def match_verified(
    question: str,
    qvec: np.ndarray,
    bank: list[dict],
    bank_vecs: np.ndarray,
    cfg: RouterConfig,
    same_meaning: Callable[[str, str], float] | None = None,
) -> tuple[dict | None, float]:
    """The best verified entry for a question, or None, with the best cosine seen."""
    if not bank:
        return None, 0.0
    sims = bank_vecs @ qvec
    order = np.argsort(-sims)
    best = float(sims[order[0]])
    q_slots, q_words = slots(question), content_words(question)
    for i in order:
        if sims[i] < cfg.sim_threshold:
            break
        e = bank[int(i)]
        if cfg.use_slots and slots(e["question"]) != q_slots:
            continue
        if jaccard(content_words(e["question"]), q_words) < cfg.min_overlap:
            continue
        if cfg.nli_threshold is not None and same_meaning is not None:
            if same_meaning(question, e["question"]) < cfg.nli_threshold:
                continue
        return e, float(sims[i])
    return None, best


def decide(
    question: str,
    qvec: np.ndarray,
    bank_id: str,
    bank: list[dict],
    bank_vecs: np.ndarray,
    cfg: RouterConfig,
    get_hits: Callable[[], tuple[list[dict], float | None]],
    generate: Callable[[str, list[dict]], str] | None = None,
    same_meaning: Callable[[str, str], float] | None = None,
) -> RouteResult:
    """The routing decision. `get_hits` runs retrieval only if no verified entry matches."""
    named = banks_named(question)
    if cfg.bank_guard and named and bank_id not in named:
        return RouteResult("abstain", NOT_FOUND, reason="question names another bank")
    entry, sim = match_verified(question, qvec, bank, bank_vecs, cfg, same_meaning)
    if entry is not None:
        return RouteResult(
            "verified",
            entry["answer"],
            pages=[entry["page"]],
            quote=entry["quote"],
            entry_id=entry.get("id"),
            similarity=sim,
            reason="matched a verified question",
        )
    hits, conf = get_hits()
    if not hits or (
        cfg.abstain_below is not None and conf is not None and conf < cfg.abstain_below
    ):
        return RouteResult(
            "abstain",
            NOT_FOUND,
            similarity=sim,
            confidence=conf,
            reason="low confidence",
            hits=hits,
        )
    text = generate(question, hits) if generate else ""
    return RouteResult(
        "unverified",
        text,
        pages=sorted({h["page"] for h in hits}),
        similarity=sim,
        confidence=conf,
        reason="no verified match",
        hits=hits,
    )


def make_same_meaning(model) -> Callable[[str, str], float]:
    """Wrap a natural-language-inference cross-encoder (labels: contradiction, entailment,
    neutral) as "do these two questions mean the same thing": the smaller of the chance
    that each entails the other."""

    def score(a: str, b: str) -> float:
        logits = np.asarray(model.predict([(a, b), (b, a)]), dtype="float64")
        e = np.exp(logits - logits.max(axis=1, keepdims=True))
        probs = e / e.sum(axis=1, keepdims=True)
        return float(probs[:, 1].min())

    return score


class Router:
    """Routes one question over one report.

    bank        verified entries for this report (dicts with question, answer, quote, page)
    encoder     object with encode(texts, normalize_embeddings=True) -> vectors
    index       a retriever with search(query, k) -> hits (dicts with page, text)
    confidence  callable (question, hit) -> float, used for the abstain gate
    generate    optional callable (question, hits) -> answer text for the unverified route
    """

    def __init__(
        self,
        bank_id: str,
        bank: list[dict],
        encoder,
        index,
        confidence: Callable[[str, dict], float] | None = None,
        generate: Callable[[str, list[dict]], str] | None = None,
        config: RouterConfig | None = None,
        same_meaning: Callable[[str, str], float] | None = None,
    ):
        self.bank_id, self.bank, self.encoder, self.index = bank_id, bank, encoder, index
        self.confidence, self.generate = confidence, generate
        self.same_meaning = same_meaning
        self.cfg = config or RouterConfig()
        self.bank_vecs = (
            np.asarray(
                encoder.encode([e["question"] for e in bank], normalize_embeddings=True),
                dtype="float32",
            )
            if bank
            else np.zeros((0, 1), dtype="float32")
        )

    def route(self, question: str, k: int = 5) -> RouteResult:
        qvec = np.asarray(self.encoder.encode([question], normalize_embeddings=True), "float32")[0]

        def get_hits():
            hits = self.index.search(question, k=k)
            conf = self.confidence(question, hits[0]) if (hits and self.confidence) else None
            return hits, conf

        return decide(
            question,
            qvec,
            self.bank_id,
            self.bank,
            self.bank_vecs,
            self.cfg,
            get_hits,
            self.generate,
            self.same_meaning,
        )
