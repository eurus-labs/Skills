#!/usr/bin/env python3
"""The instruction files under .github/instructions say when they apply, and the README table agrees with them.

Checked here, offline:
- every `*.instructions.md` has one row in the README table, with the same `applyTo`, and every row has a file;
- each file's first paragraph after its title says when it applies;
- no `priority` field, P-label or ranking wording is left (nothing enforces a priority, so none is written);
- the layout tree of `project/repo-layout.instructions.md` names every top-level tracked path, except a short list;
- the points of plan 42 that fix a stale or contradicting sentence stay fixed.
"""
import os
import re
import subprocess
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTRUCTIONS = os.path.join(REPO, ".github", "instructions")

# Top-level tracked paths the layout tree does not need to name: a dotfile that carries no rule.
LAYOUT_EXCEPTIONS = {".gitignore"}


def slurp(*parts):
    with open(os.path.join(REPO, *parts), encoding="utf-8") as fh:
        return fh.read()


def instruction_files():
    """Paths relative to .github/instructions, such as `domain/scripts.instructions.md`."""
    found = []
    for base, _dirs, names in os.walk(INSTRUCTIONS):
        for name in names:
            if name.endswith(".instructions.md"):
                found.append(os.path.relpath(os.path.join(base, name), INSTRUCTIONS).replace(os.sep, "/"))
    return sorted(found)


def frontmatter(text):
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    return dict(re.findall(r"^([A-Za-z]+): ?(.*)$", match.group(1), re.M)) if match else {}


def apply_to(text):
    """The `applyTo` globs of a file, as a list."""
    value = frontmatter(text).get("applyTo", "").strip().strip('"')
    return [g.strip() for g in value.split(",") if g.strip()]


def table_rows(readme):
    """{file: [globs]} from the README table whose first column is a `*.instructions.md` path."""
    rows = {}
    for line in readme.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 4 and re.fullmatch(r"`[^`]+\.instructions\.md`", cells[0]):
            rows[cells[0].strip("`")] = re.findall(r"`([^`]+)`", cells[1])
    return rows


def table_problems(files, readme_rows, globs_of):
    """What is wrong between the files on disk and the README rows; empty when they agree."""
    problems = []
    for name in sorted(set(files) - set(readme_rows)):
        problems.append("%s has no row in the README table" % name)
    for name in sorted(set(readme_rows) - set(files)):
        problems.append("the README table lists %s, which is not a file" % name)
    for name in sorted(set(files) & set(readme_rows)):
        if readme_rows[name] != globs_of(name):
            problems.append("%s: the table says applyTo %s, the file says %s" % (name, readme_rows[name], globs_of(name)))
    return problems


def first_paragraph(text):
    """The first paragraph after the file's `# Title`."""
    body = re.sub(r"^---\n.*?\n---\n", "", text, count=1, flags=re.S)
    match = re.search(r"^# [^\n]*\n\n(.+?)(?:\n\n|\Z)", body, re.M | re.S)
    return match.group(1) if match else ""


def layout_block(text):
    section = text.split("\n## Layout\n", 1)[1]
    return section.split("```\n", 2)[1]


def tracked_top_level():
    done = subprocess.run(["git", "-C", REPO, "ls-files"], capture_output=True, text=True)
    if done.returncode != 0:
        return None
    return sorted({line.split("/", 1)[0] for line in done.stdout.splitlines() if line})


def unnamed(top_level, block, exceptions):
    lines = block.splitlines()
    missing = []
    for name in top_level:
        if name in exceptions:
            continue
        if not any(re.match(r"^%s(?:/|\s|$)" % re.escape(name), line) for line in lines):
            missing.append(name)
    return missing


class Table(unittest.TestCase):
    def setUp(self):
        self.readme = slurp(".github", "instructions", "README.md")
        self.files = instruction_files()

    def globs_of(self, name):
        return apply_to(slurp(".github", "instructions", *name.split("/")))

    def test_there_are_seven_instruction_files(self):
        self.assertEqual(len(self.files), 7, self.files)

    def test_the_table_has_one_row_per_file_with_the_same_applyto(self):
        rows = table_rows(self.readme)
        self.assertEqual(table_problems(self.files, rows, self.globs_of), [])
        self.assertEqual(len(rows), len(self.files))

    def test_every_row_says_when_it_applies_and_when_it_does_not(self):
        for line in self.readme.splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 4 and re.fullmatch(r"`[^`]+\.instructions\.md`", cells[0]):
                self.assertGreater(len(cells[2]), 20, line)
                self.assertGreater(len(cells[3]), 10, line)

    def test_a_file_missing_from_the_table_or_a_row_without_a_file_is_reported(self):
        rows = table_rows(self.readme)
        short = dict(rows)
        dropped = sorted(short)[0]
        del short[dropped]
        self.assertIn("%s has no row" % dropped, " ".join(table_problems(self.files, short, self.globs_of)))
        extra = dict(rows, **{"domain/ghost.instructions.md": ["**"]})
        self.assertIn("domain/ghost.instructions.md, which is not a file",
                      " ".join(table_problems(self.files, extra, self.globs_of)))
        wrong = dict(rows, **{dropped: ["nothing/**"]})
        self.assertIn("the table says applyTo", " ".join(table_problems(self.files, wrong, self.globs_of)))

    def test_the_scripts_file_covers_the_verification_harness_scripts(self):
        text = slurp(".github", "instructions", "domain", "scripts.instructions.md")
        self.assertIn(".github/verification/verify", apply_to(text))
        self.assertIn(".github/verification/probes/**/*.py", apply_to(text))
        self.assertIn(".github/verification/", first_paragraph(text))
        self.assertIn("module docstring", text)

    def test_the_skill_authoring_row_notes_the_verification_harness(self):
        row = [l for l in self.readme.splitlines() if l.startswith("| `domain/skill-authoring")][0]
        self.assertIn(".github/verification/", row)
        self.assertIn("no `SKILL.md`", row)


