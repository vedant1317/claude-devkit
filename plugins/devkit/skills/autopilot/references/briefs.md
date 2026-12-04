# Agent briefs

Agents start cold: they see only the brief, never this conversation. Every brief is complete,
uses absolute paths, and pastes JSON from `taskgraph.py show <id>` verbatim rather than retyping
it. Placeholders are `<like this>`. `<TG>` is the absolute path to `taskgraph.py`; `<SCHEMA>` is
the absolute path to `references/plan-schema.md`.

Spawn with the Agent tool, `subagent_type` as named; in thorough mode also pass `model: "opus"`. Builders, reviewers and auditors run in the
background; the architect runs in the foreground. Do not set `isolation`: worktrees come from
`taskgraph.py start`, which branches from the local integration branch. (The Agent tool's own
worktree isolation branches from the remote default branch and would miss merged work.)

---

## Architect: new plan (`devkit:architect`)

```
Plan this build.

Problem statement:
<verbatim text, or "read <abs path>">

User answers / assumptions (treat as constraints):
- Deadline / judging: <...>
- Stack: <required, or "your choice per stack-selection.md">
- Deploy target: <...>
- Demo / must-haves: <...>
- Assumed without asking: <...>

Repo root: <abs root>  (new, empty | existing: <one-line stack summary>)
base_branch: <name>  (put this in plan.json)
Mode: <lean | thorough>  (put `"mode"` in plan.json settings; max_fix_rounds 2 for lean, 3 for thorough)
taskgraph.py: <TG>
plan-schema.md: <SCHEMA>

Write <root>/PLAN.md and <root>/.autopilot/plan.json, and run
`python3 <TG> --plan <root>/.autopilot/plan.json check` until it prints OK.
```

## Architect: revision (SendMessage to the same architect)

```
The reviewer returned FIX on the plan. Address every blocking finding (change the plan, or
explain in PLAN.md's Risks why it is wrong), re-run check, and report again.

<paste the reviewer's Blocking list verbatim>
```

## Reviewer: plan mode (`devkit:reviewer`)

```
Mode: plan.
Problem statement: <verbatim or abs path>
User answers / assumptions: <as given to the architect>
Read: <root>/PLAN.md, <root>/.autopilot/plan.json, <SCHEMA>.
`python3 <TG> --plan <root>/.autopilot/plan.json check` must print OK; run it.
```

## Builder: new task (`devkit:builder`)

```
Implement task <id> of the build plan.

Worktree (work only here): <abs worktree>
Branch: autopilot/<id>   Base branch: <base_branch>
Plan: <root>/PLAN.md (read the Contracts section and anything your task touches)

Task and project config (from taskgraph.py show <id>):
<paste JSON verbatim>

Already merged (for context, do not modify): <task ids + titles, or "none">
Running in parallel (do not touch their paths): <id: owns, ...>

Contract notes from merged tasks (facts PLAN.md does not state; they override your assumptions):
<paste <root>/.autopilot/contract-notes.md verbatim, or "none">

Follow your agent instructions: test-first, stay inside owns + shared, run verify, lint,
typecheck, test, build in the worktree, self-review, commit, then report in the required format.
```

## Builder: fix round (SendMessage to the same builder)

```
Review round <n> for task <id>: VERDICT FIX. Fix every blocking finding below in your worktree
(<abs worktree>), add or tighten the test that would have caught each one, re-run verify, lint,
typecheck, test, build, commit, and report in the required format with "Fix round findings".

<paste the reviewer's Blocking list and failing command output verbatim>
```

## Builder: resume or fresh rebuild (`devkit:builder`, new agent)

Use the new-task brief plus one of:

```
Resume: a previous builder started this task and stopped. Inspect the worktree
(`git log <base_branch>..HEAD`, `git status`), keep what is sound, finish the task.
```
```
Fresh attempt: a previous attempt failed review <n> times on: <one-line summaries>. The worktree
was reset; start clean and avoid those failure modes.
```

## Builder: sync conflict (SendMessage to the same builder)

```
Merging <base_branch> into your branch conflicts in: <files>. In <abs worktree> run
`git merge <base_branch>`, resolve keeping both sides' intent (lockfiles: take theirs, then
re-run the package manager install to regenerate), re-run verify, lint, typecheck, test, build,
commit the merge, and report.
```

## Reviewer: task mode (`devkit:reviewer`)

```
Mode: task <id>.
Worktree: <abs worktree>   Branch: autopilot/<id>   Base branch: <base_branch>
Plan: <root>/PLAN.md

Task and project config (from taskgraph.py show <id>):
<paste JSON verbatim>

Builder's report (a claim to verify, not evidence):
<paste the builder's final message verbatim>

Orchestrator's scope report (taskgraph.py scope <id>):
<paste JSON>
```

## Reviewer: re-review (SendMessage to the same reviewer)

```
The builder addressed round <n>. New commits: <first>..<last> in <abs worktree>.
Check each of your previous blocking findings was actually fixed, review the new diff for
regressions, re-run the commands, and give a new verdict.

Builder's report:
<paste verbatim>
```

## Reviewer: final mode (`devkit:reviewer`)

```
Mode: final.
Repo root (on <base_branch>, all tasks merged): <root>
Plan: <root>/PLAN.md
Commands (from plan.json): <paste the commands object>
Tasks merged: <id — title, one per line>
```

## Project auditor (`devkit:project-auditor`)

```
Audit the whole repository at <root> (cd there first). PLAN.md lists the claimed features;
treat its Requirements and Traceability sections as the claims to verify.
Test command: <commands.test>
```

## Acceptance tester (`devkit:acceptance-tester`)

```
Target: <url> (<local: started by the orchestrator from <root> | live: deployed>). Use exactly this URL;
do not start servers or use launch configs.
Repo root: <root>
Plan: <root>/PLAN.md (Demo script, Requirements, Contracts)
Acceptance criteria per task:
<id: criteria, one block per task, from plan.json>
Test credentials, if the app has accounts: <seed/fixture file path, or "none">
```

## UI QA (`devkit:ui-qa`)

```
Verify <url>. It is already running, served from <root>; use exactly this URL, do not start
servers or read launch configs.
Pages to cover: <routes from PLAN.md's demo script>
```

## Deploy doctor (`devkit:deploy-doctor`)

```
The deploy of <root> to <target> is failing its live check.
Live URL: <url>   Repo: <owner/name>   Symptom: <exact failing check and output>
What was deployed: <commit sha>, <platform + project/service name>
```
