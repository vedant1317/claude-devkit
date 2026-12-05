# Environment and dependency discipline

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
