# Project Proposal: Multi-Agent Public Comment Analyzer for Federal Rules

*Draft v4, 2 December 2026. Scoped as a project and demo. Build details are in IMPLEMENTATION_PLAN.md and the first measurements are in RESULTS.md. The larger research design is kept as future work (section 12) and in PROPOSAL_full_scope.md.*

*What changed in v4: the reader stage is built and evaluated. Long comments are read in full, with the commenter's own letter first. The evaluation set now covers small, medium and large dockets, because the comparison with a single call depends on docket size.*

## 1. Summary

A multi-agent system that reads the public comments submitted on a proposed U.S. federal rule and produces a traceable summary: which provisions of the rule people commented on, what arguments they made, who made them, and which comments were form-letter campaigns. Every claim in the output links to the exact sentences in the original comment.

The project has two parts:

1. **Live demo (the main deliverable).** A Streamlit app where a user picks a docket and watches the agents work, including retries and verifier rejections, then explores the results.
2. **A small, honest evaluation.** On 17 dockets of different sizes, compare one call over the whole docket against the pipeline, using the agency's own response-to-comments text as the human-written reference. Plus a prompt-injection test and cost per docket. Results are reported as plain counts with the sample size stated, not as significance claims.

**First result (reader stage, RESULTS.md).** Given the same text, one Sonnet call and the per-comment readers recover about the same share of what the agency responded to on small dockets (78.7% against 85.5%). On dockets with 100 or more comments the single call falls to 60.5% while the readers stay at 90.0%. So the pipeline earns its cost as dockets grow, not on every docket.

## 2. Motivation

**Agencies must read every comment, and the volume is growing.** Under notice-and-comment rulemaking, agencies have to consider the public comments they receive before finalizing a rule. Large rules can draw tens or hundreds of thousands of comments, many of them form letters from organized campaigns. Comment analysis is often the slowest step in rulemaking.

**Agencies are already using AI for this, with open questions about accuracy.** GSA lists public comment analysis as a deployed generative AI use case. The CDC uses AI to classify commenter stance, the Department of Transportation uses agentic AI to categorize comments, and the IRS is evaluating AI for the same task. Legal scholars and ex-officials have raised concerns about whether AI summaries faithfully represent what the public said. In October 2026, ACUS opened a project on how agencies process comments.

**Faithfulness is the unsolved problem.** A May 2026 study found that different LLMs organize the same comments in materially different ways, more than prompt changes within one model. Fabricated or misattributed quotes are a real risk in a legal record.

**Equal treatment is an open question too.** An April 2026 study held comment text fixed and changed only the commenter's stated occupation. Summaries kept less of the original meaning when the same comment was attributed to a street vendor than to a financial analyst, across all eight models tested.

**Why this is a good multi-agent problem.** The work splits naturally: many comments can be read in parallel with separate contexts, one agent should write the final report, and an independent reviewer with a clean context can check the readers' work. This matches the pattern that current practice says works: parallel readers, a single writer, and a verifier that has not seen the workers' reasoning.

## 3. Prior work and gap

The basic pipeline (fetch comments, detect form letters, classify stance and topic, summarize) already exists in several places:

- **Commercial:** ICF CommentWorks, DocketScope.
- **Government:** GSA's deployed comment analysis, USDA's system built with ASU, North Carolina's open-source Public Comment Analyzer.
- **Open source:** generic-comment-analyzer (stance, concerns, form letters, rule-section view), Regulatory Evidence Mapper (claims linked to evidence, traceable to passages), regulations.gov-comment-browser, RuleRadar (coordinated campaign detection), docketlab.
- **Research:** an LLM pipeline evaluated on FCC, Forest Service and DOL comments (2026); a disagreement-based audit of LLM comment analysis on one USDA docket (2026); a counterfactual fairness study of LLM comment summaries (2026); DOCKET (Nov 2026).

**What DOCKET is and is not.** DOCKET is a dataset of comments, rule provisions, extracted claims, claim-to-provision matches and agency responses. Its benchmark, DOCKETBench, gives a model only the rule's provisions and asks it to predict what commenters will say. It does not evaluate reading or summarizing comments. We therefore reuse the data, not the benchmark scores, and we do not claim numbers comparable to the DOCKET paper.
**What this project adds:**

