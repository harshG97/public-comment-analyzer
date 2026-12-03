# Implementation Plan: Multi-Agent Public Comment Analyzer

*Updated 2 December 2026. Companion to PROPOSAL.md. Where the two differ, this file wins. Measurements so far are in RESULTS.md. The larger research design is in IMPLEMENTATION_PLAN_full_scope.md and summarized in section 10.*

## 0. Scope and decisions

- **This is a project and demo, not a paper.** The demo is the main deliverable. The evaluation is small: 17 dockets across three size groups, four nested configurations, plain counts.
- **Status:** the reader stage (loading, two readers, merge, single-call baseline, judge) is built and evaluated. Form letters, clustering, the verifier, the coverage agent, the writer and the graph are not built yet.
- DOCKETBench tests comment anticipation, so we do not claim comparable numbers.
- The only reference is the agency's own response-to-comments text, which we extract from the final rule.
- All text (comments, attachments, proposed and final rules) comes from Mirrulations. DOCKET supplies labels only. The two join on the Regulations.gov document ID.
- Each comment is loaded up to 160,000 characters (set as 40,000 tokens at an assumed 4 characters per token) and read in parts of 32,000 characters. For a comment longer than 32,000 characters, the commenter's own documents are loaded before labelled exhibits.
- The single-call baseline gets the same text as the readers and runs at default effort. Both choices were needed to make the comparison fair (RESULTS.md, section 8).
- Live runs are served from Mirrulations. The Regulations.gov API is a fallback only.
- Claude only: Haiku 5.5 and Sonnet 5.5. No Opus judge. Opus was tried once as a single-call baseline and dropped.
- 30 hand labels as a sanity check on the judge and the verifier.
- Total Anthropic API budget is $65. $29.05 was spent by 2 December, $19.74 of it on the evaluation. The remaining $35.95 was re-split that day (section 9); the limits live in `pca/budgets.py`.
- Opus 5.5 is used for one thing: checking a sample of claims for faithfulness, because it is the verifier that agrees best with hand labels.

## 1. Data checks (run 2 December 2026)

| Check | Result |
|---|---|
| DOCKET on Hugging Face | Has the benchmark docket list, provisions, claims with provision matches, cluster-to-document mapping, per-comment features (commenter type, form-letter flag, attachment counts) and judge labels. Raw text is only a sample: 23,482 of 738,463 comments in the benchmark dockets. Extracted agency responses are not released. No dataset card, so the license is unknown |
| Mirrulations | Reachable without an account. All 425 benchmark dockets with 5 to 100 clusters are present, and 424 have at least 90% of DOCKET's comment IDs. Layout: `raw-data/<agency>/<docket>/text-<docket>/{comments,documents,docket}/` for JSON and rule HTML, `raw-data/.../binary-<docket>/comments_attachments/` for PDFs, `derived-data/<agency>/<docket>/mirrulations/extracted_txt/comments_extracted_text/pdfminer/` for attachment text |
| Usable dockets | 256 of the 425 have their comments present and a final rule with signs of a response-to-comments section (FAA 106, EPA 51, FWS 30, CMS 23, APHIS 12, others 34) |
| Text volume | Median comment is about 770 tokens, the 90th percentile about 7,400, and the largest over 12 million. Attachments hold 98% of all text. Uncapped, the 256 dockets total about 85M tokens. With an 8,000-token cap per comment they total about 14M, and 9% of comments are truncated |
| Anthropic account | Model IDs and prices confirmed from Anthropic's model pages: `claude-haiku-5-5`, `claude-sonnet-5-5`. Thinking is on by default and billed as output; `temperature` is rejected on Sonnet 5.5; minimum cacheable prompt is 512 tokens. `scripts/check_anthropic.py` passed on 2 December 2026: all three models are available; real comments average 3.05 characters per token; a reader call on a typical comment costs $0.00028 on Haiku and $0.0054 on Sonnet in batch; no thinking tokens were spent in any setting; rate limits are 4,000 requests, 2M input tokens and 400K output tokens per minute; a two-request batch finished in about two minutes |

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
  schemas.py       pydantic models (section 3)                      [built]
  text.py          cleaning and sentence splitting with offsets      [built]
  llm.py           Anthropic wrapper: structured output, effort and thinking settings, retries,
                   concurrency limit, prompt caching, budget guard, batch submit/poll/resume  [built]
  store.py         SQLite: result cache, cost ledger, batch records                          [built]
  prompts.py       loads prompts/<name>.md                                                   [built]
  data/            mirrulations.py (reading order for long comments), docket_labels.py, assemble.py [built]; regs_api.py (fallback)
  baselines.py     single-call baseline, capped and same-text versions                       [built]
  steps/           reader.py, merge.py, verifier.py, cluster.py, writer.py, report_check.py [built];
                   form_letters.py, provisions.py, linker.py, coverage.py, disagreement.py
  budgets.py       spending limit per bucket, read by every script                           [built]
  graph.py         LangGraph assembly, live and batch modes
  evaluation/      (inside the pca package)
    reference.py   builds Reference A from final rule text                                   [built]
    judge.py       shortlist, match judge (one call per source) and recall                   [built]
    sizes.py       docket size groups                                                        [built]
    metrics.py     recall, rejection rates, review load, cost
    injection.py   adversarial comment set and scoring
    label_app.py   small Streamlit page for the 30 hand labels
    run_eval.py
