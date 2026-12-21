"""Build the router probes: eval/router_probes.jsonl.

A probe is a question the router should treat in a known way. Four kinds:

  paraphrase    the same question as a bank entry, reworded. Expected: Verified, that entry.
  near_miss     looks like a bank entry but asks a different year, metric or segment, so the
                stored answer would be wrong. Expected: never Verified.
  unseen        a verified question that is NOT in the bank (the other half of the split).
                Expected: not Verified; retrieval should answer it.
  out_of_scope  not answered by the report: a question about another bank's report, or one
                drafted to be unanswerable. Expected: abstain.

Each split has its own bank: half of that split's entries (by a fixed hash). Paraphrases and
near-misses are drafted by an LLM from bank entries only; a script drops any that are
identical to the entry's question. They are labelled by construction, not read by a person,
and the README says so.

  python -m eval.make_probes
"""

from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

from bank_filings_rag.router import banks_named
from eval import llm, verified
from eval.build_verified import SALT
from eval.metrics import normalize
from eval.sources import load_sources

PROBES = Path(__file__).parent / "router_probes.jsonl"
BATCH = 8

PROMPT_PAIR = """You help test a question-answering system that stores verified questions.

For each item below, write:
- "paraphrases": 2 questions that mean exactly the same thing, in different words. Keep the \
bank name, the year or period, every number, and every name of a segment or business. Change \
only the wording and sentence shape.
- "near_misses": 2 questions that look almost the same but ask for a DIFFERENT fact, so the \
stored answer would be wrong. Change exactly one thing in each: the year or period, the \
metric, or the segment or business line. Give "change": "year", "metric" or "segment".

Reply with JSON only: [{{"id": "...", "paraphrases": ["..", ".."], "near_misses": \
[{{"text": "..", "change": ".."}}, {{"text": "..", "change": ".."}}]}}]

ITEMS:
{items}
"""

PROMPT_OOS = """Write 30 questions that sound like questions about {title} but that this report \
does NOT answer. Mix these kinds: events after fiscal 2024, share price or market data on a \
given day, internal information a bank never publishes (salaries of named staff, client names), \
forecasts the report does not make, questions about unrelated topics, and questions about \
details of a branch or a product that an annual report does not list. Every question must name \
{bank}. Reply with a JSON array of 30 strings and nothing else."""


def in_bank(entry_id: str) -> bool:
    return int(hashlib.sha256((SALT + "bank" + entry_id).encode()).hexdigest(), 16) % 2 == 0


def draft_pairs(entries: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for i in range(0, len(entries), BATCH):
        batch = entries[i : i + BATCH]
        items = "\n".join(
            f'{{"id": "{e["id"]}", "question": {json.dumps(e["question"])}}}' for e in batch
        )
        data = llm.parse_json(llm.ask(PROMPT_PAIR.format(items=items)))
        for d in data if isinstance(data, list) else []:
            if isinstance(d, dict) and "id" in d:
                out[d["id"]] = d
        print(f"pairs {min(i + BATCH, len(entries))}/{len(entries)}", flush=True)
    return out


def build_probes(entries: list[dict], pairs: dict[str, dict], oos: dict[str, list[str]], seed: int):
    rng = random.Random(seed)
    probes: list[dict] = []

    def add(split, report, kind, text, target=None, change=None):
        probes.append(
            {
                "id": f"P{len(probes) + 1:04d}",
                "split": split,
                "report": report,
                "kind": kind,
                "text": text,
                "target": target,
                "change": change,
            }
        )

    for e in entries:
        if in_bank(e["id"]):
            d = pairs.get(e["id"], {})
            own = normalize(e["question"])
            for t in d.get("paraphrases", [])[:2]:
                if isinstance(t, str) and normalize(t) != own:
                    add(e["split"], e["source"], "paraphrase", t, e["id"])
            for m in d.get("near_misses", [])[:2]:
                if isinstance(m, dict) and normalize(m.get("text", "")) != own:
                    add(e["split"], e["source"], "near_miss", m["text"], e["id"], m.get("change"))
        else:
            add(e["split"], e["source"], "unseen", e["question"], e["id"])
    # Questions about another bank's report, asked of this one.
    sources = list(load_sources())
    for split in ("dev", "test"):
        named = [e for e in entries if e["split"] == split and banks_named(e["question"])]
        rng.shuffle(named)
        for e in named[:60]:
            other = rng.choice([s for s in sources if s != e["source"]])
            add(split, other, "out_of_scope", e["question"], None, "other_bank")
    for sid, qs in oos.items():
        for q in qs:
            split = (
                "test" if int(hashlib.sha256((SALT + q).encode()).hexdigest(), 16) % 2 else "dev"
            )
            add(split, sid, "out_of_scope", q, None, "unanswerable")
    return probes


def main() -> None:
    entries = [e for e in verified.load() if e["auto_verified"]]
    bank_entries = [e for e in entries if in_bank(e["id"])]
    pairs = draft_pairs(bank_entries)
    sources = load_sources()
    oos = {}
    for sid, s in sources.items():
        data = llm.parse_json(llm.ask(PROMPT_OOS.format(title=s["title"], bank=s["bank"])))
        oos[sid] = [q for q in (data or []) if isinstance(q, str)]
    probes = build_probes(entries, pairs, oos, seed=20261221)
    PROBES.write_text("\n".join(json.dumps(p) for p in probes) + "\n", encoding="utf-8")
    kinds: dict[tuple, int] = {}
    for p in probes:
        kinds[(p["split"], p["kind"])] = kinds.get((p["split"], p["kind"]), 0) + 1
    print(kinds)


if __name__ == "__main__":
    main()
