# Experiment log

*A running record of what was tried, what came out, and what was decided. Newest entries at the bottom. `RESULTS.md` holds the current results; this file holds the path to them, including the dead ends.*

**How to use it.** Add an entry after every run that informs a decision: the question, what was run, the numbers, the decision, the cost. Keep the numbers even when the idea is dropped.

**What is and is not saved.** Every model reply and its cost is in `.cache/pca.db`. The files under `data/runs/<list>/` hold only the latest run for each docket list, so the tables below are the only record of earlier runs. Prompts were edited in place and the project is not under version control, so the exact code behind entries 1 to 16 cannot be checked out again. Committing after each experiment would fix that from here on.

All runs are from 2 December 2026. "Dev set" is the five small dockets in `dev_small.txt` (75 comments, 141 scored reference points) unless stated. Recall is pooled over reference points.

## Summary

| # | Question | Outcome | Decision |
|---|---|---|---|
| 1 | Can Haiku build the reference from the final rule? | Yes, after splitting passages into single points | Haiku builds the reference |
| 2 | Is the first recall comparison fair? | No. Near-duplicate claims crowded the judge's shortlist | Shortlist drawn per configuration |
| 3 | How should two readers be merged? | Replacing coarse claims with finer ones lost matches | Keep every Sonnet claim, drop exact-evidence duplicates |
| 4 | Was the single call held back by low effort, or by the model? | Effort: about 10 points. Opus: no better than Sonnet | Baseline at default effort, no Opus |
| 5 | Should the second reader be a second Sonnet? | No gain over Haiku, 17 times the cost | Keep Haiku |
| 6 | Why are 45 reference points matched by nothing? | One 1.43-million-character comment, read only to 32,000 | Letter first, read in parts, cap 160,000 |
| 7 | Is the baseline given the same text? | It was not. With the same text it ties the readers on small dockets | Baseline always gets the same text |
| 8 | Does the single call hold up at 140 comments? | No: 72% against 92% | Evaluate across docket sizes |
| 9 | Held-out evaluation, 17 dockets | Gap of 7, 12 and 30 points by size | Headline result |
| 10 | Can a verifier tell which claims are faithful? | Unsupported: almost none. "Partial": unreliable | Four labels, give the rule's title |
| 11 | Do two verifier models agree on "overstated"? | No | Ask a person |
| 12 | Hand labels: judge and verifier | Judge 14 of 15. Verifiers far stricter than the person | Judge kept. Try other verifiers |
| 13 | Does a stronger model or a new prompt fix the verifier? | Opus 17 of 20. Others 12 or 13 | Opus verifies, on samples |
| 14 | How faithful are the claims? | About 1 in 20 misreports, for both methods | Recall result stands. No repair loop |
| 15 | Clustering, first design | Splits one position across many arguments | Ask for coarser arguments |
| 16 | Clustering, coarser arguments | A fifth of claims fit nothing | Points first, then arguments |
| 17 | Clustering, points then arguments | Every claim placed. Kept together 89%, kept apart 96% | Adopted |
| 18 | Report writer and check, first version | Reads well, but counts came from whole arguments and overstated | Let statements cite points |
| 19 | Report writer, statements cite points | 170 statements, 4 removed by the checks, counts match what is cited | Adopted |
| 20 | Clustering on two 140-comment dockets (topic split) | Every claim placed, but one position repeated in each topic | Join arguments across topics |
| 21 | Joining arguments across topics | One position is one argument again. On a one-sided docket that argument is huge | Adopted; the detail lives at the point level |
| 22 | Shortening the report by combining statements | Two attempts made it longer, and a new check deleted good statements | Stop tuning. Keep the complete version; "At a glance" is the short read |
| 23 | Writer styles side by side: selective and complete | Selective is a third shorter but leaves out a fifth of the agency points the readers found | Superseded by 24 |
| 24 | Selective writer with an explicit test for single-commenter arguments, public audience | Every argument came in: 93 of 93. Selective is now as complete as complete, at 9,219 words against 10,029 | Keep the test. Small dockets cannot be shortened by a content rule |
| 25 | Finished rules: sections limited to widely made or answered arguments; sentiment label added | 76 of 139 arguments, but only 8% fewer words. The length is in single-comment points inside widely made arguments | Apply the same rule to points (entry 26) |
| 26 | Finished rules: the rule applied to points as well | Sections 29% shorter (5,301 to 3,772 words). Two widely made arguments lost their only statement to the check | Adopted. The lost arguments led to entry 27 |
| 27 | Review of the statements the model check removed | 12 of 1,121 removed. Of 9 examined, 3 looked right and 6 were wrong or borderline | Model check off by default. Code checks stay |
| 28 | Open-rule report with judgement on single commenters; first reports on two 140-comment dockets | Open: 44 of 93 single-commenter arguments kept, 88% of agency points carried. Large: sentiment right on both, but two overview statements merged opposing sides and one showed 96 comments for a view about 6 held | Fix the merged statements (prompt rule and code check) |
| 29 | Rerun with one side per statement | No statement cites both sides; the hawk overview gives the support view its own line (5 comments). The open-rule writer kept 34 of 34 single-commenter arguments in CMS, against 8 of 34 one run earlier | Fix adopted. Open-rule judgement is not stable from run to run |
| 30 | Open rules with the point rule; writer prompt cleaned | Every chosen argument and point covered, nothing removed, no statement on both sides. Open reports 786 to 1,396 words. "At a glance" ran past six statements in 6 of 14 reports | Adopted. "At a glance" left uncapped for now |
| 31 | Sampling large dockets: tested on dockets read in full, then projected for two ICE dockets | Points from organisations' letters survive; points made only in short individual comments are the weak spot. Both ICE dockets project well over the remaining budget, mostly from clustering | Pending: cut the cost or drop the ICE dockets |
| 32 | Clustering a 500-comment slice of ICEB-2025-0001, current settings against cheap ones | Cheap settings cost 59% less but left 4.4% of claims unplaced (0.5% now). A full run would still take about $20 of the $22 left | Pending; recommended not to run the full docket |
| 33 | Listing points from the whole docket, without topics, on the two 140-comment dockets | As good or better on both, and much better on the hawk docket (kept apart by argument 69.5% to 98.2%); about 40% cheaper; points are coarser | Adopted: no topics up to 1,100 claims |
| 34 | The slice again, cheap settings with piles of about 1,000 claims | About $0.65 against $0.98 (small piles) and $2.41 (current); kept apart by argument 96.6%, but 6.2% of claims unplaced | Pending |
| 35 | The four featured dockets, finished and open reports, with the current pipeline | Sentiment right on all four, including the first "neutral". One clustering call failed silently, and the `--open` run clustered again, so the EPA finished report no longer matched its arguments file. EPA's clustering is fragmented (263 arguments) | Retry failed calls, warn when any still fail, reuse arguments; piles of about 1,000 claims for split dockets |
| 36 | Stratified sampling with three embedding models, on samples of 15 to 34 comments | No variant clearly better than random | Random stays the default |
| 37 | The featured dockets after the fixes | No failed calls; arguments reused across reports; EPA sentiment moved from neutral to against on the same counts; "A commenter said" over many comments | Counts fix the opening; counted stances shown with the sentiment |
| 38 | Piles by embedding on the ICE slice; why EPA has many arguments | Embedding piles mix issues (kept apart 80.8% against 96.6%). EPA's arguments are mostly single-company requests | Keep topics |
| 39 | Sampling checked at full scale on ICEB-2025-0001 | Stance within half a point; counts good above 100 short commenters, rough below 20. Gemma groups sharpen only the largest counts | Random by default; ranges or sizes for uncertain counts |
| 40 | The full ICEB-2025-0001 run | $19.08; a projection off by the settings left out; 883 claims lost to a listing cut off four times; joining ran 25 steps | Report kept; fixes for cut-off calls and the joining loop |
| 41 | The ICE report's largest section was missing | A writing call with 576 points was cut off. Written in parts, the report covered everything in 18,287 words | Answered points need 1% of comments on large dockets: 4,308 words, 25 of 25 arguments |

## Entries

### 1. Building the reference from the final rule

- **Question.** Can a cheap model find the agency's summaries of comments in a final rule?
- **Run.** Haiku 5.5 over the final rules of the five dev dockets, marking sentence numbers.
- **Result.** First attempt: 88 items, many holding several points each. After changing the output to a list of points per passage: 88 passages, 149 points, one misplaced sentence in 88 passages.
- **Decision.** Haiku builds the reference. Each point records who raised it; only points from the public or with no stated source are scored. Cost about $0.03.

