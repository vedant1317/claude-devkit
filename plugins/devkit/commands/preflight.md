---
description: Pre-push check — self-review the diff, run tests, scan for secrets
argument-hint: "[base branch, default: main]"
---

Run a pre-push preflight on the current branch. Base branch: `$ARGUMENTS` (use `main` if that is empty).

1. Show `git status` and `git diff <base>...HEAD --stat`, plus any uncommitted changes.
2. Self-review the full diff using the `devkit:code-review-standards` skill. Rank findings as blocking or nit.
3. Scan the diff for secrets: API keys, tokens, `mongodb+srv://` URIs with passwords, `AKIA…` keys, and real `.env` files staged for commit.
4. Detect the project's test/lint/build commands (package.json scripts, pyproject, Makefile) and run them. Follow the `devkit:testing-and-validation` skill.
5. Finish with a short verdict: **Ready to push** or **Fix first**, followed by the blocking items.

Do not commit, push, or change files unless I ask.
