# Bank Filings Analyst: question answering over RBC's annual report

Ask a question about RBC's 2024 Annual Report and get an answer back with the page
it came from.

## In plain words

This tool answers questions about a bank report and names the page each answer came
from. The point was always to measure how often it names the right page. The first
version, in July 2026, had an [answer key](docs/glossary.md#answer-key) of 10
questions and tried three ways of splitting the report. Ten questions were too few to
tell those apart. So in September I grew the key to 30 questions, added two more kinds
of search, and wrote down every question the best setup still gets wrong, and why.

The result in one line: on 30 questions, the best setup finds the right page in the top
5 for 0.70 of them and the [baseline](docs/glossary.md#baseline) for 0.50. The gap is 0.20 (0.03 to 0.40), and an
[exact test](docs/glossary.md#exact-test) cannot tell it from chance (p = 0.109). Why 30, and why 12? I read the pages
for 12 of the 30 myself. The other 18 were checked against the filing text, question by
question, and I have not read those pages myself.

In December I tried to improve the search without fooling myself. I added 36 dev
questions, tuned on those alone, froze the setups, and then scored the 30 questions once
per setup. The tuned setup does not help on those 30: [hit@5](docs/glossary.md#hit5)
stays at 0.70 and [MRR](docs/glossary.md#mrr) falls from 0.52 to 0.48. See
[Tuning on dev, scoring on test](#tuning-on-dev-scoring-on-test).

One thing up front: the search runs on my own machine, but writing the final answer
calls Google's Gemini API, so the pages it finds leave the machine at that point.
More on this in [How it works](#how-it-works).

## Try it

```bash
git clone https://github.com/Iliya-Valizadeh/bank-filings-rag.git
cd bank-filings-rag
make setup
make demo
```

`make demo` needs no download and no API key. It runs the real search code on a
short, made-up PDF (not RBC's report) and prints which made-up page it found for a
few made-up questions. It shows that the code runs. It is not a result: see
[What's weak](#whats-weak).

To run the real evaluation, you also need RBC's report (see
[data/README.md](data/README.md)) and, for an answer written by a model rather than
just the retrieved pages, a Gemini API key in `.env`:

```bash
make eval   # regenerates every number in this README
```

## Result

On all 30 questions in the [answer key](docs/glossary.md#answer-key), splitting the
report into whole pages and searching with
[hybrid search](docs/glossary.md#hybrid-search) puts the right page in the top 5
results ([hit@5](docs/glossary.md#hit5)) for 0.70 of them, against a 95%
[confidence interval](docs/glossary.md#confidence-interval) of 0.53 to 0.87. The
[baseline](docs/glossary.md#baseline) is fixed 180-word
[chunks](docs/glossary.md#chunk) with [dense search](docs/glossary.md#dense-search)
alone, the weakest setup in the first version's comparison. It scores 0.50 (0.33 to
0.70).

The [paired gap](docs/glossary.md#paired-gap) between them is 0.20 (0.03 to 0.40). The
best setup found the page on 8 questions where the baseline missed it, and missed it on
2 where the baseline found it. An [exact test](docs/glossary.md#exact-test) on those
questions gives p = 0.109. I can't call that gap different from zero. The paired
interval stays just above zero, but with so few questions where the two setups
disagree it is too narrow, so I go by the exact test.

Why 12? The 30 questions are two groups. For 12 of them I read the report page myself.
The other 18 I proposed after the first results were known, and a script checked them,
not me. On the 12 alone, the best setup scores 0.58 (0.33 to 0.83) and the baseline
0.25 (0.00 to 0.50). That gap is 0.33 (0.08 to 0.58): the best setup found 4 pages the
baseline missed, the baseline found none the best setup missed, and the exact test gives
p = 0.125. It is the same finding on fewer questions.

| Split the report into | Search | hit@5, all 30 questions | hit@5, the 12 hand-checked |
|---|---|---|---|
| Fixed 180-word chunks (baseline) | dense | 0.50 (0.33 to 0.70) | 0.25 (0.00 to 0.50) |
| Whole pages | dense | 0.57 (0.40 to 0.73) | 0.50 (0.25 to 0.75) |
| Whole pages | hybrid | 0.70 (0.53 to 0.87) | 0.58 (0.33 to 0.83) |

Two things make 0.70 flattering. I picked the best setup out of nine on these same 30
questions, and the exact test does not account for that choice. And there are no
[held-out questions](docs/glossary.md#held-out-questions) yet. [docs/heldout_protocol.md](docs/heldout_protocol.md) is the plan
for a held-out test on a second bank's report. Nothing has been run on it.

The first version answered from whole pages with dense search. That is the middle row.
With 12 questions, one more right or wrong answer moves hit@5 by about one in
twelve <!-- not-a-claim -->, so the first version sits one question behind the best
setup on those 12.

![hit@5 by chunking and retriever](reports/figures/hit_at_5.png)

The chart shows hit@5 for every way of splitting and searching, on the 12
hand-checked questions (left) and on all 30 (right, 18 of them checked by a script
only). Whole pages with hybrid search is the tallest bar in both panels. But its
interval overlaps every other bar's, and on all 30, hybrid search over fixed 180-word
chunks is one question behind it (0.67 against 0.70). On all 30, moving from the
baseline to hybrid search helps more than moving to whole pages does. On the 12, the
two changes help about equally.

## Tuning on dev, scoring on test

I split the answer key before tuning ([ADR 0008](docs/decisions/0008-dev-and-test-split.md)).
The 30 questions above are the test set. 36 new questions are the dev set. Of those, 14
were drawn from a seeded page sample in November and never scored, and the rest I wrote
from pages picked with a seeded shuffle. Each new answer is a verbatim piece of one
page, and a test checks that the piece is on that page.

I tuned on dev only. I tried fixed chunks of 100, 180 and 300 words with 0, 40 and 80
words of overlap, the weight between dense and keyword search, keeping one [chunk](docs/glossary.md#chunk) per
page, and a small CPU reranker (`cross-encoder/ms-marco-MiniLM-L-6-v2`) on the top 20. A
change was adopted only if it raised dev hit@5, or kept it level and raised dev MRR. The
chosen setups went into [eval/frozen_setups.json](eval/frozen_setups.json) in a commit
before the test set was scored. Each setup was scored once.

On dev, chunks of 100 words with no overlap were best: hit@5 0.97 against 0.89 for
whole pages with hybrid search. That is 3 questions of 36. The weight stayed at 0.5. The
reranker did not help on dev (0.92), so it is not in the final setup. I scored it on the
test set anyway, to show what it does.

| Setup | hit@5 | MRR | hit@5 gap against current | MRR gap against current |
|---|---|---|---|---|
| Baseline: 180-word chunks, dense | 0.50 (0.33 to 0.70) | 0.34 (0.20 to 0.50) | -0.20 (-0.40 to -0.03) | -0.18 (-0.37 to 0.00) |
| Current best: whole pages, hybrid | 0.70 (0.53 to 0.87) | 0.52 (0.37 to 0.68) | none | none |
| Final: 100-word chunks, hybrid | 0.70 (0.53 to 0.87) | 0.48 (0.32 to 0.63) | 0.00 (-0.17 to 0.17) | -0.04 (-0.23 to 0.12) |
| Final plus reranker (not chosen on dev) | 0.70 (0.53 to 0.83) | 0.54 (0.40 to 0.70) | 0.00 (-0.20 to 0.17) | 0.02 (-0.14 to 0.17) |

The tuned setup finds the right page on the same share of the 30 test questions as the
current one. The two disagree on 8 questions, 4 in each direction, and the exact test
gives p = 1.000. Its MRR is lower, though the interval on that gap includes zero. The
dev gain did not carry over. The reranker raises MRR a little and leaves hit@5 where it
was, and its interval also includes zero. All four rows come from [reports/ablation_test.md](reports/ablation_test.md).
Nothing in this table is a gain I can claim.

Two reasons to expect this. Three dev questions are a small gain to pick from 20 chunking
setups, so some of it is chance. And the dev questions look easier. <!-- not-a-claim -->
The current setup scores 0.89 on them and 0.70 on test, so a setup that fits them is not
fitting the harder test questions.

## How I worked

I wrote the [evaluation plan](docs/eval_plan.md) after the results existed, not
before. That page says so in its own title, and it is honest about what that costs:
git shows that the scoring rule and the first results appeared in the same commit,
`5ec3c84`, so nothing here proves the rule was fixed before I saw a number. What the
history does show is that the strict score (a hit only on a page the answer key
lists) was the only score when the first results came out, and it gives the lower,
more careful number of the two scores this project reports. That is why it stays the
headline: not because it came first, but because a later, friendlier score never
replaced it.

The decisions behind the main choices are in [docs/decisions/](docs/decisions/):
local [embeddings](docs/glossary.md#embedding) ([ADR 0002](docs/decisions/0002-local-embeddings.md)),
whole pages as the unit ([ADR 0003](docs/decisions/0003-whole-pages-as-the-unit.md)),
the strict and lenient scores ([ADR 0004](docs/decisions/0004-two-ways-of-scoring-a-hit.md)),
hybrid search ([ADR 0005](docs/decisions/0005-hybrid-search-with-rank-fusion.md)), and
the headline on all 30 questions ([ADR 0007](docs/decisions/0007-headline-on-all-questions-with-the-paired-gap.md)), which replaced the earlier 12-question headline ([ADR 0006](docs/decisions/0006-headline-on-hand-checked-questions.md)).
Every miss of the best setup is explained by hand in
[reports/error_analysis.md](reports/error_analysis.md).

### Two ways of scoring a hit

The strict score, above, counts a hit only when a retrieved page is one the answer
key lists. But a figure in a financial report often sits on more than one page, so I
also report a [lenient hit](docs/glossary.md#lenient-hit): a hit is any retrieved
[chunk](docs/glossary.md#chunk) that contains the answer's text. For the best setup, lenient hit@5 is 0.83
against a strict 0.58 on the 12 hand-checked questions. The gap shows how much the
strict score understates retrieval, but the lenient score is never the headline,
because it can also count a page that answers a different question by coincidence.

### The answer key

The answer key now has 66 questions. Questions 1 to 30 are the test set. Questions 31 to
66 are the dev set (see [Tuning on dev, scoring on test](#tuning-on-dev-scoring-on-test)).
Q31 to Q44 were drawn from a seeded page sample, and a script checks that each one's
evidence quote appears on its answer page. The list to audit is
[eval/hand_check_audit.md](eval/hand_check_audit.md). The results in the first sections
are still from the 30 test questions, and `make eval` still scores only those.

At the time of that run, [eval/gold_qa.jsonl](eval/gold_qa.jsonl) had 30 questions. I wrote and read the first
10 myself. 20 more were added in September to cover exact terms (PCL, NIM, LCR, NSFR,
RWA), segment tables, plain facts, and questions whose answer spans two pages.
Of those 20, I have since read Q28 and Q29 myself, for 12 hand-checked questions in
total.

In December I checked the other 18 against the filing text, one question at a time. For
each I compared the whole answer sentence with the extracted text of the page, figures
and wording together. No answer needed a change. The file records how each was checked, for
example "answer text found on page 29 of rbc_2024.pdf" <!-- not-a-claim -->
in the `checked_against_text`
field of [eval/gold_qa.jsonl](eval/gold_qa.jsonl). That is a check against the text, not
a hand check: I have not read those pages myself. The check also found that for 10 of the
18, the same figure sits on other pages next to the same label, so the strict score
undercounts them (see `also_on_pages` in the file).

[eval/check_gold.py](eval/check_gold.py) also runs script checks on the proposed
pages. The first looks for the answer text anywhere on the page. 28 of the
30 questions pass this check; Q8 and Q10 have no short answer string to search for,
so the script cannot check them at all. The second check is stricter: for questions
11 to 30, it looks for the label and the figure (say "Net interest margin" and
"1.54%") close together, in the same passage of the PDF. 18 of those 20 pass. Q28 and Q29 did not, so
I read both by hand: the pages were right, and I fixed Q29's answer text to match the
page. Full results are in [eval/gold_check.md](eval/gold_check.md). A script can catch
a wrong page number, but not a badly worded question, so the other 18 questions stay
unread by me until I read them.

## How it works

```mermaid
flowchart LR
    A[RBC's PDF] --> B[ingest: read pages + layout]
    B --> C[chunk: whole pages]
    C --> D[index: dense + BM25]
    D --> E[retrieve: hybrid, rank fusion]
    E --> F[generate: cite pages, refuse if empty]
```

`ingest.py` reads the text of every page and the layout blocks PyMuPDF finds on it,
and keeps the page number attached to both. `chunking.py` turns pages into whole-page
chunks (or, for comparison, fixed windows or paragraphs).
`embed_index.py` turns each chunk into a local [embedding](docs/glossary.md#embedding)
and builds a FAISS index; no text leaves the machine at this step. `retrieve.py` runs
dense search, [BM25](docs/glossary.md#bm25) keyword search, or both merged by
[reciprocal rank fusion](docs/glossary.md#reciprocal-rank-fusion): each chunk scores
1 / (60 + rank) for every list it appears in, so the two very different score scales
never need to be matched up. `generate.py` hands the top 5 pages to Gemini, told to
cite pages and never guess; if nothing was retrieved, it refuses without calling the
model. After the model answers, `citations.py` reads the page citations back out of the
text and checks them with plain string matching: each cited page must be one that was
retrieved, each figure must appear on a cited page, and each sentence with a figure must
cite a page. The result is returned as `citation_check`. It does not judge whether the
answer is right.

### Where the local part stops

Turning the report into vectors and searching it both run on my own machine, not a
hosted API. RBC's report is public, so nothing here needed protecting, but I built it
this way because a bank running the same pipeline over its own confidential filings
could not send them to an outside service, and I wanted the search half to already
work under that rule. Writing the final answer calls Gemini, so the five retrieved
pages are sent to a third party on every question that uses it. Closing that gap
means swapping the generator for a self-hosted or bank-approved model, which changes
one file (`src/bank_filings_rag/generate.py`) and none of the search code.

### Example

```
$ python -m bank_filings_rag.ask --pdf data/raw/rbc_2024.pdf "What was RBC's net income in fiscal 2024?"
...
Retrieved pages: [7, 9, 12, 49, 55] | LLM used: False
```

This is a run with no Gemini key, so it prints the retrieved pages only. Page 7 does
have the answer ("record earnings of $16.2 billion"), but page 23, which has the
summary table the answer key names, is not in the top 5. That is the same kind of
miss as Q1 in [reports/error_analysis.md](reports/error_analysis.md).

### An agent loop (experimental)

`src/bank_filings_rag/agent.py` lets a language model look at the first search results and
decide whether to search again with better words or to answer. It runs on a local model
through Ollama, so it needs no key and no page leaves the machine. It can search only a
few times. Every answer goes back through the same citation check as above. An answer that
cites a page it was not shown, states a figure that is not on a cited page, or cites nothing
is replaced by the refusal text, and the rejected text is kept in the result.

Run it: `python -m bank_filings_rag.agent "How well capitalised is the bank?"`

What I know: it works end to end on the made up demo filing with a small local model, and
the tests cover the search, answer and refusal paths with a scripted model. What I do not
know: whether it finds the right page more often than one search, because I have not scored
it on the answer key. On the four page demo the first search already returns every page, so
the model never needed a second one.

`python -m eval.agent_eval` scores the loop against a single search on all the questions in the
answer key, with a paired exact test. On this laptop the local model is too slow for that
(it needs more memory than the machine has free), so it has not been run yet. With a free
Gemini key it runs as `AGENT_LLM=gemini python -m eval.agent_eval`.

## What's weak

The biggest limit is size and selection. The gap between the best setup and the
baseline is 0.20 on 30 questions, and an exact test cannot tell it from chance. Only 12
of the 30 questions are read by me, I picked the best setup on the same 30, and
tuning on 36 dev questions found nothing that helps on the test questions. Dev and test
come from the same report, so there are no questions from a second document yet. One question moves hit@5 by about one in
thirty <!-- not-a-claim -->, and the top setups' intervals overlap, so a few more
questions could change which setup looks best.

The next biggest is the [embedding](docs/glossary.md#embedding) model itself:
`all-MiniLM-L6-v2` reads at most 256
[word pieces](docs/glossary.md#word-piece) and ignores the rest of a page. A page here
has a median of 981 word pieces, and 96% of pages are longer than 256. Five of the
nine questions the best setup misses have their answer past that point, which is the
largest single cause of the misses I found in
[reports/error_analysis.md](reports/error_analysis.md).

The full, ranked list, with what I have and have not done about each one, is in
[docs/whats_weak.md](docs/whats_weak.md). It also covers: no held-out questions, the
strict score's undercount, the unpinned model revision, un-tuned fusion settings, lost
table headers, no interval for the gap between two setups, written answers that are
not scored for correctness, and `eval/evaluate.py`, the code that turns search results
into these numbers, being tested only on toy pages (see
[docs/ml_test_score.md](docs/ml_test_score.md) for the full self-assessment).

## Docs

- Tutorial: [docs/tutorial.md](docs/tutorial.md)
- How-to guides: [docs/how-to/](docs/how-to/)
- Reference: [docs/reference.md](docs/reference.md)
- Explanation: [docs/explanation.md](docs/explanation.md)

## Repo map

<!-- repo-map:start -->
| Path | What it holds |
|---|---|
| `.github/` | CI workflows and GitHub settings |
| `CLAIMS.md` | Every number in the docs, with its source file and command |
| `data/` | Small data files, or scripts that download the data |
| `docs/` | Evaluation plan, decisions, glossary and the four kinds of docs |
| `eval/` | The answer key, the scripts that score it, and the scoring code |
| `Makefile` | One command for each step: setup, lint, test, eval, demo |
| `notebooks/` | Exploration notebooks (not used to make the reported numbers) |
| `reports/` | Generated results, including `metrics.json` and the error analysis |
| `scripts/` | One-off scripts, such as building the demo PDF |
| `src/` | The package code |
| `tests/` | Unit and data tests |
| `tools/` | Checks for claims, readability, writing style and links |
<!-- repo-map:end -->

## Author

Iliya Valizadeh, BSc Data Science, York University.
GitHub: [Iliya-Valizadeh](https://github.com/Iliya-Valizadeh)
