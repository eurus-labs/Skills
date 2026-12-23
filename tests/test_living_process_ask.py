#!/usr/bin/env python3
"""The ask format and its script (plugins/living-process/skills/ask-owner).

Each test writes an ask into a temporary folder and runs the script as a session would. Text in other scripts
is written with escapes, because the repository holds English only.

    python3 tests/test_living_process_ask.py
"""

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = os.path.join(REPO, "plugins", "living-process")
SKILL = os.path.join(PLUGIN, "skills", "ask-owner")
SCRIPT = os.path.join(SKILL, "scripts", "ask_page.py")
DASH = "\u2014"

HEADER = {"ask": "A-1", "kind": "merge", "title": "Merge the fix?", "recommended": "1"}
TILES = {"cost_usd": "5.00", "risk": "low", "risk_note": "no gate changes", "scope": "inside"}
ORDER = ("Problem", "Context", "Options", "Why", "Details")


def many(count, word="word"):
    return " ".join([word] * count)


def options(*consequences):
    return "\n".join("%d. Choice %s %s" % (i, DASH, text) for i, text in enumerate(consequences, 1))


BODY = {"Problem": "Orders fail.", "Context": "You approved the card.",
        "Options": options("it ships", "it waits"), "Why": "It is small.", "Details": "- The card."}


def ask(header=None, body=None, order=ORDER):
    """An ask's text. A None value drops the header key or the section."""
    head = dict(HEADER, **(header or {}))
    parts = dict(BODY, **(body or {}))
    lines = ["---"] + ["%s: %s" % item for item in head.items() if item[1] is not None] + ["---", ""]
    for name in order:
        if parts[name] is not None:
            lines += ["## " + name, parts[name], ""]
    return "\n".join(lines)


def read(*path):
    with open(os.path.join(*path), encoding="utf-8") as fh:
        return fh.read()


