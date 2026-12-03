# Project Proposal: Multi-Agent Public Comment Analyzer for Federal Rules

*Draft, December 2026*

## 1. Summary

A multi-agent system that reads the public comments submitted on a proposed U.S. federal rule and produces a traceable summary: which provisions of the rule people commented on, what arguments they made, who made them, and which comments were form-letter campaigns. Every claim in the output links to an exact quote in the original comment.

The project has two parts:

1. **Research result.** Measure whether a multi-agent pipeline with a separate verifier extracts claims more completely and accurately than a single agent, and at what cost. Evaluated on DOCKET, a new benchmark released in November 2026 that nobody has published on yet.
2. **Live demo.** A Streamlit app where a user picks a docket and watches the agents work, then explores the results.

## 2. Motivation

**Agencies must read every comment, and the volume is growing.** Under notice-and-comment rulemaking, agencies have to consider the public comments they receive before finalizing a rule. Large rules can draw tens or hundreds of thousands of comments, many of them form letters from organized campaigns. Comment analysis is often the slowest step in rulemaking.

**Agencies are already using AI for this, with open questions about accuracy.** GSA lists public comment analysis as a deployed generative AI use case. The CDC uses AI to classify commenter stance, the Department of Transportation uses agentic AI to categorize comments, and the IRS is evaluating AI for the same task. Legal scholars and ex-officials have raised concerns about whether AI summaries faithfully represent what the public said. In October 2026, ACUS opened a project on how agencies process comments.

**Faithfulness is the unsolved problem.** A May 2026 study found that different LLMs organize the same comments in materially different ways, more than prompt changes within one model. Fabricated or misattributed quotes are a real risk in a legal record.

**Why this is a good multi-agent problem.** The work splits naturally: many comments can be read in parallel with separate contexts, one agent should write the final report, and an independent reviewer with a clean context can check the readers' work. This matches the pattern that current practice says works: parallel readers, a single writer, and a verifier that has not seen the workers' reasoning.

## 3. Prior work and gap

The basic pipeline (fetch comments, detect form letters, classify stance and topic, summarize) already exists in several places:

- **Commercial:** ICF CommentWorks, DocketScope.
- **Government:** GSA's deployed comment analysis, USDA's system built with ASU, North Carolina's open-source Public Comment Analyzer.
- **Open source:** generic-comment-analyzer (stance, concerns, form letters, rule-section view), Regulatory Evidence Mapper (claims linked to evidence, traceable to passages), regulations.gov-comment-browser, RuleRadar (coordinated campaign detection), docketlab.
- **Research:** an LLM pipeline evaluated on FCC, Forest Service and DOL comments (2026); a disagreement-based evaluation of LLM comment analysis (2026); DOCKET (Nov 2026).

**What this project adds:**

1. Claim-level output linked to the specific provisions of the rule.
2. A clean-context verifier plus exact-quote checks, aiming for zero fabricated quotes.
3. Two-model disagreement flags that route ambiguous comments to human review.
4. A check of whether each commenter group (individuals, industry, labor, NGOs, government) is fairly represented.
5. Published, comparable numbers on DOCKET, including a single-agent vs. multi-agent comparison.

*To do in week 1: review docketlab and the DOCKET paper in detail to confirm no overlap with the evaluation.*

## 4. Goals

**Research questions**

1. Does a multi-agent pipeline recover more of the real claims in public comments than a single agent?
2. Does a clean-context verifier reduce unfaithful or fabricated claims, and by how much?
3. How often do two models disagree on the same comment, and are disagreements a useful signal for human review?
4. Are some commenter groups systematically under-represented in the summaries?
5. What does each design choice cost in money and time?

**Deliverables**

- Open-source repo with the pipeline, evaluation code and configs.
- Results table on 100 DOCKET dockets, with ablations.
- Streamlit demo (featured dockets plus live runs).
- Write-up: README with results and limitations; optionally a short paper.

**Skills demonstrated:** multi-agent orchestration, context optimization, failure handling (retries, checkpoints, graceful degradation), LLM evaluation design, cost engineering, and a working product demo.

