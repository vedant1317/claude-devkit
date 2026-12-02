"""Tests for plugins/devkit/hooks/no_ai_attribution.py (exit 2 blocks, 0 allows)."""
import os
import tempfile
import unittest

from hook_helpers import run_hook

HOOK = "no_ai_attribution.py"
TRAILER = "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"


def bash(cmd, **extra):
    payload = {"tool_name": "Bash", "tool_input": {"command": cmd}}
    payload.update(extra)
    return payload


class NoAiAttributionTest(unittest.TestCase):
    def assertBlocked(self, payload):
        code, stderr = run_hook(HOOK, payload)
        self.assertEqual(code, 2, stderr)
        self.assertIn("AI attribution", stderr)

    def assertAllowed(self, payload):
        code, stderr = run_hook(HOOK, payload)
        self.assertEqual(code, 0, stderr)

    def test_blocks_coauthor_trailer(self):
        self.assertBlocked(bash('git commit -m "fix\n\n%s"' % TRAILER))

    def test_blocks_pr_footer(self):
        self.assertBlocked(bash(
            'gh pr create --title x --body "...\n\U0001F916 Generated with '
            '[Claude Code](https://claude.com/claude-code)"'))

    def test_blocks_message_file(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
            f.write("fix\n\n" + TRAILER + "\n")
        try:
            self.assertBlocked(bash("git commit -F " + f.name))
        finally:
            os.unlink(f.name)

    def test_blocks_message_file_relative_to_top_level_cwd(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "msg.txt"), "w") as f:
                f.write(TRAILER)
            self.assertBlocked(bash("git commit --file=msg.txt", cwd=d))

    def test_blocks_in_chained_command(self):
        self.assertBlocked(bash('git add . && git commit -m "x\n%s"' % TRAILER))

    def test_blocks_newline_separated_commit(self):
        self.assertBlocked(bash('git add .\ngit commit -m "x\n%s"' % TRAILER))

    def test_blocks_background_separated_commit(self):
        self.assertBlocked(bash('git add . & git commit -m "x\n%s"' % TRAILER))

    def test_blocks_git_global_options(self):
        self.assertBlocked(bash('git -c user.name=a commit -m "x\n%s"' % TRAILER))
        self.assertBlocked(bash('git --no-pager commit -m "x\n%s"' % TRAILER))
        self.assertBlocked(bash('git -C repo commit -m "x\n%s"' % TRAILER))

    def test_blocks_subshell_commit(self):
        self.assertBlocked(bash('(git commit -m "x\n%s")' % TRAILER))
        self.assertBlocked(bash('{ git commit -m "x\n%s"; }' % TRAILER))
        self.assertBlocked(bash('echo $(git commit -m "x\n%s")' % TRAILER))

    def test_allows_amend_no_edit(self):
        self.assertAllowed(bash("git commit --amend --no-edit"))

    def test_allows_plain_commit(self):
        self.assertAllowed(bash('git commit -m "feat: add radio"'))

    def test_allows_missing_message_file(self):
        self.assertAllowed(bash("git commit -F /nonexistent/msg.txt"))

    def test_allows_search_for_trailer(self):
        self.assertAllowed(bash('grep -rn "Co-Authored-By: Claude" .'))
        self.assertAllowed(bash('git log --grep="Co-Authored-By: Claude"'))

    def test_ignores_other_tools(self):
        self.assertAllowed({"tool_name": "Read", "tool_input": {"file_path": "x"}})

    def test_malformed_allowed(self):
        self.assertAllowed("not json")
        self.assertAllowed({"tool_name": "Bash", "tool_input": "oops"})


if __name__ == "__main__":
    unittest.main()
