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
_STRUCT_NUM = re.compile(r"\b(?:q[1-4]|20\d{2}|19\d{2}|\d+(?:,\d{3})*(?:\.\d+)?%?)\b", re.I)
_STRUCT_TOK = re.compile(r"[a-z][a-z0-9_]*")
_NEG_PREFIXES = ("un", "non", "in", "im", "dis")

# Multi-word financial phrases mapped to canonical concept tokens.
_PHRASE_SLOTS = (
    (r"\bcommon equity tier\s*1\b", "cet1"),
    (r"\bnet stable funding ratio\b", "nsfr"),
    (r"\bliquidity coverage ratio\b", "lcr"),
    (r"\bnet interest margin\b", "nim"),
    (r"\bnet interest income\b", "nii"),
    (r"\breturn on (?:common )?equity\b", "roe"),
    (r"\breturn on assets\b", "roa"),
    (r"\bprovision for credit losses\b", "pcl"),
    (r"\brisk[- ]weighted assets\b", "rwa"),
    (r"\btotal loss[- ]absorbing capacity\b", "tlac"),
    (r"\bearnings per share\b", "eps"),
    (r"\bdomestic stability buffer\b", "dsb"),
    (r"\bassets under management\b", "aum"),
    (r"\bassets under administration\b", "aua"),
    (r"\bfull[- ]time equivalents?\b", "fte"),
    (r"\bvalue at risk\b", "var"),
    (r"\benhanced disclosure task force\b", "edtf"),
    (r"\btotal shareholder return\b", "tsr"),
    (r"\befficiency ratio\b", "efficiency_ratio"),
    (r"\bleverage ratio\b", "leverage_ratio"),
    (r"\btax(?:able)? equivalent basis\b", "teb"),
    (r"\bcredit valuation adjustments?\b", "cva"),
    (r"\bwrites?[- ]?offs?\b", "writeoff"),
    (r"\bunited states\b", "us"),
    (r"\bu\.s\.a?\b", "us"),
    (r"\bunited kingdom\b", "uk"),
    (r"\bu\.k\.\b", "uk"),
    (r"\bnorth american?\b", "north_america"),
    (r"\bpersonal\s*(?:&|and)\s*commercial banking\b", "seg_p_and_c"),
    (r"\bpersonal banking\b", "seg_personal"),
    (r"\bcommercial banking\b", "seg_commercial"),
    (r"\bwealth management\b", "seg_wealth"),
    (r"\bcapital markets\b", "seg_capital_markets"),
    (r"\bcorporate\s*(?:&|and)\s*investment banking\b", "seg_cib"),
    (r"\bwholesale banking\b", "seg_wholesale"),
    (r"\bretail banking\b", "seg_retail"),
    (r"\bcanadian banking\b", "seg_canadian_banking"),
    (r"\bu\.?s\.? banking\b", "seg_us_banking"),
    (r"\bcorporate support\b", "seg_corporate"),
    (r"\binsurance\b", "seg_insurance"),
    (r"\bpre[- ]tax\b", "qual_pretax"),
    (r"\bafter[- ]tax\b", "qual_aftertax"),
    (r"\bshort[- ]term\b", "qual_short_term"),
    (r"\blong[- ]term\b", "qual_long_term"),
    (r"\bnon[- ]interest\b", "qual_non_interest"),
    (r"\bnon[- ]performing\b", "qual_non_performing"),
    (r"\bnon[- ]operating\b", "qual_non_operating"),
    (r"\bnon[- ]current\b", "qual_non_current"),
    (r"\bcredit cards?\b", "prod_credit_card"),
    (r"\bmortgages?\b", "prod_mortgage"),
    (r"\bfirst quarter\b", "q1"),
    (r"\bsecond quarter\b", "q2"),
    (r"\bthird quarter\b", "q3"),
    (r"\bfourth quarter\b", "q4"),
    (r"\bfiscal\s+year\s+(\d{4})\b", r"\1"),
    (r"\bfy\s*(\d{4})\b", r"\1"),
    (r"\bfy\s*(\d{2})\b", r"20\1"),
)

