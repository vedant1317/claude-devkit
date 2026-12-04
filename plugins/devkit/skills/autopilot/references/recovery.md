# Recovery playbook

Rule zero: diagnose before acting (`superpowers:systematic-debugging`). Never bypass a guard to
make progress: a `taskgraph.py` refusal, a failing test or a reviewer FIX is information.

| Situation | Do this |
|---|---|
| `check` fails after the architect says OK | Send the exact errors back to the architect. Do not fix plan.json yourself. |
| Builder `BLOCKED` with a question | `set <id> status=blocked note=<question>`. Keep other tasks running. Batch all open questions into one AskUserQuestion call with the builder's proposed default first. On answer: `set <id> status=building` (or `review`/`fixing`, wherever it was) and SendMessage the answer to the same builder. |
| Builder `NEEDS_SCOPE` | If the file is unowned: `add` a small task that owns it with `--before <blocked id>` (the blocked task now waits for it at merge time), run it through the loop, then `sync` the blocked task and tell its builder to continue. If another task owns it: `deps <blocked id> --add <owner>`, wait for the owner to merge, then `sync` and continue. Never widen `owns` on an in-flight task. |
| Reviewer FIX, rounds left | Normal fix round (briefs.md). |
| `set status=fixing` refused (cap reached) | `set <id> status=failed`. Read the full review history. If the failures share a root cause in the plan (bad contract, impossible criterion), fix the plan via a new task or ask the user. Otherwise `reset <id>` and run one fresh builder with the "fresh attempt" brief. `reset` refuses a second time (`max_resets`): escalate to the user with the findings, and use `reset --force` only if they decide to try again. |
| Task no longer wanted (user dropped it, superseded) | `set <id> status=cancelled` (from pending, blocked or failed; mark an in-flight task `failed` first). It refuses while live tasks depend on it: re-point them with `deps <dependent> --remove <id>` or cancel them too. `summary` lists anything STUCK behind a failed or cancelled dependency. Run `cleanup` to remove its worktree. |
| `sync` conflict | Builder resolves in its worktree (briefs.md). Lockfile-only conflicts: regenerate, don't hand-merge. Repeated conflicts between two tasks mean the seam is wrong: chain them. |
| `merge` refuses out-of-scope files | Treat it as a blocking finding: fix round telling the builder to move or revert those changes. If the plan was wrong about ownership, add a task for the file. |
| `merge` refuses: main checkout dirty | Someone edited `<root>` directly. Look at `git status`; never discard work you did not make. Ask the user. |
| Base red after a merge | Stop launching and merging. `add` a fix task owning the failing area (depends on the merged task) with `--before` each in-flight task whose files overlap it, run it through the normal loop, get base green, then resume. In-flight tasks failing only because base is red are not charged a fix round: leave them in review until base is green, then `sync` and re-verify. Do not rewrite history. |
| Flaky test | Re-run once to confirm flakiness. A flaky test is a bug: fix task to make it deterministic. Never retry until green. |
| Agent ended with an API, network or overload error | Not a verdict on the work. Check what it left on disk (`git -C <worktree> status`/`log`, the plan files, `check`), never trust its partial report, then resume the **same** agent with SendMessage ("you were interrupted; files on disk are in state X; continue"). It keeps its context. If resuming fails twice, spawn a fresh agent with the resume brief. Do not charge a fix round. |
| Builder or reviewer agent lost (session restarted, compaction) | Spawn a fresh one with the resume brief and the worktree path; reviewers get the full task brief again. |
| A tool call fails a transient safety or permission check ("no verdict", timeouts) | Not a refusal. Retry once as-is; if it fails again, do not loop: journal the exact state (which agents need which message), tell the user, and offer a one-click retry. Nothing is lost while agents are paused. |
| Usage limit stops agents mid-task | Their work is saved. Record each worktree's state (`git log main..HEAD`, `git status`) in the journal, and after the reset resume each agent with SendMessage, telling it what is on disk. |
| Tool permission denied | In your own call: the user declined; do not retry it, adjust or ask. Reported by a background builder: the session's permission setup blocks agents; tell the user exactly which tool and directory to allow (see the Phase 2 preflight), then resume the builder. |
| Missing tool (no `gh`, `vercel`, `uv`, `node`) | Report the exact install command to the user; do not install global tooling yourself. |
| Secret needed | Name the variable, add it to `.env.example` through a task, and ask the user to put the value in `.env` or the platform. Mark dependent acceptance checks BLOCKED until they confirm. |
| Context getting heavy | Write the journal, run `/devkit:handoff` so PROGRESS.md is current, and commit it on `base_branch` (`docs: update progress`) so the checkout stays clean for merges. Then continue. A resumed run starts from `--resume`. |
| Running a command leaves `<root>` dirty | `install` rewrote a lockfile or tests wrote artifacts. `merge` will refuse. Add a fix task: `install` must be lockfile-respecting (`npm ci`, `uv sync --frozen`) and `.gitignore` must cover test/build output. Never delete or discard files you did not create. |
| Verify phase still failing after 3 rounds | Escalate: show the remaining blocking findings, what was tried, and your recommendation. |