### 2. First recall comparison, and the shortlist

- **Question.** Do the per-comment readers beat one call over the docket?
- **Run.** Haiku and Sonnet readers, and a single Sonnet call at low effort. One shortlist of the 12 most similar claims per reference point, drawn from all configurations together.
- **Result.** Near-identical claims from different configurations filled the shortlist and pushed other configurations' claims out, so the comparison was biased. After drawing six per configuration: single call 55.3%, Haiku reader 61.7%, Sonnet reader 66.0%, both readers 65.2%.
- **Decision.** Shortlist per configuration. The reader prompt was also changed here to judge stance toward the proposal, not the status quo.

### 3. Merge rule

- **Question.** Why did both readers score below Sonnet alone?
- **Run.** Four merge rules replayed on the same judgments, at no cost.
- **Result.** Sonnet only 66.0% (375 claims). Keep the finer reading, the rule then in use, 65.2% (440). Keep everything except exact-evidence duplicates 67.4% (597). Keep everything 69.5% (770).
- **Decision.** Keep every Sonnet claim and add each Haiku claim that cites a different set of sentences. The second reader was worth about 1.4 points here.

### 4. Effort and model strength for the single call

- **Question.** Was the baseline weak because of its settings?
- **Run.** Single call at low effort, at default effort, and with Opus 5.5.
- **Result.** Low effort 53.9% ($0.23). Default effort 63.8% ($0.25). Opus 61.7% ($0.50). Readers in the same run: Haiku 61.0%, Sonnet 63.1%, both 64.5%.
- **Decision.** The baseline runs at default effort. Opus is not used for it.
- **Side finding.** The Sonnet reader's claims had not changed, yet its score moved from 93 matched points to 89, because the judge's candidate list had changed.

### 5. A second Sonnet as the second reader

- **Question.** Would two readers of equal strength do better than Sonnet plus Haiku?
- **Run.** A second Sonnet reader with a provision-first prompt (`prompts/reader_provisions.md`), merged with the first.
- **Result.** Sonnet plus Haiku matched 90 of 141 points, two Sonnets 92. Claims found by only one reader: 36 of 597 against 13 of 510. 219 of the second Sonnet's 354 claims cited exactly the same sentences as the first. Second reader cost: $0.02 against $0.34.
- **Decision.** Keep Haiku. It is the more independent second opinion.
- **Side finding.** Scores of unchanged configurations fell again as the judge's list grew (Haiku reader 86 to 78 points). Led to entry 6's judge change.

### 6. Long comments

- **Question.** Why were 45 of 141 reference points matched by no method?
- **Run.** Inspection, then a rebuild. 35 of the 45 were in one docket and traced to one comment: 1.43 million characters in 12 attachments, with the commenter's letter last. The 32,000-character cap kept only exhibits.
- **Change.** Attachments ordered so the commenter's own documents come first. Comments read in parts of 32,000 characters, up to 160,000. Judge changed to one call per source of claims.
- **Result.** Single call (still capped at 32,000) 66.0%. Haiku reader 74.5%. Sonnet reader 80.9%. Both readers 82.3%. On the long-comment docket: 50.7%, 66.7%, 77.3%, 80.0%. On the other four dockets every method was between 83% and 85%. Points matched by nothing fell to 21. Cost $0.80.
- **Decision.** Letter first, parts, cap of 160,000 characters.

### 7. The same text for the baseline

- **Question.** Was the gap in entry 6 the method, or the text each method saw?
- **Run.** The single call given the same 160,000 characters per comment.
- **Result.** 83.7% overall and 84.0% on the long-comment docket, level with both readers at 82.3%.
- **Decision.** The baseline always gets the same text. On small dockets one call is as good as the readers. Cost about $0.25.

### 8. Scale test

- **Question.** Does the single call keep up on larger dockets?
- **Run.** Two dockets of 140 comments each (`scale_small.txt`, 61 scored points).
- **Result.** Single call 72.1%, Haiku reader 78.7%, Sonnet reader 85.2%, both readers 91.8%. The single call wrote 1.8 claims per comment against 4.0 for the Sonnet reader, with output room to spare. Both prompts fitted in one call (about 127,000 and 133,000 tokens).
- **Decision.** The evaluation set must cover docket sizes. Cost $1.47.

### 9. Held-out evaluation

- **Run.** 17 dockets drawn at random within three size groups (`eval_mixed.txt`), 959 comments, 1,235 scored points.
- **Result.** Small: single call 78.7%, both readers 85.5%. Medium: 79.7%, 91.8%. Large: 60.5%, 90.0%. All: 68.5%, 89.6%. Both readers beat the single call on 13 dockets, tied on 3, lost on 1.
- **Decision.** This is the headline result. Full tables in `RESULTS.md`. Cost $17.79.

### 10. Verifier, first version

- **Question.** Do the claims hold up against the sentences they cite?
- **Run.** Sonnet and Haiku verifiers on 950 dev claims, three labels: supported, partial, unsupported.
- **Result.** Unsupported: 2 claims by Sonnet, 3 by Haiku. Partial: about a quarter of all claims. The two agreed on 72% of claims and ranked the methods in opposite order. "Partial" mixed three things: naming the rule, evidence in the next sentence, and a real misreport.
- **Decision.** Tell the verifier the rule's title, and split partial into "citation" and "overstated". Cost $0.48.

### 11. Verifier, four labels

- **Run.** Same 950 claims, both models.
- **Result.** Unsupported still near zero. Overstated: Sonnet 12.7% for the single call and 18.8% for both readers; Haiku 12.7% and 9.3%. Sonnet flagged 166 claims, Haiku 105, both 49.
- **Decision.** The models disagree on where "overstated" begins, so ask a person. Cost $0.49.

### 12. Hand labels

- **Run.** 20 claims for the verifier and 15 pairs for the judge, labelled with the models' answers hidden.
- **Result.** Judge: same label on 12 of 15, and agreement on same against not-same on 14 of 15. Verifier: the person marked 18 supported, 1 citation, 1 overstated. Sonnet matched on 10 of 20 and Haiku on 8.
- **Caveat.** 12 of the judge pairs and 8 of the verifier claims were talked through before labelling.
- **Decision.** The judge's prompt is left alone. Neither verifier is usable as a filter.

### 13. Verifier models and prompts against the labels

- **Run.** Haiku, Sonnet at low and default effort, and Opus, each with the current prompt and a rewritten one, on the 20 labelled claims.
- **Result.** Same label as the person, current prompt then rewritten: Haiku 9 and 13, Sonnet low effort 12 and 13, Sonnet default effort 12 and 13, Opus 17 and 17. Opus's two flags were both arguable. One claim was missed by seven of the eight variants.
- **Decision.** Opus is the verifier, used on samples because of its cost. For the pipeline: a cheap model screens, Opus checks what it flags (not built). Cost $0.64.

### 14. How faithful are the claims?

- **Run.** Opus on a random sample of 600 claims from the evaluation set, 100 per method per size group.
- **Result.** Claims that misreport the commenter: single call 4.5% (plus or minus 2.5), both readers 6.0% (plus or minus 3.0). Unsupported: 2 of 602.
- **Decision.** The readers' extra claims are not less faithful, so the recall result stands. No repair loop. Cost $1.75.

### 15. Clustering, first design

- **Question.** Can claims be grouped into the distinct arguments made?
- **Run.** Sonnet lists the arguments in a pile of claims, Haiku assigns each claim to one. Dockets over 150 claims split into topics first.
- **Check.** Pairs of claims the judge matched to the same agency point should share an argument; pairs matched to different points should not.
- **Result.** 721 claims became 307 arguments. 1.2% of claims fitted none. Kept apart 99.6%. Kept together 50.7%. One docket's 247 claims were cut into 21 topics. Some arguments had the wrong stance.
- **Decision.** Ask for arguments by position with reasons listed; take stance from the claims; fewer, larger topics. Cost $0.51.

### 16. Clustering, coarser arguments

- **Result.** 121 arguments. Kept together 58.5%, kept apart 97.3%. But 20.4% of claims fitted no argument, and Haiku filed some claims under arguments they do not make.
- **Decision.** Separate the two jobs: list fine-grained points, assign claims to points with Sonnet, then group the points into arguments. Cost $0.31.

### 17. Clustering, points then arguments

- **Run.** Sonnet lists the specific points in a pile of claims, Sonnet assigns each claim to a point, then Sonnet groups the points into arguments by position. Topics only above 300 claims, so none of the dev dockets was split.
- **Result.** 721 claims became 288 points in 139 arguments. No claim was left unplaced.