# Canonical single-token slots: regions, mutually-exclusive qualifiers, core metrics, roles, months.
_WORD_SLOTS = {
    "canadian": "reg_canada",
    "canada": "reg_canada",
    "us": "reg_us",
    "american": "reg_us",
    "uk": "reg_uk",
    "british": "reg_uk",
    "europe": "reg_europe",
    "european": "reg_europe",
    "asia": "reg_asia",
    "asian": "reg_asia",
    "caribbean": "reg_caribbean",
    "quebec": "reg_quebec",
    "ontario": "reg_ontario",
    "global": "reg_global",
    "international": "reg_international",
    "domestic": "reg_domestic",
    "foreign": "reg_foreign",
    "adjusted": "qual_adjusted",
    "encumbered": "qual_encumbered",
    "unencumbered": "qual_unencumbered",
    "secured": "qual_secured",
    "unsecured": "qual_unsecured",
    "insured": "qual_insured",
    "uninsured": "qual_uninsured",
    "basic": "qual_basic",
    "diluted": "qual_diluted",
    "preferred": "qual_preferred",
    "gross": "qual_gross",
    "impaired": "qual_impaired",
    "performing": "qual_performing",
    "retail": "qual_retail",
    "commercial": "qual_commercial",
    "consumer": "qual_consumer",
    "wholesale": "qual_wholesale",
    "residential": "qual_residential",
    "average": "qual_average",
    "fixed": "qual_fixed",
    "variable": "qual_variable",
    "floating": "qual_variable",
    "revenue": "met_revenue",
    "revenues": "met_revenue",
    "profit": "met_income",
    "profits": "met_income",
    "income": "met_income",
    "earnings": "met_income",
    "expense": "met_expense",
    "expenses": "met_expense",
    "cost": "met_expense",
    "costs": "met_expense",
    "loss": "met_loss",
    "losses": "met_loss",
    "margin": "met_margin",
    "assets": "met_assets",
    "asset": "met_assets",
    "liabilities": "met_liabilities",
    "liability": "met_liabilities",
    "equity": "met_equity",
    "deposits": "met_deposits",
    "deposit": "met_deposits",
    "loans": "met_loans",
    "loan": "met_loans",
    "dividend": "met_dividend",
    "dividends": "met_dividend",
    "allowance": "met_allowance",
    "allowances": "met_allowance",
    "provision": "met_provision",
    "provisions": "met_provision",
    "writeoff": "met_writeoff",
    "exposure": "met_exposure",
    "exposures": "met_exposure",
    "ceo": "role_ceo",
    "cfo": "role_cfo",
    "chair": "role_chair",
    "chairman": "role_chair",
    "auditor": "role_auditor",
    "jan": "mon_jan",
    "january": "mon_jan",
    "feb": "mon_feb",
    "february": "mon_feb",
    "mar": "mon_mar",
    "march": "mon_mar",
    "apr": "mon_apr",
    "april": "mon_apr",
    "may": "mon_may",
    "jun": "mon_jun",
    "june": "mon_jun",
    "jul": "mon_jul",
    "july": "mon_jul",
    "aug": "mon_aug",
    "august": "mon_aug",
    "sep": "mon_sep",
    "september": "mon_sep",
    "oct": "mon_oct",
    "october": "mon_oct",
    "nov": "mon_nov",
    "november": "mon_nov",
    "dec": "mon_dec",
    "december": "mon_dec",
}