1. Claim-level output linked to specific provisions, with quotes that are verbatim by construction (readers cite sentence IDs).
2. A clean-context verifier and an agentic coverage auditor, with each stage's effect shown.
3. Two-reader disagreement flags that route comments to human review.
4. A prompt-injection test, since comments are untrusted input.
5. A small evaluation scored against what the agency itself said commenters raised, which no existing tool reports.

## 4. Goals

**What the evaluation answers**

1. Does the pipeline recover more of what the agency responded to than one call over the whole docket, and at what docket size? (Answered for the reader stage: about level on small dockets, 30 points ahead on large ones.)
2. What does each stage (second reader, verifier, coverage agent) add, and what does it cost? (Second reader: about 3 points for 5% more cost. The rest is still to measure.)
3. How often do planted adversarial comments change the output?

**Deliverables**

- Open-source repo with the pipeline, evaluation code and configs.
- Streamlit demo: featured dockets with replay, plus live runs.
- A results table on 17 dockets grouped by size, with cost and time per docket.
- README with results, limitations and an architecture diagram.

**Skills demonstrated:** multi-agent orchestration, context optimization, failure handling (retries, checkpoints, graceful degradation), LLM evaluation design, robustness testing, cost engineering, and a working product demo.

## 5. System design

### Pipeline

```
ingest -> group_form_letters -> get_provisions -> readers (parallel, 2 models)
       -> merge_readers -> cluster_claims -> verify (one retry via reader)
       -> coverage_audit -> verify (new claims only) -> flag_disagreements
       -> aggregate -> write_report -> check_report
```

| Step | What it does | Powered by |
|---|---|---|
| Ingest | Load comments, attachment text and rule text. Split every comment into sentences with stable IDs. Load up to 160,000 characters per comment, with the commenter's own letter placed before exhibits | Code. Text from Mirrulations in both modes; DOCKET labels joined on document ID for evaluation |
| Group form letters | Cluster near-duplicates, then catch paraphrased variants. Read only the sentences a member adds to the campaign template | MinHash, local embeddings, small LLM for labels |
| Get provisions | Evaluation: use DOCKET's provisions. Live: split the proposed rule into provisions. A `general` bucket holds comments on the rule as a whole or on the agency's reasoning | Strong LLM, live runs only |
| Readers | Extract claims with sentence IDs, stance, provision and commenter type. Two models read independently. A comment longer than 32,000 characters is read in parts, one call per part | Small LLM and strong LLM, in parallel |
| Merge readers | Every claim from the strong reader, plus each claim from the small reader that cites a different set of sentences | Code |
| Cluster claims | List the specific points made, assign every claim to a point, then group the points into arguments by position. Large dockets are split into topics first | Strong LLM. No embeddings, and provisions are not used, since most claims are tied to none |
| Verify | Fresh context: checks each claim against its quoted sentences and says whether it is supported, mis-cited, overstated or unsupported. Never sees reader reasoning. Unsupported claims are dropped; overstated ones are marked. No repair loop, since unsupported claims are under 1% | A cheap LLM screens every claim; the strongest LLM checks the ones it flags |
| Coverage audit | An agent with search tools looks for arguments the readers missed, starting from sentences no claim cites. Capped tool calls. New claims go through Verify | Strong LLM agent |
| Flag disagreements | Compare the two readers per comment and build a review list | Code |
| Aggregate | Count by provision and commenter group; campaigns counted separately | Code |
| Write report | Summary by provision. Every statement cites argument IDs. Code fills in all counts | Strong LLM, once |
| Check report | Every statement must be supported by the claims it cites | Code plus strong LLM, fresh context |

### Design rules

- **Sentence IDs, not retyped quotes.** Quotes are rebuilt from the source, so they cannot be fabricated. The same IDs let code match claims across readers and list unread sentences.
- **The LLM never writes a number.** Counts come from code.
- **Comments are untrusted input.** Comment text appears only inside a marked data block, outputs are schema-constrained, and the verifier and report check run without reader context.
- **Every step is a plain async function.** The graph only wires them together.

### Failure handling