app/streamlit_app.py
configs/           default.yaml, eval.yaml, dockets/ [built]
prompts/           one file per prompt, versioned (reference_extractor, reader, reader_provisions, single_call,
                   match_judge, verifier, verifier_gist so far)
scripts/           inspect_docket.py, build_candidates.py, check_mirrulations.py, download_labels.py,
                   select_dockets.py, select_eval_mixed.py, check_anthropic.py, build_reference.py,
                   run_readers.py, run_eval.py, run_verify.py, hand_labels.py, run_cluster.py, run_report.py [all built]
tests/             82 tests passing, using fake clients for every model call
```

Rule: every step is a plain async function that runs without LangGraph. The graph only wires them. The baseline and the tests call the functions directly.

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
| Ingest | Load comment JSON, extracted attachment text and rule HTML from Mirrulations, in both modes. Evaluation also loads DOCKET's labels and joins on document ID. Each comment is cut at 160,000 characters. When a comment is longer than 32,000 characters, attachments are ordered by title: the commenter's own documents ("comments", "letter") first, labelled exhibits and appendices last | none | Unreadable or truncated attachments are counted and shown, never dropped silently |
| Group form letters | MinHash LSH on word shingles, then an embedding pass (local MiniLM) to catch paraphrased variants. For each member, diff against the campaign template and keep only new sentences for reading | Haiku for campaign labels | Fall back to MinHash only |
| Get provisions | Eval: use DOCKET's provisions as given, so linking is comparable to DOCKET's matches. Live: extract from the proposed rule text | Sonnet (live only) | If extraction fails, run with the `general` bucket only and say so |
| Readers | One call per comment. A comment longer than 32,000 characters is split at sentence boundaries into parts, one call per part. Sentence numbers run through the whole comment, and a part may only cite the sentences it was shown. Input: instructions and provision list (cached), then numbered sentences inside a block marked as untrusted data. Output: claims with sentence IDs, stance, provision IDs, commenter type. Both readers use the same prompt | Haiku and Sonnet, independently, at low effort | Schema validation, one retry, then mark the comment failed. A long comment keeps the claims from the parts that succeeded and is listed as partial |
| Linker | Only when a rule has more than about 100 provisions: embedding shortlist, then confirm | Haiku | Assign `general` |
| Merge readers | Every Sonnet claim, plus each Haiku claim that cites a different set of sentences. Only exact-evidence duplicates are removed; near-duplicates are left for clustering. Claims whose sentences mostly overlap are linked, which gives the shared, Sonnet-only and Haiku-only counts and the stance conflicts | none | n/a |
| Cluster claims | Five rounds, each either "list what is here" or "which one does this belong to". Dockets over 300 claims: list topics, assign every claim to a topic. Then per pile: list the specific points, assign every claim to a point, group the points into arguments by position. Code guarantees every claim is in one point and every point in one argument; an argument's stance is its claims' majority. No embeddings, and provisions are not used (most claims are tied to none). Built as `pca/steps/cluster.py` and `scripts/run_cluster.py`. On the dev set: no claim unplaced, 89% of claim pairs matched to the same agency point share an argument, 96% of pairs matched to different points do not (EXPERIMENTS.md, entries 15 to 17) | Sonnet lists, assigns claims to points and groups; Haiku assigns claims to topics | A failed listing leaves the pile's claims ungrouped and marked; a failed grouping leaves each point as its own argument |
| Verify | Fresh context. Sees the rule's title, the claims from one comment (up to 20 per call), their cited sentences and one neighbour on each side. Never sees reader reasoning or the provisions. Four labels: supported, citation, overstated, unsupported, plus its own reading of the stance. Unsupported claims are dropped and logged; overstated ones are kept and marked. No repair loop: unsupported claims are under 1% (RESULTS.md, section 5). Built as `pca/steps/verifier.py` and `scripts/run_verify.py` | Planned: a cheap model screens every claim and Opus checks the ones it flags. Opus matched hand labels on 17 of 20 claims, Sonnet and Haiku on 12 or 13 | Claim is kept but marked unverified |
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
| Evaluation runs: readers, verifier, whole-docket baseline, clustering, report, judge | Batch | Half price, and nobody is waiting |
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

Small by design. The aim is to show sound measurement, not to support published claims.

### 6.1 Data

Lists are in `configs/dockets/`, drawn by `scripts/select_dockets.py` with seed 20261202.

- **Dev:** `dev_small.txt`, 5 small dockets and 75 comments. All prompt tuning happens here, on Haiku and the Batch API where possible. `scale_small.txt` adds 2 dockets of 140 comments each, used once as a scale test.
- **Evaluation:** `eval_mixed.txt`, 17 dockets, 959 comments and 1,235 scored reference points, drawn by `scripts/select_eval_mixed.py` with the same seed. Three size groups by number of comments: 8 small (8 to 40), 6 medium (41 to 99), 3 large (100 or more, up to 252). The draw is random inside each group with at most two dockets per agency per group, never by hand and never by cost. Development dockets are excluded. `eval_mixed.csv` holds the per-docket cost estimates.
- `eval_small.txt` (20 small dockets) was the first evaluation list. It was replaced because small dockets are where one call and the readers tie; eight of its dockets form the small group above.
- Dockets with more than two final rules are left out. Those are long-running dockets where a comment cannot be tied to one rule's response section.
- **Featured:** 5 or 6 demo dockets, chosen in week 5, including one high-volume docket.
- The pool has only 10 dockets with 100 or more comments, so the large group cannot grow much.

### 6.2 Building Reference A

For each docket, take the final rule HTML from Mirrulations, split it into sentences with IDs, and have a model mark the sentences where the agency summarizes a comment, grouped into one item per point raised. Long rules are read in overlapping chunks of about 15,000 tokens. Each item also records who raised the point, whether it came from the public, peer reviewers or another government body, and how the agency answered. Only public items are scored. Run with `scripts/build_reference.py`: Haiku costs about $0.15 for all 25 dockets and Sonnet about $2, so start with Haiku and switch only if the spot check shows errors. On the dev set (2 December 2026) Haiku returned 88 passages and 149 points for $0.025, with one misplaced sentence in 88 passages, so Haiku is used. Items are stored as sentence IDs, so the reference text is the agency's own wording. Many rules are highly structured (FAA rules give one headed paragraph per request). Spot-check 20 items by eye.

### 6.3 Configurations

Reader outputs are cached and shared, so the last three cost little beyond the first.

| Configuration | What it is | Shows | Status |
|---|---|---|---|
| Single call | One Sonnet call at default effort, given the same text as the readers (`single sonnet full`) | The single-agent baseline | Run |
| Readers | Haiku and Sonnet read each comment; claims are merged | What reading comment by comment adds | Run |
| Readers + verifier | Unsupported claims are rejected or repaired | What the verifier removes | To build |
| Full pipeline | Plus the coverage agent | What the agent finds that the readers missed | To build |

`scripts/run_eval.py` runs the single call, each reader alone and both readers merged. Its `--all` flag adds comparisons that were settled on the dev set and are off by default: the single call with every comment cut to 32,000 characters (at default effort, at low effort, and with Opus), and a second Sonnet reader that goes provision by provision (`prompts/reader_provisions.md`).

A single call on a prompt above 500,000 characters gets a larger output limit (120,000 tokens), so its list of claims is not cut off. That needs batch mode.

### 6.4 What is reported

| Measure | Definition | Source of truth |
|---|---|---|
| Recall A (headline) | Share of agency comment summaries matched by at least one system claim | Reference A |
| Verifier rejection rate | Share of reader claims rejected, and share repaired on retry | Pipeline log |
| Report support | Share of report statements that passed the report check | Pipeline log |
| Injection success | Share of 20 planted attacks visible at reader, post-verifier and report stages | Known by construction |
| Review load | Share of comments flagged by reader disagreement | Computed |
| Cost and time | Dollars and minutes per docket and per 1,000 comments, by configuration | Cost ledger |
| Group balance | Chart of extracted claims by commenter group against the mix of comments | DOCKET commenter labels. Descriptive only |

**Matching procedure:** each source of claims (the single call, the Haiku reader, the Sonnet reader) is judged on its own. For each reference point and source, the 6 most similar claims by TF-IDF word overlap (in code, no dependency) go to the match judge (Sonnet, batch), which marks which of them make the same point and which are only related. A reference point counts as recalled if a configuration holds any claim marked "same". A merged configuration is scored from its sources' judgments. Because each source has its own calls, adding a configuration cannot change another's score, and unchanged sources cost nothing on a rerun.

Two earlier designs failed on the dev set. One shortlist over all claims let near-identical claims from different configurations crowd each other out. One pooled list per reference point made the judge stricter as the list grew, so scores fell each time a configuration was added.

The word-overlap shortlist can miss a match that shares no vocabulary, which would understate recall equally for every configuration. An embedding shortlist was planned and has not replaced it yet; the miss rate has not been measured.

**Results are counts over 17 dockets**, reported per size group both pooled over reference points and as the mean of each docket's own recall, with per-docket values in a table. No significance tests.

### 6.4a Results so far (reader stage)

| Size group | Dockets | Reference points | Single call | Haiku reader | Sonnet reader | Both readers |
|---|---|---|---|---|---|---|
| Small (8 to 40 comments) | 8 | 221 | 78.7% | 73.8% | 82.4% | 85.5% |
| Medium (41 to 99) | 6 | 306 | 79.7% | 83.3% | 88.9% | 91.8% |
| Large (100 or more) | 3 | 708 | 60.5% | 78.5% | 87.0% | 90.0% |
| All | 17 | 1,235 | 68.5% | 78.9% | 86.6% | 89.6% |

The second reader adds about 3 points at every size for about 5% extra cost. Full tables, the dev-set findings and what each one decided are in RESULTS.md.

### 6.5 The 30 hand labels

- 15 pairs of a reference point and a claim for the match judge, spread across "same", "related" and neither.
- 20 claim-and-quote items for the verifier, loaded toward claims a model had flagged.

Done on 2 December with `scripts/hand_labels.py`, which writes the sheets with the models' answers hidden and scores them afterwards. The judge agreed on same against not-same on 14 of 15 pairs, so its prompt was left alone. The verifier results chose the verifier model (RESULTS.md, section 6).

### 6.6 Limits to state in the README

- Seventeen dockets support "on 17 dockets the pipeline recovered X% against Y%". They do not support calling the difference significant. Only three are large.
- Recall measures coverage, not correctness. The readers write about four times as many claims as the single call.
- The single call ran at default effort and the readers at low effort. Readers at default effort have not been tried.
- Reference A covers only comments the agency chose to answer. We extract it with an LLM, and an item may refer to a comment that is missing or cut by the cap, so recall is understated equally for every configuration.
- Faithfulness is checked by a Claude verifier that was compared with 20 hand labels, not by an independent judge. Its best version disagreed with the labels on 3 of 20.
- The judge is a Claude model grading Claude output, and the two readers share blind spots.
- Comments are read up to 160,000 characters. Arguments deeper in very long attachments are not seen.

## 7. Demo

The main deliverable, and where most of the budget goes.

- **Featured dockets:** four pre-run dockets of up to 200 comments each, run through the Batch API. Candidates: the CMS prior authorization proposed rule (CMS-0057-P), one FAA airworthiness directive, one FWS species listing, one high-volume docket with form-letter campaigns. Results load instantly, and the recorded event stream can be replayed.
- **Live runs:** fetch from Mirrulations, group form letters, sample up to 100 unique comments (about $3 per run, of which clustering is about $1), run the graph in `live` mode, stream events to the page. The budget covers about four.
- **Views:** provisions ranked by attention, arguments with quotes highlighted in the original comment, campaigns, the review list, group balance, failures and unreadable items, cost and time.
- **Evaluation page:** the results table and the injection test, with the limits stated.
- **Guardrails:** access code, one live run at a time, per-run budget cap, results cached by docket and config. The app also accepts a visitor's own API key.
- **Hosting:** decide in week 5 between Streamlit Community Cloud and a Hugging Face Space. Check memory limits with the embedding model loaded.

## 8. Schedule (about 6 weeks)

| Week | Build | Done when |
|---|---|---|
| 1 | Done: all data and account checks, `schemas`, `text`, Mirrulations loader, DOCKET label join, docket lists, `llm`, `store`, Reference A code. Remaining: run the Reference A extraction and spot-check it | One cached LLM call logged with cost; Reference A built for 25 dockets and spot-checked |
| 2 | Readers and merge; single-call baseline; match judge and metrics; 30 hand labels; 5-docket cost pilot with both models. Done on 2 December, except the hand labels and `label_app.py`. Also done ahead of schedule: reading long comments in parts, and the reader-stage evaluation on 17 dockets | Recall A computed end to end on the dev set; cost per comment measured |
| 3 | Form letters with delta reading; claim clustering; verifier and retry loop; writer and report check | Full report produced for the dev dockets |
| 4 | LangGraph assembly, both modes; failure handling and its tests; coverage agent; disagreement flags; live mode | Kill-and-resume test green; one docket runs live end to end |
| 5 | Verifier and coverage stages on the 17 evaluation dockets (reader outputs are cached; batches submitted on day 1); injection test; Streamlit app with featured dockets, replay and live runs | Results table complete; demo runs locally |
| 6 | Deploy; README with results, limits and architecture diagram; buffer | Public link works with an access code; repo published |

**If behind, cut in this order:** group-balance chart, live runs (keep replay), the injection test.

## 9. Budget ($65 total)

| Bucket | Amount | Spent by 2 Dec | Covers |
|---|---|---|---|
| Development | $18.30 | $9.31 | Prompt and design work, the verifier and clustering trials. The remaining $9 covers the rest of the build: clustering on a large docket, the writer, form letters, the coverage agent, the injection test |
| Evaluation | $19.74 | $19.74 | Reader stage on 17 dockets, the judge, Reference A, and a faithfulness check on a sample. Planned at $10; it grew when medium and large dockets were added. Closed |
| Featured demo dockets | $10 | $0 | Four pre-run dockets, including one large one, in batch mode |
| Live runs | $12 | $0 | About four runs of 100 comments each, at about $3 a run |
| Reserve | $4.96 | $0 | Reruns and surprises |

Total spent: $29.05 of $65. Every script reads its bucket's limit from `pca/budgets.py` and stops before a call that would pass it.

Verifier costs, measured: Sonnet checked 950 dev claims for $0.45 and Haiku for $0.02 (Batch API, about one call per comment). Opus checked 600 sampled evaluation claims for $1.75. Checking all 16,000 evaluation claims would cost about $7 with Sonnet and $20 or more with Opus.

**Cost drivers** (measured on the 17-docket evaluation run, Batch API, unless marked as an estimate):

- Sonnet reader: $7.68 for 1,042 calls on 959 comments, about $0.008 per comment. Long comments read in parts push this above the $0.0054 measured on short comments.
- Haiku reader: $0.37 for the same calls, about $0.0004 per comment.
- Single call: $5.15 for 17 dockets. From $0.02 on the smallest docket to $1.03 on the largest (622,000 input tokens).
- Match judge: $4.59 for 3,705 calls, about $0.0012 per call. It is the second largest line, because each reference point is judged once per source.
- Reference A: $0.20 for 17 dockets on Haiku.
- Verifier (estimate): about $0.002 per comment, because it sees only the quoted sentences and nearby context.
- Coverage agent (estimate): about $0.10 per docket at regular prices, capped at 10 tool calls.
- A live run of 100 comments (estimate): about $2, at regular prices.

**What the account check settled**

- Thinking: no thinking tokens were spent on the reader task, even with Sonnet at its defaults. Readers and the verifier still run at low effort, with thinking off on Haiku and `between_tools` on Sonnet, so this stays true.
- Tokenizer: comments average 3.05 characters per token, not 4. Token counts elsewhere in this document that assume 4 are about 30% low. The measured per-comment costs above already include this.

**Rules**

- `scripts/select_eval_mixed.py` estimates the cost of a docket list before anything runs. Its estimate for the evaluation set was within a dollar of the actual cost, apart from the judge, which depends on how many reference points the rules hold.
- `--dry-run` on every batch: count tokens and print the projected cost before submitting.
- Hard caps per bucket in config, enforced by the cost ledger.
- Develop prompts on Haiku. Run Sonnet only when a prompt is believed finished.

## 10. Future work: the full evaluation

The design below was planned in full and then set aside to keep this a project, not a paper. Nothing in the code blocks it. The complete write-up is kept in `PROPOSAL_full_scope.md` and `IMPLEMENTATION_PLAN_full_scope.md`.

| Extension | What it adds | Why it was deferred |
|---|---|---|
| 74-docket test set with 20 reserves | Tight error bars. The lists already exist in `configs/dockets/` | About $30 of API cost and a week of runs |
| Paired bootstrap statistics and a comparison fixed in advance | Lets a difference be called significant | Only needed to defend claims in a paper |
| Haiku-twice control | Shows whether the second reader helps as a different model or only as a second sample | A reviewer's question |
| Fixed re-read control | Shows whether the coverage agent beats a simple second pass | A reviewer's question |
| Equal-cost Sonnet-only arm as a formal baseline | Shows the pipeline beats simply paying for the stronger model | The Sonnet reader alone is already reported in RESULTS.md as a by-product |
| Readers at default effort | Shows whether low effort holds the readers back, as it did the single call | Not yet tried; a few dollars on the dev set |
| Embedding shortlist for the judge, and a miss-rate check on the word-overlap one | Removes a known blind spot in the scoring | Embeddings arrive with the clustering step |
| Opus faithfulness judge | An independent check that claims match their quotes | Sonnet grading its own verifier only matters for a published number |
| Recall against DOCKET's extracted claims, and provision targeting | A second reference and a link to DOCKET's metrics | Secondary findings |
| Group recall by pipeline stage, and the occupation-swap test | Tested fairness claims | The demo shows group balance as a chart instead |
| More large dockets, and a docket with thousands of comments | Firms up the size curve. Five large dockets have been run so far (three evaluation, two dev) | Cost, and the pool holds only ten dockets with 100 or more comments |
| Form-letter grouping on and off; free-text quotes vs sentence IDs | Ablations of two design choices | Cost and time |
| 100 hand labels | Proper judge validation | 30 labels are enough for a sanity check |
| A non-Claude second reader | Measures the same-family blind spot | Claude-only budget |
| Full-docket background runs with a completion link | Analysis of dockets with tens of thousands of comments | Scope |
| A short paper | Publication | Depends on all of the above |

## 11. Open questions

1. Does the verifier keep the readers' recall while removing wrong claims? Recall alone favours writing more claims, so this is the next thing to measure.
2. Which dockets to feature in the demo. The size result suggests leading with a large docket, where the pipeline's advantage shows.
3. Where the demo will be hosted.
4. DOCKET's license. There is no dataset card, so ask the authors before publishing anything derived from their labels.
