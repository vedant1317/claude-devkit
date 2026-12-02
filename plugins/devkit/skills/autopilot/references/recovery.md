# Recovery playbook

Rule zero: diagnose before acting (`superpowers:systematic-debugging`). Never bypass a guard to
make progress: a `taskgraph.py` refusal, a failing test or a reviewer FIX is information.

| Situation | Do this |
|---|---|
| `check` fails after the architect says OK | Send the exact errors back to the architect. Do not fix plan.json yourself. |
| Builder `BLOCKED` with a question | `set <id> status=blocked note=<question>`. Keep other tasks running. Batch all open questions into one AskUserQuestion call with the builder's proposed default first. On answer: `set <id> status=building` (or `review`/`fixing`, wherever it was) and SendMessage the answer to the same builder. |
| Builder `NEEDS_SCOPE` | If the file is unowned and no in-flight task can touch it: `add` a small task (or fix task) that owns it and that the blocked task depends on, and tell the builder to finish everything else. If another task owns it: wait for that task to merge, then the builder can `sync` and continue. Never widen `owns` on an in-flight task. |
| Reviewer FIX, rounds left | Normal fix round (briefs.md). |
| `set status=fixing` refused (cap reached) | `set <id> status=failed`. Read the full review history. If the failures share a root cause in the plan (bad contract, impossible criterion), fix the plan via a new task or ask the user. Otherwise `reset <id>` and run one fresh builder with the "fresh attempt" brief. A second failure escalates to the user with the findings. |
| `sync` conflict | Builder resolves in its worktree (briefs.md). Lockfile-only conflicts: regenerate, don't hand-merge. Repeated conflicts between two tasks mean the seam is wrong: chain them. |
| `merge` refuses out-of-scope files | Treat it as a blocking finding: fix round telling the builder to move or revert those changes. If the plan was wrong about ownership, add a task for the file. |
| `merge` refuses: main checkout dirty | Someone edited `<root>` directly. Look at `git status`; never discard work you did not make. Ask the user. |
| Base red after a merge | Stop launching. `add` a fix task owning the failing area (depends on the merged task), run it through the normal loop, get base green, then resume. Do not rewrite history. |
| Flaky test | Re-run once to confirm flakiness. A flaky test is a bug: fix task to make it deterministic. Never retry until green. |
| Builder or reviewer agent lost (session restarted, compaction) | Spawn a fresh one with the resume brief and the worktree path; reviewers get the full task brief again. |
| Tool permission denied | The user declined. Do not retry the same call; adjust or ask. |
| Missing tool (no `gh`, `vercel`, `uv`, `node`) | Report the exact install command to the user; do not install global tooling yourself. |
| Secret needed | Name the variable, add it to `.env.example` through a task, and ask the user to put the value in `.env` or the platform. Mark dependent acceptance checks BLOCKED until they confirm. |
| Context getting heavy | Write the journal, run `/devkit:handoff` so PROGRESS.md is current, and commit it on `base_branch` (`docs: update progress`) so the checkout stays clean for merges. Then continue. A resumed run starts from `--resume`. |
| Running a command leaves `<root>` dirty | `install` rewrote a lockfile or tests wrote artifacts. `merge` will refuse. Add a fix task: `install` must be lockfile-respecting (`npm ci`, `uv sync --frozen`) and `.gitignore` must cover test/build output. Never delete or discard files you did not create. |
| Verify phase still failing after 3 rounds | Escalate: show the remaining blocking findings, what was tried, and your recommendation. |