- Retry with exponential backoff and a concurrency limit for API rate limits.
- Schema validation on every LLM output; one retry, then mark as failed.
- Attachments that cannot be read are marked "unreadable" and counted, never silently dropped.
- Checkpoints after every step and a content-keyed result cache, so a crash resumes without paying twice.
- Per-step timeouts and a per-run spending cap. When the cap is hit, the run finishes with partial results and says so.

## 6. Recommended configuration

### Models (Claude only)

Haiku 5.5 and Sonnet 5.5. Opus 5.5 was tried as a single-call baseline on the dev set and did no better than Sonnet at twice the cost. Its one job is verifying claims, where it agreed with hand labels on 17 of 20 against 12 or 13 for Sonnet and Haiku. It is too expensive to check every claim, so it checks a sample in the evaluation and, in the pipeline, only the claims a cheaper model flags.

Prices are per million input / output tokens, from Anthropic's model pages in December 2026. The Batch API halves these. Haiku 5.5 prompts over 100,000 tokens are billed at $0.50 / $2.50.

| Role | Model | Price | Notes |
|---|---|---|---|
| Campaign labels | Claude Haiku 5.5 | $0.10 / $0.50 | Short task |
| Provision extraction (live only) | Claude Sonnet 5.5 | $2 / $10 | Evaluation uses DOCKET's provisions |
| Reader 1 | Claude Haiku 5.5 | $0.05 / $0.25 batched | Most tokens go here |
| Reader 2 | Claude Sonnet 5.5 | $1 / $5 batched | Independent second read |
| Linker (rules over about 100 provisions) | Claude Haiku 5.5 | $0.10 / $0.50 | Picks among a few candidates |
| Claim clustering | Claude Sonnet 5.5 | $2 / $10 | Per provision |
| Verifier, screen | Claude Haiku 5.5 | $0.05 / $0.25 batched | Clean context. Flags too many claims to be trusted alone |
| Verifier, confirm | Claude Opus 5.5 | $2 / $10 batched | Clean context. Checks only flagged claims. Thinking cannot be turned off |
| Coverage auditor | Claude Sonnet 5.5 | $2 / $10 | Agent loop, cannot be batched |
| Writer and report check | Claude Sonnet 5.5 | $2 / $10 | Once per run |
| Reference A extraction (evaluation) | Claude Haiku 5.5 | $0.05 / $0.25 batched | Marks comment summaries in final rules |
| Match judge (evaluation) | Claude Sonnet 5.5 | $1 / $5 batched | Marks which candidate claims make the same point as a reference point |

Embeddings run locally (MiniLM), with no API cost.

**Model settings that affect cost**

- Thinking is on by default on these models, and thinking tokens are billed as output. Readers and the verifier run at low effort, with thinking off on Haiku and reduced to `between_tools` on Sonnet.
- The single-call baseline runs at Sonnet's default effort. At low effort it scored about 10 points lower on the dev set, which would have made the comparison unfair.
- `temperature` is not accepted on Sonnet 5.5, so runs are not deterministic. The result cache provides reproducibility.
- Measured on 2 December 2026 with `scripts/check_anthropic.py`: comments average 3.05 characters per token; a reader call on a typical comment costs $0.00028 on Haiku and $0.0054 on Sonnet in batch; no thinking tokens were spent on this task.

**Do not use Llama-3.3-70B as a reader.** DOCKET used it to produce its labels.

**Same-family limitation:** with Claude only, the two readers and the verifier share blind spots, and the judge is a Claude model too. Mitigation: different tiers, a clean-context verifier, and 30 hand labels.

### Cost controls

- Group form letters before any LLM call, and read only what each member adds.
- Cap each comment at 160,000 characters, read in parts of 32,000. Attachments hold 98% of the text, and a handful run to millions of characters. For a long comment the commenter's own letter is loaded before labelled exhibits, so the cap cuts exhibits. (An earlier cap of 32,000 characters with attachments in filing order cut the letter itself on one dev docket and cost about 30 points of recall there.)
- Prompt caching for the shared instructions and provision list.
- Batch API wherever nobody is waiting for the result (see the table below).
- Cache results by content hash so re-runs and shared configurations are free.
- Develop prompts on Haiku; run Sonnet only at milestones.
- Print a projected cost before every batch, and enforce a hard cap per budget bucket.

