# 0008: Freeze a dev and test split before tuning

Date: 2026-12-20. Status: accepted.

## Context

The 30 questions in the [answer key](../glossary.md#answer-key) were used to pick the best
of nine setups. A reader cannot trust a small gap between setups that were chosen on the
questions they are scored on.

## Decision

The 30 existing questions are the test set. They are not used for any choice from now on.
Questions 31 to 66 are the dev set. They are the 14 questions drawn from a seeded page
sample on 2026-11-16, which no setup has been scored on, and 22 new questions whose answer
text is a verbatim span of one page (`answer_span` in `eval/gold_qa.jsonl`).

Tuning ([chunk](../glossary.md#chunk) size and overlap, the weight between keyword and meaning search, and a
reranker) uses the dev set only. The chosen setups are written to
`eval/frozen_setups.json` and committed before the test set is scored. Each setup is
scored on the test set once.

## Consequences

The dev and test questions come from the same report, so this is a clean split of
questions, not of documents. A second bank's report is still needed for that
([heldout_protocol.md](../heldout_protocol.md)).

The 22 new questions were written by picking pages from a seeded shuffle and skipping
pages with no clean fact. The 14 sample questions have a quote on file, not a span, and
neither group has been read page by page by me.
