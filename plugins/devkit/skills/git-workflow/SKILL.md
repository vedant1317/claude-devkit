---
name: git-workflow
description: Version control at professional standard — atomic commits with honest messages,
  branching for solo and team work, PR craft, safe history surgery (rebase, reflog recovery),
  and what to do when a secret lands in git. Use whenever committing, branching, opening a PR,
  tagging a release, undoing a git mistake ("I committed to the wrong branch", "I force-pushed",
  "I lost my changes", "detached HEAD"), or when a credential/API key was committed — even if
  the user only says "save my work" or "push this".
---

# Git Workflow

## Purpose

Git is the project's memory and its undo button. Used well, every change is explainable
and reversible; used badly, it destroys work and leaks secrets. This skill covers the
daily discipline, the recovery moves, and the one emergency (leaked secret) where the
obvious fix is the wrong one.

## The standard

- Every commit is **atomic**: one logical change, buildable, revertable on its own.
  "WIP", "fixes", "more changes" are not commit messages a successor can use.
- Commit messages state **why**, not just what — the diff already shows what.
- **Nothing generated or secret is tracked**: no `.env`, `node_modules/`, build output,
  raw data dumps, or credentials. `.gitignore` exists before the first commit
  (`project-bootstrap` handles day zero).
- History that others may have pulled is **never rewritten** (`main`, shared branches).
  Your own unpushed/unshared history is freely rewritable — that's what makes clean
  history possible.
- A leaked secret is treated as **compromised the moment it is committed**, even if
  the commit was never pushed to a public remote. Rotation, not deletion, is the fix.

## Workflow

### 1. Commits

```bash
git status && git diff            # know exactly what you're committing
git add -p                        # stage hunks, not directories — this is what makes commits atomic
git commit
```

Message format (subject ≤ 72 chars, imperative mood; body when the why isn't obvious):

```
Cache LeetCode API responses for 1h

The upstream API rate-limits at ~30 req/min and the portfolio page fires
3 requests per visit. In-memory cache keeps us under the limit and cuts
page load by ~800ms. Cache is per-process — acceptable because Render
runs a single instance.
```

Bad: `fixed bug` / `updates` / `final changes v2`. Test: could someone `git log --oneline`
in a year and find the commit that introduced the cache? Could they `git revert` it alone?

Mixing a refactor with a behavior change in one commit is the most common atomicity
violation — it makes review and bisect useless. Two commits, refactor first
(`refactoring-and-quality`).

### 2. Branching

Solo projects (the house default):
- `main` is always deployable — Vercel/Render auto-deploy from it, so a broken `main`
  is a broken production.
- Work on short-lived branches (`feat/contact-count`, `fix/cors-preview`), merge when
  green, delete after merge. Even solo: it keeps `main` deployable and makes abandoning
  a bad idea a branch-delete instead of an archaeology dig.

Team projects: same, plus PRs are the merge gate (never push to `main` directly), and
rebase your branch on latest `main` before opening the PR so the reviewer sees a clean
diff against current reality.

Rebase vs merge, decided simply:
- **Your unpushed branch** onto latest main → rebase (`git rebase main`): linear, clean.
- **A shared branch or anything others pulled** → merge; rebasing shared history forces
  everyone else into conflict hell.
- Never `git push --force` to a shared branch; if you must update your own pushed PR
  branch after a rebase, use `git push --force-with-lease` (it refuses if someone else
  pushed meanwhile — though an IDE's background auto-fetch can silently renew the lease,
  so glance at the branch on GitHub before forcing anyway).

### 3. Pull requests

- **Size**: one reviewable idea. Past ~400 changed lines, review quality collapses —
  split it. Stacked small PRs beat one monster.
- **Description**: the contract (what changed and why), how you verified it (commands
  run, screenshots for UI), and anything noticed-but-not-done (`feature-extension` §6).
- **Self-review first**: read your own diff file-by-file in the PR UI before requesting
  review, with the `code-review-standards` severity order. Half of all findings are
  catchable by the author in this pass — leftover debug logs, commented-out code,
  accidental file inclusions.

### 4. Releases

Tag what you deploy: `git tag -a v1.2.0 -m "Contact analytics"` then `git push --tags`.
An annotated tag per release means "what exactly is running in prod?" and "roll back to
last week" are commands, not investigations (`deployment-cicd` uses these tags for
rollback).

### 5. Recovery — "I broke something"

First, the universal safety net: **almost nothing committed is ever lost.** `git reflog`
records where HEAD has been for ~90 days; any commit reachable from it can be recovered.
Don't panic-run commands — reflog first, understand, then act.

