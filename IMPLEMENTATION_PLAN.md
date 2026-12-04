# Implementation Plan: Multi-Agent Public Comment Analyzer

*Updated 3 December 2026. Companion to PROPOSAL.md; where the two differ, this file wins. It records what is built, how it works, and what was planned and dropped. Measurements are in RESULTS.md and the path to them in EXPERIMENTS.md. The larger research design is in IMPLEMENTATION_PLAN_full_scope.md and summarized in section 10.*

## 0. Scope and status

- **This is a project and demo, not a paper.** The evaluation is small: 17 dockets in three size groups, plain counts.
- **Built and run:** loading, sampling for very large dockets, the two readers and their merge, the single-call baseline, the agency's points and the match judge, grouping claims into points and arguments, the report writer with its code checks, the agency section, and one command that runs it all (`scripts/run_docket.py`). The verifier is built and was used to measure faithfulness on a sample; it is not a step of the pipeline.
- **Reports exist for five dockets:** four of 60 to 140 comments (finished and open-rule versions) and ICEB-2025-0001, with 21,947 comments, sampled.
- **Not built:** the demo app, the LangGraph assembly and its event stream, the coverage agent, the reader-disagreement flags, the injection test, form-letter delta reading, and provision extraction for live runs. Section 4.2 says why each was dropped or deferred.
- **Data.** All text (comments, attachments, proposed and final rules) comes from Mirrulations. DOCKET supplies labels only, joined on the Regulations.gov document ID. DOCKETBench tests comment anticipation, so we do not claim comparable numbers.
- **The only reference** is the agency's own response-to-comments text, extracted from the final rule.
- **Models.** Claude only: Haiku 5.5 and Sonnet 5.5 in the pipeline. Opus 5.5 is used for one thing, checking a sample of claims for faithfulness, because it agrees best with hand labels.
- **Budget.** $65 of API credit. The ledger records $69.64 against it because it counts more than the console bills (section 9).

## 1. Data checks (run 2 December 2026)

| Check | Result |
|---|---|
| DOCKET on Hugging Face | Has the benchmark docket list, provisions, claims with provision matches, cluster-to-document mapping, per-comment features (commenter type, form-letter flag, attachment counts) and judge labels. Raw text is only a sample: 23,482 of 738,463 comments in the benchmark dockets. Extracted agency responses are not released. No dataset card, so the license is unknown |
| Mirrulations | Reachable without an account. All 425 benchmark dockets with 5 to 100 clusters are present, and 424 have at least 90% of DOCKET's comment IDs. Layout: `raw-data/<agency>/<docket>/text-<docket>/{comments,documents,docket}/` for JSON and rule HTML, `raw-data/.../binary-<docket>/comments_attachments/` for PDFs, `derived-data/<agency>/<docket>/mirrulations/extracted_txt/comments_extracted_text/pdfminer/` for attachment text. Newer dockets name the rule text `_content.html` rather than `_content.htm`; both are read |
| Usable dockets | 256 of the 425 have their comments present and a final rule with signs of a response-to-comments section (FAA 106, EPA 51, FWS 30, CMS 23, APHIS 12, others 34) |
| Text volume | Median comment about 770 tokens, the 90th percentile about 7,400, the largest over 12 million. Attachments hold 98% of all text |
| Anthropic account | `claude-haiku-5-5`, `claude-sonnet-5-5`, `claude-opus-5-5` confirmed. Real comments average 3.05 characters per token. Rate limits 4,000 requests, 2M input and 400K output tokens per minute. Live calls without streaming must keep their output limit under about 21,333 tokens |

Scripts: `scripts/inspect_docket.py`, `scripts/build_candidates.py`, `scripts/check_mirrulations.py`, `scripts/check_anthropic.py`.

## 2. Repo layout

