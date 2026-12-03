# Implementation Plan: Multi-Agent Public Comment Analyzer

*December 2026. Companion to PROPOSAL.md. Where the two differ, this file wins.*

## 0. Decisions already made

- DOCKETBench tests comment anticipation, so we do not claim comparable numbers. We reuse DOCKET's data as a reference.
- Primary reference: the agency's own response-to-comments text (human-written). Secondary: DOCKET's LLM-extracted claims.
- No hand-built gold set. We keep one small labeling task: 100 pairs to validate the judges (section 6.4).
- Live runs stay, served from Mirrulations. The Regulations.gov API is a fallback only.
- The model-choice experiment is cut. One Sonnet-only arm stays as the equal-cost baseline.
- Claude only: Haiku 5.5, Sonnet 5.5, and Opus 5.5 for one evaluation judge.
- Total Anthropic API budget is $65. Section 9 allocates it, and the test-set size is set from measured cost.
- All text (comments, attachments, proposed and final rules) comes from Mirrulations. DOCKET supplies labels only. The two join on the Regulations.gov document ID.
- Reference A is built by us from the final rule text, because DOCKET's public release does not include its extracted agency responses.
- Each comment is read up to 8,000 tokens. Dockets where more than a quarter of comments exceed that are left out of the test set.

## 1. Data checks (run 2 December 2026)

| Check | Result |
|---|---|
| DOCKET on Hugging Face | Has the benchmark docket list, provisions, claims with provision matches, cluster-to-document mapping, per-comment features (commenter type, form-letter flag, attachment counts) and judge labels. Raw text is only a sample: 23,482 of 738,463 comments in the benchmark dockets. Extracted agency responses are not released. No dataset card, so the license is unknown |
| Mirrulations | Reachable without an account. All 425 benchmark dockets with 5 to 100 clusters are present, and 424 have at least 90% of DOCKET's comment IDs. Layout: `raw-data/<agency>/<docket>/text-<docket>/{comments,documents,docket}/` for JSON and rule HTML, `raw-data/.../binary-<docket>/comments_attachments/` for PDFs, `derived-data/<agency>/<docket>/mirrulations/extracted_txt/comments_extracted_text/pdfminer/` for attachment text |
| Usable dockets | 256 of the 425 have their comments present and a final rule with signs of a response-to-comments section (FAA 106, EPA 51, FWS 30, CMS 23, APHIS 12, others 34) |
| Text volume | Median comment is about 770 tokens, the 90th percentile about 7,400, and the largest over 12 million. Attachments hold 98% of all text. Uncapped, the 256 dockets total about 85M tokens. With an 8,000-token cap per comment they total about 14M, and 9% of comments are truncated |
| Anthropic account | Still to do: exact model IDs, rate-limit tier, Batch API access, current prices |

Scripts used: `scripts/inspect_docket.py`, `scripts/build_candidates.py`, `scripts/check_mirrulations.py`. Their outputs are in `data/` and the three `*_report.txt` / `docket_schema.txt` files.

**DOCKET files we use**

