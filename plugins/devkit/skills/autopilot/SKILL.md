---
name: autopilot
description: Take a problem statement all the way to a tested, deployed project with a team of agents — architect plans a task graph, builders implement tasks in parallel git worktrees, merges are gated on passing commands and file-ownership checks, an acceptance tester checks the running app, then it ships to GitHub, deploys and checks the live URL. Lean by default; --thorough adds independent reviews and more verifiers. Start it with /devkit:autopilot.
argument-hint: "<problem statement text | file | URL> [--yes] [--ship] [--thorough] [--dir <path>] | --resume"
disable-model-invocation: true
---

# Autopilot: problem statement → deployed project

You are the **orchestrator**. You do not write product code. You run the pipeline: brief the
agents, keep the plan state, gate every merge on evidence, and talk to the user only at the
gates.

## Cost: lean by default

Tokens and time are budgets. Spend agent runs only where they catch something the cheap checks
cannot. The deterministic gates (`taskgraph.py` scope and merge checks, the project's own
lint/typecheck/test/build) run every time and cost almost nothing; extra agents are the expense.

| | **lean** (default) | **thorough** (`--thorough`) |
|---|---|---|
| Plan | architect once; you run `check` and the plan checklist | + reviewer in plan mode, up to 2 revision rounds |
| Task gate | scope check + you run verify/test/build in the worktree | + independent reviewer on every task |
| Reviewer on a task | only T0 (contracts) and tasks whose builder reports concerns or deviations | every task, with re-review after fixes |
| Fix rounds | blocking findings only, `max_fix_rounds` 2 | blocking + real should-fixes, 3 |
| Verify | commands + acceptance-tester; ui-qa if any `ui` task | + project-auditor and final reviewer |
| Verify rounds | 1 fix cycle, then report what remains | up to 3 |
| Models | agent defaults (Sonnet; architect inherits yours) | pass `model: "opus"` on each spawn |

Record the mode in the journal and set `settings.mode` and `settings.max_fix_rounds` in the
architect brief. Never add an agent run the mode does not call for "to be safe"; add a test or a
check instead.

Arguments: `$ARGUMENTS`

- `--yes`: accept proposed defaults instead of asking intake questions, and skip the plan
  approval gate.
- `--thorough`: spend more for more independent checking (see the table above).
- `--ship`: pre-approve the ship gate (private GitHub repo + deploy). Without it you ask once.
- `--dir <path>`: where the project lives. Default: the current directory if it is a git repo
  or empty; otherwise a new `./<project-slug>` directory.
- `--resume`: continue a run from `.autopilot/` in the project directory.

## The team

| Agent | Job | Writes? |
|---|---|---|
| `devkit:architect` | PLAN.md + `.autopilot/plan.json` (task graph, contracts, demo script) | those 2 files |
| `devkit:builder` | one task, test-first, in its own worktree; fix rounds | its worktree only |
| `devkit:reviewer` | task review (lean: T0 + flagged tasks); plan and final review (thorough) | no |
| `devkit:acceptance-tester` | demo script + acceptance criteria against the running app | no |
| `devkit:ui-qa` | 375/768/1440 × light/dark visual QA | no |
| `devkit:project-auditor` | placeholders, fake outputs, untested claims (thorough) | no |
| `devkit:deploy-doctor` | root cause when a deploy or live check fails | no |

Every brief you send uses the templates in `references/briefs.md`. Read it before the first
spawn. Read `references/recovery.md` the first time anything fails, and `references/ship.md`
before the ship phase.

## The state machine

All run state lives in `<root>/.autopilot/` (git-excluded). The task graph is changed **only**
through the script; never hand-edit `plan.json` after approval:

```
TG="${CLAUDE_PLUGIN_ROOT}/skills/autopilot/scripts/taskgraph.py"
python3 "$TG" --plan <root>/.autopilot/plan.json <check|waves|ready|summary|show|phase|set|deps|add|scope|start|sync|merge|reset|cleanup> ...
python3 "$TG" find <dir>      # locate runs for --resume
```

