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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, choices=("rbc", "td", "bmo"))
    ap.add_argument("question")
    a = ap.parse_args()
    from sentence_transformers import CrossEncoder

    spec = next(
        s["spec"] for s in json.loads(FROZEN.read_text("utf-8"))["setups"] if s["name"] == "final"
    )
    cfg = config_from(json.loads(FROZEN_ROUTER.read_text("utf-8")))
    builder = Builder()
    cross = CrossEncoder(CROSS_NAME, max_length=512, device="cpu")
    bank = [e for e in verified.load() if e["source"] == a.source and e["auto_verified"]]
    router = Router(
        a.source,
        bank,
        builder.encoder("minilm"),
        builder.index(a.source, spec),
        confidence=lambda q, h: (
            float(h["rerank_score"])
            if "rerank_score" in h
            else float(cross.predict([(q, h.get("context_text", h["text"]))])[0])
        ),
        config=cfg,
        same_meaning=make_same_meaning(CrossEncoder(NLI_NAME, device="cpu")),
    )
    print(format_result(router.route(a.question)))


if __name__ == "__main__":
    main()