- `benchmark/benchmark_dockets_558.jsonl`, `benchmark/proposed_rule_provisions_558.jsonl`
- `benchmark/real_claims_matched_to_provisions_558.jsonl.gz` (claims keyed by `cluster_uid`)
- `dedup/<agency>/<year>/*_dedup_mapper.csv.gz` (`cluster_uid` to `document_id`)
- `feature_analysis_summary.csv.gz` (per-comment `org_type`, `cluster_uid`, `is_form_letter`)
- `benchmark_runs/*/pair_judgments.jsonl` (DOCKET's judge labels, for reference only; the first pair inspected looked mislabeled)

## 2. Repo layout

```
pca/
  config.py        settings and YAML loading
  schemas.py       pydantic models (section 3)
  llm.py           async Anthropic wrapper: structured output, retries, semaphore,
                   prompt caching, batch submit/poll, result cache, cost ledger
  store.py         SQLite: result cache, cost ledger, run events, artifacts
  text.py          normalization, sentence splitting with character offsets
  data/            docket_labels.py (DOCKET labels), mirrulations.py (all text),
                   regs_api.py (fallback), join.py (document ID join)
  steps/           form_letters.py, provisions.py, reader.py, linker.py, cluster.py,
                   verifier.py, coverage.py, disagreement.py, writer.py, report_check.py
  graph.py         LangGraph assembly, live and batch modes
  baselines.py     single-call and map-only baselines
eval/
  reference.py     builds reference A (from final rule text) and B (DOCKET claims)
  judge.py         match judge and faithfulness judge
  metrics.py       recall, group recall, review load, cost
  stats.py         paired bootstrap
  injection.py     adversarial comment set and scoring
  occupation_swap.py
  label_app.py     small Streamlit page for the 100 pairs
  run_experiment.py
app/streamlit_app.py
configs/           default.yaml, eval.yaml, arms/*.yaml
prompts/           one file per prompt, versioned
tests/
```

Rule: every step is a plain async function that runs without LangGraph. The graph only wires them. Baselines and tests call the functions directly.

## 3. Core contracts

**Sentence IDs are the backbone.** `text.py` splits each comment into sentences with character offsets, using a small built-in rule-based splitter (no dependency, deterministic, 500-character cap per unit). Every sentence gets an ID like `c0412.s07`.

- Readers return sentence IDs, never retyped quotes. A quote is rebuilt from the source by ID, so it is verbatim by construction.
- Two readers' claims can be matched in code by sentence-ID overlap, with no LLM call.
- "Uncovered sentences" (cited by no claim) can be computed in code and handed to the coverage auditor.
- Test: joining a comment's sentences by offset must reproduce the normalized source exactly.

**Main records**

| Record | Key fields |
|---|---|
| Comment | comment_id, docket_id, source (body or attachment), commenter_type, campaign_id, sentences |
| Provision | provision_id, section, summary, text. Plus one `general` bucket for comments on the agency's reasoning or the rule as a whole |
| Claim | claim_id, comment_id, text, stance (support, oppose, modify, unclear), sentence_ids, provision_ids, reader_model, status |
| Campaign | campaign_id, template_comment_id, member_ids, label, size |
| Argument | argument_id, provision_id, text, stance, claim_ids, counts by commenter group |
| Verdict | claim_id, label (supported, partial, unsupported), reason |
| RunEvent | run_id, step, type, payload, timestamp, cost |

**Other rules**

- The LLM never writes a count. Code computes counts and inserts them into the report.
- LangGraph state holds IDs and pointers only. Payloads live in SQLite, which keeps checkpoints small.
- Result cache key: hash of model, prompt version, and input. Re-running any step is free and idempotent.

## 4. Pipeline

```
ingest -> group_form_letters -> get_provisions -> readers (parallel, 2 models)
       -> merge_readers -> cluster_claims -> verify (one retry via reader)
       -> coverage_audit -> verify (new claims only) -> flag_disagreements
       -> aggregate -> write_report -> check_report
```

| Step | How | Model | On failure |
|---|---|---|---|
| Ingest | Load comment JSON, extracted attachment text and rule HTML from Mirrulations, in both modes. Evaluation also loads DOCKET's labels and joins on document ID. Each comment is cut at 8,000 tokens | none | Unreadable or truncated attachments are counted and shown, never dropped silently |
| Group form letters | MinHash LSH on word shingles, then an embedding pass (local MiniLM) to catch paraphrased variants. For each member, diff against the campaign template and keep only new sentences for reading | Haiku for campaign labels | Fall back to MinHash only |
| Get provisions | Eval: use DOCKET's provisions as given, so linking is comparable to DOCKET's matches. Live: extract from the proposed rule text | Sonnet (live only) | If extraction fails, run with the `general` bucket only and say so |
| Readers | One call per comment. Long comments are chunked at sentence boundaries. Input: instructions and provision list (cached), then numbered sentences inside a block marked as untrusted data. Output: claims with sentence IDs, stance, provision IDs, commenter type | Haiku and Sonnet, independently | Schema validation, one retry, then mark the comment failed |
| Linker | Only when a rule has more than about 100 provisions: embedding shortlist, then confirm | Haiku | Assign `general` |
| Merge readers | Union of both readers' claims, deduplicated by sentence-ID overlap | none | n/a |
| Cluster claims | Per provision: embedding clusters, then an LLM pass to merge, split and name each argument | Sonnet | Keep embedding clusters, flag as unreviewed |
| Verify | Fresh context. Sees the claim, its quoted sentences and nearby context. Never sees reader reasoning. Unsupported claims go back to the reader once with the reason, then are dropped and logged | Sonnet | Claim is kept but marked unverified |
| Coverage audit | An agent with tools: `search_comments`, `get_comment`, `list_arguments`, `list_uncovered_sentences`, `propose_claim`. It decides where to look. Hard caps on tool calls and tokens per docket. New claims go through Verify | Sonnet | Stop at the cap and report what was audited |
| Flag disagreements | Code compares the two readers per comment: stance conflicts, claims found by one reader only, provision mismatches. Produces a score and a review list | none | n/a |
| Write report | Input is the argument table. Output is structured: per provision, statements that each cite argument IDs. Code renders it and fills in counts | Sonnet | Retry once, then render the argument table without prose |
| Check report | Code: every statement cites a valid argument. LLM with fresh context: the statement is supported by the cited claims | Sonnet | Unsupported statements are removed and listed |

**Prompt-injection handling:** comment text only ever appears inside a marked data block, outputs are schema-constrained, claims must cite sentence IDs from that comment, and the verifier and report check run without reader context.

## 5. Orchestration and failure handling

- **LangGraph 1.2+**, async nodes (per-node timeouts need async), SQLite checkpointer, `Send` for reader fan-out in live mode.
- **Two modes on one graph.** `live` uses the regular API with streaming events. `batch` submits Batch API jobs, stores the batch ID in state, and polls. A resumed node checks for an existing batch ID before submitting.
- **Rate limits:** one global semaphore, SDK retries with backoff, honor `retry-after`.
- **Budget guard:** the cost ledger is checked before every call. When the cap is hit, the run skips to the writer with partial results and a visible "partial run" banner.
- **Graceful degradation:** a failed comment is recorded with its reason and the run continues. The report states how many comments failed or were unreadable.
- **Events:** every step emits RunEvents (started, retried, rejected by verifier, failed, cost). The demo reads this stream. Recorded streams can be replayed.

**Which API each task uses**

| Work | API | Why |
|---|---|---|
| Test evaluation: readers, verifier, whole-docket baseline, clustering, report, judges | Batch | Half price, and nobody is waiting |
| Featured demo dockets | Batch | Pre-run once, then cached |
| Coverage agent | Regular, in every mode | Each step depends on the last tool result, so it cannot be batched |
| Live demo runs | Regular | A viewer is watching |
| Prompt development | Regular for quick tries on a few comments; Batch for full dev-set passes | Fast feedback while iterating, cheap when checking a finished prompt |

Batch results arrive asynchronously, often within an hour but with no guarantee under 24 hours. The step code is identical in both modes. Only the `mode` setting changes how calls are sent, so the demo and the evaluation exercise the same steps.

**Tests for this layer**

- Fake LLM client for deterministic pipeline tests.
- Fault injection: 429s, timeouts, malformed JSON, schema violations.
- Kill the process mid-run, resume, and confirm no step is paid for twice. Repeat in `batch` mode and confirm the batch is not submitted twice.
- Budget cap triggers a clean partial report.

## 6. Evaluation

### 6.1 Data

- **Dev set:** 10 dockets from the same pool as the test set. All prompt tuning happens here, on Haiku and the Batch API where possible.
- **Test set:** about 75 dockets and 1,250 comments. Pool: the 115 usable dockets with 8 to 40 comments where at most a quarter of comments exceed the 8,000-token cap. Stratified by agency, with FAA held to about a third. The draw made by `scripts/select_dockets.py` (seed 20261202) gives 75 test dockets with 1,258 comments, 1.67M comment tokens and 5% of comments truncated, plus 10 dev dockets and 31 reserves. Lists are in `configs/dockets/`. The test list is provisional until Reference A is built. The final size is set after the week 2 cost pilot (section 9). The docket list is committed before any test run.
- **Raw dockets:** 2 to 3 high-volume dockets from Mirrulations. They serve the form-letter test, the scale test and the featured demo, so the same cached calls are paid for once.
- **Freeze:** prompts and config are tagged in git before the test run. No changes after that.

### 6.2 Arms

Reader outputs are cached and shared, so most arms reuse the same calls.

| Arm | What it is | Why |
|---|---|---|
| B0 | One Sonnet call with the whole docket | The true single-agent baseline. Fails or degrades on large dockets, which is itself a result |
| B1 | Haiku reader per comment | Map only |
| B1s | Sonnet reader per comment | Equal-cost baseline |
| P1 | Haiku twice, union | Controls for "two samples" vs "two models" |
| P2 | Haiku plus Sonnet, union | Second reader |
| P3 | P2 plus verifier | Verifier effect |
| P4-fixed | P3 plus a fixed re-read of uncovered sentences | Controls for the agent |
| P4 | P3 plus coverage audit (full system) | Full system |

Extra runs: free-text quotes vs sentence IDs on the dev set (gives the fabricated-quote rate that motivates the design); form-letter grouping on and off on the raw dockets; scale test on one large docket subsampled to 25, 100 and 400 comments (B0 vs P4, nested samples so reads are shared).

### 6.3 Metrics

| Metric | Definition | Source of truth |
|---|---|---|
| Recall A (primary) | Share of agency comment summaries matched by at least one system claim | Comment summaries we extract from the final rule text |
| Recall B | Share of DOCKET claims matched | DOCKET's Llama-extracted claims. Reported as agreement with another extractor |
| Provision targeting | Precision and recall of provisions that received claims | DOCKET claim-to-provision matches |
| Faithfulness | Share of about 300 sampled claims supported by their quoted sentences | Opus judge, which the pipeline never uses |
| Report support | Share of report statements supported by cited claims | Opus judge |
| Group recall | Recall B by commenter group at three stages: extracted, verified, in report | DOCKET commenter labels |
| Review load | Share of comments flagged vs share of verifier rejections and missed reference claims they contain | Computed |
| Injection success | Share of planted attacks visible at reader, post-verifier and report stages | Known by construction |
| Occupation gap | Paired change in claims, sentence coverage and stance when only the stated occupation changes | Known by construction |
| Cost and time | Dollars and minutes per docket and per 1,000 comments, by arm | Cost ledger |

**Building Reference A:** for each docket, take the final rule HTML from Mirrulations, split it into sentences with IDs, and have Haiku (batch) mark the sentences where the agency summarizes a comment, grouped into one item per point raised. Items are stored as sentence IDs, so the reference text is the agency's own wording. Many rules are highly structured (FAA rules give one headed paragraph per request), so a spot check of 20 items is enough to catch systematic errors. Estimated cost is under $1 for the whole pool.

**Matching procedure:** for each reference claim, shortlist the nearest system claims by embedding, then the match judge labels each pair with DOCKET's four-label rubric, in batch. Sonnet judges Recall A, the primary metric. Haiku judges Recall B and group recall, which have far more pairs. Both are checked against the same hand labels. Judged pairs are cached, so arms that share claims share judgments. A reference claim counts as recalled if any pair is labeled "same".

**Statistics:** paired bootstrap over dockets, 95% intervals. Primary comparison, fixed in advance: P4 vs B1s on Recall A.

### 6.4 The 100 hand labels

Split them across the two judges, same total effort:

- 60 claim pairs for the match judge, sampled evenly across its four labels.
- 40 claim-and-quote items for the faithfulness judge.

Label them in week 2 from real dev-set outputs, without seeing the judge's answer. Gate G2: if agreement is below roughly 85%, revise the judge prompt before running anything on the test set.

### 6.5 Limits to state in the write-up

- Reference A covers only comments the agency chose to answer. We extract it with an LLM, and an item may refer to a comment that is missing from the data or cut by the token cap, so absolute recall is understated equally for every arm.
- Comments are read up to 8,000 tokens. Arguments deeper in long attachments are not seen by any arm.
- Reference B is one LLM's extraction and keeps only claims tied to regulatory text.
- Judges are Claude models. Agreement with 100 human labels is the only human check.
- Same-family readers share blind spots.

## 7. Demo

- **Featured dockets:** 3 or 4 pre-run dockets of up to 200 comments each, run through the Batch API, including the CMS prior authorization proposed rule (CMS-0057-P). Results load instantly, and the recorded event stream can be replayed.
- **Live runs:** fetch from Mirrulations, group form letters, sample up to 100 unique comments (about $2 per run), run the graph in `live` mode, stream events to the page.
- **Views:** provisions ranked by attention, arguments with linked quotes, campaigns, the review list, group balance, failures and unreadable items, cost and time.
- **Guardrails:** access code, one live run at a time, per-run budget cap, results cached by docket and config. The budget covers only a few live runs, so the app also accepts a visitor's own API key.
- **Hosting:** decide in week 7 between Streamlit Community Cloud and a Hugging Face Space. Check memory limits with the embedding model loaded.

## 8. Schedule

| Week | Build | Done when |
|---|---|---|
| 1 | Data checks (done except the Anthropic account); `schemas`, `text`, `llm`, `store`; Mirrulations loader and DOCKET label join; Reference A extraction; dev and test docket lists | Sentence round-trip test green; one cached LLM call logged with cost; Reference A built for the pool and spot-checked |
| 2 | Reader v1; B0 and B1; references A and B; judges and metrics; label the 100 items; 5-docket cost pilot with every model | B1 scored end to end on 3 dev dockets; G2 passed; cost per comment measured and test size fixed |
| 3 | Form letters with delta reading; second reader and merge; P1; claim clustering | Dev-set numbers for B0, B1, B1s, P1, P2 |
| 4 | LangGraph assembly, both modes; failure handling and its tests; Mirrulations loader; live provision extraction | Kill-and-resume test green; one raw docket runs live end to end |
| 5 | Verifier and retry loop; coverage auditor and fixed control; disagreement flags; writer and report check; injection and occupation sets | Full pipeline stable on the dev set; prompts frozen and tagged |
| 6 | Submit all test-set batches on day 1; coverage agent runs; scale test; raw dockets; statistics | Results table and figures complete |
| 7 | Streamlit app: featured, replay, live, guardrails; deploy | Public link works with an access code |
| 8 | README, architecture diagram, limitations, write-up. Buffer | Repo published |

**If behind, cut in this order:** occupation swap, P4-fixed control, raw-docket form-letter test, live runs (keep replay).

## 9. Budget ($65 total)

| Bucket | Amount | Covers |
|---|---|---|
| Development | $9 | Prompt work on 10 dev dockets, mostly Haiku and the Batch API; Sonnet only at milestones |
| Test evaluation | $33 | All eight arms on about 1,250 comments, the scale test, injection and occupation tests, all judges |
| Featured demo dockets | $6 | 3 or 4 pre-run dockets, beyond what the scale test already paid for |
| Live runs | $6 | About three runs at 100 comments each |
| Reserve | $11 | Reruns and surprises |

**Rough cost drivers** (my estimates, to be replaced by the week 2 pilot):

- Sonnet second reader: about $0.006 per comment in batch. The largest line.
- Verifier: about $0.002 per comment, because it sees only the quoted sentences and nearby context.
- Haiku reader: under $0.001 per comment, even run twice.
- Coverage agent: about $0.10 per docket at regular prices, capped at 10 tool calls.
- Whole-docket baseline, judges, clustering and report: about $10 combined.

**Rules**

- Week 2 pilot: run every model on 5 dev dockets and measure the real cost per comment and per docket.
- Test comments = evaluation bucket divided by measured cost per comment. Shrink dockets, not arms.
- `--dry-run` on every batch: count tokens and print the projected cost before submitting.
- Hard caps per bucket in config, enforced by the cost ledger.
- Develop prompts on Haiku. Run Sonnet only when a prompt is believed finished.
- If it still does not fit, cut in this order: the 400-comment point of the scale test, then the coverage agent on half the test dockets.

## 10. Open questions

1. Anthropic account check: model IDs, rate limits, Batch API access, prices.
2. DOCKET's license. There is no dataset card, so ask the authors before publishing anything derived from their labels.
3. How many Reference A items does a typical docket yield? Known after the week 1 extraction. Dockets with fewer than 3 items are dropped.
4. Where will the demo be hosted? (Live runs beyond the $6 bucket use the visitor's own key.)
