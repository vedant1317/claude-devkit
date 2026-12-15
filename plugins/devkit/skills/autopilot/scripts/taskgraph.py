#!/usr/bin/env python3
"""Task graph and run state for the devkit autopilot pipeline.

The orchestrator (main Claude session) is the only writer of the plan file.
This script keeps the deterministic parts out of the model's hands:

  check                       validate the plan (schema, deps, cycles, file ownership)
  waves                       print dependency levels as JSON
  ready [--max N]             print task ids that can start now (deps done, pending)
  summary                     markdown progress table
  show ID                     task JSON plus commands/shared/base_branch, for briefs
  phase [NAME]                get or set the pipeline phase
  set ID key=value ...        update status / branch / worktree / note
  deps ID [--add X] [--remove Y]   change a task's dependencies (validated)
  add JSON [--before ID]      append a task; --before makes ID wait for it (validated)
  scope ID [FILE...|-]        check changed files (default: the task branch diff) against ownership
  start ID                    create the task's worktree + branch from base_branch
  sync ID                     merge the latest base_branch into the task's worktree
  merge ID                    merge a reviewed task branch into base_branch (the only way to "done")
  reset ID [--force]          discard a task's worktree/branch and set it pending (capped)
  cleanup                     remove worktrees/branches left by done or cancelled tasks
  find [DIR]                  locate autopilot runs under DIR (for --resume)

Invariant enforced by `check`: two tasks that are not ordered by dependencies
never own overlapping paths, so every task `ready` returns can run in parallel.

Ownership patterns use `*` (within a path segment) and `**` (across segments).
Brackets and parentheses are literal, so Next.js/SvelteKit routes such as
`app/items/[id]/` and `app/(marketing)/` can be owned as written.

Stdlib only, Python 3.9+. Exit 0 on success, 1 with a message on stderr otherwise.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

PLAN_DEFAULT = ".autopilot/plan.json"
WORKTREES_SUFFIX = "-worktrees"  # task worktrees live in <root>-worktrees/<id>, outside the repo
BRANCH_PREFIX = "autopilot/"
EXCLUDES = ("/.autopilot/",)

STATUSES = ("pending", "building", "review", "fixing", "done", "blocked", "failed", "cancelled")
IN_FLIGHT = ("building", "review", "fixing", "blocked")
TRANSITIONS = {
    "pending": {"building", "blocked", "cancelled"},
    "building": {"review", "blocked", "failed"},
    "review": {"done", "fixing", "blocked", "failed"},
    "fixing": {"review", "blocked", "failed"},
    "blocked": {"pending", "building", "review", "fixing", "failed", "cancelled"},
    "failed": {"pending", "cancelled"},
    "done": set(),
    "cancelled": set(),
}
PHASES = ("intake", "plan", "approved", "scaffold", "build", "verify", "ship", "done")
MODES = ("lean", "thorough")
DEFAULT_MAX_FIX_ROUNDS = 3
DEFAULT_MAX_RESETS = 1
SETTABLE = ("status", "branch", "worktree", "note")
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")
WILD_TOKEN = re.compile(r"\*|\?")
FORBIDDEN_ROOTS = {".git", ".autopilot"}


class PlanError(Exception):
    """A user-facing error; printed to stderr with exit code 1."""


# --------------------------------------------------------------------------- patterns

def _segments(pattern: str) -> tuple:
    p = pattern.strip()
    if p.endswith("/"):
        p += "**"
    return tuple(s for s in p.split("/") if s not in ("", "."))


def _is_wild(seg: str) -> bool:
    return WILD_TOKEN.search(seg) is not None


@lru_cache(maxsize=None)
def _seg_regex(seg: str):
    parts = []
    for ch in seg:
        if ch == "*":
            parts.append("[^/]*")
        elif ch == "?":
            parts.append("[^/]")
        else:
            parts.append(re.escape(ch))
    return re.compile("".join(parts))


def _seg_match(name: str, pat: str) -> bool:
    """Does the literal path segment `name` match the pattern segment `pat`?"""
    if not _is_wild(pat):
        return name == pat
    return _seg_regex(pat).fullmatch(name) is not None


def _expand(pattern: str) -> list:
    """A pattern with no wildcards also covers everything beneath it (a directory)."""
    segs = _segments(pattern)
    if any(_is_wild(s) for s in segs):
        return [segs]
    return [segs, segs + ("**",)]


def _seg_overlap(a: str, b: str) -> bool:
    """Can some single path segment match both a and b? (sound over-approximation)"""
    a_wild, b_wild = _is_wild(a), _is_wild(b)
    if not a_wild and not b_wild:
        return a == b
    if not a_wild:
        return _seg_match(a, b)
    if not b_wild:
        return _seg_match(b, a)
    ma, mb = list(WILD_TOKEN.finditer(a)), list(WILD_TOKEN.finditer(b))
    pa, pb = a[: ma[0].start()], b[: mb[0].start()]
    sa, sb = a[ma[-1].end():], b[mb[-1].end():]
    return (pa.startswith(pb) or pb.startswith(pa)) and (sa.endswith(sb) or sb.endswith(sa))


def _seq_overlap(p: tuple, q: tuple) -> bool:
    @lru_cache(maxsize=None)
    def go(i: int, j: int) -> bool:
        if i == len(p) and j == len(q):
            return True
        if i < len(p) and p[i] == "**":
            if go(i + 1, j) or (j < len(q) and go(i, j + 1)):
                return True
        if j < len(q) and q[j] == "**":
            if go(i, j + 1) or (i < len(p) and go(i + 1, j)):
                return True
        if i == len(p) or j == len(q) or p[i] == "**" or q[j] == "**":
            return False
        return _seg_overlap(p[i], q[j]) and go(i + 1, j + 1)

    return go(0, 0)


def patterns_overlap(a: str, b: str) -> bool:
    """True if some file path could be matched by both ownership patterns."""
    return any(_seq_overlap(x, y) for x in _expand(a) for y in _expand(b))


def path_matches(path: str, pattern: str) -> bool:
    """True if a concrete repo-relative file path is covered by an ownership pattern."""
    segs = tuple(s for s in path.strip().split("/") if s not in ("", "."))

    def match(p: tuple) -> bool:
        @lru_cache(maxsize=None)
        def go(i: int, j: int) -> bool:
            if i == len(p):
                return j == len(segs)
            if p[i] == "**":
                return go(i + 1, j) or (j < len(segs) and go(i, j + 1))
            if j == len(segs):
                return False
            return _seg_match(segs[j], p[i]) and go(i + 1, j + 1)

        return go(0, 0)

    return any(match(p) for p in _expand(pattern))


def _unsafe_path(pattern) -> str | None:
    if not isinstance(pattern, str) or not pattern.strip():
        return "must be a non-empty string"
    if pattern.startswith("/") or "\\" in pattern:
        return "must be a repo-relative path with forward slashes"
    segs = _segments(pattern)
    if not segs:
        return "matches the whole repo"
    if ".." in segs:
        return "must not contain '..'"
    if segs[0] == "**" or segs == ("*",):
        return "is too broad; anchor it under a directory or name the files"
    if segs[0] in FORBIDDEN_ROOTS:
        return "must not touch .git or .autopilot"
    return None


# --------------------------------------------------------------------------- validation

def _ancestors(tasks: dict) -> dict:
    memo: dict = {}

    def anc(tid: str) -> set:
        if tid not in memo:
            memo[tid] = set()
            out = set()
            for d in tasks[tid].get("depends_on", []):
                if d in tasks:
                    out.add(d)
                    out |= anc(d)
            memo[tid] = out
        return memo[tid]

    for tid in tasks:
        anc(tid)
    return memo


def _find_cycle(tasks: dict) -> list | None:
    WHITE, GREY, BLACK = 0, 1, 2
    color = {t: WHITE for t in tasks}
    stack: list = []

    def visit(t: str):
        color[t] = GREY
        stack.append(t)
        for d in tasks[t].get("depends_on", []):
            if d not in tasks:
                continue
            if color[d] == GREY:
                return stack[stack.index(d):] + [d]
            if color[d] == WHITE:
                found = visit(d)
                if found:
                    return found
        stack.pop()
        color[t] = BLACK
        return None

    for t in tasks:
        if color[t] == WHITE:
            found = visit(t)
            if found:
                return found
    return None


def _str_list(value) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value)


def validate(plan) -> list:
    """Return a list of human-readable problems; empty means the plan is valid. Never mutates."""
    errs: list = []
    if not isinstance(plan, dict):
        return ["plan must be a JSON object"]
    if plan.get("version") != 1:
        errs.append("version must be 1")
    if not isinstance(plan.get("project"), str) or not plan["project"].strip():
        errs.append("project must be a non-empty string")
    cmds = plan.get("commands")
    if not isinstance(cmds, dict) or not isinstance(cmds.get("test"), str) or not cmds["test"].strip():
        errs.append("commands.test is required (the command that runs the whole test suite)")
    elif any(v is not None and not isinstance(v, str) for v in cmds.values()):
        errs.append("commands values must be strings or null")
    shared = plan.get("shared", [])
    if not isinstance(shared, list):
        errs.append("shared must be a list of paths")
        shared = []
    for s in shared:
        why = _unsafe_path(s)
        if why:
            errs.append(f"shared path {s!r} {why}")
    if "base_branch" in plan and (not isinstance(plan["base_branch"], str) or not plan["base_branch"]):
        errs.append("base_branch must be a non-empty string")
    if "deploy" in plan and not (isinstance(plan["deploy"], dict) and isinstance(plan["deploy"].get("target"), str)):
        errs.append("deploy must be an object with a string target")
    settings = plan.get("settings", {})
    if not isinstance(settings, dict):
        errs.append("settings must be an object")
    else:
        for key in ("max_fix_rounds", "max_parallel", "max_resets"):
            if key in settings and not (isinstance(settings[key], int) and settings[key] > 0):
                errs.append(f"settings.{key} must be a positive integer")
        if "mode" in settings and settings["mode"] not in MODES:
            errs.append(f"settings.mode must be one of {', '.join(MODES)}")
    if "phase" in plan and plan["phase"] not in PHASES:
        errs.append(f"phase must be one of {', '.join(PHASES)}")

    tasks_list = plan.get("tasks")
    if not isinstance(tasks_list, list) or not tasks_list:
        errs.append("tasks must be a non-empty list")
        return errs

    tasks: dict = {}
    folded: dict = {}
    malformed_deps = False
    for i, t in enumerate(tasks_list):
        where = f"tasks[{i}]"
        if not isinstance(t, dict):
            errs.append(f"{where} must be an object")
            continue
        tid = t.get("id")
        if not isinstance(tid, str) or not ID_RE.match(tid):
            errs.append(f"{where}.id must match {ID_RE.pattern}")
            continue
        where = f"task {tid}"
        if tid in tasks:
            errs.append(f"duplicate task id {tid}")
            continue
        if tid.lower() in folded:
            # branch and worktree names collide on case-insensitive filesystems (macOS)
            errs.append(f"task ids {folded[tid.lower()]} and {tid} differ only in case")
            continue
        tasks[tid] = t
        folded[tid.lower()] = tid
        if not isinstance(t.get("title"), str) or not t["title"].strip():
            errs.append(f"{where}: title is required")
        deps = t.get("depends_on", [])
        if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
            errs.append(f"{where}: depends_on must be a list of task ids")
            malformed_deps = True
        owns = t.get("owns")
        if not _str_list(owns) or not owns:
            errs.append(f"{where}: owns must be a non-empty list of paths/globs")
        else:
            for pat in owns:
                why = _unsafe_path(pat)
                if why:
                    errs.append(f"{where}: owns {pat!r} {why}")
                elif pat in shared:
                    errs.append(f"{where}: {pat!r} is a shared path; shared paths are editable by every task, not owned")
        if not _str_list(t.get("acceptance")) or not t.get("acceptance"):
            errs.append(f"{where}: acceptance must be a non-empty list of checkable criteria")
        if "status" in t and t["status"] not in STATUSES:
            errs.append(f"{where}: status {t['status']!r} is not one of {', '.join(STATUSES)}")
        for key in ("attempts", "resets"):
            if key in t and not (isinstance(t[key], int) and t[key] >= 0):
                errs.append(f"{where}: {key} must be a non-negative integer")
        if "ui" in t and not isinstance(t["ui"], bool):
            errs.append(f"{where}: ui must be true or false")
        if "verify" in t and t["verify"] is not None and not isinstance(t["verify"], str):
            errs.append(f"{where}: verify must be a command string")

    if malformed_deps:
        return errs  # graph checks need well-formed depends_on lists

    for tid, t in tasks.items():
        for d in t.get("depends_on", []):
            if d == tid:
                errs.append(f"task {tid} depends on itself (cycle)")
            elif d not in tasks:
                errs.append(f"task {tid} depends on unknown task {d}")

    cycle = _find_cycle(tasks)
    if cycle:
        errs.append("dependency cycle: " + " -> ".join(cycle))
        return errs

    anc = _ancestors(tasks)
    ids = [tid for tid in tasks if tasks[tid].get("status") != "cancelled"]
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if a in anc[b] or b in anc[a]:
                continue
            hit = _first_overlap(tasks[a].get("owns") or [], tasks[b].get("owns") or [])
            if hit:
                errs.append(
                    f"tasks {a} and {b} overlap on {hit[0]!r} / {hit[1]!r} but neither depends "
                    f"on the other; split the paths or add a dependency"
                )
    return errs


def _first_overlap(pa: list, pb: list):
    for x in pa:
        for y in pb:
            if isinstance(x, str) and isinstance(y, str) and patterns_overlap(x, y):
                return x, y
    return None


# --------------------------------------------------------------------------- scheduling

def _status(t: dict) -> str:
    return t.get("status", "pending")


def waves(plan: dict) -> list:
    tasks = {t["id"]: t for t in plan["tasks"]}
    level: dict = {}

    def lvl(tid: str) -> int:
        if tid not in level:
            deps = tasks[tid].get("depends_on", [])
            level[tid] = 1 + max((lvl(d) for d in deps), default=-1)
        return level[tid]

    out: list = []
    for t in plan["tasks"]:
        n = lvl(t["id"])
        while len(out) <= n:
            out.append([])
        out[n].append(t["id"])
    return out


def ready(plan: dict, limit: int | None = None) -> list:
    tasks = {t["id"]: t for t in plan["tasks"]}
    out = [
        t["id"]
        for t in plan["tasks"]
        if _status(t) == "pending" and all(_status(tasks[d]) == "done" for d in t.get("depends_on", []))
    ]
    return out if limit is None else out[: max(limit, 0)]


def stuck(plan: dict) -> list:
    """Pending/in-flight tasks that can never finish because a dependency failed or was cancelled."""
    tasks = {t["id"]: t for t in plan["tasks"]}
    out = []
    for t in plan["tasks"]:
        if _status(t) in ("done", "cancelled"):
            continue
        dead = [d for d in t.get("depends_on", []) if _status(tasks[d]) in ("failed", "cancelled")]
        if dead:
            out.append({"task": t["id"], "waiting_on": dead})
    return out


# --------------------------------------------------------------------------- io

def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def load_plan(path: Path) -> dict:
    if not path.exists():
        raise PlanError(f"plan not found: {path} (the architect writes it during the plan phase)")
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError as e:
        raise PlanError(f"invalid JSON in {path}: {e}") from None


def load_valid(path: Path) -> dict:
    plan = load_plan(path)
    errs = validate(plan)
    if errs:
        raise PlanError("plan is invalid; run `check` and fix it first:\n  " + "\n  ".join(errs))
    return plan


def save_plan(path: Path, plan: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".plan-", suffix=".json")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(plan, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def save_valid(path: Path, plan: dict, what: str) -> None:
    errs = validate(plan)
    if errs:
        raise PlanError(f"{what} rejected, plan unchanged:\n  " + "\n  ".join(errs))
    save_plan(path, plan)


def _log(plan: dict, task_id: str | None, event: str) -> None:
    plan.setdefault("log", []).append({"t": _now(), "task": task_id, "event": event})


def _task(plan: dict, tid: str) -> dict:
    for t in plan["tasks"]:
        if t["id"] == tid:
            return t
    raise PlanError(f"no task with id {tid}")


def _transition(plan: dict, t: dict, new: str, via_merge: bool = False) -> None:
    old = _status(t)
    if new not in STATUSES:
        raise PlanError(f"unknown status {new!r}; use one of {', '.join(STATUSES)}")
    if new == old:
        return
    if new == "done" and not via_merge:
        raise PlanError(f"task {t['id']}: only `merge` marks a task done, so done always means merged")
    if new not in TRANSITIONS[old]:
        allowed = ", ".join(sorted(TRANSITIONS[old])) or "none (terminal)"
        raise PlanError(f"task {t['id']}: {old} -> {new} is not allowed (from {old}: {allowed})")
    if new == "building":
        tasks = {x["id"]: x for x in plan["tasks"]}
        unfinished = [d for d in t.get("depends_on", []) if _status(tasks[d]) != "done"]
        if unfinished:
            raise PlanError(f"task {t['id']} cannot start: dependencies not done: {', '.join(unfinished)}")
    if new == "cancelled":
        live = [x["id"] for x in plan["tasks"]
                if t["id"] in x.get("depends_on", []) and _status(x) != "cancelled"]
        if live:
            raise PlanError(
                f"task {t['id']} cannot be cancelled while {', '.join(live)} depend on it; "
                f"cancel them or move their dependency with `deps <id> --remove {t['id']}` first"
            )
    if new == "fixing":
        cap = plan.get("settings", {}).get("max_fix_rounds", DEFAULT_MAX_FIX_ROUNDS)
        if t.get("attempts", 0) >= cap:
            raise PlanError(
                f"task {t['id']} reached max_fix_rounds ({cap}); mark it failed or blocked and "
                f"escalate instead of looping"
            )
        t["attempts"] = t.get("attempts", 0) + 1
    t["status"] = new
    t["updated_at"] = _now()
    _log(plan, t["id"], f"{old} -> {new}")


# --------------------------------------------------------------------------- git

def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True)
    if check and r.returncode != 0:
        raise PlanError(f"git {' '.join(args)} failed: {r.stderr.strip() or r.stdout.strip()}")
    return r


def _repo_root(plan_path: Path) -> Path:
    root = plan_path.resolve().parent.parent
    top = _git(root, "rev-parse", "--show-toplevel").stdout.strip()
    if Path(top).resolve() != root:
        raise PlanError(f"the plan must live at <repo root>/{PLAN_DEFAULT}; repo root is {top}")
    return root


def in_temp_dir(root: Path) -> bool:
    """True for folders the OS cleans up on its own, where a paused run would be lost."""
    path = root.resolve()
    temps = {Path(p).resolve() for p in ("/tmp", "/var/tmp", "/var/folders", tempfile.gettempdir())}
    return any(t == path or t in path.parents for t in temps)


def worktree_path(root: Path, tid: str) -> Path:
    return root.parent / f"{root.name}{WORKTREES_SUFFIX}" / tid


def _require_base(plan: dict, root: Path) -> str:
    base = plan.get("base_branch")
    if not base:
        raise PlanError("plan has no base_branch; set it to the integration branch (usually main)")
    head = _git(root, "symbolic-ref", "--quiet", "--short", "HEAD", check=False).stdout.strip()
    if head != base:
        raise PlanError(f"the main checkout is on {head or 'a detached HEAD'}; switch it to {base} first")
    return base


def _ensure_excludes(root: Path) -> None:
    rel = _git(root, "rev-parse", "--git-path", "info/exclude").stdout.strip()
    path = Path(rel) if os.path.isabs(rel) else root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text().splitlines() if path.exists() else []
    missing = [e for e in EXCLUDES if e not in existing]
    if missing:
        with path.open("a") as f:
            if existing and existing[-1] != "":
                f.write("\n")
            f.write("# devkit autopilot\n" + "\n".join(missing) + "\n")


def _branch_exists(root: Path, branch: str) -> bool:
    return _git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", check=False).returncode == 0


def _porcelain(path: Path) -> str:
    return _git(path, "status", "--porcelain").stdout.strip()


def _changed_files(root: Path, base: str, branch: str) -> list:
    """Files the branch changed since it diverged from base. --no-renames reports both sides of a
    move, so a task cannot delete another task's file by renaming it into its own area."""
    out = _git(root, "diff", "--name-only", "--no-renames", "-z", f"{base}...{branch}").stdout
    return [f for f in out.split("\0") if f]


