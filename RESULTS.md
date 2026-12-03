# Results

*3 December 2026. Covers the whole pipeline: reading the comments, grouping them into points and arguments, writing the report, the agency section for finished rules, and sampling for dockets too large to read in full. Every figure has an entry in `EXPERIMENTS.md`, which also holds the dead ends.*

## 1. Headline

- **Reading comment by comment finds more of what the agency answered than one call over the whole docket,** and the gap grows with the size of the docket: 89.6% against 68.5% of the agency's points on 17 dockets never used in development (+7, +12 and +30 points for small, medium and large dockets).
- **The extra claims are as faithful.** About 1 claim in 20 misreports the commenter, for the single call and the readers alike, and almost none are invented.
- **Grouping keeps the agency's issues apart.** On the development set every claim was placed, and pairs of claims the agency answered separately stayed in separate arguments 96% of the time.
- **Reports cover what they are meant to and nothing slips past the checks.** In the nine current reports, every argument and point chosen for the body is cited (for example 78 of 78 arguments on the EPA docket, 25 of 25 on ICE). Every count is added by code from what a statement cites; the model writes no numbers.
- **Very large dockets can be read for a fraction of the cost by sampling.** On a docket of 21,947 comments, reading 1,000 of its 15,817 short comments put the shares of support and opposition within half a point of the truth on average. Counts for points made by a hundred or more short commenters are within about a fifth; counts resting on a few sampled comments are rough, and the report says so.
- **Cost.** A docket of 100 to 140 comments costs roughly $2 to $3 end to end in batch mode, estimated from the rates in section 7. The full ICE docket cost about $19.40.

## 2. What the pipeline does

`scripts/run_docket.py` runs every step for one or more dockets.

| Step | Done by | What happens |
|---|---|---|
| Load | Code | Comments and attachments from the Mirrulations mirror, the commenter's own letter before any exhibits, up to 160,000 characters each. For a finished rule, the final rule's text |
| Plan | Code | If reading every comment with both readers would cost more than $3 (batch), the docket is sampled (section 6). Otherwise every comment is read |
| Read | Haiku 5.5 and Sonnet 5.5, one comment per call, low effort | Each reader lists the claims in a comment, each tied to the sentences it rests on. Code merges the two lists |
| Agency points (finished rules) | Haiku lists them, Sonnet judges | The points the agency says commenters made are listed from the final rule. Each is matched to claims: six candidates by word overlap, then a judge |
| Group | Sonnet, with Haiku assigning on very large dockets | Claims become points (one specific thing said) and points become arguments (one position). Dockets over 1,100 claims are first split into topics, and arguments taking the same position in different topics are joined |
| Choose | Code | Which arguments and points the report covers (section 5) |
| Write | Sonnet | An overview ("At a glance") and sections, every statement citing the arguments or points it rests on. A small call labels the overall sentiment |
| Check and count | Code | Statements that cite nothing, state a quantity of commenters, use a number their sources lack or cite both sides are removed. Code adds the count of comments behind each statement |
| Agency section | Code | What the agency accepted, and the widely made points it did not |

