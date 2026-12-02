"""Tests for plugins/devkit/hooks/protect_env.py (exit 2 blocks, 0 allows)."""
import unittest

from hook_helpers import run_hook

HOOK = "protect_env.py"
BLOCKED_MSG = "Blocked by devkit"


class ProtectEnvTest(unittest.TestCase):
    def assertBlocked(self, payload):
        code, stderr = run_hook(HOOK, payload)
        self.assertEqual(code, 2, stderr)
        self.assertIn(BLOCKED_MSG, stderr)

    def assertAllowed(self, payload):
        code, stderr = run_hook(HOOK, payload)
        self.assertEqual(code, 0, stderr)

    def test_read_root_env_blocked(self):
        self.assertBlocked({"tool_name": "Read", "tool_input": {"file_path": "/x/.env"}})

    def test_read_nested_env_local_blocked(self):
        self.assertBlocked({"tool_name": "Read", "tool_input": {"file_path": "frontend/.env.local"}})

    def test_read_env_example_allowed(self):
        self.assertAllowed({"tool_name": "Read", "tool_input": {"file_path": ".env.example"}})

    def test_read_env_js_allowed(self):
        self.assertAllowed({"tool_name": "Read", "tool_input": {"file_path": "src/env.js"}})

    def test_read_envrc_allowed(self):
        self.assertAllowed({"tool_name": "Read", "tool_input": {"file_path": ".envrc"}})

    def test_write_env_production_blocked(self):
        self.assertBlocked({"tool_name": "Write", "tool_input": {"file_path": ".env.production", "content": "X=1"}})

    def test_grep_env_path_blocked(self):
        self.assertBlocked({"tool_name": "Grep", "tool_input": {"path": "backend/.env", "pattern": "KEY"}})

    def test_bash_cat_env_blocked(self):
        self.assertBlocked({"tool_name": "Bash", "tool_input": {"command": "cat .env"}})

    def test_bash_grep_env_local_pipe_blocked(self):
        self.assertBlocked({"tool_name": "Bash", "tool_input": {"command": "grep KEY backend/.env.local | head"}})

    def test_bash_cat_env_example_allowed(self):
        self.assertAllowed({"tool_name": "Bash", "tool_input": {"command": "cat .env.example"}})

    def test_bash_npm_run_dev_allowed(self):
        self.assertAllowed({"tool_name": "Bash", "tool_input": {"command": "npm run dev --prefix frontend"}})

    def test_bash_source_venv_allowed(self):
        self.assertAllowed({"tool_name": "Bash", "tool_input": {"command": "source .venv/bin/activate"}})

    def test_malformed_json_allowed(self):
        self.assertAllowed("not json")


if __name__ == "__main__":
    unittest.main()
