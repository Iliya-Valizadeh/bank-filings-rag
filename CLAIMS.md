# Claims

Every number in this repo's Markdown files has a row here. Each row says where the
number comes from and which command makes that file. `make check-docs` fails if a
number in the docs has no row, or if a row does not match its source.

Small whole numbers (0 to 10), years, dates and version numbers are skipped. To skip
one line by hand, add the comment `<!-- not-a-claim -->` to it.

| Claim | Value | Source | Command |
|---|---|---|---|
| Hand-checked questions | 12 | `reports/metrics.json#n_questions.verified` | `make eval` |
| Questions in the [answer key](docs/glossary.md#answer-key) | 30 | `reports/metrics.json#n_questions.all` | `make eval` |
| New questions added after the first results (rows for ids 11-30) | 20 | `eval/gold_check.md` | `python -m eval.check_gold` |
| First id in the range of new questions | 11 | `eval/gold_check.md` | `python -m eval.check_gold` |
| Questions checked by script only (30 rows minus the 12 marked `hand`) | 18 | `eval/gold_check.md` | `python -m eval.check_gold` |
| New questions that pass the stricter label-and-figure check, of 20 (Check 2 table, `ok` rows) | 18 | `eval/gold_check.md` | `python -m eval.check_gold` |
| Questions where the answer-text check finds the answer, of 30 (Check 1 table, `ok` rows; Q8 and Q10 are not checkable) | 28 | `eval/gold_check.md` | `python -m eval.check_gold` |
| Headline [hit@5](docs/glossary.md#hit5), whole pages + hybrid, all 30 questions, with its 95% interval | 0.70 (0.53 to 0.87) | `reports/metrics.json#headline.model` | `make eval` |
| [Baseline](docs/glossary.md#baseline) hit@5, fixed chunks + dense, all 30 questions, with its 95% interval | 0.50 (0.33 to 0.70) | `reports/metrics.json#headline.baseline` | `make eval` |
| [Paired gap](docs/glossary.md#paired-gap) in hit@5 (headline minus baseline), all 30 questions, with its 95% [bootstrap](docs/glossary.md#bootstrap) interval | 0.20 (0.03 to 0.40) | `reports/metrics.json#headline.paired_gap` | `make eval` |
| Questions only the headline setup found, all 30 | 8 | `reports/metrics.json#headline.paired_gap.only_model` | `make eval` |
| Questions only the baseline found, all 30 | 2 | `reports/metrics.json#headline.paired_gap.only_baseline` | `make eval` |
| [Exact test](docs/glossary.md#exact-test) (McNemar) two-sided p-value for that gap, all 30 questions | 0.109 | `reports/metrics.json#headline.paired_gap.p_value` | `make eval` |
| hit@5, whole pages + hybrid, the 12 hand-checked questions, with its 95% interval | 0.58 (0.33 to 0.83) | `reports/metrics.json#hand_checked.model` | `make eval` |
| hit@5, fixed chunks + dense (baseline), the 12 hand-checked questions, with its 95% interval | 0.25 (0.00 to 0.50) | `reports/metrics.json#hand_checked.baseline` | `make eval` |
| Paired gap in hit@5, the 12 hand-checked questions, with its 95% bootstrap interval | 0.33 (0.08 to 0.58) | `reports/metrics.json#hand_checked.paired_gap` | `make eval` |
| Questions only the headline setup found, the 12 hand-checked | 4 | `reports/metrics.json#hand_checked.paired_gap.only_model` | `make eval` |
| Questions only the baseline found, the 12 hand-checked | 0 | `reports/metrics.json#hand_checked.paired_gap.only_baseline` | `make eval` |
| Exact test two-sided p-value for that gap, the 12 hand-checked questions | 0.125 | `reports/metrics.json#hand_checked.paired_gap.p_value` | `make eval` |
| hit@5, whole pages + dense, 12 questions, with its 95% interval | 0.50 (0.25 to 0.75) | `reports/metrics.json#results.6.verified.hit_at_k` | `make eval` |
| hit@5, whole pages + dense, all 30 questions, with its 95% interval | 0.57 (0.40 to 0.73) | `reports/metrics.json#results.6.all.hit_at_k` | `make eval` |
| hit@5, fixed chunks + hybrid, all 30 questions | 0.67 | `reports/metrics.json#results.2.all.hit_at_k` | `make eval` |
| Confidence level for every interval | 95% | `reports/metrics.json#interval.level` | `make eval` |
| [Bootstrap](docs/glossary.md#bootstrap) resamples for every interval | 1,000 | `reports/metrics.json#interval.resamples` | `make eval` |
| Fixed-chunk size, in words | 180 | `src/bank_filings_rag/chunking.py` | source code, `fixed_words` defaults |
| Fixed-chunk overlap, in words | 40 | `src/bank_filings_rag/chunking.py` | source code, `fixed_words` defaults |
| [Reciprocal rank fusion](docs/glossary.md#reciprocal-rank-fusion) constant | 60 | `src/bank_filings_rag/retrieve.py` | source code, `RRF_K` |
| Reciprocal rank fusion depth | 50 | `src/bank_filings_rag/retrieve.py` | source code, `FUSION_DEPTH` |
| [Embedding](docs/glossary.md#embedding) model's word-piece limit | 256 | `reports/error_analysis.md` | worked out in `notebooks/01_explore.ipynb` |
| Median word pieces per page (980.5, rounded) | 981 | `reports/error_analysis.md` | worked out in `notebooks/01_explore.ipynb` |
| Pages longer than the word-piece limit | 96% | `reports/error_analysis.md` | worked out in `notebooks/01_explore.ipynb` |
| Test coverage floor (`--cov-fail-under`) | 80% | `pyproject.toml` | `grep cov-fail-under pyproject.toml` |
| Q1 answer, net income figure (id 1, `answer_any`) | 16.2 | `eval/gold_qa.jsonl` | hand-authored, checked by `python -m eval.check_gold` |
| Q1 answer-key page (id 1, `source_pages`) | 23 | `eval/gold_qa.jsonl` | hand-authored, checked by `python -m eval.check_gold` |
| Pages that mention the net income figure, documented in the module docstring | 13 | `eval/metrics.py` | documented in the source, not regenerated |
| Stricter-check example figure (id 12, "Net interest margin") | 1.54% | `eval/gold_check.md` | `python -m eval.check_gold` |
| Test set, current best (whole pages, hybrid): hit@5 with its 95% interval, and [MRR](docs/glossary.md#mrr) with its interval | 0.70 (0.53 to 0.87), MRR 0.52 (0.37 to 0.68) | `reports/ablation_test.json#setups.current` | `python -m eval.tune test --pdf data/raw/rbc_2024.pdf` |
| Test set, baseline (180-word chunks, dense): hit@5 and MRR with intervals | 0.50 (0.33 to 0.70), MRR 0.34 (0.20 to 0.50) | `reports/ablation_test.json#setups.baseline` | `python -m eval.tune test --pdf data/raw/rbc_2024.pdf` |
| Test set, final setup (100-word chunks, hybrid): hit@5 and MRR with intervals | 0.70 (0.53 to 0.87), MRR 0.48 (0.32 to 0.63) | `reports/ablation_test.json#setups.chunking` | `python -m eval.tune test --pdf data/raw/rbc_2024.pdf` |
| Test set, final setup plus reranker: hit@5 and MRR with intervals | 0.70 (0.53 to 0.83), MRR 0.54 (0.40 to 0.70) | `reports/ablation_test.json#setups.reranker` | `python -m eval.tune test --pdf data/raw/rbc_2024.pdf` |
| Paired gap in hit@5, baseline against current, test set, with its interval, and the exact p-value | 0.20 (0.03 to 0.40), p = 0.109 | `reports/ablation_test.json#gaps.baseline.hit` | `python -m eval.tune test --pdf data/raw/rbc_2024.pdf` |
| Paired gap in MRR, baseline against current, test set | 0.18 (0.00 to 0.37) | `reports/ablation_test.json#gaps.baseline` | `python -m eval.tune test --pdf data/raw/rbc_2024.pdf` |
| Paired gap in hit@5, final against current, test set, with its interval, and the exact p-value | 0.00 (-0.17 to 0.17), p = 1.000 | `reports/ablation_test.json#gaps.chunking.hit` | `python -m eval.tune test --pdf data/raw/rbc_2024.pdf` |
| Paired gap in MRR, final against current, test set, with its interval | -0.04 (-0.23 to 0.12) | `reports/ablation_test.json#gaps.chunking` | `python -m eval.tune test --pdf data/raw/rbc_2024.pdf` |
| Paired gap in hit@5, final plus reranker against current, test set, with its interval | 0.00 (-0.20 to 0.17) | `reports/ablation_test.json#gaps.reranker.hit` | `python -m eval.tune test --pdf data/raw/rbc_2024.pdf` |
| Paired gap in MRR, final plus reranker against current, test set, with its interval | 0.02 (-0.14 to 0.17) | `reports/ablation_test.json#gaps.reranker` | `python -m eval.tune test --pdf data/raw/rbc_2024.pdf` |
| Dev questions | 36 | `reports/tuning_dev.json#n_dev` | `python -m eval.tune dev --pdf data/raw/rbc_2024.pdf` |
| Dev hit@5 and MRR, current best (whole pages, hybrid) | 0.89, MRR 0.73 | `eval/frozen_setups.json#setups.1.dev` | `python -m eval.tune dev --pdf data/raw/rbc_2024.pdf` |
| Dev hit@5 and MRR, final setup (100-word chunks, hybrid) | 0.97, MRR 0.82 | `eval/frozen_setups.json#setups.2.dev` | `python -m eval.tune dev --pdf data/raw/rbc_2024.pdf` |
| Dev hit@5 and MRR, final setup plus reranker | 0.92, MRR 0.84 | `eval/frozen_setups.json#setups.3.dev` | `python -m eval.tune dev --pdf data/raw/rbc_2024.pdf` |
| [Chunk](docs/glossary.md#chunk) sizes tried in the tuning grid, in words | 100, 180 and 300 | `eval/tune.py` | source code, `SIZES` |
| Last question id in the answer key (66 rows, ids 1 to 66) | 66 | `eval/gold_qa.jsonl` | `python -m eval.check_gold --pdf data/raw/rbc_2024.pdf` |
| First dev question id (ids 31 to 66 are dev) | 31 | `eval/gold_qa.jsonl` | `python -m eval.check_gold --pdf data/raw/rbc_2024.pdf` |
| Questions drawn from the seeded page sample, ids 31 to 44 | 14 | `eval/gold_qa.jsonl` | `python -m eval.check_gold --pdf data/raw/rbc_2024.pdf` |
| New dev questions with an `answer_span`, ids 45 to 66 | 22 | `eval/gold_qa.jsonl` | `python -m eval.check_gold --pdf data/raw/rbc_2024.pdf` |
| Questions in the verified bank | 278 | `reports/question_counts.json#all` | `python -m eval.verified counts` |
| Questions the quote script found on their page (auto_verified) | 278 | `reports/question_counts.json#auto_verified` | `python -m eval.verified counts` |
| Questions drafted by a language model, then script-checked | 212 | `reports/question_counts.json#drafted` | `python -m eval.verified counts` |
| Dev questions in the verified bank | 147 | `reports/question_counts.json#dev` | `python -m eval.verified counts` |
| Test questions in the verified bank | 131 | `reports/question_counts.json#test` | `python -m eval.verified counts` |
| Numeric-answer questions in the bank | 236 | `reports/question_counts.json#numeric` | `python -m eval.verified counts` |
| Test probes: paraphrases | 126 | `reports/question_counts.json#probes.test/paraphrase` | `python -m eval.verified counts` |
| Test probes: near-misses | 126 | `reports/question_counts.json#probes.test/near_miss` | `python -m eval.verified counts` |
| Test probes: unseen questions | 68 | `reports/question_counts.json#probes.test/unseen` | `python -m eval.verified counts` |
| Test probes: out-of-scope questions | 107 | `reports/question_counts.json#probes.test/out_of_scope` | `python -m eval.verified counts` |
| Retrieval test, old best (whole pages, hybrid): hit@5 and MRR with 95% intervals | 0.61 (0.53 to 0.69), MRR 0.48 (0.41 to 0.55) | `reports/retrieval_test_v2.json#setups.current` | `python -m eval.retrieval_v2 test` |
| Retrieval test, previous best (100-word chunks, hybrid 0.35, reranker): hit@5 and MRR | 0.83 (0.76 to 0.89), MRR 0.67 (0.60 to 0.74) | `reports/retrieval_test_v2.json#setups.previous_final` | `python -m eval.retrieval_v2 test` |
| Retrieval test, new setup (100-word chunks, hybrid 0.35, reranker with page headers and 0.75 rank blend): hit@5 and MRR | 0.84 (0.77 to 0.90), MRR 0.64 (0.57 to 0.71) | `reports/retrieval_test_v2.json#setups.final` | `python -m eval.retrieval_v2 test` |
| Paired gap in hit@5, new minus old whole-page best, with interval and exact p | 0.23 (0.15 to 0.31), p = 0.000001 | `reports/retrieval_test_v2.json#gaps.final.hit` | `python -m eval.retrieval_v2 test` |
| Questions only the new setup found, then only the old whole-page setup found | 35, then 5 | `reports/retrieval_test_v2.json#gaps.final.hit` | `python -m eval.retrieval_v2 test` |
| Paired gap in hit@5 and MRR, new setup minus previous best | 0.008 (-0.031 to 0.053), p = 1.000; MRR -0.027 (-0.068 to 0.012) | `reports/retrieval_test_v2.json#vs_previous_final` | `python -m eval.retrieval_v2 test` |
| Router: Verified answers that were right, with exact interval | 1.00 (83 of 83; 0.96 to 1.00) | `reports/router_test.json#router.metrics.verified_precision` | `python -m eval.route_eval test` |
| Router: coverage on paraphrases | 0.66 (83 of 126; 0.57 to 0.74) | `reports/router_test.json#router.metrics.verified_coverage` | `python -m eval.route_eval test` |
| Previous router: coverage on paraphrases | 0.27 (34 of 126; 0.19 to 0.36) | `reports/router_test.json#previous_router.metrics.verified_coverage` | `python -m eval.route_eval test` |
| Paired gap in paraphrase coverage, new minus previous router | 0.39 (0.31 to 0.48), 50 and 1 | `reports/router_test.json#paired_vs_previous.verified_coverage` | `python -m eval.route_eval test` |
| Router: near-misses wrongly Verified | 0.00 (0 of 126; 0.00 to 0.03) | `reports/router_test.json#router.metrics.false_verified_near_miss` | `python -m eval.route_eval test` |
| Router: abstention precision | 0.97 (92 of 95; 0.91 to 0.99) | `reports/router_test.json#router.metrics.abstention_precision` | `python -m eval.route_eval test` |
| Router: out-of-scope questions that got not found | 0.86 (92 of 107; 0.78 to 0.92) | `reports/router_test.json#router.metrics.abstention_recall` | `python -m eval.route_eval test` |
| Previous router: out-of-scope questions that got not found | 0.99 (106 of 107; 0.95 to 1.00) | `reports/router_test.json#previous_router.metrics.abstention_recall` | `python -m eval.route_eval test` |
| Paired gap in out-of-scope recall, new minus previous router | -0.13 (-0.21 to -0.07), p = 0.0001 | `reports/router_test.json#paired_vs_previous.abstention_recall` | `python -m eval.route_eval test` |
| Router: in-scope questions wrongly told not found | 0.009 (3 of 320; 0.002 to 0.027) | `reports/router_test.json#router.metrics.false_abstention` | `python -m eval.route_eval test` |
| Previous router: in-scope questions wrongly told not found | 0.12 (37 of 320; 0.08 to 0.16) | `reports/router_test.json#previous_router.metrics.false_abstention` | `python -m eval.route_eval test` |
| Paired gap in wrong refusals, new minus previous router | -0.11 (-0.14 to -0.08), 34 fewer | `reports/router_test.json#paired_vs_previous.false_abstention` | `python -m eval.route_eval test` |
| Router: unverified answers citing a right page on unseen questions | 0.82 (56 of 68; 0.71 to 0.91) | `reports/router_test.json#router.metrics.unseen_cited_right` | `python -m eval.route_eval test` |
| Similarity threshold alone (no slot rule, no meaning check): near-misses wrongly Verified | 0.88 (111 of 126) | `reports/router_test.json#no_slot_rule_no_nli.metrics.false_verified_near_miss` | `python -m eval.route_eval test` |
| Structured slot rule without meaning check: near-misses wrongly Verified | 0.12 (15 of 126) | `reports/router_test.json#no_nli.metrics.false_verified_near_miss` | `python -m eval.route_eval test` |
| Without the bank-name rule: out-of-scope questions caught | 0.38 (41 of 107) | `reports/router_test.json#no_bank_guard.metrics.abstention_recall` | `python -m eval.route_eval test` |
| Dense weight in the final retrieval setup | 0.35 | `eval/frozen_setups_v2.json#setups.5.spec.weight` | `python -m eval.retrieval_v2 dev` |
| Rank blend weight for the reranker in the final retrieval setup | 0.75 | `eval/frozen_setups_v2.json#setups.5.spec.rerank.blend` | `python -m eval.retrieval_v2 dev` |
| Search hit@5, old whole-page setup and new setup, percent wording | 61%, 84% | `reports/retrieval_test_v2.json#setups` | `python -m eval.retrieval_v2 test` |
| Previous router coverage, percent wording | 27% | `reports/router_test.json#previous_router.metrics.verified_coverage` | `python -m eval.route_eval test` |
| Written answers with the right main number, percent wording | 85% | `reports/answers_summary.json` | `python -m eval.route_eval answers` |
| Out-of-scope questions that got pages instead of not found (107 minus the 92 caught) | 15 of 107 | `reports/router_test.json` | `python -m eval.route_eval test` |
| Router coverage and wrong refusal rate, percent wording | 66% (83 of 126), 0.9% (3 of 320) | `reports/router_test.json#router.metrics` | `python -m eval.route_eval test` |
| Similarity-only and slot-only [near-miss](docs/glossary.md#near-miss) error rates, percent wording | 88%, 12% | `reports/router_test.json` | `python -m eval.route_eval test` |
| Without bank-name rule recall, percent wording | 38% (41 of 107) | `reports/router_test.json#no_bank_guard.metrics.abstention_recall` | `python -m eval.route_eval test` |
| Share of drafted questions sent to test by the hash | 0.6 | `eval/build_verified.py` | `source code, `TEST_SHARE`` |
| Dev probes used to tune the router: near-misses | 140 | `reports/question_counts.json#probes.dev/near_miss` | `python -m eval.verified counts` |
| Written answers with the right headline figure, numeric questions | 0.85 (52 of 61; 0.74 to 0.93) | `reports/answers_summary.json` | `python -m eval.route_eval answers` |
| Numeric answers scored (count) | 61 | `reports/answers_summary.json#n_numeric` | `python -m eval.route_eval answers` |
| Paired gap in numeric accuracy on shared test questions, new minus previous | 0.14 (0.02 to 0.28), 12 and 4 of 57, p = 0.077 | `reports/answers_summary.json#paired_vs_previous.numeric_correct` | `python -m eval.route_eval answers` |
| Written answers that cite a right page | 0.71 (48 of 68; 0.58 to 0.81) | `reports/answers_summary.json` | `python -m eval.route_eval answers` |
| Written answers that pass the per-sentence number and citation check | 0.91 (62 of 68; 0.82 to 0.97) | `reports/answers_summary.json` | `python -m eval.route_eval answers` |
| Paired gap in citation check pass rate on shared test questions | 0.19 (0.06 to 0.31), 15 and 3 of 64, p = 0.008 | `reports/answers_summary.json#paired_vs_previous.citation_check_ok` | `python -m eval.route_eval answers` |
| Unseen test questions answered by the model, refusals, and repaired drafts | 68, 3, 7 | `reports/answers_summary.json` | `python -m eval.route_eval answers` |
| RBC reported net income for fiscal 2024, the example answer in the README | $16,240 million, page 23 | `eval/verified_questions.yaml` | `python -m eval.mcp_check` |

Example row, for the format only:
`| Test AUC | 0.58 (0.55 to 0.61) | reports/metrics.json#auc | make eval |`