Each docket gets `report_selective.md` (finished rule) or `report_selective_open.md` (open rule, or with `--open`), `report_arguments.md` (every argument and point, with a quote) and, for a finished rule, `report_agency.md` (every matched answer in the agency's words).

## 3. Reading

### 3.1 Headline comparison

| Size group | Dockets | Reference points | Single call | Haiku reader | Sonnet reader | Both readers | Gap |
|---|---|---|---|---|---|---|---|
| Small (8 to 40 comments) | 8 | 221 | 78.7% | 73.8% | 82.4% | 85.5% | +7 |
| Medium (41 to 99) | 6 | 306 | 79.7% | 83.3% | 88.9% | 91.8% | +12 |
| Large (100 or more) | 3 | 708 | 60.5% | 78.5% | 87.0% | 90.0% | +30 |
| All | 17 | 1,235 | 68.5% | 78.9% | 86.6% | 89.6% | +21 |

Recall is pooled over reference points. "Gap" is both readers minus the single call, in points.

- **One large docket is not driving the result.** Averaging each docket's own recall gives gaps of +4, +11 and +28.
- **Docket by docket,** both readers beat the single call on 13 of 17, tie on 3 and lose on 1. They win all six medium and all three large dockets.
- **The readers hold steady while the single call drops.** Both readers stay between 85% and 92% in every group; the single call falls to about 60% on large dockets.
- **The second reader adds about 3 points at every size,** for about 5% extra cost.
- **Haiku alone beats the single Sonnet call on medium and large dockets,** at under a tenth of its price.

### 3.2 What was compared

| Configuration | What it is | Settings |
|---|---|---|
| Single call | One Sonnet 5.5 call given every comment in the docket | Default effort and thinking |
| Haiku reader | Haiku 5.5 reads one comment per call | Low effort, thinking off |
| Sonnet reader | Sonnet 5.5 reads one comment per call | Low effort, thinking reduced |
| Both readers | The two readers' claims merged in code | No model call |

- **Same text for everyone.** Every configuration sees up to 160,000 characters of each comment, letter first. The readers go through a long comment in parts of 32,000 characters; the single call takes it all in one prompt (the largest was about 622,000 tokens).
- **Reference.** The agency's own summaries of comments in the final rule, split into single points. Only points raised by the public, or with no stated source, are scored.
- **Scoring.** For each reference point and each source of claims, the six most similar claims by word overlap go to a judge (Sonnet 5.5), which marks those that make the same point. A point counts as recovered if any claim is marked "same". Each source is judged separately.
- **Merge rule.** Keep every Sonnet claim, and add each Haiku claim that cites a different set of sentences.

### 3.3 Evaluation set, per docket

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

### 3.4 Development set

Five small dockets used for all prompt and design work, plus two dockets of 140 comments each used as a scale test.

| Docket | Group | Comments | Points | Single call | Haiku reader | Sonnet reader | Both readers |
|---|---|---|---|---|---|---|---|
| APHIS-2013-0055 | small | 10 | 26 | 88.5% | 88.5% | 96.2% | 96.2% |
| CMS-2018-0110 | small | 15 | 19 | 68.4% | 68.4% | 68.4% | 68.4% |
| EPA-R05-OAR-2021-0536 | small | 14 | 75 | 84.0% | 66.7% | 77.3% | 80.0% |
| FAA-2017-0782 | small | 16 | 10 | 90.0% | 90.0% | 90.0% | 90.0% |
| FWS-R1-ES-2022-0061 | small | 20 | 11 | 90.9% | 90.9% | 81.8% | 81.8% |
| APHIS-2020-0101 | large | 140 | 20 | 70.0% | 90.0% | 85.0% | 95.0% |
| FWS-R1-ES-2007-0024 | large | 140 | 41 | 73.2% | 73.2% | 85.4% | 90.2% |

Pooled: on the five small dockets the single call scored 83.7% and both readers 82.3% (141 points). On the two large ones it was 72.1% against 91.8% (61 points).

### 3.5 Are the claims faithful?

Recall rewards writing more claims, and the readers write about four times as many as the single call. So a verifier checked a random sample of claims against the sentences they cite, with one of four labels: supported, citation (right, but part of the evidence is in a sentence it does not cite), overstated, or unsupported.

| Method | Sampled | Misreports the commenter (overstated or unsupported) |
|---|---|---|
| Single call | 300 | 4.5%, plus or minus 2.5 |
| Both readers | 302 | 6.0%, plus or minus 3.0 |

Evaluation set, checked by Opus 5.5, 100 claims per method from each size group, weighted by group. The margins are 95% intervals.

- **The two methods cannot be told apart** at this sample size.
- **Invented claims are rare:** 2 unsupported in 602.
- **Claims written by the Sonnet reader** misreport 4.3% of the time and those the Haiku reader added 7.8%, inside the margin of error.
- **Why Opus.** On 20 hand-labelled claims Opus matched the person on 17; Sonnet and Haiku on 12 or 13 at best, flagging four to six claims the person accepted. Opus costs too much to check every claim, so it checked a sample ($1.75). A repair loop for rejected claims was planned and not built: with unsupported claims under 1%, there is almost nothing to repair.

### 3.6 Hand labels

One person labelled 20 claims for the verifier and 15 pairs for the match judge, with the models' answers hidden (`scripts/hand_labels.py`). The judge agreed on same against not-same on 14 of 15 pairs, and in the one difference it was the stricter. Twelve of the 15 pairs were discussed before labelling, so this is closer to a joint reading than a blind one. Twenty claims is a sanity check, not a validation.

## 4. Grouping claims

Claims are grouped in two levels. A **point** is one specific thing commenters say ("30 days is too short to find housing"). An **argument** is one position, with its points under it ("keep the 60-day grace period"). A statement in the report cites either, and its count is the number of distinct comments behind what it cites.

The measure: pairs of claims that the judge matched to the same agency point should end up together, and pairs matched to different agency points should stay apart.

| Dockets | Claims | Kept together, by point / argument | Kept apart, by point / argument | Unplaced |
|---|---|---|---|---|
| Development set, five dockets | 721 | 60.3% / 88.6% | 99.5% / 96.3% | 0 |
| APHIS-2020-0101 (140 comments), no topics | 686 | 30 / 30 of 34 | 97.3% / 96.0% | 3 |
| FWS-R1-ES-2007-0024 (hawk, 140), no topics | 1,016 | 78 / 84 of 131 | 99.4% / 98.2% | 7 |
| ICEB-2025-0001, slice of 500 comments, topics | 5,172 | 32.5% / 76.8% | 99.6% / 74.6% | 0.5% |
| Same slice, cheap settings, piles of about 1,000 claims | 5,172 | 50.7% / 61.7% | 98.7% / 96.6% | 6.2% |

- **Points are fine, arguments are broad.** Pairs the agency answered separately are almost never put in the same point. Many pairs it answered together still end up in different points, because commenters word the same issue in different ways; they mostly meet again at the argument level.
- **Topics are used only above 1,100 claims.** Splitting the hawk docket into topics made each topic produce its own "oppose delisting" argument, and joining them back made one argument absorb nearly every issue (kept apart 69.5%). Listing points from the whole docket in one call did as well on one 140-comment docket and much better on the other, and cost about 40% less (entry 33).
- **On very large dockets the cheap settings place claims less well.** Haiku assigning claims to points leaves 4 to 7% of claims in no point, against under 1% with Sonnet. The full ICE run used Haiku because Sonnet would have cost $11.87 more (section 6.3).
- **Piles cut by embedding were worse than topics.** On the ICE slice, one pair of claims on different agency points in five shared an argument, against one in thirty with topics (entry 38).

## 5. Reports

### 5.1 What a report covers

The audience is the public, before and after the final rule.

- **"At a glance"** gives the most widely made arguments in a few statements.
- **The sections** cover arguments and points made in at least 5% of the comments, and never fewer than 2. For a finished rule they also cover those the agency answered; in a docket of 200 comments or more, only if at least 1% of comments made them (219 on ICE). Code chooses, so the same docket gives the same choice on every run.
- **"What the agency answered"** (finished rules) lists the points the agency accepted, in full or in part, and the widely made points it did not accept. Every matched answer, in the agency's own words, is in `report_agency.md`.
- **The overall sentiment** (in favour, neutral or against) is a model's reading, shown with the counted stances beside it.
- **Everything else,** including every argument one commenter made, is in `report_arguments.md`.

### 5.2 The current reports

| Docket | Comments | Finished rule: words, chosen arguments cited | Open rule: words, chosen arguments cited | Sentiment (counted stances) |
|---|---|---|---|---|
| FWS-R1-ES-2007-0024 (hawk) | 140 | 2,275, 14 of 14 | 1,495, 11 of 11 | against (125 oppose, 5 support, 4 modify) |
| APHIS-2020-0101 | 140 | 1,507, 19 of 19 | 1,006, 6 of 6 | in favour (133 support, 4 oppose, 3 modify) |
| AMS-NOP-19-0106 | 60 | 1,552, 11 of 11 | 871, 4 of 4 | against (29 oppose, 22 support, 4 unclear, 2 modify) |
| EPA-HQ-OAR-2022-0430 | 102 | 5,221, 78 of 78 | 1,792, 15 of 15 | against (43 modify, 36 oppose, 16 support) |
| ICEB-2025-0001 (sampled) | 21,947 | 4,308, 25 of 25 | not written | against (about 20,000 oppose of 22,000) |

Words include the agency section. Every chosen point is cited too (84 of 84 on ICE). No statement in these reports was removed by the checks.

- **Finished reports run longer where the agency answered many points.** The EPA final rule answers 106 of the readers' points, many of them made by a single company, and the report covers each.
- **Sentiment is right where the comments are one-sided** (hawk, APHIS, ICE). On a divided docket it is not stable: EPA was labelled neutral in one run and against in the next, on identical counts. That is why the counts are now shown beside it.
- **Counts in a sampled report carry their uncertainty:** "about 3,700 comments, likely 3,400 to 4,000", or only a size ("a few dozen comments") when too few sampled comments stand behind a figure for a range to mean much.

### 5.3 The checks

All checks are in code: a statement must cite something, state no quantity of commenters ("most commenters"), use no number its sources lack, and not cite arguments on opposite sides. "Commenters said" over a single comment becomes "A commenter said", and the reverse. A second check by a model was tried and dropped: of 9 of its removals examined, 6 were wrong, and three of those took a widely made argument out of a report (entry 27).

## 6. Very large dockets

### 6.1 Sampling

A docket whose full reading would cost more than $3 is read in four parts:

- **Form letters:** one copy of each group of identical or near-identical comments, by both readers. It stands for the whole group, an exact count.
- **Comments with attachments,** mostly organisations' letters: all of them, by both readers.
- **Long typed comments** (over 3,000 characters): all of them, by Haiku.
- **Short typed comments:** a random 1,000, by Haiku. Each stands for its share of the rest, so counts that include them are estimates.

### 6.2 Checked at full scale

To check the estimates, Haiku read all 15,817 short typed comments of ICEB-2025-0001 ($1.99), and 50 samples of 1,000 were compared with the full read (`scripts/check_sampling_full.py`, entry 39). Points were stood in for by claims with closely matching wording and the same stance.

| Commenters making the point (short comments) | Sample contains it | Count error, median (90th percentile) |
|---|---|---|
| 6 to 20 | 50% | 76% (239%) |
| 21 to 100 | 91% | 36% (86%) |
| 101 or more | 100% | 17% (41%) |

- **Stance shares are very accurate:** half a point off on average, under 2.5 points in the worst of 200 samples.
- **The rest follows the textbook.** At a 6.3% sample, a point made in k short comments is caught with chance 1 - 0.937^k, and its count rests on about 0.063k sampled comments.
- **What the report covers is safe.** A widely made point on this docket has over a thousand commenters, where counts are typically off by about a tenth. The weak spot is a point few short commenters made, which is why such counts are shown as rough sizes.
- **Spreading the sample over embedding groups barely helps.** Three models were tried (MiniLM, EmbeddingGemma, Harrier). Only Gemma made a measurable difference, on the largest points: count error 10.9% against 16.7% for random, better in 42 of 50 samples. Coverage and stance shares did not change. It is off by default (`--strata 10 --embed-model gemma` turns it on); the ICE run used it.

### 6.3 The full ICE run

ICEB-2025-0001 (ending "duration of status" for students; final rule July 2026): 21,947 comments, 4,492 read, 45,293 claims, 1,985 points in 221 arguments, 9.1% of claims in no point. The final rule describes 782 points from public comments, and 567 were matched to claims. Cost about $19.40: reading about $9, matching $2, grouping about $7.50, reports about $0.75. Three things went wrong on the way (section 8).

## 7. Cost

| Part | Rate, batch |
|---|---|
| Reading, both readers | About $0.85 per 100 comments (evaluation set: $8.05 for 959 comments) |
| Matching the agency's points | About $0.0013 per judge call, two calls per agency point; $2.01 for ICE's 782 points |
| Grouping | About $0.60 per 1,000 claims with Sonnet assigning (development set); on ICE about $0.17 per 1,000 with Haiku assigning |
| Report | $0.03 to $0.40 per docket |

| Run | Cost |
|---|---|
| Evaluation run, 17 dockets (readers $8.05, single calls $5.15, judge $4.59, reference $0.20) | $17.99 |
| Faithfulness check by Opus | $1.75 |
| Four featured dockets, finished and open reports (reading cached from the evaluation) | $1 to $1.50 per rerun |
| ICEB-2025-0001 slice tests (entries 32, 34, 38) | $7.93 |
| ICEB-2025-0001 full run, including the report fixes | about $19.40 |
| Full read of ICE short comments, for the sampling check | $1.99 |

## 8. What went wrong

- **A projection was badly off.** The ICE run was projected at $15 from cheap settings that the command given for it left out, and from 30,000 claims where the docket gave 45,293. It stopped before overspending, because every script checks its bucket before each call. It was finished with Haiku assigning claims, which costs a twentieth of Sonnet.
- **A failed call went unnoticed.** One grouping call on the EPA docket ran out of output room, the run went on as if it had nothing to join, and a later run grouped again and overwrote the arguments, so the report no longer matched them (entry 35). Failed calls are now retried with more room, reported at the end, and arguments are reused across reports of the same docket.
- **Joining arguments across topics ran in about 25 steps on ICE,** merging a few each time, at about $0.15 a step. It now stops when a step merges under 5% of the arguments, or after four steps, and later steps mix the arguments differently.
- **Answers cut off at the output limit were retried unchanged.** One ICE topic's points ran past 21,000 output tokens four times, so its 883 claims (2%) are in no argument. A cut-off call is no longer repeated as it is: a pile of claims is listed in halves, then quarters.
- **The ICE report first lost its largest section.** The arguments joined across topics went to one writing call listing 576 points; its answer was cut off and the section dropped, so the report covered 46 of its 96 chosen arguments. Writing calls now hold at most 100 points, with halves if still cut off. Done right, the report covered all 96 in 18,000 words, because the agency had answered 623 points; hence the 1% floor (section 5.1).
- **Sampled dockets gave slightly different requests on every run,** because weights were summed in an order that changes between runs. Now summed in a fixed order.
- **The model check on the report removed good statements** (section 5.3). Dropped.
- **Statements merged opposite sides,** so a view held by about 6 commenters showed 96 (entry 28). The writer now gives one side per statement, and code removes any statement citing both.
- **"A commenter said" appeared over 14 or 19 comments,** because the writer is not told counts. Code now fixes the opening.
- **The writer's judgement on what to include was not stable.** Given the same instruction, it kept 8 of 34 single-commenter arguments in one run and 34 of 34 in the next. All choices of what to cover are now made in code.
- **The final rule of a newer docket loaded empty,** because the mirror names its file `_content.html`, not `_content.htm`. Fixed.
- **The evaluation cost $19.74 against a planned $10,** and the ledger counts about 14% more than the console bills.

## 9. What was tried, and what was decided

| Question | What we saw | Decision |
|---|---|---|
| Does effort matter for the single call? | 53.9% at low effort, 63.8% at default (early runs) | The baseline runs at default effort |
| Should the second reader be a second Sonnet? | 92 of 141 points against 90 for Haiku plus Sonnet, at 17 times the cost | Keep Haiku |
| What limits recall on long comments? | One 1.43-million-character comment had its letter last, after 12 exhibits | Letter first, read in parts, cap at 160,000 characters |
| Which model should verify claims? | Against 20 hand labels: Opus 17, others 12 or 13 | Opus, on a sample |
| How should claims be grouped? | Arguments directly split one position or left a fifth of claims unplaced | Points first, then arguments |
| Should dockets be split into topics? | Splitting at 300 claims fragmented one-sided dockets | Only above 1,100 claims, in piles of about 1,000 |
| Who is the report for, and what does it cover? | Judgement on single commenters was unstable from run to run | The public; widely made and answered arguments and points, chosen in code |
| Is the model check on the report worth it? | 6 of 9 removals examined were wrong | Dropped |
| Can very large dockets be sampled? | Stance within half a point at 1,000 of 15,817; counts good above 100 commenters | Yes, above $3 projected; uncertain counts shown as ranges or sizes |
| Do embeddings help? | Stratified sampling: a small gain with Gemma on the largest counts only. Piles: worse | Off by default |

## 10. Limits

- **Recall measures coverage; faithfulness was checked on a sample** of 600 claims by one verifier model.
- **Few large dockets.** Three in the evaluation set, two in development, and one sampled docket (ICE).
- **The judge and the verifier are Claude models** scoring Claude output, checked against 15 and 20 hand labels.
- **Grouping is scored against the agency's grouping,** as matched by the judge. A good grouping that differs from how the agency answered scores lower.
- **The reports have been read, not measured.** Coverage of chosen arguments is counted; whether the statements are well written is a reader's judgement.
- **The sentiment label is a model's reading** and is unstable on divided dockets.
- **Sampled counts** assume random sampling within each part; their ranges ignore errors in reading and grouping.
- **The ICE report** leaves out 883 claims from one topic whose points could not be listed, and 9.1% of its claims fit no point.
- **The word-overlap shortlist can miss a match** that shares no vocabulary with the agency's point, which understates recall for every configuration.
- **No significance tests.** These are counts on 17 dockets.

## 11. How to reproduce

```bash
# evaluation of the readers
python scripts/select_eval_mixed.py
python scripts/build_reference.py --dockets configs/dockets/eval_mixed.txt --bucket evaluation
python scripts/run_eval.py --dockets configs/dockets/eval_mixed.txt --bucket evaluation
python scripts/run_verify.py --dockets configs/dockets/eval_mixed.txt --bucket evaluation --models opus --sample 100

# a report for any docket: reads, matches, groups and writes
python scripts/run_docket.py FWS-R1-ES-2007-0024 APHIS-2020-0101 AMS-NOP-19-0106 EPA-HQ-OAR-2022-0430 --name featured --bucket featured
python scripts/run_docket.py ICEB-2025-0001 --name ice --bucket featured --strata 10 --embed-model gemma --assign-model haiku

# sampling checks
python scripts/check_sampling.py --lists eval_mixed scale_small --seeds 10
python scripts/read_short.py ICEB-2025-0001 && python scripts/check_sampling_full.py ICEB-2025-0001
```

Every call is cached in `.cache/pca.db`, so a rerun costs nothing unless a prompt or the text changed. Results are written under `data/runs/<name>/<docket>/`.

## 12. Spend

The ledger records $69.64 against the $65 budget: development $16.17, evaluation $19.74, featured $31.74, live $1.99. It counts more than the console bills: on 3 December, with $50.21 recorded, the console showed $21 left ($44 billed). The console is the figure to trust.