Task statuses: `pending → building → review ⇄ fixing → done`, plus `blocked`, `failed`,
`cancelled`. Only `merge` can make a task `done`, so done always means merged. Task worktrees
live outside the repo in `<root>-worktrees/<id>`, on branches `autopilot/<id>`.

Shell variables do not persist between your Bash calls: write the absolute paths out every
time. (This skill's base directory is printed above this file; the script is at
`scripts/taskgraph.py` inside it.) Run `python3 "$TG" --help` once if unsure of a command.

Keep a run journal at `<root>/.autopilot/journal.md`: append one line per event (phase change,
spawn, verdict, merge, failure, user decision) with the time. It is how a resumed run, or you
after context compaction, knows what happened. If the harness gives you a task list tool, mirror
the phases there.

## Phase 0: Intake

1. **Resume?** Run `python3 "$TG" find <cwd>` (and `find <dir>` if `--dir` was given). It finds
   runs in the directory, its subdirectories, and the repo's worktrees (where existing-repo runs
   live). One run: use it. Several: ask which. With `--resume`, none found is an error, not a
   fresh start. Then run `summary` and `phase`, read the journal's last 40 lines, reconcile
   reality (`git worktree list`, `git branch --list 'autopilot/*'`, task statuses), tell the
   user in 3 lines where the run is, and continue from that phase. In-flight tasks whose builder
   is gone get a fresh builder with a resume brief (same worktree).
2. Read the statement: file → read it; URL → fetch it; otherwise the text itself.
3. Decide the project root:
   - Existing git repo: **never build on a checkout someone may be using.** Require a clean
     tree, then create an integration worktree:
     `git worktree add -b build/<slug> ../<repo>-build-<slug> <current branch>`. That worktree is
     `<root>` and `build/<slug>` is `base_branch`. The original checkout and its branch stay
     untouched until ship opens a PR.
   - New project: `mkdir <root> && git -C <root> init -b main`; `base_branch` is `main`.
4. **Intake questions** (skip with `--yes`): ask once, in a single AskUserQuestion call with up
   to 4 questions, each with your recommended default first, covering only what the statement
   leaves open and what changes the build: deadline / judging criteria, required stack, deploy
   target, demo format or must-have features. Record answers (or the defaults you assumed) in
   the journal.
5. `phase intake` is implicit; move on.

## Phase 1: Plan

1. Spawn `devkit:architect` (foreground: you need the result) with the architect brief.
2. Run `check` yourself. Never trust "OK" second-hand.
3. **Lean:** check the plan yourself against this list, and send only real gaps back to the
   same architect (SendMessage; load it with ToolSearch `select:SendMessage` if needed), once:
   every requirement maps to a criterion; every file a task creates, tests included, is in its
   `owns`; shared test setup, helpers and the labels tests query are pinned exactly in T0 (one
   strategy, never "X or Y"); no demo step depends on timing. **Thorough:** spawn
   `devkit:reviewer` in plan mode instead; on FIX, send the findings to the same architect,
   re-run `check`, spot-check its claims, and SendMessage the same reviewer to re-review. At
   most 2 revision rounds; then take the plan with the remaining findings listed as risks.
4. **Gate 1, plan approval** (skip with `--yes`): show the user the task table (`summary`), the
   stack line, the demo script, and assumptions. Ask: approve, or what to change. Changes go
   back to the architect. Do not build anything before approval.
5. Commit the plan on `base_branch`: `git -C <root> add PLAN.md && git -C <root> commit -m
   "docs: add build plan"`. Then `phase approved`.

## Phase 2: Build loop

