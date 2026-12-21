"""Tune the router on dev probes, freeze it, score the test probes once.

  python -m eval.route_eval dev      pick the similarity threshold, slot rule and overlap
                                     minimum, then the abstain threshold, on dev probes only.
                                     Writes eval/frozen_router.json.
  python -m eval.route_eval test     score the frozen router on the test probes once.
                                     Writes reports/router_test.json and reports/router_test.md.
  python -m eval.route_eval answers  write answers for the unverified test probes with an LLM
                                     and score numeric accuracy and citations
                                     (reports/answers_test.json).

Retrieval is the frozen final setup of eval/frozen_setups_v2.json. Everything that needs a
model (question vectors, retrieved pages, the confidence of the top page) is computed once
per probe, so threshold search afterwards is arithmetic.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from bank_filings_rag.config import REPORTS
from bank_filings_rag.router import RouterConfig, decide, make_same_meaning
from eval import verified
from eval.make_probes import PROBES, in_bank
from eval.metrics import hit_and_rank
from eval.retrieval_v2 import FROZEN, Builder

FROZEN_ROUTER = Path(__file__).parent / "frozen_router.json"
CROSS_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"
SIMS = [round(0.5 + 0.025 * i, 3) for i in range(20)]  # 0.5 to 0.975
OVERLAPS = (0.0, 0.3)
NLI_THRESHOLDS = (None, 0.5, 0.7, 0.9, 0.97, 0.99)
NLI_NAME = "cross-encoder/nli-deberta-v3-xsmall"


def load_probes(split: str) -> list[dict]:
    rows = [json.loads(x) for x in PROBES.read_text(encoding="utf-8").splitlines() if x.strip()]
    return [r for r in rows if r["split"] == split]


def clopper_pearson(k: int, n: int, level: float = 0.95) -> tuple[float, float]:
    """Exact binomial interval for k out of n, found by bisection (no scipy needed)."""
    if n == 0:
        return 0.0, 1.0
    alpha = (1 - level) / 2

    def cdf(x: int, p: float) -> float:  # P(X <= x)
        return sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(x + 1))

    low = high = 0.0
    if k > 0:  # smallest p with P(X >= k) >= alpha
        a, b = 0.0, 1.0
        for _ in range(60):
            mid = (a + b) / 2
            a, b = (mid, b) if 1 - cdf(k - 1, mid) < alpha else (a, mid)
        low = (a + b) / 2
    if k == n:
        high = 1.0
    else:  # largest p with P(X <= k) >= alpha
        a, b = 0.0, 1.0
        for _ in range(60):
            mid = (a + b) / 2
            a, b = (mid, b) if cdf(k, mid) > alpha else (a, mid)
        high = (a + b) / 2
    return low, high


def prepare(probes: list[dict], spec: dict, builder: Builder, cross, nli, banks) -> list[dict]:
    """Per probe: the question vector, the retrieved hits, the top hit's confidence, and how
    well each of the five closest bank questions matches in meaning."""
    enc = builder.encoder("minilm")
    out = []
    indexes: dict[str, Any] = {}
    vecs = np.asarray(enc.encode([p["text"] for p in probes], normalize_embeddings=True), "float32")
    for p, v in zip(probes, vecs, strict=True):
        if p["report"] not in indexes:
            indexes[p["report"]] = builder.index(p["report"], spec)
        hits = indexes[p["report"]].search(p["text"], k=5)
        conf = float(cross.predict([(p["text"], hits[0]["text"])])[0]) if hits else None
        bank, bvecs = banks[p["report"]]
        sims = bvecs @ v
        near = [int(i) for i in np.argsort(-sims)[:5] if sims[int(i)] >= 0.5]
        out.append(
            {
                **p,
                "qvec": v,
                "hits": [{"page": h["page"], "text": ""} for h in hits],
                "conf": conf,
                "nli": {bank[i]["question"]: nli(p["text"], bank[i]["question"]) for i in near},
            }
        )
    return out


def banks_for(entries: list[dict], split: str, enc) -> dict[str, tuple[list[dict], np.ndarray]]:
    out = {}
    for sid in sorted({e["source"] for e in entries}):
        bank = [
            e for e in entries if e["source"] == sid and e["split"] == split and in_bank(e["id"])
        ]
        vecs = np.asarray(
            enc.encode([e["question"] for e in bank], normalize_embeddings=True), "float32"
        )
        out[sid] = (bank, vecs)
    return out


def _lookup(table):
    return lambda _q, entry_question: table.get(entry_question, 0.0)


def _const(value):
    return lambda: value


def run_config(prepped: list[dict], banks: dict, cfg: RouterConfig) -> list[dict]:
    rows = []
    for p in prepped:
        bank, bvecs = banks[p["report"]]
        hits_conf = (p["hits"], p["conf"])
        r = decide(
            p["text"],
            p["qvec"],
            p["report"],
            bank,
            bvecs,
            cfg,
            _const(hits_conf),
            same_meaning=_lookup(p["nli"]),
        )
        rows.append({"probe": p, "result": r})
    return rows


def summarize(rows: list[dict]) -> dict:
    def n(kind):
        return [r for r in rows if r["probe"]["kind"] == kind]

    def routed(rs, route):
        return [r for r in rs if r["result"].route == route]

    ver = routed(rows, "verified")
    correct = [
        r
        for r in ver
        if r["probe"]["kind"] == "paraphrase" and r["result"].entry_id == r["probe"]["target"]
    ]
    para, near, unseen, oos = n("paraphrase"), n("near_miss"), n("unseen"), n("out_of_scope")
    abst = routed(rows, "abstain")
    abst_ok = [r for r in abst if r["probe"]["kind"] == "out_of_scope"]
    in_scope = para + near + unseen
    false_abst = [r for r in routed(in_scope, "abstain")]
    unseen_ans = [r for r in unseen if r["result"].route == "unverified"]
    unseen_hit = [
        r for r in unseen_ans if hit_and_rank(r["result"].hits, r["probe"]["gold_pages"])[0]
    ]
    return {
        "n_probes": len(rows),
        "n_paraphrase": len(para),
        "n_near_miss": len(near),
        "n_unseen": len(unseen),
        "n_out_of_scope": len(oos),
        "verified_total": len(ver),
        "verified_correct": len(correct),
        "false_verified_near_miss": len(routed(near, "verified")),
        "false_verified_unseen": len(routed(unseen, "verified")),
        "false_verified_oos": len(routed(oos, "verified")),
        "false_verified_all": len(ver) - len(correct),
        "abstained": len(abst),
        "abstained_correct": len(abst_ok),
        "oos_abstained": len(abst_ok),
        "false_abstain": len(false_abst),
        "n_in_scope": len(in_scope),
        "unseen_answered": len(unseen_ans),
        "unseen_cited_right": len(unseen_hit),
    }


def tune_router(prepped: list[dict], banks: dict) -> tuple[RouterConfig, list[dict]]:
    """Largest coverage with no false Verified on dev; ties go to the stricter threshold."""
    grid = []
    for slots, ov, nli, sim in itertools.product((True, False), OVERLAPS, NLI_THRESHOLDS, SIMS):
        cfg = RouterConfig(sim, slots, ov, None, nli_threshold=nli)
        s = summarize(run_config(prepped, banks, cfg))
        grid.append(
            {"use_slots": slots, "min_overlap": ov, "nli_threshold": nli, "sim_threshold": sim, **s}
        )
    safe = [g for g in grid if g["false_verified_all"] == 0]
    pool = safe or [min(grid, key=lambda g: (g["false_verified_all"], -g["verified_correct"]))]
    best = max(
        pool,
        key=lambda g: (
            g["verified_correct"],
            g["nli_threshold"] or 0,
            g["sim_threshold"],
            g["min_overlap"],
        ),
    )
    cfg = RouterConfig(
        best["sim_threshold"],
        best["use_slots"],
        best["min_overlap"],
        None,
        nli_threshold=best["nli_threshold"],
    )
    return cfg, grid


def tune_abstain(prepped: list[dict], banks: dict, cfg: RouterConfig) -> tuple[float, list[dict]]:
    """The confidence threshold with the best Youden J on dev probes that reach retrieval."""
    rows = run_config(prepped, banks, cfg)
    reach = [
        r
        for r in rows
        if r["result"].route != "verified" and r["result"].reason != "question names another bank"
    ]
    pos = [r["probe"]["conf"] for r in reach if r["probe"]["kind"] == "out_of_scope"]
    neg = [r["probe"]["conf"] for r in reach if r["probe"]["kind"] != "out_of_scope"]
    cands = sorted({c for c in pos + neg if c is not None})
    cuts = [(a + b) / 2 for a, b in zip(cands, cands[1:], strict=False)] or [0.0]
    table = []
    for t in cuts:
        tpr = sum(c < t for c in pos) / max(1, len(pos))
        fpr = sum(c < t for c in neg) / max(1, len(neg))
        table.append(
            {"threshold": t, "oos_abstained": tpr, "in_scope_abstained": fpr, "j": tpr - fpr}
        )
    best = max(table, key=lambda r: (r["j"], -r["in_scope_abstained"]))
    return best["threshold"], table


def attach_gold(probes: list[dict], entries: dict[str, dict]) -> None:
    for p in probes:
        e = entries.get(p["target"]) if p["target"] else None
        p["gold_pages"] = verified.gold_pages(e) if e else []


def setup(split: str, kinds: tuple[str, ...] | None = None):
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    spec = next(s["spec"] for s in frozen["setups"] if s["name"] == "final")
    entries = [e for e in verified.load() if e["auto_verified"]]
    probes = [p for p in load_probes(split) if kinds is None or p["kind"] in kinds]
    attach_gold(probes, {e["id"]: e for e in entries})
    builder = Builder()
    from sentence_transformers import CrossEncoder

    cross = CrossEncoder(CROSS_NAME, max_length=512, device="cpu")
    nli = make_same_meaning(CrossEncoder(NLI_NAME, device="cpu"))
    banks = banks_for(entries, split, builder.encoder("minilm"))
    prepped = prepare(probes, spec, builder, cross, nli, banks)
    return prepped, banks, builder, spec


def tune() -> None:
    prepped, banks, _, _ = setup("dev")
    cfg, grid = tune_router(prepped, banks)
    thr, table = tune_abstain(prepped, banks, cfg)
    sim_only = [
        g
        for g in grid
        if not g["use_slots"]
        and g["min_overlap"] == 0
        and g["nli_threshold"] is None
        and g["false_verified_all"] == 0
    ]
    frozen = {
        "rule": "Most correct Verified answers on dev paraphrases with zero false Verified "
        "answers on dev near-misses, unseen and out-of-scope probes; then the abstain "
        "threshold with the best Youden J on dev.",
        "router": {
            "sim_threshold": cfg.sim_threshold,
            "use_slots": cfg.use_slots,
            "min_overlap": cfg.min_overlap,
            "nli_threshold": cfg.nli_threshold,
            "abstain_below": thr,
            "bank_guard": True,
        },
        "sim_only_best": max(sim_only, key=lambda g: g["verified_correct"]) if sim_only else None,
        "dev_summary": summarize(run_config(prepped, banks, replace(cfg, abstain_below=thr))),
    }
    FROZEN_ROUTER.write_text(json.dumps(frozen, indent=1), encoding="utf-8")
    (REPORTS / "router_tuning_dev.json").write_text(
        json.dumps({"grid": grid, "abstain": table}, indent=1), encoding="utf-8"
    )
    print(json.dumps(frozen["router"]), frozen["dev_summary"])


def metrics_block(s: dict) -> dict:
    def rate(k, n):
        return {"k": k, "n": n, "rate": k / n if n else None, "ci": list(clopper_pearson(k, n))}

    return {
        "verified_precision": rate(s["verified_correct"], s["verified_total"]),
        "verified_coverage": rate(s["verified_correct"], s["n_paraphrase"]),
        "false_verified_near_miss": rate(s["false_verified_near_miss"], s["n_near_miss"]),
        "false_verified_any_non_match": rate(
            s["false_verified_all"], s["n_near_miss"] + s["n_unseen"] + s["n_out_of_scope"]
        ),
        "abstention_precision": rate(s["abstained_correct"], s["abstained"]),
        "abstention_recall": rate(s["oos_abstained"], s["n_out_of_scope"]),
        "false_abstention": rate(s["false_abstain"], s["n_in_scope"]),
        "unseen_cited_right": rate(s["unseen_cited_right"], s["unseen_answered"]),
    }


def cfg_from(r: dict) -> RouterConfig:
    return RouterConfig(
        r["sim_threshold"],
        r["use_slots"],
        r["min_overlap"],
        r["abstain_below"],
        r.get("bank_guard", True),
        r.get("nli_threshold"),
    )


def test() -> None:
    fr = json.loads(FROZEN_ROUTER.read_text(encoding="utf-8"))
    prepped, banks, _, _ = setup("test")
    r = fr["router"]
    base = cfg_from(r)
    cfgs = {
        "router": base,
        "no_nli": replace(base, nli_threshold=None),
        "no_slot_rule_no_nli": replace(base, use_slots=False, nli_threshold=None),
        "similarity_only_tuned": replace(
            base,
            sim_threshold=(fr["sim_only_best"] or {"sim_threshold": base.sim_threshold})[
                "sim_threshold"
            ],
            use_slots=False,
            min_overlap=0.0,
            nli_threshold=None,
        ),
        "no_bank_guard": replace(base, bank_guard=False),
        "never_abstain": replace(base, abstain_below=None),
    }
    out: dict[str, Any] = {}
    for name, cfg in cfgs.items():
        s = summarize(run_config(prepped, banks, cfg))
        out[name] = {"config": cfg.__dict__, "counts": s, "metrics": metrics_block(s)}
    by_kind: dict[str, int] = {}
    for p in prepped:
        by_kind[p["kind"]] = by_kind.get(p["kind"], 0) + 1
    out["probe_counts"] = by_kind
    (REPORTS / "router_test.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    (REPORTS / "router_test.md").write_text(render(out), encoding="utf-8")
    print(render(out))


def _fmt(m: dict) -> str:
    if m["rate"] is None:
        return f"n/a (0 of {m['n']})"
    return f"{m['rate']:.3f} ({m['k']}/{m['n']}; {m['ci'][0]:.3f} to {m['ci'][1]:.3f})"


def render(out: dict) -> str:
    names = [k for k in out if k != "probe_counts"]
    keys = list(out[names[0]]["metrics"])
    lines = [
        "# Router on the test probes",
        "",
        "Generated by `python -m eval.route_eval test`. Do not edit by hand.",
        f"Probes: {out['probe_counts']}. Intervals are exact (Clopper-Pearson) 95%.",
        "",
        "| Measure | " + " | ".join(names) + " |",
        "|---|" + "---|" * len(names),
    ]
    for k in keys:
        lines.append(f"| {k} | " + " | ".join(_fmt(out[n]["metrics"][k]) for n in names) + " |")
    return "\n".join(lines) + "\n"


def answers() -> None:
    """Generate answers for unverified test probes and score numeric accuracy and citations."""
    import os

    from eval import llm

    os.environ["GEMINI_API_KEY"] = llm.api_key()
    os.environ["GEMINI_MODEL"] = llm.MODEL
    from bank_filings_rag import generate

    generate.GEMINI_API_KEY = llm.api_key()
    generate.GEMINI_MODEL = llm.MODEL
    from eval.answer_scoring import score_answer

    fr = json.loads(FROZEN_ROUTER.read_text(encoding="utf-8"))
    r = fr["router"]
    cfg = cfg_from(r)
    entries = {e["id"]: e for e in verified.load()}
    prepped, banks, builder, spec = setup("test", kinds=("unseen",))
    rows = run_config(prepped, banks, cfg)
    todo = [x for x in rows if x["probe"]["kind"] == "unseen" and x["result"].route == "unverified"]
    partial = REPORTS / "answers_test.partial.jsonl"
    out = (
        [json.loads(x) for x in partial.read_text("utf-8").splitlines() if x]
        if partial.exists()
        else []
    )
    done = {o["id"] for o in out}
    indexes = {}
    for x in todo:
        if entries[x["probe"]["target"]]["id"] in done:
            continue
        p = x["probe"]
        e = entries[p["target"]]
        if p["report"] not in indexes:
            indexes[p["report"]] = builder.index(p["report"], spec)
        hits = indexes[p["report"]].search(p["text"], k=5)
        res = _answer_with_retry(generate, p["text"], hits)
        out.append({"id": e["id"], "type": e["answer_type"], **score_answer(e, res)})
        with partial.open("a", encoding="utf-8") as f:
            f.write(json.dumps(out[-1]) + "\n")
        print(len(out), "/", len(todo), flush=True)
    (REPORTS / "answers_test.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    summary = summarize_answers(out)
    summary["rates"] = {
        k: summary[k] / n
        for k, n in (
            ("numeric_correct", summary["n_numeric"]),
            ("cited_gold_page", summary["n_answered"]),
            ("citation_check_ok", summary["n_answered"]),
        )
    }
    summary["intervals"] = {
        k: list(clopper_pearson(summary[k], n))
        for k, n in (
            ("numeric_correct", summary["n_numeric"]),
            ("cited_gold_page", summary["n_answered"]),
            ("citation_check_ok", summary["n_answered"]),
            ("refused", summary["n_answered"]),
        )
    }
    (REPORTS / "answers_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary))


def _answer_with_retry(generate, question: str, hits: list[dict], tries: int = 6) -> dict:
    """generate.answer, paced for the free tier (15 requests a minute) and retried on errors."""
    import time
    from concurrent.futures import ThreadPoolExecutor

    for attempt in range(tries):
        pool = ThreadPoolExecutor(max_workers=1)
        try:
            res = pool.submit(generate.answer, question, hits).result(timeout=90)
            time.sleep(5)
            return res
        except Exception:  # rate limit, timeout or a busy server: wait and try again
            if attempt == tries - 1:
                raise
            time.sleep(10 * (attempt + 1))
        finally:
            pool.shutdown(wait=False)
    raise RuntimeError("unreachable")


def summarize_answers(rows: list[dict]) -> dict:
    num = [r for r in rows if r["type"] == "numeric"]
    return {
        "n_answered": len(rows),
        "n_numeric": len(num),
        "numeric_correct": sum(r["correct"] for r in num),
        "cited_gold_page": sum(r["cites_gold_page"] for r in rows),
        "citation_check_ok": sum(r["citation_ok"] for r in rows),
        "refused": sum(r["refused"] for r in rows),
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=("dev", "test", "answers"))
    a = ap.parse_args()
    import torch

    torch.set_num_threads(2)
    {"dev": tune, "test": test, "answers": answers}[a.step]()
