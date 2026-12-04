## Headline

- **Reading comment by comment finds more of what the agency answered than one call over the whole docket,** and the gap grows with the size of the docket: 89.6% against 68.5% of the agency's points on 17 dockets never used in development (+7, +12 and +30 points for small, medium and large dockets).
- **The extra claims are as faithful.** About 1 claim in 20 misreports the commenter, for the single call and the readers alike, and almost none are invented.
- **Grouping keeps the agency's issues apart.** On the development set every claim was placed, and pairs of claims the agency answered separately stayed in separate arguments 96% of the time.
- **Reports cover what they are meant to and nothing slips past the checks.** In the nine current reports, every argument and point chosen for the body is cited (for example 78 of 78 arguments on the EPA docket, 25 of 25 on ICE). Every count is added by code from what a statement cites; the model writes no numbers.
- **Very large dockets can be read for a fraction of the cost by sampling.** On a docket of 21,947 comments, reading 1,000 of its 15,817 short comments put the shares of support and opposition within half a point of the truth on average. Counts for points made by a hundred or more short commenters are within about a fifth; counts resting on a few sampled comments are rough, and the report says so.
- **Cost.** A docket of 100 to 140 comments costs roughly $2 to $3 end to end in batch mode, estimated from the rates under Cost below. The full ICE docket cost about $19.40.

### Headline comparison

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

### Are the claims faithful?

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

## Grouping claims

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
- **On very large dockets the cheap settings place claims less well.** Haiku assigning claims to points leaves 4 to 7% of claims in no point, against under 1% with Sonnet. The full ICE run used Haiku because Sonnet would have cost $11.87 more.
- **Piles cut by embedding were worse than topics.** On the ICE slice, one pair of claims on different agency points in five shared an argument, against one in thirty with topics (entry 38).

### Checked at full scale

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

## Cost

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

## Limits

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