def _conflicted(cwd: Path) -> list:
    out = _git(cwd, "diff", "--name-only", "--diff-filter=U", "-z", check=False).stdout
    return [f for f in out.split("\0") if f]


def scope_report(plan: dict, tid: str, files: list) -> dict:
    t = _task(plan, tid)
    shared = plan.get("shared", [])
    res: dict = {"in_scope": [], "shared": [], "out_of_scope": []}
    for raw in files:
        f = raw.strip()
        if f.startswith("./"):
            f = f[2:]
        if not f:
            continue
        if any(path_matches(f, p) for p in t["owns"]):
            res["in_scope"].append(f)
        elif any(path_matches(f, p) for p in shared):
            res["shared"].append(f)
        else:
            owner = next(
                (o["id"] for o in plan["tasks"] if o["id"] != tid and any(path_matches(f, p) for p in o["owns"])),
                None,
            )
            res["out_of_scope"].append({"file": f, "owner": owner})
    return res


def _remove_worktree(root: Path, wt: str | None, force: bool) -> list:
    """Best-effort removal; returns problems instead of raising."""
    problems = []
    if wt and Path(wt).exists():
        args = ["worktree", "remove"] + (["--force"] if force else []) + [wt]
        r = _git(root, *args, check=False)
        if r.returncode != 0:
            problems.append(f"could not remove worktree {wt}: {r.stderr.strip()}")
    _git(root, "worktree", "prune", check=False)
    return problems


