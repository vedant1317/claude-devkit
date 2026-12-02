#!/usr/bin/env python3
"""PreToolUse hook: block AI attribution in git commits and PR text.

Exit 2 blocks the command; exit 0 allows. Fails open on unexpected input.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
from typing import Optional

ATTRIBUTION_RE = re.compile(
    r"co-authored-by:[^\n]*(?:claude|anthropic)"
    r"|noreply@anthropic\.com"
    r"|generated with \[?claude code",
    re.IGNORECASE,
)
SEGMENT_SPLIT_RE = re.compile(r"&&|\|\||[;|&\n(`]")
_PREFIX = r"^\s*(?:\$\(|[({])*\s*(?:\w+=\S*\s+)*"
_GIT_COMMIT = r"git(?:\s+(?:-C\s+\S+|-c\s+\S+|--\S+))*\s+commit\b"
GIT_COMMIT_RE = re.compile(_PREFIX + _GIT_COMMIT)
COMMIT_RE = re.compile(_PREFIX + "(?:" + _GIT_COMMIT + r"|gh\s+pr\s+(?:create|edit)\b)")


def find_attribution(text: str) -> Optional[str]:
    """Return the matched attribution phrase, or None."""
    m = ATTRIBUTION_RE.search(text or "")
    return m.group(0) if m else None


def is_commit_or_pr(cmd: str) -> bool:
    """True if any command segment is git commit / gh pr create / gh pr edit."""
    return any(COMMIT_RE.search(seg) for seg in SEGMENT_SPLIT_RE.split(cmd or ""))


def _message_files(cmd: str) -> list:
    """Paths given to `git commit -F <path>` / `--file=<path>`."""
    paths = []
    for seg in SEGMENT_SPLIT_RE.split(cmd):
        if not GIT_COMMIT_RE.search(seg):
            continue
        try:
            tokens = shlex.split(seg)
        except ValueError:
            continue
        for i, tok in enumerate(tokens):
            if tok in ("-F", "--file") and i + 1 < len(tokens):
                paths.append(tokens[i + 1])
            elif tok.startswith("--file="):
                paths.append(tok[len("--file="):])
            elif tok.startswith("-F") and len(tok) > 2 and not tok.startswith("--"):
                paths.append(tok[2:])
    return paths


def _read_file(path: str, cwd: Optional[str]) -> str:
    if path == "-":
        return ""
    full = path if os.path.isabs(path) else os.path.join(cwd or os.getcwd(), path)
    try:
        with open(full, "r", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def main() -> int:
    try:
        data = json.load(sys.stdin)
        if not isinstance(data, dict) or data.get("tool_name") != "Bash":
            return 0
        tool_input = data.get("tool_input")
        if not isinstance(tool_input, dict):
            return 0
        cmd = tool_input.get("command")
        if not isinstance(cmd, str) or not is_commit_or_pr(cmd):
            return 0
        cwd = data.get("cwd") or tool_input.get("cwd")
        if not isinstance(cwd, str):
            cwd = None
        text = cmd
        for path in _message_files(cmd):
            text += "\n" + _read_file(path, cwd)
        match = find_attribution(text)
    except Exception:
        return 0
    if match:
        sys.stderr.write(
            'Blocked by devkit: remove the AI attribution ("%s") — this user does not '
            "want Claude listed as a contributor. Re-run without it.\n" % match
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