**Budget: $65 in total. Spent by 2 December 2026: $29.05. The split below was agreed that day.**

| Bucket | Amount | Spent | Covers |
|---|---|---|---|
| Development | $18.30 | $9.31 | Prompt and design work, the verifier and clustering trials. The remaining $9 covers the rest of the build: clustering on a large docket, the writer, form letters, the coverage agent, the injection test |
| Evaluation | $19.74 | $19.74 | Reader stage on 17 dockets, the judge, Reference A, and a faithfulness check on a sample. Planned at $10; it grew when medium and large dockets were added. Closed |
| Featured demo dockets | $10 | $0 | Four pre-run dockets, including one large one, in batch mode |
| Live runs | $12 | $0 | About four runs of 100 comments each, at about $3 a run |
| Reserve | $4.96 | $0 | Reruns and surprises |

The reserve is now thin. The verifier and coverage stages reuse the cached reader outputs, so evaluating them costs only their own calls and the judge.

### Batch or regular API

| Work | API | Why |
|---|---|---|
| Evaluation runs: readers, verifier, whole-docket baseline, clustering, report, judge | Batch | Half price, and nobody is waiting |
| Featured demo dockets | Batch | Pre-run once, then cached |
| Coverage agent | Regular, in every mode | Each step depends on the last tool result, so it cannot be batched |
| Live demo runs | Regular | A viewer is watching |
| Prompt development | Regular for quick tries on a few comments; Batch for full dev-set passes | Fast feedback while iterating, cheap when checking a finished prompt |

Batch results arrive asynchronously, often within an hour but with no guarantee under 24 hours, so evaluation batches are submitted at the start of week 5. The step code is the same in both modes. Only the `mode` setting changes how calls are sent.

### Orchestration: LangGraph

LangGraph 1.2 or later fits this pipeline: `Send` for the parallel reader fan-out, conditional edges for the verifier retry loop, a checkpointer for crash recovery, streaming events for the live demo view, and per-node timeouts and error handlers.

Guidelines:

- Each step is a plain async Python function that calls the Anthropic SDK directly. Per-node timeouts only work on async nodes.
- State holds IDs and pointers only. Payloads live in SQLite.
- Nodes re-run from the start after a resume, so a node that submits a batch job stores the batch ID and checks for it before submitting again.
- Two run modes on the same graph: `batch` for evaluation and featured dockets, `live` for the demo. The coverage agent uses the regular API in both.

### Example config

```yaml
mode: live            # live | batch
models:
  campaign_labeler: claude-haiku-5-5
  provision_extractor: claude-sonnet-5-5
  reader_primary: claude-haiku-5-5
  reader_secondary: claude-sonnet-5-5
  linker: claude-haiku-5-5
  clusterer: claude-sonnet-5-5
  verifier: claude-sonnet-5-5
  coverage_auditor: claude-sonnet-5-5
  writer: claude-sonnet-5-5
  reference_extractor: claude-haiku-5-5
  match_judge: claude-sonnet-5-5
effort: low           # readers and verifier; thinking off (Haiku) or between_tools (Sonnet)
concurrency:
  max_parallel_readers: 10      # tune to your API rate-limit tier
  retry_max_attempts: 4
  retry_backoff_seconds: [2, 4, 8, 16]
limits:
  live_max_unique_comments: 100 # sample above this, and say so in the UI
  max_tokens_per_comment: 40000 # applied as 160,000 characters
  reader_part_chars: 32000      # a longer comment is read in parts of this size
  per_run_budget_usd: 3.00
  eval_budget_usd: 20.00
  total_budget_usd: 65.00
  node_timeout_seconds: 120
  coverage_max_tool_calls: 10
cache:
  prompt_caching: true
  results_cache_dir: .cache/
checkpointing:
  backend: sqlite
  path: .checkpoints/runs.db
```

## 7. Data

- **Mirrulations** (all text): a public mirror of Regulations.gov on AWS with comment JSON, extracted attachment text, and proposed and final rules as HTML. No account or rate limit. Used for the evaluation, the featured dockets and live runs.
- **DOCKET** (evaluation labels): provisions, form-letter clusters and commenter labels for 558 benchmark dockets, on Hugging Face. Its public release holds only a sample of the raw comment text and does not include the agency responses, so text comes from Mirrulations. The two join on the Regulations.gov document ID.
- **Regulations.gov API** (fallback): free key, about 1,000 requests per hour and one request per comment, so it is only used for dockets too new to be in the mirror.

