# Demo app plan

*4 December 2026. A Streamlit app with two parts: a viewer for the finished reports, and a live tool that runs the pipeline on a docket while the visitor watches. Hosted as a Hugging Face Space (Docker, free CPU). The decisions taken are in section 10.*

## 1. What it has to do, and the constraints

- **Viewer.** Show the five finished reports (four featured dockets, finished and open versions, and ICEB-2025-0001) so that anyone can read them, follow any statement back to the arguments and quotes behind it, and see how each docket was read and what it cost. No API calls.
- **Live tool.** Take a docket ID, run the whole pipeline, and show each step as it happens: comments loaded, reading progress, claims found, grouping rounds, the report appearing, cost so far.
- **Money.** $0.61 is left for live runs, so the app cannot pay for visitors' runs. A live run either uses the visitor's own API key, or replays a docket whose calls are already cached, which costs nothing.
- **Hosting.** No GPU, no embeddings at run time, one small CPU machine whose disk is wiped on restart.

## 2. Pages

| Page | Contents |
|---|---|
| Home | What the tool does in three sentences, the pipeline as a diagram, cards for the five dockets (comments, sentiment, words, cost), and links to the other pages |
| Reports | The viewer (section 3) |
| Run it live | The live tool (section 4) |
| How well it works | The headline tables from RESULTS.md (recall by docket size, faithfulness, sampling check, cost), with the limits stated |

Streamlit multipage layout: `app/Home.py` and `app/pages/1_Reports.py`, `2_Run_it_live.py`, `3_How_well_it_works.py`.

## 3. Viewer

### 3.1 Data bundle

A new script, `scripts/export_demo.py`, copies what the viewer needs for each docket from `data/runs/<name>/<docket>/` into `app/data/<docket>/`, and writes `app/data/manifest.json` (title, comments, read in full or sampled, sentiment, counted stances, words, cost, date of the run).

| File | Used for |
|---|---|
| `report_selective.md`, `report_selective_open.md` | The summary, finished and open |
| `report_selective.json`, `report_selective_open.json` | Each statement's sources, for the drill-down |
| `arguments.jsonl` | Arguments and points behind each source |
| `report_arguments.md`, `report_agency.md` | The full lists |
| `plan.json`, `sentiment.json` | How the docket was read; the sentiment label and its reason |

Reader outputs (claims) are not shipped; quotes come from `report_arguments.md`. Size: about 6 MB for the four featured dockets and about 12 MB for ICE, so the bundle fits in the repo without large-file storage.

### 3.2 Layout

- **Sidebar:** docket picker, "finished rule / as if still open" switch (only for dockets with a final rule), and a short "how to read this" note.
- **Tabs:**
  1. **Summary:** the facts table, sentiment with the counted stances, "At a glance" and the sections.
  2. **What the agency answered:** finished rules only.
  3. **All arguments:** every argument with its points and a quote, with a search box and a filter by stance.
  4. **How it was read:** in full or sampled, the four parts of a sampled docket, what the ranges mean, cost.
- **Drill-down (phase 6, after the first deploy):** each statement gets a small button by its citation; clicking it shows the cited arguments and points, how many comments made each, and a quote. Built from `report_selective.json` and `arguments.jsonl`.

### 3.3 Rendering rules

- **Links.** The reports link to each other by file name (`report_arguments.md`). The viewer rewrites those links to switch tabs.
- **Comment text is untrusted.** Quotes are commenters' own words. Streamlit does not render raw HTML in markdown by default, and it stays off. Markdown links and images are shown as plain text, and bare web and email addresses, which Streamlit would otherwise make clickable, are shown as code, so a comment cannot plant a clickable link or an image in the page.
- **Long files.** The ICE arguments file is 1.2 MB. It is shown argument by argument, with search and paging, not as one block.

## 4. Live tool

### 4.1 What the visitor does

1. **Enter a docket ID** (for example `FAA-2017-0782`), or pick "replay a featured docket".
2. **Get a preflight check,** which costs nothing:
   - the docket exists in the mirror, with how many comments and attachments it has;
   - whether it has a final rule;
   - whether it would be sampled;
   - a projected cost range;
   - how much of it is already cached.
3. **Paste an API key** for a docket that isn't cached, or enter the access code to use the owner's key. Neither is needed for a replay.
4. **Press Run,** then watch the steps fill in. The report opens in the viewer layout at the end, with a download button.

### 4.2 Limits on a live run

| Limit | Value (to confirm, section 10) | Why |
|---|---|---|
| Projected cost | at most $2 | Live calls cost twice the batch price: about $1 to $1.50 for 50 comments |
| Sampled dockets | not allowed live | ICEB-2025-0001 cost $19 in batch |
| Hard stop | the run's own budget, checked before every call | The same guard as every script |
| Runs at a time | one; others see "a run is in progress" and can watch it | One small machine, and a visitor's key should not be slowed by another run |
| Run length | stopped after 30 minutes | A stuck run should not hold the lock |

### 4.3 How a run works

- **A separate process.** Streamlit reruns the page on every click, so the pipeline cannot run inside the page. The app starts `run_docket.py` as a child process with `--mode live`, its own run folder (`runs/live/<run_id>/`) and a per-run budget, and returns at once.
- **The key.** The visitor's key goes to the child process as `ANTHROPIC_API_KEY` in its environment and nowhere else: not on disk, not in logs, not in the page's state after the run starts. It is checked first with a free call (listing models), so a bad key fails in a second rather than mid-run.
- **Progress.** The pipeline writes progress events to `runs/live/<run_id>/events.jsonl` (section 5). The page reads that file every two seconds (a Streamlit fragment with `run_every=2`) and redraws the steps. Closing the tab does not stop the run; reopening the page shows it again.
- **The lock.** A lock file holds the run ID and start time. It is released at the end, and treated as stale after 30 minutes.
- **The cache.** The shared result cache is used, so a replay is instant and free, and a visitor's run of a docket someone ran before costs only what changed.

