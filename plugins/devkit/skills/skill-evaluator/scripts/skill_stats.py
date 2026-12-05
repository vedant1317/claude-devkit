#!/usr/bin/env python3
"""Measure skills and commands for the skill evaluator.

Usage: skill_stats.py <plugin-or-skills-dir> [--json] [--sprawl N]

Scans `skills/*/SKILL.md` and `commands/*.md` under the directory and reports, per item:
invocation (model or user), non-blank body lines, description words, context pointers and
the ones that do not resolve, negation count, and flags. Across items it reports sentences
duplicated in more than one file and the total always-loaded description words.

Facts only: the judgement (is this line a no-op, should this be disclosed) belongs to the
evaluator following writing-for-agents. Stdlib only, Python 3.9+.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SPRAWL_DEFAULT = 200
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
TICK_RE = re.compile(r"`(\$\{CLAUDE_PLUGIN_ROOT\}/[^`\s]+|(?:references|scripts)/[^`\s]+)`")
NEG_RE = re.compile(r"\b(never|do not|don't|must not|should not|shouldn't|avoid)\b", re.I)
SENT_RE = re.compile(r"(?<=[.!?])\s+")
FENCE_RE = re.compile(r"^```.*?^```", re.S | re.M)


def parse(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 4)
    if end == -1:
        return {}, text
    head, body = text[4:end], text[end + 4:]
    meta: dict = {}
    key = None
    for line in head.splitlines():
        if line[:1] in (" ", "\t") and key:
            meta[key] = (meta[key] + " " + line.strip()).strip()
            continue
        if ":" in line:
            key, val = line.split(":", 1)
            key, val = key.strip(), val.strip()
            meta[key] = "" if val in (">", ">-", "|", "|-") else val.strip('"').strip("'")
    return meta, body.lstrip("\n")


def pointers(body: str) -> list:
    body = FENCE_RE.sub("", body)  # code samples are not pointers
    found = []
    for m in LINK_RE.finditer(body):
        target = m.group(1).split("#", 1)[0]
        if target and not re.match(r"^[a-z]+:", target) and not target.startswith("/"):
            found.append(target)
    found += [m.group(1) for m in TICK_RE.finditer(body)]
    seen, out = set(), []
    for p in found:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def resolves(ptr: str, base: Path, plugin_root: Path) -> bool:
    if ptr.startswith("${CLAUDE_PLUGIN_ROOT}/"):
        return (plugin_root / ptr[len("${CLAUDE_PLUGIN_ROOT}/"):]).exists()
    return (base / ptr).exists()


def measure(path: Path, kind: str, plugin_root: Path, sprawl: int) -> dict:
    meta, body = parse(path.read_text())
    name = meta.get("name") or (path.parent.name if kind == "skill" else path.stem)
    invocation = "user" if meta.get("disable-model-invocation", "").lower() == "true" else "model"
    desc = meta.get("description", "")
    ptrs = pointers(body)
    broken = [p for p in ptrs if not resolves(p, path.parent, plugin_root)]
    flags = []
    if broken:
        flags.append("broken-pointer")
    lines = sum(1 for ln in body.splitlines() if ln.strip())
    if lines > sprawl:
        flags.append("sprawl")
    if invocation == "user" and re.search(r"\buse when\b|\btrigger", desc, re.I):
        flags.append("user-invoked-trigger-list")
    if invocation == "model" and not desc:
        flags.append("model-invoked-without-description")
    return {
        "name": name, "kind": kind, "path": str(path), "invocation": invocation,
        "body_lines": lines, "description_words": len(desc.split()),
        "pointers": ptrs, "broken_pointers": broken,
        "negations": len(NEG_RE.findall(body)), "flags": flags, "_body": body,
    }


def duplicates(items: list) -> list:
    where: dict = {}
    for it in items:
        text = FENCE_RE.sub("", it["_body"])
        for raw in SENT_RE.split(re.sub(r"\s+", " ", text)):
            s = raw.strip(" -*#>|").strip().lower()
            if len(s) >= 40:
                where.setdefault(s, set()).add(it["name"])
    return sorted(
        ({"sentence": s, "files": sorted(f)} for s, f in where.items() if len(f) > 1),
        key=lambda d: (-len(d["files"]), d["sentence"]),
    )


def scan(root: Path, sprawl: int = SPRAWL_DEFAULT) -> dict:
    root = Path(root)
    plugin_root = root
    items = [measure(p, "skill", plugin_root, sprawl) for p in sorted(root.glob("skills/*/SKILL.md"))]
    items += [measure(p, "command", plugin_root, sprawl) for p in sorted(root.glob("commands/*.md"))]
    dups = duplicates(items)
    for it in items:
        it.pop("_body")
    load = sum(i["description_words"] for i in items if i["invocation"] == "model")
    return {"items": items, "duplicates": dups, "context_load_words": load}


def markdown(rep: dict) -> str:
    out = ["| name | kind | invocation | body lines | desc words | pointers | negations | flags |",
           "|---|---|---|---|---|---|---|---|"]
    for i in sorted(rep["items"], key=lambda x: -x["body_lines"]):
        out.append(f"| {i['name']} | {i['kind']} | {i['invocation']} | {i['body_lines']} | "
                   f"{i['description_words']} | {len(i['pointers'])} | {i['negations']} | "
                   f"{', '.join(i['flags']) or '-'} |")
    out.append(f"\nAlways-loaded description words (model-invoked): {rep['context_load_words']}")
    broken = [(i["name"], p) for i in rep["items"] for p in i["broken_pointers"]]
    if broken:
        out.append("\nBroken pointers:\n" + "\n".join(f"- {n}: `{p}`" for n, p in broken))
    if rep["duplicates"]:
        out.append("\nSentences duplicated across files:")
        out += [f"- ({', '.join(d['files'])}) {d['sentence'][:120]}" for d in rep["duplicates"][:30]]
    return "\n".join(out)


def main(argv: list | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("dir")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--sprawl", type=int, default=SPRAWL_DEFAULT)
    a = ap.parse_args(argv)
    root = Path(a.dir)
    if not root.is_dir():
        print(f"error: directory not found: {root}", file=sys.stderr)
        return 1
    rep = scan(root, a.sprawl)
    print(json.dumps(rep, indent=2) if a.json else markdown(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