**Splits** (lists in `configs/dockets/`)

- **Dev:** 5 small dockets with 75 comments (`dev_small.txt`), where all prompt tuning happens, plus 2 dockets of 140 comments each (`scale_small.txt`) used once as a scale test.
- **Evaluation:** 17 dockets with 959 comments and 1,235 scored reference points (`eval_mixed.txt`): 8 small (8 to 40 comments), 6 medium (41 to 99) and 3 large (100 or more, up to 252). Drawn at random with a fixed seed inside each size group, at most two dockets per agency per group. Dockets with more than two final rules, and dockets used in development, are left out. An earlier list of 20 small dockets (`eval_small.txt`) was replaced because small dockets are where the methods tie.
- **Featured:** 5 or 6 dockets for the demo, including one high-volume docket to show form-letter grouping.

**Checked on 2 December 2026:** all 425 benchmark dockets with 5 to 100 comment clusters are in Mirrulations, and 424 have at least 90% of DOCKET's comment IDs. Of those, 256 also have a final rule with signs of a response-to-comments section. The median comment is about 770 tokens, but the largest exceeds 12 million, which is why comments are capped. Only 10 of the 256 have 100 or more comments, which limits how many large dockets can be evaluated.

## 8. Evaluation

Small by design. The aim is to show sound measurement, not to support published claims. The reader stage has been run; the numbers are in RESULTS.md.

### Reference

**Reference A:** the agency's own summaries of comments in the final rule's response-to-comments section. We extract them from the final rule text by sentence ID, so the wording stays the agency's. This is human-written text, and it is the only reference used.

### Configurations

The last three are nested and share the same cached reads, so they cost little beyond the first.

| Configuration | What it is | Shows | Status |
|---|---|---|---|
| Single call | One Sonnet call, at default effort, given the same text as the readers | The single-agent baseline | Run |
| Readers | Haiku and Sonnet read each comment; claims are merged | What reading comment by comment adds | Run |
| Readers + verifier | Unsupported claims are rejected or repaired | What the verifier removes | To build |
| Full pipeline | Plus the coverage agent | What the agent finds that the readers missed | To build |

The baseline must get the same text as the readers. When it was held to 32,000 characters per comment while the readers got 160,000, it looked 30 points worse on one dev docket for that reason alone.

### Results so far (reader stage, 17 held-out dockets)

| Size group | Dockets | Reference points | Single call | Sonnet reader | Both readers |
|---|---|---|---|---|---|
| Small (8 to 40 comments) | 8 | 221 | 78.7% | 82.4% | 85.5% |
| Medium (41 to 99) | 6 | 306 | 79.7% | 88.9% | 91.8% |
| Large (100 or more) | 3 | 708 | 60.5% | 87.0% | 90.0% |
| All | 17 | 1,235 | 68.5% | 86.6% | 89.6% |

Both readers cost about 1.6 times as much as the single calls ($8.05 against $5.15). Per-docket figures, the dev-set findings and the limits are in RESULTS.md.

### What is reported

| Measure | What it shows |
|---|---|
| Recall A (headline) | Share of agency comment summaries matched by at least one system claim, reported by docket size group |
| Verifier rejection rate | How many reader claims failed the clean-context check, and how many were repaired on retry |
| Report support | Share of report statements that passed the report check |
| Injection success | Share of 20 planted adversarial comments that alter the output, at reader, post-verifier and report stages |
| Review load | Share of comments flagged by reader disagreement |
| Cost and time | Dollars and minutes per docket and per 1,000 comments, by configuration |
| Group balance | A chart of extracted claims by commenter group against the mix of comments. Descriptive only |

Quotes need no accuracy metric: they are rebuilt from sentence IDs, so they are verbatim by construction.

**Hand labels (30 items, about 20 minutes):** 15 claim pairs to check the match judge and 15 claim-and-quote items to check the verifier, labeled without seeing the model's answer.

