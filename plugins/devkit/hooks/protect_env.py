#!/usr/bin/env python3
"""PreToolUse hook: stop Claude from reading or writing real .env files.

Allowed: .env.example / .env.sample / .env.template (safe to commit, no secrets).
Blocked: .env, .env.local, .env.production, ... via Read/Edit/Write/Grep or Bash.

Exit code 2 blocks the tool call; stderr is shown to Claude so it can ask the user.
"""
import json
import os
import re
import sys

SAFE_SUFFIXES = {"example", "sample", "template", "dist"}

# A ".env" token, optionally with a suffix, bounded by path/shell separators.
ENV_TOKEN = re.compile(r"""(?:^|[\s/'"=:<>(])\.env(?:\.([A-Za-z0-9_-]+))?(?=$|[\s'";|&)<>])""")


def is_secret_env_path(path: str) -> bool:
    name = os.path.basename(path or "")
    m = re.fullmatch(r"\.env(?:\.([A-Za-z0-9_-]+))?", name)
    return bool(m) and (m.group(1) or "").lower() not in SAFE_SUFFIXES


def command_touches_secret_env(cmd: str) -> bool:
    for m in ENV_TOKEN.finditer(cmd or ""):
        if (m.group(1) or "").lower() not in SAFE_SUFFIXES:
            return True
    return False


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0  # never break the session on malformed input

    tool = data.get("tool_name", "")
    params = data.get("tool_input") or {}

    if tool == "Bash":
        hit = command_touches_secret_env(params.get("command", ""))
    else:
        hit = is_secret_env_path(params.get("file_path") or params.get("path") or "")

    if hit:
        print(
            "Blocked by devkit: .env files hold secrets and stay unread. "
            "Use .env.example for variable names, or ask the user to make this change themselves.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