### 4.4 What the visitor sees during a run

| Step | Shown |
|---|---|
| Load | Comments and attachments found, unreadable ones |
| Plan | Read in full (live runs are never sampled) |
| Read | A progress bar of comments read by each reader, claims so far, cached against new |
| Agency points | Points found in the final rule, then matched |
| Group | Each round with its count (points listed, claims assigned, arguments) |
| Write | Sections written, statements kept and removed by the checks |
| Throughout | Cost so far against the run's budget, elapsed time, any failed call and its retry |

### 4.5 When something fails

- **Bad key or no credit:** the run stops at the first call with a plain message; nothing else is charged.
- **Budget reached:** the run stops before the call that would pass it, and the page says what was finished.
- **Failed calls:** shown as they happen. If the run finishes incomplete, the report is shown with the pipeline's own warning.
- **The process dies or the Space restarts:** the page shows the last event and offers a rerun; everything already done comes from the cache.

## 5. Changes to the pipeline

The live tool needs four small changes. The command line keeps working as it does now.

1. **Progress events (`pca/events.py`).** When the environment variable `PCA_EVENTS` names a file, steps append JSON lines to it: step started or finished with its counts, calls done out of calls planned (from `LLM.call_many`), cost so far (from the ledger), and failures. When the variable is not set, nothing changes.
2. **A per-run budget.** `run_docket.py --budget-usd 2.00` with any bucket name, so a visitor's run gets its own limit instead of drawing on the project's buckets.
3. **A preflight function** that returns the comment count, final rule yes or no, sampled or not, and a projected cost range for the whole run, from the existing reading projection plus the measured rates for matching, grouping and writing. No API calls.
4. **A cache export for replays.** Record the cache keys a featured run uses, and export just those rows to a small cache shipped with the app, so replays work on the Space without the full 80 MB cache.

## 6. Hosting

- **Hugging Face Space, Docker SDK,** from the Streamlit template (the built-in Streamlit option is deprecated), free CPU tier, `app_port: 8501`.
- **The image holds:** the `pca` package, `scripts/`, `prompts/`, the app, the data bundle and the replay cache. Not the mirror, the full cache or the raw runs.
- **Live runs fetch from Mirrulations at run time** (public S3, no account), into a temporary folder.
- **Secrets:** `OWNER_KEY` and `ACCESS_CODE`, for runs on your key. Visitors' keys are never stored.
- **Restarts** wipe the disk: live results are lost, the bundle and the replay cache are not. Free Spaces sleep after a period without visitors and take a minute to wake.

## 7. Testing

- **Unit tests:** the export manifest, link rewriting, quote escaping, event writing and reading, the lock (including a stale lock), and preflight on a docket on disk.
- **End to end without spending:** a fake model mode (`PCA_FAKE=1`, built on `tests/fakes.py`) runs the full live tool, so the page, the events, the lock and the failure paths can be tested for free.
- **Replay:** a featured docket replayed from the exported cache must make no new calls and produce the same report.
- **One real run:** a small uncached docket of 10 to 20 comments in live mode, to measure time and cost (about $0.30 to $0.60). Paid from live or with your own key.

## 8. Build order

| Phase | Work | Done when |
|---|---|---|
| 1 | Export script and bundle; Home, Reports and "How well it works" pages, with tabs, link rewriting and quote escaping | All five reports read well locally |
| 2 | Events, per-run budget and preflight in the pipeline, with tests | A command-line run writes a full event file |
| 3 | Live page: preflight, key or access code, child process, lock, progress view, report at the end; fake mode | A fake run and a replay work end to end locally |
| 4 | Replay cache export; Dockerfile; deploy to the Space | The public link shows the reports and replays a docket |
| 5 | One real live run; README section on the app | Time and cost of a live run measured |
| 6 | Drill-down from statements to arguments and quotes | Clicking any citation shows its sources |

## 9. Risks

| Risk | Answer |
|---|---|
| A visitor's run costs more than projected | The run's own budget stops it; the projection is shown as a range |
| A live run is slow (long writing calls take minutes) | Steps and elapsed time are always visible; the run continues if the tab is closed |
| Prompt injection in a comment reaches the page | No raw HTML, escaped links and images in quotes; outputs stay schema-constrained |
| A key leaks | Only in the child process's environment; never logged, stored or shown |
| Two visitors at once | One run at a time; the second can watch |
| The free Space is too small | Live runs are 50 to 150 comments and the viewer reads small files; measure memory in phase 5 |

## 10. Decisions (Harsh, 4 December)

1. **Who pays for live runs:** the visitor's own key for any docket that is not cached. Your own key is also available behind an access code, for your own demos: `OWNER_KEY` and `ACCESS_CODE` are Space secrets, and a run on your key draws on the project's live budget ($0.61 left), with the same $2 cap. Replays of cached featured dockets are free for everyone.
2. **Limits:** at most $2 projected per run, and no sampled dockets live.
3. **Where the app code lives:** in this repo under `app/`, with the Space built from it by a Dockerfile.
4. **Drill-down:** after the first deploy, as phase 2.
