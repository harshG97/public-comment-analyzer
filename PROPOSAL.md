# Project Proposal: Multi-Agent Public Comment Analyzer for Federal Rules

*Draft v5, 3 December 2026. Scoped as a project and demo. What is built is in IMPLEMENTATION_PLAN.md, the measurements in RESULTS.md, and the path to them in EXPERIMENTS.md. The larger research design is kept as future work (section 12) and in PROPOSAL_full_scope.md.*

*What changed in v5: grouping, the report and the agency section are built and run on five dockets, including one of 21,947 comments read by sampling. The verifier is used to measure faithfulness, not as a pipeline step. The coverage agent, the disagreement flags, the injection test and the LangGraph assembly were dropped to spend the budget on grouping and very large dockets. The report is written for the public, and what it covers is chosen in code.*

## 1. Summary

A multi-agent system that reads the public comments submitted on a U.S. federal rule and produces a traceable summary for the public: what arguments people made, how many made each, who made them, and, once the final rule is out, what the agency accepted and what it did not. Every statement in the summary cites the arguments or points it rests on, every count is computed by code from those citations, and every point links back to the exact sentences in the original comments.

The project has two parts:

1. **A demo (the main deliverable).** A web app showing finished reports for five dockets, from 60 comments to 21,947, with the arguments behind every statement and the agency's answers.
2. **A small, honest evaluation.** On 17 dockets of different sizes, compare one call over the whole docket against reading comment by comment, scored against the agency's own response-to-comments text. Plus checks of faithfulness, grouping, report coverage, sampling error and cost. Results are plain counts with the sample size stated, not significance claims.

**Results (RESULTS.md).**

- **Reading comment by comment wins as dockets grow.** Given the same text, it recovers 85.5% of the agency's points against 78.7% for one Sonnet call on small dockets, and 90.0% against 60.5% on dockets of 100 or more comments.
- **The extra claims are as faithful:** about 1 in 20 misreports the commenter for either method.
- **Every report covers what it was meant to.** In all nine current reports, every argument and point chosen for the body is cited.
- **Very large dockets are affordable by sampling.** Reading 1,000 of a docket's 15,817 short comments put the stance shares within half a point of a full read.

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

1. Claim-level output with quotes that are verbatim by construction (readers cite sentence IDs).
2. Counts that the model never writes, and choices of what a summary covers made in code, so the same docket gives the same report.
3. For finished rules, what the agency accepted and what it did not, linked to the points commenters made.
4. Sampling for dockets too large to read in full, with the uncertainty of each count shown in the report.
5. A small evaluation scored against what the agency itself said commenters raised, which no existing tool reports.

## 4. Goals

**What the evaluation answers**

1. Does reading comment by comment recover more of what the agency responded to than one call over the whole docket, and at what docket size? *Answered: about level on small dockets, 30 points ahead on large ones.*
2. What does each stage add, and what does it cost? *The second reader adds about 3 points for 5% more cost. Grouping places every claim and keeps the agency's separate issues apart 96% of the time on the development set. The verifier and the coverage agent were not added to the pipeline (section 5).*
3. Can a docket of tens of thousands of comments be summarized on this budget, and how far off are the estimates? *Yes, for about $19; stance shares within half a point, counts good above about 100 commenters.*
4. How often do planted adversarial comments change the output? *Not measured.*

**Deliverables**

- Open-source repo with the pipeline, the evaluation code and the docket lists.
- The demo, with five finished dockets.
- RESULTS.md with the results on 17 dockets by size, and cost per docket.
- README with results, limits and an architecture diagram.

**Skills demonstrated:** multi-agent pipeline design, context management for long and many documents, failure handling (retries, resume, budget guards), LLM evaluation design, sampling and estimation, cost engineering, and a working product demo.

## 5. System design

### Pipeline

```
load -> plan (sample if too large) -> read (two readers, in parallel) -> merge
     -> agency points and matching (finished rules) -> group into points and arguments
     -> choose what to cover -> write -> check and count -> agency section
```

