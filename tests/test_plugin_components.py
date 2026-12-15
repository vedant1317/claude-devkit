"""Static checks for devkit agents and the autopilot skill: frontmatter, cross-references, safety."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PLUGIN = REPO / "plugins" / "devkit"
AGENTS = PLUGIN / "agents"
SKILLS = PLUGIN / "skills"
AUTOPILOT = SKILLS / "autopilot"
MODELS = {"sonnet", "opus", "haiku", "fable", "inherit"}
READ_ONLY = {"reviewer", "acceptance-tester", "ui-qa", "project-auditor", "deploy-doctor"}
PIPELINE_AGENTS = {"architect", "builder", "reviewer", "acceptance-tester",
                   "ui-qa", "project-auditor", "deploy-doctor"}


def frontmatter(path: Path) -> dict:
    text = path.read_text()
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        raise AssertionError(f"{path} has no frontmatter")
    out = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip().strip('"')
    return out


def tool_set(value: str) -> set:
    return {t.strip() for t in value.split(",") if t.strip()}


class AgentFrontmatterTest(unittest.TestCase):
    def test_every_agent_is_well_formed(self):
        files = sorted(AGENTS.glob("*.md"))
        self.assertTrue(files)
        for f in files:
            fm = frontmatter(f)
            self.assertEqual(fm.get("name"), f.stem, f.name)
            self.assertGreater(len(fm.get("description", "")), 80, f"{f.name}: description too thin to route on")
            self.assertIn(fm.get("model"), MODELS, f.name)
            self.assertFalse("tools" in fm and "disallowedTools" in fm, f"{f.name}: use tools OR disallowedTools")

    def test_read_only_agents_cannot_write(self):
        for name in READ_ONLY:
            fm = frontmatter(AGENTS / f"{name}.md")
            if "tools" in fm:
                self.assertFalse(tool_set(fm["tools"]) & {"Write", "Edit", "NotebookEdit"}, name)
            else:
                self.assertTrue({"Write", "Edit", "NotebookEdit"} <= tool_set(fm.get("disallowedTools", "")), name)

    def test_pipeline_workers_cannot_spawn_agents(self):
        # The orchestrator is the only spawner, so state stays in one place.
        for name in ("architect", "builder", "reviewer", "acceptance-tester"):
            self.assertIn("Agent", tool_set(frontmatter(AGENTS / f"{name}.md").get("disallowedTools", "")), name)

    def test_pipeline_descriptions_are_strict_yaml_safe(self):
        # An unquoted ": " in a plain scalar is invalid YAML; some loaders drop the description.
        files = [AGENTS / f"{n}.md" for n in ("architect", "builder", "reviewer", "acceptance-tester")]
        files.append(AUTOPILOT / "SKILL.md")
        for f in files:
            desc = frontmatter(f)["description"]
            if not desc.startswith(("'", '"', ">", "|")):
                self.assertNotIn(": ", desc, f.name)
                self.assertNotIn(" #", desc, f.name)

    def test_agent_skill_preloads_are_model_invoked(self):
        # Claude Code silently skips preloading a skill with disable-model-invocation: true
        # (verified with a canary plugin), so an agent listing one would start without it.
        user_invoked = {
            d.name for d in SKILLS.iterdir()
            if (d / "SKILL.md").exists()
            and frontmatter(d / "SKILL.md").get("disable-model-invocation") == "true"
        }
        for f in AGENTS.glob("*.md"):
            text = f.read_text().split("\n---\n", 1)[0]
            listed = re.findall(r"^\s*-\s*(?:devkit:)?([a-z0-9-]+)\s*$", text.split("skills:", 1)[1], re.M) \
                if "\nskills:" in text else []
            self.assertFalse(set(listed) & user_invoked, f"{f.name} preloads user-invoked {set(listed) & user_invoked}")

    def test_no_agent_suggests_ai_attribution(self):
        for f in AGENTS.glob("*.md"):
            text = f.read_text()
            self.assertNotRegex(text, r"(?im)^\s*co-authored-by:", f.name)


class AutopilotSkillTest(unittest.TestCase):
    def setUp(self):
        self.skill = (AUTOPILOT / "SKILL.md").read_text()
        self.fm = frontmatter(AUTOPILOT / "SKILL.md")

    def test_frontmatter(self):
        self.assertEqual(self.fm["name"], "autopilot")
        self.assertEqual(self.fm.get("disable-model-invocation"), "true")
        self.assertIn("argument-hint", self.fm)
        self.assertIn("$ARGUMENTS", self.skill)

    def test_every_named_agent_exists(self):
        named = set(re.findall(r"devkit:([a-z-]+)", self.skill + (AUTOPILOT / "references" / "briefs.md").read_text()))
        agents = {f.stem for f in AGENTS.glob("*.md")}
        skills = {d.name for d in SKILLS.iterdir() if d.is_dir()}
        commands = {f.stem for f in (PLUGIN / "commands").glob("*.md")}
        unknown = named - agents - skills - commands
        self.assertEqual(unknown, set())
        self.assertTrue(PIPELINE_AGENTS <= agents)

    def test_referenced_files_exist(self):
        for ref in set(re.findall(r"`(references/[a-z-]+\.md)`", self.skill)):
            self.assertTrue((AUTOPILOT / ref).exists(), ref)
        self.assertTrue((AUTOPILOT / "scripts" / "taskgraph.py").exists())

    def test_script_commands_mentioned_exist(self):
        script = (AUTOPILOT / "scripts" / "taskgraph.py").read_text()
        listed = re.search(r"<(check\|[a-z|]+)>", self.skill).group(1).split("|")
        for cmd in listed:
            self.assertRegex(script, rf'"{cmd}"', cmd)

    def test_no_isolation_on_builders(self):
        # worktrees must come from taskgraph start (local base), not Agent isolation (remote default)
        self.assertNotIn("isolation:", (AGENTS / "builder.md").read_text())


class MarketplaceTest(unittest.TestCase):
    def test_external_plugins_are_pinned_to_a_commit(self):
        # Third-party skills steer the agent, so only a reviewed commit may be installed.
        import json
        market = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text())
        external = [p for p in market["plugins"] if isinstance(p["source"], dict)]
        self.assertTrue(external)
        for p in external:
            self.assertRegex(p["source"].get("sha", ""), r"^[0-9a-f]{40}$", p["name"])


if __name__ == "__main__":
    unittest.main()
