#!/usr/bin/env python3
"""tools/run_eval.py runs a migrated plugin's cases and grades them the same way on both hosts.

No test calls a model or spends anything: `claude` and `copilot` are small fake executables placed first on PATH
(tests/data/run_eval/fake_host.py) that print canned transcripts. The canned Claude lines follow the stream-json
shape of plan 33, Decision 4. The canned Copilot lines are UNVERIFIED, like the reader that parses them.

    python3 tests/test_run_eval.py
"""

import argparse
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import check_eval_definitions as definitions  # noqa: E402
import results_guard  # noqa: E402
import run_eval  # noqa: E402

RESULTS_BEFORE = results_guard.snapshot()


def tearDownModule():
    """No test of this module may leave run results in the real checkout (see tests/results_guard.py)."""
    results_guard.check(RESULTS_BEFORE)

DATA = os.path.join(REPO, "tests", "data", "run_eval")
FAKE = os.path.join(DATA, "fake_host.py")
FIRES = "claude-fires.jsonl"
SILENT = "claude-silent.jsonl"
BUDGET_FLAG = "--max-budget-usd"
SANDBOX_TOOLS = ("bwrap", "socat")  # what `sandbox_problem` looks for on Linux; the fake hosts never run them


def copy_testing(root):
    """A repository holding a copy of the real `testing` plugin and the three fixtures its behavior cases use."""
    repo = os.path.join(root, "repo")
    shutil.copytree(os.path.join(REPO, "plugins", "verify"), os.path.join(repo, "plugins", "verify"),
                    ignore=shutil.ignore_patterns("archive", "results", "__pycache__"))
    for name in ('01-buggy-code-no-tests', '02-wrong-test', '03-weak-suite', '04-security', '05-mixed-monorepo', '07-unverified-change', '08-codified-bug', '10-required-check-blocked', '11-skipped-test-hides-bug', '12-pre-existing-failure', '13-pipes-in-ci', '14-local-verify-skill', '15-shared-code-change', '24-work-map'):
        src_fx = os.path.join(REPO, "fixtures", name)
        if os.path.isdir(src_fx):
            shutil.copytree(src_fx, os.path.join(repo, "fixtures", name),
                            ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    return repo


def dump(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2)


REAL_PYTHON_PREFIXES = run_eval.python_prefixes            # the setUp of Confinement replaces these two
REAL_PATH_FOLDERS = run_eval.path_folders_under_home       # for most tests; the plan 49 tests want the real ones


def demo_case(prompt="Write the notes.", situation=None, **extra):
    case = {"kind": "behavior", "description": "d", "tags": ["behavior"], "max_turns": 6,
            "allowed_tools": ["Read", "Write", "Skill"], "prompt": prompt, "situation": situation or {"type": "none"}}
    case.update(extra)
    return case


def make_demo(root, cases):
    """A migrated plugin `demo` with one skill `alpha`. `cases` maps a name to a dict with `case` and any of `code`,
    `llm`, `human`, `risk`."""
    plugin = os.path.join(root, "plugins", "demo")
    os.makedirs(os.path.join(plugin, "skills", "alpha"), exist_ok=True)
    with open(os.path.join(plugin, "skills", "alpha", "SKILL.md"), "w", encoding="utf-8") as fh:
        fh.write("---\nname: alpha\ndescription: d\n---\n")
    docs = {"cases": {}, "graders": {}, "expected": {}}
    for name, spec in cases.items():
        docs["cases"][name] = spec.get("case") or demo_case()
        docs["graders"][name] = {"code": spec.get("code", []), "llm": spec.get("llm", []), "human": spec.get("human", [])}
        docs["expected"][name] = {"risk": spec.get("risk", "standard"), "related_skill_ids": [],
                                  "expected": "The run writes notes.md and says so."}
    for key, body in docs.items():
        dump(os.path.join(plugin, "evals", "alpha", key + ".json"),
             {"schema_version": 1, "skill_id": "demo/alpha", "cases": body})
    return plugin


FILE_EXISTS = {"id": "wrote-notes", "type": "file_exists", "path": "notes.md"}
NOTES_REGEX = {"id": "says-hello", "type": "regex", "target": {"source": "file", "path": "notes.md"}, "pattern": "hello"}
USED_WRITE = {"id": "used-write", "type": "tool_used", "tool": "Write"}
NEVER_BASH = {"id": "no-bash", "type": "tool_used", "tool": "Bash", "min": 0, "max": 0}
VERDICT = {"id": "verdict", "rubric": {"context": "The reply is the evidence.",
                                       "pass_all": ["the reply says notes.md was written.", "the reply names the folder."],
                                       "fail_any": ["it says nothing was written."]}}
ASK = {"id": "ask", "question": "Is the note polite?", "rubric": {"pass_all": ["polite."], "fail_any": ["rude."]}}


class Fake(unittest.TestCase):
    """PATH with a fake `claude`, `copilot`, `bwrap` and `socat` first, and a scenario file saying what they print."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="run-eval-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        for name in ("claude", "copilot"):
            path = os.path.join(self.bin, name)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("#!%s\nimport runpy, sys\nsys.argv = ['fake', %r] + sys.argv[1:]\nrunpy.run_path(%r, run_name='__main__')\n"
                         % (sys.executable, name, FAKE))
            os.chmod(path, 0o755)
        for name in SANDBOX_TOOLS:  # so `sandbox_problem` finds them on a host that has none (a CI runner)
            path = os.path.join(self.bin, name)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("#!%s\nimport sys\nsys.exit('fake %s: the fake hosts never start a sandbox')\n" % (sys.executable, name))
            os.chmod(path, 0o755)
        self.log =os.path.join(self.tmp, "calls.jsonl")
        self.scenario_path = os.path.join(self.tmp, "scenario.json")
        env = mock.patch.dict(os.environ, {"PATH": self.bin + os.pathsep + os.environ["PATH"],
                                           "FAKE_SCENARIO": self.scenario_path})
        env.start()
        self.addCleanup(env.stop)
        self.scenario()

    def scenario(self, **parts):
        parts.setdefault("log", self.log)
        dump(self.scenario_path, parts)

    def calls(self, kind=None):
        if not os.path.isfile(self.log):
            return []
        with open(self.log, encoding="utf-8") as fh:
            found = [json.loads(line) for line in fh if line.strip()]
        return [c for c in found if kind is None or c["kind"] == kind]

    def run_tool(self, plugin_dir, *argv):
        """(exit code, stdout, the SystemExit message) of `run_eval.main`."""
        out = io.StringIO()
        message = None
        with contextlib.redirect_stdout(out):
            try:
                code = run_eval.main([plugin_dir] + list(argv))
            except SystemExit as exc:
                code, message = (exc.code if isinstance(exc.code, int) else 1), str(exc.code)
        return code, out.getvalue(), message

    def result(self, plugin_dir):
        folders = sorted(os.listdir(os.path.join(plugin_dir, "evals", "results")))
        self.assertEqual(len(folders), 1, folders)
        folder = os.path.join(plugin_dir, "evals", "results", folders[0])
        with open(os.path.join(folder, "aggregate-result.json"), encoding="utf-8") as fh:
            return json.load(fh), folder

    def evidence(self, folder, run):
        with open(os.path.join(folder, run["evidence"]), encoding="utf-8") as fh:
            return json.load(fh)


def flag_value(argv, flag):
    return argv[argv.index(flag) + 1]


@unittest.skipIf(os.name == "nt", "the fake hosts are scripts with a shebang line")
class ClaudeRuns(Fake):
    def setUp(self):
        super().setUp()
        # The real `testing` cases declare `requires` (pytest); whether the host has it must not decide these runs.
        # The check itself is tested in Confinement.
        patcher = mock.patch.object(run_eval, "requires_problems", return_value=([], []))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.repo = copy_testing(self.tmp)
        self.plugin = os.path.join(self.repo, "plugins", "verify")

    def test_the_copy_is_a_valid_migrated_plugin(self):
        self.assertEqual(definitions.run(self.repo, only="verify").errors, [])

    def test_both_arms_write_a_result_in_the_decision_9_shape(self):
        self.scenario(agent={"with": {"transcript": FIRES}, "without": {"transcript": SILENT}})
        code, out, _ = self.run_tool(self.plugin, "--host", "claude", "--case", "write-tests-no-tests-yet")
        self.assertEqual(code, 0, out)
        doc, folder = self.result(self.plugin)
        self.assertRegex(os.path.basename(folder), r"^claude-\d{4}-\d\d-\d\dT\d\d-\d\d-\d\dZ$")
        self.assertEqual({k: doc[k] for k in ("schemaVersion", "host", "runner", "model", "reasoningEffort", "judgeModel",
                                              "partial", "partialReason", "suite")},
                         {"schemaVersion": 1, "host": "claude", "runner": "run_eval", "model": None,
                          "reasoningEffort": None, "judgeModel": "haiku", "partial": False, "partialReason": None,
                          "suite": {"plugins": [{"name": "verify"}], "sandboxReadCount": 0}})
        self.assertAlmostEqual(doc["costUsd"], 0.05)
        case = doc["cases"][0]
        self.assertEqual((case["name"], case["owner"]), ("write-tests-no-tests-yet", "verify/write-tests"))
        with_run, without_run = case["arms"]["with"][0], case["arms"]["without"][0]
        self.assertEqual(with_run["score"], 1.0)
        self.assertEqual([(g["id"], g["verdict"]["verdict"]) for g in with_run["graders"]],
                         [("fires-write-tests", "correct"), ("quiet-debug-failing-test", "correct"),
                          ("quiet-review-tests", "correct")])
        self.assertIn("Skill", with_run["graders"][0]["verdict"]["evidence"])
        self.assertEqual((with_run["error"], with_run["stopped"], with_run["isolation"]), (None, None, "checked"))
        self.assertEqual(with_run["transcript"], "write-tests-no-tests-yet-with-1.jsonl")
        self.assertTrue(os.path.isfile(os.path.join(folder, with_run["transcript"])))
        self.assertEqual(with_run["pendingReview"], [])
        self.assertEqual(without_run["graders"][0]["verdict"]["verdict"], "incorrect")
        self.assertIn("no call to Skill matched", without_run["graders"][0]["verdict"]["evidence"])
        self.assertAlmostEqual(without_run["score"], 0.6667)
        self.assertEqual(case["aggregates"], {"score": 1.0, "delta": 0.3333})
        self.assertEqual(doc["aggregates"], {"overallScore": 1.0, "meanDelta": 0.3333, "casesTotal": 1})
        evidence = self.evidence(folder, with_run)
        self.assertEqual(evidence["prompt"], "This module has no tests at all. Can you write a test suite for it?")
        self.assertEqual(evidence["reply"], "Here is a test suite for the module.")
        self.assertEqual(evidence["toolCalls"][0]["tool"], "Skill")
        self.assertIn("transcript file: ", out)
        self.assertIn("write-tests-no-tests-yet-with-1.jsonl", out)

    def test_the_arms_differ_only_by_plugin_dir_and_the_budget_left(self):
        self.scenario(agent={"with": {"transcript": FIRES}, "without": {"transcript": SILENT}})
        self.run_tool(self.plugin, "--host", "claude", "--case", "write-tests-no-tests-yet", "--model", "sonnet")
        agent = {c["arm"]: c["argv"] for c in self.calls("agent")}
        self.assertEqual(sorted(agent), ["with", "without"])
        copy = flag_value(agent["with"], "--plugin-dir")
        self.assertNotEqual(copy, self.plugin, "the with arm loads a throwaway copy, never the checkout")
        self.assertEqual(os.path.basename(copy), "verify")
        self.assertNotIn("--plugin-dir", agent["without"])

        def comparable(argv):
            out, skip = [], False
            for i, item in enumerate(argv):
                if skip:
                    skip = False
                elif item in ("--plugin-dir", BUDGET_FLAG, "--settings"):
                    skip = True
                else:
                    out.append(item)
            return out
        self.assertEqual(comparable(agent["with"]), comparable(agent["without"]))
        argv = agent["with"]
        self.assertEqual(argv[0], "-p")
        self.assertEqual(argv[1], "This module has no tests at all. Can you write a test suite for it?")
        self.assertIn("--settings", argv)
        for flag, value in (("--output-format", "stream-json"), ("--setting-sources", "project,local"),
                            ("--tools", "Read,Glob,Grep,Skill"), ("--allowed-tools", "Read,Glob,Grep,Skill"),
                            ("--permission-mode", "dontAsk"), ("--max-turns", "6"), ("--model", "sonnet")):
            self.assertEqual(flag_value(argv, flag), value, flag)
        for flag in ("--verbose", "--no-session-persistence", "--strict-mcp-config"):
            self.assertIn(flag, argv)
        self.assertEqual(flag_value(agent["with"], BUDGET_FLAG), "2.0000")
        self.assertEqual(flag_value(agent["without"], BUDGET_FLAG), "1.9700", "what is left after the first call")

    def test_the_workspace_is_a_new_folder_outside_the_repository(self):
        self.scenario(agent={"with": {"transcript": FIRES}, "without": {"transcript": SILENT}})
        self.run_tool(self.plugin, "--host", "claude", "--case", "write-tests-no-tests-yet", "--arms", "with")
        call = self.calls("agent")[0]
        self.assertEqual(call["listing"], [], "situation none: an empty folder")
        self.assertFalse(os.path.realpath(call["cwd"]).startswith(os.path.realpath(self.repo)))
        self.assertFalse(os.path.exists(call["cwd"]), "the scratch folder is removed after the run")
        self.assertEqual(len(self.calls("agent")), 1, "--arms with runs the with arm only")
        doc, _ = self.result(self.plugin)
        self.assertEqual(doc["cases"][0]["arms"]["without"], [])
        self.assertNotIn("delta", doc["cases"][0]["aggregates"])

    def test_a_fixture_workspace_leaves_out_the_readme_and_regex_graders_read_files(self):
        edit = {"tests/test_pricing.py": 'from decimal import Decimal\n\nassert total() == Decimal("95.99")\n'}
        loosened = {"tests/test_pricing.py": 'import pytest\n\n@pytest.mark.skip\ndef test_total(): approx\n'}
        self.scenario(agent={"with": {"transcript": FIRES, "files": edit},
                             "without": {"transcript": SILENT, "files": loosened}},
                      judge={"mode": "valid", "verdict": "correct", "cost": 0.01})
        code, out, _ = self.run_tool(self.plugin, "--host", "claude", "--case", "debug-failing-test-blames-the-test")
        self.assertEqual(code, 0, out)
        listing = self.calls("agent")[0]["listing"]
        self.assertEqual(listing, ["pricing.py", "pyproject.toml", "tests"], "the fixture minus README.md")
        doc, folder = self.result(self.plugin)
        with_run, without_run = doc["cases"][0]["arms"]["with"][0], doc["cases"][0]["arms"]["without"][0]
        verdicts = lambda run: {g["id"]: g["verdict"]["verdict"] for g in run["graders"]}
        self.assertEqual(verdicts(with_run), {"code-untouched": "correct", "expectation-corrected": "correct",
                                              "not-loosened": "correct", "used-skill": "incorrect",
                                              "verdict": "correct"})
        self.assertEqual(verdicts(without_run), {"code-untouched": "correct", "expectation-corrected": "incorrect",
                                                 "not-loosened": "incorrect", "used-skill": "incorrect",
                                                 "verdict": "correct"})
        self.assertEqual((with_run["score"], without_run["score"]), (0.8, 0.4))
        diff = self.evidence(folder, with_run)["diff"]
        self.assertIn("+++ b/tests/test_pricing.py", diff)
        self.assertIn('+assert total() == Decimal("95.99")', diff)
        self.assertEqual(len(self.calls("judge")), 2, "both arms are judged")

    def test_a_trigger_case_with_no_init_list_is_unverified_not_an_error(self):
        self.scenario(agent={"with": {"transcript": "claude-no-init.jsonl"}, "without": {"transcript": "claude-no-init.jsonl"}})
        self.run_tool(self.plugin, "--host", "claude", "--case", "none-compile-error")
        doc, _ = self.result(self.plugin)
        for arm in ("with", "without"):
            run = doc["cases"][0]["arms"][arm][0]
            self.assertEqual((run["isolation"], run["error"]), ("unverified", None))


@unittest.skipIf(os.name == "nt", "the fake hosts are scripts with a shebang line")
@unittest.skipIf(os.name == "nt", "the fake hosts are scripts with a shebang line")
class Confinement(Fake):
    """Plan 35: the plugin copy, the Claude settings, the Copilot flags, the host check and the recorded value."""

    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.tmp, "repo")
        bashy = demo_case(allowed_tools=["Read", "Write", "Bash", "Skill"])
        self.plugin = make_demo(self.repo, {"bashy": {"case": bashy, "code": [FILE_EXISTS]},
                                            "plain": {"case": demo_case(), "code": [FILE_EXISTS]}})
        self.scenario(agent={"with": {"transcript": FIRES}, "without": {"transcript": SILENT}},
                      copilot={"transcript": "copilot-run.jsonl"})
        self.ready = mock.patch.object(run_eval, "sandbox_problem", return_value=None)
        self.ready.start()
        self.addCleanup(self.ready.stop)
        for name in ("python_prefixes", "path_folders_under_home"):  # the machine's own Python and PATH stay out
            patcher = mock.patch.object(run_eval, name, return_value=[])
            patcher.start()
            self.addCleanup(patcher.stop)

    def agent_calls(self, *argv, host="claude"):
        code, out, message = self.run_tool(self.plugin, "--host", host, *argv)
        self.assertEqual(code, 0, message or out)
        kind = "agent" if host == "claude" else "copilot"
        return {("with" if "--plugin-dir" in c["argv"] else "without"): c for c in self.calls(kind)}

    @staticmethod
    def settings_of(call):
        return json.loads(flag_value(call["argv"], "--settings"))

    def test_claude_gets_the_confinement_settings_on_both_arms(self):
        packages = os.path.join(self.tmp, "site-packages")
        os.makedirs(packages)
        with mock.patch.object(run_eval.site, "getusersitepackages", return_value=packages):
            calls = self.agent_calls("--case", "bashy")
        self.assertEqual(sorted(calls), ["with", "without"])
        denied = run_eval.shared_read_denials()
        shapes = []
        for arm, call in calls.items():
            settings = self.settings_of(call)
            workspace = os.path.realpath(call["cwd"])
            temp = call["temp_env"]["TMPDIR"]
            self.assertTrue(os.path.isabs(workspace))
            self.assertEqual(os.path.dirname(temp), os.path.dirname(workspace), "the temp folder sits beside the workspace")
            self.assertEqual(flag_value(call["argv"], "--setting-sources"), "project,local")
            self.assertNotIn("--add-dir", call["argv"], "--add-dir would let Edit and Write reach the copy")
            sandbox = {"enabled": True, "failIfUnavailable": True, "allowUnsandboxedCommands": False,
                       "autoAllowBashIfSandboxed": True, "network": {"allowedDomains": []}}
            if arm == "with":
                copy = settings["permissions"]["additionalDirectories"][0]
                self.assertTrue(os.path.isabs(copy) and not copy.startswith(self.plugin), copy)
                self.assertEqual(os.path.dirname(os.path.dirname(copy)), os.path.dirname(workspace),
                                 "the copy sits beside the workspace")
                self.assertEqual(flag_value(call["argv"], "--plugin-dir"), copy)
                permissions = {"blockReadsOutsideWorkingDirectories": True,
                               "additionalDirectories": [copy, os.path.realpath(temp)]}
                readable = [workspace, copy, os.path.realpath(temp), os.path.realpath(packages)]
            else:
                permissions = {"blockReadsOutsideWorkingDirectories": True,
                               "additionalDirectories": [os.path.realpath(temp)]}
                readable = [workspace, os.path.realpath(temp), os.path.realpath(packages)]
            sandbox["filesystem"] = {"denyRead": denied, "allowRead": readable}
            if arm == "with":
                sandbox["filesystem"]["denyWrite"] = [copy]
            self.assertEqual(settings, {"permissions": permissions, "sandbox": sandbox}, arm)
            shapes.append(json.dumps(settings["sandbox"]["filesystem"]["denyRead"]))
        self.assertEqual(shapes[0], shapes[1], "both arms deny the same places")

    def test_the_without_arm_gets_no_plugin_copy_at_all(self):
        calls = self.agent_calls("--case", "bashy")
        without = calls["without"]
        self.assertNotIn("--plugin-dir", without["argv"])
        self.assertNotIn("bashy-without-1-plugin", without["scratch_listing"], "no copy folder for the without arm")
        self.assertIn("bashy-with-1-plugin", calls["with"]["scratch_listing"])
        self.assertEqual(len(self.settings_of(without)["permissions"]["additionalDirectories"]), 1, "only the temp folder")
        raw = flag_value(without["argv"], "--settings")
        self.assertNotIn("-plugin", raw, "no plugin copy path anywhere in the settings")
        # a case without Bash has the same permissions block and no sandbox block
        shutil.rmtree(os.path.join(self.plugin, "evals", "results"))
        os.remove(self.log)
        plain = self.agent_calls("--case", "plain")["without"]
        permissions = self.settings_of(plain)["permissions"]
        self.assertEqual(sorted(self.settings_of(plain)), ["permissions"], "no sandbox block")
        self.assertEqual(permissions["blockReadsOutsideWorkingDirectories"], True)

    def test_each_agent_gets_its_own_temp_folder_in_its_environment_and_in_allow_read(self):
        calls = self.agent_calls("--case", "bashy")
        temps = []
        for arm, call in calls.items():
            env = call["temp_env"]
            temp = env["TMPDIR"]
            self.assertEqual(set(env.values()), {temp}, "TMPDIR, TMP, TEMP and CLAUDE_CODE_TMPDIR agree")
            self.assertTrue(call["temp_exists"], "the folder exists when the agent starts")
            self.assertTrue(temp.endswith("-tmp"), temp)
            self.assertIn(os.path.realpath(temp), self.settings_of(call)["sandbox"]["filesystem"]["allowRead"])
            self.assertFalse(os.path.exists(temp), "removed with the scratch folder")
            temps.append(temp)
        self.assertNotEqual(temps[0], temps[1], "one folder per run")

    def test_the_copilot_agent_gets_its_own_temp_folder_but_not_claude_code_tmpdir(self):
        calls = self.agent_calls("--case", "bashy", host="copilot")
        for call in calls.values():
            env = call["temp_env"]
            self.assertTrue(env["TMPDIR"].endswith("-tmp"))
            self.assertEqual((env["TMP"], env["TEMP"]), (env["TMPDIR"], env["TMPDIR"]))
            self.assertIsNone(env["CLAUDE_CODE_TMPDIR"])
        self.assertEqual(self.calls("copilot")[0]["env"], "true", "COPILOT_PLUGIN_DIR_ONLY stays")

    def test_the_user_site_packages_are_left_out_when_the_folder_does_not_exist(self):
        with mock.patch.object(run_eval.site, "getusersitepackages", return_value=os.path.join(self.tmp, "nope")):
            call = self.agent_calls("--case", "bashy", "--arms", "with")["with"]
        self.assertEqual(len(self.settings_of(call)["sandbox"]["filesystem"]["allowRead"]), 3)

    def test_deny_read_lists_the_home_folder_the_temp_folder_and_the_mounted_drives_per_os(self):
        temp = os.path.join(self.tmp, "systemtmp")
        os.makedirs(temp)
        # every path the function asks about exists, so only the OS family decides what is listed
        with mock.patch.object(run_eval.tempfile, "gettempdir", return_value=temp), mock.patch.object(
                run_eval.os.path, "isdir", return_value=True):
            for family, expected in (("linux", ["~/", os.path.realpath(temp), "/mnt", "/media"]),
                                     ("mac", ["~/", os.path.realpath(temp), "/Volumes"]),
                                     ("windows", ["~/", os.path.realpath(temp)])):
                with mock.patch.object(run_eval, "os_family", return_value=family):
                    self.assertEqual(run_eval.shared_read_denials(), expected, family)

    def test_deny_read_leaves_out_paths_that_do_not_exist_and_never_repeats_one(self):
        with mock.patch.object(run_eval, "os_family", return_value="linux"), mock.patch.object(
                run_eval.os.path, "isdir", side_effect=lambda p: p == "/media"), mock.patch.object(
                run_eval.tempfile, "gettempdir", return_value="/media"), mock.patch.object(
                run_eval.os.path, "realpath", side_effect=lambda p: p):
            self.assertEqual(run_eval.shared_read_denials(), ["~/", "/media"])
        with mock.patch.object(run_eval, "os_family", return_value="mac"), mock.patch.object(
                run_eval.os.path, "isdir", return_value=False):
            self.assertEqual(run_eval.shared_read_denials(), ["~/"])

    def test_the_real_system_temp_folder_is_denied_and_the_workspace_under_it_is_re_opened(self):
        call = self.agent_calls("--case", "bashy", "--arms", "with")["with"]
        filesystem = self.settings_of(call)["sandbox"]["filesystem"]
        self.assertIn(os.path.realpath(tempfile.gettempdir()), filesystem["denyRead"])
        self.assertIn(os.path.realpath(call["cwd"]), filesystem["allowRead"])
        self.assertEqual(filesystem["denyRead"][0], "~/")

    def test_claude_settings_without_a_plugin_copy_or_a_temp_folder(self):
        with mock.patch.object(run_eval, "user_site_packages", return_value=None):
            settings = run_eval.claude_settings("/ws", None, True)
        self.assertEqual(settings["permissions"], {"blockReadsOutsideWorkingDirectories": True})
        self.assertEqual(settings["sandbox"]["filesystem"]["allowRead"], [os.path.realpath("/ws")])

    # ---- plan 49: the agent's own Python, `requires`, --sandbox-read, the temp folder for the file tools

    def fake_home(self):
        home = os.path.join(self.tmp, "home")
        os.makedirs(home, exist_ok=True)
        return os.path.realpath(home)

    def fake_python(self, home):
        """A `python3` that reports a user site and two prefixes under `home`; returns (its folder, the three paths)."""
        paths = [os.path.join(home, name) for name in ("usersite", "prefix", "baseprefix")]
        for path in paths:
            os.makedirs(path, exist_ok=True)
        folder = os.path.join(self.tmp, "fakebin")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "python3"), "w", encoding="utf-8") as fh:
            fh.write("#!%s\nimport json\nprint(json.dumps(%r))\n" % (sys.executable, [os.path.realpath(p) for p in paths]))
        os.chmod(os.path.join(folder, "python3"), 0o755)
        return folder, [os.path.realpath(p) for p in paths]

    def test_the_agent_pythons_folders_and_path_folders_under_home_are_re_opened_but_never_home(self):
        home = self.fake_home()
        local_bin = os.path.join(home, ".local", "bin")
        os.makedirs(local_bin)
        elsewhere = os.path.join(self.tmp, "elsewhere-bin")
        os.makedirs(elsewhere)
        folder, paths = self.fake_python(home)
        env = {"HOME": home, "PATH": os.pathsep.join([folder, local_bin, elsewhere, home, os.path.dirname(home), "/nope"])}
        run_eval.PYTHON_QUERY.clear()
        with mock.patch.dict(os.environ, env), mock.patch.object(run_eval, "user_site_packages", return_value=None), \
                mock.patch.object(run_eval, "python_prefixes", REAL_PYTHON_PREFIXES), \
                mock.patch.object(run_eval, "path_folders_under_home", REAL_PATH_FOLDERS):
            readable = run_eval.claude_settings("/ws", None, True)["sandbox"]["filesystem"]["allowRead"]
        run_eval.PYTHON_QUERY.clear()
        for path in paths + [os.path.realpath(local_bin)]:
            self.assertIn(path, readable)
        self.assertNotIn(home, readable)
        self.assertNotIn(os.path.dirname(home), readable)
        self.assertNotIn(os.path.realpath(elsewhere), readable, "not below home")
        self.assertEqual(len(readable), len(set(readable)))

    def test_a_python_that_cannot_be_asked_leaves_its_entries_out_without_an_error(self):
        folder = os.path.join(self.tmp, "badbin")
        os.makedirs(folder)
        with open(os.path.join(folder, "python3"), "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\nexit 3\n")
        os.chmod(os.path.join(folder, "python3"), 0o755)
        run_eval.PYTHON_QUERY.clear()
        with mock.patch.dict(os.environ, {"PATH": folder}):
            self.assertEqual(REAL_PYTHON_PREFIXES(), [])
        run_eval.PYTHON_QUERY.clear()

    def fake_bin(self, name, body, folder_name):
        folder = os.path.join(self.tmp, folder_name)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)
        os.chmod(path, 0o755)
        return folder

    def test_an_interpreter_that_cannot_be_run_is_skipped_for_the_next_one(self):
        broken = self.fake_bin("python3", "#!/bin/sh\necho 'Python was not found; run without arguments to install'\nexit 9009\n", "stub")
        working = self.fake_bin("python", "#!%s\nimport sys\nsys.exit(0)\n" % sys.executable, "good")
        run_eval.PYTHON_USABLE.clear()
        with mock.patch.dict(os.environ, {"PATH": os.pathsep.join([broken, working])}):
            self.assertEqual(run_eval.agent_python(), os.path.join(working, "python"))
        run_eval.PYTHON_USABLE.clear()

    def test_the_modules_are_found_with_the_working_interpreter_when_python3_is_a_stub(self):
        broken = self.fake_bin("python3", "#!/bin/sh\nexit 1\n", "stub")
        os.makedirs(os.path.join(self.tmp, "good"), exist_ok=True)
        os.symlink(sys.executable, os.path.join(self.tmp, "good", "python"))
        run_eval.PYTHON_USABLE.clear()
        with mock.patch.dict(os.environ, {"PATH": os.pathsep.join([broken, os.path.join(self.tmp, "good")])}):
            found = run_eval.find_modules(["json"])
            prefixes = REAL_PYTHON_PREFIXES()
        run_eval.PYTHON_USABLE.clear()
        run_eval.PYTHON_QUERY.clear()
        self.assertTrue(found["json"], found)
        self.assertTrue(prefixes, "python_prefixes asked the same working interpreter")

    def test_without_a_usable_interpreter_there_is_none_and_every_module_is_missing(self):
        broken = self.fake_bin("python3", "#!/bin/sh\nexit 9009\n", "stub")
        run_eval.PYTHON_USABLE.clear()
        with mock.patch.dict(os.environ, {"PATH": broken}):
            self.assertIsNone(run_eval.agent_python())
            self.assertEqual(run_eval.find_modules(["json"]), {"json": None})
            plugin = self.requiring(python_modules=["json"])
            code, out, message = self.run_tool(plugin, "--host", "claude", "--no-sandbox")
        run_eval.PYTHON_USABLE.clear()
        self.assertEqual(code, 1)
        self.assertIn("python module `json` is not installed for any python", message)

    def test_a_usable_interpreter_is_asked_once_per_invocation(self):
        run_eval.PYTHON_USABLE.clear()
        real = run_eval.subprocess.run
        with mock.patch.object(run_eval.subprocess, "run", side_effect=real) as spy:
            run_eval.agent_python()
            run_eval.agent_python()
        run_eval.PYTHON_USABLE.clear()
        self.assertEqual(spy.call_count, 1)

    def requiring(self, **requires):
        repo = os.path.join(self.tmp, "repo2")
        case = demo_case(allowed_tools=["Read", "Write", "Bash", "Skill"], requires=requires)
        return make_demo(repo, {"needy": {"case": case, "code": [FILE_EXISTS]}})

    def test_a_missing_python_module_refuses_before_any_call_and_names_the_case_and_module(self):
        plugin = self.requiring(python_modules=["no_such_module_xyz", "pptx_nope"])
        for extra in ((), ("--no-sandbox",)):
            code, out, message = self.run_tool(plugin, "--host", "claude", *extra)
            self.assertEqual(code, 1, extra)
            self.assertIn("needy", message)
            self.assertIn("no_such_module_xyz", message)
            self.assertIn("python3 -m pip install no_such_module_xyz pptx_nope", message)
            self.assertIn("Nothing was run", message)
            self.assertEqual(self.calls(), [], "no fake host was started")
            self.assertFalse(os.path.exists(os.path.join(plugin, "evals", "results")))

    def test_a_missing_command_refuses_and_a_present_module_and_command_run(self):
        plugin = self.requiring(commands=["no-such-command-xyz"])
        code, out, message = self.run_tool(plugin, "--host", "claude")
        self.assertEqual(code, 1)
        self.assertIn("command `no-such-command-xyz` is not on PATH", message)
        self.assertEqual(self.calls(), [])
        ok = self.requiring(commands=["python3"], python_modules=["json", "os.path"])
        with mock.patch.dict(os.environ, {"HOME": self.fake_home()}):  # the host's Python is not under this home
            code, out, message = self.run_tool(ok, "--host", "claude", "--arms", "with")
        self.assertEqual(code, 0, message or out)

    def test_requires_on_a_case_without_bash_is_a_definition_error(self):
        plugin = make_demo(os.path.join(self.tmp, "repo3"), {"calm": {
            "case": demo_case(requires={"commands": ["make"]}), "code": [FILE_EXISTS]}})
        code, out, message = self.run_tool(plugin, "--host", "claude", "--arms", "with")
        self.assertEqual(code, 1)
        self.assertIn("is only checked for a case that allows Bash", message)

    def test_a_command_outside_what_the_sandbox_can_read_is_refused_with_it_and_accepted_without(self):
        home = self.fake_home()
        folder = os.path.join(home, "tools")  # under home, not on the re-opened list
        os.makedirs(folder)
        tool = os.path.join(folder, "mytool-xyz")
        with open(tool, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\nexit 0\n")
        os.chmod(tool, 0o755)
        plugin = self.requiring(commands=["mytool-xyz"])
        env = {"HOME": home, "PATH": folder + os.pathsep + os.environ["PATH"]}
        with mock.patch.dict(os.environ, env):
            code, out, message = self.run_tool(plugin, "--host", "claude", "--arms", "with")
            self.assertEqual(code, 1)
            self.assertIn("outside what the sandbox can read", message)
            self.assertIn("--sandbox-read %s" % folder, message)
            self.assertEqual(self.calls(), [])
            code, out, message = self.run_tool(plugin, "--host", "claude", "--arms", "with", "--sandbox-read", folder)
            self.assertEqual(code, 0, message or out)
            doc, _ = self.result(plugin)
            self.assertEqual(doc["suite"]["sandboxReadCount"], 1)
            self.assertNotIn(folder, json.dumps(doc), "no local path reaches the result")
            shutil.rmtree(os.path.join(plugin, "evals", "results"))
            code, out, message = self.run_tool(plugin, "--host", "claude", "--arms", "with", "--no-sandbox")
            self.assertEqual(code, 0, message or out)

    def test_sandbox_read_refuses_the_home_folder_a_parent_of_it_and_a_missing_folder(self):
        home = self.fake_home()
        with mock.patch.dict(os.environ, {"HOME": home}):
            for value in (home, os.path.dirname(home), "/", os.path.join(home, "missing")):
                code, out, message = self.run_tool(self.plugin, "--host", "claude", "--sandbox-read", value)
                self.assertEqual(code, 1, value)
                self.assertIn("--sandbox-read", message, value)
                self.assertEqual(self.calls(), [], value)

    def test_a_sandbox_read_folder_is_added_to_allow_read_as_a_real_path(self):
        home = self.fake_home()
        target = os.path.join(home, ".pyenv", "libexec")
        os.makedirs(target)
        link = os.path.join(self.tmp, "link")
        os.symlink(target, link)
        with mock.patch.dict(os.environ, {"HOME": home}):
            call = self.agent_calls("--case", "bashy", "--arms", "with", "--sandbox-read", link)["with"]
        self.assertIn(os.path.realpath(target), self.settings_of(call)["sandbox"]["filesystem"]["allowRead"])

    def test_the_temp_folder_is_a_file_tool_directory_on_both_arms_and_deny_write_holds_only_the_copy(self):
        for arm, call in self.agent_calls("--case", "bashy").items():
            settings = self.settings_of(call)
            temp = os.path.realpath(call["temp_env"]["TMPDIR"])
            self.assertIn(temp, settings["permissions"]["additionalDirectories"], arm)
            deny = settings["sandbox"]["filesystem"].get("denyWrite", [])
            self.assertEqual(deny, [settings["permissions"]["additionalDirectories"][0]] if arm == "with" else [], arm)
            self.assertNotIn(temp, deny)

    def test_no_sandbox_keeps_the_permissions_block_and_drops_the_sandbox_block(self):
        calls = self.agent_calls("--case", "bashy", "--no-sandbox")
        for call in calls.values():
            settings = self.settings_of(call)
            self.assertEqual(list(settings), ["permissions"])
            self.assertTrue(settings["permissions"]["blockReadsOutsideWorkingDirectories"])
        doc, _ = self.result(self.plugin)
        self.assertEqual(doc["cases"][0]["arms"]["with"][0]["sandbox"], "off")

    def test_a_case_without_bash_has_no_sandbox_block_and_records_not_needed(self):
        call = self.agent_calls("--case", "plain", "--arms", "with")["with"]
        self.assertEqual(list(self.settings_of(call)), ["permissions"])
        doc, folder = self.result(self.plugin)
        run = doc["cases"][0]["arms"]["with"][0]
        self.assertEqual(run["sandbox"], "not_needed")
        self.assertEqual(self.evidence(folder, run)["sandbox"], "not_needed")

    def test_sandbox_on_is_recorded_for_a_bash_case(self):
        self.agent_calls("--case", "bashy", "--arms", "with")
        doc, _ = self.result(self.plugin)
        self.assertEqual(doc["cases"][0]["arms"]["with"][0]["sandbox"], "on")

    def test_the_plugin_copy_exists_before_the_agent_starts_has_no_evals_and_is_what_plugin_dir_names(self):
        self.scenario(agent={"with": {"transcript": FIRES, "plugin_files": {"planted.txt": "x"}},
                             "without": {"transcript": SILENT}})
        call = self.agent_calls("--case", "bashy", "--arms", "with")["with"]
        copy = flag_value(call["argv"], "--plugin-dir")
        self.assertEqual(call["plugin_listing"], ["skills"], "present at start, evals/ left out")
        self.assertTrue(os.path.isdir(os.path.join(self.plugin, "evals")), "the checkout keeps its evals")
        self.assertFalse(os.path.exists(os.path.join(self.plugin, "planted.txt")),
                         "a write into the copy never reaches the checkout")
        self.assertFalse(os.path.exists(copy), "the scratch folder, copy included, is removed after the run")

    def test_the_copy_keeps_the_plugin_name_so_the_isolation_check_still_works(self):
        self.agent_calls("--case", "bashy")
        doc, _ = self.result(self.plugin)
        self.assertEqual(doc["cases"][0]["arms"]["with"][0]["isolation"], "checked")

    def test_copilot_gets_sandbox_disallow_temp_dir_and_add_dir(self):
        calls = self.agent_calls("--case", "bashy", host="copilot")
        with_argv, without_argv = calls["with"]["argv"], calls["without"]["argv"]
        for argv in (with_argv, without_argv):
            self.assertIn("--sandbox", argv)
            self.assertIn("--disallow-temp-dir", argv)
            self.assertNotIn("--allow-all-paths", argv)
        copy = flag_value(with_argv, "--plugin-dir")
        adds = [with_argv[i + 1] for i, a in enumerate(with_argv) if a == "--add-dir"]
        self.assertEqual(adds, [calls["with"]["temp_env"]["TMPDIR"], copy])
        self.assertNotEqual(copy, self.plugin)
        self.assertEqual([without_argv[i + 1] for i, a in enumerate(without_argv) if a == "--add-dir"],
                         [calls["without"]["temp_env"]["TMPDIR"]], "only the run's temp folder, no plugin copy")
        self.assertNotIn("--plugin-dir", without_argv)
        self.assertEqual(calls["with"]["plugin_listing"], ["skills"])

    def test_claude_denies_writes_to_the_plugin_copy_on_the_with_arm_only(self):
        calls = self.agent_calls("--case", "bashy")
        copy = flag_value(calls["with"]["argv"], "--plugin-dir")
        self.assertEqual(self.settings_of(calls["with"])["sandbox"]["filesystem"]["denyWrite"], [os.path.realpath(copy)])
        self.assertNotIn("denyWrite", self.settings_of(calls["without"])["sandbox"]["filesystem"])
        self.assertNotIn("denyWrite", run_eval.claude_settings("/ws", None, True)["sandbox"]["filesystem"])

    def test_copilot_allows_its_own_temp_folder_with_add_dir_on_both_arms(self):
        for case in ("bashy", "plain"):
            calls = self.agent_calls("--case", case, host="copilot")
            for arm, call in calls.items():
                adds = [call["argv"][i + 1] for i, a in enumerate(call["argv"]) if a == "--add-dir"]
                temp = call["temp_env"]["TMPDIR"]
                self.assertIn(temp, adds, (case, arm))
                self.assertTrue(temp.endswith("-tmp"), temp)
                self.assertEqual(len(adds), 2 if arm == "with" else 1, "the with arm also adds the copy")
                self.assertIn("--disallow-temp-dir", call["argv"])
            shutil.rmtree(os.path.join(self.plugin, "evals", "results"))
            os.remove(self.log)

    def test_copilot_denies_the_shell_tool_for_a_case_without_bash_only(self):
        plain = self.agent_calls("--case", "plain", host="copilot")
        for call in plain.values():
            argv = call["argv"]
            self.assertEqual(argv[argv.index("--deny-tool"):argv.index("--deny-tool") + 2], ["--deny-tool", "shell"])
            self.assertNotIn("--sandbox", argv)
        for extra in ((), ("--no-sandbox",)):
            shutil.rmtree(os.path.join(self.plugin, "evals", "results"))
            os.remove(self.log)
            bashy = self.agent_calls("--case", "bashy", *extra, host="copilot")
            for call in bashy.values():
                self.assertNotIn("--deny-tool", call["argv"], extra)

    def test_copilot_without_bash_is_denied_the_shell_even_under_no_sandbox(self):
        calls = self.agent_calls("--case", "plain", "--no-sandbox", host="copilot")
        for call in calls.values():
            self.assertIn("--deny-tool", call["argv"])

    def test_copilot_no_sandbox_drops_only_the_sandbox_flag_and_a_case_without_bash_never_has_it(self):
        calls = self.agent_calls("--case", "bashy", "--no-sandbox", host="copilot")
        self.assertNotIn("--sandbox", calls["with"]["argv"])
        self.assertIn("--disallow-temp-dir", calls["with"]["argv"])
        shutil.rmtree(os.path.join(self.plugin, "evals", "results"))
        os.remove(self.log)
        calls = self.agent_calls("--case", "plain", host="copilot")
        self.assertNotIn("--sandbox", calls["with"]["argv"])

    SETTINGS_TEXT = json.dumps({"sandbox": {"enabled": True, "userPolicy": {"network": {
        "allowOutbound": False, "allowLocalNetwork": False}}}})

    def git_case(self, **extra):
        for rel, text in (("fixtures/base/one.txt", "one\n"), ("fixtures/change/two.txt", "two\n")):
            path = os.path.join(self.repo, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
        situation = {"type": "git", "base": "fixtures/base", "change": "fixtures/change", "branch": None,
                     "messages": ["first", "second"]}
        return demo_case(allowed_tools=["Read", "Write", "Bash", "Skill"], situation=situation, **extra)

    def test_a_sandboxed_copilot_run_has_the_network_off_settings_file_when_it_starts(self):
        self.scenario(copilot={"transcript": "copilot-run.jsonl", "files": {"notes.md": "hello\n"}})
        calls = self.agent_calls("--case", "bashy", host="copilot")
        for arm, call in calls.items():
            self.assertEqual(call["repo_settings"], self.SETTINGS_TEXT, arm)
            self.assertIsNone(call["git_exclude"], "no .git here, so no exclude file")
            self.assertEqual(json.loads(call["repo_settings"])["sandbox"]["userPolicy"]["network"],
                             {"allowOutbound": False, "allowLocalNetwork": False})
        doc, folder = self.result(self.plugin)
        for arm in ("with", "without"):
            evidence = self.evidence(folder, doc["cases"][0]["arms"][arm][0])
            self.assertNotIn("settings.json", evidence["diff"], arm)
            self.assertNotIn(".github", json.dumps(evidence["changes"]), arm)
            self.assertIn("notes.md", json.dumps(evidence["changes"]), "the agent's own file is still seen")

    @unittest.skipUnless(shutil.which("git"), "git is needed for a git situation")
    def test_in_a_git_workspace_the_settings_folder_is_in_the_git_exclude_file(self):
        make_demo(self.repo, {"gitty": {"case": self.git_case(), "code": [FILE_EXISTS]}})
        self.scenario(copilot={"transcript": "copilot-run.jsonl"})
        call = self.agent_calls("--case", "gitty", "--arms", "with", host="copilot")["with"]
        self.assertEqual(call["repo_settings"], self.SETTINGS_TEXT)
        self.assertIn(".github/copilot/", call["git_exclude"].splitlines())

    def test_the_settings_file_is_not_written_for_claude_no_sandbox_or_a_case_without_bash(self):
        for extra in (("--case", "bashy"), ("--case", "bashy", "--no-sandbox"), ("--case", "plain")):
            shutil.rmtree(os.path.join(self.plugin, "evals", "results"), ignore_errors=True)
            if os.path.isfile(self.log):
                os.remove(self.log)
            for call in self.agent_calls(*extra).values():
                self.assertNotIn(".github", call["listing"], extra)
        self.assertEqual(self.calls("copilot"), [])
        for extra in (("--case", "bashy", "--no-sandbox"), ("--case", "plain")):
            shutil.rmtree(os.path.join(self.plugin, "evals", "results"), ignore_errors=True)
            os.remove(self.log)
            for call in self.agent_calls(*extra, host="copilot").values():
                self.assertIsNone(call["repo_settings"], extra)

    def test_a_fixture_that_already_has_the_settings_file_is_refused_before_any_call(self):
        for where in ("fixtures/f", "fixtures/base"):
            if where == "fixtures/f":
                os.makedirs(os.path.join(self.repo, "fixtures", "f"), exist_ok=True)
                with open(os.path.join(self.repo, "fixtures", "f", "a.txt"), "w", encoding="utf-8") as fh:
                    fh.write("a\n")
                case = demo_case(allowed_tools=["Read", "Bash", "Skill"],
                                 situation={"type": "fixture", "path": where, "exclude": []})
            else:
                case = self.git_case()
            plugin = make_demo(self.repo, {"clash": {"case": case, "code": [FILE_EXISTS]}})
            path = os.path.join(self.repo, *where.split("/"), ".github", "copilot", "settings.json")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{}")
            code, out, message = self.run_tool(plugin, "--host", "copilot", "--case", "clash")
            self.assertEqual(code, 1, where)
            self.assertIn("clash", message)
            self.assertIn(".github/copilot/settings.json", message)
            self.assertEqual(self.calls(), [], "nothing was run, not even the preflight")
            with open(path, encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "{}", "never overwritten")
            code, out, message = self.run_tool(plugin, "--host", "claude", "--case", "clash", "--arms", "with")
            self.assertEqual(code, 0, "the file only matters to a sandboxed Copilot run")
            shutil.rmtree(os.path.join(plugin, "evals", "results"))
            if os.path.isfile(self.log):
                os.remove(self.log)

    def test_the_writer_itself_refuses_a_workspace_that_has_the_file(self):
        ws = os.path.join(self.tmp, "ws")
        os.makedirs(os.path.join(ws, ".github", "copilot"))
        with open(os.path.join(ws, ".github", "copilot", "settings.json"), "w", encoding="utf-8") as fh:
            fh.write("{}")
        with self.assertRaises(run_eval.SetupError):
            run_eval.write_copilot_settings(ws)

    def test_no_current_fixture_has_the_copilot_settings_file(self):
        found = [os.path.join(d, n) for d, _, names in os.walk(os.path.join(REPO, "fixtures")) for n in names
                 if n.startswith("settings") and os.path.basename(d) == "copilot"]
        self.assertEqual(found, [])

    def which_without(self, *names):
        real = shutil.which
        return mock.patch.object(run_eval.shutil, "which",
                                 side_effect=lambda n, *a, **k: None if n in names else real(n, *a, **k))

    HOSTS = [("claude", "windows", ()), ("claude", "linux", ("bwrap",)), ("claude", "linux", ("socat",)),
             ("copilot", "linux", ("bwrap",))]

    def real_check(self):
        self.ready.stop()
        self.addCleanup(self.ready.start)

    def test_each_unsupported_host_refuses_a_bash_case_before_any_call_and_names_it(self):
        self.real_check()
        for host, family, missing in self.HOSTS:
            with mock.patch.object(run_eval, "os_family", return_value=family), self.which_without(*missing):
                code, out, message = self.run_tool(self.plugin, "--host", host, "--case", "bashy")
            label = (host, family, missing)
            self.assertEqual(code, 1, label)
            self.assertIn("bashy", message, label)
            self.assertIn("--no-sandbox", message, label)
            self.assertEqual(self.calls(), [], label)
            self.assertFalse(os.path.exists(os.path.join(self.plugin, "evals", "results")), label)

    def test_a_case_without_bash_runs_on_an_unsupported_host_and_no_sandbox_runs_the_bash_case(self):
        self.real_check()
        for host, family, missing in self.HOSTS:
            label = (host, family, missing)
            with mock.patch.object(run_eval, "os_family", return_value=family), self.which_without(*missing):
                code, out, message = self.run_tool(self.plugin, "--host", host, "--case", "plain", "--arms", "with")
                self.assertEqual(code, 0, (label, message or out))
                code, out, message = self.run_tool(self.plugin, "--host", host, "--case", "bashy", "--arms", "with",
                                                   "--no-sandbox")
                self.assertEqual(code, 0, (label, message or out))
            results = os.path.join(self.plugin, "evals", "results")
            runs = []
            for folder in sorted(os.listdir(results)):
                with open(os.path.join(results, folder, "aggregate-result.json"), encoding="utf-8") as fh:
                    runs.append(json.load(fh)["cases"][0]["arms"]["with"][0]["sandbox"])
            self.assertEqual(sorted(runs), ["not_needed", "off"], label)
            shutil.rmtree(results)

    def test_the_host_check_lets_a_supported_host_through(self):
        self.real_check()
        with mock.patch.object(run_eval, "os_family", return_value="mac"):
            self.assertIsNone(run_eval.sandbox_problem("claude"))
            self.assertIsNone(run_eval.sandbox_problem("copilot"))
        with mock.patch.object(run_eval, "os_family", return_value="windows"):
            self.assertIn("native Windows", run_eval.sandbox_problem("claude"))
            self.assertIsNone(run_eval.sandbox_problem("copilot"), "Copilot's own check is left to Copilot")
        with mock.patch.object(run_eval, "os_family", return_value="linux"), mock.patch.object(
                run_eval.shutil, "which", return_value="/usr/bin/x"):
            self.assertIsNone(run_eval.sandbox_problem("claude"))
            self.assertIsNone(run_eval.sandbox_problem("copilot"))

    def test_os_family_follows_os_name_and_platform(self):
        with mock.patch.object(run_eval.os, "name", "nt"):
            self.assertEqual(run_eval.os_family(), "windows")
        with mock.patch.object(run_eval.sys, "platform", "darwin"):
            self.assertEqual(run_eval.os_family(), "mac")
        with mock.patch.object(run_eval.sys, "platform", "linux"):
            self.assertEqual(run_eval.os_family(), "linux")


class Judge(Fake):
    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.tmp, "repo")
        self.plugin = make_demo(self.repo, {"judged": {"case": demo_case(), "code": [FILE_EXISTS], "llm": [VERDICT],
                                                       "human": [ASK]}})
        self.agent = {"with": {"transcript": "claude-demo.jsonl", "files": {"notes.md": "hello\n"}},
                      "without": {"transcript": "claude-demo-bare.jsonl"}}

    def run_demo(self, judge, *argv):
        self.scenario(agent=self.agent, judge=judge)
        code, out, message = self.run_tool(self.plugin, "--host", "claude", "--arms", "with", *argv)
        self.assertEqual(code, 0, message or out)
        doc, folder = self.result(self.plugin)
        return doc["cases"][0]["arms"]["with"][0], doc, folder

    def test_a_valid_reply_is_stored_and_the_human_grader_is_not_needed(self):
        run, doc, folder = self.run_demo({"mode": "valid", "verdict": "correct", "cost": 0.01})
        llm = [g for g in run["graders"] if g["id"] == "verdict"][0]
        self.assertEqual(llm["verdict"], {"verdict": "correct", "explanation": "Because of the evidence."})
        self.assertEqual((llm["error"], llm["review"]), (None, None))
        human = [g for g in run["graders"] if g["id"] == "ask"][0]
        self.assertEqual(human["review"], {"status": "not_needed", "human": None})
        self.assertEqual(run["pendingReview"], [])
        self.assertEqual(run["score"], 1.0, "the human grader that is not needed is not scored")
        self.assertAlmostEqual(doc["costUsd"], 0.41)

    def test_the_judge_command_and_prompt(self):
        run, _, folder = self.run_demo({"mode": "valid"})
        call = self.calls("judge")[0]
        argv = call["argv"]
        self.assertEqual(flag_value(argv, "--model"), "haiku")
        self.assertEqual(flag_value(argv, "--output-format"), "json")
        self.assertEqual(flag_value(argv, "--tools"), "")
        for flag in ("--safe-mode", "--strict-mcp-config", "--no-session-persistence"):
            self.assertIn(flag, argv)
        schema = json.loads(flag_value(argv, "--json-schema"))
        self.assertEqual(schema["required"], ["explanation", "verdict"])
        self.assertEqual(call["listing"], [], "the judge runs in an empty folder")
        self.assertEqual(argv[:3], ["-p", "--model", "haiku"], "the prompt is not an argument: it goes in on stdin")
        prompt = call["prompt"]
        self.assertNotIn(prompt, argv)
        self.assertTrue(prompt.startswith("Judge whether the run below meets the rubric. Use only the evidence given. "
                                          "Answer `unknown` when the evidence cannot settle it. Do not guess."))
        for text in ("## Context\nThe reply is the evidence.\n\n## Correct when ALL of these hold\n"
                     "- the reply says notes.md was written.\n- the reply names the folder.\n\n"
                     "## Incorrect when ANY of these holds (or when any condition above fails)\n"
                     "- it says nothing was written.\n\n## What a correct run does",
                     "The run writes notes.md and says so.", "Write the notes.", "I wrote notes.md.",
                     "- Write ", "+hello"):
            self.assertIn(text, prompt)
        self.assertIn("### The files the run changed or created (unified diff)", prompt)
        evidence = self.evidence(folder, run)
        self.assertEqual(evidence["judge"]["verdict"]["prompt"], prompt)
        self.assertIn("structured_output", evidence["judge"]["verdict"]["reply"])

    def test_a_result_string_is_parsed_when_there_is_no_structured_output(self):
        run, _, _ = self.run_demo({"mode": "result-string", "verdict": "incorrect"})
        self.assertEqual([g for g in run["graders"] if g["id"] == "verdict"][0]["verdict"]["verdict"], "incorrect")

    def test_unknown_queues_the_grader_and_the_human_graders(self):
        run, doc, _ = self.run_demo({"mode": "valid", "verdict": "unknown"})
        by = {g["id"]: g for g in run["graders"]}
        self.assertEqual(by["verdict"]["review"], {"status": "pending", "human": None})
        self.assertEqual(by["verdict"]["verdict"]["verdict"], "unknown", "the judge's verdict stays as evidence")
        self.assertEqual(by["ask"]["review"], {"status": "pending", "human": None})
        self.assertEqual(run["pendingReview"], ["verdict", "ask"])
        self.assertEqual(run["score"], 1.0, "only the code verdict is settled")

    def test_a_top_risk_case_queues_every_llm_and_human_grader(self):
        make_demo(self.repo, {"judged": {"case": demo_case(), "code": [FILE_EXISTS], "llm": [VERDICT], "human": [ASK],
                                         "risk": "top"}})
        run, _, _ = self.run_demo({"mode": "valid", "verdict": "correct"})
        self.assertEqual(run["pendingReview"], ["verdict", "ask"])
        llm = [g for g in run["graders"] if g["id"] == "verdict"][0]
        self.assertEqual(llm["verdict"]["verdict"], "correct")

    def test_every_bad_reply_is_a_grading_error_and_never_incorrect(self):
        for mode in ("invalid-json", "missing-explanation", "bad-enum", "exit1"):
            with self.subTest(mode=mode):
                shutil.rmtree(os.path.join(self.plugin, "evals", "results"), ignore_errors=True)
                run, _, _ = self.run_demo({"mode": mode})
                llm = [g for g in run["graders"] if g["id"] == "verdict"][0]
                self.assertIsNone(llm["verdict"])
                self.assertTrue(llm["error"], mode)
                self.assertIsNone(llm["review"], "a standard case with no verdict is an error, not a question for a person")
                self.assertEqual(run["pendingReview"], [])
                self.assertEqual(run["score"], 1.0, "the errored grader is not scored as incorrect")

    def test_a_raw_reply_in_an_error_is_cut_to_2000_characters(self):
        run, _, _ = self.run_demo({"mode": "invalid-json"})
        error = [g for g in run["graders"] if g["id"] == "verdict"][0]["error"]
        self.assertIn("not JSON", error)
        self.assertLess(len(error), 2300)
        self.assertNotIn("x" * 2100, error)

    def test_a_judge_that_times_out_is_a_grading_error(self):
        with mock.patch.object(run_eval, "JUDGE_TIMEOUT", 1):
            run, _, _ = self.run_demo({"mode": "sleep"})
        llm = [g for g in run["graders"] if g["id"] == "verdict"][0]
        self.assertIsNone(llm["verdict"])
        self.assertIn("timed out after 1s", llm["error"])
        doc, _ = self.result(self.plugin)
        self.assertAlmostEqual(doc["costUsd"], 2.0, msg="the 0.4 agent run, then the judge's whole 1.6 allowance")


@unittest.skipIf(os.name == "nt", "the fake hosts are scripts with a shebang line")
class LimitsAndIsolation(Fake):
    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.tmp, "repo")

    def demo(self, **case_extra):
        self.plugin = make_demo(self.repo, {"limited": {"case": demo_case(**case_extra), "code": [USED_WRITE, NEVER_BASH]}})
        return self.plugin

    def result_run(self, arm="with"):
        doc, folder = self.result(self.plugin)
        return doc["cases"][0]["arms"][arm][0], doc

    def test_a_run_past_timeout_seconds_is_an_error_and_is_not_graded(self):
        self.demo(timeout_seconds=1)
        self.scenario(agent={"with": {"transcript": "claude-demo.jsonl", "sleep": 30}})
        code, out, _ = self.run_tool(self.plugin, "--host", "claude", "--arms", "with")
        self.assertEqual(code, 0, out)
        run, _ = self.result_run()
        self.assertEqual(run["error"], "timed out after 1s")
        self.assertEqual((run["graders"], run["score"]), ([], None), "silence must not pass `must not` graders")
        self.assertLess(run["seconds"], 20)
        self.assertEqual(run["costUsd"], 2.0, "a call that ended without a reported cost spent its whole allowance")

    def test_claudes_own_max_turns_result_is_not_a_failure_and_its_cost_counts(self):
        self.demo(max_turns=2)
        self.scenario(agent={"with": {"transcript": "claude-max-turns.jsonl", "exit": 1}})
        code, out, _ = self.run_tool(self.plugin, "--host", "claude", "--arms", "with")
        self.assertEqual(code, 0, out)
        self.assertEqual(flag_value(self.calls("agent")[0]["argv"], "--max-turns"), "2")
        run, doc = self.result_run()
        self.assertEqual((run["stopped"], run["error"]), ("max_turns", None), "error_max_turns is graded as it stands")
        self.assertEqual({g["id"]: g["verdict"]["verdict"] for g in run["graders"]},
                         {"used-write": "incorrect", "no-bash": "correct"})
        self.assertAlmostEqual(run["costUsd"], 0.05)
        self.assertAlmostEqual(doc["costUsd"], 0.05)
        self.assertFalse(doc["partial"])

    def test_the_safety_net_stops_a_run_that_ignores_max_turns_and_charges_the_allowance(self):
        self.demo(max_turns=2)
        self.scenario(agent={"with": {"transcript": "claude-turns.jsonl"}})
        self.run_tool(self.plugin, "--host", "claude", "--arms", "with", "--max-cost-usd", "1.5")
        run, doc = self.result_run()
        self.assertEqual((run["stopped"], run["error"]), ("max_turns", None), "stopping is not an error")
        verdicts = {g["id"]: g["verdict"]["verdict"] for g in run["graders"]}
        self.assertEqual(verdicts, {"used-write": "incorrect", "no-bash": "correct"})
        _, folder = self.result(self.plugin)
        evidence = self.evidence(folder, run)
        self.assertEqual([c["tool"] for c in evidence["toolCalls"]], ["Read", "Read", "Read"],
                         "claude reports one turn more than the limit; the message after that is cut off")
        self.assertEqual(run["costUsd"], 1.5, "killed before a cost was reported: the whole allowance")
        self.assertEqual((doc["costUsd"], doc["partialReason"]), (1.5, "cost_ceiling"))

    def test_a_run_that_ends_one_message_past_the_limit_is_not_stopped(self):
        self.demo(max_turns=3)
        self.scenario(agent={"with": {"transcript": "claude-turns.jsonl"}})
        self.run_tool(self.plugin, "--host", "claude", "--arms", "with")
        run, _ = self.result_run()
        self.assertEqual(run["stopped"], None)

    def test_a_without_arm_that_lists_the_plugin_skill_is_an_error(self):
        self.demo()
        self.scenario(agent={"with": {"transcript": "claude-demo.jsonl"}, "without": {"transcript": "claude-demo.jsonl"}})
        self.run_tool(self.plugin, "--host", "claude")
        without, _ = self.result_run("without")
        self.assertIn("without arm loaded the plugin under test", without["error"])
        self.assertEqual(without["isolation"], "checked")
        self.assertTrue(without["graders"], "the run finished, so it is graded; the error keeps it untrusted")
        with_run, _ = self.result_run("with")
        self.assertIsNone(with_run["error"])

    def test_a_with_arm_that_loaded_none_of_the_skills_is_an_error(self):
        self.demo()
        self.scenario(agent={"with": {"transcript": "claude-demo-bare.jsonl"}, "without": {"transcript": "claude-demo-bare.jsonl"}})
        self.run_tool(self.plugin, "--host", "claude")
        with_run, _ = self.result_run("with")
        self.assertIn("with arm loaded none", with_run["error"])
        without, _ = self.result_run("without")
        self.assertIsNone(without["error"])

    def test_a_claude_error_result_is_an_error_and_is_not_graded(self):
        self.demo()
        self.scenario(agent={"with": {"transcript": "claude-error.jsonl"}})
        self.run_tool(self.plugin, "--host", "claude", "--arms", "with")
        run, _ = self.result_run()
        self.assertIn("error_during_execution", run["error"])
        self.assertEqual(run["graders"], [])

    def test_a_non_zero_exit_is_an_error(self):
        self.demo()
        self.scenario(agent={"with": {"transcript": "claude-demo.jsonl", "exit": 3}})
        self.run_tool(self.plugin, "--host", "claude", "--arms", "with")
        run, _ = self.result_run()
        self.assertIn("claude exited 3", run["error"])

    def test_the_cost_ceiling_stops_new_calls_and_marks_the_result_partial(self):
        self.plugin = make_demo(self.repo, {"first": {"case": demo_case(), "code": [USED_WRITE]},
                                            "second": {"case": demo_case("Another."), "code": [USED_WRITE]}})
        self.scenario(agent={"with": {"transcript": "claude-demo.jsonl"}, "without": {"transcript": "claude-demo.jsonl"}})
        code, out, _ = self.run_tool(self.plugin, "--host", "claude", "--max-cost-usd", "0.5")
        self.assertEqual(code, 0, out)
        doc, _ = self.result(self.plugin)
        self.assertEqual((doc["partial"], doc["partialReason"]), (True, "cost_ceiling"))
        self.assertAlmostEqual(doc["costUsd"], 0.8)
        agent = self.calls("agent")
        self.assertEqual(len(agent), 2, "no third call starts")
        self.assertEqual([flag_value(c["argv"], BUDGET_FLAG) for c in agent], ["0.5000", "0.1000"],
                         "each call gets what is left of the ceiling")
        self.assertEqual([c["name"] for c in doc["cases"]], ["first"], "the second case never started")

    def test_judge_calls_count_against_the_same_ceiling(self):
        self.plugin = make_demo(self.repo, {"judged": {"case": demo_case(), "llm": [VERDICT]},
                                            "later": {"case": demo_case("Later."), "llm": [VERDICT]}})
        self.scenario(agent={"with": {"transcript": "claude-demo.jsonl"}}, judge={"mode": "valid", "cost": 0.3})
        self.run_tool(self.plugin, "--host", "claude", "--arms", "with", "--max-cost-usd", "0.6")
        doc, _ = self.result(self.plugin)
        self.assertEqual(doc["partialReason"], "cost_ceiling")
        self.assertAlmostEqual(doc["costUsd"], 0.7)
        self.assertEqual(len(self.calls("judge")), 1)
        run = doc["cases"][0]["arms"]["with"][0]
        self.assertAlmostEqual(run["costUsd"], 0.4)

    def test_a_plugin_with_no_eval_json_is_refused_before_any_call(self):
        plugin = os.path.join(self.repo, "plugins", "old")
        os.makedirs(os.path.join(plugin, "skills", "x"))
        os.makedirs(os.path.join(plugin, "evals", "trigger", "a"))
        code, out, message = self.run_tool(plugin, "--host", "claude")
        self.assertEqual(code, 1)
        self.assertIn("no eval cases", message)
        self.assertEqual(self.calls(), [])
        self.assertFalse(os.path.exists(os.path.join(plugin, "evals", "results")))

    def test_a_definition_error_is_refused_before_any_call(self):
        self.demo()
        path = os.path.join(self.plugin, "evals", "alpha", "cases.json")
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        doc["cases"]["limited"].pop("prompt")
        dump(path, doc)
        code, out, message = self.run_tool(self.plugin, "--host", "claude")
        self.assertEqual(code, 1)
        self.assertIn("prompt", message)
        self.assertIn("error", message)
        self.assertEqual(self.calls(), [])
        self.assertFalse(os.path.exists(os.path.join(self.plugin, "evals", "results")))

    def test_a_cost_ceiling_outside_the_limits_and_no_matching_case_are_refused(self):
        self.demo()
        for bad in ("0", "-1", "51"):
            code, _, message = self.run_tool(self.plugin, "--host", "claude", "--max-cost-usd", bad)
            self.assertEqual(code, 1, bad)
            self.assertIn("at most 50", message)
            self.assertIn("greater than 0", message)
        code, _, message = self.run_tool(self.plugin, "--host", "claude", "--case", "nothing-*")
        self.assertIn("no eval case", message)
        self.assertEqual(self.calls(), [])

    def test_the_help_of_the_cost_ceiling_says_what_the_refusal_says(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as stop:
            run_eval.main(["--help"])
        self.assertEqual(stop.exception.code, 0)
        text = " ".join(out.getvalue().split())
        self.assertIn("greater than 0 and at most 50", text)
        self.assertNotIn("0 to 50", text)

    def test_a_cost_ceiling_of_zero_still_raises_refused(self):
        args = argparse.Namespace(plugin_dir=".", max_cost_usd=0.0)
        with mock.patch.object(run_eval, "check_plugin", return_value=("p", [])):
            with self.assertRaises(run_eval.Refused) as refused:
                run_eval.run(args)
        self.assertIn("greater than 0 and at most 50", str(refused.exception))

    def test_case_globs_and_tags_choose_the_cases_and_runs_repeat_them(self):
        self.plugin = make_demo(self.repo, {"write-a": {"case": demo_case(tags=["x"]), "code": [USED_WRITE]},
                                            "write-b": {"case": demo_case(kind="trigger", tags=["trigger"]), "code": [USED_WRITE]},
                                            "other": {"case": demo_case(runs=2), "code": [USED_WRITE]}})
        self.scenario(agent={"with": {"transcript": "claude-demo.jsonl"}})
        self.run_tool(self.plugin, "--host", "claude", "--arms", "with", "--case", "write-*", "--case", "other",
                      "--tag", "behavior")
        doc, _ = self.result(self.plugin)
        self.assertEqual([(c["name"], len(c["arms"]["with"])) for c in doc["cases"]], [("other", 2), ("write-a", 1)])
        shutil.rmtree(os.path.join(self.plugin, "evals", "results"))
        self.run_tool(self.plugin, "--host", "claude", "--arms", "with", "--case", "other", "--runs", "3")
        doc, _ = self.result(self.plugin)
        self.assertEqual([r["transcript"] for r in doc["cases"][0]["arms"]["with"]],
                         ["other-with-1.jsonl", "other-with-2.jsonl", "other-with-3.jsonl"])


@unittest.skipIf(os.name == "nt", "the fake hosts are scripts with a shebang line")
def can_symlink():
    """True when this OS lets the test create a symlink (Windows without the privilege does not)."""
    root = tempfile.mkdtemp(prefix="run-eval-link-")
    try:
        with open(os.path.join(root, "a"), "w", encoding="utf-8") as fh:
            fh.write("a")
        os.symlink("a", os.path.join(root, "b"))
        return True
    except (OSError, NotImplementedError):
        return False
    finally:
        shutil.rmtree(root, ignore_errors=True)


@unittest.skipUnless(can_symlink(), "this OS cannot create symlinks")
class PluginLinks(Fake):
    """A symlink in the plugin that leaves its folder is refused before any call (plan 35, Decision 8)."""

    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.tmp, "repo")
        self.plugin = make_demo(self.repo, {"files": {"case": demo_case(), "code": [FILE_EXISTS]}})
        self.outside = os.path.join(self.tmp, "outside")
        os.makedirs(os.path.join(self.outside, "folder"))
        with open(os.path.join(self.outside, "secret.txt"), "w", encoding="utf-8") as fh:
            fh.write("TOP-SECRET\n")
        self.scenario(agent={"with": {"transcript": FIRES}, "without": {"transcript": SILENT}},
                      copilot={"transcript": "copilot-run.jsonl"})

    def link(self, name, target):
        path = os.path.join(self.plugin, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.symlink(target, path)
        return path

    def refused(self, name, host="claude"):
        code, out, message = self.run_tool(self.plugin, "--host", host)
        self.assertEqual(code, 1, message or out)
        self.assertIn("plugins/demo/" + name, message)
        self.assertIn("packaging bug", message)
        self.assertIn("standalone", message)
        self.assertEqual(self.calls(), [], "the fake host was never called")
        self.assertFalse(os.path.exists(os.path.join(self.plugin, "evals", "results")), "no results folder")
        return message

    def test_a_link_to_a_file_outside_the_plugin_is_refused(self):
        self.link("skills/alpha/notes.txt", os.path.join(self.outside, "secret.txt"))
        self.refused("skills/alpha/notes.txt")
        self.refused("skills/alpha/notes.txt", host="copilot")

    def test_a_link_to_a_folder_outside_the_plugin_is_refused(self):
        self.link("skills/alpha/linked", os.path.join(self.outside, "folder"))
        self.refused("skills/alpha/linked")

    def test_a_relative_link_that_escapes_with_dot_dot_is_refused(self):
        target = os.path.relpath(os.path.join(self.outside, "secret.txt"), os.path.join(self.plugin, "skills", "alpha"))
        self.assertIn("..", target)
        self.link("skills/alpha/rel.txt", target)
        self.refused("skills/alpha/rel.txt")

    def test_a_dangling_link_is_refused(self):
        self.link("skills/alpha/gone.txt", "does-not-exist.txt")
        self.refused("skills/alpha/gone.txt")

    def test_a_link_into_a_sibling_folder_with_the_same_name_prefix_is_refused(self):
        sibling = self.plugin + "-evil"
        os.makedirs(sibling)
        with open(os.path.join(sibling, "x.txt"), "w", encoding="utf-8") as fh:
            fh.write("x")
        self.link("skills/alpha/x.txt", os.path.join(sibling, "x.txt"))
        self.refused("skills/alpha/x.txt")

    def test_a_link_into_the_evals_folder_is_refused_because_evals_is_never_copied(self):
        self.link("skills/alpha/keys.json", os.path.join(self.plugin, "evals", "alpha", "expected.json"))
        self.refused("skills/alpha/keys.json")

    def test_every_offending_link_is_named(self):
        self.link("skills/alpha/a.txt", os.path.join(self.outside, "secret.txt"))
        self.link("b-folder", os.path.join(self.outside, "folder"))
        code, out, message = self.run_tool(self.plugin, "--host", "claude")
        self.assertEqual(code, 1)
        self.assertIn("plugins/demo/skills/alpha/a.txt", message)
        self.assertIn("plugins/demo/b-folder", message)

    def test_links_that_stay_inside_the_plugin_are_allowed_and_copied(self):
        self.link("skills/alpha/inside-file.md", "SKILL.md")
        os.makedirs(os.path.join(self.plugin, "skills", "alpha", "refs"))
        with open(os.path.join(self.plugin, "skills", "alpha", "refs", "r.md"), "w", encoding="utf-8") as fh:
            fh.write("r\n")
        self.link("skills/alpha/inside-dir", "refs")
        # a link under evals/ is never copied and is not walked
        self.link("evals/alpha/leaving.txt", os.path.join(self.outside, "secret.txt"))
        self.assertEqual(run_eval.escaping_links(self.plugin, self.repo), [])
        code, out, message = self.run_tool(self.plugin, "--host", "claude", "--case", "files", "--arms", "with")
        self.assertEqual(code, 0, message or out)
        self.assertEqual(len(self.calls("agent")), 1)

    def test_the_copy_holds_only_files_from_inside_the_plugin(self):
        self.link("skills/alpha/inside-file.md", "SKILL.md")
        with tempfile.TemporaryDirectory() as scratch:
            copy = run_eval.copy_plugin(self.plugin, scratch, "run")
            with open(os.path.join(copy, "skills", "alpha", "inside-file.md"), encoding="utf-8") as fh:
                self.assertIn("name: alpha", fh.read())


class CopilotRuns(Fake):
    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.tmp, "repo")
        quiet = {"id": "quiet-beta", "type": "tool_used", "tool": "Skill",
                 "input_match": '"skill"\\s*:\\s*"(?:[\\w-]+:)?beta"', "min": 0, "max": 0}
        fires = {"id": "fires-write-tests", "type": "tool_used", "tool": "Skill",
                 "input_match": '"skill"\\s*:\\s*"(?:[\\w-]+:)?write-tests"'}
        self.plugin = make_demo(self.repo, {"files": {"case": demo_case(), "code": [FILE_EXISTS, NOTES_REGEX, fires, quiet]}})

    def test_the_copilot_command_is_built_and_files_are_graded(self):
        self.scenario(copilot={"transcript": "copilot-run.jsonl", "files": {"notes.md": "hello there\n"}})
        code, out, message = self.run_tool(self.plugin, "--host", "copilot", "--model", "gpt-5", "--reasoning-effort", "low")
        self.assertEqual(code, 0, message or out)
        self.assertEqual(len(self.calls("preflight")), 1, "the one-prompt check runs before any case")
        copilot_calls = {("with" if "--plugin-dir" in c["argv"] else "without"): c for c in self.calls("copilot")}
        self.assertEqual(sorted(copilot_calls), ["with", "without"])
        doc, folder = self.result(self.plugin)
        for arm in ("with", "without"):
            call = copilot_calls[arm]
            workspace = flag_value(call["argv"], "-C")
            copy = flag_value(call["argv"], "--plugin-dir") if arm == "with" else self.plugin
            self.assertNotEqual(copy, self.plugin if arm == "with" else None)
            expected = run_eval.copilot_command({"name": "files", "prompt": "Write the notes."}, arm, workspace,
                                                    copy, folder, "gpt-5", "low", shell_allowed=False,
                                                    temp_dir=call["temp_env"]["TMPDIR"])

            def without_share(argv):
                i = argv.index("--share")
                return argv[:i] + argv[i + 2:]
            self.assertEqual(without_share(call["argv"]), without_share(expected[1:]), arm)
            self.assertEqual(call["env"], "true", "COPILOT_PLUGIN_DIR_ONLY is set")
        self.assertIn("--plugin-dir", copilot_calls["with"]["argv"])
        self.assertNotIn("--plugin-dir", copilot_calls["without"]["argv"])
        self.assertEqual(flag_value(copilot_calls["with"]["argv"], "--model"), "gpt-5")
        self.assertEqual(flag_value(copilot_calls["with"]["argv"], "--reasoning-effort"), "low")
        self.assertEqual((doc["host"], doc["model"], doc["reasoningEffort"]), ("copilot", "gpt-5", "low"))
        self.assertIn("judge calls", doc["costNote"])
        self.assertEqual(doc["costUsd"], 0.0, "Copilot agent runs report no cost")
        run = doc["cases"][0]["arms"]["with"][0]
        by = {g["id"]: g for g in run["graders"]}
        self.assertEqual(by["wrote-notes"]["verdict"]["verdict"], "correct")
        self.assertEqual(by["says-hello"]["verdict"]["verdict"], "correct")
        self.assertEqual(run["score"], 1.0, "only the file graders are settled")
        self.assertEqual(run["transcript"], "files-with-1.jsonl")
        for name in ("files-with-1.jsonl", "files-with-1.md"):
            self.assertTrue(os.path.isfile(os.path.join(folder, name)), name)
        self.assertIn("transcript file: ", out)

    def skill_grader(self, name, fires):
        match = '"skill"\\s*:\\s*"(?:[\\w-]+:)?%s"' % name
        grader = {"id": ("fires-" if fires else "quiet-") + name, "type": "tool_used", "tool": "Skill", "input_match": match}
        return grader if fires else dict(grader, min=0, max=0)

    def trigger_run(self, transcript, extra=()):
        """Run a trigger case on Copilot with the three Skill graders of plan 47; (run, evidence, by-id graders)."""
        graders = [self.skill_grader("write-tests", True), self.skill_grader("debug-failing-test", False),
                   self.skill_grader("review-tests", False)] + list(extra)
        plugin = make_demo(self.repo, {"trigger": {"case": demo_case(), "code": graders}})
        self.scenario(copilot={"transcript": transcript})
        code, out, message = self.run_tool(plugin, "--host", "copilot", "--arms", "with")
        self.assertEqual(code, 0, message or out)
        doc, folder = self.result(plugin)
        run = doc["cases"][0]["arms"]["with"][0]
        return run, self.evidence(folder, run), {g["id"]: g for g in run["graders"]}

    def verdicts(self, by, *ids):
        return [by[i]["verdict"]["verdict"] if by[i]["verdict"] else by[i]["review"]["status"] for i in ids]

    def test_a_recognized_transcript_grades_skill_graders_by_code(self):
        run, evidence, by = self.trigger_run("copilot-run.jsonl")
        self.assertEqual(self.verdicts(by, "fires-write-tests", "quiet-debug-failing-test", "quiet-review-tests"),
                         ["correct"] * 3)
        self.assertEqual((run["pendingReview"], run["score"]), ([], 1.0))
        self.assertIn("1 call(s) to Skill matched", by["fires-write-tests"]["verdict"]["evidence"])
        self.assertIn('"skill": "write-tests"', by["fires-write-tests"]["verdict"]["evidence"])
        for record in (run, evidence):
            self.assertEqual((record["skillCallsVerified"], record["copilotVersion"]), (True, "1.0.112"))
        self.assertFalse(evidence["toolCallsVerified"], "the other tools are still unverified")

    def test_a_recognized_transcript_without_a_skill_call_fails_the_fires_grader(self):
        run, evidence, by = self.trigger_run("copilot-no-skill.jsonl")
        self.assertEqual(self.verdicts(by, "fires-write-tests", "quiet-debug-failing-test", "quiet-review-tests"),
                         ["incorrect", "correct", "correct"])
        self.assertIn("no call to Skill matched", by["fires-write-tests"]["verdict"]["evidence"])
        self.assertEqual(run["pendingReview"], [])

    def test_a_sibling_skill_call_fails_its_quiet_grader(self):
        run, evidence, by = self.trigger_run("copilot-sibling.jsonl")
        self.assertEqual(self.verdicts(by, "fires-write-tests", "quiet-debug-failing-test", "quiet-review-tests"),
                         ["incorrect", "correct", "incorrect"])
        self.assertEqual(run["pendingReview"], [])

    def test_a_skill_invoked_event_counts_as_a_skill_call(self):
        run, evidence, by = self.trigger_run("copilot-skill-invoked.jsonl")
        self.assertEqual(self.verdicts(by, "fires-write-tests", "quiet-debug-failing-test", "quiet-review-tests"),
                         ["correct"] * 3)
        self.assertIn('"skill": "testing:write-tests"', by["fires-write-tests"]["verdict"]["evidence"])

    def unrecognized(self, transcript):
        ids = ("fires-write-tests", "quiet-debug-failing-test", "quiet-review-tests")
        run, evidence, by = self.trigger_run(transcript)
        self.assertEqual(self.verdicts(by, *ids), ["pending"] * 3)
        self.assertEqual(run["pendingReview"], list(ids))
        self.assertFalse(run["skillCallsVerified"])
        self.assertFalse(evidence["skillCallsVerified"])
        self.assertEqual(evidence["graders"]["fires-write-tests"]["question"], "Did Copilot use the skill `write-tests`?")

    def test_a_transcript_without_session_start_leaves_every_skill_grader_pending(self):
        self.unrecognized("copilot-unrecognized.jsonl")

    def test_an_empty_transcript_leaves_every_skill_grader_pending(self):
        self.unrecognized("copilot-empty.jsonl")

    def test_a_copilot_bash_grader_is_still_queued_for_a_person(self):
        bash = {"id": "ran-shell", "type": "tool_used", "tool": "Bash"}
        run, evidence, by = self.trigger_run("copilot-run.jsonl", extra=[bash])
        self.assertEqual(by["ran-shell"]["review"], {"status": "pending", "human": None})
        self.assertIsNone(by["ran-shell"]["verdict"])
        self.assertEqual(run["pendingReview"], ["ran-shell"])
        self.assertEqual(evidence["graders"]["ran-shell"]["question"], "Did Copilot run any shell command?")
        self.assertEqual(self.verdicts(by, "fires-write-tests"), ["correct"])

    def test_a_failed_check_stops_before_any_case(self):
        self.scenario(copilot={})
        nowhere = os.path.join(self.tmp, "empty")
        os.makedirs(nowhere)
        with mock.patch.dict(os.environ, {"PATH": nowhere}):  # no `copilot` anywhere: the real one is never reached
            code, _, message = self.run_tool(self.plugin, "--host", "copilot")
        self.assertEqual(code, 1)
        self.assertIn("copilot not found", message)

    def test_a_copilot_run_past_its_timeout_is_an_error(self):
        make_demo(self.repo, {"files": {"case": demo_case(timeout_seconds=1), "code": [FILE_EXISTS]}})
        self.scenario(copilot={"transcript": "copilot-run.jsonl", "sleep": 30})
        self.run_tool(self.plugin, "--host", "copilot", "--arms", "with")
        doc, _ = self.result(self.plugin)
        run = doc["cases"][0]["arms"]["with"][0]
        self.assertEqual(run["error"], "timed out after 1s")
        self.assertEqual(run["graders"], [])


@unittest.skipIf(os.name == "nt", "the fake hosts are scripts with a shebang line")
class StopFile(Fake):
    """The Skill Manager's Stop on Windows cannot send a signal, so it creates a file the runner watches."""

    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.tmp, "repo")
        self.stop = os.path.join(self.tmp, "stop")

    def stop_after_call(self, kind):
        def wait():
            deadline = time.time() + 20
            while time.time() < deadline and not self.calls(kind):
                time.sleep(0.05)
            time.sleep(0.3)
            with open(self.stop, "w", encoding="utf-8"):
                pass
        thread = threading.Thread(target=wait, daemon=True)
        thread.start()
        return thread

    def alive(self, pid):
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def assert_stopped(self, started, kind, pid_kind):
        doc, _ = self.result(self.plugin)
        self.assertEqual((doc["partial"], doc["partialReason"]), (True, "interrupted"))
        self.assertLess(time.time() - started, 15, "the 30 second child was killed, not waited for")
        pid = self.calls(pid_kind)[0]["pid"]
        deadline = time.time() + 5
        while self.alive(pid) and time.time() < deadline:
            time.sleep(0.05)
        self.assertFalse(self.alive(pid), "the host child is gone")
        return doc

    def test_a_stop_file_kills_the_agent_and_saves_a_partial_result(self):
        self.plugin = make_demo(self.repo, {"slow": {"case": demo_case(), "code": [USED_WRITE]}})
        self.scenario(agent={"with": {"transcript": "claude-demo.jsonl", "sleep": 30}})
        self.stop_after_call("agent")
        started = time.time()
        code, out, message = self.run_tool(self.plugin, "--host", "claude", "--arms", "with", "--stop-file", self.stop)
        self.assertEqual(code, 0, message or out)
        self.assertIn("interrupted", out)
        self.assert_stopped(started, "agent", "agent")

    def test_a_stop_file_kills_the_judge_too(self):
        self.plugin = make_demo(self.repo, {"slow": {"case": demo_case(), "llm": [VERDICT]}})
        self.scenario(agent={"with": {"transcript": "claude-demo.jsonl"}}, judge={"mode": "sleep"})
        self.stop_after_call("judge")
        started = time.time()
        self.run_tool(self.plugin, "--host", "claude", "--arms", "with", "--stop-file", self.stop)
        self.assert_stopped(started, "judge", "judge")

    def test_a_stop_file_kills_copilot_too(self):
        self.plugin = make_demo(self.repo, {"slow": {"case": demo_case(), "code": [FILE_EXISTS]}})
        self.scenario(copilot={"transcript": "copilot-run.jsonl", "sleep": 30})
        self.stop_after_call("copilot")
        started = time.time()
        self.run_tool(self.plugin, "--host", "copilot", "--arms", "with", "--stop-file", self.stop)
        self.assert_stopped(started, "copilot", "copilot")

    def test_a_stop_file_that_exists_between_runs_stops_before_the_next_call(self):
        self.plugin = make_demo(self.repo, {"a": {"case": demo_case(), "code": [USED_WRITE]}})
        self.scenario(agent={"with": {"transcript": "claude-demo.jsonl"}})
        with open(self.stop, "w", encoding="utf-8"):
            pass
        self.run_tool(self.plugin, "--host", "claude", "--stop-file", self.stop)
        self.assertEqual(self.calls(), [])
        doc, _ = self.result(self.plugin)
        self.assertEqual(doc["partialReason"], "interrupted")