| Level | Kept together (229 pairs) | Kept apart (6,831 pairs) |
|---|---|---|
| Points | 60.3% | 99.5% |
| Arguments | 88.6% | 96.3% |

- **Reading the output.** In the FAA docket, 62 of 86 claims sit under one argument, "support adopting the rule", with 24 points beneath it ordered by how many comments make them. That reads well. It also explains the one weak number: in that docket only 38% of should-be-apart pairs are apart at the argument level, because the agency answers several of those supporting points separately. They stay separate at the point level.
- **Decision.** Adopted. An argument is a position; the points under it carry the detail.
- **Cost.** $0.88 live for 721 claims, of which $0.30 is Sonnet assigning claims to points. That is about $1.20 per 1,000 claims live, or half that in batch. Haiku would cut the assignment cost to almost nothing but placed claims loosely in entry 16.
- **Not yet tested.** A docket large enough to be split into topics.

### 18. Report writer and check, first version

- **Run.** Sonnet writes an overview and sections from each dev docket's arguments, citing argument numbers. Code adds counts. A code check and a clean-context model check remove unsupported statements.
- **Result.** 142 statements, 2 removed. The writing was plain and specific. But a statement about one point showed the count of the whole argument: "the authorization process has lost its value (16 comments)" when 3 comments made that point. Also 19 statements said "Commenters" with one comment behind them, and "some asked" slipped past the quantity check.
- **Decision.** Statements cite points as well as arguments, and the count comes from exactly what is cited. The writer is told when a source is a single commenter. The quantity check also catches "some asked". Cost $0.43.

### 19. Report writer, statements cite points

- **Result.** 170 statements kept, 143 of them citing points. 4 removed: 1 by the code check, 3 by the model check. Of 66 statements with one comment behind them, 65 say "A commenter". Summaries run 1,000 to 1,500 words per docket.
- **Known gap.** A reader's misreading of one sentence (item 16 of the hand labels) passes through clustering into the report. The report check cannot see it, because the statement matches its argument. The screen-and-confirm verifier is meant to catch such claims before clustering and is not wired in yet.
- **Decision.** Adopted. Cost $0.48.

### 20. Clustering on larger dockets

- **Question.** Does the topic split work? No dev docket was large enough to trigger it.
- **Run.** The two 140-comment dockets (`scale_small.txt`): 686 and 1,016 claims, split into 5 and 9 topics.
- **Result.** Claims left unplaced: 0 and 5. On the first docket the grouping matched the agency well (kept together 32 of 34, kept apart 97%). On the second, kept together was only 58 of 131, and 39 of those pairs sat in different topics. Nearly every commenter there opposed the rule, and each topic produced its own "oppose delisting" argument, one per kind of reason, so the same position appeared five times with its supporters split (118, 48, 39, 35 and 30 comments).
- **Decision.** Topics stay as a way to keep each listing call small, but they are no longer a level above arguments. A sixth round joins arguments that take the same position in different topics, and each point records the topic it came from. Cost $0.75 in batch.

### 21. Joining arguments across topics

- **Run.** A sixth round on the same two dockets: one call per docket groups the per-topic arguments that take the same position. Rounds one to five were cached.
- **Result.**

| Docket | Arguments before, after | Kept together, by argument | Kept apart, by argument | Kept apart, by point |
|---|---|---|---|---|
| APHIS-2020-0101 | 63, 43 | 34 of 34 | 95.6% | 100% |
| FWS-R1-ES-2007-0024 | 59, 37 | 76 of 131 (was 58) | 69.5% (was 95.3%) | 99.8% |

- **Reading it.** In the hawk docket "Oppose delisting" is now one argument: 131 comments, 604 claims, 165 points from 8 topics. That is the true count for the position. It also means most pairs the agency answered separately now share an argument, because the agency answered the reasons one by one and nearly everyone took the same position. No single level matches the agency's grouping on such a docket: points are finer than it, arguments coarser.
- **Decision.** Keep the join. An argument is a position and its count must be right. The content of a one-sided docket is in its points, grouped by topic, and the report has to be written from that level for large dockets (not built yet).

### 22. Shortening the report

- **Question.** Can the sections be shortened by folding one commenter's points into one statement, instead of dropping single-commenter points?
- **Run 1.** The writer was given a tag on single-commenter points and told to combine. A code check removed statements whose "a commenter" or "commenters" did not match the comments behind them.
- **Result 1.** Longer, not shorter: 8,603 words against about 6,400. The writer combined in the opening section but not below it. The new check removed 25 accurate statements in one docket for saying "Commenters" with one comment behind them, leaving 18 of its 41 arguments unmentioned.
- **Run 2.** The check now rewords "Commenters said" to "A commenter said" instead of removing. The writer got explicit rules for how many statements each argument should get.
- **Result 2.** Longer again: 9,710 words, 274 statements. But complete and clean: 138 of 139 arguments cited, 4 statements removed, no singular or plural mismatches left.
- **Decision.** Stop tuning. Length follows the number of points, and the writer lists them faithfully. Keep the complete version, with "At a glance" as the short read and the arguments in a separate file. Cost of the two runs: about $0.95.

### 23. Writer styles side by side

- **Question.** Is the shorter "selective" report (the run-2 instruction) good enough, or does it leave out things that matter?
- **Run.** Both styles on the five development dockets, with every code fix since run 2 kept: rewording to "A commenter", "At a glance", the separate arguments file, the coverage count. The writer calls were cached; only the check on the selective statements was new.
- **Result.**

| | Selective | Complete |
|---|---|---|
| Words, five reports | 6,763 | 10,029 |
| Statements written, kept | 174, 170 | 278, 274 |
| Arguments from two or more comments cited | 46 of 46 | 45 of 46 |
| Arguments from one comment cited | 40 of 93 | 93 of 93 |
| Agency points found by the readers that the report carries | 93 of 116 (80.2%) | 115 of 116 (99.1%) |

Agency points carried, by docket (selective, complete, of found): APHIS-2013-0055 19, 25 of 25. CMS-2018-0110 1, 13 of 13. EPA-R05-OAR-2021-0536 55, 59 of 60. FAA-2017-0782 9, 9 of 9. FWS-R1-ES-2022-0061 9, 9 of 9.

- **Reading it.** An agency point counts as carried when a claim the judge matched to it sits in an argument that a kept statement cites. The selective writer was told to keep the single-commenter arguments the agency would have to answer, and it picked badly: 23 agency points rest on arguments it left out, 12 of them in the CMS docket, where almost every argument comes from one commenter. In small dockets the agency mostly answers points one commenter made, so "said by more than one" is the wrong filter. On the two dockets with few arguments (12 and 14) the two styles are the same length.
- **Limits.** Five small dockets. The measure was computed with a one-off script from `report_<style>.json`, `arguments.jsonl` and `matches.jsonl`; it is not a column in `run_report.py` yet.
- **Decision.** Superseded by entry 24, after the audience was set to the public. Cost: $0.05.

### 24. An explicit test for single-commenter arguments

- **Question.** The selective writer chose badly which single-commenter arguments to keep (entry 23). Does a stated test fix that, and how much length does it cost?
- **Change.** The audience line now says the public. The sentence "can still be worth a statement if it raises something the agency would have to answer" became: a single-commenter argument gets one statement if it asks for a specific change to the rule, challenges its legal basis, disputes a fact or data the agency relied on, or gives a reason no other argument gives; it is left out only if it expresses general support or opposition without a new reason.
- **Result.** Five development dockets, summary only (the agency section is not counted).

| | Selective before | Selective with the test | Complete |
|---|---|---|---|
| Words | 6,763 | 9,219 | 10,029 |
| Statements written, kept | 174, 170 | 266, 262 | 278, 274 |
| Arguments from two or more comments cited | 46 of 46 | 46 of 46 | 45 of 46 |
| Arguments from one comment cited | 40 of 93 | 93 of 93 | 93 of 93 |
| Agency points found by the readers that the report carries | 93 of 116 | 116 of 116 | 115 of 116 |

- **Reading it.** The writer left out nothing. That is mostly correct and not laziness: 61 of the 93 single-commenter arguments have the stance "modify", and most of the rest dispute a fact or give their own reason. Bare support or opposition from one commenter rarely survives as its own argument, because clustering folds it into a broad one. About five arguments could have been dropped on a strict reading (for example "Welcome conforming definition changes"), and the clause about a new reason, which was added to close a gap in the wording, probably let them in. The one-statement limit held for 87 of 93.
- **Limits.** Five small dockets. On a large docket more single-commenter arguments may be general, so the test may cut more there. Not tried.
- **Decision.** Keep the test. On small dockets the length of the summary follows the number of distinct arguments, and no rule about content shortens it without losing something the agency answered. "At a glance" (about 140 to 220 words) is the short read. Cost: $0.60.