def _delete_branch(root: Path, branch: str | None, force: bool) -> list:
    if not branch or not _branch_exists(root, branch):
        return []
    r = _git(root, "branch", "-D" if force else "-d", branch, check=False)
    return [] if r.returncode == 0 else [f"could not delete branch {branch}: {r.stderr.strip()}"]


# --------------------------------------------------------------------------- commands

def cmd_check(path: Path, args) -> int:
    plan = load_plan(path)
    errs = validate(plan)
    if errs:
        print("plan is invalid:\n  " + "\n  ".join(errs), file=sys.stderr)
        return 1
    w = waves(plan)
    widest = max(len(x) for x in w)
    print(f"OK: {len(plan['tasks'])} tasks, {len(w)} waves, up to {widest} in parallel")
    return 0


def cmd_waves(path: Path, args) -> int:
    print(json.dumps(waves(load_valid(path))))
    return 0


def cmd_ready(path: Path, args) -> int:
    print(json.dumps(ready(load_valid(path), args.max)))
    return 0


def cmd_summary(path: Path, args) -> int:
    plan = load_valid(path)
    tasks = plan["tasks"]
    done = sum(1 for t in tasks if _status(t) == "done")
    cancelled = sum(1 for t in tasks if _status(t) == "cancelled")
    extra = f", {cancelled} cancelled" if cancelled else ""
    print(f"**{plan['project']}**: {done}/{len(tasks)} done{extra} · phase {plan.get('phase', 'plan')}\n")
    print("| id | title | status | fix rounds | depends on | branch |")
    print("|---|---|---|---|---|---|")
    for t in tasks:
        deps = ", ".join(t.get("depends_on", [])) or "-"
        print(f"| {t['id']} | {t['title']} | {_status(t)} | {t.get('attempts', 0)} | {deps} | {t.get('branch') or '-'} |")
    for s in stuck(plan):
        print(f"\nSTUCK: {s['task']} waits on {', '.join(s['waiting_on'])} (failed/cancelled); "
              f"re-plan with `deps`, `add` or cancel it.")
    return 0


