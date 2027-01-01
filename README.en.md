# Enterprise AI Agent

[中文](README.md) · [Workflow and architecture](README.md) · [Interactive retail example](https://htmlpreview.github.io/?https://github.com/llixinhao3-source/enterprise-ai-agent/blob/main/public-demo/studio.html)

An employee can submit two requests in one message. A repair needs one approval while a shipping exception needs two. The [offline walkthrough](public-demo/index.html) replays that split using synthetic records. The video workspace applies the same principle to content production. Both standalone demos use recorded examples. Run the service for live approvals and rendering.

## V22 · What does a missed conflict cost?

[Download the offline comparison](https://raw.githubusercontent.com/llixinhao3-source/enterprise-ai-agent/main/public-demo/review-cost.html) · [Preview](experiments/preview22/cost.png) · [Predictions](experiments/preview22/comparison.json)

On 60 new synthetic pairs, fine-tuning the last two BGE layers reduced false alarms from 20 to 11 versus head-only training. The original baseline had five. A separate 40-pair quantity check caught five more conflicts with an explicit bounds rule. All candidates remain offline. Cost assumptions are editable.

## V21 · Why the candidate stayed offline

A small logistic classifier flagged four previously missed conflicts, but false alarms rose from one to three on 24 synthetic pairs. One additional simulated employee correction changed the weights without improving the outcome. The project blocked rollout. [Review costs and release decision](experiments/preview21/monitor.png) · [Reproducible comparison](experiments/preview21/candidate.json)

## V20 · Review a model error before reuse

An employee can [flag a missed contradiction](experiments/preview20/employee.png). A [project administrator](experiments/preview20/monitor.png) can reject it or assign it to one export set. Withdrawing the source blocks future exports. No automatic training occurs.

One and two workers both completed 12/12 queued checks on a local CPU. A reverse contradiction check improved the development score from 26 to 29 out of 36 but stayed at 10/18 on new examples. It remains offline. [Measurements and deployment](PROJECT.md)

## V19 · Review a claim alongside a delivered video

An employee can [compare a proposed sentence](experiments/preview19/employee.png) with one authorized reference, inspect the image and check shot subjects. The [project monitor](experiments/preview19/monitor.png) counts calls separately from distinct deliveries and later feedback. Checks remain advisory.

One persistent local worker handles a single review at a time. In the [concurrency exercise](experiments/preview19/serving.json), one of four simultaneous calls ran and three returned busy. A new worker handled the next request after a forced shutdown. The model answered 26 of [36 new author-written pairs](experiments/preview19/nli.json) correctly and missed three contradictions. These small local tests do not establish production capacity.

## V18 · The video plays, but can we trust its captions?

The [offline review](experiments/preview18/report.html) flags a coffee shot labeled as a wall clock and leaves a sugar-free claim for human review. It also compares a proposed instruction with a source sentence and locates an injected image defect after alignment. [Reproduction steps](PROJECT.md) cover the optional local CLI. The tool has no release authority.

On 12 author-written held-out examples, a frozen BGE encoder with a trained classification head scored 4/12 and quantized multilingual mDeBERTa scored 11/12. The latter still confused two reimbursement policies. The visual experiment uses a single transformed photo and CLIP checks a limited subject vocabulary.

## V17 · Inspect a delivery across three repositories

The [delivery trace](experiments/preview17/trace.json) links each line to an authorized source segment and records changes in image edges and shot quality. The [administrator view](experiments/preview17/acceptance.png) shows a clean training clip. Separate fault-injection tests located a 3 × 4 pixel gap on a synthetic clock and four black frames in a 15-second video. The video CLI replaced the second shot from an approved master and verified all 240 other decoded frames. These checks cover aligned images and fixed-format video. Business meaning still requires review.

## V16 · Does skipping a question pay off?

The [cost calculator](experiments/preview16/value.png) includes employee time, rework, inference and equipment. Inputs are illustrative. The [opt-in trial](experiments/preview16/trial.png) stops if an employee flags a script or source problem on a delivery that skipped a question. Request allocation is capped at a 20% probability.

On 24 newly frozen examples, Qwen initially accepted one unsupported request about loyalty points. After updating the business rules, neither model accepted any of the eight unsupported requests. [Results](experiments/preview16/results.json) separate the first pass from regression and candidate replay. These cases are author-written. A separate [knowledge check](experiments/preview16/claims.tsv) caught four of six conflicting pairs with explicit phrases and missed two.

## V15 · What changes when a training manual expires?

Administrators can [preview affected work](experiments/preview15/knowledge.png) before publishing a revision. Tasks citing stale material lose approval and download access. Unrelated work continues. Explicit field conflicts are checked, while prose still needs human review.

The [follow-up dashboard](experiments/preview15/followup.png) distinguishes delivery, abandonment and pending replies. The four browser scenarios use scripted choices. On [180 offline examples](experiments/preview15/strategies.json), asking only on conflicting evidence saved 11 BGE and 5 Qwen follow-ups with no observed misroutes. The sample includes development cases, so the current policy remains in place.

## Follow one request across template releases

An employee can [clarify the audience](experiments/preview14/clarify.png) before retrieval. A project administrator can [test a template](experiments/preview14/template.png), publish a new revision and restore an earlier configuration. Confirmed work keeps its original script and approval requirements under unchanged source permissions. The [trace export](experiments/preview14/trace.json) omits employee prompts and review notes but includes account identifiers.

On [160 examples](experiments/preview14/matrix.tsv), the clarification policy reduced observed wrong assignments from 8 to 0 with Qwen and from 10 to 0 with BGE. First-pass correct decisions also dropped from 150 to 146 and from 148 to 140 respectively. These results include development data. This earlier experiment did not measure follow-up completion.

## Publish while work is in progress

An administrator can save and [dry-run an assistant](experiments/preview13/trial.png) before publishing. Restoring the project's previous assistant list creates a new revision. Confirmed jobs keep their original review requirements. Access still depends on current authorization and the underlying project policy. Changes to the underlying project files or asset authorization can invalidate earlier work.

The [offline matrix](experiments/preview13/matrix.tsv) compares 140 requests across five public examples. Rules alone matched 104 labels. Adding Qwen matched 130 and adding BGE matched 133. Each combination called its model 34 times. All three paths blocked all 58 negative requests. The sample includes development cases. Rules handled every new teaching and warehouse request.

## Route by purpose

An administrator can restrict a single assistant to draft-only output for a launch and require approval for training. These branches preserve project-wide restrictions. The [dashboard](experiments/preview12/operations.png) tracks completion and handoffs among confirmed jobs, plus median approval and delivery times.

On [12 authored examples](business/project_routes.tsv), the [length baseline](experiments/preview12/baseline.json) matched 11 labels for 14 credits. The [quality policy](experiments/preview12/evaluation.json) matched 12 for 16 credits. Both stopped four requests before inference. Scores come from 20 development examples for one project. Credits are simulated and there is no provider invoice.

## Try two policies on one image

Install Python 3.12, Git, curl, FFmpeg with ffprobe and a Chinese font. Run in a fresh virtual environment from the repository root.

```bash
python -m pip install -r requirements-project.txt
bash fetch_project.sh ../preview-labs
export PREVIEW_LABS="$(cd ../preview-labs && pwd)"
export PREVIEW_IMAGE="$PREVIEW_LABS/assets/coffee.png"
python run_project.py
```

Open http://127.0.0.1:8125 and use the second department's temporary employee code. The UI is in Chinese. Choose a project and use its default request.

| Project | What to verify |
| --- | --- |
| [钟表认读教学](business/projects/time-class.json) | The lesson cites the teaching manual. Add 公开课 to require review for a public class. |
| [仓库交接培训](business/projects/shift-brief.json) | The same clock illustrates shift handover. A supervisor must approve even below the points threshold. |

Check the script, source, image and inspection together. Confirm, then use a separate window with the second department's reviewer code if needed. Retrieve the 15-second silent video under 我的短片. The local launcher clears temporary tasks on shutdown.

## Design and operating limits

Project files select [registered checks](project_plugins.py). Input filters run before planning. Evidence checks run on verified references. Review rules can add an approval requirement. Keyword filters only cover the configured phrases. New types of checks require reviewed Python code.

The [queue monitor](project_health.py) reads a project-scoped snapshot. Redis wakes workers and PostgreSQL stores durable task state in the multi-process experiment. A [fault test](verify_project_recovery.py) exits after rendering and before committing. In [one local run](experiments/preview11/recovery.json), 48 enqueue requests at concurrency 24 represented 12 tasks. Two workers completed that batch in 23.14 seconds without pending Redis notifications. A separate interrupted task took 150.22 seconds to recover. Each of the 13 tasks recorded one delivery. Rendering ran twice for the interrupted task. External side effects still require their own idempotency controls.

Use the manual Cross-project preview workflow for a disposable test environment. These figures describe one local run and carry no production latency guarantee.