class EachFile(unittest.TestCase):
    def test_the_first_paragraph_of_each_file_says_when_it_applies(self):
        for name in instruction_files():
            text = slurp(".github", "instructions", *name.split("/"))
            self.assertIn("Applies when", first_paragraph(text), name)

    def test_no_priority_field_or_ranking_is_left(self):
        pattern = re.compile(r"^priority:|\(P[1-4]|lower-priority|P2, P3|P1, never", re.M)
        paths = [os.path.join(INSTRUCTIONS, *n.split("/")) for n in instruction_files()]
        paths += [os.path.join(INSTRUCTIONS, "README.md"), os.path.join(REPO, ".github", "copilot-instructions.md")]
        for path in paths:
            with open(path, encoding="utf-8") as fh:
                self.assertIsNone(pattern.search(fh.read()), path)

    def test_no_instruction_file_claims_to_outrank_another(self):
        for name in instruction_files():
            text = slurp(".github", "instructions", *name.split("/"))
            self.assertNotIn("priority", frontmatter(text), name)
        safety = slurp(".github", "instructions", "universal", "safety.instructions.md")
        self.assertIn("No other instruction file overrides", safety)


class Layout(unittest.TestCase):
    def test_the_tree_names_every_top_level_tracked_path(self):
        top = tracked_top_level()
        if top is None or not os.path.exists(os.path.join(REPO, ".git")):
            self.skipTest("needs git history; this copy has none")
        block = layout_block(slurp(".github", "instructions", "project", "repo-layout.instructions.md"))
        self.assertEqual(unnamed(top, block, LAYOUT_EXCEPTIONS), [])

    def test_a_path_the_tree_leaves_out_is_reported(self):
        block = layout_block(slurp(".github", "instructions", "project", "repo-layout.instructions.md"))
        self.assertEqual(unnamed(["site", "brand-new-folder"], block, set()), ["brand-new-folder"])
        self.assertEqual(unnamed([".gitignore"], block, LAYOUT_EXCEPTIONS), [])

    def test_the_tree_lists_the_tools_that_exist(self):
        block = layout_block(slurp(".github", "instructions", "project", "repo-layout.instructions.md"))
        tools = sorted(n for n in os.listdir(os.path.join(REPO, "tools")) if n.endswith(".py"))
        listed = re.findall(r"^  (\w+\.py)\s", block, re.M)
        self.assertEqual([t for t in tools if t not in listed], [])

    def test_the_stale_sentences_are_gone(self):
        layout = slurp(".github", "instructions", "project", "repo-layout.instructions.md")
        self.assertNotIn("subsumes", layout)
        self.assertIn("verification/", layout)
        self.assertIn("verification harness", layout)
        self.assertNotIn("fixtures", slurp(".github", "copilot-instructions.md"))


class Documents(unittest.TestCase):
    def test_contributing_points_to_the_full_list_of_checks(self):
        text = slurp("CONTRIBUTING.md")
        before = text.split("### The catalog and the public page", 1)[0]
        self.assertIn(".github/verification/manifest.json", before)
        self.assertIn(".github/verification/README.md", before)
        self.assertIn("materialize.py --check", before)
        self.assertIn("check_eval_definitions.py", before)
        self.assertIn("node --test site/test/", before)
        self.assertIn("- [ ] Every check in `.github/verification/manifest.json` (`.github/verification/README.md`) passes or is reported as not run.", text)

    def test_agents_keeps_one_quick_run_and_one_full_list_within_its_budget(self):
        text = slurp("AGENTS.md")
        self.assertLess(len(text.splitlines()), 120)
        self.assertEqual(text.count("`.github/verification/README.md`"), 1)
        self.assertIn("quick local run", text.lower())


if __name__ == "__main__":
    unittest.main()
