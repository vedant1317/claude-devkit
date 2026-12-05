---
name: python-engineering
description: "Python projects: scripts and pipelines, venv and dependencies, CLIs, logging and error handling, project structure, Python code review."
---

# Python Engineering

## Purpose

Make any Python work in this handbook — one-off scripts, the arcon audit tooling, future
services — behave like a professional built it: reproducible on a clean machine, safe to
re-run, loud when it fails, and structured so the next person (or model) can extend it
without archaeology. The outcome this skill guarantees: a project that passes the
"fresh clone test" and a pipeline whose stages can each be re-run without damage.

## The standard

A professionally done Python project, checkable:

- **Reproducible environment.** A fresh clone + the README's setup commands yields a working
  run. Dependencies are pinned (exact versions in a lock or `pip freeze` output), and the
  Python version is stated (`requires-python` in `pyproject.toml` or in the README).
  Python 3.11+ is the house floor.
- **Right-sized layout.** A tool that is one file with < ~200 lines and ≤ 3 dependencies may
  stay a single script. Anything with multiple modules, shared helpers, tests, or more than
  one entry point becomes a package with `pyproject.toml`. There is no in-between "folder of
  loose scripts importing each other via sys.path hacks" — that is the layout that rots.
- **Pipeline shape for data work.** Fetch → parse → summarize, as separate re-runnable
  stages, with raw fetched data written to disk before any parsing. Why: when parsing logic
  changes (it always does), you re-parse from saved raw data instead of re-hitting a
  rate-limited API. See `references/pipeline-pattern.md`.
- **Failures are exceptions, not return codes or silence.** No function returns `None`/`-1`
  to signal error while the caller ignores it. No `except Exception: pass`. Network calls
  retry with exponential backoff, then raise.
