#!/usr/bin/env python3
"""UserPromptSubmit hook: block prompts that contain pasted secrets.

Exit code 2 blocks the prompt (it is erased, never sent) and shows stderr to
the user. Add #allow-secret to the prompt to send it anyway.
"""
from __future__ import annotations

import json
import re
import sys
from typing import Optional

OVERRIDE_TAG = "#allow-secret"

PATTERNS = [
    ("AWS access key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Anthropic key", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")),
    ("API key (sk-)", re.compile(r"sk-[A-Za-z0-9]{32,}")),
    ("GitHub token", re.compile(r"gh[pousr]_[A-Za-z0-9]{36}")),
    ("GitHub token", re.compile(r"github_pat_[A-Za-z0-9_]{40,}")),
    ("Razorpay key", re.compile(r"rzp_(?:live|test)_[A-Za-z0-9]{14,}")),
    ("MongoDB URI with password", re.compile(r"mongodb(?:\+srv)?://[^:\s/]+:(?![<$*{])[^@\s]+@")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]

TOKEN = re.compile(r"[A-Za-z0-9_\-]{20,}")
LABELS = ("secret", "api key", "apikey", "token", "password")
WINDOW = 40


MAX_TOKEN_LEN = 128
SEGMENT = re.compile(r"[A-Z][a-z]+|[a-z]+|[A-Z]+(?![a-z])|[0-9]+")


def _mixed(token: str) -> bool:
    return (any(c.isupper() for c in token)
            and any(c.islower() for c in token)
            and sum(c.isdigit() for c in token) >= 2)


def _identifier_shaped(token: str) -> bool:
    """True for camelCase / kebab / snake identifiers made of word-like segments.

    Random secrets flip case every character or two, so most of their letters
    sit in short segments; identifiers keep most letters in words of 3+ chars
    that are lowercase or Capitalized.
    """
    letters = wordy = 0
    for seg in SEGMENT.findall(token):
        if seg.isdigit():
            continue
        letters += len(seg)
        if len(seg) >= 3 and (seg.islower() or (seg[0].isupper() and seg[1:].islower())):
            wordy += len(seg)
    return letters > 0 and wordy / letters >= 0.7


def detect_secret(prompt: str) -> Optional[str]:
    """Return a kind label if the prompt looks like it holds a secret, else None."""
    if OVERRIDE_TAG in prompt:
        return None
    for kind, pattern in PATTERNS:
        if pattern.search(prompt):
            return kind
    lowered = prompt.lower()
    for m in TOKEN.finditer(prompt):
        tok = m.group()
        if len(tok) > MAX_TOKEN_LEN or not _mixed(tok) or _identifier_shaped(tok):
            continue
        if lowered[max(0, m.start() - 7):m.start()] == "base64,":
            continue
        near = lowered[max(0, m.start() - WINDOW):m.start()] + " " + lowered[m.end():m.end() + WINDOW]
        if any(label in near for label in LABELS):
            return "labelled secret"
    return None


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    prompt = data.get("prompt") if isinstance(data, dict) else None
    if not isinstance(prompt, str):
        return 0
    kind = detect_secret(prompt)
    if kind:
        print(
            f"devkit: that looks like a {kind}. Prompt not sent. Put it in .env "
            "(Claude can't read it there) and refer to it by name. If it was "
            "already shared anywhere, rotate it. Add #allow-secret to send anyway.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
