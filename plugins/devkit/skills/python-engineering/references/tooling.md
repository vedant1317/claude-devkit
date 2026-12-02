# Python Toolchain (as of early 2026)

The house toolchain: **uv** (environments + dependencies), **ruff** (lint + format),
**pytest** (tests). All three are stable, fast, and boring — that is the point. Versions
and flags below are correct as of early 2026; if a command errors on a newer version,
check its `--help` before assuming the project is broken.

## uv — environments and dependencies

`uv` (from Astral) replaces the venv + pip + pip-tools stack with one fast binary. It is
the default for new projects; plain `python3 -m venv` + `pip` remains acceptable and every
SKILL.md command has a pip equivalent.

Install (macOS/Linux):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
# or: brew install uv
uv --version
```

### Project mode (packages with pyproject.toml) — preferred

```bash
uv init --package arcon --python 3.11   # scaffolds pyproject.toml + src/ layout
cd arcon
uv add boto3 requests                    # adds to pyproject.toml AND updates uv.lock
uv add --dev ruff pytest                 # dev-only dependencies
uv sync                                  # create/refresh .venv from the lock file
uv run arcon --help                      # run inside the env without activating
uv run pytest
```

Commit both `pyproject.toml` and `uv.lock`. `uv sync` on any machine reproduces the exact
environment — this *is* the fresh-clone story. To upgrade deliberately:
`uv lock --upgrade-package boto3`, then run tests, then commit the lock diff.

### Pip-compatible mode (existing requirements.txt projects)

```bash
uv venv                                  # creates .venv
source .venv/bin/activate
uv pip install -r requirements.txt       # drop-in pip, ~10-100x faster
uv pip compile requirements.in -o requirements.txt   # pip-tools-style locking
```

Migration path for an old script project: write direct deps into `requirements.in`
(loose bounds), `uv pip compile` to produce the pinned `requirements.txt`, commit both.
Later, when the project earns a `pyproject.toml` (see SKILL.md step 1), move to project
mode.

### Fallback without uv

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # pinned file
pip freeze > requirements.txt            # cruder lock; captures whatever is installed
```

`pip freeze` is inferior to a compiled lock (it can capture stray manually-installed
packages), but it beats no pin. Never ship an unpinned requirements list.

**Verify any of the above:** delete `.venv`, recreate from the lock, run the test suite.

## ruff — lint and format in one tool

Ruff replaces flake8 + isort + black. Add to `pyproject.toml`:

```toml
[tool.ruff]
target-version = "py311"
line-length = 100
src = ["src", "tests"]

[tool.ruff.lint]
select = [
    "E", "F",      # pycodestyle errors + pyflakes (the baseline)
    "I",           # import sorting
    "B",           # bugbear: likely bugs (mutable default args, etc.)
    "UP",          # pyupgrade: modernize to 3.11+ idioms
    "BLE",         # blind except (catches `except Exception:` abuse)
    "T20",         # flags print() — allowlist report modules below
    "SIM",         # simplifications
    "RUF",         # ruff-native checks
]

[tool.ruff.lint.per-file-ignores]
"src/arcon/summarize.py" = ["T20"]   # printing IS this module's job
"tests/*" = ["T20"]
```

Commands:

```bash
uv run ruff check .            # lint;  add --fix for autofixes
uv run ruff format .           # format (black-compatible)
uv run ruff format --check .   # CI mode: fail if reformatting needed
```

Rules of use: run `ruff check --fix` and `ruff format` before every commit (or wire them
as a pre-commit hook — see `git-workflow`). Never silence a rule inline
(`# noqa`) without a trailing reason comment; repeated noqas on the same rule mean either
the config is wrong (change it here, deliberately) or the code is (fix it).

## pytest — configuration and shape

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q --strict-markers"
markers = [
    "integration: hits real AWS/network; excluded by default in CI",
]
```

House conventions:

- Tests live in `tests/`, named `test_<module>.py`; fixtures (redacted real API responses)
  in `tests/fixtures/` — see `references/pipeline-pattern.md` for why parse-stage fixture
  tests are the highest-value tests in a pipeline project.
- Offline by default: anything needing credentials/network is marked
  `@pytest.mark.integration` and CI runs `pytest -m "not integration"`. For mocking boto3
  specifically, use `botocore.stub.Stubber` or the `moto` library — recipes and the
  trade-off between them are in `aws-cloud-ops` → `references/boto3-recipes.md`.
- What to test, coverage expectations, and test-naming: `testing-and-validation`. This
  file only covers wiring.

```bash
uv run pytest                        # everything offline
uv run pytest -m integration         # the real-AWS suite, run manually pre-release
uv run pytest tests/test_parse.py -k malformed   # one case while debugging
```

## CI wiring (GitHub Actions, minimal)

```yaml
# .github/workflows/ci.yml
name: ci
on: [push, pull_request]
jobs:
  checks:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - run: uv sync --dev
      - run: uv run ruff check .
      - run: uv run ruff format --check .
      - run: uv run pytest -m "not integration"
```

Full CI/CD patterns (deploy, scheduled audit runs, secrets in Actions):
`deployment-cicd`.

## Type checking (optional tier)

Type *hints* are required at public boundaries (SKILL.md step 4); a type *checker* is
optional until the project has multiple contributors or a gnarly data model. When you add
one (as of early 2026): `uv add --dev mypy` with `strict = false` to start, or `pyright`
via the editor. Do not bolt strict mode onto an untyped codebase in one PR — see
`refactoring-and-quality` for incremental adoption.

## Tool-version troubleshooting

- `uv sync` fails on a lock built elsewhere → `uv lock` locally, diff, commit; usually a
  Python-version mismatch — pin with `.python-version` file.
- ruff flags hundreds of issues on legacy code → adopt in two commits: first
  `ruff format` (pure formatting, no behavior change), then `ruff check --fix` + manual
  fixes. Never mix formatting and logic changes in one commit (`git-workflow`).
- pytest can't import the package → the package isn't installed in the venv; `uv sync`
  (project mode) or `pip install -e .`. This is the src/-layout guard working as intended.
