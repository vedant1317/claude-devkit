"""Tests for scripts/install-rules.sh (always run with HOME pointed at a temp dir)."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "install-rules.sh"
RULES = REPO / "rules"
RULE_COUNT = 7  # stack is split into stack-python + stack-frontend (one paths set per file)


class InstallRulesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name)
        self.dest = self.home / ".claude" / "rules"

    def run_script(self, *args):
        return subprocess.run(
            ["bash", str(SCRIPT), *args],
            env={**os.environ, "HOME": str(self.home)},
            capture_output=True, text=True,
        )

    def devkit_entries(self):
        return sorted(p for p in self.dest.glob("devkit-*"))

    def test_rule_files_exist_and_are_short(self):
        files = sorted(RULES.glob("*.md"))
        self.assertEqual(len(files), RULE_COUNT)
        for f in files:
            self.assertLessEqual(len(f.read_text().splitlines()), 25, f.name)

    def test_stack_rules_have_paths_frontmatter(self):
        for name in ("stack-python", "stack-frontend"):
            self.assertTrue((RULES / f"{name}.md").read_text().startswith("---\npaths:"), name)

    def test_install_twice_is_idempotent(self):
        for _ in range(2):
            r = self.run_script()
            self.assertEqual(r.returncode, 0, r.stderr)
        entries = self.devkit_entries()
        self.assertEqual(len(entries), RULE_COUNT)
        for e in entries:
            self.assertTrue(e.is_symlink(), e)
            self.assertEqual(e.resolve().parent, RULES.resolve())
            self.assertEqual(e.name, "devkit-" + e.resolve().name)
        self.assertEqual(len(list(self.dest.iterdir())), RULE_COUNT)

    def test_prints_one_line_per_rule(self):
        r = self.run_script()
        self.assertEqual(len(r.stdout.strip().splitlines()), RULE_COUNT)

    def test_uninstall_removes_only_owned_symlinks(self):
        self.run_script()
        keep = self.dest / "mine.md"
        keep.write_text("mine")
        foreign_target = self.home / "elsewhere.md"
        foreign_target.write_text("x")
        foreign = self.dest / "devkit-foreign.md"
        foreign.symlink_to(foreign_target)
        regular = self.dest / "devkit-regular.md"
        regular.write_text("not a symlink")
        r = self.run_script("--uninstall")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(p.name for p in self.devkit_entries()),
                         ["devkit-foreign.md", "devkit-regular.md"])
        self.assertEqual(keep.read_text(), "mine")

    def test_uninstall_with_no_install_is_ok(self):
        r = self.run_script("--uninstall")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_unknown_flag_fails(self):
        self.assertNotEqual(self.run_script("--bogus").returncode, 0)


if __name__ == "__main__":
    unittest.main()