def cmd_show(path: Path, args) -> int:
    plan = load_valid(path)
    t = _task(plan, args.id)
    print(json.dumps({
        "task": t,
        "commands": plan["commands"],
        "shared": plan.get("shared", []),
        "base_branch": plan.get("base_branch"),
        "dev_url": plan.get("dev_url"),
    }, indent=2))
    return 0


def cmd_phase(path: Path, args) -> int:
    plan = load_valid(path)
    if args.name is None:
        print(plan.get("phase", "plan"))
        return 0
    if args.name not in PHASES:
        raise PlanError(f"unknown phase {args.name!r}; use one of {', '.join(PHASES)}")
    plan["phase"] = args.name
    plan.setdefault("phase_history", []).append({"phase": args.name, "t": _now()})
    save_plan(path, plan)
    print(args.name)
    return 0


def cmd_set(path: Path, args) -> int:
    plan = load_valid(path)
    t = _task(plan, args.id)
    pairs = []
    for kv in args.pairs:
        if "=" not in kv:
            raise PlanError(f"expected key=value, got {kv!r}")
        k, v = kv.split("=", 1)
        if k not in SETTABLE:
            raise PlanError(f"cannot set {k!r}; settable keys: {', '.join(SETTABLE)}")
        pairs.append((k, v))
    for k, v in pairs:
        if k == "status":
            _transition(plan, t, v)
        elif k == "note":
            t.setdefault("notes", []).append(v)
        else:
            t[k] = v or None
    save_plan(path, plan)
    print(json.dumps({k: t.get(k) for k in ("id", "status", "attempts", "branch", "worktree")}))
    return 0