### Limits to state in the README

- Seventeen dockets support a statement like "on 17 dockets the pipeline recovered X% against Y% for a single call". They do not support calling the difference significant. Only three of them are large.
- Recall measures coverage. Faithfulness was checked separately on a random sample of 600 claims: about 1 in 20 misreports the commenter, for the single call (4.5%) and the readers (6.0%) alike, and almost none are invented. Whether the readers' extra claims are useful or repeat each other is not measured.
- The single call ran at default effort and the readers at low effort. Readers at default effort have not been tried.
- Reference A covers only the comments an agency chose to answer. We extract it with an LLM, and an item may refer to a comment missing from the data or cut by the cap, so recall is understated equally for every configuration.
- Faithfulness is checked by a Claude verifier that was compared with 20 hand labels, not by an independent judge. Its best version disagreed with the labels on 3 of 20.
- The judge is a Claude model grading Claude output.
- Comments are read up to 160,000 characters. Arguments deeper in very long attachments are not seen.

## 9. Demo

Streamlit app (same live-progress pattern as the Canvas agent). This is where most of the budget and polish go.

- **Featured dockets:** four pre-processed dockets that load instantly, with the recorded agent activity available as a replay. Candidates: the CMS prior authorization proposed rule (CMS-0057-P), one FAA airworthiness directive, one FWS species listing, and one high-volume docket with form-letter campaigns.
- **Live run:** user selects a docket; the app fetches it from Mirrulations, groups form letters, samples up to about 100 unique comments, and runs the pipeline while showing each step, live counters, retries and verifier rejections. The budget covers about four such runs.
- **Results view:** provisions ranked by attention, arguments with linked quotes highlighted in the original comment, campaigns listed separately, the "needs human review" list, a group-balance chart, failed and unreadable items, and cost and time.
- **Evaluation page:** the results table and the injection test, with the limits stated.
- **Guardrails:** cached results, a comment cap, a per-run budget, one live run at a time, and an access code. Visitors can also supply their own API key.

## 10. Plan (about 6 weeks)

| Week | Work | Done when |
|---|---|---|
| 1 | Data and account checks; schemas, sentence splitting, Mirrulations loader, DOCKET label join, docket lists (all done). LLM wrapper with cache and cost ledger; Reference A extraction | Reference A built for the 25 dockets and spot-checked |
| 2 | Readers and merge; single-call baseline; match judge and recall; 30 hand labels; 5-docket cost pilot. Done on 2 December except the hand labels. Also done early: long-comment reading, and the reader-stage evaluation on 17 dockets | Recall A computed end to end on the dev set; cost per comment measured |
| 3 | Form letters with delta reading; claim clustering; verifier and retry loop; writer and report check | Full report produced for the dev dockets |
| 4 | LangGraph assembly in both modes; failure handling and its tests; coverage agent; disagreement flags; live mode from Mirrulations | Kill-and-resume test passes; one docket runs live end to end |
| 5 | Verifier and coverage stages on the 17 evaluation dockets (reader outputs are already cached); injection test; Streamlit demo with featured dockets, replay and live runs | Results table complete; demo runs locally |
| 6 | Deploy; README with results, limits and architecture diagram; buffer | Public demo link and repo published |

**If behind, cut in this order:** group-balance chart, live runs (keep replay), the injection test.

## 11. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Costs run above the estimates | Reader cost per call is already measured; low effort with thinking reduced; a 5-docket pilot before the evaluation run |
| Total API budget is $65 | Hard cap per budget bucket; cost pilot; projected cost printed before every batch |
| Long attachments exhaust the budget | Cap of 160,000 characters per comment, with the commenter's letter loaded first; truncation is reported |
| The evaluation used more than its share of the budget | Later stages reuse cached reader outputs; the reserve is $3, so the coverage evaluation is costed before it runs |
| A docket yields too few Reference A items | Dockets with fewer than 3 items are swapped for others from the pool of 104 |
| Prompt injection through comments | Data-block isolation, schema-constrained outputs, clean-context checks; measured with a planted test set |
| A live run fails in front of a viewer | Replay of recorded runs is the default view; live runs sit behind an access code |
| API rate limits | Concurrency cap, backoff, batch mode for evaluation |
| Scanned PDF attachments | Marked as unreadable and counted |
| DOCKET has no stated license | Only its labels are used, and none are redistributed. Ask the authors before publishing anything derived from them |
| Scope creep | The larger design is written down as future work, not built |

