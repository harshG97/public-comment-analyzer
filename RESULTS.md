# Results

*2 December 2026. Covers the reader stage (loading comments, the two readers, the merge, the single-call baseline) and a first check of whether the extracted claims are faithful. The coverage agent, clustering and report are not built yet, so nothing here measures them.*

## 1. Headline

On 17 dockets that were never used in development, reading comment by comment recovers more of what the agency responded to than one call over the whole docket, and the gap grows with the size of the docket.

| Size group | Dockets | Reference points | Single call | Haiku reader | Sonnet reader | Both readers | Gap |
|---|---|---|---|---|---|---|---|
| Small (8 to 40 comments) | 8 | 221 | 78.7% | 73.8% | 82.4% | 85.5% | +7 |
| Medium (41 to 99) | 6 | 306 | 79.7% | 83.3% | 88.9% | 91.8% | +12 |
| Large (100 or more) | 3 | 708 | 60.5% | 78.5% | 87.0% | 90.0% | +30 |
| All | 17 | 1,235 | 68.5% | 78.9% | 86.6% | 89.6% | +21 |

Recall is pooled over reference points. "Gap" is both readers minus the single call, in points.

- **One large docket is not driving the result.** Averaging each docket's own recall gives gaps of +4, +11 and +28.
- **Docket by docket,** both readers beat the single call on 13 of 17, tie on 3 and lose on 1. They win all six medium and all three large dockets.
- **The readers hold steady while the single call drops.** Both readers stay between 85% and 92% in every group. The single call falls to about 60% on large dockets.
- **The second reader adds about 3 points at every size,** for about 5% extra cost.
- **Haiku alone beats the single Sonnet call on medium and large dockets,** at under a tenth of its price.
- **The extra claims are not less faithful.** On a random sample checked by the verifier that agrees best with hand labels, about 1 claim in 20 misreports the commenter, for the single call (4.5%) and for the readers (6.0%) alike. Almost none are invented outright (section 5).

## 2. What was compared

| Configuration | What it is | Settings |
|---|---|---|
| Single call | One Sonnet 5.5 call that is given every comment in the docket | Default effort and thinking |
| Haiku reader | Haiku 5.5 reads one comment per call | Low effort, thinking off |
| Sonnet reader | Sonnet 5.5 reads one comment per call | Low effort, thinking reduced |
| Both readers | The two readers' claims merged in code | No model call |

- **Same text for everyone.** Every configuration sees up to 160,000 characters of each comment, with the commenter's own letter placed before exhibits. The readers go through a long comment in parts of 32,000 characters. The single call takes it all in one prompt (the largest was about 622,000 tokens).
- **Reference.** The agency's own summaries of comments in the final rule, split into single points. Only points raised by the public, or with no stated source, are scored.
- **Scoring.** For each reference point and each source of claims, the six most similar claims by word overlap go to a judge (Sonnet 5.5), which marks the ones that make the same point. A point counts as recovered if any claim is marked "same". Each source is judged separately, so one configuration's score cannot change when another is added.
- **Merge rule.** Keep every Sonnet claim, and add each Haiku claim that cites a different set of sentences.

## 3. Evaluation set, per docket

Drawn at random with a fixed seed inside each size group, at most two dockets per agency per group (`scripts/select_eval_mixed.py`). 959 comments in all.