def run(command, content, encoding=None):
    """(exit code, stdout, stderr lines) of the script on a file holding `content` (text or bytes)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "ask.md")
        with open(path, "wb") as fh:
            fh.write(content.encode("utf-8") if isinstance(content, str) else content)
        return run_path(command, path, encoding)


def run_path(command, path, encoding=None):
    env = dict(os.environ, PYTHONIOENCODING=encoding) if encoding else None
    proc = subprocess.run([sys.executable, "-B", SCRIPT, command, path], capture_output=True, env=env)
    return proc.returncode, proc.stdout.decode("utf-8"), proc.stderr.decode("utf-8").splitlines()


def load_script():
    spec = importlib.util.spec_from_file_location("ask_page", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.object(sys, "dont_write_bytecode", True):
        spec.loader.exec_module(module)
    return module


class LintTests(unittest.TestCase):
    def assert_passes(self, content):
        self.assertEqual(run("lint", content), (0, "", []), content)

    def assert_one_line(self, content, needle):
        code, out, lines = run("lint", content)
        self.assertEqual((code, out, len(lines)), (1, "", 1), (content, lines))
        self.assertIn(needle, lines[0])

    def test_valid_ask_passes(self):
        self.assert_passes(ask())
        self.assert_passes(ask(TILES, {"Details": "### How it works\n" + many(400)}))
        # A header comment as the format's own example writes it, and a "#" that is not one.
        self.assert_passes(ask({"kind": "merge   # plan | card", "title": "Merge PR #12?"}))

    def test_every_kind_and_optional_key_is_accepted(self):
        for kind in ("plan", "card", "scope", "money", "security", "merge", "other"):
            with self.subTest(kind):
                self.assert_passes(ask({"kind": kind}))
                self.assert_passes(ask(dict(TILES, kind=kind)))
        for key in ("cost_usd", "risk", "scope"):
            self.assert_passes(ask({key: TILES[key]}))

    def test_each_broken_rule_fails(self):
        level_1 = {name: many(count) for name, count in (("Problem", 40), ("Context", 40), ("Why", 25))}
        level_1["Options"] = options(many(25), many(25))
        cases = [
            ("Problem: 41 words, at most 40", ask(body={"Problem": many(41)})),
            ("Context: 41 words, at most 40", ask(body={"Context": many(41)})),
            ("option 2 has 26 words", ask(body={"Options": options("yes", many(26))})),
            ("Why: 26 words, at most 25", ask(body={"Why": many(26)})),
            ("level 1: 160 words, at most 150", ask(body=level_1)),
            ("1 options, 2 to 4", ask(body={"Options": options("yes")})),
            ("5 options, 2 to 4", ask(body={"Options": options(*"abcde")})),
            ("option 2 is not", ask(body={"Options": "1. Yes %s ships\n2. No" % DASH})),
            ("run 1, 2, 3", ask(body={"Options": "1. Yes %s a\n3. No %s b" % (DASH, DASH)})),
            ("recommended is not", ask({"recommended": "3"})),
            ("kind must be one of", ask({"kind": "bug"})),
            ("unknown key 'owner'", ask({"owner": "me"})),
            ("'title' is repeated", ask().replace("kind:", "title: Again?\nkind:")),
            ("cost_usd", ask({"cost_usd": "-1"})),
            ("cost_usd", ask({"cost_usd": "nan"})),
            ("cost_usd", ask({"cost_usd": "1e999"})),
            ("cost_usd", ask({"cost_usd": "five"})),
            ("cost_usd", ask({"cost_usd": ""})),
            ("risk must be one of", ask({"risk": "tiny"})),
            ("scope must be one of", ask({"scope": "beside"})),
            ("risk_note needs risk", ask({"risk_note": "no gates"})),
            ("risk_note is empty", ask({"risk": "low", "risk_note": ""})),
            ("Why: section is repeated", ask(order=ORDER[:4] + ("Why", "Details"))),
            ("unknown section", ask().replace("## Details", "## Notes\nx\n\n## Details")),
            ("text before the first section", ask().replace("## Problem", "Hello.\n\n## Problem")),
            ("order must be", ask(order=("Context", "Problem", "Options", "Why", "Details"))),
            ("order must be", ask(order=("Problem", "Context", "Options", "Details", "Why"))),
            ("order must be", ask(order=("Details", "Problem", "Context", "Options", "Why"))),
        ]
        cases += [("header: %s is missing" % key, ask({key: None})) for key in HEADER]
        cases += [("%s: section is missing" % name, ask(body={name: None})) for name in ORDER]
        cases += [("%s: section is empty" % name, ask(body={name: " "})) for name in ORDER]
        for needle, content in cases:
            with self.subTest(needle):
                self.assert_one_line(content, needle)

    def test_each_limit_itself_passes(self):
        self.assert_passes(ask(body={"Problem": many(40)}))
        self.assert_passes(ask(body={"Context": many(40)}))
        self.assert_passes(ask(body={"Why": many(25)}))
        self.assert_passes(ask(body={"Options": options(many(25), "it waits")}))
        self.assert_passes(ask(body={"Options": options(*"abcd")}))
        self.assert_passes(ask({"cost_usd": "0"}))
        # Title 3 + risk note 3 + Problem 40 + Context 40 + Why 25 + two labels and consequences 39 = 150.
        body = {"Problem": many(40), "Context": many(40), "Why": many(25), "Options": options(many(25), many(12))}
        self.assert_passes(ask(TILES, body))
        body["Options"] = options(many(25), many(13))
        self.assert_one_line(ask(TILES, body), "level 1: 151 words")

    def test_every_problem_is_listed_in_one_run(self):
        code, out, lines = run("lint", ask({"kind": "bug"}, {"Problem": many(41), "Why": None}))
        self.assertEqual((code, out, len(lines)), (1, "", 3), lines)

    def test_unreadable_file_is_one_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            results = [run_path("lint", os.path.join(tmp, "missing.md")), run_path("lint", tmp)]
        results += [run("lint", text) for text in ("## Problem\nx\n", "---\nask: A-1\n", "", b"\xff\xfe\x00")]
        for code, out, lines in results:
            self.assertEqual((code, out, len(lines)), (1, "", 1), lines)
            self.assertNotIn("Traceback", lines[0])

    def test_words_are_counted_the_same_in_any_language(self):
        accented = "caf\u00e9 cr\u00e8me br\u00fbl\u00e9e \u00e0 c\u00f4t\u00e9"  # 5 words
        japanese = "\u6ce8\u6587\u304c \u5931\u6557\u3057\u307e\u3059\u3002\u3000\u76f4\u3057\u307e\u3059\u304b"  # 3
        for text, count in ((accented, 5), (japanese, 3)):
            with self.subTest(count=count):
                filler = many(40 - count)
                good = ask(body={"Problem": filler + " " + text})
                self.assert_passes(good)
                self.assert_passes(b"\xef\xbb\xbf" + good.replace("\n", "\r\n").encode("utf-8"))
                self.assert_one_line(ask(body={"Problem": filler + " more " + text}), "Problem: 41 words")


class TextTests(unittest.TestCase):
    def test_largest_ask_fits_fifteen_lines(self):
        content = ask(TILES, {"Problem": "Orders fail\nfor old coupons,\n\nevery day.",
                              "Context": "You approved\nthe card.", "Options": options(*"abcd")})
        code, out, errors = run("text", content)
        self.assertEqual((code, errors), (0, []))
        lines = out.rstrip("\n").split("\n")
        self.assertLessEqual(len(lines), 15, out)
        self.assertIn("**Problem:** Orders fail for old coupons, every day.", lines)
        self.assertIn("**Context:** You approved the card.", lines)

    def test_every_part_is_there_in_order(self):
        code, out, errors = run("text", ask(dict(TILES, recommended="2")))
        self.assertEqual((code, errors), (0, []))
        parts = ["Merge the fix?", "Orders fail.", "You approved the card.", "Cost: $5.00", "Risk: low (no gate changes)",
                 "Scope: inside", "1. Choice %s it ships" % DASH, "2. Choice %s it waits **(recommended)**" % DASH,
                 "It is small."]
        places = [out.index(part) for part in parts]
        self.assertEqual(places, sorted(places), out)
        self.assertEqual(out.count("(recommended)"), 1)
        self.assertNotIn("The card.", out)

    def test_refused_ask_prints_no_message(self):
        content = ask({"kind": "bug"}, {"Problem": many(41)})
        code, out, lines = run("text", content)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(lines, run("lint", content)[2])
        self.assertEqual(len(lines), 2)

    def test_output_is_utf8_on_any_console(self):
        letters = "caf\u00e9 \u6ce8\u6587 \U0001f600"
        code, out, errors = run("text", ask(body={"Problem": letters + " \x1b[2J"}), encoding="cp1252")
        self.assertEqual((code, errors), (0, []))
        self.assertIn(letters, out)
        self.assertNotIn("\x1b", out)


class SkillTextTests(unittest.TestCase):
    def test_reference_and_script_agree(self):
        script = load_script()
        text = read(SKILL, "references", "ask-format.md")
        self.assertIn("`spec/ask.md`", text)
        rows = dict(re.findall(r"^\| `(\w+)` \| (?:yes|no) \| (.*?) \|$", text, re.M))
        self.assertEqual(set(rows), set(script.REQUIRED_KEYS + script.OPTIONAL_KEYS))
        for key in script.REQUIRED_KEYS:
            self.assertIn("| `%s` | yes |" % key, text)
        for key, allowed in script.CHOICES.items():
            self.assertEqual(re.findall(r"`(\w+)`", rows[key]), list(allowed), key)
        self.assertEqual(tuple(re.findall(r"`## (\w+)`", text.split("In this order", 1)[1].split("\n", 1)[0])),
                         script.SECTIONS)
        limits = dict(re.findall(r"^\| ([^|`]+?) \| ([^|]*?(?:words|to \d|None)) \|$", text, re.M))
        expected = {name: "%d words" % limit for name, limit in script.WORD_LIMITS.items()}
        expected.update({"Options": "%d to %d" % (script.MIN_OPTIONS, script.MAX_OPTIONS),
                         "Consequence of an option": "%d words" % script.CONSEQUENCE_LIMIT,
                         "Level 1 as a whole": "%d words" % script.LEVEL_1_LIMIT, "Details": "None"})
        self.assertEqual(limits, expected)

    def test_the_example_in_the_reference_passes_lint(self):
        example = read(SKILL, "references", "ask-format.md").split("```markdown\n", 1)[1].split("\n```", 1)[0]
        self.assertEqual(run("lint", example), (0, "", []))

    def test_skill_is_listed_and_says_how_to_send(self):
        for folder in (".claude-plugin", os.path.join(".github", "plugin")):
            self.assertIn("./skills/ask-owner/", json.loads(read(PLUGIN, folder, "plugin.json"))["skills"])
        plugins = json.loads(read(REPO, "catalog.json"))["plugins"]
        entry = next(p for p in plugins if p["name"] == "living-process")
        self.assertIn("ask-owner", [skill["name"] for skill in entry["skills"]])
        text = " ".join(read(SKILL, "SKILL.md").split())
        for needle in ("ask_page.py lint", "ask_page.py text", "Run `lint` before sending",
                       "instead of free prose"):
            self.assertIn(needle, text)

    def test_verification_area_owns_and_runs_these_tests(self):
        name = "tests/test_living_process_ask.py"
        verification = os.path.join(REPO, ".github", "verification")
        areas = json.loads(read(verification, "manifest.json"))["areas"]
        area = next(a for a in areas if a["name"] == "plugin-living-process")
        self.assertIn(name, area["owns"])
        self.assertIn("ask-owner", area["summary"])
        index = read(verification, "features", "README.md")
        line = next(ln for ln in index.split("\n") if ln.startswith("- [plugin-living-process]"))
        self.assertIn("`%s`" % name, line)
        self.assertIn("ask-owner", line)
        page = read(verification, "features", "plugin-living-process.md")
        self.assertIn(name, page)
        self.assertIn("`ask-owner`", page.split("## Sub-features", 1)[0])
        probe = read(verification, "probes", "registry.py")
        probe = probe.split("def probe_plugin_living_process", 1)[1].split("\ndef ", 1)[0]
        self.assertIn('"%s"' % name, probe)

    def test_new_files_are_english_only(self):
        for path in (SCRIPT, os.path.join(SKILL, "SKILL.md"), os.path.join(SKILL, "references", "ask-format.md"),
                     os.path.abspath(__file__)):
            other = {c for c in read(path) if ord(c) > 127} - {DASH}
            self.assertEqual(other, set(), path)


if __name__ == "__main__":
    unittest.main()
