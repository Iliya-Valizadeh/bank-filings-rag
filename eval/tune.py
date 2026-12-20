"""Tune retrieval on the dev questions only, freeze the setups, then score the test set.

Two steps, run in this order, with a commit between them so the history shows the
setups were fixed before the test set was scored (docs/decisions/0008):

  python -m eval.tune dev  --pdf data/raw/rbc_2024.pdf
      Scores the dev questions (questions 31 and up). Walks four stages, one change at a
      time, each starting from the best setup so far:
        1. chunking: whole pages, or fixed windows of 100, 180 or 300 words with 0, 40 or
           80 words of overlap, with or without keeping only the best chunk per page
        2. the weight of dense search inside hybrid search (0 to 1)
        3. a cross-encoder reranker over the top 20
      A change is adopted only if it raises dev hit@5, or keeps it equal and raises dev
      MRR by at least 0.01. Otherwise the earlier setup stays. Writes
      reports/tuning_dev.json and eval/frozen_setups.json.

  python -m eval.tune test --pdf data/raw/rbc_2024.pdf
      Reads eval/frozen_setups.json and scores each setup once on the 30 test questions.
      Writes reports/ablation_test.json and reports/ablation_test.md.
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

from bank_filings_rag import chunking, ingest
from bank_filings_rag.config import EMBED_MODEL, REPORTS
from bank_filings_rag.embed_index import VectorIndex
from bank_filings_rag.rerank import Reranker, load_cross_encoder
from bank_filings_rag.retrieve import BM25Index, HybridIndex, PageDedup
from eval.evaluate import load_gold, run_questions
from eval.metrics import bootstrap_ci, paired_gap

FROZEN = Path(__file__).parent / "frozen_setups.json"
N_BOOT = 1000
K = 5
SIZES = (100, 180, 300)
OVERLAPS = (0, 40, 80)
WEIGHTS = (0.0, 0.2, 0.35, 0.5, 0.65, 0.8, 1.0)
RERANK_DEPTH = 20
MIN_MRR_GAIN = 0.01

# The setups the README already reports: the baseline and the current best.
BASELINE = {
    "chunk": "fixed_w180_o40",
    "retriever": "dense",
    "weight": None,
    "dedupe": False,
    "rerank": False,
}
CURRENT = {
    "chunk": "whole_page",
    "retriever": "hybrid",
    "weight": 0.5,
    "dedupe": False,
    "rerank": False,
}


def chunk_configs() -> list[str]:
    names = ["whole_page"]
    names += [f"fixed_w{s}_o{o}" for s in SIZES for o in OVERLAPS]
    return names


def make_chunks(name: str, pages):
    if name == "whole_page":
        return chunking.whole_page(pages)
    size, overlap = (int(x[1:]) for x in name.split("_")[1:])
    return chunking.fixed_words(pages, size=size, overlap=overlap)


class Builder:
    """Builds each chunking once and each setup's index on top of it."""

    def __init__(self, pages):
        self.pages, self.built, self.model = pages, {}, None
        self.encoder = None
        self.rerank_cache: dict = {}

    def _base(self, name):
        if name not in self.built:
            chunks = make_chunks(name, self.pages)
            dense = VectorIndex(EMBED_MODEL, self.encoder).build(chunks)
            self.encoder = dense.model
            self.built[name] = (dense, BM25Index().build(chunks))
        return self.built[name]

    def index(self, spec):
        dense, bm25 = self._base(spec["chunk"])
        if spec["retriever"] == "dense":
            idx = dense
        else:
            idx = HybridIndex.from_built(dense, bm25, spec["weight"])
        if spec["rerank"]:
            if self.model is None:
                self.model = load_cross_encoder()
            idx = Reranker(idx, self.model, depth=RERANK_DEPTH, cache=self.rerank_cache)
        if spec["dedupe"]:
            idx = PageDedup(idx, pool=30)
        return idx