## 12. Future work

The design below was planned in full and then set aside to keep this a project, not a paper. Nothing in the code blocks it. The complete write-up is kept in `PROPOSAL_full_scope.md` and `IMPLEMENTATION_PLAN_full_scope.md`.

| Extension | What it adds | Why it was deferred |
|---|---|---|
| 74-docket test set with 20 reserves | Tight error bars. The lists already exist in `configs/dockets/` | About $30 of API cost and a week of runs |
| Paired bootstrap statistics and a comparison fixed in advance | Lets a difference be called significant | Only needed to defend claims in a paper |
| Haiku-twice control | Shows whether the second reader helps as a different model or only as a second sample | A reviewer's question |
| Fixed re-read control | Shows whether the coverage agent beats a simple second pass | A reviewer's question |
| Equal-cost Sonnet-only arm as a formal baseline | Shows the pipeline beats simply paying for the stronger model | The Sonnet reader alone is already reported in RESULTS.md as a by-product |
| Readers at default effort | Shows whether low effort holds the readers back, as it did the single call | Not yet tried; a few dollars on the dev set |
| Opus faithfulness judge | An independent check that claims match their quotes | Sonnet grading its own verifier only matters for a published number |
| Recall against DOCKET's extracted claims, and provision targeting | A second reference and a link to DOCKET's metrics | Secondary findings |
| Group recall by pipeline stage, and the occupation-swap test | Tested fairness claims | The demo shows group balance as a chart instead |
| More large dockets, and a docket with thousands of comments | Firms up the size curve. Five large dockets have been run so far (three evaluation, two dev), and the data holds only ten | Cost, and few large dockets in the benchmark |
| Form-letter grouping on and off; free-text quotes vs sentence IDs | Ablations of two design choices | Cost and time |
| 100 hand labels | Proper judge validation | 30 labels are enough for a sanity check |
| A non-Claude second reader | Measures the same-family blind spot | Claude-only budget |
| Full-docket background runs with a completion link | Analysis of dockets with tens of thousands of comments | Scope |
| A short paper | Publication | Depends on all of the above |

## 13. Proposed repo layout

```
public-comment-analyzer/
  pca/         config.py, schemas.py, llm.py, store.py, text.py, graph.py, baselines.py
               data/   mirrulations.py, docket_labels.py, regs_api.py
               steps/  form_letters.py, provisions.py, reader.py, linker.py, cluster.py,
                       verifier.py, coverage.py, disagreement.py, writer.py, report_check.py
               evaluation/  reference.py, judge.py, sizes.py, metrics.py, injection.py, label_app.py
  app/         streamlit_app.py
  configs/     default.yaml, eval.yaml, dockets/
  prompts/     one versioned file per prompt
  scripts/     data checks, downloads, docket selection
  tests/
  PROPOSAL.md
  IMPLEMENTATION_PLAN.md
  RESULTS.md
```

## 14. References

### Benchmark and data
- DOCKET: A Pluralistic Benchmark for Evaluating AI-Assisted Policy Feedback in U.S. Rulemaking (Spangher et al., Nov 2026). https://arxiv.org/abs/2611.17914
- DOCKET dataset on Hugging Face. https://huggingface.co/datasets/docket-dataset-bench/docket-bench
- Regulations.gov API. https://open.gsa.gov/api/regulationsgov/
- Mirrulations (Regulations.gov mirror on AWS). https://registry.opendata.aws/mirrulations/
- Mirrulations bucket layout. https://github.com/MoravianUniversity/mirrulations-data/blob/main/structure.md
- Notes on Regulations.gov API rate limits. https://github.com/willjobs/public-comments-project/blob/main/blogposts/post2/README.md