| Docket | Group | Comments | Points | Single call | Haiku reader | Sonnet reader | Both readers |
|---|---|---|---|---|---|---|---|
| FAA-2020-0981 | small | 8 | 10 | 90.0% | 70.0% | 90.0% | 90.0% |
| CMS-2020-0011 | small | 10 | 11 | 81.8% | 63.6% | 72.7% | 81.8% |
| APHIS-2018-0062 | small | 12 | 12 | 83.3% | 91.7% | 66.7% | 75.0% |
| APHIS-2016-0050 | small | 12 | 14 | 92.9% | 92.9% | 92.9% | 92.9% |
| FWS-R4-ES-2018-0046 | small | 24 | 23 | 78.3% | 73.9% | 87.0% | 87.0% |
| FAA-2022-1203 | small | 32 | 16 | 68.8% | 68.8% | 81.2% | 81.2% |
| EPA-HQ-OAR-2018-0638 | small | 32 | 63 | 77.8% | 66.7% | 76.2% | 82.5% |
| FWS-R8-ES-2018-0076 | small | 35 | 72 | 76.4% | 76.4% | 87.5% | 88.9% |
| FWS-R2-ES-2016-0077 | medium | 49 | 7 | 57.1% | 57.1% | 71.4% | 71.4% |
| FAA-2017-0141 | medium | 51 | 18 | 88.9% | 88.9% | 94.4% | 94.4% |
| USCBP-2020-0009 | medium | 55 | 160 | 82.5% | 84.4% | 91.2% | 95.6% |
| MSHA-2018-0016 | medium | 60 | 43 | 76.7% | 81.4% | 86.0% | 86.0% |
| AMS-NOP-19-0106 | medium | 60 | 32 | 75.0% | 75.0% | 84.4% | 84.4% |
| EPA-HQ-OA-2020-0128 | medium | 65 | 46 | 76.1% | 89.1% | 87.0% | 91.3% |
| FDA-2016-N-3818 | large | 100 | 169 | 63.3% | 76.3% | 91.7% | 94.1% |
| EPA-HQ-OAR-2022-0430 | large | 102 | 165 | 63.0% | 72.1% | 81.8% | 86.1% |
| CMS-2014-0132 | large | 252 | 374 | 58.0% | 82.4% | 87.2% | 89.8% |

`FWS-R2-ES-2016-0077` has only 7 scored points, so its own figures are noisy.

## 4. Cost of the evaluation run

| Part | Calls | Cost (Batch API) |
|---|---|---|
| Sonnet reader | 1,042 | $7.68 |
| Haiku reader | 1,042 | $0.37 |
| Single calls | 17 | $5.15 |
| Judge | 3,705 | $4.59 |
| Building the reference | 119 | $0.20 |

Both readers together cost $8.05 against $5.15 for the single calls, about 1.6 times as much.

The readers wrote 13,025 merged claims against 2,987 from the single call. Of the merged claims, 811 were found only by Sonnet and 419 only by Haiku, and 88 pairs took opposite stances (support against oppose) on the same sentences.

## 5. Are the claims faithful?

Recall rewards writing more claims, and the readers write about four times as many as the single call. So a verifier checked claims against the sentences they cite. It sees only those sentences, one neighbour on each side, and the rule's title. Each claim gets one of four labels: supported, citation (right, but part of the evidence is in a sentence it does not cite), overstated (reports something the commenter did not say), or unsupported.

**Evaluation set, random sample of 600 claims, checked by Opus 5.5** (100 per method from each size group; the "all" row weights the groups by their number of claims):

| Method | Group | Sampled | Supported | Citation | Overstated | Unsupported | Misreports the commenter |
|---|---|---|---|---|---|---|---|
| Single call | Small | 100 | 93 | 3 | 4 | 0 | 4.0% |
| Single call | Medium | 100 | 97 | 0 | 3 | 0 | 3.0% |
| Single call | Large | 100 | 89 | 5 | 6 | 0 | 6.0% |
| Single call | All | 300 | | | | | 4.5%, plus or minus 2.5 |
| Both readers | Small | 102 | 93 | 4 | 4 | 1 | 4.9% |
| Both readers | Medium | 100 | 91 | 4 | 5 | 0 | 5.0% |
| Both readers | Large | 100 | 88 | 5 | 6 | 1 | 7.0% |
| Both readers | All | 302 | | | | | 6.0%, plus or minus 3.0 |

"Misreports" is overstated plus unsupported. The margins are 95% intervals.

- **The two methods cannot be told apart** at this sample size. Both are in the mid single digits.
- **Invented claims are rare:** 2 unsupported in 602.
- **Within the readers' claims,** those written by the Sonnet reader misreport 4.3% of the time (187 sampled) and those the Haiku reader added 7.8% (115 sampled). The gap is inside the margin of error.
- **Claims found by only one reader** misreport 7.4% of the time against 5.5% for claims both found, but only 27 such claims were sampled, so this says nothing either way.
- **What the flags look like:** a basis the commenter never cited, a ratio reported as low when the commenter said high, a question turned into a demand. Every flagged claim with its quoted sentences is in `data/runs/eval_mixed/verifier_spotcheck_opus_sample.md`.