### 25. Finished rules: fewer arguments in the sections, and a sentiment label

- **Question.** For a finished rule, does covering only the arguments made in 2 or more comments and the arguments the agency answered make the summary shorter? And does a model's overall sentiment label look sensible?
- **Change.** Code chooses the arguments from the judge's matches and the writer is told to cover each one. For open rules the single-commenter rule became judgement with a guideline (not run on its own yet). A small call labels the comments in favour, neutral or against. The section listing removed statements was dropped from the report.
- **Result.** Five development dockets, summary without the agency section.

| | Entry 24 (all arguments) | This run |
|---|---|---|
| Arguments in the sections | 139 | 76 (46 widely made, 30 from one comment and answered) |
| Chosen arguments cited | | 76 of 76 |
| Words | 9,219 | 8,442 |
| Statements written, kept | 266, 262 | 232, 232 |

By docket, words before and after: APHIS-2013-0055 2,105 and 2,223. CMS-2018-0110 1,882 and 1,180. EPA-R05-OAR-2021-0536 2,719 and 2,824. FAA-2017-0782 1,222 and 927. FWS-R1-ES-2022-0061 1,291 and 1,288.

- **Reading it.** Dropping 63 arguments saved 8% of the words. Single-commenter arguments were never the bulk: they get one statement each. Of 202 statements in the sections, 163 are about widely made arguments, and 100 of those rest only on points that one comment made. Given fewer arguments, the writer also went further into the points of the ones left, so two dockets grew. The rule has to work on points to shorten anything. Estimate from this run's statements: showing the writer only points made in 2 or more comments or answered by the agency removes 83 of the 218 points and about a third of the words in the sections (5,301 to roughly 3,600).
- **Sentiment.** All five dockets were labelled in favour. The reasons hold up against the counted stances, including the two where most comments ask for changes (APHIS: 8 modify, 1 support, 1 unclear; the model read the changes as technical adjustments that accept the rule). All five agreeing means the label has not been tested on a docket that is against or divided. The hawk docket (131 of 140 comments oppose delisting) is the obvious check.
- **Checks.** No statement removed by code or by the model in this run.
- **Decision.** Apply the rule to points (entry 26). Cost: $0.53.

### 26. Finished rules: the same rule for points

- **Question.** Does listing only the points made in 2 or more comments or answered by the agency shorten the sections as estimated?
- **Change.** Under each chosen argument the writer is shown only those points (135 of 218). A point that was not listed cannot be cited.
- **Result.** Five development dockets.

| | Entry 25 | This run |
|---|---|---|
| Words in the sections | 5,301 | 3,772 |
| Words in the summary, without the agency section | 8,442 | 6,647 |
| Statements written, kept | 232, 232 | 171, 169 |
| Listed points cited | | 131 of 135 |
| Chosen arguments cited | 76 of 76 | 74 of 76 |

Summary words by docket: APHIS-2013-0055 1,675. CMS-2018-0110 908. EPA-R05-OAR-2021-0536 2,033. FAA-2017-0782 884. FWS-R1-ES-2022-0061 1,147.

- **Reading it.** The estimate was about a third and the sections came out 29% shorter. The writer did not fill the space this time: words per statement stayed at 25 to 28. The two chosen arguments that are not cited are both widely made ("Explain the 5% threshold" in APHIS, "Do not restrict opioid and pain medication access" in CMS). In each the writer wrote one statement and the model check removed it for going slightly beyond the cited points. With fewer statements per argument, one removal can now empty an argument.
- **Decision.** Adopted for finished rules. The two lost arguments were traced to wrong removals by the model check (entry 27). Cost: $0.30.

### 27. Is the model check on the report worth keeping?

- **Question.** The clean-context check removed the only statement on two widely made arguments in entry 26. How often are its removals right?
- **What was looked at.** No new run. The statements it removed in the last five report runs, read against the arguments they cite.

| | Count |
|---|---|
| Statements checked in the last five runs | 1,121 |
| Removed by the model check | 12 |
| Removals examined (the other 3 were overwritten) | 9 |
| Looked right | 3 |
| Wrong or borderline | 6 |

- **Reading it.** The three that looked right were in one docket: each statement cited an argument that did not contain what it said. They were judged from the check's reasons, not verified against the sources. The six wrong ones follow a pattern. The check treats the points as the source and discounts the argument's own position line, so a statement that restates the position almost word for word is rejected ("the request is only in the argument title"). It also objected to "Commenters" with one commenter behind a statement, which its prompt says is fine, and in one case its reason says the statement matches and rejects it anyway. Three times a wrong removal took a widely made argument out of a report.
- **Cost.** $1.40 so far, about 38% of what the report step has cost.
- **Decision.** Off by default (`--model-check` turns it on). The code checks stay: a statement must cite something, state no quantity of commenters, and use no number its sources lack. Expected loss: roughly 3 statements in 1,100 with a wrong citation. Rerun from the cache with the check off: 171 statements, all kept, 76 of 76 chosen arguments cited. A corrected prompt for the check was not tried.

### 28. Open rules, and the first large dockets

- **Question.** How does the open-rule report behave with judgement on single-commenter arguments? And how do reports read on the two 140-comment dockets, with "widely made" set to 5% of the comments (7 here)?
- **Run.** The five development dockets with `--no-agency` (written to `report_selective_open.md`), the two scale dockets as finished rules, and the development dockets refreshed as finished rules with every chosen point listed. Model check off.
- **Result, open rules (five development dockets).**

| | Finished-rule report | Open-rule report |
|---|---|---|
| Summary words, without the agency section | 6,835 | 6,952 |
| Arguments from two or more comments cited | 46 of 46 | 46 of 46 |
| Arguments from one comment cited | 30 of 93 (those the agency answered) | 44 of 93 |
| Agency points found by the readers that the report carries | | 102 of 116 (88%) |

By docket, single-commenter arguments kept in the open report and agency points carried: APHIS-2013-0055 10 of 29, 20 of 25. CMS-2018-0110 8 of 34, 4 of 13. EPA-R05-OAR-2021-0536 10 of 12, 60 of 60. FAA-2017-0782 8 of 9, 9 of 9. FWS-R1-ES-2022-0061 8 of 9, 9 of 9.

- **Reading it, open rules.** Where single-commenter arguments are few, the writer keeps nearly all of them. Where there are about 30 (APHIS, CMS), it keeps about a third, and drops many that ask for a specific change, which the guideline says to include. It seems to cap the length itself. In CMS it dropped 9 of the 13 agency points. Overall 88%, between the earlier judgement prompt (80%) and the firm test (100%).
- **Result, large dockets.** APHIS-2020-0101: 1,884 words, 19 of 43 arguments chosen, 44 points listed, sentiment in favour (133 support, 4 oppose, 3 modify). FWS-R1-ES-2007-0024 (hawk): 2,634 words, 13 of 37 arguments, 62 of 293 points, sentiment against (125 oppose, 5 support, 4 modify). Both labels are right. The hawk overview has 8 statements against the prompt's three to six.
- **A new error.** Two overview statements, both on the large dockets, put opposing sides in one statement and cited both. In the hawk report, "Commenters supported delisting because ... which is the opposite of the view that the hawk remains threatened" cited two points of the support argument and one point of the opposing argument, so the count shown was 96 comments, for a view held by about 6. The count is computed correctly from what is cited; the citation is what is wrong. 2 of 492 statements in the current reports cite both a support and an oppose argument. The prompt's rule "put opposing positions next to each other" is the likely cause.
- **Decision.** Fix the merged statements: a prompt rule that each statement gives one side, and a code check that removes a statement citing arguments of opposite stance. Open-rule judgement left as is for now. Cost: $0.49.
- **Fix made.** The writer's rule "put opposing positions next to each other" now says each statement gives one side, never cites a support and an oppose argument together, and puts the opposing position in its own statement right after. The code check removes a statement that cites both sides. Run on the current reports, it catches exactly the 2 statements found above and nothing else.

### 29. One side per statement, and how stable the writer's judgement is

