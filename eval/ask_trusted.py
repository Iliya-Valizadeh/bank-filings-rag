"""Ask one question through the trusted router and print which route answered it.

  python -m eval.ask_trusted --source rbc "What was RBC's CET1 ratio at October 31, 2024?"

Uses the frozen retrieval setup (eval/frozen_setups_v2.json) and the frozen router
thresholds (eval/frozen_router.json). The report PDFs are fetched with
`python -m eval.sources fetch`. The Unverified route prints the retrieved pages and does not
call a language model unless --write is given.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable

from bank_filings_rag.router import Router, RouterConfig, RouteResult, make_same_meaning
from eval import verified
from eval.retrieval_v2 import FROZEN, Builder
from eval.route_eval import CROSS_NAME, FROZEN_ROUTER, NLI_NAME, cfg_from

LABELS = {"verified": "VERIFIED", "unverified": "UNVERIFIED", "abstain": "NOT FOUND"}


def format_result(res: RouteResult) -> str:
    lines = [f"[{LABELS[res.route]}] {res.answer}".rstrip()]
    if res.route == "verified":
        lines += [f"Page: {res.pages[0]}", f'Quote: "{res.quote}"']
    elif res.route == "unverified":
        lines += [
            f"Cited pages (nobody has checked this answer): {res.pages}",
            *[f"  p. {h['page']}: {h['text'][:160]}..." for h in res.hits[:3]],
        ]
    else:
        lines.append(f"Reason: {res.reason}")
    return "\n".join(lines)


def config_from(frozen_router: dict) -> RouterConfig:
    return cfg_from(frozen_router["router"])


def router_factory() -> Callable[[str], Router]:
    """Load the frozen setup once and return a function that builds one bank's router."""
    from sentence_transformers import CrossEncoder

    spec = next(
        s["spec"] for s in json.loads(FROZEN.read_text("utf-8"))["setups"] if s["name"] == "final"
    )
    cfg = config_from(json.loads(FROZEN_ROUTER.read_text("utf-8")))
    builder = Builder()
    cross = CrossEncoder(CROSS_NAME, max_length=512, device="cpu")
    same_meaning = make_same_meaning(CrossEncoder(NLI_NAME, device="cpu"))
    entries = [e for e in verified.load() if e["auto_verified"]]

    def confidence(question: str, hit: dict) -> float:
        if "rerank_score" in hit:
            return float(hit["rerank_score"])
        return float(cross.predict([(question, hit.get("context_text", hit["text"]))])[0])

    def make(source: str) -> Router:
        return Router(
            source,
            [e for e in entries if e["source"] == source],
            builder.encoder("minilm"),
            builder.index(source, spec),
            confidence=confidence,
            config=cfg,
            same_meaning=same_meaning,
        )

    return make


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, choices=("rbc", "td", "bmo"))
    ap.add_argument("question")
    a = ap.parse_args()
    print(format_result(router_factory()(a.source).route(a.question)))


if __name__ == "__main__":
    main()