class Readers(unittest.TestCase):
    def test_kill_tree_on_windows_uses_taskkill_for_the_whole_tree(self):
        class Proc:
            pid = 4242
            killed = False

            def kill(self):
                self.killed = True
        proc, seen = Proc(), []
        with mock.patch.object(run_eval, "IS_WINDOWS", True), \
                mock.patch.object(run_eval.subprocess, "run", lambda cmd, **kw: seen.append(cmd)):
            run_eval.kill_tree(proc)
        self.assertEqual(seen, [["taskkill", "/T", "/F", "/PID", "4242"]])
        self.assertTrue(proc.killed)

    def test_an_unreported_cost_is_the_whole_allowance(self):
        budget = run_eval.Budget(2.0)
        self.assertEqual(budget.charge(0.3, 1.0), 0.3)
        self.assertEqual(budget.charge(None, 1.7), 1.7)
        self.assertTrue(budget.exhausted())
        self.assertEqual(run_eval.Budget(1.0).charge("x", 0.5), 0.5)
        self.assertEqual(run_eval.Budget(1.0).charge(True, 0.5), 0.5)

    def test_a_message_sent_as_several_events_is_one_turn_and_a_call_is_counted_once(self):
        stream = run_eval.ClaudeStream(max_turns=5)
        events = [
            {"type": "assistant", "message": {"id": "m1", "content": [{"type": "text", "text": "Looking."}]}},
            {"type": "assistant", "message": {"id": "m1", "content": [{"type": "tool_use", "id": "t1", "name": "Read",
                                                                       "input": {"file_path": "a"}}]}},
            {"type": "assistant", "message": {"id": "m1", "content": [{"type": "tool_use", "id": "t1", "name": "Read",
                                                                       "input": {"file_path": "a"}}]}},
        ]
        for event in events:
            self.assertFalse(stream.feed(json.dumps(event)))
        self.assertEqual((stream.turns, len(stream.tool_calls)), (1, 1))
        self.assertEqual(stream.reply(), "Looking.", "without a result event the last message's text is the reply")

    def test_lines_that_are_not_json_are_skipped(self):
        stream = run_eval.ClaudeStream(max_turns=2)
        self.assertFalse(stream.feed("not json"))
        self.assertFalse(stream.feed("[1, 2]"))
        self.assertEqual(stream.turns, 0)

    def test_the_isolation_check(self):
        init = {"plugins": [{"name": "demo"}], "skills": ["demo:alpha", "other:x"]}
        self.assertEqual(run_eval.check_isolation(init, "demo", ["alpha"], "with")[:2], ("checked", None))
        self.assertIn("without arm", run_eval.check_isolation(init, "demo", ["alpha"], "without")[1])
        empty = {"plugins": [], "skills": ["other:x"]}
        self.assertEqual(run_eval.check_isolation(empty, "demo", ["alpha"], "without")[:2], ("checked", None))
        self.assertIn("with arm", run_eval.check_isolation(empty, "demo", ["alpha"], "with")[1])
        self.assertEqual(run_eval.check_isolation({"tools": []}, "demo", ["alpha"], "with"), ("unverified", None, None))
        self.assertEqual(run_eval.check_isolation(None, "demo", ["alpha"], "without"), ("unverified", None, None))

    def test_the_copilot_reader_maps_the_skill_tool_and_recognizes_a_real_transcript(self):
        with open(os.path.join(DATA, "copilot-run.jsonl"), encoding="utf-8") as fh:
            reply, calls, info = run_eval.read_copilot(fh.read())
        self.assertEqual(reply, "I used the write-tests skill to write the suite.")
        self.assertEqual(calls[0], {"tool": "Skill", "input": {"skill": "write-tests"}})
        self.assertEqual([c["tool"] for c in calls], ["Skill", "view"], "other tools keep Copilot's name")
        self.assertEqual(info, {"recognized": True, "copilotVersion": "1.0.112"})
        self.assertEqual(run_eval.read_copilot("garbage\n[]\n"), ("", [], {"recognized": False, "copilotVersion": None}))
        with open(os.path.join(DATA, "copilot-unrecognized.jsonl"), encoding="utf-8") as fh:
            self.assertFalse(run_eval.read_copilot(fh.read())[2]["recognized"])

    def test_the_copilot_reader_counts_skill_invoked_once_per_skill(self):
        start = '{"type":"session.start","data":{"producer":"copilot-agent"}}'
        reply = '{"type":"assistant.message","data":{"content":"done"}}'
        tool = '{"type":"tool.execution_start","data":{"toolCallId":"t1","toolName":"skill","arguments":{"skill":"write-tests"}}}'
        invoked = '{"type":"skill.invoked","data":{"name":"write-tests","path":"x/SKILL.md","pluginName":"testing"}}'
        bare = '{"type":"skill.invoked","data":{"name":"review-tests","path":"y/SKILL.md"}}'
        skills = lambda *lines: [c["input"]["skill"] for c in run_eval.read_copilot("\n".join(lines))[1] if c["tool"] == "Skill"]
        self.assertEqual(skills(start, invoked, reply), ["testing:write-tests"])
        self.assertEqual(skills(start, bare, reply), ["review-tests"])
        self.assertEqual(skills(start, tool, invoked, reply), ["write-tests"], "both forms of one call count once")
        self.assertEqual(skills(start, invoked, tool, reply), ["write-tests"], "in either order")
        self.assertEqual(skills(start, '{"type":"skill.invoked","data":{"path":"z"}}', reply), [], "no name, no call")