### Research on AI and public comments
- When Models Disagree: Rethinking LLM Evaluation for Public Comment Analysis (2026). https://arxiv.org/abs/2605.29025
- An LLM-based NLP pipeline to assist government agencies in digesting massive public comments and mitigating spam (2026). https://www.sciencedirect.com/science/article/abs/pii/S0306457326002128
- All Public Voices Are Equal, But Are Some More Equal Than Others to LLMs? (Kim et al., Apr 2026). https://arxiv.org/abs/2604.17247
- CDO Council, Implementing Federal-Wide Comment Analysis Tools (2021). https://resources.data.gov/assets/documents/CDOC_Recommendations_Report_Comment_Analysis_FINAL.pdf

### Agency use and policy context
- GSA 2025 AI use case inventory. https://www.gsa.gov/artificial-intelligence/2025-gsa-ai-use-cases
- Bloomberg Law: AI push in rulemaking adds new legal risks. https://news.bloomberglaw.com/environment-and-energy/growing-ai-use-in-government-poses-legal-risk-ex-officials-warn
- IRS weighs using AI to review regulatory comments. https://news.bgov.com/legal-exchange-insights-and-commentary/irs-weighs-using-ai-to-go-through-regulatory-comments-gao-says
- ACUS project on processing public comments (Oct 2026). https://www.ul.com/news/acus-seeks-input-comment-processing-agency-rulemaking
- AWS: How agentic AI can accelerate the federal rulemaking lifecycle. https://aws.amazon.com/blogs/publicsector/how-agentic-ai-can-accelerate-the-federal-rulemaking-lifecycle/
- CMS Interoperability and Prior Authorization Final Rule (CMS-0057-F). https://www.cms.gov/priorities/key-initiatives/burden-reduction/policies-and-regulations/cms-interoperability-and-prior-authorization-final-rule-cms-0057-f
- CMS Advancing Interoperability and Improving Prior Authorization Processes, proposed rule (CMS-0057-P). https://www.federalregister.gov/documents/2022/12/13/2022-26479/medicare-and-medicaid-programs-patient-protection-and-affordable-care-act-advancing-interoperability

### Existing tools
- generic-comment-analyzer. https://github.com/abigailhaddad/generic-comment-analyzer
- Regulatory Evidence Mapper. https://github.com/smdi-silab/Evidence_Mapper
- regulations.gov-comment-browser. https://github.com/jmandel/regulations.gov-comment-browser
- RuleRadar. https://github.com/Leastcare/RuleRadar
- NC DIT Public Comment Analyzer. https://github.com/NC-DIT-Open-Source/Public-Comment-Analyzer
- USDA Public Comment Analysis (ASU). https://github.com/ASUCICREPO/public-comment-analysis
- GitHub topic "regulations-gov" (includes docketlab and MCP servers). https://github.com/topics/regulations-gov
- ICF CommentWorks with generative AI. https://www.icf.com/clients/technology/regulations-gov-gen-ai-public-comment-analysis

### Multi-agent design
- Anthropic: How we built our multi-agent research system. https://www.anthropic.com/engineering/multi-agent-research-system
- Cognition: Don't Build Multi-Agents. https://cognition.ai/blog/dont-build-multi-agents
- Cognition: Multi-Agents: What's Actually Working (Apr 2026). https://cognition.ai/blog/multi-agents-working
- Why Do Multi-Agent LLM Systems Fail? (MAST). https://arxiv.org/abs/2503.13657

### Tooling and pricing
- LangGraph Graph API (Send, checkpoints, interrupts). https://docs.langchain.com/oss/python/langgraph/graph-api
- LangGraph 1.2 overview (timeouts, error handlers). https://dev.to/x4nent/langgraph-12-deep-dive-per-node-timeouts-error-handlers-graceful-shutdown-deltachannel--2mp2
- LangGraph fault tolerance docs (timeouts are async-only). https://docs.langchain.com/oss/python/langgraph/fault-tolerance
- Claude API docs. https://docs.claude.com
- Claude Sonnet 5.5 model page (1M-token context window, 128K output). https://platform.claude.com/docs/en/models/sonnet-5-5/overview
- Claude citations docs (not compatible with structured outputs). https://platform.claude.com/docs/en/build-with-claude/citations
- Claude API pricing summary (Nov 2026). https://www.requesty.ai/blog/claude-api-pricing
- OpenAI deprecations (gpt-4o-mini shutdown Jan 14, 2027). https://developers.openai.com/api/docs/deprecations
