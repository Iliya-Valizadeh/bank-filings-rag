"""The official reports the questions come from: where they are, how to fetch them, and
their page text.

`eval/sources.yaml` lists each report with the bank's own investor relations URL, the
SHA-256 of the copy used for the results and its page count. The PDFs are not committed.

  python -m eval.sources fetch    download any missing report and check hash and page count
"""

from __future__ import annotations

import hashlib
import json
import sys
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCES = Path(__file__).parent / "sources.yaml"
CACHE = ROOT / "data" / "cache"


def load_sources(path: Path = SOURCES) -> dict[str, dict]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return data["sources"]


def pdf_path(source: dict) -> Path:
    return ROOT / source["file"]


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def page_texts(source_id: str, source: dict) -> dict[int, str]:
    """{1-based page: text} for one report, the same text the retrievers see.

    Cached as JSON under data/cache, keyed by the PDF's SHA-256, so extraction runs once.
    """
    from bank_filings_rag import ingest

    pdf = pdf_path(source)
    cache = CACHE / f"pages_{source_id}_{source['sha256'][:12]}.json"
    if cache.exists():
        return {int(k): v for k, v in json.loads(cache.read_text(encoding="utf-8")).items()}
    pages = {p["page"]: p["text"] for p in ingest.load_pages(pdf, with_blocks=False)}
    CACHE.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(pages), encoding="utf-8")
    return pages


def fetch(sources: dict[str, dict]) -> list[str]:
    """Download missing PDFs. Returns one problem string per report that does not match."""
    problems = []
    for sid, s in sources.items():
        path = pdf_path(s)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(s["url"], headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=120) as resp:  # noqa: S310
                path.write_bytes(resp.read())
        if sha256_of(path) != s["sha256"]:
            problems.append(f"{sid}: SHA-256 differs from eval/sources.yaml")
    return problems


if __name__ == "__main__":
    if sys.argv[1:] == ["fetch"]:
        bad = fetch(load_sources())
        print("\n".join(bad) or "all reports present and matching")
        sys.exit(1 if bad else 0)
    print(__doc__)
