---
name: python-engineering
description: Build and maintain Python projects at a professional standard — project layout,
  venv and dependency discipline, the fetch→parse→summarize pipeline pattern, error handling,
  logging, type hints, argparse CLIs, and config management. Use this whenever you touch a
  .py file in this handbook's projects (arcon and siblings), and especially when the user
  says "write a script", "clean up this script", "turn this into a proper project", "add a
  new stage/step", "why is this failing silently", "requirements.txt vs lock file", "set up
  a venv", "add a CLI flag", or when you see print() debugging, bare except:, hardcoded
  paths/regions, or a repo with no pyproject.toml and no requirements pin. Also load it
  before reviewing Python code (pairs with `code-review-standards`) or extending a pipeline
  (pairs with `feature-extension`). Do NOT use for AWS-specific API questions (see
  `aws-cloud-ops`) or for Node/React work (see `node-api`, `react-frontend`).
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

Single script (`audit_eips.py` alone) is correct when: one file, one purpose, no tests
beyond a smoke run, dependencies fit on one `pip install` line. The moment any of these
stops being true, promote to a package:

```
arcon/
├── pyproject.toml
├── README.md
├── .gitignore              # includes .venv/, __pycache__/, data/, .env
├── src/
│   └── arcon/
│       ├── __init__.py
│       ├── cli.py           # argparse entry point
│       ├── config.py        # constants (regions, thresholds) — no secrets
│       ├── fetch.py         # stage 1: API → raw JSON on disk
│       ├── parse.py         # stage 2: raw JSON → structured records
│       └── summarize.py     # stage 3: records → report
├── tests/
│   └── test_parse.py        # parse is the most testable stage — start there
└── data/                    # gitignored; raw/ and parsed/ live here
```

Minimal `pyproject.toml` (as of early 2026):

```toml
[project]
name = "arcon"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["boto3>=1.34", "requests>=2.31"]

[project.scripts]
arcon = "arcon.cli:main"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
```

Use the `src/` layout, not a flat package at repo root. Why: with a flat layout, tests can
accidentally import the uninstalled working-copy package and pass while the installed
package is broken; `src/` forces `pip install -e .` and catches packaging mistakes early.

**Verify:** `pip install -e .` succeeds in a clean venv and `arcon --help` runs.

### 2. Environment and dependency discipline

One venv per project, inside the project, gitignored:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

As of early 2026, prefer `uv` when available — it is a drop-in, much faster replacement
(`uv venv`, `uv pip install`, `uv lock`); see `references/tooling.md` for setup. Plain
venv + pip is always an acceptable fallback and what the commands here assume.

Pinning: distinguish *what you want* from *what you got*.

- **What you want** — direct dependencies with loose bounds — lives in `pyproject.toml`
  (packages) or `requirements.in` (script projects): `boto3>=1.34`.
- **What you got** — the full, exact, transitive set — lives in a lock file:
  `uv lock` / `pip-compile requirements.in` → `requirements.txt`, or at minimum
  `pip freeze > requirements.txt`. This file is what CI and other machines install from.

Never hand-edit the lock output. Never install from an unpinned list on a machine you care
about — "it worked yesterday" bugs are almost always an unpinned transitive dependency.

**Verify (fresh clone test):** in a temp dir, clone, create a venv, install from the lock,
run the entry point. If any step needs knowledge not in the README, fix the README —
see `documentation`.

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

Rules, with the why:

- **Raise, don't return sentinels.** A caller can forget to check a return code; it cannot
  forget an exception. Define a small exception hierarchy when callers need to distinguish
  cases (`class FetchError(Exception)`), otherwise let the library's exception propagate.
- **Catch narrowly, at the level that can act.** `except botocore.exceptions.ClientError`
  where you can handle throttling; never `except Exception:` except at the very top of the
  CLI to log-and-exit-nonzero.
- **Retry network calls with exponential backoff + jitter**, bounded attempts, then raise:

```python
import logging, random, time

log = logging.getLogger(__name__)

def with_retry(fn, *, attempts: int = 5, base: float = 1.0, retryable: tuple = ()):
    """Call fn(); retry on `retryable` exceptions with exponential backoff."""
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except retryable as exc:
            if attempt == attempts:
                raise
            delay = min(base * 2 ** (attempt - 1) + random.uniform(0, 1), 60)
            log.warning("attempt %d/%d failed (%s); retrying in %.1fs",
                        attempt, attempts, exc, delay)
            time.sleep(delay)
```

  Note: boto3 has built-in retries (`aws-cloud-ops` covers configuring them) — do not
  stack this wrapper on top of boto3 calls; use it for `requests` and other raw HTTP.
- **Exit codes at the CLI boundary:** 0 success, non-zero failure, message to stderr.
  `sys.exit(main())` with `main() -> int` makes this testable.

**Verify:** kill the network mid-run (or point at a bogus endpoint). The run must end with
a non-zero exit and a log line saying what failed and after how many retries — not a
half-written output file. If a partial file is possible, write to a temp path and
`os.replace()` at the end (atomic on the same filesystem).

### 5. Logging setup

Configure once, in the CLI entry point only — never in library modules (they just do
`log = logging.getLogger(__name__)`):

```python
import logging

def setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("botocore").setLevel(logging.WARNING)  # boto3 is chatty at DEBUG
```

Level guide: DEBUG = per-item detail, INFO = stage progress ("fetched 1,204 events"),
WARNING = recovered problems (retry succeeded, record skipped), ERROR = the run is failing.
Every WARNING/ERROR must contain the identifying detail needed to act (which key, which
file, which page) — "something went wrong" logs are rejected in review.

**Verify:** `grep -rn "print(" src/` returns only the summarize/report output paths.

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

One entry point, one subcommand per pipeline stage plus `run-all`:

```python
import argparse, sys

def main() -> int:
    parser = argparse.ArgumentParser(prog="arcon", description="AWS audit toolkit")
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("--env", choices=["uat", "prod"], default="uat",
                        help="target environment (default: uat)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_fetch = sub.add_parser("fetch", help="pull raw data from AWS APIs")
    p_fetch.add_argument("--days", type=int, default=7, help="lookback window")
    sub.add_parser("parse", help="normalize raw data")
    sub.add_parser("summarize", help="produce the report")

    args = parser.parse_args()
    setup_logging(args.verbose)
    return {"fetch": cmd_fetch, "parse": cmd_parse, "summarize": cmd_summarize}[args.command](args)

if __name__ == "__main__":
    sys.exit(main())
```

Rules: every flag has `help=`; destructive or costly actions default to the safe choice
(default env is uat, never prod); anything that mutates real resources takes an explicit
`--apply`/`--no-dry-run` flag (see `aws-cloud-ops` for the rationale).

**Verify:** `arcon --help` and `arcon fetch --help` fully explain the tool to someone who
has never seen the code.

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
