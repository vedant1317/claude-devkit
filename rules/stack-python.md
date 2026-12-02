---
paths:
  - "**/*.py"
  - "**/pyproject.toml"
---
# Python stack

- Use `uv` and the project `.venv`. Never `pip install` globally.
- Add dependencies with `uv add`; run tools with `uv run`.
- Target the project's declared Python version; no syntax newer than it.
- Keep scripts runnable from the repo root with `uv run`.
