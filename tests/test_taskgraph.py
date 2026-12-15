"""Tests for the autopilot task-graph script (plugins/devkit/skills/autopilot/scripts/taskgraph.py)."""
from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "plugins" / "devkit" / "skills" / "autopilot" / "scripts" / "taskgraph.py"

_spec = importlib.util.spec_from_file_location("taskgraph", SCRIPT)
tg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tg)


def task(tid, owns, deps=(), **extra):
    t = {
        "id": tid,
        "title": f"task {tid}",
        "depends_on": list(deps),
        "owns": list(owns),
        "acceptance": [f"{tid} works"],
    }
    t.update(extra)
    return t


def plan(*tasks, **extra):
    p = {
        "version": 1,
        "project": "demo",
        "commands": {"test": "npm test"},
        "shared": ["package.json", "package-lock.json"],
        "deploy": {"target": "vercel"},
        "tasks": list(tasks),
    }
    p.update(extra)
    return p


BASE = plan(
    task("T0", ["src/main.tsx", "vite.config.ts"]),
    task("T1", ["src/api/**", "tests/api/**"], ["T0"]),
    task("T2", ["src/ui/**", "tests/ui/**"], ["T0"], ui=True),
    task("T3", ["src/app.tsx"], ["T1", "T2"]),
)


class OverlapTest(unittest.TestCase):
    def test_identical_literal(self):
        self.assertTrue(tg.patterns_overlap("src/a.ts", "src/a.ts"))

    def test_disjoint_literal(self):
        self.assertFalse(tg.patterns_overlap("src/a.ts", "src/b.ts"))

    def test_directory_literal_covers_children(self):
        self.assertTrue(tg.patterns_overlap("src/api", "src/api/users.ts"))
        self.assertTrue(tg.patterns_overlap("src/api/", "src/api/x/y.ts"))

    def test_globstar_vs_literal(self):
        self.assertTrue(tg.patterns_overlap("src/**", "src/deep/a/b.ts"))
        self.assertFalse(tg.patterns_overlap("src/**", "tests/a.ts"))

    def test_star_does_not_cross_segments(self):
        self.assertFalse(tg.patterns_overlap("src/*.ts", "src/api/a.ts"))
        self.assertTrue(tg.patterns_overlap("src/*.ts", "src/a.ts"))

    def test_disjoint_extensions(self):
        self.assertFalse(tg.patterns_overlap("src/*.ts", "src/*.css"))
        self.assertFalse(tg.patterns_overlap("src/*.ts", "src/*.tsx"))

    def test_star_vs_suffix(self):
        self.assertTrue(tg.patterns_overlap("src/*", "src/*.ts"))

    def test_globstar_both_sides(self):
        self.assertTrue(tg.patterns_overlap("src/**/*.test.ts", "src/api/**"))
        self.assertFalse(tg.patterns_overlap("src/api/**", "src/ui/**"))

    def test_matches(self):
        self.assertTrue(tg.path_matches("src/api/users.ts", "src/api/**"))
        self.assertTrue(tg.path_matches("src/api/users.ts", "src/api"))
        self.assertFalse(tg.path_matches("src/apix/users.ts", "src/api"))
        self.assertTrue(tg.path_matches("README.md", "README.md"))

    def test_brackets_are_literal_route_segments(self):
        # Next.js / SvelteKit dynamic routes: [id], [...slug], (group)
        self.assertTrue(tg.path_matches("app/items/[id]/page.tsx", "app/items/[id]/page.tsx"))
        self.assertTrue(tg.path_matches("app/items/[id]/page.tsx", "app/items/[id]"))
        self.assertTrue(tg.path_matches("app/[...slug]/page.tsx", "app/[...slug]/**"))
        self.assertFalse(tg.path_matches("app/items/i/page.tsx", "app/items/[id]"))
        self.assertTrue(tg.patterns_overlap("app/items/[id]/**", "app/items/[id]/page.tsx"))
        self.assertFalse(tg.patterns_overlap("app/items/[id]", "app/items/new"))