| Situation | Fix |
|---|---|
| Committed to wrong branch (e.g., `main`) | `git branch feat/x` (save it) → `git reset --hard origin/main` (put main back) → `git checkout feat/x`. Careful: `--hard` also wipes uncommitted changes — `git stash` first if the tree is dirty |
| Committed too early / message wrong | `git commit --amend` (unpushed only) |
| Need to undo a pushed commit | `git revert <sha>` — creates an inverse commit; never reset public history |
| Merge went wrong, want out | During: `git merge --abort`. After (unpushed): `git reset --hard HEAD@{1}` — check `git reflog` to confirm what `HEAD@{1}` is first |
| "Lost" commits after reset/rebase | `git reflog` → find the sha → `git branch rescue <sha>` |
| Detached HEAD, made commits there | `git branch rescue` while still detached, then checkout your branch — the commits are saved |
| Force-push clobbered a branch | Anyone with the old commits: `git reflog` on their clone → `git branch rescue <sha>` → push that branch. Also check GitHub's branch-restore or PR "force-pushed" event links |
| Uncommitted changes destroyed (`reset --hard` with dirty tree) | The one true loss case. Check editor local history / `git fsck --lost-found` for staged-but-uncommitted blobs. Lesson: commit or `git stash` before any `--hard` |

### 6. Emergency — a secret is in git

The instinct is "delete the commit". That's the least important step. Order matters:

1. **Rotate the credential now.** Revoke the AWS key (`aws iam update-access-key
   --access-key-id AKIA... --status Inactive` then delete), regenerate the API token,
   change the password.
   Public-repo secrets are harvested by scanners in **minutes**; by the time you've
   rewritten history, it's already been tried. Even private-repo leaks: rotate — the
   repo may become public, be cloned to a laptop, or be exposed by a token leak later.
2. **Then scrub history** so scanners and future readers don't find it:
   ```bash
   brew install git-filter-repo      # macOS; elsewhere: pip install git-filter-repo
   git filter-repo --invert-paths --path .env          # remove a file everywhere
   # or: git filter-repo --replace-text <(echo 'AKIA...==>REMOVED')
   # filter-repo aborts unless run in a fresh clone, and deletes the origin remote when
   # done (both are safety features) — re-add the remote before pushing:
   git remote add origin <repo-url>
   git push --force --all && git push --force --tags   # coordinate with any collaborators first
   ```
   GitHub keeps orphaned commits reachable by sha until support/GC removes them —
   another reason rotation is the real fix.
3. **Prevent recurrence**: `.env` in `.gitignore`, a committed `.env.example` with
   empty values, and optionally a pre-commit secret scanner (`gitleaks git --pre-commit
   --staged`; its predecessor `gitleaks protect` is deprecated as of v8.19, 2024).
   See `security-baseline` for the full secrets discipline.

## Definition of done

- [ ] Each commit builds alone, does one thing, and its message says why.
- [ ] `git status` clean; nothing untracked that should be ignored, nothing ignored
      that should be tracked.
- [ ] No secrets or generated files in the diff (`git diff --stat origin/main..` for stray
      files, `git diff origin/main..` for content — `--stat` alone can't show a leaked key).
- [ ] Branch is rebased on / merged with current `main`; PR description states change,
      verification, and leftovers.
- [ ] If deployed: annotated tag pushed.

## Failure modes

- **The end-of-day megacommit.** Symptom: `git add . && git commit -m "today's work"`
  with 40 files. Bisect, revert, and review are now impossible. Correction: `git add -p`,
  commit at each working checkpoint — the habit costs seconds.
- **Reset instead of revert on public history.** Symptom: `git reset --hard` + force
  push to main "to remove" a bad commit; every collaborator's next pull is a disaster
  and the deploy webhook may redeploy something older than expected. Correction:
  `git revert` for anything pushed; reset only for private history.
- **Scrub-without-rotate.** Symptom: secret removed from history, key still active,
  account compromised weeks later. Correction: rotation is step 1, always; scrubbing
  is cosmetic by comparison.
- **Force-push reflex.** Symptom: `--force` used routinely "because rebase". One day
  it eats a teammate's commits. Correction: `--force-with-lease` only, own branches only.
- **Committing the fix without running it.** Symptom: "fix typo" commit breaks the
  build because it was never run. Correction: every commit compiles/runs — that's what
  makes `git bisect` usable when `debugging` needs it.

## References

None bundled. Closest companions: `project-bootstrap` (day-zero .gitignore/.env.example),
`code-review-standards` (the self-review pass), `security-baseline` (secrets discipline
and rotation), `deployment-cicd` (tags, deploy-from-main, CI gates),
`refactoring-and-quality` (refactor/behavior commit separation).