def score(builder, spec, gold):
    per_q = run_questions(builder.index(spec), gold, K)
    return {
        "hit": statistics.mean(r["hit"] for r in per_q),
        "mrr": statistics.mean(r["rr"] for r in per_q),
        "lenient": statistics.mean(r["lenient"] for r in per_q),
        "per_question": per_q,
    }


def better(new, old):
    """The adoption rule: more hits, or equal hits and MRR up by at least 0.01."""
    if new["hit"] > old["hit"] + 1e-9:
        return True
    return abs(new["hit"] - old["hit"]) < 1e-9 and new["mrr"] >= old["mrr"] + MIN_MRR_GAIN


def _brief(spec, s):
    return {"spec": spec, "hit": s["hit"], "mrr": s["mrr"], "lenient": s["lenient"]}


def tune(pdf):
    pages = ingest.load_pages(pdf, with_blocks=False)
    dev = load_gold(split="dev")
    builder = Builder(pages)
    log: dict = {"n_dev": len(dev), "stages": {}}

    def stage(name, specs, incumbent_spec, incumbent_score):
        rows = []
        best_spec, best = incumbent_spec, incumbent_score
        for spec in specs:
            s = score(builder, spec, dev)
            rows.append(_brief(spec, s))
            print(
                f"[{name}] {spec['chunk']} w={spec['weight']} dedupe={spec['dedupe']} "
                f"rerank={spec['rerank']}: hit {s['hit']:.3f} mrr {s['mrr']:.3f}",
                flush=True,
            )
            if better(s, best):
                best_spec, best = spec, s
        log["stages"][name] = rows
        return best_spec, best

    current = score(builder, CURRENT, dev)
    base = score(builder, BASELINE, dev)
    log["baseline"], log["current"] = _brief(BASELINE, base), _brief(CURRENT, current)
    print("current on dev:", current["hit"], current["mrr"], flush=True)

    chunk_specs = [
        {**CURRENT, "chunk": c, "dedupe": d} for c in chunk_configs() for d in (False, True)
    ]
    s2_spec, s2 = stage("chunking", chunk_specs, CURRENT, current)
    weight_specs = [{**s2_spec, "weight": w} for w in WEIGHTS]
    s3_spec, s3 = stage("weight", weight_specs, s2_spec, s2)
    s4_spec, s4 = stage("reranker", [{**s3_spec, "rerank": True}], s3_spec, s3)

    setups = [
        {"name": "baseline", "spec": BASELINE, "dev": _brief(BASELINE, base)},
        {"name": "current", "spec": CURRENT, "dev": _brief(CURRENT, current)},
        {"name": "chunking", "spec": s2_spec, "dev": _brief(s2_spec, s2)},
        {
            "name": "reranker",
            "spec": {**s3_spec, "rerank": True},
            "dev": log["stages"]["reranker"][0],
        },
    ]
    if s3_spec != s2_spec:  # a weight stage that changes nothing adds no setup
        setups.insert(3, {"name": "weight", "spec": s3_spec, "dev": _brief(s3_spec, s3)})
    # The final setup is the last one adopted. The reranker row is scored on test either
    # way, so a reader can see what it did, but it is final only if dev adopted it.
    final = (
        "reranker"
        if s4_spec["rerank"]
        else ("weight" if s3_spec != s2_spec else ("chunking" if s2_spec != CURRENT else "current"))
    )
    frozen = {
        "rule": "Adopt a change only if dev hit@5 rises, or stays equal and dev MRR rises "
        f"by at least {MIN_MRR_GAIN}.",
        "dev_ids": [q["id"] for q in dev],
        "k": K,
        "setups": setups,
        "final": final,
    }
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "tuning_dev.json").write_text(json.dumps(log, indent=1), encoding="utf-8")
    FROZEN.write_text(json.dumps(frozen, indent=1), encoding="utf-8")
    print("final:", final)


def _ci(values):
    lo, hi = bootstrap_ci(values, N_BOOT)
    return lo, hi