def cmd_deps(path: Path, args) -> int:
    plan = load_valid(path)
    t = _task(plan, args.id)
    if _status(t) in ("done", "cancelled"):
        raise PlanError(f"task {t['id']} is {_status(t)}; its dependencies can no longer change")
    deps = list(t.get("depends_on", []))
    for d in args.add or []:
        _task(plan, d)
        if d not in deps:
            deps.append(d)
    for d in args.remove or []:
        if d not in deps:
            raise PlanError(f"task {t['id']} does not depend on {d}")
        deps.remove(d)
    t["depends_on"] = deps
    _log(plan, t["id"], f"deps -> {deps}")
    save_valid(path, plan, "dependency change")
    print(json.dumps({"id": t["id"], "depends_on": deps}))
    return 0


def cmd_add(path: Path, args) -> int:
    plan = load_valid(path)
    try:
        new = json.loads(args.json)
    except json.JSONDecodeError as e:
        raise PlanError(f"task is not valid JSON: {e}") from None
    if not isinstance(new, dict):
        raise PlanError("task must be a JSON object")
    new.setdefault("status", "pending")
    new.setdefault("attempts", 0)
    new.setdefault("depends_on", [])
    plan["tasks"].append(new)
    for later in args.before or []:
        lt = _task(plan, later)
        if _status(lt) in ("done", "cancelled"):
            raise PlanError(f"--before {later}: task is {_status(lt)} and can no longer wait for {new.get('id')}")
        lt.setdefault("depends_on", []).append(new.get("id"))
    save_valid(path, plan, "task")
    _log(plan, new["id"], "added" + (f" before {', '.join(args.before)}" if args.before else ""))
    save_plan(path, plan)
    print(f"added {new['id']}")
    return 0