class ValidateTest(unittest.TestCase):
    def errors(self, p):
        return tg.validate(p)

    def test_valid_plan(self):
        self.assertEqual(self.errors(BASE), [])

    def test_missing_test_command(self):
        p = copy.deepcopy(BASE)
        p["commands"] = {}
        self.assertTrue(any("commands.test" in e for e in self.errors(p)))

    def test_duplicate_ids(self):
        p = plan(task("T0", ["a"]), task("T0", ["b"]))
        self.assertTrue(any("duplicate" in e for e in self.errors(p)))

    def test_unknown_dependency(self):
        p = plan(task("T0", ["a"], ["T9"]))
        self.assertTrue(any("T9" in e for e in self.errors(p)))

    def test_cycle(self):
        p = plan(task("A", ["a"], ["B"]), task("B", ["b"], ["A"]))
        self.assertTrue(any("cycle" in e for e in self.errors(p)))

    def test_self_dependency(self):
        p = plan(task("A", ["a"], ["A"]))
        self.assertTrue(any("cycle" in e or "itself" in e for e in self.errors(p)))

    def test_empty_acceptance_and_owns(self):
        p = plan(task("A", [], acceptance=[]))
        errs = self.errors(p)
        self.assertTrue(any("owns" in e for e in errs))
        self.assertTrue(any("acceptance" in e for e in errs))

    def test_ids_differing_only_in_case_are_rejected(self):
        p = plan(task("T1", ["a"]), task("t1", ["b"]))
        self.assertTrue(any("case" in e for e in self.errors(p)))

    def test_unsafe_paths(self):
        for bad in ("/etc/passwd", "../x", "src/../../x", ".autopilot/plan.json", ".git/config",
                    "**", "*", "**/*.ts", "./**"):
            p = plan(task("A", [bad]))
            self.assertTrue(self.errors(p), bad)

    def test_unordered_tasks_cannot_share_files(self):
        p = plan(
            task("T0", ["src/main.ts"]),
            task("T1", ["src/api/**"], ["T0"]),
            task("T2", ["src/api/users.ts"], ["T0"]),
        )
        errs = self.errors(p)
        self.assertTrue(any("T1" in e and "T2" in e and "overlap" in e for e in errs))

    def test_ordered_tasks_may_share_files(self):
        p = plan(task("T0", ["src/**"]), task("T1", ["src/api/**"], ["T0"]))
        self.assertEqual(self.errors(p), [])

    def test_transitively_ordered_tasks_may_share(self):
        p = plan(task("A", ["x/**"]), task("B", ["y"], ["A"]), task("C", ["x/c.ts"], ["B"]))
        self.assertEqual(self.errors(p), [])

    def test_owning_a_shared_file_is_rejected(self):
        p = plan(task("A", ["package.json"]))
        self.assertTrue(any("shared" in e for e in self.errors(p)))

    def test_malformed_depends_on_is_reported_not_rewritten(self):
        p = plan(task("T0", ["a"]), task("T1", ["b"], depends_on="T0"))
        p["tasks"][1]["depends_on"] = "T0"
        errs = self.errors(p)
        self.assertTrue(any("depends_on" in e for e in errs))
        self.assertEqual(p["tasks"][1]["depends_on"], "T0")

    def test_mode_setting(self):
        self.assertEqual(self.errors(plan(task("A", ["a"]), settings={"mode": "lean"})), [])
        self.assertEqual(self.errors(plan(task("A", ["a"]), settings={"mode": "thorough"})), [])
        errs = self.errors(plan(task("A", ["a"]), settings={"mode": "turbo"}))
        self.assertTrue(any("settings.mode" in e for e in errs))

    def test_bad_status(self):
        p = plan(task("A", ["a"], status="wip"))
        self.assertTrue(any("status" in e for e in self.errors(p)))


