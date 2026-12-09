# Held-out test on a second bank's report: the protocol

This page is a plan. Nothing in it has been run, and no second report has been
downloaded. It is written before any held-out question exists, so that the rules cannot
be bent after a result is known.

## Why a held-out test

Every number in the README comes from questions that I wrote, or proposed, while
looking at RBC's 2024 report and its search results. The best setup was picked on those
same questions. So the README cannot say how the search does on questions it was not
tuned on, or on another bank's report. A [held-out](glossary.md#held-out-questions) set
answers that, once.

## What gets tested

Two setups only, fixed in advance. There is no choosing between setups on the held-out
questions.

- The headline setup: whole pages with [hybrid search](glossary.md#hybrid-search).
- The [baseline](glossary.md#baseline): fixed 180-word [chunks](glossary.md#chunk) with
  [dense search](glossary.md#dense-search).

The code is the commit that holds the freeze (see "The order of work"). No setting is
tuned on the [held-out questions](glossary.md#held-out-questions), including the fusion constant, the [chunk](glossary.md#chunk) size and k.

## The order of work

1. Choose the report. One bank, one fiscal year, one PDF, in English. I do not
   choose it by looking at how the search does on it. The PDF goes in `data/raw/`, and
   its sha256 goes in the manifest.
2. Write the questions (rules below), with their answer pages. Do not run any search.
3. Validate with `python -m eval.check_heldout eval/heldout/<document> --pdf <PDF>`.
   It checks the format, the quotes against the PDF and the PDF's hash.
4. Freeze. Commit the folder, then tag the commit `heldout-<document>-frozen`. From
   this point `questions.jsonl` does not change. The manifest holds its sha256, and the
   check above fails if the file is edited.
5. Run once. Run the two setups on the frozen questions and write one result file,
   `reports/heldout_<document>.json`. The file records the code commit, the freeze tag
   and the date. A runner for this is not written yet. It must call the same
   `eval/evaluate.py` functions and add nothing new to the scoring.
6. Report what is below, whatever it shows. Then stop.

If a bug turns up after the run, I report both runs and say why there were two. I never
replace the first result without saying so.

## Where the questions come from

A held-out set is only worth something if its questions are phrased the way real users
phrase them. The 30 questions I have often use the report's own words, which favours
keyword search (see [docs/whats_weak.md](whats_weak.md)). So the held-out questions come
from outside, in this order of preference:

1. Analyst questions from earnings-call transcripts for the same bank and year.
   I may export these from a Bloomberg terminal later. Take every analyst question
   in the call, in the order asked, that asks for a figure or a fact that the annual
   report states. Skip questions about outlook, opinion or anything the report does not
   state. The rule is written down and applied before any search result is seen, so I
   cannot pick the questions the search gets right. Record the call and the position of
   the question in `source_detail`.
2. Questions written without looking at search results, by someone who has not read
   the report's wording for that fact. This takes a second person.
3. Pages sampled by seed, with a question written from each page, as for Q31 to Q44
   in the main [answer key](glossary.md#answer-key). These are the weakest source, because the page decides the
   wording.

Transcripts from Bloomberg are licensed content. The questions are short, but check the
terms before committing any transcript text to a public repository. Commit the
questions, never the transcripts. A reworded question is allowed if the meaning is
unchanged. Say so in `source_detail`.

## How many questions

The aim is at least 60 questions. <!-- not-a-claim --> This is a plan figure, not a
result. Here is the reasoning. In the first test, the setups disagreed on a third of the
questions, and the headline setup won 8 of the 10 disagreements, with an exact p-value of
0.109. With 60 questions and the same rate of disagreement, there would be about 20
disagreements. <!-- not-a-claim --> A split of 15 to 5 would then give p of about 0.04,
by the same [exact test](glossary.md#exact-test). <!-- not-a-claim --> If the true gap is smaller than the one seen
so far, even that will not be enough, and the report will say the held-out set was too
small to tell. Fewer than 60 questions is allowed. It must be reported as underpowered.
<!-- not-a-claim -->

## What gets reported

One primary result, fixed now:

- [hit@5](glossary.md#hit5) for each setup on all held-out questions, each with a 95% interval, and
- the [paired gap](glossary.md#paired-gap) between the two setups on the same questions,
  with its 95% interval and the [exact test](glossary.md#exact-test) p-value.

Beside it, never in place of it, two groups:

- hand-checked questions: the answer page was found by reading the report, and
- script-checked questions: the answer page was found by the quote check in
  `eval/check_gold.py`, not by reading.

If the two groups disagree, the README says so. The primary result stays the one on all
questions, even if one group looks better. The held-out numbers go next to the RBC ones
in the README, in the same table, with the document named in the header.

## File format

Everything lives in one folder per report: `eval/heldout/<document>/`. The `<document>`
name is a short id such as `bank_2025`, lowercase, with `_` between words.

### `manifest.json`

```json
{
  "document": "example_2025",
  "bank": "EXAMPLE BANK (placeholder, not a real bank)",
  "report": "Example Annual Report 2025",
  "pdf_file": "data/raw/example_2025.pdf",
  "pdf_sha256": "<64 lowercase hex characters, from the downloaded PDF>",
  "page_count": 120,
  "questions_sha256": "<64 lowercase hex characters, from questions.jsonl at the freeze>"
}
```

### `questions.jsonl`

UTF-8, one JSON object per line, ids from 1 with no gaps. Page numbers are 1-based PDF
page numbers, the same ones `ingest.load_pages` returns, not the numbers printed on the
pages. This example is for the format only. The bank and the figures are made up.

```json
{"id": 1, "question": "What was the total widget ratio at year end?", "question_source": "earnings_call", "source_detail": "EXAMPLE BANK Q4 call, analyst question 3 (placeholder, not a real call)", "document": "example_2025", "source_pages": [7], "answer": "12.3%", "answer_any": ["12.3%"], "verified_by": "quote", "evidence_page": 7, "evidence_quote": "EXAMPLE BANK reports a total widget ratio of 12.3% at year end, up from 11.9%"}
{"id": 2, "question": "Which segment grew fastest?", "question_source": "written_blind", "source_detail": "Written by a second reader before any search was run", "document": "example_2025", "source_pages": [31, 32], "answer": "Segment A", "answer_any": null, "verified_by": "hand"}
```

| Field | Rule |
|---|---|
| `id` | Whole number, 1, 2, 3 and so on, in file order |
| `question` | The question as asked, not shortened to match the report |
| `question_source` | `earnings_call`, `written_blind` or `script_sampled` |
| `source_detail` | Where the wording came from: call, date, position. Never empty |
| `document` | Must equal `document` in the manifest |
| `source_pages` | Sorted list of 1-based PDF pages that hold the answer. No page past `page_count` |
| `answer` | The answer in plain words |
| `answer_any` | Strings that show the answer on a page, or `null` if the answer has no short string |
| `verified_by` | `hand` (I read the page) or `quote` (a script checked a quote) |
| `evidence_page` | `quote` rows only. One of `source_pages` |
| `evidence_quote` | `quote` rows only. Copied from the page, 40 to 300 characters, containing an answer string | <!-- not-a-claim -->

`python -m eval.check_heldout <folder>` checks all of this and exits 1 if anything is
wrong. With `--pdf` it also checks the quotes against the real page text and the PDF's
hash.

## What a held-out run still needs from me

1. The second report. One bank's annual report PDF, which I download myself, because
   no session downloads a document for me. Put it in `data/raw/`. Another large
   Canadian bank in the same fiscal year is the natural choice.
2. The questions. Analyst questions from that bank's earnings-call transcripts,
   exported from Bloomberg, or another source from the list above.
3. Reading time. Every question needs an answer page. A page found by reading counts
   as hand-checked. A page found only by the quote check counts as script-checked. The
   more he reads, the stronger the result.
4. A decision on what to commit. The questions go in the repository. The transcripts
   do not.
5. One run. The [embedding](glossary.md#embedding) model must be on the machine that runs it. After the
   freeze, a run is a single command, so it can be done in a short session.
