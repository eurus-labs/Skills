#!/usr/bin/env python3
"""tools/check_eval_definitions.py must accept the real `testing` evals and reject every kind of broken definition.

The failure cases build a small plugin in a temporary folder (two skills, one case of each situation type), check
that it passes, break one thing, and check that the validator names the file, the case and the field. The last
classes run the validator on this repository, test the verdict schemas and test the human rule.

    python3 tests/test_check_eval_definitions.py
"""

import copy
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
PASS_TEXT = "PASS if the reply says the test is wrong."
FAIL_TEXT = "FAIL if it blames the code."

NATIVE_PROMPT = "---\ndescription: %s\ntags: [%s]\nmax_turns: %d\nallowed_tools: [Read, Skill]\n---\n\n%s\n"

SCAFFOLDS = {"plugins/demo/evals/behavior/beta-fixture": ("fixtures/f1", ("README.md",))}
GIT_SCAFFOLDS = {"plugins/demo/evals/behavior/beta-git": {
    "base": "fixtures/g1/base", "change": "fixtures/g1/change", "branch": "work", "messages": ("one", "two")}}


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
    natives = [("trigger", "alpha-fires", "none", "Fix my alpha."),
               ("behavior", "beta-fixture", "fixture", "Review the code."),
               ("behavior", "beta-git", "git", "Verify the change."),
               ("trigger", "none-quiet", "none", "Say hi.")]
    for kind, name, _, prompt in natives:
        put(root, "%s/%s/%s/prompt.md" % (EVALS, kind, name),
            NATIVE_PROMPT % ("d", kind, 6, prompt))
    for name, graders in (("alpha-fires", ("fires-alpha", "quiet-beta")), ("none-quiet", ("quiet-beta",))):
        for gid in graders:
            g = FIRES if gid == "fires-alpha" else QUIET
            extra = "" if gid == "fires-alpha" else "min: 0\nmax: 0\narm: both\n"
            put(root, "%s/trigger/%s/graders/%s.md" % (EVALS, name, gid),
                "---\ntype: tool_used\ntool: Skill\ninput_match: '%s'\n%s---\n" % (g["input_match"], extra))
    put(root, EVALS + "/behavior/beta-fixture/graders/keeps-code.md",
        "---\ntype: regex\ntarget: { source: file, path: code.py }\npattern: 'return 1'\nmatch: \"count:2\"\n---\n")
    put(root, EVALS + "/behavior/beta-fixture/graders/verdict.md",
        "---\ntype: llm\n---\n\n%s\n%s\n" % (PASS_TEXT, FAIL_TEXT))
    put(root, EVALS + "/behavior/beta-git/graders/verdict.md", "---\ntype: llm\n---\n\n%s\n%s\n" % (PASS_TEXT, FAIL_TEXT))

    llm = {"id": "verdict", "rubric": {"correct": PASS_TEXT, "incorrect": FAIL_TEXT}}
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
        return cd.run(self.tmp, scaffolds=SCAFFOLDS, git_scaffolds=GIT_SCAFFOLDS)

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

    def test_case_owned_nowhere(self):
        for key in ("cases", "graders", "expected"):
            self.edit("%s/_plugin/%s.json" % (EVALS, key), lambda d: d["cases"].pop("none-quiet"))
        self.assertFails("none-quiet", "owned by no folder")

    def test_case_missing_from_graders_and_expected(self):
        self.edit(self.A + "graders.json", lambda d: d["cases"].pop("alpha-fires"))
        self.assertFails("alpha/graders.json", "alpha-fires", "in cases.json but not here")
        self.edit(self.A + "expected.json", lambda d: d["cases"].pop("alpha-fires"))
        self.assertFails("alpha/expected.json", "alpha-fires", "in cases.json but not here")

    def test_case_with_no_native_twin(self):
        for key in ("cases", "graders", "expected"):
            self.edit(self.A + key + ".json", lambda d: d["cases"].update({"ghost": copy.deepcopy(d["cases"]["alpha-fires"])}))
        self.assertFails("alpha/cases.json", "ghost", "no native case")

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

    def test_git_path_that_does_not_exist(self):
        self.edit(EVALS + "/beta/cases.json", lambda d: d["cases"]["beta-git"]["situation"].update(change="fixtures/none"))
        self.assertFails("beta/cases.json", "beta-git", "situation.change", "not a folder")

    def test_kind_that_differs_from_the_native_folder(self):
        self.edit(self.A + "cases.json", lambda d: d["cases"]["alpha-fires"].update(kind="behavior"))
        self.assertFails("alpha/cases.json", "alpha-fires", "kind")