## 5. System design

### Pipeline

```
ingest -> group_form_letters -> extract_provisions -> readers (parallel)
       -> link_to_provisions -> aggregate -> verify
       -> (rejected items return to readers, once)
       -> flag_disagreements -> write_report
```

| Step | What it does | Powered by |
|---|---|---|
| Ingest | Load comments, attachments and rule text | Code. DOCKET files for evaluation, Regulations.gov API for live runs |
| Group form letters | Cluster near-duplicates, label each campaign | MinHash clustering (same method as DOCKET), small LLM for labels |
| Extract provisions | Split the proposed rule into provisions | Strong LLM, once per rule |
| Readers | Extract claims with exact quotes, stance, evidence, commenter type | Small LLM, many in parallel |
| Link to provisions | Attach each claim to a provision | Embedding shortlist, then small LLM to confirm |
| Aggregate | Count by provision and commenter group; campaigns counted separately | Code |
| Verify | Exact-quote check; faithfulness check with clean context; coverage sample | Code plus strong LLM |
| Flag disagreements | Compare two reader models; route conflicts to human review | Code |
| Write report | Final summary by provision, with linked quotes and counts | Strong LLM, once |

### Failure handling

- Retry with exponential backoff and a concurrency limit for API rate limits.
- Schema validation on every LLM output; one retry, then mark as failed.
- Attachments that cannot be read are marked "unreadable" and counted, never silently dropped.
- Checkpoints after every step, so a crash resumes instead of restarting.
- Per-step timeouts and a per-run spending cap.

## 6. Recommended configuration

### Models (Claude only)

