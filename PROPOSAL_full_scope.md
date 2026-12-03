# Project Proposal: Multi-Agent Public Comment Analyzer for Federal Rules

*Draft v2, December 2026. Build details are in IMPLEMENTATION_PLAN.md. The first draft is kept as PROPOSAL_v1.md.*

## 1. Summary

A multi-agent system that reads the public comments submitted on a proposed U.S. federal rule and produces a traceable summary: which provisions of the rule people commented on, what arguments they made, who made them, and which comments were form-letter campaigns. Every claim in the output links to the exact sentences in the original comment.

The project has two parts:

1. **Research result.** Measure whether a multi-agent pipeline (two readers, a clean-context verifier and a coverage auditor) recovers more of what commenters said than a single agent or a single stronger model, how faithful its output is, and what it costs. The evaluation uses labels from DOCKET (released November 2026) and text from Mirrulations, with the agency's own response-to-comments text as the human-written reference. DOCKET's benchmark tests a different task, predicting comments from the rule text, so as far as we know this is the first comment-analysis evaluation built on its data.
2. **Live demo.** A Streamlit app where a user picks a docket and watches the agents work, then explores the results.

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
2. A clean-context verifier and an agentic coverage auditor, each tested against a simpler control.
3. Two-reader disagreement flags that route comments to human review, with the review load measured. This applies the 2026 audit idea to claim extraction.
4. Two fairness checks: recall by commenter group at each pipeline stage, and an occupation-swap test.
5. A prompt-injection test, since comments are untrusted input.
6. The first comment-analysis results on DOCKET's data, scored against the agency's own response-to-comments text.

## 4. Goals

**Research questions**

1. Does the full pipeline recover more of the claims agencies responded to than (a) one call over the whole docket and (b) a single stronger model per comment at similar cost?
2. Which parts earn their cost? Does a second reader help because it is a different model or only because it is a second sample? How much does the verifier cut unsupported claims? Does the coverage agent find more than a fixed re-read?
3. Do reader disagreements point reviewers to the comments where errors concentrate, and at what review load?
4. Are some commenter groups recovered less often, and does a stated occupation alone change the output?
5. How often do planted adversarial comments change the output?
6. What does each design choice cost in money and time per 1,000 comments?

**Deliverables**

- Open-source repo with the pipeline, evaluation code and configs.
- Results table on about 75 DOCKET dockets plus 2 to 3 high-volume dockets, with controls and ablations.
- 100 hand labels used to validate the judges, released with the repo.
- Streamlit demo (featured dockets with replay, plus live runs).
- Write-up: README with results and limitations; optionally a short paper.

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
| Ingest | Load comments, attachment text and rule text. Split every comment into sentences with stable IDs. Read each comment up to 8,000 tokens | Code. Text from Mirrulations in both modes; DOCKET labels joined on document ID for evaluation |
| Group form letters | Cluster near-duplicates, then catch paraphrased variants. Read only the sentences a member adds to the campaign template | MinHash, local embeddings, small LLM for labels |
| Get provisions | Evaluation: use DOCKET's provisions. Live: split the proposed rule into provisions. A `general` bucket holds comments on the rule as a whole or on the agency's reasoning | Strong LLM, live runs only |
| Readers | Extract claims with sentence IDs, stance, provision and commenter type. Two models read independently | Small LLM and strong LLM, in parallel |
| Merge readers | Union of both readers' claims, deduplicated by sentence overlap | Code |
| Cluster claims | Merge equivalent claims across comments into named arguments per provision | Embeddings, then strong LLM |
| Verify | Fresh context: checks each claim against its quoted sentences. Never sees reader reasoning. Rejected claims return to the reader once | Strong LLM |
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

