# Changelog

All notable changes to this project are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and each release matches a
git tag.

## [Unreleased]

### Fixed

- 2026-12-24: a question with the same words as a checked one now gets the checked answer.
  The meaning check could score it just under the limit, and it came back unverified. The
  test results do not change. See `docs/decisions/0010-mcp-server.md`.

### Added

- 2026-12-24: `mcp_server.py`, an [MCP](docs/glossary.md#mcp) server with three read-only tools, so an AI
  assistant can ask the reports and show the page. `eval/mcp_check.py` starts the real
  server and asks it three questions.
- 2026-12-21: normalized banking slot matching (fiscal years, quarters, metrics, qualifiers,
  segments and prefix-negation checks) in `router.py`, abstention F1 tuning and sequential
  low-memory evaluation in `eval/route_eval.py`, page-header [chunk](docs/glossary.md#chunk) context and rank blending
  in `chunking.py` and `rerank.py`, per-sentence number checking in `citations.py`, and
  full-page context with one repair retry in `generate.py`. On test, paraphrase coverage rose
  from 0.27 to 0.66 with 0 of 126 near-misses wrongly Verified, wrong refusals fell from 0.12
  to 0.009, numeric answer accuracy rose to 0.85 (52 of 61), and citation checks rose to 0.91
  (62 of 68). See `reports/router_test.md`, `reports/retrieval_test_v2.md` and
  `reports/answers_summary.json`.
- 2026-12-21: `eval/verified_questions.yaml` (278 questions with quotes, from RBC, TD and BMO reports),
  a quote-on-page check and test, a trusted router (Verified, Unverified or Not found),
  router probes, a larger dev/test split frozen before tuning, and a retrieval upgrade
  (100-word chunks, [hybrid search](docs/glossary.md#hybrid-search), small cross-encoder reranker). See `reports/router_test.md`
  and `reports/retrieval_test_v2.md`.
- 2026-12-20: a dev and test split of the [answer key](docs/glossary.md#answer-key), 22
  new questions with a verbatim `answer_span`, a note on how the 18 script-checked
  questions were checked, `eval/tune.py` (tune on dev, score test once), a weighted
  [hybrid search](docs/glossary.md#hybrid-search), a page-level [chunk](docs/glossary.md#chunk) collapse and a cross-encoder reranker. Tuning found
  no gain on the test questions. See `reports/ablation_test.md`.
- 2026-12-19: `agent.py`, a small loop where a local model (Ollama) can search again
  before answering. Answers are citation-checked and fail closed. Not yet scored on the
  [answer key](docs/glossary.md#answer-key).
- 2026-12-08: `citations.py` reads the page citations back out of a written answer and
  checks them against the retrieved pages. `generate.answer` now returns
  `answer_pages` (what the answer cites) and `citation_check` next to `cited_pages`
  (what was retrieved). Tested with a fake model, never run on a live answer.
- 2026-12-08: tests for `eval/evaluate.py` on toy pages, and for the shape of the
  [answer key](docs/glossary.md#answer-key). The coverage floor is now 80%.

- 2026-12-08: a [paired gap](docs/glossary.md#paired-gap) between the best setup and the
  [baseline](docs/glossary.md#baseline), with a [bootstrap](docs/glossary.md#bootstrap) interval and an [exact test](docs/glossary.md#exact-test),
  in `eval/metrics.py` and `reports/metrics.json`.
  [docs/heldout_protocol.md](docs/heldout_protocol.md) and `eval/check_heldout.py`: the
  plan and the file format for a held-out test on a second bank's report. Nothing has
  been run on a second report.

### Changed

- 2026-12-08: the headline is now all 30 questions with the paired gap, and the
  12 hand-checked questions are reported beside it
  ([ADR 0007](docs/decisions/0007-headline-on-all-questions-with-the-paired-gap.md)).
  `reports/metrics.json` has a `hand_checked` block next to `headline`, and
  `python -m eval.evaluate --from-results` rewrites the comparison report from a saved run.
- 2026-12-08: `ask.py` prints "Retrieved pages" where it printed "Cited pages", since
  those were the pages sent to the model, not the ones the answer cited.

## [1.0.0] - 2026-09-26

### Added

- 2026-07-17: first version of the pipeline: PDF ingest, three chunking strategies,
  [dense search](docs/glossary.md#dense-search) over a local
  [embedding](docs/glossary.md#embedding) index, and cited generation with Gemini.
- 2026-09-24: [BM25](docs/glossary.md#bm25) keyword search and
  [hybrid search](docs/glossary.md#hybrid-search) with
  [reciprocal rank fusion](docs/glossary.md#reciprocal-rank-fusion); a
  [lenient hit](docs/glossary.md#lenient-hit) score alongside the strict one;
  [bootstrap](docs/glossary.md#bootstrap) confidence intervals; 20 more questions in
  the [answer key](docs/glossary.md#answer-key) (30 in total); an error analysis of
  every miss.
- 2026-09-25: a stricter, second check on the answer key's proposed pages
  (`eval/check_gold.py`); two more questions checked by hand, for 12 in total.
- 2026-09-25: adopted the `ds-project-standard` template (Makefile, CI, mypy,
  `reports/metrics.json`, docs checks). Moved the code to `src/bank_filings_rag/`.
  Added `make demo`, which runs on a made-up PDF with no downloads or keys.
- 2026-09-25: the judgment docs this template requires: `docs/eval_plan.md` (written
  after the results, and honest about that), ADRs 0001 to 0006, `docs/whats_weak.md`,
  `DATASHEET.md`, and `docs/ml_test_score.md`.

### Fixed

- 2026-09-25: the README said the [strict hit](docs/glossary.md#strict-hit) score was "defined before I saw any
  results." Git history does not support that; the strict score and the first
  results appeared in the same commit. Reworded to say what the history does show:
  the strict score was the only score at first, and it is the more careful of the two
  scores this project reports.
- 2026-09-25: the README said all 30 answer-key questions pass the first script
  check. The real number is 28 of 30; two questions have no short answer string for
  the script to look for.