```
pca/
  schemas.py       pydantic records (section 3)
  text.py          cleaning and sentence splitting with offsets
  llm.py           Anthropic wrapper: structured output, effort and thinking, retries (once, with more output room;
                   never unchanged after a cut-off), concurrency limit, prompt caching, budget guard,
                   batch submit, poll and resume
  store.py         SQLite: result cache, cost ledger, batch records
  prompts.py       loads prompts/<name>.md
  budgets.py       spending limit per bucket, read by every script
  embed.py         optional local sentence embeddings (MiniLM, EmbeddingGemma, Harrier), cached, and k-means
  baselines.py     single-call baseline
  data/            mirrulations.py (loading, reading order for long comments), docket_labels.py, assemble.py
  steps/
    sampling.py    the plan for a docket too large to read in full, weights, counts with ranges
    forms.py       near-duplicate groups (MinHash), used to find form letters when sampling
    reader.py      one call per comment, long comments in parts
    merge.py       the two readers' claims merged in code
    cluster.py     topics, points and arguments, and joining across topics
    agency.py      the agency's answers linked to points; what the report covers; the agency section
    writer.py      the report writer and renderer, sentiment label, parts for large topics
    report_check.py code checks on every statement
    verifier.py    faithfulness check on sampled claims (measurement only)
  evaluation/
    reference.py   the agency's points from the final rule
    judge.py       shortlist, match judge (one call per source) and recall
    grouping.py    pair agreement for grouping
    full_sample.py measures for the full-scale sampling check
    sizes.py       docket size groups
configs/dockets/   docket lists
prompts/           one file per prompt
scripts/           run_docket.py (the pipeline), run_eval.py, build_reference.py, run_readers.py, run_cluster.py,
                   run_report.py, run_verify.py, hand_labels.py, check_sampling.py, read_short.py,
                   check_sampling_full.py, count_distinct.py, select_eval_mixed.py, and the data checks
tests/             119 tests, with fake clients for every model call
```

Every step is a plain function or script that runs on its own; `run_docket.py` calls them in order.

## 3. Core contracts

**Sentence IDs are the backbone.** `text.py` splits each comment into sentences with character offsets. Readers cite sentence numbers, never retyped quotes, so a quote is rebuilt from the source and is verbatim by construction. Two readers' claims are matched in code by sentence overlap.

| Record | Key fields |
|---|---|
| Comment | comment_id, docket_id, commenter group, segments (body or attachment), sentences |
| Claim | claim_id, comment_id, text, stance (support, oppose, modify, unclear), sentence_ids, reader_model |
| Point | title, text, claim_ids, comment_ids, topic, weight and spread (sampled dockets) |
| Argument | argument_id, title, text, stance, points, comment_ids, counts by commenter group, weight, estimated, spread |
| Statement | text, sources (an argument, or a point of one), problems found by the checks |
| Plan | which comments are read, by which readers, and how many comments each stands for |

**Other rules**

- **The model never writes a count.** Code computes every number in a report from what each statement cites.
- **Choices that should not change between runs are made in code:** what a report covers, which comments are sampled.
- **Every call is cached** by a hash of its full request, so rerunning any step is free unless its input changed. Sampled weights are summed in a fixed order so the requests are the same on every run.

## 4. Pipeline

### 4.1 As built

`python scripts/run_docket.py <docket ids> --name <folder> --bucket <bucket> [--open] [--mode batch|live]`

| Step | How | Model | On failure |
|---|---|---|---|
| Load | Comment JSON, extracted attachment text and rule HTML from Mirrulations, fetched if not on disk. Each comment is cut at 160,000 characters; for one longer than 32,000, the commenter's own documents come before exhibits | none | Unreadable comments are counted in the report |
| Plan | If reading every comment with both readers would cost more than $3 in batch, the docket is sampled: one copy of each form letter and every comment with an attachment by both readers, every long typed comment (over 3,000 characters) by Haiku, a random 1,000 short typed comments by Haiku. Each comment read carries the number it stands for. `--strata 10 --embed-model gemma` spreads the sample over embedding groups | none | n/a |
| Read | One call per comment, a long comment in parts of 32,000 characters with sentence numbers running through. Output: claims with sentence numbers, stance and the commenter's group. Both readers use the same prompt. Merge: every Sonnet claim, plus each Haiku claim citing different sentences | Haiku and Sonnet, low effort | One retry with more output room; a long comment keeps the parts that succeeded and is counted as partial |
| Agency points | For a finished rule: the passages where the agency summarizes comments, split into single points. Each point is matched to claims: six candidates per reader by word overlap, then a judge | Haiku lists, Sonnet judges | Retried like any call; a failed listing has not occurred and is not tested |
| Group | Up to 1,100 claims: list the points from all claims, assign each claim to a point, group points into arguments by position. Above that: list topics and assign claims to them first (piles of about 1,000), then the same per pile, then join arguments that take the same position across topics, in steps of at most 100 that stop when a step joins under 5% or after four steps. Arguments are reused when the claims and settings have not changed | Sonnet lists and groups; Sonnet or Haiku (`--assign-model`) assigns; Haiku assigns topics | A listing cut off at its output limit is retried in halves, then quarters. Claims that fit nothing are kept as their own entries and counted |
| Choose | Arguments and points made in at least 5% of comments (never fewer than 2). For a finished rule also those the agency answered, if at least 1% of comments made them (below 200 comments, every answered one) | none | n/a |
| Write | "At a glance" from the most widely made arguments; sections from the chosen ones, at most 100 listed points per call, so a large topic is written in parts; every statement cites arguments or points. A small call labels the sentiment | Sonnet | A part cut off at its limit is written again in halves, then quarters; still missing, the run warns |
| Check and count | A statement must cite something, state no quantity of commenters, use no number its sources lack, and not cite both sides; failures are left out and kept in the JSON with the reason. Openings are made to agree with the count. Counts in a sampled docket carry a range, or only a size when too few sampled comments stand behind them | none | n/a |
| Agency section | Points accepted in full or in part, and widely made points not accepted, with the agency's reply; every matched answer in `report_agency.md` | none | n/a |