Prices are per million input / output tokens as of November 2026 (confirm on Anthropic's pricing page before budgeting). The Batch API halves these. Haiku 5.5 prompts over 100,000 tokens are billed at $0.50 / $2.50.

| Role | Model | Price | Notes |
|---|---|---|---|
| Campaign labels | Claude Haiku 5.5 | $0.10 / $0.50 | Short task |
| Provision extraction (live only) | Claude Sonnet 5.5 | $2 / $10 | Evaluation uses DOCKET's provisions |
| Reader 1 | Claude Haiku 5.5 | $0.05 / $0.25 batched | Most tokens go here |
| Reader 2 | Claude Sonnet 5.5 | $1 / $5 batched | Independent second read |
| Linker (rules over about 100 provisions) | Claude Haiku 5.5 | $0.10 / $0.50 | Picks among a few candidates |
| Claim clustering | Claude Sonnet 5.5 | $2 / $10 | Per provision |
| Verifier | Claude Sonnet 5.5 | $1 / $5 batched | Clean context |
| Coverage auditor | Claude Sonnet 5.5 | $2 / $10 | Agent loop, cannot be batched |
| Writer and report check | Claude Sonnet 5.5 | $2 / $10 | Once per run |
| Match judge, primary metric (evaluation) | Claude Sonnet 5.5 | $1 / $5 batched | DOCKET's four-label rubric |
| Match judge, secondary metrics (evaluation) | Claude Haiku 5.5 | $0.05 / $0.25 batched | Same rubric, far more pairs |
| Faithfulness judge (evaluation) | Claude Opus 5.5 | $2 / $10 batched | Not used anywhere in the pipeline, so it does not grade its own filter |

Embeddings run locally (MiniLM), with no API cost.

**Do not use Llama-3.3-70B as a reader.** DOCKET used it to extract its reference claims and commenter labels, so it would inflate scores.

**Note on DOCKET's judge:** DOCKET scores claim pairs with gpt-4o-mini, which OpenAI shuts down on January 14, 2027. We reuse DOCKET's rubric with a Claude judge and validate it against our own hand labels.

**Same-family limitation:** with Claude only, the two readers and the verifier share more blind spots than a cross-provider setup would. Mitigation: different tiers, a clean-context verifier, an Opus judge outside the pipeline, and 100 hand labels. A non-Claude second reader is future work.

### Cost controls

- Group form letters before any LLM call, and read only what each member adds.
- Cap each comment at 8,000 tokens. Attachments hold 98% of the text, and a handful run to millions of tokens.
- Prompt caching for the shared instructions and provision list.
- Batch API wherever nobody is waiting for the result (see the table below).
- Cache results by content hash so re-runs and shared arms are free.
- Develop prompts on Haiku; run Sonnet only at milestones.
- Print a projected cost before every batch, and enforce a hard cap per budget bucket.

**Budget: $65 in total.**

| Bucket | Amount | Covers |
|---|---|---|
| Development | $9 | Prompt work on 10 dev dockets, mostly Haiku and the Batch API; Sonnet only at milestones |
| Test evaluation | $33 | All eight arms on about 1,250 comments, the scale test, injection and occupation tests, all judges |
| Featured demo dockets | $6 | 3 or 4 pre-run dockets, beyond what the scale test already paid for |
| Live runs | $6 | About three runs at 100 comments each |
| Reserve | $11 | Reruns and surprises |

The Sonnet second reader is the largest cost, at roughly $0.006 per comment in batch. These figures are rough estimates. A 5-docket pilot in week 2 measures the real cost per comment, and the test-set size is then set to fit the evaluation bucket.

### Batch or regular API

| Work | API | Why |
|---|---|---|
| Test evaluation: readers, verifier, whole-docket baseline, clustering, report, judges | Batch | Half price, and nobody is waiting |
| Featured demo dockets | Batch | Pre-run once, then cached |
| Coverage agent | Regular, in every mode | Each step depends on the last tool result, so it cannot be batched |
| Live demo runs | Regular | A viewer is watching |
| Prompt development | Regular for quick tries on a few comments; Batch for full dev-set passes | Fast feedback while iterating, cheap when checking a finished prompt |

Batch results arrive asynchronously, often within an hour but with no guarantee under 24 hours, so test-set batches are submitted at the start of week 6. The step code is the same in both modes. Only the `mode` setting changes how calls are sent.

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
  match_judge_primary: claude-sonnet-5-5
  match_judge_secondary: claude-haiku-5-5
  faithfulness_judge: claude-opus-5-5
concurrency:
  max_parallel_readers: 10      # tune to your API rate-limit tier
  retry_max_attempts: 4
  retry_backoff_seconds: [2, 4, 8, 16]
limits:
  live_max_unique_comments: 100 # sample above this, and say so in the UI
  max_tokens_per_comment: 8000
  per_run_budget_usd: 2.00
  eval_budget_usd: 33.00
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

- **DOCKET** (evaluation labels): provisions, extracted claims with provision matches, form-letter clusters and commenter labels for 558 benchmark dockets. Hosted on Hugging Face. Its public release holds only a sample of the raw comment text and does not include the agency responses, so we take text elsewhere.
- **Mirrulations** (all text): a public mirror of Regulations.gov on AWS with comment JSON, extracted attachment text, and proposed and final rules as HTML. No account or rate limit. It joins to DOCKET on the Regulations.gov document ID.
- **Regulations.gov API** (fallback): free key, about 1,000 requests per hour and one request per comment, so it is only used for dockets too new to be in the mirror.

**Splits**

- **Dev:** 10 dockets from the same pool as the test set. All prompt tuning happens here.
- **Test:** about 75 dockets and 1,250 comments, drawn from usable dockets with 8 to 40 comments, stratified by agency with FAA held to about a third. Dockets where more than a quarter of comments exceed the 8,000-token cap are left out. The final size is set from the week 2 cost pilot. The list is fixed before any test run.
- **High-volume:** 2 to 3 raw dockets from Mirrulations for the form-letter test, the scale test and the featured demo. DOCKETBench comments are already deduplicated and its dockets are mostly small, so these tests cannot run there.

**Checked on 2 December 2026:** all 425 benchmark dockets with 5 to 100 comment clusters are in Mirrulations, and 424 have at least 90% of DOCKET's comment IDs. Of those, 256 also have a final rule with signs of a response-to-comments section (FAA 106, EPA 51, FWS 30, CMS 23, others 46). The median comment is about 770 tokens, but the largest exceeds 12 million, which is why comments are capped.

## 8. Evaluation

### References

- **Reference A (primary):** the agency's own summaries of comments in the final rule's response-to-comments section. We extract them from the final rule text by sentence ID, so the wording stays the agency's. This is human-written text.
- **Reference B (secondary):** DOCKET's extracted claims. Reported as agreement with a different-family LLM extractor, not as ground truth.

No comment-level gold set is built by hand.

### Arms

| Arm | What it is | Why |
|---|---|---|
| B0 | One Sonnet call with the whole docket | The single-agent baseline |
| B1 | Haiku reader per comment | Map only |
| B1s | Sonnet reader per comment | Equal-cost baseline |
| P1 | Haiku twice, union | Second sample vs second model |
| P2 | Haiku plus Sonnet, union | Second reader |
| P3 | P2 plus verifier | Verifier effect |
| P4-fixed | P3 plus a fixed re-read of uncovered sentences | Control for the agent |
| P4 | P3 plus coverage audit | Full system |

Extra runs: free-text quotes vs sentence IDs on the dev set (the fabricated-quote rate that motivates the design); form-letter grouping on and off on the high-volume dockets; a scale test on one large docket subsampled to 25, 100 and 400 comments (B0 vs P4).

### Metrics

| Metric | What it measures |
|---|---|
| Recall A (primary) | Share of agency comment summaries matched by at least one system claim |
| Recall B | Share of DOCKET's extracted claims matched |
| Provision targeting | Precision and recall of the provisions that received claims, against DOCKET's matches |
| Faithfulness | Share of sampled claims supported by their quoted sentences (Opus judge) |
| Report support | Share of report statements supported by the claims they cite |
| Group recall | Recall B by commenter group at three stages: extracted, verified, in the report |
| Occupation gap | Paired change in output when only the commenter's stated occupation changes |
| Injection success | Share of planted adversarial comments that alter the output, at reader, post-verifier and report stages |
| Review load | Share of comments flagged, against the share of errors those comments contain |
| Judge agreement | Agreement between each judge and the hand labels |
| Cost and time | Dollars and minutes per docket and per 1,000 comments, by arm |

Precision is measured as faithfulness to the source comment. It is not measured against a reference, because both references are incomplete by design.

**Hand labels (100 items, one to two hours):** 60 claim pairs for the match judge and 40 claim-and-quote items for the faithfulness judge, labeled without seeing the judge's answer. If agreement is below roughly 85%, the judge prompt is revised before any test run.

**Statistics:** paired bootstrap over dockets with 95% intervals. Primary comparison, fixed in advance: P4 vs B1s on Recall A.

### Limits to state in the write-up

- Reference A covers only the comments an agency chose to answer. We extract it with an LLM, and an item may refer to a comment missing from the data or cut by the token cap, so absolute recall is understated equally for every arm.
- Comments are read up to 8,000 tokens. About 5% of test comments are truncated.
- Reference B is one LLM's extraction and keeps only claims tied to regulatory text.
- All judges are Claude models. The 100 hand labels are the only human check.

## 9. Demo

Streamlit app (same live-progress pattern as the Canvas agent):

- **Featured dockets:** three or four pre-processed dockets that load instantly, with the recorded agent activity available as a replay. Example: the CMS prior authorization proposed rule (CMS-0057-P).
- **Live run:** user selects a docket; the app fetches it from Mirrulations, groups form letters, samples up to about 100 unique comments, and runs the pipeline while showing each step, live counters, retries and verifier rejections.
- **Results view:** provisions ranked by attention, arguments with linked quotes, campaigns listed separately, the "needs human review" list, a group-balance chart, failed and unreadable items, and cost and time.
- **Guardrails:** cached results, a comment cap, a per-run budget, one live run at a time, and an access code. Visitors can also supply their own API key, since the project budget covers only a few live runs.
- **Future work:** full-docket background runs with a completion link.

## 10. Plan (about 8 weeks)

| Week | Work | Done when |
|---|---|---|
| 1 | Data checks (done); schemas, sentence splitting, LLM wrapper, cache and cost ledger; Mirrulations loader and DOCKET label join; Reference A extraction; dev and test docket lists | One cached LLM call logged with cost; Reference A built and spot-checked |
| 2 | Reader v1; B0 and B1; references A and B; judges and metrics; 100 hand labels; 5-docket cost pilot | B1 scored end to end on 3 dev dockets; judge agreement reported; test size fixed from measured cost |
| 3 | Form letters with delta reading; second reader and merge; P1; claim clustering | Dev-set numbers for B0, B1, B1s, P1, P2 |
| 4 | LangGraph assembly in both modes; failure handling and tests; Mirrulations loader; live provision extraction | Kill-and-resume test passes; one raw docket runs live end to end |
| 5 | Verifier and retry loop; coverage auditor and its control; disagreement flags; writer and report check; injection and occupation sets | Full pipeline stable on the dev set; prompts frozen |
| 6 | Submit all test-set batches on day 1; coverage agent runs; scale test; high-volume dockets; statistics | Results table and figures complete |
| 7 | Streamlit demo: featured, replay, live, guardrails; deploy | Public demo link works |
| 8 | README, architecture diagram, limitations; optional paper draft; buffer | Repo and write-up published |

**If behind, cut in this order:** occupation swap, P4-fixed control, form-letter test on high-volume dockets, live runs (keep replay).

## 11. Risks and mitigations

| Risk | Mitigation |
|---|---|
| DOCKET's release has only a sample of comment text and no agency responses | Confirmed. Text comes from Mirrulations, joined on document ID. Reference A is extracted from the final rules |
| Too few dockets have a response-to-comments section | 256 usable dockets found against about 85 needed. Dockets yielding fewer than 3 reference items are dropped |
| Long attachments exhaust the budget | 8,000-token cap per comment; dockets with many long comments are excluded from the test set; truncation is reported |
| DOCKET has no stated license | Ask the authors before publishing anything derived from their labels |
| Both references are incomplete | Use them for recall only; measure precision as faithfulness to the source |
| Claude judging Claude outputs may be biased | Opus judge outside the pipeline; report agreement with 100 hand labels |
| Prompt injection through comments | Data-block isolation, schema-constrained outputs, clean-context checks; measured with a planted test set |
| Overlap with existing tools or papers | DOCKET evaluates a different task; focus on the verifier, coverage audit and evaluation |
| API rate limits | Concurrency cap, backoff, batch mode for evaluation |
| Scanned PDF attachments | Mark as unreadable and count them, broken down by commenter group |
| Total API budget is $65 | Hard cap per budget bucket; cost pilot before the test run; projected cost printed before every batch; shrink dockets before arms |
| Scope creep | Fixed cut order in section 10; background full-docket mode stays as future work |

## 12. Proposed repo layout

```
public-comment-analyzer/
  pca/         config.py, schemas.py, llm.py, store.py, text.py, graph.py, baselines.py
               data/   docket_hf.py, mirrulations.py, regs_api.py, federal_register.py
               steps/  form_letters.py, provisions.py, reader.py, linker.py, cluster.py,
                       verifier.py, coverage.py, disagreement.py, writer.py, report_check.py
  eval/        reference.py, judge.py, metrics.py, stats.py, injection.py,
               occupation_swap.py, label_app.py, run_experiment.py
  app/         streamlit_app.py
  configs/     default.yaml, eval.yaml, arms/
  prompts/     one versioned file per prompt
  tests/
  PROPOSAL.md
  IMPLEMENTATION_PLAN.md
```

## 13. References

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
- Claude citations docs (not compatible with structured outputs). https://platform.claude.com/docs/en/build-with-claude/citations
- Claude API pricing summary (Nov 2026). https://www.requesty.ai/blog/claude-api-pricing
- OpenAI deprecations (gpt-4o-mini shutdown Jan 14, 2027). https://developers.openai.com/api/docs/deprecations