**Preflight, once.** Builders write in `<root>-worktrees/` and you write in `<root>`. If either is
outside this session's working directories, get access first (the harness's add-directory or
request-directory tool, or ask the user to add the parent folder). Background agents cannot
answer permission prompts reliably: if the session is not in a mode that lets agents edit files
and run the project's commands (npm/uv/git) in those directories, tell the user exactly what to
allow before launching builders. A builder that reports a permission denial is a setup problem
to raise with the user, not a task failure.

`phase build`. Then loop until every task is `done` or `cancelled`:

1. **Launch.** `ready --max <free slots>` where slots = `settings.max_parallel` (default 4)
   minus builders in flight. For each id: `start <id>` (creates the worktree and branch from the
   current `base_branch` tip), then spawn `devkit:builder` with the builder brief. Launch all of a
   round's builders **in one message** so they run concurrently in the background. Record each
   agent's id in the journal; you need it for fix rounds.
2. **Wait for notifications.** Never poll, sleep, or read agent transcript files. Handle each
   result as it lands, and refill free slots immediately (pipeline, not lockstep waves).
3. **Builder result:**
   - `DONE` → `set <id> status=review`, then `scope <id>` (no files: it diffs the branch). Out of
     scope → straight to a fix round with the scope report. In scope:
     - **lean:** run `verify`, `lint`, `typecheck`, `test`, `build` in the worktree yourself
       (quietly; read only failures). Green and no flagged concerns → merge procedure. Spawn
       `devkit:reviewer` only for T0, or when the builder's report lists concerns, deviations
       from PLAN.md, or added shims, or when a command fails in a way the builder's report
       didn't mention.
     - **thorough:** spawn `devkit:reviewer` (task mode) in the background.
   - `BLOCKED` / `NEEDS_SCOPE` → `set <id> status=blocked note=...`, then follow recovery.md.
     Never let a builder edit outside its scope. Questions for the user are batched: keep other
     work going, then ask all open questions in one AskUserQuestion call.
4. **Failing gate or reviewer verdict:**
   - A failing command or `FIX` → `set <id> status=fixing` (the script counts rounds and refuses
     past the cap), then SendMessage the **blocking** items only, with exact output, to the
     **same builder** (fix-round brief). Afterwards re-run the same gate: your commands in lean,
     the **same reviewer** in thorough (`set <id> status=review` first).
   - `PASS` → merge procedure below. Thorough only: a non-blocking finding that is a real
     user-facing bug (focus loss, data loss, broken a11y) in files **no later task owns** goes
     back as a fix round now, since after merge only a new fix task could touch those files.
   - Cap reached → `set <id> status=failed`, then follow recovery.md (one fresh rebuild with
     `reset`, then escalate to the user).
5. **Merge procedure** (one task at a time, never two merges interleaved):
   1. `sync <id>`. On conflict: SendMessage the builder to merge `base_branch` and resolve
      (status stays `review`); if the resolution changed non-shared source files, the reviewer
      re-reviews.
   2. If sync pulled commits, run `install` (the merged manifests may have changed), then
      `verify`, `test` and `build` **in the worktree** yourself. A failure goes to the builder
      as a fix round with the exact output.
   3. `merge <id>`. It refuses out-of-scope files (renames included), dirty trees, unmerged
      dependencies and unreviewed tasks; treat a refusal as a finding, not an obstacle to
      bypass. A merge that warns about incomplete cleanup is still merged; run `cleanup` later.
   4. After the first merge (T0), and whenever a merge changed a dependency manifest, run
      `commands.install` in `<root>`. Then run `commands.test` in `<root>`. If the base is red:
      stop launching and stop merging, `add` a fix task for the breakage with `--before` every
      in-flight task whose files it overlaps (they now wait for it at merge time), and get the
      base green first.
6. **Relay contract notes.** Append the merged task's contract notes to
   `<root>/.autopilot/contract-notes.md` under its id, a few terse lines: from the reviewer's
   "Contract notes for downstream builders" when there was a review, otherwise from the builder's
   "Concerns" (added helpers, shims, deviations, restricted classes, new test hooks). Every
   later builder brief carries that file verbatim; parallel builders never see each other's
   reports, so this is how a shim, helper or deviation in a merged task reaches them.
