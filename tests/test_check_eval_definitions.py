#!/usr/bin/env python3
"""tools/check_eval_definitions.py must accept the real `testing` evals and reject every kind of broken definition.

The failure cases build a small plugin in a temporary folder (two skills, one case of each situation type), check
that it passes, break one thing, and check that the validator names the file, the case and the field. The last
classes run the validator on this repository, test the verdict schemas and test the human rule.

    python3 tests/test_check_eval_definitions.py
"""

import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import check_eval_definitions as cd  # noqa: E402

PLUGIN = "demo"
EVALS = "plugins/demo/evals"
FIRES = {"id": "fires-alpha", "type": "tool_used", "tool": "Skill",
         "input_match": '"skill"\\s*:\\s*"(?:[\\w-]+:)?alpha"'}
QUIET = {"id": "quiet-beta", "type": "tool_used", "tool": "Skill",
         "input_match": '"skill"\\s*:\\s*"(?:[\\w-]+:)?beta"', "min": 0, "max": 0, "arm": "both"}
REGEX = {"id": "keeps-code", "type": "regex", "target": {"source": "file", "path": "code.py"},
         "pattern": "return 1", "match": "count:2"}
PASS_TEXT = "the reply says the test is wrong."
FAIL_TEXT = "it blames the code."


def put(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def dump(root, rel, doc):
    put(root, rel, json.dumps(doc, indent=2) + "\n")


def case(kind, prompt, situation, description="d", max_turns=6):
    return {"kind": kind, "description": description, "tags": [kind], "max_turns": max_turns,
            "allowed_tools": ["Read", "Skill"], "prompt": prompt, "situation": situation}


def build(root):
    """A valid migrated plugin `demo`: skills alpha and beta, and `_plugin` for the case no skill owns."""
    for skill in ("alpha", "beta"):
        put(root, "plugins/demo/skills/%s/SKILL.md" % skill, "---\nname: %s\n---\n" % skill)
    for rel in ("fixtures/f1/code.py", "fixtures/g1/base/a.txt", "fixtures/g1/change/b.txt"):
        put(root, rel, "x\n")

    llm = {"id": "verdict", "rubric": {"pass_all": [PASS_TEXT], "fail_any": [FAIL_TEXT]}}
    fixture = {"type": "fixture", "path": "fixtures/f1", "exclude": ["README.md"]}
    git = {"type": "git", "base": "fixtures/g1/base", "change": "fixtures/g1/change", "branch": "work",
           "messages": ["one", "two"]}
    none = {"type": "none"}
    owned = {
        "alpha": {"alpha-fires": (case("trigger", "Fix my alpha.", none),
                                  {"code": [FIRES, QUIET], "llm": [], "human": []}, ["demo/beta"])},
        "beta": {"beta-fixture": (case("behavior", "Review the code.", fixture),
                                  {"code": [REGEX], "llm": [llm], "human": []}, []),
                 "beta-git": (case("behavior", "Verify the change.", git),
                              {"code": [], "llm": [llm], "human": []}, [])},
        "_plugin": {"none-quiet": (case("trigger", "Say hi.", none),
                                   {"code": [QUIET], "llm": [], "human": []}, ["demo/alpha", "demo/beta"])},
    }
    for owner, cases in owned.items():
        skill_id = "demo/" + owner
        for key, index in (("cases", 0), ("graders", 1), ("expected", 2)):
            body = {}
            for name, parts in cases.items():
                if key == "expected":
                    body[name] = {"risk": "standard", "related_skill_ids": parts[2], "expected": "Does the thing."}
                else:
                    body[name] = parts[index]
            dump(root, "%s/%s/%s.json" % (EVALS, owner, key), {"schema_version": 1, "skill_id": skill_id, "cases": body})


def load(root, rel):
    with open(os.path.join(root, rel), encoding="utf-8") as fh:
        return json.load(fh)


class TreeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        build(self.tmp)

    def run_check(self):
        return cd.run(self.tmp)

    def edit(self, rel, fn):
        doc = load(self.tmp, rel)
        fn(doc)
        dump(self.tmp, rel, doc)

    def assertFails(self, *needles):
        """The check fails with one message holding every needle: file, case and field."""
        report = self.run_check()
        self.assertTrue(report.errors, "expected a failure")
        for message in report.errors:
            if all(n in message for n in needles):
                return
        self.fail("no error holds %r; got:\n%s" % (needles, "\n".join(report.errors)))

    def test_valid_tree_passes(self):
        report = self.run_check()
        self.assertEqual(report.errors, [])
        self.assertIn("demo: migrated, 4 cases each owned once across 9 files, 6 graders", report.lines)


class SchemaFailures(TreeTest):
    A = EVALS + "/alpha/"
    B = EVALS + "/beta/"

    def test_missing_required_key(self):
        self.edit(self.A + "cases.json", lambda d: d["cases"]["alpha-fires"].pop("max_turns"))
        self.assertFails("alpha/cases.json", "alpha-fires", "max_turns", "missing")

    def test_unknown_key(self):
        self.edit(self.A + "cases.json", lambda d: d["cases"]["alpha-fires"].update(extra=1))
        self.assertFails("alpha/cases.json", "alpha-fires", "extra", "not a known field")

    def test_requires_is_accepted_and_wrong_shapes_are_reported(self):
        def bash_case(doc):
            c = doc["cases"]["alpha-fires"]
            c["allowed_tools"] = ["Read", "Skill", "Bash"]
            return c

        def with_requires(value):
            self.edit(self.A + "cases.json", lambda d: bash_case(d).update(requires=value))

        with_requires({"commands": ["make"], "python_modules": ["pptx", "os.path"]})
        self.assertEqual(self.run_check().errors, [])
        with_requires({"commands": ["make", ""]})
        self.assertFails("alpha/cases.json", "alpha-fires", "requires.commands[1]", "must not be empty")
        with_requires({"python_modules": ["1bad"]})
        self.assertFails("alpha/cases.json", "alpha-fires", "requires.python_modules[0]", "does not match")
        with_requires({"python_modules": ["bad-name"]})
        self.assertFails("alpha/cases.json", "alpha-fires", "requires.python_modules[0]", "does not match")
        with_requires({"commands": []})
        self.assertFails("alpha/cases.json", "alpha-fires", "requires.commands", "must not be empty")
        with_requires({"packages": ["x"]})
        self.assertFails("alpha/cases.json", "alpha-fires", "requires.packages", "not a known field")
        with_requires({"commands": ["make", "make"]})
        self.assertFails("alpha/cases.json", "alpha-fires", "requires.commands", "twice")

    def test_requires_on_a_case_without_bash_is_refused(self):
        self.edit(self.A + "cases.json", lambda d: d["cases"]["alpha-fires"].update(requires={"commands": ["make"]}))
        self.assertFails("alpha/cases.json", "alpha-fires", "requires", "allows Bash")

    def test_unknown_code_grader_type(self):
        self.edit(self.A + "graders.json", lambda d: d["cases"]["alpha-fires"]["code"][0].update(type="magic"))
        self.assertFails("alpha/graders.json", "alpha-fires", "code[0].type", "magic")

    def test_code_grader_with_another_types_field(self):
        self.edit(self.A + "graders.json", lambda d: d["cases"]["alpha-fires"]["code"][0].update(pattern="x"))
        self.assertFails("alpha/graders.json", "alpha-fires", "code[0].pattern", "not a known field")

    def test_duplicate_grader_id(self):
        self.edit(self.A + "graders.json", lambda d: d["cases"]["alpha-fires"]["code"][1].update(id="fires-alpha"))
        self.assertFails("alpha/graders.json", "alpha-fires", "code[1].id", "duplicates")

    def test_regex_that_does_not_compile(self):
        self.edit(self.B + "graders.json", lambda d: d["cases"]["beta-fixture"]["code"][0].update(pattern="("))
        self.assertFails("beta/graders.json", "beta-fixture", "code[0].pattern", "regular expression")

    def test_input_match_that_does_not_compile(self):
        self.edit(self.A + "graders.json", lambda d: d["cases"]["alpha-fires"]["code"][0].update(input_match="["))
        self.assertFails("alpha/graders.json", "alpha-fires", "code[0].input_match", "regular expression")

    def test_non_positive_weight(self):
        self.edit(self.A + "graders.json", lambda d: d["cases"]["alpha-fires"]["code"][0].update(weight=0))
        self.assertFails("alpha/graders.json", "alpha-fires", "code[0].weight", "positive")

    def test_bad_json(self):
        put(self.tmp, self.A + "expected.json", "{")
        self.assertFails("alpha/expected.json", "not valid JSON")

    def test_repeated_key_is_refused_in_each_of_the_three_files(self):
        for name in ("cases", "expected", "graders"):
            with self.subTest(file=name):
                rel = self.A + name + ".json"
                with open(os.path.join(self.tmp, rel), encoding="utf-8") as fh:
                    text = fh.read()
                key = next(iter(load(self.tmp, rel)["cases"]))
                # Repeat the first case's key, so a plain json.load would silently keep only the last one.
                put(self.tmp, rel, text.replace('"cases": {', '"cases": {"%s": {}, ' % key, 1))
                self.assertFails("alpha/%s.json" % name, "repeated key", repr(key))
                put(self.tmp, rel, text)

    def test_missing_file_of_three(self):
        os.remove(os.path.join(self.tmp, self.A + "graders.json"))
        self.assertFails("alpha/graders.json", "is missing")


class OwnershipFailures(TreeTest):
    A = EVALS + "/alpha/"

    def test_case_owned_twice(self):
        for key in ("cases", "graders", "expected"):
            src = load(self.tmp, "%s/_plugin/%s.json" % (EVALS, key))["cases"]["none-quiet"]
            self.edit(self.A + key + ".json", lambda d, s=src: d["cases"].update({"none-quiet": s}))
        self.assertFails("none-quiet", "more than one folder")

    def test_case_missing_from_graders_and_expected(self):
        self.edit(self.A + "graders.json", lambda d: d["cases"].pop("alpha-fires"))
        self.assertFails("alpha/graders.json", "alpha-fires", "in cases.json but not here")
        self.edit(self.A + "expected.json", lambda d: d["cases"].pop("alpha-fires"))
        self.assertFails("alpha/expected.json", "alpha-fires", "in cases.json but not here")

    def test_skill_folder_with_a_reserved_name(self):
        put(self.tmp, "plugins/demo/skills/trigger/SKILL.md", "---\nname: trigger\n---\n")
        self.assertFails("plugins/demo/skills/trigger", "reserved")

    def test_reserved_name_as_an_eval_folder(self):
        dump(self.tmp, EVALS + "/results/cases.json", {})
        self.assertFails("evals/results/cases.json", "reserved")

    def test_eval_folder_of_no_skill(self):
        shutil.copytree(os.path.join(self.tmp, self.A), os.path.join(self.tmp, EVALS, "gamma"))
        self.assertFails("evals/gamma", "neither a skill")

    def test_related_skill_that_does_not_exist(self):
        self.edit(self.A + "expected.json", lambda d: d["cases"]["alpha-fires"]["related_skill_ids"].append("demo/nope"))
        self.assertFails("alpha/expected.json", "alpha-fires", "related_skill_ids[1]", "not a skill")

    def test_related_skill_that_is_the_owner(self):
        self.edit(self.A + "expected.json", lambda d: d["cases"]["alpha-fires"]["related_skill_ids"].append("demo/alpha"))
        self.assertFails("alpha/expected.json", "alpha-fires", "related_skill_ids[1]", "owner")

    def test_skill_id_that_does_not_match_its_file(self):
        self.edit(self.A + "cases.json", lambda d: d.update(skill_id="demo/beta"))
        self.assertFails("alpha/cases.json", "skill_id", "demo/beta")

    def test_fixture_path_that_does_not_exist(self):
        self.edit(EVALS + "/beta/cases.json", lambda d: d["cases"]["beta-fixture"]["situation"].update(path="fixtures/none"))
        self.assertFails("beta/cases.json", "beta-fixture", "situation.path", "not a folder")

    def test_situation_paths_that_leave_the_repository_are_refused(self):
        self.edit(EVALS + "/beta/cases.json",
                  lambda d: d["cases"]["beta-fixture"]["situation"].update(path="fixtures/../.."))
        self.assertFails("beta/cases.json", "beta-fixture", "situation.path", "outside the repository")
        self.edit(EVALS + "/beta/cases.json",
                  lambda d: d["cases"]["beta-fixture"]["situation"].update(path=os.path.dirname(self.tmp)))
        self.assertFails("beta/cases.json", "beta-fixture", "situation.path", "outside the repository")
        self.edit(EVALS + "/beta/cases.json", lambda d: d["cases"]["beta-git"]["situation"].update(base="../"))
        self.assertFails("beta/cases.json", "beta-git", "situation.base", "outside the repository")
        self.edit(EVALS + "/beta/cases.json", lambda d: d["cases"]["beta-git"]["situation"].update(change="fixtures/g1/../../.."))
        self.assertFails("beta/cases.json", "beta-git", "situation.change", "outside the repository")

    def test_git_path_that_does_not_exist(self):
        self.edit(EVALS + "/beta/cases.json", lambda d: d["cases"]["beta-git"]["situation"].update(change="fixtures/none"))
        self.assertFails("beta/cases.json", "beta-git", "situation.change", "not a folder")


class RubricShape(TreeTest):
    """An llm or human rubric is `{context?, pass_all, fail_any}` (plan 34, step B)."""
    B = EVALS + "/beta/graders.json"

    def rubric(self, fn, kind="llm"):
        self.edit(self.B, lambda d: fn(d["cases"]["beta-fixture"][kind][0]["rubric"]))

    def test_the_valid_shapes_pass(self):
        self.rubric(lambda r: r.update(context="What the judge sees."))
        self.assertEqual(self.run_check().errors, [])
        self.rubric(lambda r: r.update(fail_any=[]))
        self.assertEqual(self.run_check().errors, [], "an empty fail_any is allowed")
        self.rubric(lambda r: r.pop("context", None))
        self.assertEqual(self.run_check().errors, [], "context may be left out")

    def test_an_empty_pass_all_is_refused(self):
        self.rubric(lambda r: r.update(pass_all=[]))
        self.assertFails("beta/graders.json", "beta-fixture", "llm[0].rubric.pass_all", "must not be empty")

    def test_a_missing_list_is_refused(self):
        self.rubric(lambda r: r.pop("fail_any"))
        self.assertFails("llm[0].rubric.fail_any", "missing")
        self.rubric(lambda r: r.update(fail_any=[]))
        self.rubric(lambda r: r.pop("pass_all"))
        self.assertFails("llm[0].rubric.pass_all", "missing")

    def test_an_unknown_key_and_the_old_two_text_shape_are_refused(self):
        self.rubric(lambda r: r.update(extra="x"))
        self.assertFails("llm[0].rubric.extra", "not a known field")
        self.rubric(lambda r: (r.pop("extra"), r.update(correct="PASS if x.")))
        self.assertFails("llm[0].rubric.correct", "not a known field")

    def test_an_item_that_starts_with_a_label_or_a_bullet_is_refused(self):
        for bad in ("PASS if it works.", "FAIL if it breaks.", "- it works."):
            with self.subTest(bad):
                self.rubric(lambda r: r.update(pass_all=[PASS_TEXT, bad]))
                self.assertFails("llm[0].rubric.pass_all[1]", "does not match")
                self.rubric(lambda r: r.update(pass_all=[PASS_TEXT], fail_any=[bad]))
                self.assertFails("llm[0].rubric.fail_any[0]", "does not match")

    def test_an_empty_or_blank_item_and_an_empty_context_are_refused(self):
        self.rubric(lambda r: r.update(pass_all=[""]))
        self.assertFails("llm[0].rubric.pass_all[0]", "must not be empty")
        self.rubric(lambda r: r.update(pass_all=["  "]))
        self.assertFails("llm[0].rubric.pass_all[0]", "does not match")
        self.rubric(lambda r: r.update(pass_all=[PASS_TEXT], context=""))
        self.assertFails("llm[0].rubric.context", "must not be empty")

    def test_a_word_that_only_starts_like_a_label_is_fine(self):
        self.rubric(lambda r: r.update(pass_all=["PASSING tests are reported.", "-1 is never returned."]))
        self.assertEqual(self.run_check().errors, [])

    def test_a_human_rubric_has_the_same_shape(self):
        def add_human(d):
            d["cases"]["beta-fixture"]["human"] = [{"id": "polite", "question": "Is it polite?",
                                                    "rubric": {"pass_all": ["polite."], "fail_any": []}}]
        self.edit(self.B, add_human)
        self.assertEqual(self.run_check().errors, [])
        self.rubric(lambda r: r.update(pass_all=["FAIL if rude."]), kind="human")
        self.assertFails("human[0].rubric.pass_all[0]", "does not match")
        self.rubric(lambda r: r.update(pass_all=[]), kind="human")
        self.assertFails("human[0].rubric.pass_all", "must not be empty")

    def test_min_items_is_a_supported_schema_keyword(self):
        self.assertIn("minItems", cd.SUPPORTED)
        self.assertEqual(cd.check_schema_keywords({"type": "array", "minItems": 1}), [])


class NativeFolders(TreeTest):
    """No plugin has native case folders: one is an error naming it, in a migrated plugin or not."""

    def test_a_native_case_folder_in_an_unmigrated_plugin_is_refused_and_named(self):
        put(self.tmp, "plugins/other/skills/gamma/SKILL.md", "---\nname: gamma\n---\n")
        put(self.tmp, "plugins/other/evals/trigger/gamma-fires/prompt.md", "---\ndescription: d\n---\n\nx\n")
        self.assertFails("plugins/other/evals/trigger/gamma-fires", "native case folder")
        run = subprocess.run([sys.executable, os.path.join(REPO, "tools", "check_eval_definitions.py"),
                              "--repo", self.tmp], capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertIn("plugins/other/evals/trigger/gamma-fires", run.stderr)

    def test_a_prompt_md_case_folder_is_refused_and_named(self):
        put(self.tmp, EVALS + "/trigger/alpha-fires/prompt.md", "---\ndescription: d\n---\n\nFix my alpha.\n")
        self.assertFails("plugins/demo/evals/trigger/alpha-fires", "native case folder")
        put(self.tmp, EVALS + "/behavior/beta-git/prompt.md", "---\ndescription: d\n---\n\nx\n")
        self.assertFails("plugins/demo/evals/behavior/beta-git", "native case folder")

    def test_the_command_exits_1_and_names_the_folder(self):
        put(self.tmp, EVALS + "/trigger/alpha-fires/prompt.md", "x\n")
        run = subprocess.run([sys.executable, os.path.join(REPO, "tools", "check_eval_definitions.py"),
                              "--repo", self.tmp], capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertIn("plugins/demo/evals/trigger/alpha-fires", run.stderr)

    def test_an_empty_evals_trigger_folder_is_fine(self):
        os.makedirs(os.path.join(self.tmp, EVALS, "trigger"))
        self.assertEqual(self.run_check().errors, [])


class LoadPluginEvals(TreeTest):
    def test_every_case_with_its_owner_files_and_grader_list(self):
        found = cd.load_plugin_evals(os.path.join(self.tmp, "plugins", "demo"))
        self.assertEqual([e["name"] for e in found], ["alpha-fires", "beta-fixture", "beta-git", "none-quiet"])
        by = {e["name"]: e for e in found}
        self.assertEqual(by["alpha-fires"]["owner"], "demo/alpha")
        self.assertEqual(by["none-quiet"]["owner"], "demo/_plugin")
        self.assertEqual(by["beta-fixture"]["cases"]["situation"]["type"], "fixture")
        self.assertEqual(by["alpha-fires"]["expected"]["related_skill_ids"], ["demo/beta"])
        self.assertEqual([(g["kind"], g["id"]) for g in by["beta-fixture"]["grader_list"]],
                         [("code", "keeps-code"), ("llm", "verdict")])
        self.assertEqual(by["beta-fixture"]["graders"]["llm"][0]["id"], "verdict", "the file's entry is untouched")
        self.assertNotIn("kind", by["beta-fixture"]["graders"]["code"][0])

    def test_a_case_missing_from_a_sibling_file_is_an_error(self):
        self.edit(EVALS + "/alpha/graders.json", lambda d: d["cases"].pop("alpha-fires"))
        with self.assertRaises(ValueError):
            cd.load_plugin_evals(os.path.join(self.tmp, "plugins", "demo"))

    def test_the_real_testing_plugin_loads_every_case_and_grader_on_disk(self):
        found = cd.load_plugin_evals(os.path.join(REPO, "plugins", "testing"))
        cases, graders, _ = counts_on_disk("testing")
        self.assertEqual(len(found), cases)
        self.assertEqual(sum(len(e["grader_list"]) for e in found), graders)

    def test_only_limits_the_check_to_one_plugin(self):
        dump(self.tmp, "plugins/other/evals/x/cases.json", {})
        os.makedirs(os.path.join(self.tmp, "plugins/other/skills"), exist_ok=True)
        self.assertTrue(self.run_check().errors, "the other plugin's broken file is an error")
        report = cd.run(self.tmp, only="demo")
        self.assertEqual(report.errors, [])
        self.assertEqual([ln for ln in report.lines if ln.startswith("demo:")][0][:13], "demo: migrate")


class SchemaSubset(TreeTest):
    def test_keyword_outside_the_subset(self):
        schemas = os.path.join(self.tmp, "schemas")
        shutil.copytree(cd.SCHEMA_DIR, schemas)
        path = os.path.join(schemas, "cases.schema.json")
        with open(path, encoding="utf-8") as fh:
            schema = json.load(fh)
        schema["$defs"]["case"]["properties"]["max_turns"]["minimum"] = 1
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(schema, fh)
        report = cd.run(self.tmp, schemas)
        self.assertTrue(any("cases.schema.json" in e and "'minimum'" in e for e in report.errors), report.errors)

    def test_every_shipped_schema_stays_in_the_subset(self):
        for name in os.listdir(cd.SCHEMA_DIR):
            with open(os.path.join(cd.SCHEMA_DIR, name), encoding="utf-8") as fh:
                self.assertEqual(cd.check_schema_keywords(json.load(fh)), [], name)

    def test_exit_status_and_message_of_the_command(self):
        self.edit(EVALS + "/alpha/cases.json", lambda d: d["cases"]["alpha-fires"].pop("prompt"))
        run = subprocess.run([sys.executable, os.path.join(REPO, "tools", "check_eval_definitions.py"),
                              "--repo", self.tmp], capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertIn("alpha/cases.json", run.stderr)
        self.assertIn("alpha-fires", run.stderr)
        self.assertIn("prompt", run.stderr)


class JavaScriptRegExp(TreeTest):
    """`claude plugin eval` runs patterns as JavaScript RegExp, which accepts less than Python."""
    A = EVALS + "/alpha/"
    REJECTED = [
        ("(?P<n>a)(?P=n)", "(?P<"), ("(?P<n>a)(?P=n)", "(?P="), ("(?i)abc", "(?i)"), ("(?ai:a)", "inline flag"),
        ("(?i:a)b", "(?i:"), ("(?s)a", "(?s)"), ("(?-i:a)", "(?-i:"), ("a(?#note)b", "comment"), ("\\Aabc", "\\A"),
        ("abc\\Z", "\\Z"), ("(?>a+)b", "atomic"), ("a*+b", "*+"), ("a++b", "++"),
        ("a?+b", "?+"), ("a{1,2}+b", "}+"),
    ]
    ACCEPTED = ["a\\\\Zb", "\\\\A", "[\\w-]+:(?:x)?", "(?<=a)b(?!c)(?=d)(?<n>e)\\k<n>", "a\\++b", "a[+*]+", "a+?", "[(?i)]",
                "\\\\\\\\Z"]

    def pattern_errors(self, pattern):
        self.edit(self.A + "graders.json", lambda d: d["cases"]["alpha-fires"]["code"][0].update(input_match=pattern))
        return [e for e in self.run_check().errors if "input_match" in e and "JavaScript" in e]

    def test_each_construct_is_rejected_with_file_case_field_and_construct(self):
        for pattern, construct in self.REJECTED:
            errors = self.pattern_errors(pattern)
            self.assertTrue(errors, pattern)
            self.assertTrue(any("alpha/graders.json" in e and "alpha-fires" in e and "code[0].input_match" in e
                                and construct in e for e in errors), (pattern, errors))

    def test_backslash_z_is_named_by_the_scanner(self):
        # Python before 3.14 rejects \\z at compile time, so the scanner is checked directly.
        self.assertEqual(cd.js_incompatible("abc\\z"), ["\\z"])

    def test_regex_pattern_field_is_checked_too(self):
        self.edit(EVALS + "/beta/graders.json", lambda d: d["cases"]["beta-fixture"]["code"][0].update(pattern="(?i)x"))
        self.assertFails("beta/graders.json", "beta-fixture", "code[0].pattern", "JavaScript")

    def test_valid_javascript_patterns_and_escaped_backslash_pass(self):
        for pattern in self.ACCEPTED:
            self.assertEqual(self.pattern_errors(pattern), [], pattern)
            self.assertEqual(cd.js_incompatible(pattern), [], pattern)

    def test_escaped_backslash_then_Z_is_not_backslash_Z(self):
        self.assertEqual(cd.js_incompatible("a\\\\Zb"), [])
        self.assertEqual(cd.js_incompatible("\\\\\\Z"), ["\\Z"])

    def test_the_testing_graders_pass(self):
        for folder in ("debug-failing-test", "review-tests", "write-tests", "_plugin"):
            doc = load(REPO, "plugins/testing/evals/%s/graders.json" % folder)
            for graders in doc["cases"].values():
                for g in graders["code"]:
                    for key in ("pattern", "input_match"):
                        if key in g:
                            self.assertEqual(cd.js_incompatible(g[key]), [], g["id"])


def counts_on_disk(plugin):
    """(cases, graders, files) of one real plugin, read with json and glob and not through the checker."""
    cases = graders = files = 0
    for folder in glob.glob(os.path.join(REPO, "plugins", plugin, "evals", "*", "cases.json")):
        base = os.path.dirname(folder)
        files += len(glob.glob(os.path.join(base, "*.json")))
        with open(folder, encoding="utf-8") as fh:
            cases += len(json.load(fh)["cases"])
        with open(os.path.join(base, "graders.json"), encoding="utf-8") as fh:
            for per_case in json.load(fh)["cases"].values():
                graders += sum(len(per_case.get(kind) or []) for kind in ("code", "llm", "human"))
    return cases, graders, files


def plugins_with_evals():
    found = {p.split(os.sep)[-4] for p in glob.glob(os.path.join(REPO, "plugins", "*", "evals", "*", "cases.json"))}
    return sorted(found - {"_template"})


class RealRepository(unittest.TestCase):
    def test_every_plugin_is_migrated_and_the_counts_match_the_files(self):
        report = cd.run()
        self.assertEqual(report.errors, [])
        plugins = plugins_with_evals()
        self.assertEqual(len(report.lines), len(plugins))
        self.assertTrue(all(": migrated, " in ln for ln in report.lines), report.lines)
        for plugin in plugins:
            cases, graders, files = counts_on_disk(plugin)
            self.assertIn("%s: migrated, %d cases each owned once across %d files, %d graders"
                          % (plugin, cases, files, graders), report.lines)
        cases = sum(int(ln.split(", ")[1].split()[0]) for ln in report.lines)
        graders = sum(int(ln.rsplit(", ", 1)[1].split()[0]) for ln in report.lines)
        totals = [counts_on_disk(p) for p in plugins]
        self.assertEqual((cases, graders), (sum(t[0] for t in totals), sum(t[1] for t in totals)))


    def test_owners_follow_the_rules(self):
        """A `none-*` case sits in `_plugin`, and a case whose only Skill grader is a quiet one sits with that skill."""
        none_cases, quiet_cases = 0, 0
        plugins = os.path.join(REPO, "plugins")
        for plugin in sorted(os.listdir(plugins)):
            if plugin.startswith("_") or plugin == "testing":
                continue
            for entry in cd.load_plugin_evals(os.path.join(plugins, plugin)):
                skills = [g for g in entry["graders"]["code"] if g["type"] == "tool_used" and g["tool"] == "Skill"]
                firing = [g for g in skills if g.get("max") != 0]
                if entry["name"].startswith("none-") and not firing:
                    none_cases += 1
                    self.assertEqual(entry["folder"], "_plugin", entry["name"])
                elif not firing and skills:
                    quiet_cases += 1
                    self.assertTrue(entry["name"].startswith(entry["folder"]), entry["name"])
                    self.assertEqual(entry["expected"]["related_skill_ids"], [], entry["name"])
        self.assertEqual((none_cases, quiet_cases), (15, 49))


class Verdicts(unittest.TestCase):
    def test_valid_examples(self):
        self.assertEqual(cd.check_verdict("code", {"verdict": "correct", "evidence": "pricing.py matches"}), [])
        self.assertEqual(cd.check_verdict("code", {"verdict": "incorrect", "evidence": ""}), [])
        for verdict in ("correct", "incorrect", "unknown"):
            self.assertEqual(cd.check_verdict("llm", {"verdict": verdict, "explanation": "Because."}), [])
        self.assertEqual(cd.check_verdict("human", {"verdict": "unknown", "explanation": "Unclear.",
                                                    "reviewer": "pat"}), [])

    def test_missing_or_empty_explanation(self):
        for kind in ("llm", "human"):
            extra = {"reviewer": "pat"} if kind == "human" else {}
            self.assertTrue(cd.check_verdict(kind, dict(verdict="correct", **extra)))
            self.assertTrue(cd.check_verdict(kind, dict(verdict="correct", explanation="", **extra)))
            self.assertTrue(cd.check_verdict(kind, dict(verdict="correct", explanation="  ", **extra)))

    def test_verdict_outside_its_enum(self):
        self.assertTrue(cd.check_verdict("code", {"verdict": "unknown", "evidence": "x"}))
        self.assertTrue(cd.check_verdict("code", {"verdict": "maybe", "evidence": "x"}))
        self.assertTrue(cd.check_verdict("llm", {"verdict": "maybe", "explanation": "x"}))
        self.assertTrue(cd.check_verdict("human", {"verdict": "maybe", "explanation": "x", "reviewer": "pat"}))

    def test_human_verdict_needs_a_reviewer(self):
        self.assertTrue(cd.check_verdict("human", {"verdict": "correct", "explanation": "x"}))
        self.assertTrue(cd.check_verdict("human", {"verdict": "correct", "explanation": "x", "reviewer": ""}))

    def test_extra_key_and_missing_verdict(self):
        self.assertTrue(cd.check_verdict("code", {"verdict": "correct", "evidence": "x", "extra": 1}))
        self.assertTrue(cd.check_verdict("llm", {"verdict": "correct", "explanation": "x", "extra": 1}))
        self.assertTrue(cd.check_verdict("human", {"verdict": "correct", "explanation": "x", "reviewer": "p", "extra": 1}))
        self.assertTrue(cd.check_verdict("llm", {"explanation": "x"}))
        self.assertTrue(cd.check_verdict("code", {"verdict": "correct"}))


class NeedsHuman(unittest.TestCase):
    GRADERS = {"code": [{"id": "c1"}],
               "llm": [{"id": "l1"}, {"id": "l2"}],
               "human": [{"id": "h1"}, {"id": "h2"}]}

    def ids(self, expected, verdicts):
        return [g["id"] for g in cd.needs_human(expected, self.GRADERS, verdicts)]

    def test_standard_case_with_sure_verdicts_needs_no_one(self):
        self.assertEqual(self.ids({"risk": "standard"}, {"l1": "correct", "l2": {"verdict": "incorrect"}}), [])

    def test_unknown_llm_verdict_sends_it_and_the_human_graders(self):
        self.assertEqual(self.ids({"risk": "standard"}, {"l1": "correct", "l2": {"verdict": "unknown", "explanation": "x"}}),
                         ["l2", "h1", "h2"])
        self.assertEqual(self.ids({"risk": "standard"}, {"l1": "unknown", "l2": "unknown"}), ["l1", "l2", "h1", "h2"])

    def test_top_risk_sends_every_llm_and_human_grader(self):
        self.assertEqual(self.ids({"risk": "top"}, {"l1": "correct", "l2": "correct"}), ["l1", "l2", "h1", "h2"])
        self.assertEqual(self.ids({"risk": "top"}, {}), ["l1", "l2", "h1", "h2"])

    def test_a_grader_that_returned_nothing_is_not_unknown(self):
        self.assertEqual(self.ids({"risk": "standard"}, {"l1": "correct"}), [])

    def test_not_a_verdict_is_rejected(self):
        with self.assertRaises(ValueError):
            self.ids({"risk": "standard"}, {"l1": "maybe"})


if __name__ == "__main__":
    unittest.main()