- **Logging, not print.** `print()` appears only in code whose job is printing (a
  `summarize` stage writing its report to stdout, a CLI's user-facing output). Everything
  diagnostic goes through `logging` with timestamps and levels.
- **Type hints where they pay.** All public function signatures and anything returning a
  non-obvious shape (dicts of dicts) are annotated. Do not chase 100% coverage inside
  private helpers; do annotate boundaries.
- **CLI over editing constants.** Anything a user chooses per-run (environment, date range,
  output path) is an argparse flag with a help string, not a value they edit in `config.py`.
- **No secrets in code, ever.** Config splits three ways: stable constants in a module,
  per-machine/per-env values in environment variables, secrets in env vars or a secrets
  manager — never committed. See Workflow step 6.

## Workflow

### 1. Choose the layout deliberately

When creating a project, adding a module or moving files, read [`references/layout.md`](references/layout.md).

### 2. Environment and dependency discipline

When setting up a venv or adding, pinning or upgrading dependencies, read [`references/environment.md`](references/environment.md).

### 3. Structure data work as a pipeline

For anything that pulls data from an API and reports on it (the arcon CloudTrail flow is
the canonical example): three stages, each idempotent and independently re-runnable, raw
data preserved on disk between stages. Read `references/pipeline-pattern.md` before writing
stage one — it contains the full worked example including file naming, idempotency rules,
and the re-run contract.

The one-paragraph version: `fetch` writes raw API responses to
`data/raw/<source>/<date>.json` and never transforms them; `parse` reads raw files and
writes normalized records to `data/parsed/`; `summarize` reads parsed records and produces
the human-facing report. Each stage is a CLI subcommand. Re-running any stage overwrites
its own output deterministically and touches nothing upstream.

**Verify:** run `fetch`, then run `parse` twice — the second run must produce byte-identical
output. Then delete `data/parsed/` and re-run `parse` without re-fetching — it must succeed.

### 4. Error handling — loud, retried, then fatal

When writing error handling, retries or exit codes, read [`references/errors.md`](references/errors.md).

### 5. Logging setup

When setting up or changing logging, read [`references/logging.md`](references/logging.md).

### 6. Config management — three tiers

| Tier | Examples (arcon) | Where it lives |
|---|---|---|
| Stable constants | `REGION = "ap-south-1"`, `KEY_AGE_LIMIT_DAYS = 90`, output paths | `config.py` module, committed |
| Per-env / per-machine | `ARCON_ENV=uat`, AWS profile name, log level | Environment variables (or CLI flags), `.env` for local dev only |
| Secrets | API tokens, anything credential-shaped | Env vars / secrets manager; NEVER in `config.py`, never committed. AWS creds specifically: named profiles, see `aws-cloud-ops` |

`.env` is a local convenience loaded with `python-dotenv`; commit `.env.example` with
placeholder values, gitignore `.env` (see `project-bootstrap` and `security-baseline`).
When env-var config grows past ~5 values or needs validation, graduate to
`pydantic-settings` (a `BaseSettings` class that reads env vars, validates types, and
fails at startup with a clear message instead of failing mid-run) — but do not introduce
it for two variables; a constants module plus `os.environ` is fine at small scale.

**Verify:** `grep -rEn "(AKIA[0-9A-Z]{16}|aws_secret|sk-)" src/` returns nothing, and
switching `--env uat` → `--env prod` requires zero code edits.

### 7. CLI ergonomics — argparse subcommands

When adding or changing a command-line interface, read [`references/cli.md`](references/cli.md).

### 8. Tests and lint before done

Minimum bar: `ruff check` and `ruff format --check` pass, and the parse stage has tests
against saved fixture files (real raw API output, secrets redacted, committed under
`tests/fixtures/`). Parsing is where the bugs live and it needs no network to test.
Setup for ruff/pytest/uv: `references/tooling.md`. What to test and how deep:
`testing-and-validation`.

## Definition of done

- [ ] Fresh clone test passes: clean venv, install from lock/requirements, entry point runs,
      using only README instructions.
- [ ] Dependencies pinned exactly in a lock file or frozen requirements.txt; direct deps
      declared separately with bounds.
- [ ] `ruff check .` and `ruff format --check .` exit 0.
- [ ] Pipeline stages individually re-runnable; re-running `parse` without `fetch` works;
      second identical run produces identical output.
- [ ] `grep -rn "print(" src/` shows only intentional report output; no bare `except:` or
      `except Exception: pass` anywhere (`ruff` rules E722/BLE001 catch these).
- [ ] Every network call path has bounded retry with backoff, and failure ends the run
      non-zero with an actionable log line.
- [ ] Public function signatures type-annotated; `--env`/paths/dates are CLI flags, not
      edited constants; no secrets in the repo (run the grep from step 6).
- [ ] Parse stage has fixture-based tests that pass offline.

## Failure modes

- **Global pip installs / "works on my machine".** Symptom: script runs for the author,
  `ModuleNotFoundError` for everyone else; or breaks when an unrelated project upgrades a
  shared package. Correction: venv per project + lock file; re-run the fresh clone test.
- **Parsing inside fetch.** Symptom: a field-extraction bug forces re-downloading days of
  CloudTrail data, burning hours against rate limits. Correction: fetch writes raw responses
  verbatim; all interpretation happens in parse. This is the single highest-leverage rule in
  this skill — see `references/pipeline-pattern.md`.
- **Silent failure via broad except.** Symptom: report says "0 findings" and everyone
  relaxes; actually the fetch threw, was swallowed by `except Exception: pass`, and the run
  summarized stale or empty data. Correction: catch narrowly, log at WARNING+ with detail,
  and make empty-input a hard error in summarize ("refuse to report on zero records unless
  `--allow-empty`").
- **print-debugging left in / no timestamps.** Symptom: an overnight run fails and nobody
  can tell when or in which stage because output is undated prints. Correction: logging
  config from step 5; prints only in report output.
- **One 800-line script with copy-pasted variants** (`audit_final_v2_PROD.py`). Symptom:
  fixes applied to one copy and not the others; nobody knows which is live. Correction:
  promote to the package layout, one code path, `--env` flag for variants; see
  `refactoring-and-quality` for how to do the migration safely.
- **Editing config.py to change run parameters.** Symptom: someone flips `ENV = "prod"` to
  test, forgets, and the next cron run audits (or worse, mutates) the wrong account.
  Correction: run-varying values are CLI flags with safe defaults; `config.py` holds only
  true constants.
- **Pinning nothing — or pinning by hand-editing.** Symptom: CI green Monday, red Tuesday,
  no code change (transitive dep released); or a hand-edited requirements.txt that
  contradicts what is actually installed. Correction: regenerate the lock with
  `uv lock`/`pip-compile`/`pip freeze`; treat it as build output, not source.
- **Retry without backoff or bound.** Symptom: tight retry loop hammers a throttled API,
  makes throttling worse, and runs forever. Correction: exponential backoff + jitter,
  bounded attempts, then raise (step 4 snippet).

## References

- `references/pipeline-pattern.md` — read before building or extending any
  fetch→parse→summarize tool. Full worked example (CloudTrail-shaped), stage contracts,
  idempotency and re-run rules, directory/file naming.
- `references/tooling.md` — read when setting up or upgrading a project's toolchain:
  uv, ruff, and pytest configuration as of early 2026, with copy-pasteable config blocks.

Related skills: `project-bootstrap` (starting the repo), `aws-cloud-ops` (boto3, credentials,
audit domain), `testing-and-validation` (what to test), `code-review-standards` (review
checklist), `refactoring-and-quality` (restructuring safely), `debugging`, `git-workflow`,
`security-baseline` (secrets handling), `documentation`, `ai-llm-apps` (when the pipeline
grows an LLM step), and `handbook` for the index.