_KEEP_CONCEPTS = frozenset(
    {
        "cet1",
        "nsfr",
        "lcr",
        "nim",
        "nii",
        "roe",
        "roa",
        "pcl",
        "rwa",
        "tlac",
        "eps",
        "dsb",
        "aum",
        "aua",
        "fte",
        "var",
        "edtf",
        "tsr",
        "teb",
        "fvoci",
        "fvtpl",
        "acl",
        "irb",
        "osfi",
        "ifrs",
        "esg",
        "ghg",
        "hsbc",
        "cva",
        "efficiency_ratio",
        "leverage_ratio",
        "seg_p_and_c",
        "seg_personal",
        "seg_commercial",
        "seg_wealth",
        "seg_capital_markets",
        "seg_cib",
        "seg_wholesale",
        "seg_retail",
        "seg_canadian_banking",
        "seg_us_banking",
        "seg_corporate",
        "seg_insurance",
        "qual_pretax",
        "qual_aftertax",
        "qual_short_term",
        "qual_long_term",
        "qual_non_interest",
        "qual_non_performing",
        "qual_non_operating",
        "qual_non_current",
        "prod_credit_card",
        "prod_mortgage",
        "north_america",
    }
)


@cache
def structured_slots(text: str) -> frozenset[str]:
    """Normalized fiscal-year, metric, qualifier, segment and geography slots for a question.

    Canonicalizes standard banking acronyms and phrases (e.g. CET1 and Common Equity Tier 1)
    so paraphrases match while year, metric, qualifier and segment swaps do not.
    """
    canon = text.lower()
    for pat, repl in _PHRASE_SLOTS:
        canon = re.sub(pat, f" {repl} ", canon)
    out = set()
    for m in _STRUCT_NUM.findall(canon):
        out.add("num_" + m.lower().replace(",", "").rstrip("%"))
    for t in _STRUCT_TOK.findall(canon):
        if t in _KEEP_CONCEPTS:
            out.add(t)
        elif t in _WORD_SLOTS:
            out.add(_WORD_SLOTS[t])
    return frozenset(out)


def has_negation_clash(a: str, b: str) -> bool:
    """True when one question uses a prefix-negated word (e.g. unencumbered) and the other
    uses its bare stem (encumbered)."""
    wa = set(re.findall(r"[a-z]{3,}", a.lower()))
    wb = set(re.findall(r"[a-z]{3,}", b.lower()))
    for left, right in ((wa - wb, wb), (wb - wa, wa)):
        for w in left:
            for pref in _NEG_PREFIXES:
                if w.startswith(pref) and len(w) - len(pref) >= 4 and w[len(pref) :] in right:
                    return True
    return False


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
    use_slots: bool = True  # legacy years, numbers, acronyms and capitalised names must agree
    min_overlap: float = 0.0  # minimum Jaccard overlap of content words
    abstain_below: float | None = None  # confidence needed to answer without verification
    bank_guard: bool = True  # abstain when the question names a different bank
    nli_threshold: float | None = None  # minimum chance two questions mean the same thing
    use_structured_slots: bool = False  # normalized fiscal-year, metric and segment slots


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
    q_struct = structured_slots(question) if cfg.use_structured_slots else None
    for i in order:
        if sims[i] < cfg.sim_threshold:
            break
        e = bank[int(i)]
        if cfg.use_slots and slots(e["question"]) != q_slots:
            continue
        if cfg.use_structured_slots and (
            structured_slots(e["question"]) != q_struct
            or has_negation_clash(question, e["question"])
        ):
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


def same_words_key(question: str) -> str:
    """A question without its case and extra spaces, to find the same words again."""
    return " ".join(question.casefold().split())


class Router:
    """Routes one question over one report.

    A question with the same words as a verified one gets that answer straight away. The
    meaning check can score such a question just under its limit, so it is not asked.
    The scoring in eval/route_eval.py calls `decide` and does not use this shortcut.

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
        self.by_words = {same_words_key(e["question"]): e for e in bank}
        self.bank_vecs = (
            np.asarray(
                encoder.encode([e["question"] for e in bank], normalize_embeddings=True),
                dtype="float32",
            )
            if bank
            else np.zeros((0, 1), dtype="float32")
        )

    def route(self, question: str, k: int = 5) -> RouteResult:
        same = self.by_words.get(same_words_key(question))
        if same is not None:
            return RouteResult(
                "verified",
                same["answer"],
                pages=[same["page"]],
                quote=same["quote"],
                entry_id=same.get("id"),
                similarity=1.0,
                reason="same words as a verified question",
            )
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
