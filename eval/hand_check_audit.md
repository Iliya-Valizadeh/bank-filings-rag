# Hand-check audit

32 answer-key questions have a quote from the page instead of a hand check. A script confirmed each quote is on the page the key names.
18 were drafted earlier (questions 11 to 30). 14 are new, written from pages drawn with seed 20261116 (sampling record at the end).
To finish: open the PDF at the page, compare the quote with the page, and check the expected answer.
Then set `"verified_by": "hand"` and `"verified": true` for that question in `eval/gold_qa.jsonl`, and tick the box here.
Regenerate this file with `uv run python -m eval.check_gold --pdf data/raw/rbc_2024.pdf`. 12 questions are already marked hand.

Pages are 1-based PDF page numbers, as the PDF viewer counts them, not the number printed on the page.

## Questions 11 to 30 that had only a script check

| id | question | expected answer | PDF page | evidence quote | read by me |
|---|---|---|---|---|---|
| 11 | What was RBC's provision for credit losses (PCL) in fiscal 2024? | $3,232 million, up from $2,468 million in 2023. | p29 | "Total PCL $ 3,232 $ 2,468 PCL on loans is comprised of: Retail $ 414 $ 295" | [ ] |
| 12 | What was RBC's net interest margin (NIM) in 2024? | 1.54% on average earning assets, up 4 bps from 1.50%. | p23 | "Net interest margin (NIM) – on average earning assets, net (4) 1.54% 1.50%" | [ ] |
| 13 | What was RBC's liquidity coverage ratio (LCR) for the quarter ended October 31, 2024? | 128%. | p98 | "Total net cash outflows 313,441 Liquidity coverage ratio 128%" | [ ] |
| 14 | What was RBC's net stable funding ratio (NSFR) at the end of fiscal 2024? | 114%. | p100 | "Total RSF $ 965,984 Net Stable Funding Ratio (%) 114%" | [ ] |
| 15 | What was RBC's leverage ratio and why did it change from last year? | 4.2%, down 10 bps, mainly due to the HSBC Canada transaction and business-driven growth in leverage exposures. | p119 (key also lists p117) | "Our Leverage ratio of 4.2% was down 10 bps, primarily due to the impact of the HSBC Canada transaction" | [ ] |
| 16 | What were RBC's total risk-weighted assets (RWA) at October 31, 2024? | $672,282 million. | p117 | "Operational risk 89,543 79,883 Total RWA $ 672,282" | [ ] |
| 17 | What was RBC's efficiency ratio in 2024? | 59.7% reported (57.1% adjusted), compared with 59.9% in 2023. | p30 | "Non-interest expense $ 34,250 $ 30,813 Efficiency ratio (2) 59.7% 59.9%" | [ ] |
| 18 | What was RBC's effective income tax rate in 2024? | 18.2%, down 140 bps from 19.6%. | p31 (key also lists p30) | "The effective income tax rate of 18.2% decreased 140 bps, primarily due to the impact of the CRD" | [ ] |
| 19 | How much did RBC pay in total to acquire HSBC Canada? | Total cash consideration of $15.5 billion, including $13.5 billion for the common shares. | p25 (key also lists p194) | "Total consideration of $15.5 billion in cash included $13.5 billion for 100% of the common shares of HSBC Canada" | [ ] |
| 20 | What was the net interest margin in the Commercial Banking segment? | 4.06%, down from 4.39% in 2023. | p44 | "Net income $ 2,818 $ 2,582 Key ratios ROE (3) 18.5% 23.7% NIM 4.06% 4.39%" | [ ] |
| 21 | What was the efficiency ratio of the Personal Banking segment? | 43.2%, down from 44.0% in 2023. | p40 | "Key ratios ROE (3) 24.8% 28.9% NIM 2.43% 2.30% Efficiency ratio 43.2% 44.0%" | [ ] |
| 22 | How much net income did the Insurance segment earn in 2024? | $729 million, up from $549 million. | p54 | "Income before income taxes 937 717 Net income $ 729 $ 549" | [ ] |
| 23 | How much net income did Capital Markets earn in 2024? | $4,573 million, up from $4,139 million. | p58 | "Income before income taxes 4,572 3,981 Net income $ 4,573 $ 4,139" | [ ] |
| 24 | How many clients does RBC Insurance serve? | Approximately 4.9 million clients. | p52 | "RBC Insurance® provides insurance advice and protection to approximately 4.9 million clients" | [ ] |
| 25 | Who audited RBC's 2024 financial statements, and who was the engagement partner? | PricewaterhouseCoopers LLP; the engagement partner was Lona Mathis. | p145 | "The engagement partner on the audit resulting in this independent auditor’s report is Lona Mathis" | [ ] |
| 26 | Who is the Chair of RBC's Board of Directors? | Jacynthe Côté. | p10 (key also lists p11) | "A message from the Chair of the Board Jacynthe" | [ ] |
| 27 | When is RBC's 2025 Annual Meeting of Common Shareholders? | Thursday, April 10, 2025. | p249 | "The Annual Meeting of Common Shareholders will be held on Thursday, April 10, 2025" | [ ] |
| 30 | How did RBC's CET1 ratio change from 2023 to 2024, and what drove the change? | It fell 130 bps to 13.2% from 14.5%, mainly because of the HSBC Canada transaction and RWA growth, partly offset by internal capital generation and DRIP share issuance. | p119 (key also lists p117) | "Our CET1 ratio was 13.2%, down 130 bps from last year, primarily reflecting the impact of the HSBC Canada transaction and RWA growth" | [ ] |