def cmd_scope(path: Path, args) -> int:
    plan = load_valid(path)
    t = _task(plan, args.id)
    if not args.files:
        if not t.get("branch"):
            raise PlanError(f"task {t['id']} has no branch; pass the changed files explicitly")
        root = _repo_root(path)
        files = _changed_files(root, plan.get("base_branch") or "HEAD", t["branch"])
    elif args.files == ["-"]:
        files = sys.stdin.read().splitlines()
    else:
        files = args.files
    res = scope_report(plan, t["id"], files)
    print(json.dumps(res, indent=2))
    return 1 if res["out_of_scope"] else 0


def cmd_start(path: Path, args) -> int:
    plan = load_valid(path)
    t = _task(plan, args.id)
    root = _repo_root(path)
    if in_temp_dir(root) and not os.environ.get("AUTOPILOT_ALLOW_TEMP"):
        raise PlanError(f"{root} is in a temp folder, which the OS empties; move the project somewhere durable first")
    base = _require_base(plan, root)
    branch = BRANCH_PREFIX + t["id"]
    wt = worktree_path(root, t["id"])
    if _branch_exists(root, branch) or wt.exists():
        raise PlanError(f"{branch} or {wt} already exists; run `reset {t['id']}` to discard it first")
    _transition(plan, t, "building")  # validates status + deps before touching git
    _ensure_excludes(root)
    base_commit = _git(root, "rev-parse", base).stdout.strip()
    wt.parent.mkdir(parents=True, exist_ok=True)
    _git(root, "worktree", "add", "-b", branch, str(wt), base)
    t.update(branch=branch, worktree=str(wt), base_commit=base_commit)
    save_plan(path, plan)
    print(json.dumps({"task": t["id"], "branch": branch, "worktree": str(wt), "base_commit": base_commit}))
    return 0