- **Run.** All three report sets again after the one-side rule (entry 28). The writer prompt changed, so every writer call was new.
- **Result.** 547 statements, none citing both a support and an oppose argument, none removed by any check. The hawk overview now has the support view as its own statement: "Commenters supported delisting because the hawk's population has recovered substantially..." with 5 comments (A12.1, A12.2), after seven statements on the opposing side, and before one on requested changes. It has 9 statements against the prompt's three to six.

| Summary words | Entry 28 | This run |
|---|---|---|
| Development, finished rules | 6,835 | 7,417 |
| Development, open rules | 6,952 | 8,354 |
| Scale dockets, finished rules | 4,518 | 4,750 |

Open rules, single-commenter arguments kept, entry 28 and this run: APHIS-2013-0055 10 and 13 of 29. CMS-2018-0110 8 and 34 of 34. EPA-R05-OAR-2021-0536 10 and 10 of 12. FAA-2017-0782 8 and 9 of 9. FWS-R1-ES-2022-0061 8 and 8 of 9.

- **Reading it.** The fix works, and the prompt alone prevented the error; the code check had nothing to remove. The other change is not from the fix. With the same instruction on single commenters, the writer kept 8 of 34 single-commenter arguments in CMS in one run and 34 of 34 in the next. Its judgement on what to include is not stable from run to run, so one run is not enough to compare prompt variants on this.
- **Decision.** Keep the one-side rule and the check. For the open-rule report, a choice that should not change from run to run has to be made in code or with a firm rule, not left to judgement. Cost: $0.77.
- **Then.** Harsh chose to apply the point rule to open rules too: the sections cover only the arguments and points made in at least 5% of the comments (never fewer than 2), chosen in code. Anything one commenter said stays in `report_arguments.md`. On the development set that is 46 of 139 arguments and 58 points. The writer's instruction on single-commenter arguments is no longer used.

### 30. Open rules with the point rule

- **Change.** Open-rule reports cover only the arguments and points made in at least 5% of the comments (never fewer than 2), chosen in code, as finished rules do without the agency half. The unused judgement rule on single commenters was taken out of the writer prompt, so all four report sets were rerun.
- **Result.**

| Report set | Summary words | Statements | Chosen arguments cited | Chosen points cited |
|---|---|---|---|---|
| Development, finished | 7,231 | 189 | 76 of 76 | 134 of 135 |
| Development, open | 5,035 | 121 | 46 of 46 | 58 of 58 |
| Scale, finished | 4,520 | 130 | 32 of 32 | 106 of 106 |
| Scale, open | 2,206 | 58 | 14 of 14 | 33 of 33 |

Open-rule summaries by docket: APHIS-2013-0055 977, CMS-2018-0110 786, EPA-R05-OAR-2021-0536 1,396, FAA-2017-0782 897, FWS-R1-ES-2022-0061 979, APHIS-2020-0101 1,076, FWS-R1-ES-2007-0024 1,130.

- **Reading it.** The writer covered everything it was given and nothing it was not. No statement was removed and none cites both sides. Finished-rule lengths moved little from entry 29 (dev 7,417 to 7,231), as expected from removing a rule that was being overridden. The open reports are now the shortest version so far, and their content no longer depends on the writer's judgement. One thing remains: "At a glance" had more than six statements in 6 of 14 reports (up to 10 in EPA). Splitting opposing sides into their own statements (entry 28) adds lines there.
- **Decision.** Adopted for open rules. "At a glance" is left as it is for now (Harsh, 2 December), with no cap on its statements. Cost: $0.63.

### 31. Sampling large dockets