| Step | What it does | Powered by |
|---|---|---|
| Load | Comments, attachment text and rule text from Mirrulations. Every comment split into sentences with stable IDs, up to 160,000 characters, the commenter's own letter before exhibits | Code |
| Plan | If reading every comment would cost more than $3, read form letters once, every comment with an attachment, every long comment, and a random 1,000 short ones; each comment read stands for its share | Code |
| Read | Claims with sentence IDs, stance and the commenter's group. Two models read independently; long comments in parts | Small and strong LLM, in parallel |
| Merge | Every claim from the strong reader, plus each claim from the small reader that cites different sentences | Code |
| Agency points | For a finished rule: the points the agency says commenters made, matched to claims by a judge | Small LLM lists, strong LLM judges |
| Group | Points (one specific thing said), then arguments (one position). Dockets over 1,100 claims are split into topics first, and arguments taking the same position in different topics are joined | Strong LLM; the small LLM assigns claims on very large dockets |
| Choose | Arguments and points made in at least 5% of comments; for a finished rule also those the agency answered, made in at least 1% on large dockets | Code |
| Write | "At a glance", sections, and an overall sentiment label. Every statement cites arguments or points | Strong LLM |
| Check and count | Remove statements that cite nothing, state a quantity of commenters, use numbers their sources lack, or cite both sides. Add every count, with a range when it rests on a sample | Code |
| Agency section | Points the agency accepted, and widely made points it did not | Code |

**Planned and dropped.** A clean-context verifier on every claim: unsupported claims turned out to be under 1%, so it is used to measure faithfulness on a sample instead. A coverage agent: the readers already find about 90% of what the agency answered. A report check by a model: most of its removals were wrong. Disagreement flags and the injection test: cut for time. IMPLEMENTATION_PLAN.md, section 4.2, has the details.

### Design rules

- **Sentence IDs, not retyped quotes.** Quotes are rebuilt from the source, so they cannot be fabricated. The same IDs let code match claims across readers.
- **The LLM never writes a number.** Counts come from code.
- **Choices that should not change from run to run are made in code:** what a report covers, which comments are sampled. The writer's own judgement on what to include changed from run to run.
- **Comments are untrusted input.** Comment text appears only inside a marked data block, and outputs are schema-constrained.
- **Every step is a plain function,** run in order by one script, `scripts/run_docket.py`.

### Failure handling

- Retry with backoff and a concurrency limit for API rate limits.
- Schema validation on every LLM output. A failed call is retried once with more output room. A call cut off at the largest output limit is not repeated unchanged: its input is split in halves, then quarters.
- Calls that still fail are listed at the end of the run with a warning that the result is incomplete.
- A content-keyed result cache, and batch IDs stored before polling, so a crash or a lost connection resumes without paying twice.
- A spending limit per budget bucket, checked before every call.
- Attachments that cannot be read are counted in the report, never dropped silently.

## 6. Configuration

### Models (Claude only)

Haiku 5.5 and Sonnet 5.5 in the pipeline. Opus 5.5 was tried as a single-call baseline on the dev set and did no better than Sonnet at twice the cost. Its one job is checking a sample of claims for faithfulness, where it agreed with hand labels on 17 of 20 against 12 or 13 for Sonnet and Haiku.

Prices are per million input / output tokens. The Batch API halves them.

| Role | Model | Price | Notes |
|---|---|---|---|
| Reader 1 | Claude Haiku 5.5 | $0.10 / $0.50 | Most tokens go here |
| Reader 2 | Claude Sonnet 5.5 | $2 / $10 | Independent second read |
| Agency's points from the final rule | Claude Haiku 5.5 | $0.10 / $0.50 | Marks comment summaries in the rule |
| Match judge | Claude Sonnet 5.5 | $2 / $10 | Which claims make the same point as an agency point |
| Listing points, grouping arguments, joining across topics | Claude Sonnet 5.5 | $2 / $10 | |
| Assigning claims to points | Claude Sonnet 5.5, or Haiku on very large dockets | | Haiku places claims more loosely: 4 to 7% fit no point, against under 1% |
| Assigning claims to topics | Claude Haiku 5.5 | $0.10 / $0.50 | Dockets over 1,100 claims only |
| Writer and sentiment label | Claude Sonnet 5.5 | $2 / $10 | |
| Faithfulness check (measurement) | Claude Opus 5.5 | $4 / $20 | On a sample |