## New questions from the seeded page sample

| id | question | expected answer | PDF page | evidence quote | read by me |
|---|---|---|---|---|---|
| 31 | By how much did RBC's total equity increase in fiscal 2024, according to the balance sheet discussion? | $12 billion or 10%. | p64 | "Total equity increased $12 billion or 10%, reflecting earnings, net of dividends" | [ ] |
| 32 | By how much did the notional amount of backstop liquidity facilities RBC provides to multi-seller conduits increase in fiscal 2024? | $1,798 million or 3%. | p65 | "the notional amount of backstop liquidity facilities we provide increased $1,798 million or 3% from last year" | [ ] |
| 33 | What amount of deferred tax assets did RBC recognize for tax losses and tax credits at October 31, 2024? | $331 million (October 31, 2023: $261 million). | p233 | "Deferred tax assets of $331 million were recognized at October 31, 2024 (October 31, 2023 – $261 million)" | [ ] |
| 34 | What short-term debt rating did Fitch Ratings give RBC as at December 3, 2024? | F1+. | p97 | "As at December 3, 2024 Short-term debt Legacy senior long-term debt (2) Senior long-term debt (3) Outlook Moody’s (4) P-1 Aa1 A1 stable Standard & Poor’s (5) A-1+ AA- A stable Fitch Ratings (6) F1+" | [ ] |
| 35 | Who is the Chief Financial Officer named in RBC's management reports dated December 3, 2024? | Katherine Gibson. | p142 | "David I. McKay President and Chief Executive Officer Katherine Gibson Chief Financial Officer Toronto, December 3, 2024" | [ ] |
| 36 | What were RBC's total unencumbered liquid assets in the liquidity reserve at October 31, 2024? | $536,690 million. | p93 | "Total liquid assets $ 650,045 $ 511,684 $1,161,729 $ 625,039 $ 536,690" | [ ] |
| 37 | After how many days past due does RBC generally write off credit card balances and the related allowance? | 180 days past due. | p160 | "For credit cards, the balances and related ACL are generally written off when payment is 180 days past due" | [ ] |
| 38 | What community investment commitment did RBC announce in 2024, and by when? | $2 billion in community investments by 2035. | p9 | "announced a commitment of $2 billion in community investments(10) by 2035" | [ ] |
| 39 | What net amount of assets purchased under reverse repurchase agreements and securities borrowed was presented on RBC's Consolidated Balance Sheets at October 31, 2024? | $350,803 million (gross $495,881 million less $145,078 million offset). | p243 | "Assets purchased under reverse repurchase agreements and securities borrowed $ 495,881 $ 145,078 $ 350,803" | [ ] |
| 40 | What was Corporate & Investment Banking revenue in fiscal 2024? | $6,399 million, up $806 million or 14%. | p59 | "Corporate & Investment Banking revenue of $6,399 million increased $806 million or 14% from last year" | [ ] |
| 41 | How did RBC rank among banks by market capitalization as it entered fiscal 2025? | A top-10 bank globally and top-five in North America. | p7 | "We entered our fiscal 2025 year as a top-10 bank globally and top-five in North America by market capitalization" | [ ] |
| 42 | How much did RBC earn in fees from banking services in fiscal 2024? | $6,347 million (2023: $6,112 million). | p173 | "For the year ended October 31, 2024, we earned $6,347 million in fees from banking services" | [ ] |
| 43 | What were RBC's income taxes at the Canadian statutory tax rate in fiscal 2024? | $5,502 million, at a rate of 27.7%. | p232 | "Income taxes at Canadian statutory tax rate $ 5,502 27.7% $ 5,037 27.7%" | [ ] |
| 44 | What were the parent company's loans, net of allowance for loan losses, at October 31, 2024 (Note 31, condensed balance sheet)? | $839,424 million. | p245 | "Loans, net of allowance for loan losses 839,424 709,635" | [ ] |

