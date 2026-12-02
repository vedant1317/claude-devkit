---
description: Write PROGRESS.md so the next session can continue where this one left off
---

Capture the state of this session so a fresh session can resume with "Continue from where you left off".

1. Write or overwrite `PROGRESS.md` at the repo root (current directory if not in a repo) with exactly these six headings, in order:
   - `## Goal`
   - `## Done` — each item with its commit hash
   - `## In progress` — the exact file and the next step
   - `## Decisions made`
   - `## Gotchas`
   - `## How to run`
2. Base it on the actual conversation and `git log`/`git status`, not guesses. Be specific enough that someone with no context can act on it.
3. Run `git status` and show the output.

Do not commit unless I ask.