Embeddings are optional and run locally (MiniLM, EmbeddingGemma or Harrier). They were tested for spreading samples and cutting piles, and are off by default (RESULTS.md, section 6.2).

**Model settings that affect cost**

- Readers run at low effort, with thinking off on Haiku and reduced on Sonnet. The single-call baseline runs at Sonnet's default effort; at low effort it scored about 10 points lower on the dev set, which would have made the comparison unfair.
- `temperature` is not accepted on Sonnet 5.5, so runs are not deterministic. The result cache provides reproducibility.
- Comments average 3.05 characters per token.

**Do not use Llama-3.3-70B as a reader.** DOCKET used it to produce its labels.

**Same-family limitation:** with Claude only, the two readers share blind spots, and the judge and the verifier are Claude models too. Mitigation: different tiers, clean-context checks, and 35 hand labels.

### Cost controls

- Sample dockets whose full reading would cost more than $3, and read one copy of each form letter.
- Cap each comment at 160,000 characters, read in parts of 32,000, with the commenter's own letter before exhibits.
- Prompt caching for shared instructions; the Batch API wherever nobody is waiting.
- Cache results by content hash, so reruns and second reports on the same docket are free.
- Print a projected cost before every run, and enforce a hard limit per budget bucket.

**Budget: $65 in total.** The ledger records $69.64 because it counts about 14% more than the console bills; the limits were raised to match.

| Bucket | Recorded | Covers |
|---|---|---|
| Development | $16.17 | Prompt and design work, grouping and report trials |
| Evaluation | $19.74 | Reader stage on 17 dockets, the judge, the reference, Opus faithfulness check. Planned at $10 |
| Featured | $31.74 | Four featured dockets, the ICE slice tests and the full ICE run |
| Live | $1.99 | A full read of the ICE short comments, to check sampling |

### Batch or regular API

| Work | API | Why |
|---|---|---|
| Evaluation, featured dockets, the ICE run | Batch | Half price, and nobody is waiting |
| Prompt development on a few comments | Regular | Fast feedback |
| Live demo runs, if offered | Regular | A viewer is watching |

### Orchestration

LangGraph was planned for parallel fan-out, checkpoints and a live event stream. It was not needed: `scripts/run_docket.py` runs the steps in order, every call is cached, a submitted batch is collected rather than resubmitted after a crash, and every bucket has a hard limit. That covered every run, including a network outage in the middle of a 15,000-call batch.

### Running it

```bash
python scripts/run_docket.py FWS-R1-ES-2007-0024 --name featured --bucket featured          # finished-rule report
python scripts/run_docket.py FWS-R1-ES-2007-0024 --name featured --bucket featured --open   # as if the rule were open
python scripts/run_docket.py ICEB-2025-0001 --name ice --bucket featured --assign-model haiku --strata 10 --embed-model gemma
```

Main options: `--mode batch|live`, `--threshold` (sampling above this projected cost), `--sample` (short comments read), `--assign-model sonnet|haiku`, `--strata` and `--embed-model` (spread the sample over embedding groups), `--recluster`, `--dry-run`.

## 7. Data

- **Mirrulations** (all text): a public mirror of Regulations.gov on AWS with comment JSON, extracted attachment text, and proposed and final rules as HTML. No account or rate limit.
- **DOCKET** (evaluation labels): provisions, form-letter clusters and commenter labels for 558 benchmark dockets, on Hugging Face. Its public release holds only a sample of the raw text and not the agency responses, so text comes from Mirrulations. The two join on the Regulations.gov document ID.
- **Regulations.gov API:** planned as a fallback for dockets too new for the mirror; not needed so far.

**Splits** (lists in `configs/dockets/`)

