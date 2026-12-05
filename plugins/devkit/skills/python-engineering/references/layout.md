# Choose the layout deliberately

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
