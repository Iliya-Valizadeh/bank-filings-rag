import json

import pytest

from eval import check_heldout as ch

QUOTE = "EXAMPLE BANK reports a total widget ratio of 12.3% at year end, up from 11.9%"


def row(i=1, **over):
    base = {
        "id": i,
        "question": "What was the total widget ratio at year end?",
        "question_source": "earnings_call",
        "source_detail": "EXAMPLE BANK Q4 call, analyst question 3 (placeholder, not a real call)",
        "document": "example_2025",
        "source_pages": [7],
        "answer": "12.3%",
        "answer_any": ["12.3%"],
        "verified_by": "quote",
        "evidence_page": 7,
        "evidence_quote": QUOTE,
    }
    return {**base, **over}


MANIFEST = {
    "document": "example_2025",
    "bank": "EXAMPLE BANK",
    "report": "Example Annual Report 2025",
    "pdf_file": "data/raw/example_2025.pdf",
    "pdf_sha256": "a" * 64,
    "page_count": 120,
    "questions_sha256": "b" * 64,
}


def test_a_well_formed_file_has_no_problems():
    rows = [row(1), row(2, verified_by="hand", evidence_page=None, evidence_quote=None)]
    assert ch.validate_manifest(MANIFEST) == []
    assert ch.validate_rows(rows, MANIFEST) == []


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"question": "  "}, "question is empty"),
        ({"question_source": "made_up"}, "question_source must be"),
        ({"document": "other"}, "document must be"),
        ({"source_pages": [9, 7]}, "sorted list"),
        ({"source_pages": []}, "sorted list"),
        ({"source_pages": [0]}, "sorted list"),
        ({"source_pages": [121], "evidence_page": 121}, "past page 120"),
        ({"answer_any": []}, "answer_any must be null"),
        ({"verified_by": "script"}, "verified_by must be"),
        ({"evidence_page": 9}, "evidence_page must be one of source_pages"),
        ({"evidence_quote": "short"}, "evidence_quote: FAIL: quote is"),
        ({"answer_any": ["99.9%"]}, "quote has no answer string"),
        ({"answer_any": None}, "needs answer_any"),
    ],
)
def test_each_kind_of_bad_row_is_reported(change, message):
    problems = ch.validate_rows([row(1, **change)], MANIFEST)
    assert any(message in p for p in problems), problems


def test_ids_must_run_from_one_without_gaps():
    assert ch.validate_rows([row(1), row(3)], MANIFEST)[0].startswith("ids must run")


def test_manifest_problems():
    bad = {k: v for k, v in MANIFEST.items() if k != "bank"} | {"pdf_sha256": "xyz"}
    problems = ch.validate_manifest(bad)
    assert "manifest: missing bank" in problems
    assert any("pdf_sha256 must be 64" in p for p in problems)


def test_quote_must_be_on_its_page_in_the_pdf():
    pages = [{"page": 7, "text": "intro " + QUOTE + " outro"}, {"page": 8, "text": "nothing"}]
    assert ch.check_against_pdf([row(1)], pages) == []
    moved = ch.check_against_pdf([row(1, evidence_page=8, source_pages=[8])], pages)
    assert "quote is not on the stated page" in moved[0]


def test_a_folder_fails_when_the_questions_change_after_the_manifest(tmp_path):
    rows = [row(1)]
    path = tmp_path / "questions.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    manifest = {**MANIFEST, "questions_sha256": ch.sha256_of(path)}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert ch.check_folder(tmp_path) == []
    assert ch.main([str(tmp_path)]) == 0

    path.write_text(path.read_text(encoding="utf-8").replace("12.3%", "12.4%", 1), encoding="utf-8")
    problems = ch.check_folder(tmp_path)
    assert any("has changed since the manifest" in p for p in problems)
    assert ch.main([str(tmp_path)]) == 1


def test_check_folder_with_a_pdf_checks_the_hash_the_page_count_and_the_quotes(
    tmp_path, monkeypatch
):
    pdf = tmp_path / "report.pdf"
    pdf.write_bytes(b"not a real pdf, the loader is replaced below")
    questions = tmp_path / "questions.jsonl"
    questions.write_text(json.dumps(row(1)) + "\n", encoding="utf-8")
    manifest = {
        **MANIFEST,
        "pdf_sha256": ch.sha256_of(pdf),
        "questions_sha256": ch.sha256_of(questions),
    }
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    from bank_filings_rag import ingest

    monkeypatch.setattr(ingest, "load_pages", lambda *_a, **_k: [{"page": 7, "text": QUOTE}])
    assert ch.check_folder(tmp_path, pdf) == []

    monkeypatch.setattr(ingest, "load_pages", lambda *_a, **_k: [{"page": 7, "text": "other"}])
    assert any("not on the stated page" in p for p in ch.check_folder(tmp_path, pdf))

    pdf.write_bytes(b"a different file")
    assert any("sha256 differs" in p for p in ch.check_folder(tmp_path, pdf))