- **Dev:** 5 small dockets with 75 comments (`dev_small.txt`), where all prompt tuning happens, plus 2 dockets of 140 comments each (`scale_small.txt`).
- **Evaluation:** 17 dockets with 959 comments and 1,235 scored reference points (`eval_mixed.txt`): 8 small (8 to 40 comments), 6 medium (41 to 99) and 3 large (100 or more, up to 252). Drawn at random with a fixed seed inside each size group, at most two dockets per agency per group.
- **Featured:** FWS-R1-ES-2007-0024 (Hawaiian hawk delisting, 140 comments), APHIS-2020-0101 (140), AMS-NOP-19-0106 (60), EPA-HQ-OAR-2022-0430 (102), and ICEB-2025-0001 (ending "duration of status" for international students, 21,947 comments, sampled).

**Checked on 2 December 2026:** all 425 benchmark dockets with 5 to 100 comment clusters are in Mirrulations, and 424 have at least 90% of DOCKET's comment IDs. Of those, 256 also have a final rule with signs of a response-to-comments section. Only 10 of the 256 have 100 or more comments, which limits how many large dockets can be evaluated.

## 8. Evaluation

Small by design. The aim is to show sound measurement, not to support published claims. Full results are in RESULTS.md.

### Reference

The agency's own summaries of comments in the final rule's response-to-comments section, extracted by sentence ID so the wording stays the agency's. This is human-written text, and it is the only reference used.

### Results (17 held-out dockets)

| Size group | Dockets | Reference points | Single call | Sonnet reader | Both readers |
|---|---|---|---|---|---|
| Small (8 to 40 comments) | 8 | 221 | 78.7% | 82.4% | 85.5% |
| Medium (41 to 99) | 6 | 306 | 79.7% | 88.9% | 91.8% |
| Large (100 or more) | 3 | 708 | 60.5% | 87.0% | 90.0% |
| All | 17 | 1,235 | 68.5% | 86.6% | 89.6% |

The baseline must get the same text as the readers: held to 32,000 characters per comment while the readers got 160,000, it looked 30 points worse on one dev docket for that reason alone.

### What is measured

| Measure | Result |
|---|---|
| Recall of the agency's points (headline) | Above, by docket size |
| Faithfulness of claims, on 602 sampled claims checked by Opus | About 1 in 20 misreports the commenter, for both methods; 2 invented |
| Grouping: claims the agency answered together kept together, and apart kept apart | 89% together and 96% apart by argument on the development set |
| Report coverage: chosen arguments and points cited | All of them, in all nine current reports |
| Sampling: estimates of a 1,000-comment sample against a full read of 15,817 | Stance within half a point; counts within about a fifth above 100 commenters |
| Cost | Per step and docket, from the ledger |
| Injection success, review load, group balance | Not measured |

Quotes need no accuracy metric: they are rebuilt from sentence IDs, so they are verbatim by construction.

**Hand labels (35 items):** 15 claim pairs for the match judge (agreed on 14) and 20 claims for the verifier (Opus agreed on 17), labelled without seeing the models' answers.

### Limits to state in the README

- Seventeen dockets support "on 17 dockets reading comment by comment recovered X% against Y% for a single call", not a claim of significance. Only three are large, and one docket was sampled.
- Recall measures coverage. Faithfulness was checked on a sample of 600 claims by one verifier model.
- The single call ran at default effort and the readers at low effort.
- The reference covers only comments the agency chose to answer, extracted by an LLM.
- The judge and the verifier are Claude models grading Claude output.
- Grouping is scored against how the agency grouped its answers.
- The reports have been read, not rated by people.
- Comments are read up to 160,000 characters.

## 9. Demo

A web app, hosted as a Hugging Face Space.

- **Featured dockets:** five finished reports that load instantly: four of 60 to 140 comments (each as a finished and an open rule) and ICEB-2025-0001 with 21,947 comments.
- **For each report:** "At a glance", the sections with the count and sources of every statement, the overall sentiment beside the counted stances, what the agency answered, every argument with its points and a quote, and how the docket was read (sampled or in full).
- **Live runs:** optional. $0.61 is left in the live bucket, enough for one or two runs on a small docket. If offered: an access code, one run at a time and a per-run cost cap.
- **Evaluation page:** the results tables, with the limits stated.

