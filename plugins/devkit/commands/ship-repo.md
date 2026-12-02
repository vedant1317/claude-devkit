---
description: Create a private GitHub repo under vedant1317 and push, with secret scan and no Claude attribution
argument-hint: "[repo-name] [--public]"
---

Publish the current project to GitHub. Arguments: `$ARGUMENTS`. Remove `--public` if present (it means public); the remaining token is the repo name. If no name remains, use the current directory's name. Default visibility is private.

1. If `git remote get-url origin` succeeds, stop and report the existing remote. Do not create a new repo.
2. If this is not a git repo, run `git init`. Ensure `.gitignore` ignores `.env*` but keeps `!.env.example`, plus `node_modules/` and other obvious build output.
3. Initial publish: show `git status --short`, then `git add -A`. Scan the staged files for secrets: any real `.env*` file (not `.env.example`), and in `git diff --cached` these regexes: `AKIA[0-9A-Z]{16}`, `sk-ant-[A-Za-z0-9_-]{20,}`, `sk-[A-Za-z0-9]{32,}`, `gh[pousr]_[A-Za-z0-9]{36}`, `github_pat_[A-Za-z0-9_]{40,}`, `rzp_(live|test)_[A-Za-z0-9]{14,}`, `mongodb(\+srv)?://[^:/[:space:]]+:[^@<$*{[:space:]][^@[:space:]]*@`, `-----BEGIN [A-Z ]*PRIVATE KEY-----`. If anything matches, unstage with `git reset -q` (no path; the protect_env hook blocks path-specific git commands on `.env` files), stop, and report file and line only. To fix `.gitignore`, use the Edit tool, not shell redirection. Never print secret values.
   History scan: if `git rev-parse --verify HEAD` succeeds, run these read-only scans before the push step and stop on any match, reporting commit and file only (never values). Never offer to rewrite history without my explicit consent.
   - `git log --all --format='%H %B' | grep -inE 'co-authored-by:.*(claude|anthropic)|noreply@anthropic\.com|generated with \[?claude code'`
   - `git log --all -p` grepped with the same key regexes as above.
   - `git log --all --name-only --format= | grep -E '(^|/)\.env($|\.)' | grep -vE '\.(example|sample|template)$'`
4. If `--public` was given, ask me to confirm before creating anything. Do not proceed without a yes.
5. Commit with a plain message describing the work. Never add `Co-Authored-By` lines or "Generated with Claude Code". Claude must not appear as an author or contributor.
6. Run `gh repo create vedant1317/<name> --private --source . --push` (use `--public` instead only if confirmed).
7. Verify: `gh repo view vedant1317/<name> --json visibility` and `gh api repos/vedant1317/<name>/contributors --jq '.[].login'`. The contributors list must contain no bot or Claude login. The API may not count co-author trailers, so also re-run the trailer grep from step 3 (`git log --all --format='%H %B' | grep -inE 'co-authored-by:.*(claude|anthropic)|noreply@anthropic\.com|generated with \[?claude code'`); it must be empty. GitHub can take a minute to update contributors, so an empty list means "not yet computed", not failure.
8. Report the repo URL, visibility, and contributors.