Prices are per million input / output tokens as of November 2026 (third-party trackers; confirm on Anthropic's pricing page before budgeting). The Batch API halves these.

| Role | Model | Price | Notes |
|---|---|---|---|
| Campaign labels | Claude Haiku 5.5 | $0.10 / $0.50 | Short task |
| Provision extraction | Claude Sonnet 5.5 | $2 / $10 | Opus 5.5 ($4 / $20) for long, complex rules |
| Readers | Claude Haiku 5.5 | $0.05 / $0.25 batched | Most tokens go here |
| Second reader (disagreement check) | Claude Sonnet 5.5 | $1 / $5 batched | Replaces a second model family |
| Link confirmation | Claude Haiku 5.5 | $0.10 / $0.50 | Picks among a few candidates |
| Verifier | Claude Sonnet 5.5 | $2 / $10 | Clean context, never sees reader reasoning |
| Writer | Claude Sonnet 5.5 | $2 / $10 | Once per run |
| Judge (evaluation) | Claude Sonnet 5.5 | $1 / $5 batched | Re-score DOCKET's published outputs with the same judge |

**Do not use Llama-3.3-70B as a reader.** DOCKET used it to extract its reference claims, so it would inflate scores.

**Note on DOCKET's original judge:** DOCKET scores with gpt-4o-mini, which OpenAI shuts down on January 14, 2027. Using one Claude judge for both DOCKET's released outputs and ours keeps comparisons fair.

**Same-family limitation:** with Claude only, the reader disagreement check and verifier share more blind spots than a cross-provider setup would. Mitigation: use different tiers (Haiku vs. Sonnet), a clean-context verifier, and a hand-labeled sample of about 100 claim pairs to measure judge agreement.

### Cost controls

- Group form letters before any LLM call.
- Prompt caching for the shared instructions and provision list (Haiku cached input is about $0.01 per million tokens).
- Batch API for evaluation runs; regular API for the live demo.
- Cache results by comment ID so re-runs are free.

**Estimated evaluation cost:** 100 dockets is about 2,500 comments and 4 million input tokens. Haiku readers with batch cost about $0.20 in input, the Sonnet second reader about $4. With the other steps and output tokens, the full evaluation should be roughly $10 to $20.

### Orchestration: LangGraph

LangGraph fits this pipeline: `Send` for the parallel reader fan-out, conditional edges for the verifier retry loop, a checkpointer for crash recovery, streaming events for the live demo view, and per-node timeouts and error handlers (added in v1.2).

Guidelines:

- Each agent is a plain Python function that calls the Anthropic SDK directly. LangGraph handles only the flow, so prompt caching, batch calls and structured outputs stay under full control.
- Nodes re-run from the start after a resume, so a reader node that submits a batch job stores the batch ID and checks for it before submitting again.
- Two run modes on the same graph: `batch` for evaluation, `live` for the demo.

### Example config

```yaml
mode: live            # live | batch
models:
  campaign_labeler: claude-haiku-5-5
  provision_extractor: claude-sonnet-5-5
  reader_primary: claude-haiku-5-5
  reader_secondary: claude-sonnet-5-5
  linker: claude-haiku-5-5
  verifier: claude-sonnet-5-5
  writer: claude-sonnet-5-5
  judge: claude-sonnet-5-5
concurrency:
  max_parallel_readers: 10      # tune to your API rate-limit tier
  retry_max_attempts: 4
  retry_backoff_seconds: [2, 4, 8, 16]
limits:
  live_max_unique_comments: 300 # sample above this, and say so in the UI
  per_run_budget_usd: 2.00
  node_timeout_seconds: 120
cache:
  prompt_caching: true
  results_cache_dir: .cache/
checkpointing:
  backend: sqlite
  path: .checkpoints/runs.db
```

## 7. Data

- **DOCKET** (evaluation): 42.3M public comments and 22,400 finalized rules from 44 agencies (2016 to 2026). DOCKETBench subset: 558 dockets, 22,837 provisions, 13,824 comments and 43,371 claims, with provision and claim matches. Hosted on Hugging Face.
- **Regulations.gov API** (live demo): free API key from api.data.gov. Rate limit of about 1,000 requests per hour, so large dockets are sampled or loaded from bulk downloads.
- **Mirrulations** (optional): a public mirror of Regulations.gov on AWS with extracted PDF text.

**Evaluation sample:** 100 DOCKETBench dockets, stratified by agency and comment volume.

## 8. Evaluation

### Metrics

| Metric | What it measures |
|---|---|
| Claim recall / precision | Share of DOCKET's reference claims recovered; share of our claims that match a reference claim (judge-scored, per docket, averaged) |
| Provision coverage | Whether the summary covers the provisions people actually commented on |
| Quote accuracy | Share of quotes that appear verbatim in the cited comment (target 100%) |
| Group balance | Representation of each commenter group relative to the source comments |
| Disagreement rate | How often Haiku and Sonnet readers disagree, and how often humans side with each |
| Judge agreement | Agreement between the Claude judge and about 100 hand-labeled claim pairs |
| Cost and time | Dollars and minutes per docket |

### Experiments

1. **Main comparison:** single agent vs. multi-agent vs. multi-agent with verifier.
2. **Ablations:** remove form-letter grouping, provision linking, the verifier, or the second reader, one at a time.
3. **Model choice:** Haiku-only readers vs. Sonnet-only readers vs. the mixed setup.

## 9. Demo

Streamlit app (same live-progress pattern as the Canvas agent):

- **Featured dockets:** five or six pre-processed dockets that load instantly, e.g. the CMS prior authorization rule (CMS-0057-F).
- **Live run:** user selects a docket; the app samples up to about 300 unique comments and runs the pipeline in one to three minutes, showing each step, live counters, retries and verifier rejections.
- **Results view:** provisions ranked by attention, arguments with linked quotes, campaigns listed separately, the "needs human review" list, a group-balance chart, and cost and time.
- **Guardrails:** cached results, a comment cap, a per-session budget, and an access code for live runs.
- **Future work:** full-docket background runs with a completion link.

## 10. Plan (about 8 weeks)

| Week | Work | Done when |
|---|---|---|
| 1 | Download DOCKET, select 100 dockets, read the DOCKET paper and docketlab, get a Regulations.gov key | Data loader works; overlap check written up |
| 2 | Single-agent baseline and scoring code; hand-label 100 claim pairs; re-score DOCKET's outputs with the Claude judge | Baseline numbers and judge agreement reported |
| 3 to 4 | Full LangGraph pipeline with caching, concurrency limits, retries and checkpoints | Stable runs on 5 dockets |
| 5 | Verifier, re-read loop and disagreement flags | Quote accuracy at 100% on test dockets |
| 6 | Main comparison and ablations on 100 dockets | Results table complete |
| 7 | Streamlit demo with featured and live modes, guardrails | Public demo link works |
| 8 | README, architecture diagram, limitations; optional paper draft | Repo and write-up published |

## 11. Risks and mitigations

| Risk | Mitigation |
|---|---|
| DOCKET's reference claims were extracted by an LLM | Also report results on our own hand-labeled sample |
| Claude judging Claude outputs may be biased | Report judge agreement with hand labels |
| Overlap with existing tools or papers | Week 1 review of docketlab and DOCKET; focus on the verifier and evaluation |
| API rate limits | Concurrency cap, backoff, batch mode for evaluation |
| Scanned PDF attachments | Mark as unreadable and count them |
| Scope creep | Background full-docket mode stays as future work |

## 12. Proposed repo layout

```
public-comment-analyzer/
  pipeline/    graph.py, state.py, llm.py (Anthropic calls, caching, batch), agents/
  data/        docket_loader.py, regulations_api.py
  eval/        judge.py, metrics.py, run_experiment.py, hand_labels/
  app/         streamlit_app.py
  configs/     default.yaml, eval.yaml
  PROPOSAL.md
```

## 13. References

### Benchmark and data
- DOCKET: A Pluralistic Benchmark for Evaluating AI-Assisted Policy Feedback in U.S. Rulemaking (Spangher et al., Nov 2026). https://arxiv.org/abs/2611.17914
- DOCKET dataset on Hugging Face. https://huggingface.co/datasets/docket-dataset-bench/docket-bench
- Regulations.gov API. https://open.gsa.gov/api/regulationsgov/
- Mirrulations (Regulations.gov mirror on AWS). https://registry.opendata.aws/mirrulations/
- Notes on Regulations.gov API rate limits. https://github.com/willjobs/public-comments-project/blob/main/blogposts/post2/README.md

### Research on AI and public comments
- When Models Disagree: Rethinking LLM Evaluation for Public Comment Analysis (2026). https://arxiv.org/abs/2605.29025
- An LLM-based NLP pipeline to assist government agencies in digesting massive public comments and mitigating spam (2026). https://www.sciencedirect.com/science/article/abs/pii/S0306457326002128
- CDO Council, Implementing Federal-Wide Comment Analysis Tools (2021). https://resources.data.gov/assets/documents/CDOC_Recommendations_Report_Comment_Analysis_FINAL.pdf

### Agency use and policy context
- GSA 2025 AI use case inventory. https://www.gsa.gov/artificial-intelligence/2025-gsa-ai-use-cases
- Bloomberg Law: AI push in rulemaking adds new legal risks. https://news.bloomberglaw.com/environment-and-energy/growing-ai-use-in-government-poses-legal-risk-ex-officials-warn
- IRS weighs using AI to review regulatory comments. https://news.bgov.com/legal-exchange-insights-and-commentary/irs-weighs-using-ai-to-go-through-regulatory-comments-gao-says
- ACUS project on processing public comments (Oct 2026). https://www.ul.com/news/acus-seeks-input-comment-processing-agency-rulemaking
- AWS: How agentic AI can accelerate the federal rulemaking lifecycle. https://aws.amazon.com/blogs/publicsector/how-agentic-ai-can-accelerate-the-federal-rulemaking-lifecycle/
- CMS Interoperability and Prior Authorization Final Rule (CMS-0057-F). https://www.cms.gov/priorities/key-initiatives/burden-reduction/policies-and-regulations/cms-interoperability-and-prior-authorization-final-rule-cms-0057-f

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
- Claude API docs. https://docs.claude.com
- Claude API pricing summary (Nov 2026). https://www.requesty.ai/blog/claude-api-pricing
- OpenAI deprecations (gpt-4o-mini shutdown Jan 14, 2027). https://developers.openai.com/api/docs/deprecations