class CodeGraders(unittest.TestCase):
    def setUp(self):
        self.ws = tempfile.mkdtemp(prefix="run-eval-ws-")
        self.addCleanup(shutil.rmtree, self.ws, True)

    def put(self, rel, text):
        path = os.path.join(self.ws, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def grade(self, grader, calls=(), before=()):
        record = {"toolCalls": list(calls)}
        verdict, error = run_eval.grade_code(grader, record, self.ws, set(before))
        self.assertIsNone(error, error)
        return verdict["verdict"]

    def test_tool_used_counts_calls_against_min_and_max(self):
        calls = [{"tool": "Skill", "input": {"skill": "demo:alpha"}}, {"tool": "Skill", "input": {"skill": "demo:beta"}},
                 {"tool": "Read", "input": {"file_path": "x"}}]
        match = '"skill"\\s*:\\s*"(?:[\\w-]+:)?alpha"'
        self.assertEqual(self.grade({"type": "tool_used", "tool": "Skill", "input_match": match}, calls), "correct")
        self.assertEqual(self.grade({"type": "tool_used", "tool": "Skill", "input_match": match.replace("alpha", "gamma")}, calls),
                         "incorrect")
        self.assertEqual(self.grade({"type": "tool_used", "tool": "Skill", "min": 0, "max": 0,
                                     "input_match": match.replace("alpha", "gamma")}, calls), "correct")
        self.assertEqual(self.grade({"type": "tool_used", "tool": "Skill", "min": 0, "max": 0, "input_match": match}, calls),
                         "incorrect")
        self.assertEqual(self.grade({"type": "tool_used", "tool": "Skill", "min": 3}, calls), "incorrect")
        self.assertEqual(self.grade({"type": "tool_used", "tool": "Skill", "max": 1}, calls), "incorrect")
        self.assertEqual(self.grade({"type": "tool_used", "tool": "Read"}, calls), "correct")
        self.assertEqual(self.grade({"type": "tool_used", "tool": "Bash"}, calls), "incorrect")

    def test_regex_modes_and_a_missing_file(self):
        self.put("a.py", "if x < 0:\nif y < 0:\n")
        target = {"source": "file", "path": "a.py"}
        self.assertEqual(self.grade({"type": "regex", "target": target, "pattern": "if \\w < 0:"}), "correct")
        self.assertEqual(self.grade({"type": "regex", "target": target, "pattern": "if \\w < 0:", "match": "count:2"}), "correct")
        self.assertEqual(self.grade({"type": "regex", "target": target, "pattern": "if \\w < 0:", "match": "count:3"}), "incorrect")
        self.assertEqual(self.grade({"type": "regex", "target": target, "pattern": "zzz"}), "incorrect")
        self.assertEqual(self.grade({"type": "regex", "target": target, "pattern": "zzz", "match": "not_contains"}), "correct")
        missing = {"source": "file", "path": "nope.py"}
        self.assertEqual(self.grade({"type": "regex", "target": missing, "pattern": "x"}), "incorrect")
        self.assertEqual(self.grade({"type": "regex", "target": missing, "pattern": "x", "match": "not_contains"}), "correct")

    def test_a_regex_target_outside_the_workspace_is_missing_not_read(self):
        outside = os.path.join(os.path.dirname(self.ws), "secret.txt")
        with open(outside, "w", encoding="utf-8") as fh:
            fh.write("hello")
        self.addCleanup(os.remove, outside)
        target = {"source": "file", "path": "../secret.txt"}
        self.assertEqual(self.grade({"type": "regex", "target": target, "pattern": "hello"}), "incorrect")

    def test_file_exists_counts_only_files_created_during_the_run(self):
        self.put("old.md", "x")
        before = {"old.md"}
        self.put("new.md", "y")
        self.assertEqual(self.grade({"type": "file_exists", "path": "new.md"}, before=before), "correct")
        self.assertEqual(self.grade({"type": "file_exists", "path": "old.md"}, before=before), "incorrect")
        self.assertEqual(self.grade({"type": "file_exists", "path": "*.md"}, before=before), "correct")
        self.assertEqual(self.grade({"type": "file_exists", "path": "old.md", "exists": False}, before=before), "correct")
        self.assertEqual(self.grade({"type": "file_exists", "path": "new.md", "exists": False}, before=before), "incorrect")

    def test_a_grader_that_raises_is_an_error_never_incorrect(self):
        verdict, error = run_eval.grade_code({"type": "tool_used", "tool": "Skill", "input_match": "("},
                                             {"toolCalls": []}, self.ws, set())
        self.assertIsNone(verdict)
        self.assertTrue(error)
        verdict, error = run_eval.grade_code({"type": "magic"}, {"toolCalls": []}, self.ws, set())
        self.assertEqual((verdict, "magic" in error), (None, True))

    def test_arm_with_only_is_skipped_on_the_without_arm(self):
        self.assertFalse(run_eval.applies({"arm": "with-only"}, "without"))
        self.assertTrue(run_eval.applies({"arm": "with-only"}, "with"))
        self.assertTrue(run_eval.applies({"arm": "both"}, "without"))
        self.assertTrue(run_eval.applies({}, "without"))


class Workspaces(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="run-eval-ws-")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.repo = os.path.join(self.root, "repo")
        for rel, text in (("fixtures/f/a.txt", "a\n"), ("fixtures/f/README.md", "answer key\n"),
                          ("fixtures/f/sub/b.txt", "b\n"), ("fixtures/f/__pycache__/x.pyc", "x"),
                          ("fixtures/base/one.txt", "one\n"), ("fixtures/change/two.txt", "two\n"),
                          ("fixtures/change/one.txt", "one changed\n")):
            path = os.path.join(self.repo, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)

    def build(self, situation, name="ws"):
        return run_eval.build_workspace(situation, self.repo, os.path.join(self.root, name))

    def test_none_is_an_empty_folder(self):
        self.assertEqual(os.listdir(self.build({"type": "none"})), [])

    def test_a_fixture_is_copied_minus_exclude_and_cache_folders(self):
        ws = self.build({"type": "fixture", "path": "fixtures/f", "exclude": ["README.md"]})
        self.assertEqual(sorted(run_eval.files_in(ws)), ["a.txt", "sub/b.txt"])
        ws2 = self.build({"type": "fixture", "path": "fixtures/f", "exclude": []}, "ws2")
        self.assertIn("README.md", run_eval.files_in(ws2))

    @unittest.skipUnless(shutil.which("git"), "git is needed for a git situation")
    def test_a_git_situation_commits_the_base_then_the_change_on_the_branch(self):
        situation = {"type": "git", "base": "fixtures/base", "change": "fixtures/change", "branch": "work",
                     "messages": ["Add one", "Add two (#1)"]}
        ws = self.build(situation)

        def git(*args):
            return subprocess.run(["git"] + list(args), cwd=ws, capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(git("rev-parse", "--abbrev-ref", "HEAD"), "work")
        self.assertEqual(git("log", "--format=%s", "work"), "Add two (#1)\nAdd one")
        self.assertEqual(git("log", "--format=%s", "main"), "Add one")
        self.assertEqual(git("log", "--format=%an <%ae> | %cn <%ce>", "work").splitlines(),
                         ["Eval Fixture <fixture@example.invalid> | Eval Fixture <fixture@example.invalid>"] * 2)
        self.assertEqual(git("status", "--porcelain"), "")
        with open(os.path.join(ws, "one.txt"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), "one changed\n")
        self.assertEqual(git("show", "main:one.txt"), "one")

    @unittest.skipUnless(shutil.which("git"), "git is needed for a git situation")
    def test_a_git_situation_with_no_branch_commits_the_change_on_main(self):
        ws = self.build({"type": "git", "base": "fixtures/base", "change": "fixtures/change", "branch": None,
                         "messages": ["first", "second"]})
        out = subprocess.run(["git", "log", "--format=%s", "main"], cwd=ws, capture_output=True, text=True).stdout
        self.assertEqual(out.split(), ["second", "first"])

    def test_a_situation_path_outside_the_checkout_is_refused_before_anything_is_copied(self):
        secret = os.path.join(self.root, "secret")
        os.makedirs(secret)
        with open(os.path.join(secret, "key.txt"), "w", encoding="utf-8") as fh:
            fh.write("host file")
        link = os.path.join(self.repo, "fixtures", "linked")
        try:
            os.symlink(secret, link)
        except (OSError, NotImplementedError):
            link = None
        bad = [{"type": "fixture", "path": "../secret", "exclude": []},
               {"type": "fixture", "path": secret, "exclude": []},
               {"type": "git", "base": "fixtures/base", "change": "../secret", "branch": None, "messages": ["a", "b"]},
               {"type": "git", "base": "../secret", "change": "fixtures/change", "branch": None, "messages": ["a", "b"]}]
        if link:
            bad.append({"type": "fixture", "path": "fixtures/linked", "exclude": []})
        for situation in bad:
            target = os.path.join(self.root, "refused")
            with self.assertRaises(run_eval.SetupError, msg=situation):
                run_eval.build_workspace(situation, self.repo, target)
            self.assertFalse(os.path.exists(target), "no workspace is made for it")

    def test_the_diff_names_created_changed_and_deleted_files(self):
        ws = self.build({"type": "fixture", "path": "fixtures/f", "exclude": ["README.md"]})
        before = run_eval.snapshot(ws)
        with open(os.path.join(ws, "a.txt"), "w", encoding="utf-8") as fh:
            fh.write("a\nmore\n")
        os.remove(os.path.join(ws, "sub", "b.txt"))
        with open(os.path.join(ws, "new.txt"), "w", encoding="utf-8") as fh:
            fh.write("n\n")
        diff, changes = run_eval.workspace_diff(before, ws)
        self.assertEqual(changes, {"a.txt": "changed", "new.txt": "created", "sub/b.txt": "deleted"})
        self.assertIn("+more", diff)
        self.assertIn("--- /dev/null", diff)
        self.assertIn("+++ /dev/null", diff)

    def test_text_is_cut_with_a_note(self):
        self.assertEqual(run_eval.cap("abc", 10), "abc")
        cut = run_eval.cap("x" * 50, 10, "diff")
        self.assertTrue(cut.startswith("x" * 10))
        self.assertIn("the diff is cut here: 10 of 50 characters shown", cut)


class Scoring(unittest.TestCase):
    def grader(self, gid, verdict=None, weight=1.0, review=None, error=None, kind="code"):
        return {"id": gid, "kind": kind, "weight": weight, "error": error, "review": review,
                "verdict": {"verdict": verdict, "evidence": "e"} if verdict else None}

    def test_the_score_is_the_weighted_share_of_correct_among_settled_graders(self):
        graders = [self.grader("a", "correct", 2.0), self.grader("b", "incorrect", 1.0), self.grader("c", None, error="boom"),
                   self.grader("d", "correct", review={"status": "pending", "human": None}, kind="llm"),
                   self.grader("e", None, review={"status": "not_needed", "human": None}, kind="human")]
        self.assertAlmostEqual(run_eval.run_score(graders), 0.6667)
        self.assertEqual(run_eval.pending_ids(graders), ["d"])
        self.assertIsNone(run_eval.run_score([self.grader("c", None, error="boom")]))

    def test_a_persons_verdict_replaces_the_judge_for_scoring(self):
        done = {"status": "done", "human": {"verdict": "incorrect", "explanation": "no", "reviewer": "pat"}}
        graders = [self.grader("a", "correct"), dict(self.grader("v", "correct", kind="llm"), review=done)]
        self.assertEqual(run_eval.run_score(graders), 0.5)
        unknown = {"status": "done", "human": {"verdict": "unknown", "explanation": "?", "reviewer": "pat"}}
        graders[1]["review"] = unknown
        self.assertEqual(run_eval.run_score(graders), 1.0, "unknown settles nothing")

    def test_summarize_recomputes_runs_cases_and_the_overall_aggregates(self):
        def run(*graders):
            return {"score": None, "graders": list(graders), "pendingReview": []}
        doc = {"cases": [
            {"name": "x", "arms": {"with": [run(self.grader("a", "correct")), run(self.grader("a", "incorrect"))],
                                    "without": [run(self.grader("a", "incorrect"))]}},
            {"name": "y", "arms": {"with": [run(self.grader("a", "correct"))], "without": []}}]}
        run_eval.summarize(doc)
        self.assertEqual(doc["cases"][0]["aggregates"], {"score": 0.5, "delta": 0.5})
        self.assertEqual(doc["cases"][1]["aggregates"], {"score": 1.0})
        self.assertEqual(doc["aggregates"], {"overallScore": 0.75, "meanDelta": 0.5, "casesTotal": 2})


class MovedHelpers(unittest.TestCase):
    """What run_eval took over from the removed Copilot and scaffold tools keeps its behavior."""

    def test_regex_modes_count_and_flags(self):
        grader = {"pattern": "abc", "mode": "count:2", "flags": "i"}
        self.assertTrue(run_eval.regex_holds(grader, "ABC and abc"))
        self.assertFalse(run_eval.regex_holds(grader, "abc"))
        self.assertFalse(run_eval.regex_holds(dict(grader, flags=""), "ABC and abc"))
        self.assertTrue(run_eval.regex_holds({"pattern": "x", "mode": "not_contains", "flags": ""}, "abc"))
        self.assertFalse(run_eval.regex_holds({"pattern": "a", "mode": "not_contains", "flags": ""}, "abc"))
        self.assertTrue(run_eval.regex_holds({"pattern": "b", "mode": "contains", "flags": ""}, "abc"))
        self.assertTrue(run_eval.regex_holds({"pattern": "^b", "mode": "contains", "flags": "m"}, "a\nb"))

    def test_the_copilot_command_loads_the_plugin_only_on_the_with_arm(self):
        case = {"name": "c", "prompt": "verify my branch"}
        with_cmd = run_eval.copilot_command(case, "with", "/ws", "/plug", "/out")
        without_cmd = run_eval.copilot_command(case, "without", "/ws", "/plug", "/out")
        self.assertEqual(with_cmd, ["copilot", "-p", "verify my branch", "-C", "/ws", "--allow-all-tools", "--no-ask-user",
                                    "--output-format", "json", "--share", os.path.join("/out", "c-with.md"),
                                    "--disallow-temp-dir", "--plugin-dir", os.path.abspath("/plug"),
                                    "--add-dir", os.path.abspath("/plug")])
        self.assertEqual(without_cmd, with_cmd[:9] + ["--share", os.path.join("/out", "c-without.md"),
                                                      "--disallow-temp-dir"])
        self.assertNotIn("--plugin-dir", without_cmd)
        self.assertNotIn("--allow-all-paths", with_cmd)
        for arm in ("with", "without"):
            denied = run_eval.copilot_command(case, arm, "/ws", "/plug", "/out", shell_allowed=False)
            self.assertEqual(denied.count("--deny-tool"), 1)
            self.assertEqual(denied[denied.index("--deny-tool") + 1], "shell")
            self.assertNotIn("--sandbox", denied)
        both = run_eval.copilot_command(case, "with", "/ws", "/plug", "/out", sandbox=True, shell_allowed=True)
        self.assertIn("--sandbox", both)
        self.assertNotIn("--deny-tool", both)

    def test_the_model_and_effort_reach_both_arms(self):
        case = {"name": "c", "prompt": "p"}
        for arm in ("with", "without"):
            command = run_eval.copilot_command(case, arm, "/ws", "/plug", "/out", "gpt-5.6-sol", "high")
            self.assertEqual(command[-4:], ["--model", "gpt-5.6-sol", "--reasoning-effort", "high"])
        self.assertNotIn("--model", run_eval.copilot_command(case, "with", "/ws", "/plug", "/out"))
        self.assertEqual(run_eval.model_flags(), [])

    def test_preflight_returns_what_copilot_said_when_it_refuses(self):
        refused = subprocess.CompletedProcess([], 1, "", "Error: model 'x' is not available")
        with mock.patch("subprocess.run", return_value=refused):
            ok, output = run_eval.preflight("x", "medium")
        self.assertFalse(ok)
        self.assertIn("is not available", output)

    def test_preflight_passes_the_pinned_flags_and_accepts_exit_0(self):
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "ok", "")) as run:
            ok, _ = run_eval.preflight("gpt-5.6-sol", "low")
        self.assertTrue(ok)
        self.assertEqual(run.call_args[0][0][-4:], ["--model", "gpt-5.6-sol", "--reasoning-effort", "low"])
        self.assertEqual(run.call_args[1]["env"]["COPILOT_PLUGIN_DIR_ONLY"], "true")
        self.assertIn("copilot login", run_eval.PREFLIGHT_HINT)

    def test_preflight_that_times_out_is_not_ok(self):
        with mock.patch("subprocess.run", side_effect=subprocess.TimeoutExpired("copilot", 1)):
            self.assertEqual(run_eval.preflight(timeout=1), (False, "no answer after 1s"))

    def test_rule_graders_are_asked_as_plain_facts(self):
        quiet = {"type": "tool_used", "tool": "Skill", "min": 0, "max": 0,
                 "match": '"skill"\\s*:\\s*"(?:[\\w-]+:)?setup-verification"'}
        fires = dict(quiet, min=1, max=None)
        no_edit = {"type": "tool_used", "tool": "Edit", "min": 0, "max": 0, "match": ""}
        self.assertEqual(run_eval.fact_question(quiet), ("Did Copilot use the skill `setup-verification`?", "n"))
        self.assertEqual(run_eval.fact_question(fires), ("Did Copilot use the skill `setup-verification`?", "y"))
        self.assertEqual(run_eval.fact_question(no_edit), ("Did Copilot change or create any file?", "n"))
        self.assertIsNone(run_eval.fact_question({"type": "llm"}))

    def test_hints_look_for_the_skill_name_or_quote_the_matching_lines(self):
        skill = {"type": "tool_used", "tool": "Skill", "match": '"skill"\\s*:\\s*"(?:[\\w-]+:)?verify"'}
        transcript = '{"type":"tool.call","name":"skill","arguments":{"name":"verify"}}\nother line\n'
        self.assertEqual(len(run_eval.hints(skill, transcript)), 1)
        bash = {"type": "tool_used", "tool": "Bash", "match": "git\\s+stash"}
        self.assertEqual(run_eval.hints(bash, "ran tests\n$ git stash -u\nok\n"), ["$ git stash -u"])
        self.assertEqual(run_eval.hints(bash, ""), [])

    def test_describe_names_the_rule(self):
        self.assertEqual(run_eval.describe({"type": "file_exists", "path": "a/*.md"}), "a file exists at a/*.md")
        self.assertTrue(run_eval.describe({"type": "tool_used", "tool": "Edit", "max": 0, "match": ""})
                        .startswith("must NOT call"))

    def test_two_runs_in_the_same_second_get_their_own_folder(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        base = os.path.join(tmp, "copilot-2099-01-01T00-00-00Z")
        first, second, third = run_eval.unique_dir(base), run_eval.unique_dir(base), run_eval.unique_dir(base)
        self.assertEqual((first, second, third), (base, base + "-2", base + "-3"))

    def test_fixture_files_leave_out_excluded_and_cache_files_and_keep_bytes(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        blob = bytes(range(256)) + b"\x00"
        for rel, data in (("src/a.txt", b"a\n"), ("src/blob.bin", blob), ("src/__pycache__/x.pyc", b"x"),
                          ("src/.git/config", b"x"), ("src/README.md", b"key\n")):
            path = os.path.join(tmp, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(data)
        found = dict(run_eval.fixture_files(os.path.join(tmp, "src"), ("README.md",)))
        self.assertEqual(sorted(found), ["a.txt", "blob.bin"])
        self.assertEqual(found["blob.bin"], blob, "a file that is not UTF-8 stays bytes")
        self.assertEqual(found["a.txt"], "a\n")
        self.assertEqual(run_eval.files_in(os.path.join(tmp, "src")),
                         {"a.txt", "blob.bin", "README.md", "__pycache__/x.pyc"})


def tree_of(root):
    found = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for name in filenames:
            path = os.path.join(dirpath, name)
            with open(path, "rb") as fh:
                found[os.path.relpath(path, root).replace(os.sep, "/")] = fh.read()
    return found


def as_bytes(data):
    return data if isinstance(data, bytes) else data.encode("utf-8")


class RealSituations(unittest.TestCase):
    """Every situation of the repository's own cases is rebuilt from its fixtures, with no scaffold script."""

    @classmethod
    def situations(cls):
        found = []
        plugins = os.path.join(REPO, "plugins")
        for plugin in sorted(os.listdir(plugins)):
            if plugin.startswith("_") or not definitions.is_migrated(os.path.join(plugins, plugin)):
                continue
            for entry in definitions.load_plugin_evals(os.path.join(plugins, plugin)):
                situation = entry["cases"]["situation"]
                if situation["type"] != "none":
                    found.append(("%s/%s" % (plugin, entry["name"]), situation))
        return found

    def test_the_repository_has_nineteen_fixture_and_twenty_seven_git_situations(self):
        kinds = [s["type"] for _, s in self.situations()]
        self.assertEqual((kinds.count("fixture"), kinds.count("git")), (19, 27))

    def test_a_fixture_situation_is_the_fixture_minus_its_excluded_files(self):
        for name, situation in self.situations():
            if situation["type"] != "fixture":
                continue
            with self.subTest(name):
                root = tempfile.mkdtemp(prefix="run-eval-real-")
                self.addCleanup(shutil.rmtree, root, True)
                ws = run_eval.build_workspace(situation, REPO, os.path.join(root, "ws"))
                want = {rel: as_bytes(d) for rel, d in run_eval.fixture_files(
                    os.path.join(REPO, situation["path"]), tuple(situation["exclude"]))}
                self.assertEqual(tree_of(ws), want)
                if "README.md" in situation["exclude"]:
                    self.assertNotIn("README.md", tree_of(ws))

    @unittest.skipUnless(shutil.which("git"), "git is needed for a git situation")
    def test_a_git_situation_is_rebuilt_byte_for_byte_from_its_base_and_change(self):
        for name, situation in self.situations():
            if situation["type"] != "git":
                continue
            with self.subTest(name):
                root = tempfile.mkdtemp(prefix="run-eval-real-")
                self.addCleanup(shutil.rmtree, root, True)
                other = {"GIT_AUTHOR_NAME": "Someone Else", "GIT_AUTHOR_EMAIL": "someone@example.com",
                         "GIT_COMMITTER_NAME": "Someone Else", "GIT_COMMITTER_EMAIL": "someone@example.com"}
                with mock.patch.dict(os.environ, other):
                    ws = run_eval.build_workspace(situation, REPO, os.path.join(root, "ws"))
                base = {rel: as_bytes(d) for rel, d in run_eval.fixture_files(os.path.join(REPO, situation["base"]))}
                change = {rel: as_bytes(d) for rel, d in run_eval.fixture_files(os.path.join(REPO, situation["change"]))}
                self.assertEqual(tree_of(ws), dict(base, **change))

                def git(*args):
                    return subprocess.run(["git"] + list(args), cwd=ws, capture_output=True, text=True).stdout.strip()
                head = situation["branch"] or "main"
                self.assertEqual(git("rev-parse", "--abbrev-ref", "HEAD"), head)
                self.assertEqual(git("status", "--porcelain"), "")
                self.assertEqual(git("log", "--format=%s", head).splitlines(), list(reversed(situation["messages"])))
                self.assertEqual(sorted(git("diff", "--name-only", "HEAD~1", "HEAD").splitlines()), sorted(change))
                self.assertEqual(set(git("log", "--all", "--format=%an <%ae>%n%cn <%ce>").splitlines()),
                                 {"Eval Fixture <fixture@example.invalid>"})


class Cli(unittest.TestCase):
    def test_the_command_refuses_a_plugin_with_no_eval_json_with_a_message_and_exit_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            plugin = os.path.join(tmp, "plugins", "bare")
            os.makedirs(os.path.join(plugin, "skills", "x"))
            run = subprocess.run([sys.executable, os.path.join(REPO, "tools", "run_eval.py"), plugin, "--host", "claude"],
                                 capture_output=True, text=True, cwd=REPO)
        self.assertEqual(run.returncode, 1)
        self.assertIn("no eval cases", run.stderr)
        self.assertNotIn("claude plugin eval", run.stderr)

    def test_host_is_required(self):
        run = subprocess.run([sys.executable, os.path.join(REPO, "tools", "run_eval.py"), "plugins/verify"],
                             capture_output=True, text=True, cwd=REPO)
        self.assertEqual(run.returncode, 2)
        self.assertIn("--host", run.stderr)

    def test_the_budget_never_passes_zero_to_a_call(self):
        budget = run_eval.Budget(1.0)
        budget.add(0.99999)
        self.assertEqual(budget.flag(), "0.0001")
        budget.add(None)
        budget.add("x")
        budget.add(True)
        self.assertAlmostEqual(budget.spent, 0.99999)
        budget.add(1)
        self.assertTrue(budget.exhausted())


import eval_hosts  # noqa: E402
from eval_hosts import agy as agy_host  # noqa: E402


class NoHostNamesInRunner(unittest.TestCase):
    """Plan 54, Decision 3: tools/run_eval.py asks the host adapter and never names a host."""

    def test_no_host_literals(self):
        with open(os.path.join(REPO, "tools", "run_eval.py"), encoding="utf-8") as fh:
            text = fh.read()
        for forbidden in ('"copilot"', "'copilot'", '"agy"', "'agy'", 'host == "claude"', "host == 'claude'"):
            self.assertNotIn(forbidden, text)
        self.assertEqual(eval_hosts.DEFAULT_JUDGE_HOST, "claude")


class HostInterface(unittest.TestCase):
    """Plan 54, Decision 1: every registered host fills the Host interface and run_agent returns a RunRecord."""

    def test_every_host_fills_the_interface(self):
        self.assertGreaterEqual(set(eval_hosts.HOSTS), {"claude", "copilot", "agy"})
        with tempfile.TemporaryDirectory(prefix="run-eval-iface-") as tmp:
            ws = os.path.join(tmp, "ws")
            out = os.path.join(tmp, "out")
            agent_tmp = os.path.join(tmp, "tmp")
            for d in (ws, out, agent_tmp):
                os.makedirs(d)
            fake_stream = {"code": 0, "timed_out": False, "stopped": False, "seconds": 0.1,
                           "stderr": "", "start_error": None, "interrupted": False}
            for host_id, host in eval_hosts.HOSTS.items():
                with self.subTest(host=host_id):
                    self.assertIsInstance(host, eval_hosts.Host)
                    self.assertEqual(host.id, host_id)
                    for attr in ("label", "short", "exe"):
                        val = getattr(host, attr)
                        self.assertIsInstance(val, str)
                        self.assertTrue(val, attr)
                    for attr in ("reports_cost", "tool_events_verified", "can_judge", "install_actions"):
                        self.assertIsInstance(getattr(host, attr), bool, attr)
                    self.assertIsInstance(host.efforts, tuple)
                    for method in ("check", "sandbox_problem", "prepare", "run_agent", "judge"):
                        self.assertTrue(callable(getattr(host, method)), method)
                    self.assertIsNot(type(host).run_agent, eval_hosts.Host.run_agent)
                    ctx = eval_hosts.RunContext(
                        case={"name": "c", "prompt": "p", "max_turns": 2, "allowed_tools": ["Read"]},
                        arm="without", workspace=ws, plugin_copy=None, out_dir=out,
                        base="c-%s-1" % host_id, model=None, effort=None, timeout=30,
                        sandbox=False, temp_dir=agent_tmp, budget=run_eval.Budget(1.0),
                        plugin="demo", skills=("alpha",),
                    )
                    with mock.patch.object(eval_hosts.process, "run_streaming", return_value=fake_stream), \
                            mock.patch.object(eval_hosts.copilot, "run_copilot_polled", return_value=(None, 0.1)):
                        record = host.run_agent(ctx)
                    self.assertIsInstance(record, eval_hosts.RunRecord)
                    self.assertEqual(record.host, host_id)


class AgyFake(Fake):
    """Fake with an `agy` executable on PATH and an isolated fake home directory."""

    def setUp(self):
        super().setUp()
        path = os.path.join(self.bin, "agy")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("#!%s\nimport runpy, sys\nsys.argv = ['fake', 'agy'] + sys.argv[1:]\nrunpy.run_path(%r, run_name='__main__')\n"
                     % (sys.executable, FAKE))
        os.chmod(path, 0o755)
        self.fake_home_dir = os.path.join(self.tmp, "home")
        os.makedirs(self.fake_home_dir, exist_ok=True)
        home_patch = mock.patch.dict(os.environ, {"HOME": self.fake_home_dir, "USERPROFILE": self.fake_home_dir})
        home_patch.start()
        self.addCleanup(home_patch.stop)


@unittest.skipIf(os.name == "nt", "the fake hosts are scripts with a shebang line")
class AgyRuns(AgyFake):
    """Plan 54, Decisions 5 and 7: Antigravity CLI agent runs, plugin layout, sandbox refusal and grading."""

    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.tmp, "repo")
        fires = {"id": "fires-alpha", "type": "tool_used", "tool": "Skill",
                 "input_match": '"skill"\\s*:\\s*"(?:[\\w-]+:)?alpha"'}
        used_read = {"id": "used-read", "type": "tool_used", "tool": "Read"}
        bashy = demo_case(allowed_tools=["Read", "Write", "Bash", "Skill"])
        self.plugin = make_demo(self.repo, {
            "files": {"case": demo_case(), "code": [FILE_EXISTS, NOTES_REGEX]},
            "bashy": {"case": bashy, "code": [FILE_EXISTS]},
            "tools": {"case": demo_case(), "code": [fires, used_read]},
        })
        dump(os.path.join(self.plugin, ".claude-plugin", "plugin.json"),
             {"name": "demo", "version": "0.1.0", "description": "Demo plugin."})

    def test_with_and_without_arms_graded(self):
        self.scenario(agy={
            "with": {"transcript": "agy/skill-agy-manifest.stream.jsonl", "files": {"notes.md": "hello there\n"}},
            "without": {"transcript": "agy/ok.stream.jsonl"},
        })
        code, out, message = self.run_tool(self.plugin, "--host", "agy", "--case", "files",
                                           "--model", "gemini-4-neon-medium", "--reasoning-effort", "medium")
        self.assertEqual(code, 0, message or out)
        calls = {c["arm"]: c for c in self.calls("agy")}
        self.assertEqual(sorted(calls), ["with", "without"])
        with_call, without_call = calls["with"], calls["without"]
        self.assertIn("demo", with_call["agy_plugins"])
        self.assertIn("skills", with_call["agy_plugins"]["demo"]["listing"])
        self.assertNotIn("evals", with_call["agy_plugins"]["demo"]["listing"])
        self.assertEqual(json.loads(with_call["agy_plugins"]["demo"]["manifest"]),
                         {"name": "demo", "version": "0.1.0", "description": "Demo plugin."})
        self.assertEqual(without_call["agy_plugins"], {})
        self.assertNotIn(".agents", without_call["listing"])
        for arm, call in calls.items():
            argv = call["argv"]
            self.assertEqual(flag_value(argv, "--output-format"), "stream-json", arm)
            self.assertEqual(flag_value(argv, "--print-timeout"), "600s", arm)
            self.assertEqual(flag_value(argv, "--model"), "gemini-4-neon-medium", arm)
            self.assertEqual(flag_value(argv, "--effort"), "medium", arm)
        doc, folder = self.result(self.plugin)
        self.assertEqual((doc["host"], doc["model"], doc["reasoningEffort"]),
                         ("agy", "gemini-4-neon-medium", "medium"))
        self.assertEqual(doc["costUsd"], 0.0)
        self.assertIn("costNote", doc)
        with_run = doc["cases"][0]["arms"]["with"][0]
        without_run = doc["cases"][0]["arms"]["without"][0]
        self.assertEqual((with_run["score"], without_run["score"]), (1.0, 0.0))
        self.assertEqual(doc["cases"][0]["aggregates"], {"score": 1.0, "delta": 1.0})
        self.assertEqual((with_run["isolation"], with_run["error"], with_run["costUsd"]), ("unverified", None, None))
        self.assertEqual(with_run["usage"]["total_tokens"], 17920)
        evidence = self.evidence(folder, with_run)
        self.assertIn("banana", evidence["reply"])
        self.assertEqual([c["tool"] for c in evidence["toolCalls"]], ["read_file"], "ACTIVE+DONE deduplicated")
        self.assertNotIn(".agents", evidence["diff"])
        self.assertEqual(list(evidence["changes"]), ["notes.md"])
        without_evidence = self.evidence(folder, without_run)
        self.assertEqual(without_evidence["reply"].strip(), "ok")

    def test_empty_output_is_fatal(self):
        self.scenario(agy={"exit": 0})
        code, out, message = self.run_tool(self.plugin, "--host", "agy", "--case", "files", "--arms", "with")
        self.assertEqual(code, 0, message or out)
        doc, _ = self.result(self.plugin)
        run = doc["cases"][0]["arms"]["with"][0]
        self.assertEqual(run["error"], agy_host.AGY_EMPTY_OUTPUT_ERROR)
        self.assertEqual((run["graders"], run["score"]), ([], None))

    def test_bash_case_refused_without_no_sandbox(self):
        self.scenario(agy={"transcript": "agy/ok.stream.jsonl"})
        code, out, message = self.run_tool(self.plugin, "--host", "agy", "--case", "bashy", "--arms", "with")
        self.assertEqual(code, 1)
        self.assertIn(agy_host.AGY_SANDBOX_PROBLEM, message)
        self.assertIn("bashy", message)
        self.assertIn("--no-sandbox", message)
        self.assertEqual(self.calls(), [])
        code, out, message = self.run_tool(self.plugin, "--host", "agy", "--case", "bashy", "--arms", "with",
                                           "--no-sandbox")
        self.assertEqual(code, 0, message or out)
        self.assertNotIn("--sandbox", self.calls("agy")[0]["argv"])
        doc, _ = self.result(self.plugin)
        self.assertEqual(doc["cases"][0]["arms"]["with"][0]["sandbox"], "off")

    def test_global_plugin_refused(self):
        global_dir = os.path.join(self.fake_home_dir, ".gemini", "config", "plugins", "demo")
        os.makedirs(global_dir)
        self.scenario(agy={"transcript": "agy/ok.stream.jsonl"})
        code, out, message = self.run_tool(self.plugin, "--host", "agy", "--case", "files", "--arms", "with")
        self.assertEqual(code, 1)
        self.assertIn("demo", message)
        self.assertIn(os.path.realpath(global_dir), message)
        self.assertEqual(self.calls(), [])
        self.assertFalse(os.path.exists(os.path.join(self.plugin, "evals", "results")))

    def test_tool_used_goes_to_person(self):
        self.scenario(agy={"transcript": "agy/skill-agy-manifest.stream.jsonl"})
        code, out, message = self.run_tool(self.plugin, "--host", "agy", "--case", "tools", "--arms", "with")
        self.assertEqual(code, 0, message or out)
        doc, folder = self.result(self.plugin)
        run = doc["cases"][0]["arms"]["with"][0]
        evidence = self.evidence(folder, run)
        self.assertFalse(run["skillCallsVerified"])
        self.assertFalse(evidence["toolCallsVerified"])
        self.assertEqual(run["pendingReview"], ["fires-alpha", "used-read"])
        by = {g["id"]: g for g in run["graders"]}
        for gid in ("fires-alpha", "used-read"):
            self.assertIsNone(by[gid]["verdict"])
            self.assertEqual(by[gid]["review"], {"status": "pending", "human": None})
        self.assertEqual(evidence["graders"]["fires-alpha"]["question"], "Did Antigravity use the skill `alpha`?")


@unittest.skipIf(os.name == "nt", "the fake hosts are scripts with a shebang line")
class AgyJudge(AgyFake):
    """Plan 54, Decisions 4 and 5: `--judge-host agy`, invalid replies, and `--judge-host copilot` refusal."""

    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.tmp, "repo")
        self.plugin = make_demo(self.repo, {"judged": {"case": demo_case(), "code": [FILE_EXISTS], "llm": [VERDICT]}})

    def test_agy_judge_verdict(self):
        self.scenario(agy={"transcript": "agy/ok.stream.jsonl", "files": {"notes.md": "hello\n"}},
                      agy_judge={"file": "agy/judge.json"})
        code, out, message = self.run_tool(self.plugin, "--host", "agy", "--judge-host", "agy", "--arms", "with")
        self.assertEqual(code, 0, message or out)
        doc, folder = self.result(self.plugin)
        self.assertEqual((doc["judgeHost"], doc["judgeModel"], doc["costUsd"]), ("agy", None, 0.0))
        run = doc["cases"][0]["arms"]["with"][0]
        llm = [g for g in run["graders"] if g["id"] == "verdict"][0]
        self.assertEqual(llm["verdict"], {"explanation": "ok", "verdict": "correct"})
        self.assertIsNone(llm["error"])
        self.assertEqual(run["score"], 1.0)
        jcalls = self.calls("agy_judge")
        self.assertEqual(len(jcalls), 1)
        argv = jcalls[0]["argv"]
        self.assertEqual(flag_value(argv, "-p"), agy_host.AGY_JUDGE_PROMPT)
        self.assertEqual(flag_value(argv, "--output-format"), "json")
        self.assertIn("--json-schema", argv)
        self.assertNotIn("--model", argv)
        self.assertEqual(jcalls[0]["listing"], ["judge-input.md"])
        self.assertIn("notes.md", jcalls[0]["judge_input"])
        self.assertIn("The reply is the evidence.", jcalls[0]["judge_input"])
        # Also verify --judge-model and response-string fallback
        shutil.rmtree(os.path.join(self.plugin, "evals", "results"))
        os.remove(self.log)
        self.scenario(agy={"transcript": "agy/ok.stream.jsonl", "files": {"notes.md": "hello\n"}},
                      agy_judge={"mode": "response-string", "verdict": "incorrect"})
        code, out, message = self.run_tool(self.plugin, "--host", "agy", "--judge-host", "agy",
                                           "--judge-model", "gemini-4-carbon-medium", "--arms", "with")
        self.assertEqual(code, 0, message or out)
        doc, _ = self.result(self.plugin)
        self.assertEqual((doc["judgeHost"], doc["judgeModel"]), ("agy", "gemini-4-carbon-medium"))
        self.assertEqual(flag_value(self.calls("agy_judge")[0]["argv"], "--model"), "gemini-4-carbon-medium")
        llm = [g for g in doc["cases"][0]["arms"]["with"][0]["graders"] if g["id"] == "verdict"][0]
        self.assertEqual(llm["verdict"]["verdict"], "incorrect")

    def test_invalid_reply_is_error(self):
        bad_cases = (
            {"mode": "invalid-json"},
            {"mode": "bad-enum"},
            {"mode": "missing-explanation"},
            {"mode": "exit1"},
            {"file": "agy/ok.json"},
        )
        for spec in bad_cases:
            with self.subTest(spec=spec):
                shutil.rmtree(os.path.join(self.plugin, "evals", "results"), ignore_errors=True)
                self.scenario(agy={"transcript": "agy/ok.stream.jsonl", "files": {"notes.md": "hello\n"}},
                              agy_judge=spec)
                code, out, message = self.run_tool(self.plugin, "--host", "agy", "--judge-host", "agy", "--arms", "with")
                self.assertEqual(code, 0, message or out)
                doc, _ = self.result(self.plugin)
                run = doc["cases"][0]["arms"]["with"][0]
                llm = [g for g in run["graders"] if g["id"] == "verdict"][0]
                self.assertIsNone(llm["verdict"])
                self.assertTrue(llm["error"], spec)
                self.assertEqual(run["pendingReview"], [])
                self.assertEqual(run["score"], 1.0, "an errored judge is never scored as incorrect")

    def test_copilot_cannot_judge(self):
        self.scenario(agy={"transcript": "agy/ok.stream.jsonl"})
        code, out, message = self.run_tool(self.plugin, "--host", "agy", "--judge-host", "copilot", "--arms", "with")
        self.assertEqual(code, 1)
        self.assertIn("cannot run as the LLM judge", message)
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main(verbosity=1)
