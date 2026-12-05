"""Tests for the skill-evaluator measurement script."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "plugins" / "devkit" / "skills" / "skill-evaluator" / "scripts" / "skill_stats.py"

_spec = importlib.util.spec_from_file_location("skill_stats", SCRIPT)
ss = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ss)

SHARED = "Run the full test suite before you claim the work is finished and green."


def write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


class SkillStatsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        write(self.root, "skills/alpha/SKILL.md",
              "---\nname: alpha\ndescription: Use when debugging a red test or a flaky build.\n---\n\n"
              "Step one.\n\nRead [the playbook](references/playbook.md) when the bug is intermittent.\n"
              "Never guess. Do not skip logs. Avoid rewriting tests.\n" + SHARED + "\n")
        write(self.root, "skills/alpha/references/playbook.md", "# Playbook\n")
        write(self.root, "skills/beta/SKILL.md",
              "---\nname: beta\ndescription: Use when starting a project. Use when kicking off.\n"
              "disable-model-invocation: true\n---\n\nSee `references/missing.md` for details.\n" + SHARED + "\n")
        write(self.root, "commands/gamma.md",
              "---\ndescription: Ship the repo\ndisable-model-invocation: true\n---\n\nDo it.\n")

    def report(self):
        return ss.scan(self.root)

    def item(self, name):
        return next(i for i in self.report()["items"] if i["name"] == name)

    def test_finds_skills_and_commands(self):
        names = sorted(i["name"] for i in self.report()["items"])
        self.assertEqual(names, ["alpha", "beta", "gamma"])
        self.assertEqual(self.item("gamma")["kind"], "command")

    def test_invocation(self):
        self.assertEqual(self.item("alpha")["invocation"], "model")
        self.assertEqual(self.item("beta")["invocation"], "user")

    def test_body_lines_exclude_frontmatter(self):
        self.assertEqual(self.item("gamma")["body_lines"], 1)

    def test_description_words(self):
        self.assertEqual(self.item("alpha")["description_words"], 10)

    def test_pointers_and_broken_pointers(self):
        a, b = self.item("alpha"), self.item("beta")
        self.assertEqual(a["pointers"], ["references/playbook.md"])
        self.assertEqual(a["broken_pointers"], [])
        self.assertEqual(b["broken_pointers"], ["references/missing.md"])

    def test_negations_counted(self):
        self.assertEqual(self.item("alpha")["negations"], 3)

    def test_flags(self):
        b = self.item("beta")
        self.assertIn("broken-pointer", b["flags"])
        # a user-invoked description should be a human one-liner, not a trigger list
        self.assertIn("user-invoked-trigger-list", b["flags"])
        self.assertNotIn("user-invoked-trigger-list", self.item("gamma")["flags"])

    def test_sprawl_flag_threshold(self):
        write(self.root, "skills/long/SKILL.md",
              "---\nname: long\ndescription: Use when long.\n---\n" + "line\n" * 205)
        self.assertIn("sprawl", self.item("long")["flags"])
        self.assertNotIn("sprawl", self.item("alpha")["flags"])
        r = ss.scan(self.root, sprawl=500)
        self.assertNotIn("sprawl", next(i for i in r["items"] if i["name"] == "long")["flags"])

    def test_cross_file_duplicates(self):
        dups = self.report()["duplicates"]
        self.assertEqual(len(dups), 1)
        self.assertEqual(sorted(dups[0]["files"]), ["alpha", "beta"])

    def test_context_load_total(self):
        r = self.report()
        # only model-invoked descriptions are always loaded
        self.assertEqual(r["context_load_words"], 10)

    def test_cli_json_and_markdown(self):
        out = subprocess.run([sys.executable, str(SCRIPT), str(self.root), "--json"],
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(len(json.loads(out)["items"]), 3)
        md = subprocess.run([sys.executable, str(SCRIPT), str(self.root)],
                            capture_output=True, text=True, check=True).stdout
        self.assertIn("| alpha |", md)
        self.assertIn("broken-pointer", md)

    def test_missing_dir_errors(self):
        r = subprocess.run([sys.executable, str(SCRIPT), str(self.root / "nope")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("not found", r.stderr)

    def test_real_devkit_scans_cleanly(self):
        r = ss.scan(REPO / "plugins" / "devkit")
        self.assertGreaterEqual(len(r["items"]), 20)
        self.assertEqual([i["name"] for i in r["items"] if "broken-pointer" in i["flags"]], [])


if __name__ == "__main__":
    unittest.main()