def cmd_sync(path: Path, args) -> int:
    plan = load_valid(path)
    t = _task(plan, args.id)
    if _status(t) not in ("building", "review", "fixing"):
        raise PlanError(f"task {t['id']} is {_status(t)}; only an in-flight task can be synced")
    root = _repo_root(path)
    base = _require_base(plan, root)
    wt = t.get("worktree")
    if not wt or not Path(wt).exists():
        raise PlanError(f"task {t['id']} has no worktree")
    wtp = Path(wt)
    if _porcelain(wtp):
        raise PlanError(f"worktree {wt} has uncommitted changes; commit them before syncing")
    behind = int(_git(wtp, "rev-list", "--count", f"HEAD..{base}").stdout.strip())
    if behind == 0:
        print(json.dumps({"task": t["id"], "updated": False}))
        return 0
    r = _git(wtp, "merge", "--no-edit", "-m", f"chore(autopilot): sync {t['id']} with {base}", base, check=False)
    if r.returncode != 0:
        conflicts = _conflicted(wtp)
        _git(wtp, "merge", "--abort", check=False)
        if conflicts:
            raise PlanError(
                f"conflict syncing {base} into {t['branch']} in: {', '.join(conflicts)}; sync aborted. "
                f"The builder must run `git merge {base}` in its worktree and resolve the conflict."
            )
        raise PlanError(f"git refused to sync {base} into {t['branch']}: {r.stderr.strip() or r.stdout.strip()}")
    t["synced_to"] = _git(root, "rev-parse", base).stdout.strip()
    _log(plan, t["id"], f"synced with {base}")
    save_plan(path, plan)
    print(json.dumps({"task": t["id"], "updated": True, "commits_pulled": behind}))
    return 0


def cmd_merge(path: Path, args) -> int:
    plan = load_valid(path)
    t = _task(plan, args.id)
    if _status(t) != "review":
        raise PlanError(f"task {t['id']} is {_status(t)}; only a task in review (reviewer PASS) can be merged")
    tasks = {x["id"]: x for x in plan["tasks"]}
    unfinished = [d for d in t.get("depends_on", []) if _status(tasks[d]) != "done"]
    if unfinished:
        raise PlanError(f"task {t['id']} must wait: dependencies not merged yet: {', '.join(unfinished)}")
    branch, wt = t.get("branch"), t.get("worktree")
    root = _repo_root(path)
    base = _require_base(plan, root)
    if not branch or not _branch_exists(root, branch):
        raise PlanError(f"task {t['id']} has no branch to merge")
    if wt and Path(wt).exists() and _porcelain(Path(wt)):
        raise PlanError(f"worktree {wt} has uncommitted changes; the builder must commit or discard them")
    if _porcelain(root):
        raise PlanError(f"the main checkout has uncommitted changes:\n{_porcelain(root)}")
    if int(_git(root, "rev-list", "--count", f"{base}..{branch}").stdout.strip()) == 0:
        raise PlanError(f"{branch} has no commits beyond {base}; nothing to merge")
    rep = scope_report(plan, t["id"], _changed_files(root, base, branch))
    if rep["out_of_scope"]:
        lines = [f"{o['file']} (owned by {o['owner'] or 'no task'})" for o in rep["out_of_scope"]]
        raise PlanError(f"{branch} changes files outside {t['id']}'s ownership:\n  " + "\n  ".join(lines))
    title = t["title"].splitlines()[0]
    r = _git(root, "merge", "--no-ff", "--no-edit", "-m", f"chore(autopilot): merge {t['id']} {title}", branch, check=False)
    if r.returncode != 0:
        conflicts = _conflicted(root)
        _git(root, "merge", "--abort", check=False)
        if conflicts:
            t.setdefault("notes", []).append(f"merge conflict: {', '.join(conflicts)}")
            save_plan(path, plan)
            raise PlanError(
                f"merge conflict merging {branch} into {base} in: {', '.join(conflicts)}; merge aborted, "
                f"{base} unchanged. Run `sync {t['id']}`; the builder resolves the conflict by merging {base}."
            )
        raise PlanError(f"git refused to merge {branch}, {base} unchanged: {r.stderr.strip() or r.stdout.strip()}")
    merged = _git(root, "rev-parse", "HEAD").stdout.strip()
    # The merge commit exists: record "done" before any cleanup can fail.
    _transition(plan, t, "done", via_merge=True)
    t.update(merged_commit=merged, worktree=None)
    save_plan(path, plan)
    problems = _remove_worktree(root, wt, force=False) + _delete_branch(root, branch, force=False)
    if problems:
        t.setdefault("notes", []).extend(problems)
        save_plan(path, plan)
        print("warning: merged, but cleanup was incomplete (run `cleanup`):\n  " + "\n  ".join(problems), file=sys.stderr)
    print(json.dumps({"task": t["id"], "merged_commit": merged}))
    return 0


