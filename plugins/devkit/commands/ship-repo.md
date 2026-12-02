---
description: Create a private GitHub repo under vedant1317 and push, with secret scan and no Claude attribution
argument-hint: "[repo-name] [--public]"
---

Publish the current project to GitHub. Arguments: `$ARGUMENTS`. Remove `--public` if present (it means public); the remaining token is the repo name. If no name remains, use the current directory's name. Default visibility is private.

1. If `git remote get-url origin` succeeds, stop and report the existing remote. Do not create a new repo.
2. If this is not a git repo, run `git init`. Ensure `.gitignore` ignores `.env*` but keeps `!.env.example`, plus `node_modules/` and other obvious build output.
3. Stage everything with `git add -A`. Scan the staged files for secrets: any real `.env*` file (not `.env.example`), and in `git diff --cached` the patterns `AKIA…`, `sk-…`, `ghp_…`, `rzp_live_…`, `rzp_test_…`, `mongodb+srv://user:pass@…`, `-----BEGIN … PRIVATE KEY-----`. If anything matches, unstage, stop, and report file and line only. Never print secret values.
4. If `--public` was given, ask me to confirm before creating anything. Do not proceed without a yes.
5. Commit with a plain message describing the work. Never add `Co-Authored-By` lines or "Generated with Claude Code". Claude must not appear as an author or contributor.
6. Run `gh repo create vedant1317/<name> --private --source . --push` (use `--public` instead only if confirmed).
7. Verify: `gh repo view vedant1317/<name> --json visibility` and `gh api repos/vedant1317/<name>/contributors --jq '.[].login'`. The contributors list must contain no bot or Claude login. GitHub can take a minute to update contributors, so an empty list means "not yet computed", not failure.
8. Report the repo URL, visibility, and contributors.