**Prompt injection:** comment text only appears inside a marked data block, outputs are schema-constrained, and claims must cite sentences of that comment. Not tested with planted attacks.

### 4.2 Planned and not built

| Step | Why |
|---|---|
| Verifier in the pipeline | Unsupported claims are under 1% (RESULTS.md, section 3.5), so screening every claim would cost more than it removes. Opus checked a sample for measurement |
| Coverage agent | The readers already find about 90% of what the agency answered, and the budget went to grouping and very large dockets |
| Report check by a model | Built, then dropped: most of its removals were wrong (EXPERIMENTS.md, entry 27) |
| Form-letter delta reading | Near-duplicates are grouped when sampling and one copy is read; reading only each member's new sentences was not needed for the dockets run |
| Provisions | Most claims are tied to no provision (3,189 of 3,434 in the largest development docket), so grouping and reports do not use them |
| LangGraph and the event stream | `run_docket.py` runs the steps in order with caching, batch resume and budget checks, which covered every run so far. The demo can read the results files |
| Disagreement flags, injection test, group-balance chart | Cut for time, in the order the plan allowed |
| Embeddings for sampling and piles | Built and tested (entries 36, 38, 39). Off by default: piles by embedding were worse than topics, and stratified sampling helped only the largest counts |

## 5. Running, failures and cost control

- **Batch or live.** `--mode batch` (default) sends calls through the Batch API at half price; `live` answers at once. The step code is the same.
- **Resume.** A batch's ID is stored before it is polled; a rerun collects a batch submitted earlier instead of submitting it again. This was tested for real when a network outage interrupted the ICE reading.
- **Retries.** A failed call is retried once with up to 21,000 output tokens. A call already cut off at that limit is not repeated unchanged: grouping and writing split their input instead. Calls that still fail are listed at the end with a warning that the result is incomplete, and incomplete arguments are not reused.
- **Budget guard.** Every call or batch checks its bucket in `pca/budgets.py` first and stops before passing it. It stopped the ICE run before a $11.87 step it could not afford.
- **Determinism.** Same docket and settings give the same requests, so a rerun or a second report on the same docket comes from the cache.

| Work | API |
|---|---|
| Evaluation, featured dockets, the ICE run | Batch |
| Prompt development on a few comments | Live |
| Live demo runs (not built) | Live |

## 6. Evaluation

### 6.1 Data

Lists are in `configs/dockets/`, drawn with seed 20261202.

- **Development:** `dev_small.txt`, five small dockets and 75 comments, for all prompt and design work. `scale_small.txt` adds two dockets of 140 comments each.
- **Evaluation:** `eval_mixed.txt`, 17 dockets, 959 comments and 1,235 scored reference points, in three size groups (8 small, 6 medium, 3 large). Random inside each group, at most two dockets per agency per group, never by hand or by cost. Development dockets excluded.
- **Featured:** FWS-R1-ES-2007-0024 (hawk delisting), APHIS-2020-0101, AMS-NOP-19-0106, EPA-HQ-OAR-2022-0430, and ICEB-2025-0001 (21,947 comments, sampled).
- Dockets with more than two final rules are left out: a comment cannot be tied to one rule's response section.

### 6.2 The reference

For each docket, a model marks the sentences of the final rule where the agency summarizes a comment, one item per point raised, with who raised it and how the agency answered. Only points from the public, or with no stated source, are scored. Haiku is used: on the development set it returned 88 passages with one misplaced sentence. Items are stored as sentence IDs, so the reference text is the agency's own wording.

### 6.3 What is measured

| Measure | Definition | Status |
|---|---|---|
| Recall of the agency's points (headline) | Share of the agency's points matched by at least one claim | Measured on 17 dockets |
| Faithfulness | Share of claims that misreport the commenter, on a sample checked by Opus | Measured on 602 claims |
| Grouping | Pairs of claims matched to the same agency point that share a point or argument, and pairs matched to different points kept apart | Measured on development, scale and ICE slice dockets |
| Report coverage | Chosen arguments and points that a kept statement cites | Counted for every report |
| Statements removed | By each code check | Counted for every report |
| Sampling error | Stance shares, coverage and count error of samples against a full read | Measured on ICEB-2025-0001 |
| Cost | Dollars per call, step and docket | Cost ledger |
| Injection success, review load, group balance | | Not measured |