**Why Opus, and why a sample.** On the dev set (950 claims) Sonnet and Haiku verifiers agreed that almost nothing is unsupported (0.3% and 1.1%), but they disagreed on which claims are overstated: Sonnet flagged 166, Haiku 105, and only 49 were flagged by both. Hand labels settled which to trust (section 6). Opus matched them best but costs too much to check all 16,000 evaluation claims, so it checked a sample. This run cost $1.75.

**A repair loop was planned and not built.** The plan sent rejected claims back to the reader once. With unsupported claims at well under 1%, there is almost nothing to repair.

## 6. Hand labels

One person labelled 20 claims for the verifier and 15 pairs for the match judge, with the models' answers hidden (`scripts/hand_labels.py`, sheets in `data/labels/hand/`).

**Match judge.** The judge gave the same label on 12 of 15 pairs and agreed on same against not-same, the decision that feeds recall, on 14 of 15. In the one difference the judge was the stricter. It never called a pair "same" that the person did not. Twelve of the 15 pairs were talked through with the assistant before labelling, so this is closer to a joint reading than a blind one. The three labelled alone all matched.

**Verifier.** The sheet was loaded with suspect claims: 15 of the 20 had been flagged by at least one model. The person marked 18 supported, 1 citation and 1 overstated.

| Verifier | Prompt | Same label as the person | Claims flagged |
|---|---|---|---|
| Haiku, low effort | first / rewritten | 9 / 13 | 5 / 4 |
| Sonnet, low effort | first / rewritten | 12 / 13 | 9 / 6 |
| Sonnet, default effort | first / rewritten | 12 / 13 | 7 / 5 |
| Opus | first / rewritten | 17 / 17 | 2 / 2 |

- **Model strength mattered more than the prompt or the effort setting.** The rewritten prompt (`prompts/verifier_gist.md`) cut some false flags for Haiku and Sonnet, but they still flagged four to six claims the person accepted.
- **Opus's two flags are arguable the other way.** In one the claim attributes to the commenter something the agency proposed; in the other it says "3-business-day" where the commenter wrote "3-day".
- **One claim was missed by seven of the eight variants,** Opus included. Spotting it needs knowing what the rule does, and the verifier is given only the rule's title. Showing it the linked provisions would address that.
- **Eight of the 20 claims were talked through before labelling.** On the 12 labelled alone, every one was marked supported, and Sonnet and Haiku each flagged 5.
- The rewritten prompt was written after seeing these labels, so its score shows it can be calibrated to them, not that it is validated. Twenty claims is a sanity check.

## 7. Development set

Five small dockets used for all prompt and design work, plus two dockets of 140 comments each used once as a scale test.

| Docket | Group | Comments | Points | Single call | Haiku reader | Sonnet reader | Both readers |
|---|---|---|---|---|---|---|---|
| APHIS-2013-0055 | small | 10 | 26 | 88.5% | 88.5% | 96.2% | 96.2% |
| CMS-2018-0110 | small | 15 | 19 | 68.4% | 68.4% | 68.4% | 68.4% |
| EPA-R05-OAR-2021-0536 | small | 14 | 75 | 84.0% | 66.7% | 77.3% | 80.0% |
| FAA-2017-0782 | small | 16 | 10 | 90.0% | 90.0% | 90.0% | 90.0% |
| FWS-R1-ES-2022-0061 | small | 20 | 11 | 90.9% | 90.9% | 81.8% | 81.8% |
| APHIS-2020-0101 | large | 140 | 20 | 70.0% | 90.0% | 85.0% | 95.0% |
| FWS-R1-ES-2007-0024 | large | 140 | 41 | 73.2% | 73.2% | 85.4% | 90.2% |

Pooled: on the five small dockets the single call scored 83.7% and both readers 82.3% (141 points). On the two large ones it was 72.1% against 91.8% (61 points). The evaluation set shows the same pattern.

## 8. What was tried, and what was decided

Figures in this section come from the dev set. Rows marked (early) were measured before long comments were read in full and with an older version of the judge, so compare them only within their own row.