def test(pdf):
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    pages = ingest.load_pages(pdf, with_blocks=False)
    gold = load_gold(split="test")
    builder = Builder(pages)
    results = {}
    for st in frozen["setups"]:
        s = score(builder, st["spec"], gold)
        hits = [r["hit"] for r in s["per_question"]]
        rrs = [r["rr"] for r in s["per_question"]]
        results[st["name"]] = {
            "spec": st["spec"],
            "hit": s["hit"],
            "hit_ci": _ci(hits),
            "mrr": s["mrr"],
            "mrr_ci": _ci(rrs),
            "lenient": s["lenient"],
            "per_question": [
                {k: r[k] for k in ("id", "hit", "rr", "lenient", "pages")}
                for r in s["per_question"]
            ],
        }
        print(st["name"], round(s["hit"], 3), round(s["mrr"], 3), flush=True)
    final = frozen["final"]
    out = {"n_test": len(gold), "final": final, "setups": results, "gaps": {}}
    cur = results["current"]["per_question"]
    for name, r in results.items():
        if name == "current":
            continue
        a = [q["hit"] for q in r["per_question"]]
        b = [q["hit"] for q in cur]
        gap = paired_gap(a, b, N_BOOT)
        mrr_diff = [x["rr"] - y["rr"] for x, y in zip(r["per_question"], cur, strict=True)]
        lo, hi = _ci(mrr_diff)
        out["gaps"][name] = {"hit": gap, "mrr": statistics.mean(mrr_diff), "mrr_ci": [lo, hi]}
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "ablation_test.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    (REPORTS / "ablation_test.md").write_text(render(out, frozen), encoding="utf-8")
    print(render(out, frozen))


def describe(spec):
    parts = [spec["chunk"].replace("_", " ")]
    parts.append(
        "dense" if spec["retriever"] == "dense" else f"hybrid (dense weight {spec['weight']})"
    )
    if spec["dedupe"]:
        parts.append("one chunk per page")
    if spec["rerank"]:
        parts.append("reranker on top 20")
    return ", ".join(parts)


def render(res, frozen):
    lines = [
        "# Ablation on the test questions",
        "",
        "Generated by `python -m eval.tune test`. Do not edit by hand.",
        "",
        f"{res['n_test']} test questions, each setup scored once. Setups were chosen on the "
        f"dev questions and frozen first (`eval/frozen_setups.json`). Final setup: "
        f"{res['final']}. Intervals are 95% bootstrap over questions, {N_BOOT} resamples. The "
        "gap columns are paired against the current setup, question by question.",
        "",
        "| Setup | What it is | hit@5 | 95% CI | MRR | 95% CI | hit@5 gap vs current | "
        "95% CI | only this setup / only current | exact p | MRR gap vs current | 95% CI |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, r in res["setups"].items():
        g = res["gaps"].get(name)
        gap_cells = ("-", "-", "-", "-", "-", "-")
        if g:
            h = g["hit"]
            gap_cells = (
                f"{h['gap']:+.2f}",
                f"{h['ci_low']:+.2f} to {h['ci_high']:+.2f}",
                f"{h['only_model']} / {h['only_baseline']}",
                f"{h['p_value']:.3f}",
                f"{g['mrr']:+.3f}",
                f"{g['mrr_ci'][0]:+.3f} to {g['mrr_ci'][1]:+.3f}",
            )
        lines.append(
            f"| {name} | {describe(r['spec'])} | {r['hit']:.2f} | "
            f"{r['hit_ci'][0]:.2f} to {r['hit_ci'][1]:.2f} | {r['mrr']:.3f} | "
            f"{r['mrr_ci'][0]:.3f} to {r['mrr_ci'][1]:.3f} | " + " | ".join(gap_cells) + " |"
        )
    lines += [
        "",
        "## Dev scores that chose these setups",
        "",
        "| Setup | dev hit@5 | dev MRR |",
        "|---|---|---|",
    ]
    for st in frozen["setups"]:
        lines.append(f"| {st['name']} | {st['dev']['hit']:.2f} | {st['dev']['mrr']:.3f} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=("dev", "test"))
    ap.add_argument("--pdf", required=True)
    a = ap.parse_args()
    import torch

    torch.set_num_threads(2)
    (tune if a.step == "dev" else test)(a.pdf)
