#!/usr/bin/env python3
"""validate.py checks plugin agents: file name, frontmatter, skills, headings, budget and the manifest.

    python3 tests/test_validate_agents.py
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import validate  # noqa: E402

SECTIONS = ("Skills it uses", "How it works", "What it returns", "Rules", "When not to use this agent")


def agent_text(name="helper", extra="", sections=SECTIONS, description="Helps. Use when asked."):
    head = "---\nname: %s\n%s%s---\n\n# Helper\n\nRole.\n\n" % (
        name, "description: %s\n" % description if description else "", extra)
    return head + "".join("## %s\n\n- x\n\n" % s for s in sections)


class Agents(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.plugins = self.root / "plugins"
        for target, value in (("REPO", str(self.root)), ("PLUGINS", str(self.plugins)),
                              ("FAILURES", []), ("WARNINGS", [])):
            patcher = patch.object(validate, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.plugin = self.plugins / "p"
        (self.plugin / "skills" / "do-it").mkdir(parents=True)
        (self.plugin / "skills" / "do-it" / "SKILL.md").write_text("---\nname: do-it\n---\n")

    def agent(self, filename="helper.agent.md", text=None):
        agents = self.plugin / "agents"
        agents.mkdir(exist_ok=True)
        (agents / filename).write_text(agent_text() if text is None else text)

    def failures(self):
        validate.check_agents("p", str(self.plugin))
        return "\n".join(validate.FAILURES)

    def test_a_good_agent_passes(self):
        self.agent(text=agent_text(extra="model: opus\nskills: [do-it]\n"))
        self.assertEqual(self.failures(), "")

    def test_the_namespaced_skill_form_passes(self):
        self.agent(text=agent_text(extra="skills: [p:do-it]\n"))
        self.assertEqual(self.failures(), "")

    def test_a_plugin_without_agents_is_fine(self):
        self.assertEqual(self.failures(), "")

    def test_a_file_without_the_agent_suffix_fails(self):
        self.agent("helper.md")
        self.assertIn("does not end in .agent.md", self.failures())

    def test_a_name_that_is_not_the_stem_fails(self):
        self.agent(text=agent_text(name="other"))
        self.assertIn("name is 'other' but the file is 'helper'", self.failures())

    def test_a_name_that_is_not_kebab_case_fails(self):
        self.agent("My_Agent.agent.md", agent_text(name="My_Agent"))
        self.assertIn("kebab-case", self.failures())

    def test_a_missing_description_fails(self):
        self.agent(text=agent_text(description=""))
        self.assertIn("no description", self.failures())

    def test_a_tools_key_fails(self):
        self.agent(text=agent_text(extra="tools: Read, Grep\n"))
        self.assertIn("unsupported key(s) 'tools'", self.failures())

    def test_other_host_keys_fail(self):
        for key in ("permissionMode: plan", "hooks: x", "mcpServers: x", "color: red"):
            validate.FAILURES.clear()
            self.agent(text=agent_text(extra=key + "\n"))
            self.assertIn("unsupported key", self.failures(), key)

    def test_an_unknown_model_fails(self):
        self.agent(text=agent_text(extra="model: gpt-5\n"))
        self.assertIn("model is 'gpt-5'", self.failures())

    def test_each_model_alias_passes(self):
        for model in ("opus", "sonnet", "haiku"):
            self.agent(text=agent_text(extra="model: %s\n" % model))
            self.assertEqual(self.failures(), "", model)

    def test_a_skill_that_is_not_in_the_plugin_fails(self):
        self.agent(text=agent_text(extra="skills: [do-it, ghost]\n"))
        self.assertIn("'ghost' is not a skill of plugin 'p'", self.failures())

    def test_a_missing_heading_fails(self):
        for missing in SECTIONS:
            validate.FAILURES.clear()
            self.agent(text=agent_text(sections=[s for s in SECTIONS if s != missing]))
            self.assertIn("no `## %s` section" % missing, self.failures())

    def test_a_heading_inside_a_code_fence_does_not_count(self):
        text = agent_text(sections=SECTIONS[:-1]) + "```\n## When not to use this agent\n```\n"
        self.agent(text=text)
        self.assertIn("When not to use this agent", self.failures())

    def test_a_file_over_the_budget_fails(self):
        self.agent(text=agent_text() + "line\n" * 150)
        self.assertIn("over the 150-line budget", self.failures())

    def test_a_link_outside_the_plugin_fails(self):
        self.agent(text=agent_text() + "[x](../../../README.md)\n")
        (self.root / "README.md").write_text("x")
        self.assertIn("outside the plugin", self.failures())

    def test_no_frontmatter_fails(self):
        self.agent(text="# Helper\n")
        self.assertIn("no YAML frontmatter", self.failures())

    def test_an_agents_key_in_plugin_json_fails(self):
        for folder, nested in ((".github", "plugin"), (".claude-plugin", "")):
            target = self.plugin / folder / nested if nested else self.plugin / folder
            target.mkdir(parents=True)
            (target / "plugin.json").write_text(json.dumps({
                "name": "p", "description": "d", "version": "0.1.0",
                "skills": ["./skills/do-it/"], "agents": ["./agents/helper.agent.md"]}))
        validate.check_plugin("p")
        self.assertIn("has an `agents` key", "\n".join(validate.FAILURES))


class Template(unittest.TestCase):
    def test_the_agent_template_passes_the_checks(self):
        with patch.object(validate, "FAILURES", []):
            validate.check_agents("_template", os.path.join(REPO, "plugins", "_template"))
            self.assertEqual(validate.FAILURES, [])
        self.assertTrue(os.path.isfile(
            os.path.join(REPO, "plugins", "_template", "agents", "example-agent.agent.md")))


if __name__ == "__main__":
    unittest.main()
