# Bank Filings Analyst: ask a bank's annual report and see the page behind the answer

Ask a question about the 2024 annual report of RBC, TD or BMO. You get an answer and the
page it came from, or "Not found in the report."

## In plain words

Bank staff can't use an answer they can't check. So this tool shows the page behind every
answer, and it is built to say when the report has no answer.

I tested it on questions I kept aside until the setup was locked. This is the second version
I scored on them. The first one's mistakes told me what to fix, so read these numbers as a
little generous:

- It was never fooled by a lookalike. I ran 126 questions that look like a checked one
  but ask for a different year, measure or division. None came back as a checked answer.
- It knows a checked question when the wording changes 66% of the time, up from 27%.
- It finds the right page in its top 5 results for 84% of questions. The old search
  managed 61%.
- It gets the main number right 85% of the time when it writes a new answer about a
  figure.

It is not ready for a bank yet. For 15 of 107 questions the reports don't cover, it still
showed pages instead of saying "not found". The full list is in
[What's weak](#whats-weak).

The search runs on my own machine. Writing a new answer calls Google's Gemini API, so the
pages it finds leave the machine at that point. More in [How it works](#how-it-works).

## Ask it from an AI assistant

The tool is also an [MCP](docs/glossary.md#mcp) server, so an AI assistant can ask it
questions. The assistant gets the answer with its page, and a note that says if the answer
was checked. If the report has no answer, it is told not to guess. This is a real run:

| Question about RBC's report | What the assistant gets |
|---|---|
| What was RBC's reported net income for fiscal 2024? | Verified: $16,240 million, page 23, with the quote |
| What was RBC's reported net income for fiscal 2019? | Unverified: five pages to read, no answer |
| What was TD's reported net income for fiscal 2024? | Not found in the report |

Setup takes three commands: [connect an AI assistant](docs/how-to/connect-an-ai-assistant.md).
The code is in [mcp_server.py](src/bank_filings_rag/mcp_server.py).

## Verified answers first (December 2026)

A bank that lets staff ask questions of its own reports wants three things. Answers that
were checked beforehand come first. A question the report cannot answer gets "not found"
instead of a guess. And the test is big enough that the numbers mean something. So I
added a [verified question bank](docs/glossary.md#verified-question-bank), a router that
uses it, and a larger test set.

The bank is [eval/verified_questions.yaml](eval/verified_questions.yaml). It has 278
questions from three annual reports: RBC's, TD's and BMO's, each downloaded from the
bank's own investor relations site. Every entry has the answer, an exact quote, the page
and two flags. `auto_verified` means a script found the quote on that page, and a test
fails if one is missing. All 278 pass. `human_reviewed` is true for 12, the answers I
checked on the page myself.

How the questions were made: 66 come from the older [answer key](docs/glossary.md#answer-key). The other 212 were
drafted by a language model (Gemini 3 Flash, then Flash-Lite when the free
tier ran out) from pages picked with a seeded shuffle. A script kept a question only if
its quote is verbatim on the page. The model never decides what is correct. A script
finding the quote does not prove the question is good, so I read all 212 myself as well. For
those I did not check each answer against the page by hand, so `human_reviewed` stays false.

I split the questions before tuning anything and committed the split. The 66 older
questions are all dev, because earlier setups were already chosen on them. The 212 new
ones went to test or dev by a hash of their id. That gives 147 dev and 131 test
questions, and no test question was seen by any earlier choice.

The router has three outcomes. If the question matches a verified one, it returns the
stored answer, the page and the quote, labelled Verified. Otherwise it searches and
returns pages labelled Unverified. If the best page scores too low, or the question
names a different bank, it says "Not found in the report." A match needs three things: a
close [embedding](docs/glossary.md#embedding), agreement on banking slots (fiscal year,
quarter, metric, qualifier, segment and prefix negations), and a small language-inference
model that agrees the two questions mean the same thing. I tuned the match thresholds on
dev only, with one rule: no false Verified answer on dev. I tuned the "not found" gate on
dev for best abstention F1, so fewer in-scope questions get refused. Each frozen setup
was scored once on test. This is the second round on these test questions. The first December
version was scored on them too, and its results told me which parts to fix.

To test it I made probes, also drafted by a model and labelled by how they were made:
paraphrases of bank questions, [near-misses](docs/glossary.md#near-miss) that change the
year, metric or segment, questions not in the bank, and questions the report does not
answer. On test there are 126 paraphrases, 126 near-misses, 68 unseen questions and 107
out-of-scope questions. Nobody has read the probes one by one.

| Measure, on test | Result |
|---|---|
| Search [hit@5](docs/glossary.md#hit5), old best setup (whole pages, hybrid), 131 questions | 0.61 (0.53 to 0.69) |
| Search hit@5, new setup (100-word chunks, hybrid, reranker with page headers) | 0.84 (0.77 to 0.90) |
| Search [MRR](docs/glossary.md#mrr), old best, then new | 0.48 (0.41 to 0.55), then 0.64 (0.57 to 0.71) |
| Gap in hit@5, new minus old whole-page best | 0.23 (0.15 to 0.31), p = 0.000001 |
| Verified answers that were right | 1.00 (83 of 83; 0.96 to 1.00) |
| Paraphrases answered as Verified (coverage) | 0.66 (83 of 126; 0.57 to 0.74) |
| Near-misses wrongly answered as Verified | 0.00 (0 of 126; 0.00 to 0.03) |
| Abstentions that were right | 0.97 (92 of 95; 0.91 to 0.99) |
| Out-of-scope questions that got "not found" | 0.86 (92 of 107; 0.78 to 0.92) |
| In-scope questions wrongly told "not found" | 0.009 (3 of 320; 0.002 to 0.027) |
| Unverified answers citing a right page, unseen questions | 0.82 (56 of 68; 0.71 to 0.91) |
| Written answers with the right headline figure, numeric questions | 0.85 (52 of 61; 0.74 to 0.93) |
| Written answers that cite a right page | 0.71 (48 of 68; 0.58 to 0.81) |
| Written answers that pass the per-sentence number and citation check | 0.91 (62 of 68; 0.82 to 0.97) |

The last three rows come from [reports/answers_summary.json](reports/answers_summary.json):
a model wrote an answer for each of the 68 unseen test questions that took the Unverified
route, from the full text of the top 5 retrieved pages. Each sentence's figures are
checked against the page cited in that sentence, with one rewrite attempt when a draft
fails. That repair ran on 7 answers. The model refused 3 of the 68. Compared with the
previous chunk-snippet run on the 57 shared numeric questions, numeric accuracy rose by
0.14 (0.02 to 0.28; 12 only new, 4 only previous, p = 0.077), and citation checks passed
on 0.19 more of the 64 shared questions (0.06 to 0.31, p = 0.008).

Intervals are 95%: [bootstrap](docs/glossary.md#bootstrap) over questions for search, exact for the router counts. The
search gain over whole pages is real on this test: the new setup found 35 pages the old
one missed and missed 5 the old one found. Adding page headers and a 0.75 reranker rank
blend beat the previous [chunk](docs/glossary.md#chunk) reranker on dev, but on test hit@5 moved by 0.008 (-0.031
to 0.053, p = 1.000) and MRR moved by -0.027 (-0.068 to 0.012), so I do not claim a
search gain over the previous 0.83 setup.

The router upgrade worked on test. Paraphrase coverage rose from 0.27 (34 of 126) to
0.66 (83 of 126), a [paired gap](docs/glossary.md#paired-gap) of 0.39 (0.31 to 0.48), while near-misses
wrongly Verified stayed at 0 of 126. A similarity threshold alone fails: with no slot
rule and no meaning check, 88% of near-misses (111 of 126) came back as Verified. The
slot rule alone cuts that to 12% (15 of 126), and adding the meaning check brings it to
0. Tuning the "not found" gate for F1 cut wrong refusals of in-scope questions from 0.12
(37 of 320) to 0.009 (3 of 320; paired gap -0.11, -0.14 to -0.08). The price
is lower out-of-scope recall: 0.86 (92 of 107) against 0.99 (106 of 107) before (gap
-0.13, -0.21 to -0.07, p = 0.0001). Without the bank-name rule only 38% of out-of-scope
questions (41 of 107) are caught. See [reports/router_test.md](reports/router_test.md)
and [reports/retrieval_test_v2.md](reports/retrieval_test_v2.md).

Everything above was scored on the 131 test questions and the test probes, each setup
once, after the setups were frozen in [eval/frozen_setups_v2.json](eval/frozen_setups_v2.json)
and [eval/frozen_router.json](eval/frozen_router.json). The sections below are the
earlier 30-question work and stay as written.

Try the router: `python -m eval.sources fetch`, then
`python -m eval.ask_trusted --source rbc "What was RBC's reported net income for fiscal 2024?"`.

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
make eval   # reruns the first test (30 questions, one report)
```

[CLAIMS.md](CLAIMS.md) lists the command behind every other number.

## Result

This section is the first version of the project, on one report and 30 questions. I kept it as
written, because it shows how the work got here.

The first version, in July 2026, had an [answer key](docs/glossary.md#answer-key) of 10
questions and tried three ways of splitting the report. Ten questions were too few to
tell those apart. So in September I grew the key to 30 questions, added two more kinds
of search, and wrote down every question the best setup still gets wrong, and why.

The result in one line: on 30 questions, the best setup finds the right page in the top
5 for 0.70 of them and the [baseline](docs/glossary.md#baseline) for 0.50. The gap is 0.20 (0.03 to 0.40), and an
[exact test](docs/glossary.md#exact-test) cannot tell it from chance (p = 0.109). Why 30, and why 12? I have read all 30
questions. For 12 of them I also checked the answer on the report page myself. The other 18
were checked against the filing text by a script, question by question.

In December I tried to improve the search without fooling myself. I added 36 dev
questions, tuned on those alone, froze the setups, and then scored the 30 questions once
per setup. The tuned setup does not help on those 30: [hit@5](docs/glossary.md#hit5)
stays at 0.70 and [MRR](docs/glossary.md#mrr) falls from 0.52 to 0.48. See
[Tuning on dev, scoring on test](#tuning-on-dev-scoring-on-test).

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

Why 12? The 30 questions are two groups. For 12 of them I checked the answer on the report page myself.
The other 18 I proposed after the first results were known. I read those questions, but a
script checked their pages, not me. On the 12 alone, the best setup scores 0.58 (0.33 to 0.83) and the baseline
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

The older answer key in `gold_qa.jsonl` has 66 questions. The newer verified bank has 278
(see the section near the top). Questions 1 to 30 are the test set. Questions 31 to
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
a hand check: I read these 18 questions, but I did not check their answers on the pages myself. The check also found that for 10 of the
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
checked by script only, not on the page by me.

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
of the 30 answers are checked on the page by me, I picked the best setup on the same 30, and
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
