# 0009: A verified question bank, a trusted router and a larger split

Date: 2026-12-21. Status: accepted.

## Context

A bank that lets staff ask questions of its own reports wants verified answers first, an
honest "not found" when the report does not say, and a test set large enough that the
numbers mean something. The old [answer key](../glossary.md#answer-key) had 30 test questions, and a gap of 0.20 between
two setups could not be told from chance.

## Decision

1. `eval/verified_questions.yaml` holds every question with its answer, an exact quote, the
   page and the report. `auto_verified` means a script found the quote on that page.
   `human_reviewed` is true only for the 12 answers Iliya checked on the page himself.
2. The 66 questions from the old key are all dev: they were already used to pick setups.
   New questions were drafted by a language model from pages sampled with a seeded shuffle,
   kept only if the quote is verbatim on the page, and sent to test with probability 0.6 by
   a hash of the id. Test therefore holds only questions no earlier choice has seen.
3. The router (`src/bank_filings_rag/router.py`) returns Verified, Unverified or Not found.
   A verified match needs a close question [embedding](../glossary.md#embedding) and the same slots: years, numbers,
   acronyms and names. Thresholds are tuned on dev probes only and frozen
   (`eval/frozen_router.json`) before test probes are scored.
4. Retrieval is tuned on dev only and frozen (`eval/frozen_setups_v2.json`) before test.

## Consequences

The quote check proves the quote is on the page. It does not prove the question is good or
the answer is right, and the drafting model may favour questions that are easy to quote.
The paraphrase, [near-miss](../glossary.md#near-miss) and out-of-scope probes are labelled by how they were made, and
nobody has read them one by one. Two reports besides RBC's are added, from each bank's own
investor relations site, so test now spans three banks.
