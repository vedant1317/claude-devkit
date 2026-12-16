"""Tests for the skill-climb scoring script. No model calls."""
from __future__ import annotations

import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PLUGIN = REPO / "plugins" / "devkit"
CLIMB = PLUGIN / "skills" / "skill-climb"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ts = load("trigger_score", CLIMB / "scripts" / "trigger_score.py")
stats = load("skill_stats_for_climb", PLUGIN / "skills" / "skill-evaluator" / "scripts" / "skill_stats.py")


def msg(mid, *blocks):
    content = [{"type": "tool_use", "name": b[0], "input": {"skill": b[1]}} if isinstance(b, tuple)
               else {"type": "text", "text": b} for b in blocks]
    return json.dumps({"type": "assistant", "message": {"id": mid, "content": content, "usage": {"output_tokens": 5}}})


def run(results, **over):
    return {"set": "climb", "model": "sonnet", "prompts": "x", "results": results, **over}


def res(i, passes, runs=1):
    return {"id": i, "passes": passes, "runs": runs}


class FirstReplyTest(unittest.TestCase):
    def test_collects_every_event_of_the_first_message_only(self):
        r = ts.first_reply(['{"type":"system"}', "not json", msg("a", "hi"), msg("a", ("Skill", "devkit:debugging")),
                            msg("a", ("Skill", "x:y")), msg("b", ("Skill", "devkit:late"))])
        self.assertEqual(r["skills"], ["devkit:debugging", "x:y"])
        self.assertTrue(r["replied"])

    def test_no_reply_is_reported(self):
        r = ts.first_reply(['{"type":"result","is_error":true,"result":"limit"}'])
        self.assertFalse(r["replied"])
        self.assertEqual(r["error"], "limit")


class GradeTest(unittest.TestCase):
    def test_positive_and_negative(self):
        want = {"accept": ["devkit:debugging"]}
        self.assertTrue(ts.grade(want, ["superpowers:x", "devkit:debugging"]))
        self.assertFalse(ts.grade(want, ["superpowers:x"]))
        self.assertFalse(ts.grade(want, []))
        self.assertTrue(ts.grade({"accept": []}, ["superpowers:x"]))
        self.assertFalse(ts.grade({"accept": []}, ["devkit:debugging"]))


class CompareTest(unittest.TestCase):
    def test_fixed_broken_and_chance(self):
        r = ts.compare(run([res("a", 0), res("b", 0), res("c", 1), res("d", 1)]),
                       run([res("a", 1), res("b", 1), res("c", 0), res("d", 1)]))
        self.assertEqual((r["fixed"], r["broken"], r["net"]), (["a", "b"], ["c"], 1))
        self.assertEqual(r["chance"], 0.5)

    def test_refuses_unlike_runs(self):
        for over in ({"model": "opus"}, {"set": "holdout"}, {"prompts": "y"}):
            with self.assertRaises(ValueError):
                ts.compare(run([]), run([], **over))

    def test_errors_are_left_out(self):
        r = ts.compare(run([res("a", 0), {"id": "b", "error": "x"}]), run([res("a", 0), res("b", 1)]))
        self.assertEqual((r["compared"], r["fixed"]), (1, []))
        self.assertEqual(ts.summarize([res("a", 1), {"id": "b", "error": "x"}])["errors"], 1)


class PromptSetTest(unittest.TestCase):
    cases = json.loads(ts.PROMPTS.read_text())

    def test_prompts_do_not_point_at_code_that_is_not_there(self):
        vague = r"\bthis (?:\d+ line )?(?:file|function|component|script|class|module|query)\b"
        self.assertEqual([c["id"] for c in self.cases if re.search(vague, c["prompt"])], [])

    def test_ids_and_prompts_are_unique(self):
        for key in ("id", "prompt"):
            vals = [c[key] for c in self.cases]
            self.assertEqual(len(vals), len(set(vals)), key)

    def test_every_model_invoked_skill_is_covered_in_both_sets(self):
        names = {"devkit:" + i["name"] for i in stats.scan(PLUGIN)["items"] if i["invocation"] == "model"}
        for s in ("climb", "holdout"):
            lead = {c["accept"][0] for c in self.cases if c["set"] == s and c["accept"]}
            self.assertEqual(lead, names, s)
            self.assertTrue(any(not c["accept"] for c in self.cases if c["set"] == s))


if __name__ == "__main__":
    unittest.main()