## 10. Plan

| Week | Planned | Status |
|---|---|---|
| 1 | Data and account checks, loaders, reference extraction | Done |
| 2 | Readers, merge, baseline, judge, hand labels | Done, with the evaluation on 17 dockets |
| 3 | Form letters, grouping, verifier, writer, report check | Grouping, writer and code checks done; verifier used for measurement |
| 4 | LangGraph, failure handling, coverage agent, disagreement flags, live mode | Failure handling done; the rest dropped |
| 5 | Evaluation of later stages, injection test, demo | Sampling, very large dockets and the five reports done instead |
| 6 | Deploy, README, buffer | Next: the demo app, then the README |

## 11. Risks and mitigations

| Risk | What happened or what guards against it |
|---|---|
| Costs run above the estimates | They did: the evaluation cost $19.74 against $10, and the ICE run's projection left out its settings. Every bucket has a hard limit, which stopped the ICE run before a step it could not afford |
| The budget runs out before the demo | It nearly has. The five reports are done and cached; the demo needs no API calls to show them |
| Long attachments exhaust the budget | Cap of 160,000 characters per comment, letter first; truncation is reported |
| A docket too large to read | Sampling above $3 projected, with uncertain counts shown as ranges or sizes |
| A model's answer runs past its output limit | Inputs are split in halves, then quarters; failures are reported, never silent |
| Prompt injection through comments | Data-block isolation and schema-constrained outputs. Not measured with planted attacks |
| A live run fails in front of a viewer | The finished reports are the default view; live runs are optional |
| DOCKET has no stated license | Only its labels are used, and none are redistributed. Ask the authors before publishing anything derived from them |
| Scope creep | The larger design is written down as future work, not built |

## 12. Future work

The design below was planned in full and then set aside to keep this a project, not a paper. The complete write-up is kept in `PROPOSAL_full_scope.md` and `IMPLEMENTATION_PLAN_full_scope.md`.

| Extension | What it adds |
|---|---|
| 74-docket test set and paired bootstrap statistics | Differences that can be called significant |
| The verifier in the pipeline: a cheap model screens, Opus confirms | Fewer misreported claims in reports |
| A coverage agent, against a fixed re-read control | Whether an agent finds what the readers missed, better than a second pass |
| Haiku-twice control | Whether the second reader helps as a different model or only as a second sample |
| Readers at default effort | Whether low effort holds the readers back, as it did the single call |
| Embedding shortlist for the judge | Removes a blind spot in scoring |
| Reader-disagreement flags and a review list | Routes uncertain comments to a person |
| An injection test with planted comments | Measures robustness to untrusted input |
| More sampled dockets, including an open rule (ICEB-2026-0100, 9,244 comments) | Whether sampling holds beyond one docket |
| Group recall by pipeline stage, and the occupation-swap test | Tested fairness claims |
| A non-Claude second reader | Measures the same-family blind spot |
| 100 hand labels, and people rating report statements | A proper check of the judge and the reports |
| A short paper | Depends on all of the above |

## 13. Repo layout

```
public-comment-analyzer/
  pca/         schemas.py, text.py, llm.py, store.py, prompts.py, budgets.py, embed.py, baselines.py
               data/        mirrulations.py, docket_labels.py, assemble.py
               steps/       sampling.py, forms.py, reader.py, merge.py, cluster.py, agency.py,
                            writer.py, report_check.py, verifier.py
               evaluation/  reference.py, judge.py, grouping.py, full_sample.py, sizes.py
  configs/     dockets/
  prompts/     one file per prompt
  scripts/     run_docket.py (the pipeline), evaluation, sampling checks, data checks
  tests/
  PROPOSAL.md
  IMPLEMENTATION_PLAN.md
  RESULTS.md
  EXPERIMENTS.md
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