class WavesAndReadyTest(unittest.TestCase):
    def test_waves(self):
        self.assertEqual(tg.waves(BASE), [["T0"], ["T1", "T2"], ["T3"]])

    def test_ready_initial(self):
        self.assertEqual(tg.ready(BASE), ["T0"])

    def test_ready_after_root_done(self):
        p = copy.deepcopy(BASE)
        p["tasks"][0]["status"] = "done"
        self.assertEqual(tg.ready(p), ["T1", "T2"])
        self.assertEqual(tg.ready(p, limit=1), ["T1"])

    def test_ready_excludes_in_flight(self):
        p = copy.deepcopy(BASE)
        p["tasks"][0]["status"] = "done"
        p["tasks"][1]["status"] = "building"
        self.assertEqual(tg.ready(p), ["T2"])


class CliTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / ".autopilot" / "plan.json"
        self.path.parent.mkdir()
        self.path.write_text(json.dumps(BASE))

    def run_cli(self, *args, stdin=None):
        r = subprocess.run(
            [sys.executable, str(SCRIPT), "--plan", str(self.path), *args],
            capture_output=True, text=True, input=stdin,
        )
        return r.returncode, r.stdout, r.stderr

    def load(self):
        return json.loads(self.path.read_text())

    def test_check_ok(self):
        code, out, _ = self.run_cli("check")
        self.assertEqual(code, 0)
        self.assertIn("4 tasks", out)
        self.assertIn("3 waves", out)

    def test_check_fails_on_invalid(self):
        self.path.write_text(json.dumps(plan(task("A", ["a"], ["Z"]))))
        code, _, err = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("Z", err)

    def test_check_malformed_json(self):
        self.path.write_text("{not json")
        code, _, err = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("JSON", err)

    def test_missing_plan(self):
        self.path.unlink()
        code, _, err = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("not found", err)

    def test_status_transitions(self):
        self.assertEqual(self.run_cli("set", "T0", "status=building", "branch=ap/T0")[0], 0)
        self.assertEqual(self.load()["tasks"][0]["branch"], "ap/T0")
        # building -> done skips review: refused
        code, _, err = self.run_cli("set", "T0", "status=pending")
        self.assertEqual(code, 1)
        self.assertIn("building -> pending", err)
        self.assertEqual(self.run_cli("set", "T0", "status=review")[0], 0)
        # only `merge` may mark a task done, so "done" always means "merged"
        code, _, err = self.run_cli("set", "T0", "status=done")
        self.assertEqual(code, 1)
        self.assertIn("merge", err)
        self.assertEqual(self.load()["tasks"][0]["status"], "review")

    def test_cancel(self):
        # T3 depends on T1 and T2: cancelling T1 is refused while a live task depends on it
        code, _, err = self.run_cli("set", "T1", "status=cancelled")
        self.assertEqual(code, 1)
        self.assertIn("T3", err)
        self.assertEqual(self.run_cli("set", "T3", "status=cancelled")[0], 0)
        self.assertEqual(self.run_cli("set", "T1", "status=cancelled")[0], 0)
        # terminal
        self.assertEqual(self.run_cli("set", "T1", "status=pending")[0], 1)
        self.assertIn("cancelled", self.run_cli("summary")[1])

    def test_deps_add_and_remove(self):
        self.assertEqual(self.run_cli("deps", "T3", "--remove", "T2")[0], 0)
        self.assertEqual(self.load()["tasks"][3]["depends_on"], ["T1"])
        self.assertEqual(self.run_cli("deps", "T2", "--add", "T1")[0], 0)
        self.assertEqual(self.load()["tasks"][2]["depends_on"], ["T0", "T1"])
        # creating a cycle is refused and leaves the plan untouched
        before = self.path.read_text()
        code, _, err = self.run_cli("deps", "T0", "--add", "T3")
        self.assertEqual(code, 1)
        self.assertIn("cycle", err)
        self.assertEqual(self.path.read_text(), before)

    def test_add_before_orders_a_fix_ahead_of_a_live_task(self):
        # F1 overlaps T2 (unordered -> invalid), but --before T2 makes T2 wait for F1
        fix = task("F1", ["src/ui/Button.tsx"], ["T0"], kind="fix")
        self.assertEqual(self.run_cli("add", json.dumps(fix))[0], 1)
        code, _, err = self.run_cli("add", json.dumps(fix), "--before", "T2")
        self.assertEqual(code, 0, err)
        self.assertIn("F1", self.load()["tasks"][2]["depends_on"])

    def test_cannot_start_task_with_unfinished_deps(self):
        code, _, err = self.run_cli("set", "T1", "status=building")
        self.assertEqual(code, 1)
        self.assertIn("T0", err)

    def test_fix_rounds_are_counted_and_capped(self):
        self.run_cli("set", "T0", "status=building")
        for _ in range(3):
            self.assertEqual(self.run_cli("set", "T0", "status=review")[0], 0)
            self.assertEqual(self.run_cli("set", "T0", "status=fixing")[0], 0)
        self.assertEqual(self.load()["tasks"][0]["attempts"], 3)
        self.run_cli("set", "T0", "status=review")
        code, _, err = self.run_cli("set", "T0", "status=fixing")
        self.assertEqual(code, 1)
        self.assertIn("max_fix_rounds", err)

    def test_note_appends(self):
        self.run_cli("set", "T0", "note=first")
        self.run_cli("set", "T0", "note=second")
        self.assertEqual(self.load()["tasks"][0]["notes"], ["first", "second"])

    def test_unknown_key_and_task(self):
        self.assertEqual(self.run_cli("set", "T0", "colour=red")[0], 1)
        self.assertEqual(self.run_cli("set", "T9", "status=building")[0], 1)

    def test_ready_cli(self):
        code, out, _ = self.run_cli("ready")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), ["T0"])

    def test_waves_cli(self):
        code, out, _ = self.run_cli("waves")
        self.assertEqual(json.loads(out), [["T0"], ["T1", "T2"], ["T3"]])

    def test_scope(self):
        files = "src/api/users.ts\ntests/api/users.test.ts\npackage.json\nsrc/ui/Button.tsx\nREADME.md\n"
        code, out, _ = self.run_cli("scope", "T1", "-", stdin=files)
        self.assertEqual(code, 1)
        res = json.loads(out)
        self.assertEqual(res["in_scope"], ["src/api/users.ts", "tests/api/users.test.ts"])
        self.assertEqual(res["shared"], ["package.json"])
        self.assertEqual(
            res["out_of_scope"],
            [{"file": "src/ui/Button.tsx", "owner": "T2"}, {"file": "README.md", "owner": None}],
        )

    def test_scope_clean(self):
        code, out, _ = self.run_cli("scope", "T1", "src/api/a.ts")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["out_of_scope"], [])

    def test_add_task(self):
        new = task("F1", ["src/api/fix.ts"], ["T1"])
        code, _, err = self.run_cli("add", json.dumps(new))
        self.assertEqual(code, 0, err)
        added = self.load()["tasks"][-1]
        self.assertEqual(added["status"], "pending")
        self.assertEqual(added["attempts"], 0)

    def test_add_invalid_task_leaves_plan_untouched(self):
        before = self.path.read_text()
        bad = task("F1", ["src/ui/**"], ["T0"])  # overlaps T2, unordered
        code, _, err = self.run_cli("add", json.dumps(bad))
        self.assertEqual(code, 1)
        self.assertIn("overlap", err)
        self.assertEqual(self.path.read_text(), before)

    def test_phase(self):
        self.assertEqual(self.run_cli("phase")[1].strip(), "plan")
        self.assertEqual(self.run_cli("phase", "build")[0], 0)
        self.assertEqual(self.run_cli("phase")[1].strip(), "build")
        self.assertEqual(self.load()["phase_history"][-1]["phase"], "build")
        self.assertEqual(self.run_cli("phase", "partying")[0], 1)

    def test_show(self):
        code, out, _ = self.run_cli("show", "T2")
        self.assertEqual(code, 0)
        res = json.loads(out)
        self.assertEqual(res["task"]["id"], "T2")
        self.assertEqual(res["commands"]["test"], "npm test")
        self.assertIn("package.json", res["shared"])
        self.assertEqual(self.run_cli("show", "T9")[0], 1)

    def test_schema_doc_example_is_valid(self):
        doc = (SCRIPT.parent.parent / "references" / "plan-schema.md").read_text()
        example = doc.split("```json", 1)[1].split("```", 1)[0]
        self.assertEqual(tg.validate(json.loads(example)), [])

    def test_summary(self):
        code, out, _ = self.run_cli("summary")
        self.assertEqual(code, 0)
        self.assertIn("| T1 |", out)
        self.assertIn("0/4 done", out)


GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
    "AUTOPILOT_ALLOW_TEMP": "1",  # these tests build throwaway repos in the temp dir
}


class GitFlowTest(unittest.TestCase):
    """start / merge / reset against a real temporary git repo."""

    def setUp(self):
        import os
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve() / "proj"
        self.root.mkdir()
        self.env = {**os.environ, **GIT_ENV}
        self.git("init", "-q", "-b", "main")
        (self.root / "README.md").write_text("demo\n")
        self.git("add", "README.md")
        self.git("commit", "-q", "-m", "chore: init")
        p = plan(
            task("T0", ["src/core/**"]),
            task("T1", ["src/api/**"], ["T0"]),
            task("T2", ["src/ui/**"], ["T0"]),
            base_branch="main",
        )
        (self.root / ".autopilot").mkdir()
        (self.root / ".autopilot" / "plan.json").write_text(json.dumps(p))

    def git(self, *args, cwd=None):
        r = subprocess.run(["git", *args], cwd=cwd or self.root, env=self.env,
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise AssertionError(f"git {args} failed: {r.stderr}")
        return r.stdout

    def cli(self, *args):
        r = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.root,
                           env=self.env, capture_output=True, text=True)
        return r.returncode, r.stdout, r.stderr

    def status(self, tid):
        p = json.loads((self.root / ".autopilot" / "plan.json").read_text())
        return next(t for t in p["tasks"] if t["id"] == tid)

    def commit_in(self, wt, rel, content, msg):
        f = Path(wt) / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(content)
        self.git("add", rel, cwd=wt)
        self.git("commit", "-q", "-m", msg, cwd=wt)

    def build_and_merge(self, tid, rel):
        code, out, err = self.cli("start", tid)
        self.assertEqual(code, 0, err)
        wt = json.loads(out)["worktree"]
        self.commit_in(wt, rel, f"{tid}\n", f"feat: {tid}")
        self.assertEqual(self.cli("set", tid, "status=review")[0], 0)
        code, _, err = self.cli("merge", tid)
        self.assertEqual(code, 0, err)
        return wt

    def test_start_creates_worktree_from_base(self):
        code, out, err = self.cli("start", "T0")
        self.assertEqual(code, 0, err)
        info = json.loads(out)
        self.assertEqual(info["branch"], "autopilot/T0")
        self.assertTrue((Path(info["worktree"]) / "README.md").exists())
        t = self.status("T0")
        self.assertEqual(t["status"], "building")
        self.assertEqual(t["worktree"], info["worktree"])
        # .autopilot is excluded locally so the main checkout stays clean
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_worktrees_live_outside_the_repo(self):
        # nested worktrees leak into test runners and module resolution of the main checkout
        _, out, _ = self.cli("start", "T0")
        wt = Path(json.loads(out)["worktree"])
        self.assertEqual(wt.parent, self.root.parent / "proj-worktrees")
        self.assertNotIn(self.root, wt.parents)

    def test_rename_out_of_another_tasks_area_is_refused(self):
        (self.root / "src/ui").mkdir(parents=True)
        (self.root / "src/ui/x.tsx").write_text("export const x = 'long enough content for rename detection';\n")
        self.git("add", "src")
        self.git("commit", "-q", "-m", "chore: seed ui")
        _, out, _ = self.cli("start", "T0")
        wt = json.loads(out)["worktree"]
        Path(wt, "src/core").mkdir(parents=True)
        self.git("mv", "src/ui/x.tsx", "src/core/x.tsx", cwd=wt)
        self.git("commit", "-q", "-m", "refactor: move", cwd=wt)
        self.cli("set", "T0", "status=review")
        code, _, err = self.cli("merge", "T0")
        self.assertEqual(code, 1)
        self.assertIn("src/ui/x.tsx", err)
        self.assertTrue((self.root / "src/ui/x.tsx").exists())

    def test_scope_without_files_uses_the_branch_diff(self):
        _, out, _ = self.cli("start", "T0")
        wt = json.loads(out)["worktree"]
        self.commit_in(wt, "src/core/a.ts", "a\n", "feat: a")
        self.commit_in(wt, "src/ui/b.tsx", "b\n", "feat: b")
        code, out, _ = self.cli("scope", "T0")
        self.assertEqual(code, 1)
        res = json.loads(out)
        self.assertEqual(res["in_scope"], ["src/core/a.ts"])
        self.assertEqual(res["out_of_scope"], [{"file": "src/ui/b.tsx", "owner": "T2"}])

    def test_merge_survives_a_deleted_worktree_dir(self):
        import shutil
        _, out, _ = self.cli("start", "T0")
        wt = json.loads(out)["worktree"]
        self.commit_in(wt, "src/core/a.ts", "a\n", "feat: a")
        self.cli("set", "T0", "status=review")
        shutil.rmtree(wt)
        code, _, err = self.cli("merge", "T0")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.status("T0")["status"], "done")
        self.assertNotIn("autopilot/T0", self.git("branch"))

    def test_merge_waits_for_dependencies_added_later(self):
        self.build_and_merge("T0", "src/core/a.ts")
        _, out, _ = self.cli("start", "T1")
        self.commit_in(json.loads(out)["worktree"], "src/api/x.ts", "x\n", "feat: api")
        self.assertEqual(self.cli("deps", "T1", "--add", "T2")[0], 0)
        self.cli("set", "T1", "status=review")
        code, _, err = self.cli("merge", "T1")
        self.assertEqual(code, 1)
        self.assertIn("T2", err)

    def test_non_conflict_merge_failure_is_not_called_a_conflict(self):
        hook = self.root / ".git" / "hooks" / "pre-merge-commit"
        hook.write_text("#!/bin/sh\necho 'policy says no' >&2\nexit 1\n")
        hook.chmod(0o755)
        _, out, _ = self.cli("start", "T0")
        self.commit_in(json.loads(out)["worktree"], "src/core/a.ts", "a\n", "feat: a")
        self.cli("set", "T0", "status=review")
        code, _, err = self.cli("merge", "T0")
        self.assertEqual(code, 1)
        self.assertNotIn("conflict", err.lower())
        self.assertIn("policy says no", err)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.status("T0")["status"], "review")

    def test_reset_is_capped(self):
        self.cli("start", "T0")
        self.assertEqual(self.cli("reset", "T0")[0], 0)
        self.cli("start", "T0")
        code, _, err = self.cli("reset", "T0")
        self.assertEqual(code, 1)
        self.assertIn("max_resets", err)
        self.assertEqual(self.cli("reset", "T0", "--force")[0], 0)
        self.assertEqual(self.status("T0")["resets"], 2)

    def test_cleanup_removes_cancelled_task_worktrees(self):
        self.build_and_merge("T0", "src/core/a.ts")
        _, out, _ = self.cli("start", "T2")
        wt = json.loads(out)["worktree"]
        self.cli("set", "T2", "status=failed")
        self.assertEqual(self.cli("set", "T2", "status=cancelled")[0], 0)
        code, _, err = self.cli("cleanup")
        self.assertEqual(code, 0, err)
        self.assertFalse(Path(wt).exists())
        self.assertNotIn("autopilot/T2", self.git("branch"))

    def test_find_locates_runs(self):
        code, out, _ = self.cli("find", str(self.root.parent))
        self.assertEqual(code, 0)
        runs = json.loads(out)
        self.assertEqual([r["root"] for r in runs], [str(self.root)])
        self.assertEqual(runs[0]["phase"], "plan")
        code, out, _ = self.cli("find", str(self.root))
        self.assertEqual(json.loads(out)[0]["root"], str(self.root))

    def test_start_refuses_a_project_in_a_temp_folder(self):
        # The OS deletes old temp files, so a paused run there is lost.
        del self.env["AUTOPILOT_ALLOW_TEMP"]
        code, _, err = self.cli("start", "T0")
        self.assertEqual(code, 1)
        self.assertIn("temp folder", err)
        self.assertEqual(self.status("T0").get("status", "pending"), "pending")
        self.assertTrue(tg.in_temp_dir(Path("/private/tmp/x/shelf")))
        self.assertTrue(tg.in_temp_dir(Path("/tmp/shelf")))
        self.assertFalse(tg.in_temp_dir(Path.home() / "shelf"))

    def test_start_refuses_unfinished_deps(self):
        code, _, err = self.cli("start", "T1")
        self.assertEqual(code, 1)
        self.assertIn("T0", err)

    def test_merge_then_next_wave_sees_merged_code(self):
        self.build_and_merge("T0", "src/core/a.ts")
        self.assertEqual(self.status("T0")["status"], "done")
        self.assertTrue((self.root / "src/core/a.ts").exists())
        self.assertNotIn("autopilot/T0", self.git("branch"))
        code, out, _ = self.cli("start", "T1")
        self.assertEqual(code, 0)
        self.assertTrue((Path(json.loads(out)["worktree"]) / "src/core/a.ts").exists())

    def test_parallel_tasks_merge_cleanly(self):
        self.build_and_merge("T0", "src/core/a.ts")
        _, o1, _ = self.cli("start", "T1")
        _, o2, _ = self.cli("start", "T2")
        self.commit_in(json.loads(o1)["worktree"], "src/api/x.ts", "x\n", "feat: api")
        self.commit_in(json.loads(o2)["worktree"], "src/ui/y.tsx", "y\n", "feat: ui")
        for tid in ("T1", "T2"):
            self.cli("set", tid, "status=review")
            code, _, err = self.cli("merge", tid)
            self.assertEqual(code, 0, err)
        self.assertTrue((self.root / "src/api/x.ts").exists())
        self.assertTrue((self.root / "src/ui/y.tsx").exists())

    def test_merge_refuses_out_of_scope_changes(self):
        _, out, _ = self.cli("start", "T0")
        wt = json.loads(out)["worktree"]
        self.commit_in(wt, "src/ui/sneaky.tsx", "x\n", "feat: sneaky")
        self.cli("set", "T0", "status=review")
        code, _, err = self.cli("merge", "T0")
        self.assertEqual(code, 1)
        self.assertIn("src/ui/sneaky.tsx", err)
        self.assertEqual(self.status("T0")["status"], "review")

    def test_merge_requires_review_status(self):
        self.cli("start", "T0")
        code, _, err = self.cli("merge", "T0")
        self.assertEqual(code, 1)
        self.assertIn("review", err)

    def test_merge_requires_commits(self):
        self.cli("start", "T0")
        self.cli("set", "T0", "status=review")
        code, _, err = self.cli("merge", "T0")
        self.assertEqual(code, 1)
        self.assertIn("no commits", err)

    def test_merge_refuses_uncommitted_worktree(self):
        _, out, _ = self.cli("start", "T0")
        wt = json.loads(out)["worktree"]
        self.commit_in(wt, "src/core/a.ts", "a\n", "feat: a")
        (Path(wt) / "src/core/b.ts").write_text("dirty\n")
        self.cli("set", "T0", "status=review")
        code, _, err = self.cli("merge", "T0")
        self.assertEqual(code, 1)
        self.assertIn("uncommitted", err)

    def test_merge_conflict_is_aborted_cleanly(self):
        # shared file edited on both sides -> conflict
        self.build_and_merge("T0", "src/core/a.ts")
        _, o1, _ = self.cli("start", "T1")
        _, o2, _ = self.cli("start", "T2")
        self.commit_in(json.loads(o1)["worktree"], "package.json", '{"a":1}\n', "chore: dep a")
        self.commit_in(json.loads(o2)["worktree"], "package.json", '{"b":2}\n', "chore: dep b")
        for tid in ("T1", "T2"):
            self.cli("set", tid, "status=review")
        self.assertEqual(self.cli("merge", "T1")[0], 0)
        code, _, err = self.cli("merge", "T2")
        self.assertEqual(code, 1)
        self.assertIn("conflict", err.lower())
        self.assertIn("package.json", err)
        self.assertEqual(self.git("status", "--porcelain"), "")  # merge aborted
        self.assertEqual(self.status("T2")["status"], "review")

    def test_sync_brings_base_into_task_branch(self):
        self.build_and_merge("T0", "src/core/a.ts")
        _, o1, _ = self.cli("start", "T1")
        _, o2, _ = self.cli("start", "T2")
        wt1, wt2 = json.loads(o1)["worktree"], json.loads(o2)["worktree"]
        self.commit_in(wt1, "src/api/x.ts", "x\n", "feat: api")
        self.commit_in(wt2, "src/ui/y.tsx", "y\n", "feat: ui")
        self.cli("set", "T1", "status=review")
        self.assertEqual(self.cli("merge", "T1")[0], 0)
        code, out, err = self.cli("sync", "T2")
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["updated"])
        self.assertTrue((Path(wt2) / "src/api/x.ts").exists())
        # already up to date the second time
        self.assertFalse(json.loads(self.cli("sync", "T2")[1])["updated"])
        # scope still only counts T2's own changes after the sync merge
        self.cli("set", "T2", "status=review")
        self.assertEqual(self.cli("merge", "T2")[0], 0)

    def test_sync_conflict_is_aborted(self):
        self.build_and_merge("T0", "src/core/a.ts")
        _, o1, _ = self.cli("start", "T1")
        _, o2, _ = self.cli("start", "T2")
        wt2 = json.loads(o2)["worktree"]
        self.commit_in(json.loads(o1)["worktree"], "package.json", '{"a":1}\n', "chore: a")
        self.commit_in(wt2, "package.json", '{"b":2}\n', "chore: b")
        self.cli("set", "T1", "status=review")
        self.cli("merge", "T1")
        code, _, err = self.cli("sync", "T2")
        self.assertEqual(code, 1)
        self.assertIn("package.json", err)
        self.assertEqual(self.git("status", "--porcelain", cwd=wt2), "")

    def test_reset_discards_task_work(self):
        _, out, _ = self.cli("start", "T0")
        wt = json.loads(out)["worktree"]
        self.commit_in(wt, "src/core/a.ts", "a\n", "feat: a")
        code, _, err = self.cli("reset", "T0")
        self.assertEqual(code, 0, err)
        self.assertFalse(Path(wt).exists())
        self.assertNotIn("autopilot/T0", self.git("branch"))
        t = self.status("T0")
        self.assertEqual((t["status"], t["attempts"], t.get("worktree")), ("pending", 0, None))

    def test_main_checkout_must_be_on_base_branch(self):
        self.git("checkout", "-q", "-b", "other")
        code, _, err = self.cli("start", "T0")
        self.assertEqual(code, 1)
        self.assertIn("main", err)


if __name__ == "__main__":
    unittest.main()
