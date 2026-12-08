"""Check a held-out question set against the format in docs/heldout_protocol.md.

Run:  python -m eval.check_heldout eval/heldout/<document> [--pdf PATH]

The folder holds manifest.json and questions.jsonl. This script reads them and prints
every problem it finds. It needs no model. With --pdf it also checks that each evidence
quote is on its page, and that the PDF is the one the manifest names. It exits 1 if
anything is wrong. It does not run a search and it does not score anything.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from eval.check_gold import check_quote

QUESTION_SOURCES = ("earnings_call", "written_blind", "script_sampled")
VERIFIED_BY = ("hand", "quote")
MANIFEST_FIELDS = (
    "document",
    "bank",
    "report",
    "pdf_file",
    "pdf_sha256",
    "page_count",
    "questions_sha256",
)
_SHA256 = re.compile(r"[0-9a-f]{64}")


def sha256_of(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_manifest(manifest: dict) -> list[str]:
    problems = [f"manifest: missing {f}" for f in MANIFEST_FIELDS if f not in manifest]
    for f in ("pdf_sha256", "questions_sha256"):
        if f in manifest and not _SHA256.fullmatch(str(manifest[f])):
            problems.append(f"manifest: {f} must be 64 lowercase hex characters")
    count = manifest.get("page_count")
    if "page_count" in manifest and not (isinstance(count, int) and count > 0):
        problems.append("manifest: page_count must be a whole number above 0")
    return problems


def validate_rows(rows: list[dict], manifest: dict | None = None) -> list[str]:
    """Problems with the question rows, one string each. An empty list means they pass."""
    problems = []
    last_page = (manifest or {}).get("page_count")
    document = (manifest or {}).get("document")
    if [r.get("id") for r in rows] != list(range(1, len(rows) + 1)):
        problems.append("ids must run 1, 2, 3, ... with no gaps, in file order")
    for r in rows:
        who = f"id {r.get('id')}"
        for field in ("question", "source_detail", "answer"):
            if not str(r.get(field, "")).strip():
                problems.append(f"{who}: {field} is empty or missing")
        if r.get("question_source") not in QUESTION_SOURCES:
            problems.append(f"{who}: question_source must be one of {QUESTION_SOURCES}")
        if document is not None and r.get("document") != document:
            problems.append(f"{who}: document must be {document!r}")
        pages = r.get("source_pages")
        if not (
            isinstance(pages, list)
            and pages
            and pages == sorted(set(pages))
            and all(isinstance(p, int) and p >= 1 for p in pages)
        ):
            problems.append(f"{who}: source_pages must be a sorted list of page numbers from 1")
        elif last_page and pages[-1] > last_page:
            problems.append(f"{who}: source_pages goes past page {last_page}")
        answer_any = r.get("answer_any")
        if answer_any is not None and not (
            isinstance(answer_any, list)
            and answer_any
            and all(isinstance(a, str) and a.strip() for a in answer_any)
        ):
            problems.append(f"{who}: answer_any must be null or a list of non-empty strings")
        if r.get("verified_by") not in VERIFIED_BY:
            problems.append(f"{who}: verified_by must be one of {VERIFIED_BY}")
        elif r["verified_by"] == "quote":
            if not answer_any:
                problems.append(f"{who}: a quote question needs answer_any")
            if r.get("evidence_page") not in (pages or []):
                problems.append(f"{who}: evidence_page must be one of source_pages")
            quote = str(r.get("evidence_quote", ""))
            verdict = check_quote(quote, quote, answer_any or [])
            if verdict != "ok":
                problems.append(f"{who}: evidence_quote: {verdict}")
    return problems


def check_against_pdf(rows: list[dict], pages: list[dict]) -> list[str]:
    """Quote rows only: the quote must be on the page it names."""
    text = {p["page"]: p["text"] for p in pages}
    problems = []
    for r in rows:
        if r.get("verified_by") != "quote":
            continue
        page = r.get("evidence_page")
        verdict = check_quote(r["evidence_quote"], text.get(page, ""), r.get("answer_any") or [])
        if verdict != "ok":
            problems.append(f"id {r['id']}: page {page}: {verdict}")
    return problems


def load_folder(folder: Path) -> tuple[dict, list[dict]]:
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    lines = (folder / "questions.jsonl").read_text(encoding="utf-8").splitlines()
    return manifest, [json.loads(line) for line in lines if line.strip()]


def check_folder(folder: Path, pdf: Path | None = None) -> list[str]:
    manifest, rows = load_folder(folder)
    problems = validate_manifest(manifest) + validate_rows(rows, manifest)
    if manifest.get("questions_sha256") != sha256_of(folder / "questions.jsonl"):
        problems.append("questions.jsonl has changed since the manifest was written")
    if pdf is not None:
        if sha256_of(pdf) != manifest.get("pdf_sha256"):
            problems.append("the PDF is not the one the manifest names (sha256 differs)")
        from bank_filings_rag import ingest

        pages = ingest.load_pages(pdf, with_blocks=False)
        if len(pages) > manifest.get("page_count", 0):
            problems.append("the PDF has more pages than page_count")
        problems += check_against_pdf(rows, pages)
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--pdf", type=Path)
    args = ap.parse_args(argv)
    problems = check_folder(args.folder, args.pdf)
    for p in problems:
        print("PROBLEM:", p)
    print(f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