**Matching:** each source of claims is judged on its own. For each reference point and source, the six most similar claims by word overlap go to the judge (Sonnet, batch), which marks which make the same point. Adding a configuration cannot change another's score. Two earlier designs, one shared shortlist and one pooled list per point, failed on the development set.

### 6.4 Hand labels

15 pairs for the judge and 20 claims for the verifier, labelled with the models' answers hidden (`scripts/hand_labels.py`). The judge agreed on 14 of 15; Opus matched 17 of 20 claims, other verifiers 12 or 13. Results in RESULTS.md, section 3.6.

### 6.5 Limits to state in the README

The full list is in RESULTS.md, section 10. The main ones: 17 dockets and no significance tests; recall measures coverage, faithfulness was checked on a sample; the judge and verifier are Claude models scoring Claude output; grouping is scored against how the agency grouped its answers; one sampled docket.

## 7. Demo

The main remaining deliverable.

- **Content:** the five reports, each with its arguments file and, for finished rules, the agency file. They load from `data/runs/`; nothing is called while a visitor reads.
- **Live runs:** $0.61 is left in the live bucket, enough for one or two runs on a small docket. Without them the demo is a viewer of finished reports.
- **Hosting:** a Hugging Face Space. A free CPU Space is enough unless the Space itself samples a very large docket with embeddings.
- **Guardrails, if live runs are offered:** an access code, one run at a time, a per-run cost cap, and results cached by docket.

## 8. Status by week

| Week | Planned | Status |
|---|---|---|
| 1 | Data and account checks, schemas, text, loaders, reference code | Done |
| 2 | Readers, merge, baseline, judge, hand labels, cost pilot | Done, with the evaluation on 17 dockets |
| 3 | Form letters, clustering, verifier, writer, report check | Clustering, writer and checks done; verifier built for measurement; form letters only for sampling |
| 4 | LangGraph, failure handling, coverage agent, disagreement flags, live mode | Failure handling done in `run_docket.py`; the rest dropped (section 4.2) |
| 5 | Evaluation of later stages, injection test, app | Sampling and the ICE run done instead; app not started |
| 6 | Deploy, README, buffer | To do |

## 9. Budget ($65 total)

The ledger records every call under a bucket; limits are in `pca/budgets.py`.

| Bucket | Recorded | Left | Covered |
|---|---|---|---|
| Development | $16.17 | $0 | Prompt and design work, clustering and report trials |
| Evaluation | $19.74 | $0.76 | Reader stage on 17 dockets, judge, reference, Opus faithfulness check |
| Featured | $31.74 | $0.20 | The four featured dockets, the ICE slice tests and the full ICE run |
| Live | $1.99 | $0.61 | The full read of ICE short comments for the sampling check |

The ledger counts about 14% more than the console bills: with $50.21 recorded, the console showed $21 of $65 left. The limits were raised to match, so they add up to more than $65.

**Measured rates (batch):** reading about $0.85 per 100 comments with both readers; the judge about $0.0013 per call; grouping about $0.60 per 1,000 claims with Sonnet assigning, far less with Haiku (Haiku is priced at a twentieth of Sonnet); a report $0.03 to $0.40.

**Rules:** `--dry-run` prints the projected cost before anything runs; every bucket has a hard limit; prompts are developed on a few comments first. Projections have run low when the settings or the claim count differ from what was assumed (EXPERIMENTS.md, entry 40).

## 10. Future work

The fuller design was set aside to keep this a project, not a paper. It is kept in `PROPOSAL_full_scope.md` and `IMPLEMENTATION_PLAN_full_scope.md`.

| Extension | What it adds |
|---|---|
| 74-docket test set with paired bootstrap statistics | Differences that can be called significant |
| Haiku-twice and fixed re-read controls | Whether the second reader helps as a different model, and whether a coverage agent would beat a second pass |
| Readers at default effort | Whether low effort holds the readers back, as it did the single call |
| Embedding shortlist for the judge, and a miss-rate check of the word-overlap one | Removes a known blind spot in scoring |
| The verifier in the pipeline, screening with a cheap model and confirming with Opus | Fewer misreported claims in reports |
| More sampled dockets, including an open rule (ICEB-2026-0100, 9,244 comments) | Whether sampling holds beyond one docket |
| A non-Claude second reader | Measures the same-family blind spot |
| 100 hand labels, and people rating report statements | A proper check of the judge and of the reports themselves |

## 11. Open questions

1. Whether the demo offers live runs, given $0.61 in the live bucket.
2. DOCKET's license. There is no dataset card, so ask the authors before publishing anything derived from their labels.
3. Whether to recover the 883 ICE claims lost to a listing that was cut off (about $3, mostly for joining across topics again).
