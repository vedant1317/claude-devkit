"""Shared helpers for testing plugin hook scripts."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOKS_DIR = REPO_ROOT / "plugins" / "devkit" / "hooks"


def run_hook(script: str, payload: dict | str) -> tuple[int, str]:
    """Run a hook script with a PreToolUse payload on stdin.

    dict payloads are JSON-encoded; str payloads are sent raw.
    Returns (exit_code, stderr).
    """
    stdin = json.dumps(payload) if isinstance(payload, dict) else payload
    result = subprocess.run(
        [sys.executable, str(HOOKS_DIR / script)],
        input=stdin,
        capture_output=True,
        text=True,
    )
    return result.returncode, result.stderr
