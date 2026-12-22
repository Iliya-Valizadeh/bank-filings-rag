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
import gc
import hashlib
import itertools
import json
import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np

from bank_filings_rag.config import REPORTS
from bank_filings_rag.rerank import BLEND_K
from bank_filings_rag.retrieve import FUSION_DEPTH, RRF_K, BM25Index
from bank_filings_rag.router import RouterConfig, decide
from eval import verified
from eval.make_probes import PROBES, in_bank
from eval.metrics import hit_and_rank, paired_gap
from eval.retrieval_v2 import CACHE, EMBEDDERS, FROZEN, Builder, make_chunks

FROZEN_ROUTER = Path(__file__).parent / "frozen_router.json"
CROSS_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"
SIMS = [round(0.5 + 0.025 * i, 3) for i in range(20)]  # 0.5 to 0.975
OVERLAPS = (0.0, 0.3)
NLI_THRESHOLDS = (None, 0.5, 0.7, 0.85, 0.9, 0.95, 0.965, 0.97, 0.99)
NLI_NAME = "cross-encoder/nli-deberta-v3-xsmall"
PREVIOUS_ROUTER = RouterConfig(
    sim_threshold=0.875,
    use_slots=False,
    min_overlap=0.0,
    abstain_below=2.967694640159607,
    bank_guard=True,
    nli_threshold=0.99,
    use_structured_slots=False,
)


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
        if hits and all("rerank_score" in h for h in hits):
            conf = float(max(h["rerank_score"] for h in hits))
        elif hits:
            conf = float(cross.predict([(p["text"], hits[0]["text"])])[0])
        else:
            conf = None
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
    slot_modes = (
        (False, False),  # no slots
        (True, False),  # legacy slots
        (False, True),  # structured banking slots
    )
    grid = []
    for (use_slots, use_struct), ov, nli, sim in itertools.product(
        slot_modes, OVERLAPS, NLI_THRESHOLDS, SIMS
    ):
        cfg = RouterConfig(
            sim,
            use_slots,
            ov,
            None,
            nli_threshold=nli,
            use_structured_slots=use_struct,
        )
        s = summarize(run_config(prepped, banks, cfg))
        grid.append(
            {
                "use_slots": use_slots,
                "use_structured_slots": use_struct,
                "min_overlap": ov,
                "nli_threshold": nli,
                "sim_threshold": sim,
                **s,
            }
        )
    safe = [g for g in grid if g["false_verified_all"] == 0]
    pool = safe or [min(grid, key=lambda g: (g["false_verified_all"], -g["verified_correct"]))]
    best = max(
        pool,
        key=lambda g: (
            g["verified_correct"],
            g["nli_threshold"] or 0,
            int(g["use_structured_slots"]),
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
        use_structured_slots=best["use_structured_slots"],
    )
    return cfg, grid


def tune_abstain(prepped: list[dict], banks: dict, cfg: RouterConfig) -> tuple[float, list[dict]]:
    """The confidence threshold with the best abstention F1 on dev probes that reach retrieval."""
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
        tp = sum(c < t for c in pos)
        fp = sum(c < t for c in neg)
        fn = len(pos) - tp
        tpr = tp / max(1, len(pos))
        fpr = fp / max(1, len(neg))
        f1 = (2 * tp) / max(1, 2 * tp + fp + fn)
        table.append(
            {
                "threshold": t,
                "oos_abstained": tpr,
                "in_scope_abstained": fpr,
                "f1": f1,
                "j": tpr - fpr,
            }
        )
    best = max(table, key=lambda r: (r["f1"], -r["in_scope_abstained"]))
    return best["threshold"], table


def attach_gold(probes: list[dict], entries: dict[str, dict]) -> None:
    for p in probes:
        e = entries.get(p["target"]) if p["target"] else None
        p["gold_pages"] = verified.gold_pages(e) if e else []


def _prepare_sequential(
    probes: list[dict],
    spec: dict,
    builder: Builder,
    entries: list[dict],
    split: str,
    use_cache: bool = True,
) -> tuple[list[dict], dict[str, tuple[list[dict], np.ndarray]]]:
    """Run minilm, cross-encoder, and NLI one model at a time to stay under 1 GB RAM."""
    sig = hashlib.sha256(
        json.dumps(
            {
                "split": split,
                "spec": spec,
                "cross": CROSS_NAME,
                "nli": NLI_NAME,
                "probes": [p["id"] for p in probes],
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()[:16]
    cache_path = CACHE / f"router_prepped_{split}_{sig}.json"

    # Stage 1: minilm only (embeddings + hybrid top-depth candidates)
    enc = builder.encoder(spec["embed"])
    _, prefix = EMBEDDERS[spec["embed"]]
    banks = banks_for(entries, split, enc)
    pvecs = np.asarray(
        enc.encode(
            [p["text"] for p in probes],
            normalize_embeddings=True,
            batch_size=16,
            show_progress_bar=False,
        ),
        dtype="float32",
    )

    if use_cache and cache_path.exists():
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        builder.encoders.clear()
        gc.collect()
        prepped = [
            {**p, "qvec": v, "hits": c["hits"], "conf": c["conf"], "nli": c["nli"]}
            for p, v, c in zip(probes, pvecs, cached, strict=True)
        ]
        return prepped, banks

    rr = spec.get("rerank") or {}
    depth = rr.get("depth", 20)
    use_hdr = bool(rr.get("header", False))
    blend = float(rr.get("blend", 1.0))
    weight = 0.5 if spec["weight"] is None else float(spec["weight"])

    by_rep: dict[str, list[tuple[int, dict]]] = {}
    for idx_p, p in enumerate(probes):
        by_rep.setdefault(p["report"], []).append((idx_p, p))

    cands_by_i: dict[int, list[dict]] = {}
    for sid, items in by_rep.items():
        ch = make_chunks(spec["chunk"], builder.pages[sid])
        cvecs = enc.encode(
            [c["text"] for c in ch],
            normalize_embeddings=True,
            batch_size=16,
            show_progress_bar=False,
        )
        bm = BM25Index().build(ch)
        cid_to_i = {c["chunk_id"]: i for i, c in enumerate(ch)}
        q_texts = [prefix + p["text"] for _, p in items]
        q_vecs = np.asarray(
            enc.encode(q_texts, normalize_embeddings=True, batch_size=16, show_progress_bar=False),
            dtype="float32",
        )
        scores_all = q_vecs @ cvecs.T
        for qi, (idx_p, p) in enumerate(items):
            sc = scores_all[qi]
            top_arr = np.argpartition(-sc, min(FUSION_DEPTH, len(sc) - 1))[:FUSION_DEPTH]
            top_d = [int(i) for i in top_arr[np.argsort(-sc[top_arr])]]
            b_hits = bm.search(p["text"], FUSION_DEPTH)
            fused: dict[int, float] = {}
            for rank, idx in enumerate(top_d, start=1):
                fused[idx] = fused.get(idx, 0.0) + weight / (RRF_K + rank)
            for rank, h in enumerate(b_hits, start=1):
                idx = cid_to_i[h["chunk_id"]]
                fused[idx] = fused.get(idx, 0.0) + (1.0 - weight) / (RRF_K + rank)
            order = sorted(fused, key=lambda i: -fused[i])[:depth]
            tf = "context_text" if use_hdr else "text"
            cands_by_i[idx_p] = [
                {
                    "chunk_id": ch[i]["chunk_id"],
                    "page": ch[i]["page"],
                    "score_text": ch[i].get(tf, ch[i]["text"]),
                    "init_rank": r,
                }
                for r, i in enumerate(order, start=1)
            ]

    # Collect top-5 bank candidates per probe for NLI before freeing minilm
    near_by_i: list[list[str]] = []
    for p, v in zip(probes, pvecs, strict=True):
        bank, bvecs = banks[p["report"]]
        sims = bvecs @ v
        near_by_i.append(
            [bank[int(i)]["question"] for i in np.argsort(-sims)[:5] if sims[int(i)] >= 0.5]
        )

    builder.encoders.clear()
    builder.built.clear()
    gc.collect()

    # Stage 2: cross-encoder only (rerank + confidence)
    from sentence_transformers import CrossEncoder

    pairs: list[tuple[str, str]] = []
    pidx: dict[tuple[str, str], int] = {}
    for idx_p, cands in cands_by_i.items():
        qt = probes[idx_p]["text"]
        for c in cands:
            pair = (qt, c["score_text"])
            if pair not in pidx:
                pidx[pair] = len(pairs)
                pairs.append(pair)
    cross = CrossEncoder(CROSS_NAME, max_length=256, device="cpu")
    rr_scores = np.empty(len(pairs), dtype="float32")
    for s_i in range(0, len(pairs), 1000):
        e_i = min(s_i + 1000, len(pairs))
        rr_scores[s_i:e_i] = cross.predict(pairs[s_i:e_i], batch_size=8, show_progress_bar=False)
        print(f"  rerank {e_i}/{len(pairs)}", flush=True)
    del cross
    gc.collect()

    hits_by_i: list[list[dict]] = []
    conf_by_i: list[float | None] = []
    for idx_p, p in enumerate(probes):
        cands = cands_by_i[idx_p]
        qt = p["text"]
        for c in cands:
            c["rr"] = float(rr_scores[pidx[(qt, c["score_text"])]])
        by_sc = sorted(cands, key=lambda c: -c["rr"])
        if blend < 1.0:
            rr_rank = {c["chunk_id"]: r for r, c in enumerate(by_sc, start=1)}
            ranked = sorted(
                cands,
                key=lambda c: (
                    -(
                        blend / (BLEND_K + rr_rank[c["chunk_id"]])
                        + (1.0 - blend) / (BLEND_K + c["init_rank"])
                    )
                ),
            )
        else:
            ranked = by_sc
        top5, seen = [], set()
        for c in ranked:
            if spec.get("dedupe") and c["page"] in seen:
                continue
            seen.add(c["page"])
            top5.append({"page": c["page"], "text": "", "rerank_score": c["rr"]})
            if len(top5) == 5:
                break
        hits_by_i.append(top5)
        conf_by_i.append(max(h["rerank_score"] for h in top5) if top5 else None)

    # Stage 3: NLI only (batched over unique directed pairs)
    nli_pairs: list[tuple[str, str]] = []
    nli_idx: dict[tuple[str, str], int] = {}
    for p, near_qs in zip(probes, near_by_i, strict=True):
        for eq in near_qs:
            for pair in ((p["text"], eq), (eq, p["text"])):
                if pair not in nli_idx:
                    nli_idx[pair] = len(nli_pairs)
                    nli_pairs.append(pair)
    nli_probs = np.zeros((len(nli_pairs), 3), dtype="float64")
    if nli_pairs:
        nli_model = CrossEncoder(NLI_NAME, device="cpu")
        for s_i in range(0, len(nli_pairs), 1000):
            e_i = min(s_i + 1000, len(nli_pairs))
            logits = np.asarray(
                nli_model.predict(nli_pairs[s_i:e_i], batch_size=16, show_progress_bar=False),
                dtype="float64",
            )
            ex = np.exp(logits - logits.max(axis=1, keepdims=True))
            nli_probs[s_i:e_i] = ex / ex.sum(axis=1, keepdims=True)
            print(f"  nli {e_i}/{len(nli_pairs)}", flush=True)
        del nli_model
        gc.collect()

    prepped, to_cache = [], []
    for idx_p, (p, v, near_qs) in enumerate(zip(probes, pvecs, near_by_i, strict=True)):
        nli_map = {
            eq: float(
                min(nli_probs[nli_idx[(p["text"], eq)], 1], nli_probs[nli_idx[(eq, p["text"])], 1])
            )
            for eq in near_qs
        }
        prepped.append(
            {**p, "qvec": v, "hits": hits_by_i[idx_p], "conf": conf_by_i[idx_p], "nli": nli_map}
        )
        to_cache.append({"hits": hits_by_i[idx_p], "conf": conf_by_i[idx_p], "nli": nli_map})

    if use_cache:
        CACHE.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(to_cache), encoding="utf-8")
    return prepped, banks


def setup(split: str, kinds: tuple[str, ...] | None = None):
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    spec = next(s["spec"] for s in frozen["setups"] if s["name"] == "final")
    entries = [e for e in verified.load() if e["auto_verified"]]
    probes = [p for p in load_probes(split) if kinds is None or p["kind"] in kinds]
    attach_gold(probes, {e["id"]: e for e in entries})
    builder = Builder()
    prepped, banks = _prepare_sequential(probes, spec, builder, entries, split)
    return prepped, banks, builder, spec


def tune() -> None:
    prepped, banks, _, _ = setup("dev")
    cfg, grid = tune_router(prepped, banks)
    thr, table = tune_abstain(prepped, banks, cfg)
    sim_only = [
        g
        for g in grid
        if not g["use_slots"]
        and not g["use_structured_slots"]
        and g["min_overlap"] == 0
        and g["nli_threshold"] is None
        and g["false_verified_all"] == 0
    ]
    frozen = {
        "rule": "Most correct Verified answers on dev paraphrases with zero false Verified "
        "answers on dev near-misses, unseen and out-of-scope probes; then the abstain "
        "threshold with the best abstention F1 on dev.",
        "router": {
            "sim_threshold": cfg.sim_threshold,
            "use_slots": cfg.use_slots,
            "use_structured_slots": cfg.use_structured_slots,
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
        r.get("use_structured_slots", False),
    )


def _paired_router_gaps(new_rows: list[dict], old_rows: list[dict]) -> dict:
    """Paired bootstrap CI and exact McNemar test for new router against previous router."""
    para_new = [
        int(r["result"].route == "verified" and r["result"].entry_id == r["probe"]["target"])
        for r in new_rows
        if r["probe"]["kind"] == "paraphrase"
    ]
    para_old = [
        int(r["result"].route == "verified" and r["result"].entry_id == r["probe"]["target"])
        for r in old_rows
        if r["probe"]["kind"] == "paraphrase"
    ]
    in_kinds = ("paraphrase", "near_miss", "unseen")
    abst_new = [
        int(r["result"].route == "abstain") for r in new_rows if r["probe"]["kind"] in in_kinds
    ]
    abst_old = [
        int(r["result"].route == "abstain") for r in old_rows if r["probe"]["kind"] in in_kinds
    ]
    oos_new = [
        int(r["result"].route == "abstain")
        for r in new_rows
        if r["probe"]["kind"] == "out_of_scope"
    ]
    oos_old = [
        int(r["result"].route == "abstain")
        for r in old_rows
        if r["probe"]["kind"] == "out_of_scope"
    ]
    return {
        "verified_coverage": paired_gap(para_new, para_old) if para_new else {},
        "false_abstention": paired_gap(abst_new, abst_old) if abst_new else {},
        "abstention_recall": paired_gap(oos_new, oos_old) if oos_new else {},
    }


def test() -> None:
    fr = json.loads(FROZEN_ROUTER.read_text(encoding="utf-8"))
    prepped, banks, _, _ = setup("test")
    r = fr["router"]
    base = cfg_from(r)
    cfgs = {
        "router": base,
        "previous_router": PREVIOUS_ROUTER,
        "no_nli": replace(base, nli_threshold=None),
        "no_slot_rule_no_nli": replace(
            base, use_slots=False, use_structured_slots=False, nli_threshold=None
        ),
        "similarity_only_tuned": replace(
            base,
            sim_threshold=(fr["sim_only_best"] or {"sim_threshold": base.sim_threshold})[
                "sim_threshold"
            ],
            use_slots=False,
            use_structured_slots=False,
            min_overlap=0.0,
            nli_threshold=None,
        ),
        "no_bank_guard": replace(base, bank_guard=False),
        "never_abstain": replace(base, abstain_below=None),
    }
    out: dict[str, Any] = {}
    all_rows: dict[str, list[dict]] = {}
    for name, cfg in cfgs.items():
        rows = run_config(prepped, banks, cfg)
        all_rows[name] = rows
        s = summarize(rows)
        out[name] = {"config": cfg.__dict__, "counts": s, "metrics": metrics_block(s)}
    out["paired_vs_previous"] = _paired_router_gaps(all_rows["router"], all_rows["previous_router"])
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
    names = [k for k in out if k not in ("probe_counts", "paired_vs_previous")]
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
    pv = out.get("paired_vs_previous") or {}
    if pv:
        lines += ["", "## Paired comparison: router against previous_router", ""]
        for metric, g in pv.items():
            if not g:
                continue
            lines.append(
                f"- {metric}: gap {g['gap']:+.3f} ({g['ci_low']:+.3f} to {g['ci_high']:+.3f}), "
                f"only new {g['only_model']}, only previous {g['only_baseline']}, "
                f"exact p = {g['p_value']:.6f}"
            )
    return "\n".join(lines) + "\n"


MAX_ANSWER_PAGE_CHARS = 8000


def expand_pages(
    hits: list[dict], pages: list[dict], max_chars: int = MAX_ANSWER_PAGE_CHARS
) -> list[dict]:
    """Turn retrieved chunk hits into full-page excerpts so tables keep their headers and units."""
    by_page = {p["page"]: p["text"] for p in pages}
    seen: set[int] = set()
    out: list[dict] = []
    for h in hits:
        pg = h["page"]
        if pg in seen or pg not in by_page:
            continue
        seen.add(pg)
        out.append({"page": pg, "text": by_page[pg][:max_chars]})
    return out


def answers(split: str = "test", limit: int | None = None) -> None:
    """Write answers for unverified probes and score numeric accuracy and citations."""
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
    prepped, banks, builder, _ = setup(split)
    rows = run_config(prepped, banks, cfg)
    todo = [x for x in rows if x["probe"]["kind"] == "unseen" and x["result"].route == "unverified"]
    if limit is not None:
        todo = todo[:limit]
    stem = "answers_test" if split == "test" else "answers_dev"
    partial = REPORTS / f"{stem}.partial.jsonl"
    out = (
        [json.loads(x) for x in partial.read_text("utf-8").splitlines() if x]
        if partial.exists()
        else []
    )
    done = {o["id"] for o in out}
    for x in todo:
        p = x["probe"]
        e = entries[p["target"]]
        if e["id"] in done:
            continue
        page_hits = expand_pages(x["result"].hits, builder.pages[p["report"]])
        res = _answer_with_retry(generate, p["text"], page_hits, max_repairs=1)
        out.append(
            {
                "id": e["id"],
                "type": e["answer_type"],
                "repaired": bool(res.get("repaired", False)),
                **score_answer(e, res),
            }
        )
        with partial.open("a", encoding="utf-8") as f:
            f.write(json.dumps(out[-1]) + "\n")
        print(len(out), "/", len(todo), flush=True)
    prev_path = REPORTS / f"{stem}.json"
    prev_rows = json.loads(prev_path.read_text("utf-8")) if prev_path.exists() else []
    (REPORTS / f"{stem}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    summary = summarize_answers(out)
    summary["repaired"] = sum(bool(r.get("repaired")) for r in out)
    summary["rates"] = {
        k: summary[k] / n if n else None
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
    if prev_rows:
        prev_by_id = {r["id"]: r for r in prev_rows}
        shared = [(r, prev_by_id[r["id"]]) for r in out if r["id"] in prev_by_id]
        shared_num = [(a, b) for a, b in shared if a["type"] == "numeric"]
        summary["paired_vs_previous"] = {
            "n_shared": len(shared),
            "n_shared_numeric": len(shared_num),
            "numeric_correct": (
                paired_gap(
                    [int(a["correct"]) for a, _ in shared_num],
                    [int(b["correct"]) for _, b in shared_num],
                )
                if shared_num
                else {}
            ),
            "cited_gold_page": (
                paired_gap(
                    [int(a["cites_gold_page"]) for a, _ in shared],
                    [int(b["cites_gold_page"]) for _, b in shared],
                )
                if shared
                else {}
            ),
            "citation_check_ok": (
                paired_gap(
                    [int(a["citation_ok"]) for a, _ in shared],
                    [int(b["citation_ok"]) for _, b in shared],
                )
                if shared
                else {}
            ),
        }
    out_summary = REPORTS / (
        "answers_summary.json" if split == "test" else "answers_dev_summary.json"
    )
    out_summary.write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary))


def _answer_with_retry(
    generate, question: str, hits: list[dict], tries: int = 6, max_repairs: int = 0
) -> dict:
    """generate.answer, paced for the free tier (15 requests a minute) and retried on errors."""
    import time
    from concurrent.futures import ThreadPoolExecutor

    for attempt in range(tries):
        pool = ThreadPoolExecutor(max_workers=1)
        try:
            call = (
                (lambda: generate.answer(question, hits, max_repairs=max_repairs))
                if max_repairs > 0
                else (lambda: generate.answer(question, hits))
            )
            res = pool.submit(call).result(timeout=90)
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
    ap.add_argument("--split", choices=("dev", "test"), default="test")
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    import torch

    torch.set_num_threads(4)
    if a.step == "answers":
        answers(split=a.split, limit=a.limit)
    else:
        {"dev": tune, "test": test}[a.step]()