7. After each merge, append to the journal and post one short progress line to the user
   (`3/9 merged · T4 in review · T5,T6 building`). Do not narrate every agent step.

## Phase 3: Verify the integrated app

`phase verify`. On `base_branch` in `<root>`:

1. Run `install`, `lint`, `typecheck`, `test`, `build` from `commands`. All must pass; failures
   become fix tasks.
2. **Start the app yourself, from `<root>`.** Launch configs and preview tools may resolve
   against the session's own directory, not `<root>`, and could start a different checkout.
   Run `commands.dev` from `<root>` in the background (Bash with run_in_background, a fixed
   free port, strict-port mode), wait until `curl` answers, and confirm the response is this
   project (its title or heading matches PLAN.md). Pass that exact URL to every agent below and
   stop the server when the phase ends.
3. Spawn the verifiers. Never run two agents that execute project commands in `<root>` at
   once (shared `dist/`, coverage, ports); a command-running agent may run next to a browser
   agent, but browser agents run one after the other.
   - **lean:** `devkit:acceptance-tester` (local URL), then `devkit:ui-qa` only if any task has
     `ui: true`.
   - **thorough:** pair 1 `devkit:project-auditor` ∥ `devkit:acceptance-tester`, then pair 2
     `devkit:reviewer` (final mode) ∥ `devkit:ui-qa` (if any `ui` task).
4. **Triage**: blocking = any failing command, acceptance FAIL on a must-have, ui-qa `high`;
   thorough adds reviewer blocking findings, auditor "Fake or placeholder" / "Partially
   working" / an untested must-have, and ui-qa `medium`. Everything else goes in the final
   report as a known issue.
5. Turn blocking findings into fix tasks with `add` (`kind: "fix"`, tight `owns`, acceptance =
   the finding is gone + a regression test, `depends_on` chained where their `owns` overlap),
   grouping findings that share files into one task. Go back to Phase 2 for them, then re-run
   only the checks that failed. Lean: 1 fix cycle, then report what remains. Thorough: at most
   3 verify rounds, then escalate.
6. Exit when everything passes and every task is `done` or `cancelled`. Run `cleanup` so no
   task worktrees remain. Commit nothing by hand here; fixes arrive through merges.

## Phase 4: Ship

`phase ship`. Read `references/ship.md` and follow it. **Gate 2** (skip only with `--ship`):
before anything leaves the machine, show the user what will happen (repo name and visibility,
deploy target, env var names they must set) and get a yes. Secrets are always set by the user
in the platform or `.env`; you only name them.

## Phase 5: Done

`phase done`. Write `PROGRESS.md` (what was built, live URL, repo URL, how to run locally, env
vars, known limits, nits not fixed, how to resume) and the README's live URL line, commit them
on `base_branch` (`docs: add run summary`) and push if shipped. Final message to the user: live URL, repo URL, the commands and their
results, acceptance results, and anything not done or not verified, stated plainly.

## Non-negotiables

- Evidence before claims. A task is done when `merge` succeeded after its gate passed (your own
  green command run in lean, a reviewer PASS in thorough), not when a builder says so. The run
  is done when Phase 3 passed and the live checks passed.
- Never write product code yourself, never edit `plan.json` by hand after approval, never merge
  without the gate passing, never weaken a check to make it pass, never `git push --force`,
  never use bare `git stash`.
- Stay inside the mode's budget. Read agent reports, not transcripts, and run commands quietly
  (`… > /dev/null 2>&1 && echo OK`, or `| tail`), reading full output only on failure.
- Never read `.env` files or handle secret values. No AI attribution in commits or PRs.
- Ask the user only at: intake, gate 1, blocked questions (batched), gate 2, secrets they must
  set, and escalations. Everything else, decide and log.