## Sampling record

Seed 20261116. Rule: random.Random(seed).sample(pages with at least min_chars characters of extracted text, sample_size), taken in that order; one question per page; a page is skipped when it has no clean single-answer fact.
Sample size 40. Pages with at least 1500 characters of text are eligible. The script redraws the sample from the PDF on every run and fails if it differs from the order below.

Drawn order: 64, 65, 175, 114, 233, 97, 142, 178, 93, 160, 9, 243, 59, 189, 7, 207, 146, 141, 173, 240, 104, 232, 73, 157, 245, 122, 156, 102, 155, 76, 193, 17, 68, 159, 223, 246, 128, 177, 42, 130.

The first 25 drawn pages were walked, which gave 14 questions and 11 skipped pages. The other 15 drawn pages were not needed.

| drawn position | page | outcome |
|---|---|---|
| 1 | 64 | question 31 |
| 2 | 65 | question 32 |
| 3 | 175 | skipped: table of Level 3 valuation inputs and ranges, many equal rows, no single headline figure |
| 4 | 114 | skipped: capital management framework narrative, no single figure |
| 5 | 233 | question 33 |
| 6 | 97 | question 34 |
| 7 | 142 | question 35 |
| 8 | 178 | skipped: Level 3 roll-forward table, many equal rows, no single headline figure |
| 9 | 93 | question 36 |
| 10 | 160 | question 37 |
| 11 | 9 | question 38 |
| 12 | 243 | question 39 |
| 13 | 59 | question 40 |
| 14 | 189 | skipped: allowance for credit losses roll-forward table, many equal rows |
| 15 | 7 | question 41 |
| 16 | 207 | skipped: hedging notional table, many similar rows by currency |
| 17 | 146 | skipped: audit opinion text, its one fact (the auditor) repeats question 25 |
| 18 | 141 | skipped: table of contents, no figure |
| 19 | 173 | question 42 |
| 20 | 240 | skipped: segment reporting framework text and a many-row table |
| 21 | 104 | skipped: list of risk factors, no figure |
| 22 | 232 | question 43 |
| 23 | 73 | skipped: stress testing narrative, no figure |
| 24 | 157 | skipped: fair value judgment narrative, no figure |
| 25 | 245 | question 44 |