| Question | What we saw | Decision |
|---|---|---|
| Does the effort setting matter for the single call? (early) | 53.9% at low effort, 63.8% at default | The baseline runs at default effort |
| Does Opus help the single call? (early) | 61.7% against 63.8% for Sonnet, at twice the cost | Opus is not used |
| Should the second reader be a second Sonnet with a different prompt? (early) | 92 of 141 points against 90 for Haiku plus Sonnet. The second Sonnet repeated the first: 219 of its 354 claims cited exactly the same sentences. It cost $0.34 against $0.02 | Keep Haiku as the second reader |
| How should the two readers be merged? (early) | Replacing a coarse claim with the other reader's finer ones lost matches | Keep every Sonnet claim and drop only exact-evidence duplicates |
| What limits recall on long comments? | One comment was 1.43 million characters in 12 attachments, with the commenter's letter last. The first 32,000 characters were all exhibits. After putting the letter first and reading in parts, the Sonnet reader went from about 45% to 77% on that docket | Letter first, read in parts, cap at 160,000 characters |
| Is the single call being compared fairly? | Given the same text as the readers, it went from 50.7% to 84.0% on that docket and matched the readers on small dockets | The baseline always gets the same text |
| Does the single call hold up as dockets grow? | No. On the two 140-comment dockets it wrote 1.8 claims per comment against 4.0 for the Sonnet reader, with room left in its output | Evaluate across docket sizes, not only small dockets |
| How should the judge see candidates? | One shared shortlist let near-identical claims crowd each other out. One pooled list per point made the judge stricter as the list grew | Judge each source on its own six candidates |
| What should the verifier's labels be? | With one "partial" label, a quarter of claims got it and two models agreed on few of them. It mixed naming the rule, a citation slip, and a real misreport | Four labels, and the verifier is told the rule's title |
| Which model should verify? | Against 20 hand labels: Opus 17, Sonnet and Haiku 12 or 13 at best. Effort setting made no difference | Opus, on a sample for measurement. In the pipeline, a cheap model screens and Opus checks what it flags (not built yet) |
| Is a repair loop needed? | Unsupported claims are under 1% | Not built |

## 9. Limits

- **Recall measures coverage. Faithfulness was checked on a sample.** About 1 claim in 20 misreports the commenter for either method (section 5), from 600 claims and one verifier model. Whether the readers' extra claims are useful, or repeat each other, is not measured. Clustering is meant to deal with repeats.
- **Few large dockets.** Three in the evaluation set and two in development.
- **Settings favour the single call.** It ran at default effort, the readers at low. Readers at default effort have not been tried.
- **One judge, checked on 15 pairs.** The judge is a Claude model scoring Claude output. It agreed with hand labels on 14 of 15, but most of those pairs were discussed before labelling (section 6).
- **The verifier is a Claude model too,** and its best version still disagrees with a person on 3 claims in 20.
- **The word-overlap shortlist can miss a match** that shares no vocabulary with the reference point. That understates recall for every configuration.
- **The reference is what the agency chose to answer,** extracted by a model. A point may refer to a comment that is not in the data, or that lies beyond the 160,000-character cap.
- **No significance tests.** These are counts on 17 dockets.

## 10. How to reproduce

```bash
python scripts/select_eval_mixed.py                                        # writes configs/dockets/eval_mixed.txt
python scripts/build_reference.py --dockets configs/dockets/eval_mixed.txt --bucket evaluation
python scripts/run_eval.py --dockets configs/dockets/eval_mixed.txt --bucket evaluation
python scripts/run_eval.py --dockets configs/dockets/dev_small.txt         # the five small dev dockets
python scripts/run_eval.py --dockets configs/dockets/scale_small.txt       # the two large dev dockets
python scripts/run_verify.py --dockets configs/dockets/dev_small.txt --models sonnet,haiku
python scripts/run_verify.py --dockets configs/dockets/eval_mixed.txt --bucket evaluation --models opus --sample 100
python scripts/hand_labels.py score                                        # the hand labels against the judge and the verifiers
python scripts/hand_labels.py variants                                     # verifier models and prompts on the labelled claims
```

Every call is cached in `.cache/pca.db`, so a rerun costs nothing unless a prompt or the text changed. Per-docket claims, judgments and `recall.csv` are written under `data/runs/<list>/`.

## 11. Spend to date

$27.36 of the $65 budget: $7.62 on development and $19.74 on the evaluation.
