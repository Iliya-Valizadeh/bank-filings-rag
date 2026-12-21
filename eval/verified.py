"""The verified question bank: eval/verified_questions.yaml.

Each entry is a question, its answer, the exact quote that supports it, the page, and the
report it comes from. Two flags say how far it was checked:

  auto_verified   a script confirmed the quote is on that page of the report's text
                  (after whitespace and case are normalized). Set by this module, never
                  by hand.
  human_reviewed  Iliya checked the answer on the page himself. False unless he marked
                  it. The 12 questions he checked by hand are the only true ones. He has
                  read all 30 original questions, but only those 12 answers on the page.

A script finding the quote does not prove the answer is right or the question is well
written. It proves the quote was not invented and the page number is not wrong.

  python -m eval.verified check     exit 1 if any auto_verified quote is not on its page
  python -m eval.verified refresh   re-run the check and rewrite the auto_verified flags
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

from eval.metrics import normalize
from eval.sources import load_sources, page_texts

YAML_PATH = Path(__file__).parent / "verified_questions.yaml"
QUOTE_MIN, QUOTE_MAX = 20, 300
FIELDS = (
    "id",
    "source",
    "question",
    "answer",
    "answer_type",
    "quote",
    "page",
    "also_on_pages",
    "split",
    "origin",
    "auto_verified",
    "human_reviewed",
)


def load(path: Path = YAML_PATH) -> list[dict]:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))["questions"]


def save(entries: list[dict], path: Path = YAML_PATH, header: str = "") -> None:
    body = yaml.safe_dump(
        {"questions": [{k: e[k] for k in FIELDS if k in e} for e in entries]},
        sort_keys=False,
        allow_unicode=True,
        width=100,
    )
    Path(path).write_text(header + body, encoding="utf-8")


def pages_with_quote(quote: str, texts: dict[int, str]) -> list[int]:
    """Every page of the report whose text holds the quote."""
    q = normalize(quote)
    return sorted(p for p, t in texts.items() if q in normalize(t))


def check_entry(entry: dict, texts: dict[int, str]) -> str:
    """'ok', or the reason the entry's quote does not hold up on its stated page."""
    q = normalize(entry.get("quote", ""))
    if not QUOTE_MIN <= len(q) <= QUOTE_MAX:
        return f"quote is {len(q)} characters, must be {QUOTE_MIN} to {QUOTE_MAX}"
    page = entry["page"]
    if page not in texts:
        return f"page {page} is not in the report text"
    if q not in normalize(texts[page]):
        return f"quote is not on page {page}"
    return "ok"


def check_all(entries: list[dict], only_auto: bool = True) -> list[tuple[str, str]]:
    """(id, reason) for every entry that fails. Needs the PDFs, via eval/sources.yaml."""
    sources = load_sources()
    cache: dict[str, dict[int, str]] = {}
    bad = []
    for e in entries:
        if only_auto and not e["auto_verified"]:
            continue
        sid = e["source"]
        if sid not in cache:
            cache[sid] = page_texts(sid, sources[sid])
        reason = check_entry(e, cache[sid])
        if reason != "ok":
            bad.append((e["id"], reason))
    return bad


def refresh(entries: list[dict]) -> list[dict]:
    """Set auto_verified from a fresh check of every entry."""
    failing = {i for i, _ in check_all(entries, only_auto=False)}
    for e in entries:
        e["auto_verified"] = e["id"] not in failing
    return entries


def counts(entries: list[dict], probes_path: Path | None = None) -> dict:
    """Question counts by split, report and flag, and probe counts by split and kind."""
    import json
    from collections import Counter

    out: dict = {
        "all": len(entries),
        "auto_verified": sum(e["auto_verified"] for e in entries),
        "human_reviewed": sum(e["human_reviewed"] for e in entries),
        "numeric": sum(e["answer_type"] == "numeric" for e in entries),
        "dev": sum(e["split"] == "dev" for e in entries),
        "test": sum(e["split"] == "test" for e in entries),
        "drafted": sum(e["origin"] == "drafted" for e in entries),
        "by_report_split": {
            f"{s}/{p}": n
            for (s, p), n in sorted(Counter((e["source"], e["split"]) for e in entries).items())
        },
    }
    if probes_path and Path(probes_path).exists():
        rows = [json.loads(x) for x in Path(probes_path).read_text("utf-8").splitlines() if x]
        out["probes"] = {
            f"{s}/{k}": n
            for (s, k), n in sorted(Counter((r["split"], r["kind"]) for r in rows).items())
        }
    return out


def gold_pages(entry: dict) -> list[int]:
    return sorted({entry["page"], *entry.get("also_on_pages", [])})


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "check":
        qs = load()
        bad = check_all(qs)
        for i, why in bad:
            print(f"{i}: {why}")
        print(
            f"{len(qs)} entries, {sum(e['auto_verified'] for e in qs)} auto_verified, "
            f"{len(bad)} fail"
        )
        sys.exit(1 if bad else 0)
    if cmd == "refresh":
        qs = refresh(load())
        text = YAML_PATH.read_text(encoding="utf-8")
        head = "".join(line + "\n" for line in text.splitlines() if line.startswith("#"))
        save(qs, header=head)
        print("refreshed", sum(e["auto_verified"] for e in qs), "of", len(qs))
    elif cmd == "counts":
        import json

        from eval.make_probes import PROBES

        out = Path(__file__).resolve().parents[1] / "reports" / "question_counts.json"
        out.write_text(json.dumps(counts(load(), PROBES), indent=1), encoding="utf-8")
        print(out)
    else:
        print(__doc__)
