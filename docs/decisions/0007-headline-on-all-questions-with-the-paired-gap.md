# 0007: Headline on all 30 questions, with the paired gap to the baseline

Date: 2026-12-08. Status: accepted. It replaces the headline choice in
[0006](0006-headline-on-hand-checked-questions.md). The hand-checked group stays, as the
second group reported beside the headline.

## Context

Readers keep asking three things: why only 12 questions, why 0.58, and why 0.25.

The old headline was 0.58 for the best setup and 0.25 for the [baseline](../glossary.md#baseline), on the 12
questions whose pages I read myself. It judged the gap between them by whether two
intervals overlapped. That is a weak test. Each interval comes from a separate
resample, and it ignores that both setups were scored on the same questions.

I also said, in [ADR 0001](0001-adopting-the-house-standard.md) section 7, that I was
not picking a new headline after seeing all the rows. This record does change the
headline after the results existed. I am saying so here rather than leaving it to the
git history.

## Options

- Keep the 12-question headline and add a [paired gap](../glossary.md#paired-gap) under it.
- Lead with all 30 questions and the paired gap, and report the 12 beside them.
- Wait until all 30 pages are read by hand.

## Decision

Lead with all 30 questions. Next to the two scores, show the paired gap: the gap in
[hit@5](../glossary.md#hit5) between whole pages with [hybrid search](../glossary.md#hybrid-search) and fixed chunks with [dense search](../glossary.md#dense-search), scored
per question. It comes with two numbers:

- a 95% interval from a [bootstrap](../glossary.md#bootstrap) over the per-question differences, and
- an exact McNemar test, which looks only at the questions where one setup found the
  page and the other did not.

Both are worked out in `eval/metrics.py` and written to `reports/metrics.json`, for the
30 questions (`headline.paired_gap`) and for the 12 (`hand_checked.paired_gap`). The
README, the weak-points list and the report all use those numbers.

The README says in one line why 12: 12 of the 30 pages are ones I read myself, and the
other 18 were checked only by a script. The 12-question result stays on the first
screen, beside the 30.

## What the numbers say

On both groups the headline setup found more pages than the baseline, and the [exact test](../glossary.md#exact-test)
does not separate the gap from zero. The numbers are in the README and in `CLAIMS.md`.
The bootstrap interval stays just above zero on both groups. With so few questions where
the setups disagree, it is too narrow, so the exact test is the one to go by.

## Consequences

- The headline score went up, from 0.58 to 0.70. That is because the group changed, not
  because the search got better. The 12-question score has not moved.
- The 18 added questions are the ones whose pages I proposed after the first results
  were known and have not read. The headline now includes them. If their pages lean
  toward ones the search finds easily, the 30-question score is flattered.
- The best setup was picked on these same 30 questions, out of nine. The test does not
  account for that choice, so the gap is, if anything, overstated.
- There are still no [held-out questions](../glossary.md#held-out-questions). [docs/heldout_protocol.md](../heldout_protocol.md)
  says how a held-out test would be run. Nothing has been run on it.
- `eval/summarize.py` reads the hand-checked flags from the [answer key](../glossary.md#answer-key). It stops with an
  error if the flags no longer match the counts in the saved run, so editing the key
  cannot quietly change the 12.
- This closes the part of ADR 0001, section 7, that left a paired interval open.