def cmd_reset(path: Path, args) -> int:
    plan = load_valid(path)
    t = _task(plan, args.id)
    if _status(t) in ("done", "cancelled"):
        raise PlanError(f"task {t['id']} is {_status(t)}; add a follow-up task instead of resetting it")
    cap = plan.get("settings", {}).get("max_resets", DEFAULT_MAX_RESETS)
    if t.get("resets", 0) >= cap and not args.force:
        raise PlanError(
            f"task {t['id']} was already reset {t.get('resets', 0)} time(s) (max_resets {cap}); escalate to "
            f"the user, and pass --force only after they decide to try again"
        )
    root = _repo_root(path)
    wt = t.get("worktree") or str(worktree_path(root, t["id"]))
    problems = _remove_worktree(root, wt, force=True)
    problems += _delete_branch(root, t.get("branch") or BRANCH_PREFIX + t["id"], force=True)
    if problems:
        raise PlanError("reset incomplete:\n  " + "\n  ".join(problems))
    old = _status(t)
    t.update(status="pending", attempts=0, resets=t.get("resets", 0) + 1, worktree=None,
             branch=None, base_commit=None, synced_to=None, updated_at=_now())
    _log(plan, t["id"], f"reset from {old}")
    save_plan(path, plan)
    print(f"reset {t['id']} to pending (reset {t['resets']} of {cap})")
    return 0


def cmd_cleanup(path: Path, args) -> int:
    plan = load_valid(path)
    root = _repo_root(path)
    removed, problems = [], []
    for t in plan["tasks"]:
        if _status(t) not in ("done", "cancelled"):
            continue
        force = _status(t) == "cancelled"
        wt = t.get("worktree") or str(worktree_path(root, t["id"]))
        branch = t.get("branch") or BRANCH_PREFIX + t["id"]
        had = Path(wt).exists() or _branch_exists(root, branch)
        p = _remove_worktree(root, wt, force=force) + _delete_branch(root, branch, force=force)
        problems += p
        if had and not p:
            removed.append(t["id"])
            t["worktree"] = None
    save_plan(path, plan)
    print(json.dumps({"removed": removed, "problems": problems}))
    return 1 if problems else 0


def cmd_find(path: Path, args) -> int:
    base = Path(args.dir).resolve()
    candidates = [base / PLAN_DEFAULT] + sorted(base.glob(f"*/{PLAN_DEFAULT}"))
    r = _git(base, "worktree", "list", "--porcelain", check=False) if base.exists() else None
    if r is not None and r.returncode == 0:
        for line in r.stdout.splitlines():
            if line.startswith("worktree "):
                candidates.append(Path(line[len("worktree "):]) / PLAN_DEFAULT)
    runs, seen = [], set()
    for c in candidates:
        c = c.resolve()
        if c in seen or not c.exists():
            continue
        seen.add(c)
        try:
            plan = json.loads(c.read_text())
            tasks = plan.get("tasks", [])
            runs.append({
                "root": str(c.parent.parent), "plan": str(c), "project": plan.get("project"),
                "phase": plan.get("phase", "plan"),
                "done": sum(1 for t in tasks if _status(t) == "done"), "total": len(tasks),
            })
        except (json.JSONDecodeError, AttributeError):
            runs.append({"root": str(c.parent.parent), "plan": str(c), "error": "unreadable plan"})
    print(json.dumps(runs, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="taskgraph", description=__doc__.split("\n\n")[0])
    ap.add_argument("--plan", default=PLAN_DEFAULT, help=f"plan file (default {PLAN_DEFAULT})")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("check", cmd_check), ("waves", cmd_waves), ("summary", cmd_summary), ("cleanup", cmd_cleanup)):
        sub.add_parser(name).set_defaults(fn=fn)
    p = sub.add_parser("ready")
    p.add_argument("--max", type=int, default=None)
    p.set_defaults(fn=cmd_ready)
    p = sub.add_parser("show")
    p.add_argument("id")
    p.set_defaults(fn=cmd_show)
    p = sub.add_parser("phase")
    p.add_argument("name", nargs="?")
    p.set_defaults(fn=cmd_phase)
    p = sub.add_parser("set")
    p.add_argument("id")
    p.add_argument("pairs", nargs="+", metavar="key=value")
    p.set_defaults(fn=cmd_set)
    p = sub.add_parser("deps")
    p.add_argument("id")
    p.add_argument("--add", action="append", metavar="ID")
    p.add_argument("--remove", action="append", metavar="ID")
    p.set_defaults(fn=cmd_deps)
    p = sub.add_parser("add")
    p.add_argument("json")
    p.add_argument("--before", action="append", metavar="ID", help="make ID depend on the new task")
    p.set_defaults(fn=cmd_add)
    p = sub.add_parser("scope")
    p.add_argument("id")
    p.add_argument("files", nargs="*", help="changed files, - for stdin, or none to diff the task branch")
    p.set_defaults(fn=cmd_scope)
    for name, fn in (("start", cmd_start), ("sync", cmd_sync), ("merge", cmd_merge)):
        p = sub.add_parser(name)
        p.add_argument("id")
        p.set_defaults(fn=fn)
    p = sub.add_parser("reset")
    p.add_argument("id")
    p.add_argument("--force", action="store_true", help="exceed max_resets (only after the user decides)")
    p.set_defaults(fn=cmd_reset)
    p = sub.add_parser("find")
    p.add_argument("dir", nargs="?", default=".")
    p.set_defaults(fn=cmd_find)
    return ap


def main(argv: list | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(Path(args.plan), args)
    except PlanError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