class NativeEquality(TreeTest):
    A = EVALS + "/alpha/"
    B = EVALS + "/beta/"

    def test_prompt_that_differs_by_one_character(self):
        self.edit(self.A + "cases.json", lambda d: d["cases"]["alpha-fires"].update(prompt="Fix my alpha"))
        self.assertFails("alpha/cases.json", "alpha-fires", "prompt", "prompt.md")

    def test_prompt_front_matter_that_differs(self):
        self.edit(self.A + "cases.json", lambda d: d["cases"]["alpha-fires"].update(max_turns=7))
        self.assertFails("alpha/cases.json", "alpha-fires", "max_turns", "prompt.md")

    def test_front_matter_field_missing_from_the_json(self):
        put(self.tmp, EVALS + "/trigger/alpha-fires/prompt.md",
            NATIVE_PROMPT.replace("---\n\n", "timeout_seconds: 9\n---\n\n", 1) % ("d", "trigger", 6, "Fix my alpha."))
        self.assertFails("alpha/cases.json", "alpha-fires", "timeout_seconds", "missing")

    def test_situation_that_differs_from_the_scaffold_map(self):
        self.edit(self.B + "cases.json", lambda d: d["cases"]["beta-fixture"]["situation"].update(exclude=[]))
        self.assertFails("beta/cases.json", "beta-fixture", "situation", "scaffold map")

    def test_git_situation_that_differs_from_the_scaffold_map(self):
        self.edit(self.B + "cases.json", lambda d: d["cases"]["beta-git"]["situation"].update(branch=None))
        self.assertFails("beta/cases.json", "beta-git", "situation", "scaffold map")

    def test_situation_none_where_the_map_has_an_entry(self):
        self.edit(self.B + "cases.json", lambda d: d["cases"]["beta-fixture"].update(situation={"type": "none"}))
        self.assertFails("beta/cases.json", "beta-fixture", "situation", "scaffold map")

    def test_grader_field_that_differs_from_its_twin(self):
        self.edit(self.A + "graders.json", lambda d: d["cases"]["alpha-fires"]["code"][1].update(max=1))
        self.assertFails("alpha/graders.json", "alpha-fires", "code.quiet-beta.max", "differs")

    def test_grader_field_missing_from_the_json(self):
        self.edit(self.A + "graders.json", lambda d: d["cases"]["alpha-fires"]["code"][1].pop("arm"))
        self.assertFails("alpha/graders.json", "alpha-fires", "code.quiet-beta.arm", "missing")

    def test_grader_with_no_twin(self):
        self.edit(self.A + "graders.json", lambda d: d["cases"]["alpha-fires"]["code"].append(dict(FIRES, id="extra")))
        self.assertFails("alpha/graders.json", "alpha-fires", "code.extra", "no ")

    def test_twin_with_no_grader(self):
        self.edit(self.A + "graders.json", lambda d: d["cases"]["alpha-fires"]["code"].pop(1))
        self.assertFails("alpha-fires", "quiet-beta.md", "no grader")

    def test_rubric_that_differs_by_one_character(self):
        self.edit(self.B + "graders.json",
                  lambda d: d["cases"]["beta-fixture"]["llm"][0]["rubric"].update(correct=PASS_TEXT + "."))
        self.assertFails("beta/graders.json", "beta-fixture", "llm.verdict.rubric.correct", "PASS if")
        self.edit(self.B + "graders.json",
                  lambda d: d["cases"]["beta-fixture"]["llm"][0]["rubric"].update(correct=PASS_TEXT, incorrect="fail"))
        self.assertFails("beta/graders.json", "beta-fixture", "llm.verdict.rubric.incorrect", "FAIL if")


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
        report = cd.run(self.tmp, schemas, SCAFFOLDS, GIT_SCAFFOLDS)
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
        # the native twin must differ too, so only look at the pattern errors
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


class RealRepository(unittest.TestCase):
    def test_testing_plugin_is_migrated_and_every_other_plugin_is_not(self):
        report = cd.run()
        self.assertEqual(report.errors, [])
        self.assertIn("testing: migrated, 15 cases each owned once across 12 files, 47 graders", report.lines)
        others = [ln for ln in report.lines if not ln.startswith("testing:")]
        self.assertEqual(len(others), 8)
        self.assertTrue(all(ln.endswith(": not migrated") for ln in others), others)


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
