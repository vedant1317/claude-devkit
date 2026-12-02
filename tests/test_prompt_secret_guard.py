"""Tests for plugins/devkit/hooks/prompt_secret_guard.py (exit 2 blocks, 0 allows).

All secret-looking values are assembled at runtime so no real-looking
literal ever lands in the repo.
"""
import unittest

from hook_helpers import run_hook

HOOK = "prompt_secret_guard.py"

MIXED_TOKEN = "Ab1" * 9  # 27 chars: upper + lower + digit


def prompt(text):
    return {"hook_event_name": "UserPromptSubmit", "prompt": text}


class PromptSecretGuardTest(unittest.TestCase):
    def assertBlocked(self, text, kind=None):
        code, stderr = run_hook(HOOK, prompt(text))
        self.assertEqual(code, 2, stderr)
        self.assertIn("Prompt not sent", stderr)
        if kind:
            self.assertIn(kind, stderr)

    def assertAllowed(self, payload):
        code, stderr = run_hook(HOOK, payload)
        self.assertEqual(code, 0, stderr)

    def test_flags_aws_key(self):
        self.assertBlocked("use " + "AKIA" + "A" * 16 + " for s3", "AWS access key")

    def test_flags_anthropic_key(self):
        self.assertBlocked("key is " + "sk-ant-" + "x" * 24, "Anthropic key")

    def test_flags_razorpay_key(self):
        self.assertBlocked("rzp_" + "live_" + "a" * 16)

    def test_flags_mongo_uri_with_password(self):
        self.assertBlocked("mongodb+srv://" + "user" + ":" + "hunter2" + "@cluster0.example.net/db")

    def test_flags_private_key_header(self):
        self.assertBlocked("-----BEGIN " + "RSA PRIVATE KEY" + "-----")

    def test_flags_github_token(self):
        self.assertBlocked("ghp_" + "a" * 36)

    def test_flags_value_before_label(self):
        self.assertBlocked(MIXED_TOKEN + " api secret  myapp key name")

    def test_flags_label_before_value(self):
        self.assertBlocked("api secret: " + MIXED_TOKEN)

    def test_allows_unlabelled_mixed_token(self):
        self.assertAllowed(prompt("build id " + MIXED_TOKEN + " finished fine"))

    def test_allows_git_sha(self):
        self.assertAllowed(prompt("token refresh landed in " + "a1b2c3d4e5" * 4))

    def test_allows_uuid_and_url(self):
        self.assertAllowed(prompt("session 8f951c62-11a8-40fb-9879-e896a50b170e"))
        self.assertAllowed(prompt("https://sentinel-rx-two.vercel.app/"))

    def test_override_tag(self):
        self.assertAllowed(prompt("AKIA" + "A" * 16 + " #allow-secret"))

    def test_malformed_json_allowed(self):
        self.assertAllowed("not json")

    def test_missing_prompt_allowed(self):
        self.assertAllowed({"hook_event_name": "UserPromptSubmit"})

    def test_non_string_prompt_allowed(self):
        self.assertAllowed({"prompt": 123})

    def test_long_prompt_is_fast(self):
        self.assertAllowed(prompt(("a" * 5000 + " ") * 200))


if __name__ == "__main__":
    unittest.main()