- **Why.** Harsh wanted two ICE dockets in the demo: ICEB-2025-0001 (ending "duration of status" for students; final rule July 2026; 21,947 comments) and ICEB-2026-0100 (OPT fees; comments closed November 2026, no final rule; 9,244 comments). Reading every comment would cost about $102 and $45 at batch prices, with $29.44 left in total. Grouping identical and near-identical comments (`scripts/count_distinct.py`) saves only 12 to 14%: most commenters wrote their own text.
- **Change.** `pca/steps/sampling.py`. A docket whose full reading would cost more than $3 at batch prices (Harsh's threshold) is read in parts: one copy of each form letter and every comment with an attachment by both readers, every long typed comment (over 3,000 characters) by Haiku, and a random 1,000 short typed comments by Haiku. Each comment read carries the number of comments it stands for; counts resting on the sample are shown as "about". Every docket evaluated so far is under the threshold and is read and reported exactly as before (checked: identical reports from the cache).
- **Test.** `scripts/check_sampling.py`, no model calls: on dockets read in full, draw the sampled plan (30% of short typed comments, at least 15, ten seeds), keep the claims that plan would have produced, and compare with the full run.

| Docket | Comments | Short typed | Sampled | Stance error, points (worst) | Agency points still found | Count error, median (90th pct) |
|---|---|---|---|---|---|---|
| FAA-2017-0141 | 51 | 32 | 15 | 4.2 (17.8) | 78.8% | 33% (67%) |
| AMS-NOP-19-0106 | 60 | 52 | 16 | 6.8 (20.5) | 87.0% | 0% (50%) |
| FDA-2016-N-3818 | 100 | 70 | 21 | 3.0 (10.8) | 99.7% | 0% (0%) |
| CMS-2014-0132 | 252 | 78 | 23 | 2.2 (7.1) | 95.5% | 0% (50%) |
| FWS-R1-ES-2007-0024 | 140 | 114 | 34 | 2.0 (6.2) | 61.9% | 45% (235%) |

Over all five: 93.6% of the agency points still found, stance shares off by 3.6 points on average.

- **Reading it.** Where the agency's points come from organisations' letters, which are read in full, sampling loses almost nothing (FDA, CMS). Where they come from short comments by individuals, it loses many (the hawk docket, 62% at a 30% sample). Stance shares hold even with 15 to 34 comments sampled; with 1,000 they should be within about 3 points. For the ICE dockets the sample is 6% of short comments, so a point made in k short comments is missed with a chance of about 0.94^k: half the time at 10, 14% at 30, 4% at 50.
- **A bug found on the way.** Newer dockets in the mirror name the Federal Register text `_content.html`, not `_content.htm`, so the final rule of ICEB-2025-0001 loaded empty and the docket looked open. Fixed.
- **Projection for the ICE dockets** (batch prices). Claims expected from the rates in our evaluation (attachment comment 20.2 claims with both readers, long typed 8.6 with Haiku, short typed 3.8 with Haiku); clustering from `run_cluster.py`'s rough formula.

| | ICEB-2025-0001 | ICEB-2026-0100 |
|---|---|---|
| Read: form letters (copies read), attachments, long typed, short sample | 532, 749, 2,211, 1,000 | 279, 581, 1,285, 1,000 |
| Reading | $10.15 | $8.69 |
| Claims expected | about 40,000 | about 28,000 |
| Clustering | about $15 | about $10 |
| Matching the agency's points | about $1 to $2 | none (open rule) |

- **Decision.** Pending. Either docket alone would take most of what is left. Clustering, not reading, is now the larger cost, and it grows with the number of claims. Cost: $0 (no model calls).

### 32. Clustering a slice of a very large docket

- **Question.** What does clustering cost per claim on a docket the size of ICEB-2025-0001, and what do cheaper settings lose?
- **Run.** 500 of the comments the sampled plan reads (`run_docket.py --limit 500 --no-report`): read, the final rule's points listed and matched to the claims, then clustered twice. Current settings: Sonnet at default effort for listing and grouping, Sonnet assigning claims to points, up to 25 topics. Cheap settings: low effort, Haiku assigning, up to 60 topics, round 6 in steps.
- **Result.** 5,172 claims from 499 comments, about 10 per comment. The final rule describes 782 points from public comments; the slice's claims match 432 of them.

| | Current | Cheap |
|---|---|---|
| Clustering cost (batch) | $2.41 | $0.98 |
| Topics, points, arguments | 26, 1,132, 118 | 33, 785, 59 |
| Claims left unplaced | 28 (0.5%) | 227 (4.4%) |
| Same-issue pairs kept together, by point / by argument | 32.5% / 76.8% | 32.2% / 65.3% |
| Different-issue pairs kept apart, by point / by argument | 99.6% / 74.6% | 99.6% / 89.2% |

Other costs of the slice: reading $1.30, listing the rule's points $0.04, matching $2.00 (1,564 calls). Total $6.73, charged to the featured bucket.

- **Reading it.** The cheap settings are not simply worse: they make fewer, more distinct arguments, so fewer different issues share one, but fewer same-issue pairs end up together. The clear loss is unplaced claims, mostly from Haiku's assignment: 4.4% of claims count towards nothing. Point-level figures are the same for both.
- **Full run, projected.** At 10 claims per comment the full plan (4,492 comments read) gives about 46,000 claims. Clustering: about $22 at current settings, about $9 cheap. Remaining reading about $8.85, matching about $2, report about $0.50. So about $20 with cheap clustering, against $22.43 left in total.
- **Decision.** Pending. Recommendation: do not run the full docket on this budget, and keep the slice as the record of how sampling and clustering behave at this scale. Cost: $6.73.

### 33. Clustering without topics

- **Question.** The topic split was added on an assumption (see the choices table). Does listing points from the whole docket in one call do as well on the two 140-comment dockets?
- **Run.** `run_cluster.py --split-above 1100 --induce-sample 1100 --tag nosplit`: no topics, points listed from all 686 and 1,016 claims, then the usual assignment and grouping. No round 6. Batch.
- **Result.**

| | APHIS-2020-0101, current | without topics | Hawk, current | without topics |
|---|---|---|---|---|
| Points, arguments | 166, 43 | 60, 30 | 327, 37 | 113, 38 |
| Claims left unplaced | 0 of 686 | 3 | 5 of 1,016 | 7 |
| Largest argument (comments) | 136 | 136 | 131 | 122 |
| Same-issue pairs kept together, by point / by argument | 26 / 34 of 34 | 30 / 30 of 34 | 44 / 76 of 131 | 78 / 84 of 131 |
| Different-issue pairs kept apart, by point / by argument | 100% / 95.6% | 97.3% / 96.0% | 99.8% / 69.5% | 99.4% / 98.2% |

Cost: $0.46 for both dockets (48 calls), against about $0.80 for the current design (entries 20 and 21, about 127 calls). The two listing calls returned about 9,600 output tokens each.

- **Reading it.** On the hawk docket the result is much better at the argument level: the one-sided "oppose delisting" argument no longer absorbs nearly every issue (kept apart 69.5% to 98.2%), and more same-issue pairs end up together at both levels. On APHIS it is about even: four fewer same-issue pairs together by argument, more by point. Points are coarser, about a third as many, so reports would have fewer and broader specifics. A few more claims are left unplaced.
- **Decision.** Adopted (Harsh, 3 December). No topics for dockets up to 1,100 claims, the setting tested (the hawk docket has 1,016); topics, with round 6, above that. Listing calls that show more than 300 claims get an output limit of 21,000 tokens, under the limit for live calls. Cost: $0.46.

### 34. Bigger piles on the slice

- **Question.** Clustering a very large docket costs most in the per-pile calls (listing points, grouping them). Entry 33 showed points can be listed from up to 1,100 claims. Do piles of about 1,000 claims cut the cost on the ICEB-2025-0001 slice, and at what loss?
- **Run.** Same 5,172 claims as entry 32, cheap settings (low effort, Haiku assigning), `--topic-size 1000`: 6 topics instead of 33.
- **Result.**

| | Current (entry 32) | Cheap, small piles (entry 32) | Cheap, big piles |
|---|---|---|---|
| Clustering cost (batch) | $2.41 | $0.98 | about $0.65 |
| Topics, points, arguments | 26, 1,132, 118 | 33, 785, 59 | 6, 212, 55 |
| Claims left unplaced | 0.5% | 4.4% | 6.2% |
| Same-issue pairs kept together, by point / by argument | 32.5% / 76.8% | 32.2% / 65.3% | 50.7% / 61.7% |
| Different-issue pairs kept apart, by point / by argument | 99.6% / 74.6% | 99.6% / 89.2% | 98.7% / 96.6% |

The cost is approximate: the featured run was clustering at the same time and the ledger does not record dockets, so some grouping calls were shared out by timing.

- **Reading it.** Bigger piles make fewer, broader points (212 against 785), so more same-issue pairs share a point and very few different issues share an argument. But more claims fit none of the listed points: 6.2% count towards nothing, against 0.4 to 0.7% in entry 33, where Sonnet assigned claims and listed points at default effort. So the unplaced claims come mostly from the cheap settings, not from the pile size.
- **Full run, projected.** With 500 long typed comments read, about 30,000 claims: clustering about $4, reading $8.58, matching about $2, report about $0.50, so about $15. With Sonnet assigning claims (fewer unplaced), about $3 more.
- **Decision.** Pending. Cost: about $0.65.

### 35. The featured dockets

- **Run.** `run_docket.py` on the four featured dockets (`--name featured`, batch), once as finished rules and once with `--open`. Reading and agency matching came from the cache; clustering and writing were new. Clustering without topics up to 1,100 claims (entry 33), so only the EPA docket was split.
- **Result.**

| Docket | Comments, claims | Arguments, points | Sentiment (counted stances) | Finished report: words, chosen arguments cited | Open report: words, chosen arguments cited |
|---|---|---|---|---|---|
| FWS-R1-ES-2007-0024 (hawk) | 140, 1,016 | 25, 140 | against (125 oppose, 5 support) | 1,972, 14 of 14 | 1,485, 11 of 11 |
| APHIS-2020-0101 | 140, 686 | 32, 72 | in favour (133 support) | 1,317, 19 of 19 | 997, 6 of 6 |
| AMS-NOP-19-0106 | 60, 331 | 34, 88 | against (29 oppose, 22 support) | 1,222, 11 of 11 | 860, 4 of 4 |
| EPA-HQ-OAR-2022-0430 | 102, 1,714 | 263, 638 | neutral (43 modify, 36 oppose, 16 support) | 6,402, 83 of 83 (see below) | 1,998, 15 of 15 |

One statement removed in all eight reports (a quantity word). Cost of both runs about $1.

- **Reading it.** The sentiment labels hold up, and this is the first "neutral": the model read the 43 modify comments on the EPA docket as accepting the rule with changes. On AMS, a divided docket, it chose "against" from the most widely made argument (40 comments) rather than "neutral"; arguable either way.
- **A false alarm, and the bug behind it.** The EPA finished report first appeared to leave out 33 of the 83 arguments code chose for it. It did not: the writer's response cites all of them, and the report regenerated from the cache covers 83 of 83. The finished report had been written against the first run's arguments, and the `--open` run then clustered again and overwrote `arguments.jsonl`. The second clustering differed because one call in the first run had failed: a round-6 join of up to 150 arguments ran out of its 16,000 output tokens (the only failed call in the ledger). The run went on as if that chunk had nothing to join, without a word, and the failure was not cached, so the second run retried it and got a different answer.
- **Second problem.** At 1,714 claims the EPA docket was split into 13 topics of about 150 claims, which gave 638 points and 263 arguments, far more fragmented than the unsplit dockets.
- **Fixes made.** Every failed call is retried once with 21,000 output tokens (still under the limit for live calls); calls that fail twice are reported at the end of the run with a warning that the result is incomplete. Round 6 joins at most 100 arguments per call. `run_cluster.py` records which claims and settings each arguments file was built from, and `run_docket.py` reuses the arguments when they match and nothing failed (`--recluster` forces a new clustering), so a second report on the same docket refers to the same arguments. Split dockets are now cut into piles of about 1,000 claims instead of 150 (Harsh, 3 December), as entries 33 and 34 favoured; this changes only dockets over 1,100 claims. Cost of the runs: about $1.

### 36. Stratified sampling, and three embedding models

- **Run.** `check_sampling.py --lists eval_mixed scale_small --seeds 10 --strata 5 --embed-models minilm gemma harrier`. Random sampling of short typed comments against samples stratified over 5 k-means groups, with groups from three local models: all-MiniLM-L6-v2 (22M parameters, first 256 word pieces), EmbeddingGemma 300M (clustering prompt, 1,024 tokens) and harrier-oss-v1-0.6b (topic instruction, 1,024 tokens). Five dockets with at least 30 short typed comments; 30% of each pool sampled (15 to 34 comments). No API cost.
- **Result.**

| Variant | Agency points kept | Stance error, points | Count error, 90th percentile | Hawk: points kept |
|---|---|---|---|---|
| random | 93.6% | 3.6 | 45% | 61.9% |
| stratified, MiniLM | 94.0% | 3.4 | 50% | 68.4% |
| stratified, Gemma | 93.9% | 3.6 | 42% | 63.5% |
| stratified, Harrier | 93.5% | 3.4 | 40% | 63.0% |

- **Reading it.** No variant is clearly better. The overall differences are a fraction of a point, and per docket they go both ways. The one sizeable gain, MiniLM on the hawk docket (+6.5 points of agency points kept), is not repeated by the two stronger models, which suggests luck in 10 seeds rather than better groups. A better model did not give better strata. One likely reason: with samples of 15 to 34 comments, 5 groups leave only a few comments per group, so stratifying changes little. The real setting samples 1,000, where groups have more room to matter, but no docket that large has been read in full to test against.
- **Decision.** Pending. Random sampling stays the default; stratifying is kept as an option.

### 37. The featured dockets again, after the fixes

- **Run.** Both commands of entry 35 again (finished, then `--open`), with the retry, reuse of arguments and piles of about 1,000 claims. Cost about $1.49.
- **Result.**

| Docket | Arguments, points (entry 35) | Sentiment (entry 35) | Finished report, words (entry 35) | Open report, words (entry 35) |
|---|---|---|---|---|
| FWS-R1-ES-2007-0024 (hawk) | 25, 140 (25, 140) | against (against) | 2,265 (1,972) | 1,485 (1,485) |
| APHIS-2020-0101 | 32, 72 (32, 72) | in favour (in favour) | 1,499 (1,317) | 997 (997) |
| AMS-NOP-19-0106 | 34, 88 (34, 88) | against (against) | 1,541 (1,222) | 860 (860) |
| EPA-HQ-OAR-2022-0430 | 200, 350 (263, 638) | against (neutral) | 5,216 (6,402) | 1,783 (1,998) |

Arguments are counted without the claims that fit none, as the reports count them (first written here with those claims included).

- **Reading it.** No call failed, and every `--open` run reused the arguments of the finished run, so both reports on a docket refer to the same arguments. On EPA, two piles of about 860 claims instead of 13 of about 150 roughly halved the points (638 to 350). There are still 200 arguments, though, so joining arguments across piles leaves many apart. The sentiment label on EPA moved from neutral to against with the new arguments, while the counted stances are unchanged (43 modify, 36 oppose, 16 support): on a divided docket the label is not stable.
- **A wording slip, fixed.** 11 statements opened "A commenter said" over 2, 14 or 19 comments. The writer is told only which points come from one commenter, and for the rest guessed singular from the claims' wording. Code now makes the opening agree with the count ("Commenters said"); the writer's requests are unchanged, so the reports were rewritten from the cache at no cost. A pronoun later in the sentence can still be singular ("Commenters said it does not object").

### 38. Piles by embedding on the slice, and EPA's many arguments

- **Question.** Can a large docket be cut into piles by embedding (MiniLM, k-means, each pile named by Haiku) instead of a model listing topics and Haiku assigning every claim to one (rounds 1 and 2)?
- **Run.** `run_cluster.py` on the ICEB-2025-0001 slice with entry 34's cheap settings (low effort, Haiku assigning, `--topic-size 1000`) and `--piles embed`. Only the piles differ from entry 34's big-pile run. Cost $0.55.
- **Result.**

| | Topics, big piles (entry 34) | Piles by embedding |
|---|---|---|
| Piles, points, arguments | 6, 212, 55 | 5, 170, 34 |
| Claims left unplaced | 6.2% | 6.8% |
| Same-issue pairs kept together, by point / by argument | 50.7% / 61.7% | 39.8% / 70.0% |
| Different-issue pairs kept apart, by point / by argument | 98.7% / 96.6% | 99.0% / 80.8% |

- **Reading it.** Worse. Embeddings place claims by subject, and most of the slice argues one position, so the piles overlap: two of the five were both named "Opposition to ending duration of status", and 24 of the 34 arguments were joined across piles. The arguments came out broad: one in five pairs of claims on different agency points shares an argument, against one in thirty with topics. Same-issue claims share a point less often too. The saving is only rounds 1 and 2, a few cents.
- **EPA's 200 arguments (entry 37).** Not a failure of joining across piles. All three pairs of piles had arguments joined, and the closest unjoined pairs are opposite sides of one issue or different requests. 116 of the 200 arguments come from one comment and 145 hold one point (20 more claims fit no argument): the docket is 102 long technical letters, about 17 claims each, many with requests no one else made. Those appear in the report only when the agency answered them. One weakness noted, not changed: above 100 arguments, round 6 cuts chunks in the same order at every step, so some pairs may never be compared.
- **Decision.** Pending. Recommended: keep topics; leave `--piles embed` as an option that is not used.

### 39. Sampling at full scale, and three embedding models

- **Question.** Entry 36 tested sampling on samples of 15 to 34 comments. Does the real setting, 1,000 of 15,817 short typed comments, give good estimates, and does stratifying by embedding help there?
- **Run.** `read_short.py ICEB-2025-0001 --bucket live`: Haiku read all 15,817 short typed comments (84,530 claims from 15,691 comments; cost $1.99 against $3.27 projected). Then `check_sampling_full.py --embed-models minilm gemma harrier`: 50 samples of 1,000 per variant, random or stratified over 10 k-means groups, compared with the full read. Claims match when their TF-IDF cosine is at least 0.5 and they take the same stance; a claim's support is the number of comments making a matching claim, a stand-in for how many commenters made a point. Embedding took 16 s (MiniLM), 300 s (Gemma) and 776 s (Harrier) on Harsh's laptop.
- **Result.**

| Variant | Stance error, mean (worst) | Covered at support 2-5 / 6-20 / 21-100 / 101+ | Count error, median (90th pct), support 6-20 / 21-100 / 101+ |
|---|---|---|---|
| random | 0.45 (1.76) points | 16.1% / 49.9% / 90.8% / 100% | 76% (239%) / 36% (86%) / 17% (41%) |
| stratified, MiniLM | 0.45 (1.61) | 16.1% / 50.0% / 91.9% / 100% | 76% (217%) / 35% (83%) / 14% (41%) |
| stratified, Gemma | 0.47 (2.47) | 16.1% / 49.7% / 91.4% / 100% | 76% (232%) / 35% (84%) / 10% (39%) |
| stratified, Harrier | 0.49 (2.40) | 16.2% / 49.4% / 90.8% / 100% | 76% (217%) / 35% (82%) / 13% (40%) |

- **Reading it.** Stance shares are very accurate: half a point off on average, under 2.5 points in the worst of 200 samples. Coverage and count error follow what random sampling predicts at a 6.3% rate: a point made in k short comments is caught with chance 1 - 0.937^k (half the time at 10, 96% at 50), and its count rests on about 0.063k sampled comments, so its relative error is about 1/sqrt(0.063k). An "about N" count is good to within about a fifth when 100 or more short commenters make the point, and unreliable below 20. Support here is counted per claim, and a point gathers many claims, so the real counts behind points are larger and their errors smaller than in this table. Points over the report's threshold for widely made (5% of comments, about 1,100 for this docket) are well estimated, so the choice of what a report covers is safe. The weak spot is a point the agency answered that few short commenters made.
- **Stratifying.** No gain from any of the three models: coverage within about one point of random, count errors within a few points, stance error the same or slightly worse. The groups are by subject, and points cut across subjects, so a proportional sample over 10 groups behaves like a random one.
- **A closer look at the largest points.** The one gap in the table, count error at support 101+, holds up sample by sample: over the 50 samples the median error averages 16.7% for random, 14.5% stratified by MiniLM, 12.5% by Harrier and 10.9% by Gemma, and Gemma's sample beats random's for the same seed in 42 of 50 (middle halves 9.3-12.5% against 12.9-19.4%). At support 21 to 100 there is no difference (35 to 36% for all; Gemma better in 28 of 50). So stratifying by Gemma makes the counts of the most widely made points about a third more precise, and does nothing for coverage, for small points or for stance shares.
- **Decision.** Pending. Random sampling is good enough; Gemma would sharpen the headline counts of a sampled docket at no API cost, for a gated model, a 0.6 GB download and about 5 minutes of embedding per 16,000 comments. Consider showing sampled counts with less precision where few sampled comments stand behind them.

### 40. The full ICEB-2025-0001 run

- **Run.** `run_docket.py ICEB-2025-0001 --name ice --bucket featured --strata 10 --embed-model gemma`, in two parts. The first read the sampled docket (749 attachments, 532 form letters and 2,211 long typed comments in full, and 1,000 of 15,817 short typed comments spread over 10 Gemma groups), listed and matched the agency's 782 points, and ran clustering rounds 1 to 3. It stopped before round 4, which with Sonnet assigning 45,293 claims needed $11.87 against $2.51 left. The second part (`--assign-model haiku`) finished with Haiku assigning claims, everything before it from the cache.
- **Cost.** $19.08 in the ledger, roughly: reading $9, matching $2, clustering $7.5 (listing points and grouping and joining arguments, all on Sonnet, most of it; assigning claims on Haiku under $0.60), report $0.40. The breakdown is approximate: the slice test with piles by embedding ran in the same bucket the same morning.
- **Result.** 45,293 claims; 26 topics; 1,985 points in 221 arguments; 9.1% of claims fit no point. Report of 3,768 words, sentiment "against" (about 20,000 of 22,000 comments oppose). Counts carry ranges ("about 3,700 comments, likely 3,400 to 4,000") 38 times and only a size ("a few dozen") 17 times.
- **What went wrong.**
  - The projection: the $15 of entry 34 assumed Haiku assigning and low effort, and the command given left them out; and the docket gave 45,293 claims, not the 30,000 projected. Haiku is priced at a twentieth of Sonnet ($0.10 against $2.00 per million input tokens), so assigning claims is cheap with Haiku and the largest cost with Sonnet.
  - Joining arguments across topics ran in about 25 steps of 3 calls: with more than 100 arguments, the loop goes on while any step joins anything, and every step regroups all the arguments. This is the weakness noted in entry 38, and it cost most of the $3.74.
  - Listing the points of one topic ("Alternative admission-period and extension designs", 883 claims, 2% of the total) failed four times, so its claims are in no argument. The rest of the unplaced claims come from Haiku's looser assignment.
  - A sampled docket's writer requests changed from run to run: counts summed decimal weights over a set, whose order varies between runs, so nearly tied arguments could swap places in what the writer is shown. Fixed (weights summed in a fixed order); 7 of the report's 19 writer calls can no longer be reused.
- **Decision.** The report is kept as it is. Featured has $0.05 left.
- **Fixed afterwards (no API cost; the 883 claims are not recovered).**
  - A call cut off at the largest output limit (21,000 tokens) is no longer asked again unchanged, live or batch; live calls had made up to four identical attempts.
  - A pile whose points cannot be listed is listed in halves (every other claim, so each half spans the pile), and a half that fails in quarters. Points found in two parts are joined into one argument in round 5. Tested with a fake model on AMS-NOP-19-0106: when a call can hold 100 claims, its 331 claims are listed in quarters of 83 and nothing is lost.
  - Joining arguments in steps stops when a step joins fewer than 5% of them, or after 4 steps, and steps after the first deal the arguments out in turn, so arguments that were in different chunks meet.

### 41. The ICE report's largest section was missing

- **Found.** While updating RESULTS.md: the ICE report (entry 40) cited only 46 of the 96 arguments chosen for its body. Arguments joined across topics have no topic, so the 56 chosen arguments of that kind, the most widely made ones, went to one sections call listing 576 points (about 153,000 characters). Its answer was cut off at 16,000 and then 21,000 output tokens, and the section was lost; those arguments appeared only in "At a glance". The four featured reports were not affected (their largest call listed 56 points).
- **Fix.** A sections call lists at most 100 points; a larger topic is written in parts, most widely made first, and an argument with more points than that is spread over several parts. A part that is still cut off is written again in halves, then quarters. Calls within the limits are unchanged: the eight featured reports were rebuilt from the cache with no new calls.
- **Rerun.** `run_report.py` on the ICE docket: 25 calls in the first round, 12 from the cache. Cost $0.30 (projected $0.13).
- **Result.** 96 of 96 chosen arguments cited, 624 of 625 listed points, 487 statements, 2 removed (quantity words). But the report grew from 3,768 to 18,287 words, and 418 of its 487 statements rest on 100 comments or fewer. The body covers every point the agency answered, and here the agency answered 623 points, most raised by a handful of the 22,000 commenters. The rule was set on small dockets, where the agency mostly answers points one or two commenters made. Also, the parts of one argument name their sections independently, so similar headings repeat ("Overall position on the rule", "Overall position", "Overall opposition to the rule").
- **Decision (Harsh, 3 December).** A floor on answered arguments and points: the body covers one the agency answered only if at least 1% of comments made it, rounded down, so every answered one below 200 comments (the featured reports were rebuilt from the cache unchanged) and 219 comments on ICE. Every answer is still in the agency section and `report_agency.md`. On ICE the body goes from 96 arguments and 625 points to 25 and 84, in 3 sections calls instead of 23. Also, a part that holds one argument on its own goes under that argument's title, so the parts of one large argument read as one block.
- **Rerun with the floor.** 4,308 words with the agency section; 97 statements, none removed; 25 of 25 chosen arguments and 84 of 84 listed points cited; no repeated headings. Cost $0.05.

## Choices made without an experiment

| Choice | Why | Open risk |
|---|---|---|
| Word-overlap (TF-IDF) shortlist for the judge, not embeddings | No extra dependency | A match with no shared words is missed. The miss rate is unmeasured |
| Readers at low effort | Cost | Default effort was worth 10 points to the single call and has not been tried on the readers |
| Provisions not used to split claims for clustering | Most claims are tied to no provision (3,189 of 3,434 in the largest docket) | None seen yet |
| Evaluation set rebuilt across sizes after the dev results | Small dockets are where the methods tie | The size groups were chosen after seeing dev data, though the dockets in them were drawn at random and not used before |
| The report is written for the public, for open and finished rules | Harsh's decision, 2 December. The selective style is the default; for a finished rule, code adds "What the agency answered" from the agency points and the judge's matches: the points the agency accepted and the most widely made points (2 or more comments, top 10) it did not accept. Answers are linked to points, not whole arguments, because a wide argument gets several answers. The writer never sees the agency's text | The matches and the accepted or not accepted labels come from models and are not hand-checked. "Agency points carried" cannot grade this section |
| For a finished rule, the sections cover only arguments and points made in 2 or more comments, and those the agency answered (points added after entry 25) | Harsh's decision, 2 December. Code chooses the arguments from the judge's matches (76 of 139 on the dev set) and the writer is told to cover each; it still sees no agency text. "At a glance" and the facts table are unchanged | An answered argument the judge failed to match is left out if one commenter made it. "Agency points carried" no longer measures a finished rule's report, only an open one (`--no-agency`) |
| "Widely made" is 5% of the comments read, and never fewer than 2 | With a fixed bar of 2, the 140-comment hawk docket would list 161 points in its sections; at 5% (7 comments) it lists 62. Dockets of up to 40 comments are unchanged | The share was picked from two large dockets, not tested |
| Points chosen by code are all listed to the writer | The writer's usual limit of 12 points per argument hid 4 chosen points on the dev set and would have hidden 84 of 161 on the hawk docket | A very large argument makes a long prompt and a long section |
| Dockets over 300 claims are split into topics before points are listed | Assumed that one listing call should not see more than 300 claims. Never compared with listing from the whole pile; round 6 was later added to repair a side effect of the split (entries 20, 21) | Tested in entry 33: now used only above 1,100 claims |
| Reference points that bundle several requests are scored as one | Not noticed until the hand labels | Flatters recall slightly for every method. How common it is has not been counted |
| Sampled counts are shown with their uncertainty: "about 1,100 comments, likely 900 to 1,300", or only a size ("a few dozen comments") when the 90% range reaches further than half the estimate | Harsh's decision, 3 December, after entry 39 showed counts resting on few sampled comments are unreliable. The range is the estimate ± 1.645 standard errors, from the weights of the sampled comments behind it. In the arguments file, the kinds of commenter behind an estimated count are named without numbers. Texts shown to a model keep "about N" | The range assumes simple random sampling within each part; it ignores errors in reading and clustering |
| The counted stances are shown beside the sentiment label | Harsh's decision, 3 December, after the EPA label moved from neutral to against with the same counts (entry 37) | The label can still disagree with the counts; the reader now sees both |
| The "complete" report style and the model report check are deleted | Harsh's decision, 3 December. Neither was used: the report is for the public (selective), and the model check's removals were mostly wrong (entry 27). The embedding options (stratified sampling, piles by embedding) are kept though unused (entries 38, 39) | None. The writer's requests are unchanged, so cached reports still match |

## Budget decision, 2 December

With $29.05 spent and $35.95 left, the split was changed: $9 for the remaining build, $10 for four featured demo dockets, $12 for about four live runs, about $5 in reserve. The earlier plan had $32 for the demo (ten live runs). The evaluation cost $19.74 against a planned $10, and clustering costs more per run than assumed. Limits are in `pca/budgets.py`.

## Spend

$69.64 in the ledger after entry 41: development $16.17, evaluation $19.74, featured $31.74, live $1.99. The ledger counts about 14% more than the console bills (RESULTS.md, section 12).
