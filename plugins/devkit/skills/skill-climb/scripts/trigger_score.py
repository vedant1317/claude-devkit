#!/usr/bin/env python3
"""Score how often the right skill fires, for hill climbing on skill descriptions.

  trigger_score.py score --plugin DIR --out FILE [--set climb|holdout] [--model M]
                         [--runs N] [--only TEXT,TEXT] [-j N] [--max-usd N]
  trigger_score.py compare BEFORE AFTER

`score` asks Claude each prompt in prompts.json in a throwaway project and stops at its first
reply: the skills invoked there are the result. It runs in the user's real setup, so other
plugins compete, with DIR standing in for the installed plugin. Only Skill, Read, Glob and Grep
are available, so nothing can be changed. A case with an empty `accept` passes when no skill of
the plugin under test fires. Stdlib only, Python 3.9+.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import math
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

PROMPTS = Path(__file__).resolve().parent.parent / "prompts.json"
PRICE = {"opus": (4, 20), "sonnet": (2, 10), "haiku": (1, 5)}  # rough $/M fitted to observed costs; spend cap only
FIXTURE = {
    "package.json": '{"name": "app", "private": true, "scripts": {"dev": "vite"}}\n',
    "README.md": "# App\n\nA small web app.\n",
    "server/index.js": "import express from 'express';\nconst app = express();\napp.listen(3000);\n",
    "src/App.jsx": "export default function App() {\n  return <h1>App</h1>;\n}\n",
}


def first_reply(lines) -> dict:
    """Skills invoked in the first assistant reply (one message id, however many events)."""
    out = {"skills": [], "tools": [], "usage": {}, "replied": False}
    mid = None
    for line in lines:
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") == "assistant":
            msg = ev.get("message", {})
            if mid is None:
                mid = msg.get("id")
            elif msg.get("id") != mid:
                break
            out["replied"] = True
            out["usage"] = msg.get("usage") or out["usage"]
            for block in msg.get("content", []):
                if block.get("type") == "tool_use":
                    out["tools"].append(block["name"])
                    if block["name"] == "Skill":
                        out["skills"].append(block["input"].get("skill", ""))
        elif out["replied"] and ev.get("type") in ("user", "result"):
            break
        elif ev.get("type") == "result" and ev.get("is_error"):
            out["error"] = str(ev.get("result"))[:200]
            break
    return out


def grade(case: dict, skills: list, plugin: str = "devkit") -> bool:
    if case["accept"]:
        return any(s in case["accept"] for s in skills)
    return not any(s.startswith(plugin + ":") for s in skills)


def est_cost(usage: dict, model: str) -> float:
    inp, outp = PRICE.get(model, PRICE["opus"])
    return (usage.get("input_tokens", 0) * inp + usage.get("cache_creation_input_tokens", 0) * inp * 2
            + usage.get("cache_read_input_tokens", 0) * inp * 0.1 + usage.get("output_tokens", 0) * outp) / 1e6


def ask(prompt: str, plugin_dir: str, model: str, timeout: int = 120) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "app"
        for rel, text in FIXTURE.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text)
        cmd = ["claude", "-p", prompt, "--model", model, "--output-format", "stream-json", "--verbose",
               "--tools", "Skill,Read,Glob,Grep", "--strict-mcp-config", "--no-session-persistence",
               "--plugin-dir", plugin_dir]
        proc = subprocess.Popen(cmd, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True)
        timer = threading.Timer(timeout, proc.kill)
        timer.start()
        try:
            return first_reply(proc.stdout)
        finally:
            timer.cancel()
            proc.kill()
            proc.wait()


def summarize(results: list) -> dict:
    ok = [r for r in results if not r.get("error")]
    passed = sum(r["passes"] / r["runs"] for r in ok)
    return {"score": round(passed, 2), "of": len(ok), "errors": len(results) - len(ok),
            "pct": round(100 * passed / len(ok), 1) if ok else 0.0}


def compare(before: dict, after: dict) -> dict:
    if [before[k] for k in ("set", "model", "prompts")] != [after[k] for k in ("set", "model", "prompts")]:
        raise ValueError("runs differ in set, model or prompts; only like-for-like scores compare")
    b = {r["id"]: r["passes"] / r["runs"] for r in before["results"] if not r.get("error")}
    a = {r["id"]: r["passes"] / r["runs"] for r in after["results"] if not r.get("error")}
    both = sorted(a.keys() & b.keys())
    fixed = [i for i in both if a[i] > b[i]]
    broken = [i for i in both if a[i] < b[i]]
    n, k = len(fixed) + len(broken), len(fixed)
    p = sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n if n else 1.0
    return {"fixed": fixed, "broken": broken, "net": round(sum(a[i] - b[i] for i in both), 2),
            "chance": round(p, 3), "compared": len(both)}


def cmd_score(args) -> int:
    cases = [c for c in json.loads(PROMPTS.read_text()) if c["set"] == args.set
             and any(t in c["id"] for t in args.only.split(","))]
    if not (Path(args.plugin) / ".claude-plugin" / "plugin.json").exists():
        print(f"error: no plugin at {args.plugin}", file=sys.stderr)
        return 1
    plugin_dir, spent, lock = str(Path(args.plugin).resolve()), [0.0], threading.Lock()

    def one(case):
        seen, passes = [], 0
        for _ in range(args.runs):
            if spent[0] > args.max_usd:
                return {"id": case["id"], "error": "spend cap reached"}
            r = ask(case["prompt"], plugin_dir, args.model)
            if not r["replied"]:
                return {"id": case["id"], "error": r.get("error", "no reply")}
            with lock:
                spent[0] += est_cost(r["usage"], args.model)
            seen.append(r["skills"])
            passes += grade(case, r["skills"])
        return {"id": case["id"], "runs": args.runs, "passes": passes, "fired": seen}

    with cf.ThreadPoolExecutor(args.j) as pool:
        results = list(pool.map(one, cases))
    rep = {"set": args.set, "model": args.model, "only": args.only, "prompts": hash_prompts(cases),
           "summary": summarize(results), "est_usd": round(spent[0], 2), "results": results}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(rep, indent=1) + "\n")
    s = rep["summary"]
    print(f"{args.set} on {args.model}: {s['score']}/{s['of']} ({s['pct']}%), errors {s['errors']}, ~${rep['est_usd']}")
    for r in results:
        if r.get("error"):
            print(f"  ERROR {r['id']}: {r['error']}")
        elif r["passes"] < r["runs"]:
            print(f"  miss {r['id']} {r['passes']}/{r['runs']}: fired {r['fired']}")
    return 1 if s["errors"] else 0


def hash_prompts(cases: list) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest()[:12]


def cmd_compare(args) -> int:
    try:
        r = compare(json.loads(Path(args.before).read_text()), json.loads(Path(args.after).read_text()))
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(json.dumps(r, indent=1))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("score")
    s.add_argument("--plugin", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--set", choices=("climb", "holdout"), default="climb")
    s.add_argument("--model", default="sonnet")
    s.add_argument("--runs", type=int, default=1)
    s.add_argument("--only", default="", help="comma-separated: only cases whose id contains one of these")
    s.add_argument("--max-usd", type=float, default=5.0, help="stop starting new runs past this estimate")
    s.add_argument("-j", type=int, default=4)
    s.set_defaults(fn=cmd_score)
    c = sub.add_parser("compare")
    c.add_argument("before")
    c.add_argument("after")
    c.set_defaults(fn=cmd_compare)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
