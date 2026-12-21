"""Tune retrieval on the dev questions of the verified bank, freeze it, score test once.

  python -m eval.retrieval_v2 dev      walk the stages below on dev only, write
                                       eval/frozen_setups_v2.json and reports/tuning_dev_v2.json
  python -m eval.retrieval_v2 test     score every frozen setup once on test, write
                                       reports/retrieval_test_v2.json and .md

Stages, each starting from the best setup so far (a change is adopted only if dev hit@5
rises, or stays equal and dev MRR rises by at least 0.01, the rule from eval/tune.py):
  1. embedding model (MiniLM or bge-small) and chunking (whole page or fixed windows)
  2. the weight of dense search inside hybrid search
  3. a cross-encoder reranker, small or base-sized, over the top 20 or 30

Each report is indexed on its own, and a question is searched only in its own report. A hit
is any page in the entry's `page` or `also_on_pages`. Embeddings are cached on disk.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
from collections import defaultdict
from pathlib import Path

import numpy as np

from bank_filings_rag import chunking
from bank_filings_rag.config import REPORTS, ROOT
from bank_filings_rag.embed_index import VectorIndex
from bank_filings_rag.rerank import Reranker
from bank_filings_rag.retrieve import BM25Index, HybridIndex, PageDedup
from eval import verified
from eval.metrics import bootstrap_ci, hit_and_rank, paired_gap
from eval.sources import load_sources, page_texts

FROZEN = Path(__file__).parent / "frozen_setups_v2.json"
CACHE = ROOT / "index" / "emb_cache"
N_BOOT = 1000
K = 5
MIN_MRR_GAIN = 0.01
BGE_PREFIX = "Represent this sentence for searching relevant passages: "
EMBEDDERS = {
    "minilm": ("sentence-transformers/all-MiniLM-L6-v2", ""),
    "bge-small": ("BAAI/bge-small-en-v1.5", BGE_PREFIX),
}
RERANKERS = {
    "minilm-l6": "cross-encoder/ms-marco-MiniLM-L-6-v2",
    "minilm-l12": "cross-encoder/ms-marco-MiniLM-L-12-v2",
}
CHUNKS = ("whole_page", "fixed_w100_o0", "fixed_w180_o40", "fixed_w300_o40")
WEIGHTS = (0.35, 0.5, 0.65, 0.8)

BASELINE = {"embed": "minilm", "chunk": "fixed_w180_o40", "weight": None, "dedupe": False}
CURRENT = {"embed": "minilm", "chunk": "whole_page", "weight": 0.5, "dedupe": False}
PREVIOUS_FINAL = {
    "embed": "minilm",
    "chunk": "fixed_w100_o0",
    "weight": 0.35,
    "dedupe": True,
    "rerank": {"model": "minilm-l6", "depth": 20},
}


class CachedEncoder:
    """Wraps a sentence-transformers model and keeps batch encodings on disk.

    A call with many texts (building an index) is cached under the SHA-256 of the model
    name and the texts. A call with one text (a search query) is never cached.
    """

    def __init__(self, model, name: str, cache_dir: Path = CACHE):
        self.model, self.name, self.dir = model, name, cache_dir

    def encode(self, texts, normalize_embeddings=True, **kw):
        if len(texts) < 2:
            return self.model.encode(texts, normalize_embeddings=normalize_embeddings, **kw)
        key = hashlib.sha256((self.name + "\x00" + "\x00".join(texts)).encode()).hexdigest()
        path = self.dir / f"{key[:24]}.npy"
        if path.exists():
            return np.load(path)
        vecs = np.asarray(
            self.model.encode(texts, normalize_embeddings=normalize_embeddings, **kw),
            dtype="float32",
        )
        self.dir.mkdir(parents=True, exist_ok=True)
        np.save(path, vecs)
        return vecs


def make_chunks(name: str, pages):
    if name == "whole_page":
        return chunking.whole_page(pages)
    size, overlap = (int(x[1:]) for x in name.split("_")[1:])
    return chunking.with_page_headers(
        chunking.fixed_words(pages, size=size, overlap=overlap), pages
    )


def to_pages(texts: dict[int, str]) -> list[dict]:
    return [{"page": p, "text": t} for p, t in sorted(texts.items()) if t.strip()]


class Builder:
    """Builds each (report, embedder, chunking) index once and combines it per setup."""

    def __init__(self):
        self.sources = load_sources()
        self.pages = {sid: to_pages(page_texts(sid, s)) for sid, s in self.sources.items()}
        self.encoders: dict[str, CachedEncoder] = {}
        self.built: dict[tuple, tuple] = {}
        self.cross: dict[str, object] = {}
        self.rerank_cache: dict = {}

    def encoder(self, embed: str) -> CachedEncoder:
        if embed not in self.encoders:
            from sentence_transformers import SentenceTransformer

            name, _ = EMBEDDERS[embed]
            self.encoders[embed] = CachedEncoder(SentenceTransformer(name, device="cpu"), name)
        return self.encoders[embed]

    def _base(self, sid: str, embed: str, chunk: str):
        key = (sid, embed, chunk)
        if key not in self.built:
            chunks = make_chunks(chunk, self.pages[sid])
            prefix = EMBEDDERS[embed][1]
            dense = VectorIndex(encoder=self.encoder(embed), query_prefix=prefix).build(chunks)
            self.built[key] = (dense, BM25Index().build(chunks))
        return self.built[key]

    def cross_encoder(self, name: str):
        if name not in self.cross:
            from bank_filings_rag.rerank import load_cross_encoder

            self.cross[name] = load_cross_encoder(RERANKERS[name], max_length=256)
        return self.cross[name]

    def index(self, sid: str, spec: dict):
        dense, bm25 = self._base(sid, spec["embed"], spec["chunk"])
        idx = (
            dense if spec["weight"] is None else HybridIndex.from_built(dense, bm25, spec["weight"])
        )
        if spec.get("rerank"):
            r = spec["rerank"]
            idx = Reranker(
                idx,
                self.cross_encoder(r["model"]),
                depth=r["depth"],
                batch_size=16,
                cache=self.rerank_cache.setdefault(r["model"], {}),
                text_field="context_text" if r.get("header") else "text",
                blend=r.get("blend", 1.0),
            )
        if spec["dedupe"]:
            idx = PageDedup(idx, pool=30)
        return idx


def score(builder: Builder, spec: dict, questions: list[dict]) -> dict:
    by_src = defaultdict(list)
    for q in questions:
        by_src[q["source"]].append(q)
    per_q = {}
    for sid, qs in by_src.items():
        idx = builder.index(sid, spec)
        for q in qs:
            hit, rr = hit_and_rank(idx.search(q["question"], k=K), verified.gold_pages(q))
            per_q[q["id"]] = {"id": q["id"], "source": sid, "hit": hit, "rr": rr}
    rows = [per_q[q["id"]] for q in questions]
    return {
        "hit": statistics.mean(r["hit"] for r in rows),
        "mrr": statistics.mean(r["rr"] for r in rows),
        "per_question": rows,
    }


def better(new: dict, old: dict) -> bool:
    if new["hit"] > old["hit"] + 1e-9:
        return True
    return abs(new["hit"] - old["hit"]) < 1e-9 and new["mrr"] >= old["mrr"] + MIN_MRR_GAIN


def _brief(spec, s):
    return {"spec": spec, "hit": s["hit"], "mrr": s["mrr"]}


def tune() -> None:
    qs = [q for q in verified.load() if q["split"] == "dev" and q["auto_verified"]]
    builder = Builder()
    log: dict = {"n_dev": len(qs), "stages": {}}

    def stage(name, specs, inc_spec, inc_score):
        rows, best_spec, best = [], inc_spec, inc_score
        for spec in specs:
            s = score(builder, spec, qs)
            rows.append(_brief(spec, s))
            print(f"[{name}] {json.dumps(spec)}: hit {s['hit']:.3f} mrr {s['mrr']:.3f}", flush=True)
            if better(s, best):
                best_spec, best = spec, s
        log["stages"][name] = rows
        return best_spec, best

    current, base = score(builder, CURRENT, qs), score(builder, BASELINE, qs)
    s1_specs = [
        {"embed": e, "chunk": c, "weight": 0.5, "dedupe": d}
        for e in EMBEDDERS
        for c in CHUNKS
        for d in ((False,) if c == "whole_page" else (False, True))
    ]
    s1, sc1 = stage("embedding_and_chunking", s1_specs, CURRENT, current)
    s2, sc2 = stage("weight", [{**s1, "weight": w} for w in WEIGHTS], s1, sc1)
    rr_specs = [{**s2, "rerank": {"model": m, "depth": d}} for m in RERANKERS for d in (20, 30)]
    s3, sc3 = stage("reranker", rr_specs, s2, sc2)
    hb_specs = [
        {**s3, "rerank": {**s3["rerank"], "header": hdr, "blend": bl}}
        for hdr in (False, True)
        for bl in (1.0, 0.75)
        if s3.get("rerank") and (hdr or bl < 1.0)
    ]
    s4, sc4 = stage("header_and_blend", hb_specs, s3, sc3) if hb_specs else (s3, sc3)
    setups = [
        {"name": "baseline", "spec": BASELINE, "dev": _brief(BASELINE, base)},
        {"name": "current", "spec": CURRENT, "dev": _brief(CURRENT, current)},
        {"name": "dense_and_chunks", "spec": s1, "dev": _brief(s1, sc1)},
        {"name": "hybrid", "spec": s2, "dev": _brief(s2, sc2)},
        {"name": "previous_final", "spec": s3, "dev": _brief(s3, sc3)},
        {"name": "final", "spec": s4, "dev": _brief(s4, sc4)},
    ]
    frozen = {
        "rule": "Adopt a change only if dev hit@5 rises, or stays equal and dev MRR rises "
        f"by at least {MIN_MRR_GAIN}.",
        "dev_ids": [q["id"] for q in qs],
        "k": K,
        "setups": setups,
    }
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "tuning_dev_v2.json").write_text(json.dumps(log, indent=1), encoding="utf-8")
    FROZEN.write_text(json.dumps(frozen, indent=1), encoding="utf-8")
    print("final:", json.dumps(s3))


def _ci(values):
    lo, hi = bootstrap_ci(values, N_BOOT)
    return [lo, hi]


def test() -> None:
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    qs = [q for q in verified.load() if q["split"] == "test" and q["auto_verified"]]
    builder = Builder()
    results = {}
    for st in frozen["setups"]:
        s = score(builder, st["spec"], qs)
        rows = s["per_question"]
        results[st["name"]] = {
            "spec": st["spec"],
            "hit": s["hit"],
            "hit_ci": _ci([r["hit"] for r in rows]),
            "mrr": s["mrr"],
            "mrr_ci": _ci([r["rr"] for r in rows]),
            "per_question": rows,
        }
        print(st["name"], round(s["hit"], 3), round(s["mrr"], 3), flush=True)
    cur = results["current"]["per_question"]
    gaps = {}
    for name, r in results.items():
        if name == "current":
            continue
        rows = r["per_question"]
        gap = paired_gap([x["hit"] for x in rows], [y["hit"] for y in cur], N_BOOT)
        mrr_d = [x["rr"] - y["rr"] for x, y in zip(rows, cur, strict=True)]
        gaps[name] = {"hit": gap, "mrr": statistics.mean(mrr_d), "mrr_ci": _ci(mrr_d)}
    vs_prev = {}
    if "previous_final" in results and "final" in results:
        prev = results["previous_final"]["per_question"]
        fin = results["final"]["per_question"]
        mrr_p = [x["rr"] - y["rr"] for x, y in zip(fin, prev, strict=True)]
        vs_prev = {
            "hit": paired_gap([x["hit"] for x in fin], [y["hit"] for y in prev], N_BOOT),
            "mrr": statistics.mean(mrr_p),
            "mrr_ci": _ci(mrr_p),
        }
    by_source = {}
    for sid in sorted({q["source"] for q in qs}):
        for name in ("current", "final"):
            rows = [x for x in results[name]["per_question"] if x["source"] == sid]
            by_source[f"{sid}/{name}"] = {
                "n": len(rows),
                "hit": statistics.mean(x["hit"] for x in rows),
                "mrr": statistics.mean(x["rr"] for x in rows),
            }
    out = {
        "n_test": len(qs),
        "setups": results,
        "gaps": gaps,
        "vs_previous_final": vs_prev,
        "by_source": by_source,
    }
    (REPORTS / "retrieval_test_v2.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    (REPORTS / "retrieval_test_v2.md").write_text(render(out, frozen), encoding="utf-8")
    print(render(out, frozen))


def describe(spec: dict) -> str:
    parts = [spec["embed"], spec["chunk"].replace("_", " ")]
    parts.append("dense" if spec["weight"] is None else f"hybrid (dense weight {spec['weight']})")
    if spec["dedupe"]:
        parts.append("one chunk per page")
    if spec.get("rerank"):
        r = spec["rerank"]
        extra = []
        if r.get("header"):
            extra.append("page headers")
        if r.get("blend", 1.0) < 1.0:
            extra.append(f"blend {r['blend']}")
        suffix = f" ({', '.join(extra)})" if extra else ""
        parts.append(f"{r['model']} on top {r['depth']}{suffix}")
    return ", ".join(parts)


def render(res: dict, frozen: dict) -> str:
    lines = [
        "# Retrieval on the test questions of the verified bank",
        "",
        "Generated by `python -m eval.retrieval_v2 test`. Do not edit by hand.",
        "",
        f"{res['n_test']} test questions, each setup scored once. Setups were chosen on dev "
        f"and frozen first (`eval/frozen_setups_v2.json`). Intervals are 95% bootstrap over "
        f"questions, {N_BOOT} resamples. Gaps are paired against the current setup.",
        "",
        "| Setup | What it is | hit@5 | 95% CI | MRR | 95% CI | hit@5 gap | 95% CI | "
        "only this / only current | exact p | MRR gap | 95% CI |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, r in res["setups"].items():
        g = res["gaps"].get(name)
        cells = ("-",) * 6
        if g:
            h = g["hit"]
            cells = (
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
            f"{r['mrr_ci'][0]:.3f} to {r['mrr_ci'][1]:.3f} | " + " | ".join(cells) + " |"
        )
    lines += [
        "",
        "## By report (test)",
        "",
        "| Report and setup | n | hit@5 | MRR |",
        "|---|---|---|---|",
    ]
    for k, v in res["by_source"].items():
        lines.append(f"| {k} | {v['n']} | {v['hit']:.2f} | {v['mrr']:.3f} |")
    lines += [
        "",
        "## Dev scores that chose these setups",
        "",
        "| Setup | dev hit@5 | dev MRR |",
        "|---|---|---|",
    ]
    for st in frozen["setups"]:
        lines.append(f"| {st['name']} | {st['dev']['hit']:.2f} | {st['dev']['mrr']:.3f} |")
    vp = res.get("vs_previous_final")
    if vp:
        h = vp["hit"]
        lines += [
            "",
            "## Paired comparison: final against previous_final (test)",
            "",
            f"- hit@5 gap: {h['gap']:+.3f} ({h['ci_low']:+.3f} to {h['ci_high']:+.3f}), "
            f"only final {h['only_model']}, only previous_final {h['only_baseline']}, "
            f"exact p = {h['p_value']:.3f}",
            f"- MRR gap: {vp['mrr']:+.3f} ({vp['mrr_ci'][0]:+.3f} to {vp['mrr_ci'][1]:+.3f})",
        ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=("dev", "test"))
    a = ap.parse_args()
    import torch

    torch.set_num_threads(2)
    (tune if a.step == "dev" else test)()
