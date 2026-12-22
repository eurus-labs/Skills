#!/usr/bin/env python3
"""The eval board must tie every case to the skills it tests, and never trust a score it should not.

tools/build_eval_board.py reads the eval cases and the git-ignored `aggregate-result.json`
files of local runs. The first real run of this repository's evals stopped on a failed sign-in
and still printed a score of 1.00 for a case whose agent never started; a board that showed that
as a pass would mislead more than no board.

    python3 tests/test_eval_board.py
"""

import contextlib
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import build_eval_board as board  # noqa: E402


def result(cases, partial=False, reason=None):
    return {"schemaVersion": 1, "partial": partial, "partialReason": reason, "cases": cases}


def case(name, score, delta=None, errors=(), skipped=False):
    runs = [{"error": e, "skippedPaidGraders": skipped} for e in errors] or [{"error": None, "skippedPaidGraders": skipped}]
    agg = {"score": score}
    if delta is not None:
        agg["delta"] = delta
    return {"name": name, "aggregates": agg, "arms": {"with": runs}}


class Catalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plugins = {p["name"]: p for p in board.catalog()}

    def test_every_case_belongs_to_a_skill_of_its_plugin(self):
        for plugin in self.plugins.values():
            names = {s[0] for s in plugin["skills"]}
            for c in plugin["cases"]:
                self.assertTrue(c["skills"], c["name"])
                self.assertLessEqual(set(c["skills"]), names, c["name"])

    def test_a_should_fire_case_names_its_skill(self):
        fires = [c for c in self.plugins["verification"]["cases"] if c["name"] == "verify-change-pr-vs-issue"][0]
        self.assertEqual(fires["fires"], ["verify"])
        self.assertIn("setup-verification", fires["skills"], "its quiet grader ties it to the sibling skill too")

    def test_a_none_case_keeps_every_named_skill_quiet(self):
        none = [c for c in self.plugins["verification"]["cases"] if c["name"] == "none-implement-feature"][0]
        self.assertEqual(none["fires"], [])
        self.assertEqual(sorted(none["skills"]), ["setup-verification", "verify"])

    def test_behavior_cases_are_tied_to_the_skill_they_run(self):
        behavior = [c for c in self.plugins["verification"]["cases"] if c["kind"] == "behavior"]
        self.assertTrue(behavior)
        for c in behavior:
            self.assertEqual(len(c["fires"]), 1, c["name"])

    def test_a_tool_grader_keeps_the_input_it_restricts(self):
        case_ = [c for c in self.plugins["verification"]["cases"]
                 if c["name"] == "verify-change-runs-skipped-tests"][0]
        tree = [g for g in case_["graders"] if g["name"] == "tree-preserved"][0]
        self.assertEqual(tree["tool"], "Bash")
        self.assertIn("stash", tree["match"])

    def test_a_migrated_plugin_takes_its_cases_from_the_json(self):
        cases = self.plugins["testing"]["cases"]
        on_disk = 0
        for path in glob.glob(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                           "plugins", "testing", "evals", "*", "cases.json")):
            with open(path, encoding="utf-8") as fh:
                on_disk += len(json.load(fh)["cases"])
        self.assertEqual(len(cases), on_disk)
        kinds = [c["kind"] for c in cases]
        self.assertEqual(kinds, sorted(kinds, key=lambda k: k != "behavior"), "behavior first")
        self.assertEqual(set(kinds), {"behavior", "trigger"})
        names = [c["name"] for c in cases if c["kind"] == "trigger"]
        self.assertEqual(names[:2], ["debug-failing-test-ci-only", "debug-failing-test-intermittent"])
        fires = [c for c in cases if c["name"] == "write-tests-no-tests-yet"][0]
        self.assertEqual((fires["fires"], fires["quiet"]), (["write-tests"], ["debug-failing-test", "review-tests"]))
        self.assertEqual(fires["prompt"], "This module has no tests at all. Can you write a test suite for it?")
        self.assertEqual([g["name"] for g in fires["graders"]],
                         ["fires-write-tests", "quiet-debug-failing-test", "quiet-review-tests"])
        quiet = fires["graders"][1]
        self.assertEqual((quiet["type"], quiet["tool"], quiet["skill"], quiet["min"], quiet["max"]),
                         ("tool_used", "Skill", "debug-failing-test", 0, 0))
        behavior = [c for c in cases if c["name"] == "debug-failing-test-blames-the-test"][0]
        llm = [g for g in behavior["graders"] if g["type"] == "llm"][0]
        self.assertTrue(llm["rubric"].startswith("PASS if all of these hold:\n- "), llm["rubric"])
        self.assertIn("\nFAIL if any of these holds:\n- ", llm["rubric"])
        self.assertTrue(all(g["rubric"] == "" for g in behavior["graders"] if g["type"] != "llm"))

    def test_the_catalog_rubric_text_lists_the_conditions(self):
        text = board.rubric_text({"context": "The text is a page.", "pass_all": ["it has a flow.", "it has refs."],
                                  "fail_any": ["a step has no reference."]})
        self.assertEqual(text, "The text is a page.\nPASS if all of these hold:\n- it has a flow.\n- it has refs."
                               "\nFAIL if any of these holds:\n- a step has no reference.")
        self.assertEqual(board.rubric_text({"pass_all": ["x."], "fail_any": []}), "PASS if all of these hold:\n- x.")
        self.assertEqual(board.rubric_text({"correct": "PASS if a.", "incorrect": "FAIL if b."}), "PASS if a.\nFAIL if b.",
                         "the old two-text shape still reads")

    def test_plugins_carry_their_version_and_skills_their_last_change(self):
        plugin = self.plugins["verification"]
        self.assertRegex(plugin["version"], r"^\d+\.\d+\.\d+$")
        for name, _, changed in plugin["skills"]:
            self.assertIsInstance(changed, int, "%s: no git time; the 'changed since last run' status needs it" % name)

    def test_a_run_time_comes_from_its_results_folder(self):
        self.assertEqual(board.stamp_time("copilot-2026-11-14T07-38-16Z"), 1794641896)
        self.assertEqual(board.stamp_time("2026-11-14T07-38-16-539Z"), 1794641896)
        self.assertIsNone(board.stamp_time("sample", None))

    def test_plugins_without_evals_are_listed_with_their_skills(self):
        # Every plugin of this repository has evals now, so a plugin without any is built here.
        with tempfile.TemporaryDirectory() as repo:
            plugin_dir = os.path.join(repo, "plugins", "bare")
            os.makedirs(os.path.join(plugin_dir, ".github", "plugin"))
            os.makedirs(os.path.join(plugin_dir, "skills", "only-skill"))
            with open(os.path.join(plugin_dir, ".github", "plugin", "plugin.json"), "w") as fh:
                json.dump({"name": "bare", "version": "0.1.0", "skills": ["./skills/only-skill/"]}, fh)
            with open(os.path.join(plugin_dir, "skills", "only-skill", "SKILL.md"), "w") as fh:
                fh.write("---\nname: only-skill\ndescription: A skill with no evals.\n---\n")
            bare = {p["name"]: p for p in board.catalog(repo)}["bare"]
        self.assertEqual(bare["cases"], [])
        self.assertIn("only-skill", [s[0] for s in bare["skills"]])


class Results(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, stamp, doc):
        folder = os.path.join(self.tmp.name, stamp)
        os.makedirs(folder)
        path = os.path.join(folder, "aggregate-result.json")
        with open(path, "w") as fh:
            json.dump(doc, fh)
        return path

    def test_reads_score_delta_and_orders_newest_first(self):
        old = self.write("2026-11-01T00-00-00Z", result([case("a", 0.5, 0.1)]))
        new = self.write("2026-11-02T00-00-00Z", result([case("a", 0.9, 0.4)]))
        runs = board.load_results([("p", old), ("p", new)])["p/a"]
        self.assertEqual([r["score"] for r in runs], [0.9, 0.5])
        self.assertEqual(runs[0]["delta"], 0.4)
        self.assertTrue(board.trusted(runs[0]))

    def test_the_failed_sign_in_run_is_never_trusted(self):
        # The real second run: score 1.00, the run ended "Not logged in", the suite stopped.
        path = self.write("2026-11-12T15-22-41-539Z", result(
            [case("none-implement-feature", 1.0, errors=["exit 1: Not logged in · Please run /login"])],
            partial=True, reason="auth_failed"))
        run = board.load_results([("verification", path)])["verification/none-implement-feature"][0]
        self.assertFalse(board.trusted(run))
        self.assertEqual(run["partialReason"], "auth_failed")

    def test_an_errored_run_or_skipped_judges_are_not_trusted(self):
        a = self.write("s1", result([case("x", 1.0, errors=["timed out after 300s"])]))
        b = self.write("s2", result([case("y", 1.0, skipped=True)]))
        loaded = board.load_results([("p", a), ("p", b)])
        self.assertFalse(board.trusted(loaded["p/x"][0]))
        self.assertFalse(board.trusted(loaded["p/y"][0]))

    def test_the_same_case_name_in_two_plugins_keeps_two_histories(self):
        # none-implement-feature exists in both testing and verification.
        root = os.path.join(self.tmp.name, "repo")
        paths = []
        for plugin, score in (("testing", 0.2), ("verification", 0.9)):
            folder = os.path.join(root, "plugins", plugin, "evals", "results", "2026-11-13T00-00-00Z")
            os.makedirs(folder)
            path = os.path.join(folder, "aggregate-result.json")
            with open(path, "w") as fh:
                json.dump(result([case("none-implement-feature", score)]), fh)
            paths.append(path)
        loaded = board.load_results(paths)
        self.assertEqual(loaded["testing/none-implement-feature"][0]["score"], 0.2)
        self.assertEqual(loaded["verification/none-implement-feature"][0]["score"], 0.9)

    def test_a_result_outside_results_takes_its_plugin_from_the_suite_or_is_skipped(self):
        named = self.write("named", dict(result([case("a", 1.0)]), suite={"plugins": [{"name": "docs"}]}))
        unnamed = self.write("unnamed", result([case("b", 1.0)]))
        loaded = board.load_results([named, unnamed])
        self.assertIn("docs/a", loaded)
        self.assertEqual([k for k in loaded if k.endswith("/b")], [])

    def test_each_run_carries_its_host(self):
        claude = self.write("c1", result([case("a", 0.9)]))
        copilot = self.write("p1", dict(result([case("a", 0.4)]), host="copilot"))
        runs = board.load_results([("p", claude), ("p", copilot)])["p/a"]
        self.assertEqual(sorted(r["host"] for r in runs), ["claude", "copilot"])

    def put(self, repo, folder, plugin, stamp, doc):
        run = os.path.join(repo, "plugins", plugin, "evals", folder, stamp)
        os.makedirs(run)
        path = os.path.join(run, "aggregate-result.json")
        with open(path, "w") as fh:
            json.dump(doc, fh)
        return path

    def test_result_files_lists_results_and_archive_and_counts_a_run_in_both_once(self):
        repo = os.path.join(self.tmp.name, "repo2")
        local = self.put(repo, "results", "docs", "2026-11-01T00-00-00Z", result([case("a", 0.1)]))
        both_local = self.put(repo, "results", "docs", "2026-11-02T00-00-00Z", result([case("a", 0.2)]))
        both_archived = self.put(repo, "archive", "docs", "2026-11-02T00-00-00Z", result([case("a", 0.3)]))
        archived = self.put(repo, "archive", "testing", "2026-11-03T00-00-00Z", result([case("a", 0.4)]))
        # The same timestamp under another plugin is another run.
        other = self.put(repo, "results", "testing", "2026-11-02T00-00-00Z", result([case("a", 0.5)]))
        files = board.result_files(repo)
        self.assertEqual(sorted(files), sorted([local, both_archived, archived, other]))
        self.assertNotIn(both_local, files, "the archived copy wins")
        loaded = board.load_results(files)
        self.assertEqual([r["score"] for r in loaded["docs/a"]], [0.3, 0.1])
        self.assertEqual([r["archived"] for r in loaded["docs/a"]], [True, False])
        self.assertEqual(loaded["testing/a"][0]["score"], 0.4, "plugin_of reads archive/ too")
        self.assertEqual(len(loaded["testing/a"]), 2)

    def test_an_archived_run_says_its_transcript_is_not_archived(self):
        repo = os.path.join(self.tmp.name, "repo3")
        self.put(repo, "archive", "docs", "2026-11-03T00-00-00Z", result([case("a", 0.4)]))
        page = board.board([], board.load_results(board.result_files(repo)))
        self.assertIn('"archived": true', page)
        self.assertIn("transcript not archived", page)
        self.assertIn("transcript không được lưu", page)

    def test_a_file_that_is_not_a_result_is_skipped(self):
        bad = os.path.join(self.tmp.name, "other.json")
        with open(bad, "w") as fh:
            fh.write('{"hello": 1}')
        self.assertEqual(board.load_results([bad]), {})


def graded_run(pending=(), errors=(), done_unknown=False, runner="run_eval", without_error=None):
    graders = [{"id": "g", "kind": "code", "verdict": {"verdict": "correct", "evidence": "e"}, "error": None, "review": None}]
    if done_unknown:
        graders.append({"id": "v", "kind": "llm", "verdict": None, "error": None,
                        "review": {"status": "done", "human": {"verdict": "unknown", "explanation": "?", "reviewer": "p"}}})
    for e in errors:
        graders.append({"id": "bad", "kind": "llm", "verdict": None, "error": e, "review": None})
    run = {"run": 1, "score": 1.0, "error": None, "graders": graders, "pendingReview": list(pending)}
    doc = {"schemaVersion": 1, "runner": runner, "partial": False, "partialReason": None,
           "cases": [{"name": "c", "aggregates": {"score": 1.0},
                      "arms": {"with": [run], "without": [{"run": 1, "score": 0.5, "error": without_error, "graders": [],
                                                           "pendingReview": []}]}}]}
    return doc


class Summary(unittest.TestCase):
    def summary(self, *extra):
        out = tempfile.TemporaryDirectory()
        self.addCleanup(out.cleanup)
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            board.main(["--out", os.path.join(out.name, "board.html")] + list(extra))
        return buffer.getvalue()

    def test_a_result_for_a_case_that_does_not_exist_is_ignored_and_counted(self):
        before = self.summary()
        trusted_before = int(re.search(r"(\d+) case\(s\) with a trusted score", before).group(1))
        ignored_before = re.search(r"(\d+) result\(s\) for cases that no longer exist were ignored", before)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "aggregate-result.json")
        with open(path, "w") as fh:
            json.dump(result([case("no-such-case-anywhere", 0.9, 0.2)]), fh)
        after = self.summary("--results", "testing=" + path)
        self.assertEqual(int(re.search(r"(\d+) case\(s\) with a trusted score", after).group(1)), trusted_before)
        ignored_after = re.search(r"(\d+) result\(s\) for cases that no longer exist were ignored", after)
        self.assertEqual(int(ignored_after.group(1)), (int(ignored_before.group(1)) if ignored_before else 0) + 1)

    def test_score_counts_counts_only_defined_cases(self):
        plugins = [{"name": "p", "cases": [{"name": "a"}, {"name": "b"}]}]
        good = {"stamp": "s", "score": 1.0, "partial": False, "errors": [], "skippedPaid": False}
        results = {"p/a": [good], "p/b": [dict(good, score=None)], "p/gone": [good], "q/a": [good]}
        self.assertEqual(board.score_counts(plugins, results), (1, 2))


class OldResults(unittest.TestCase):
    """Results written by the removed runners still load, with today's trust rules (plan 34, Decision 6)."""

    def load(self, doc, name):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        folder = os.path.join(tmp, "plugins", "demo", "evals", "archive", name)
        os.makedirs(folder)
        with open(os.path.join(folder, "aggregate-result.json"), "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        return board.load_results(board.result_files(tmp))["demo/c"][0]

    def old(self, **extra):
        doc = graded_run(runner=None, without_error="timed out after 300s")
        doc.pop("runner")
        doc.update(extra)
        return doc

    def test_a_claude_plugin_eval_result_has_no_host_and_counts_the_with_arm_only(self):
        run = self.load(self.old(), "2026-11-12T00-00-00Z")
        self.assertEqual(run["host"], "claude")
        self.assertEqual(run["errors"], [], "an error in the without arm does not count for an old result")
        self.assertTrue(board.trusted(run))

    def test_a_copilot_script_result_keeps_its_host_and_the_same_rule(self):
        run = self.load(self.old(host="copilot"), "copilot-2026-11-14T07-38-16Z")
        self.assertEqual(run["host"], "copilot")
        self.assertEqual(run["errors"], [])
        self.assertTrue(board.trusted(run))

    def test_a_run_eval_result_counts_both_arms(self):
        doc = graded_run(without_error="timed out after 300s")
        run = self.load(doc, "claude-2026-12-06T10-00-00Z")
        self.assertEqual(run["errors"], ["timed out after 300s"])
        self.assertFalse(board.trusted(run))

    def test_an_old_partial_result_is_never_trusted(self):
        run = self.load(self.old(partial=True, partialReason="auth_failed"), "2026-11-12T15-22-41-539Z")
        self.assertFalse(board.trusted(run))


class PendingReview(unittest.TestCase):
    def load(self, doc):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        folder = os.path.join(tmp, "plugins", "demo", "evals", "results", "claude-2026-12-06T10-00-00Z")
        os.makedirs(folder)
        with open(os.path.join(folder, "aggregate-result.json"), "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        return board.load_results(board.result_files(tmp))["demo/c"][0]

    def test_a_run_waiting_for_a_person_is_counted_and_never_trusted(self):
        run = self.load(graded_run(pending=("v", "w")))
        self.assertEqual(run["pending"], 2)
        self.assertEqual(run["score"], 1.0)
        self.assertFalse(board.trusted(run))
        self.assertTrue(board.trusted(dict(run, pending=0)))
        self.assertEqual(self.load(graded_run())["pending"], 0)
        self.assertTrue(board.trusted(self.load(graded_run())))

    def test_a_run_without_the_field_is_as_trusted_as_before(self):
        run = {"score": 0.5, "partial": False, "errors": [], "skippedPaid": False}
        self.assertTrue(board.trusted(run))

    def test_a_grader_error_and_a_persons_unknown_make_the_run_untrusted(self):
        errors = self.load(graded_run(errors=("the judge timed out",)))["errors"]
        self.assertEqual(errors, ["grader bad: the judge timed out"])
        self.assertFalse(board.trusted(self.load(graded_run(errors=("boom",)))))
        run = self.load(graded_run(done_unknown=True))
        self.assertEqual(run["errors"], ["grader v: a person answered unknown"])
        self.assertFalse(board.trusted(run))

    def test_the_without_arm_counts_for_a_run_eval_result_only(self):
        self.assertFalse(board.trusted(self.load(graded_run(without_error="the without arm loaded the plugin"))))
        self.assertTrue(board.trusted(self.load(graded_run(runner=None, without_error="x"))),
                        "`claude plugin eval` results keep counting the with arm only")


class Page(unittest.TestCase):
    def test_page_embeds_the_data_safely_and_has_both_languages(self):
        plugins = [{"name": "p", "skills": [["s", "Does </script> things."]],
                    "cases": [{"name": "c", "kind": "trigger", "description": "d", "prompt": "<b>",
                               "graders": [], "fires": ["s"], "quiet": [], "skills": ["s"]}]}]
        page = board.board(plugins, {})
        self.assertEqual(page.count("</script>"), 1)
        self.assertIn("const r = h[0],", page, "the badge shows the newest run, trusted or not")
        self.assertNotIn("scorePill(c.name)", page, "results are keyed by plugin and case, never case alone")
        self.assertIn('data-lang="en"', page)
        self.assertIn('data-lang="vi"', page)
        self.assertNotIn("__DATA__", page)
        # No resource outside the page is loaded or linked. The marketplace source is the one URL the page may hold,
        # as the text of a command to run, so exactly that value is taken out before the check.
        self.assertNotRegex(page.replace(board.GITHUB_SOURCE, ""), r"https?://(?!www\.w3\.org)")

    def test_any_other_url_on_the_page_still_fails_the_guard(self):
        page = board.board([], {}).replace("<title>", "<title>https://elsewhere.example/x ", 1)
        self.assertRegex(page.replace(board.GITHUB_SOURCE, ""), r"https?://(?!www\.w3\.org)")

    def test_the_marketplace_add_command_is_built_from_the_one_source_constant(self):
        source = "https://source.test/some-team/some-repo.git"
        original = board.GITHUB_SOURCE
        board.GITHUB_SOURCE = source
        try:
            page = board.board([], {})
        finally:
            board.GITHUB_SOURCE = original
        self.assertIn('plugin marketplace add ${source === "checkout" ? "<this checkout>" : "%s"}' % source, page)
        self.assertNotIn('"%s"}' % original, page.replace(source, ""))
        self.assertIn('plugin marketplace add ${source === "checkout" ? "<this checkout>" : "%s"}' % original,
                      board.board([], {}))

    def test_skills_and_their_cases_share_one_evals_tab(self):
        page = board.board([], {})
        self.assertEqual(sorted(set(__import__("re").findall(r'data-tab="([a-z]+)"', page))), ["evals", "install", "review"])
        self.assertEqual(sorted(set(__import__("re").findall(r'data-view="([a-z]+)"', page))), ["evals", "install", "review", "run"])
        self.assertIn("data-expand=", page, "a skill row opens to its cases")
        self.assertIn('runFormFor(keyOf(c), c.name, t("runCase"))', page, "the case panel has the case's run form")
        self.assertIn('t("runAllOf")', page, "and the skill can run all its cases")
        # A case shared by two open skills has two forms; every read must take the form that was used.
        self.assertIn('formOf(k, go.closest("form"))', page)
        self.assertNotRegex(page, r"formOf\(\w+\)", "a bare formOf(k) reads the first copy on the page")

    def test_the_redesign_keeps_its_decisions(self):
        page = board.board([], {})
        # Hosts are data: one list, embedded in the page and read by the server.
        self.assertIn('"hosts": [{"id": "copilot"', page)
        self.assertEqual([h["id"] for h in board.HOSTS], ["copilot", "claude", "agy"])
        self.assertNotIn('const HOSTS = ["', page, "the page has no host list of its own")
        # Search and the status filters.
        self.assertIn('id="q"', page)
        for f in ("all", "notrun", "noevals"):
            self.assertIn('["%s", "f' % f, page)
        # Grading buttons are tinted and carry an icon, so colour is not the only cue.
        for c, icon in (("y", "✓"), ("n", "✕"), ("s", "→")):
            self.assertIn('b("%s", "%s"' % (c, icon), page)
        # Install: one platform at a time, fixed action slots, a fix for a host that is not on PATH.
        self.assertIn('data-platform=', page)
        self.assertIn('class="btn ghost small hold"', page, "an empty second slot keeps its width")
        self.assertIn('t("fixPath")', page)
        # Graders are tagged by kind in the case panel.
        self.assertIn('tool_used: "tool", llm: "llm", regex: "regex"', page)

    def test_polling_keeps_focus_and_a_finished_job_stays_reachable(self):
        page = board.board([], {})
        # Redrawing the question card every second would drop the keyboard focus on the answer buttons.
        self.assertIn('setHTML($("runside"), card', page)
        self.assertIn('setHTML($("runhead"), `<h2>', page)
        self.assertNotIn('$("runside").innerHTML', page)
        # A job that ended before its output was opened keeps its chip and, for installs, its notice.
        self.assertIn('(j.status !== "running" && JOB.seen)', page)
        self.assertIn('(j.status === "running" || !JOB.seen)', page)

    def test_only_the_served_page_polls_for_results(self):
        static = board.board([], {})
        self.assertIn("const SERVER = null;", static)
        # The poll starts only inside the SERVER guard.
        self.assertRegex(static, r"if \(SERVER\) \{[^\n]*LIVE\.timer = setTimeout\(checkResults, 5000\)")
        self.assertEqual(static.count("setTimeout(checkResults, 5000)"), 2, "the guarded start and the next tick only")
        served = board.board([], {}, {"token": "t", "signature": "abc123"})
        self.assertIn('const SERVER = {"token": "t", "signature": "abc123"};', served)
        self.assertIn('document.visibilityState === "visible"', served)
        self.assertNotIn("location.reload", served)


HARNESS = """
const els = {};
const mk = () => ({innerHTML:"", textContent:"", hidden:false, style:{}, dataset:{}, setAttribute(){}, addEventListener(){},
  closest(){return null}, querySelector(){return null}, querySelectorAll(){return []}});
global.document = {getElementById: id => els[id] || (els[id] = mk()), querySelectorAll: () => [], addEventListener(t, f){ if (t === "click") global.clickHandler = f; }, documentElement:{dataset:{}}};
global.window = {scrollTo(){}};
global.localStorage = {getItem(){return null}, setItem(){}};
/* /api/installed answers with SERVER_INSTALLED, a copy of what the host has now; /api/install records its body and
   answers INSTALL_REPLY. Anything else never answers. */
global.POSTS = []; global.SERVER_INSTALLED = {}; global.INSTALL_REPLY = {ok: true, data: {}};
global.fetch = (path, opts) => {
  const reply = (ok, data) => Promise.resolve({ok, statusText: "error", json: () => Promise.resolve(data)});
  if (path === "/api/installed") return reply(true, JSON.parse(JSON.stringify(global.SERVER_INSTALLED)));
  if (path === "/api/install") { global.POSTS.push(JSON.parse(opts.body)); return reply(INSTALL_REPLY.ok, INSTALL_REPLY.data); }
  return new Promise(() => {});
};
"""
LISTING = """
;INSTALLED = {copilot:{available:true, marketplace:"x", plugins:{reasoning:{version:"0.2.2", enabled:false},
  review:{version:"0.3.0", enabled:true}, "code-review":{version:"0.2.0", enabled:true}}},
  claude:{available:true, marketplace:"x", plugins:{}}};
const ORIG = JSON.parse(JSON.stringify(INSTALLED));
global.SERVER_INSTALLED = JSON.parse(JSON.stringify(INSTALLED));
state.platform = "copilot"; installTab();
const pick = {"[data-install]": {dataset: {install: "uninstall", host: "copilot", allinstalled: "1"}}};
const click = (action, extra, host) => global.clickHandler({target: {closest: sel => sel === "[data-install]" ? {dataset: Object.assign({install: action, host: host || "copilot"}, extra)} : null}});
const go = () => global.clickHandler({target: {closest: sel => sel === "[data-installgo]" ? {} : null}});
const copy = o => JSON.parse(JSON.stringify(o));
global.clickHandler({target: {closest: sel => pick[sel] || null}}).then(async () => {
const out = {all: state.installing, body: els.installbody.innerHTML, confirm: commandText("copilot", "enable", ["reasoning"]),
  confirmClaude: commandText("claude", "enable", ["reasoning"]), uninstall: commandText("copilot", "uninstall", ["code-review"])};
out.installAllText = commandText("copilot", "install-all");
out.removeText = commandText("copilot", "marketplace-remove");
await click("install-all");
out.installAll = state.installing; out.installAllConfirm = els.installconfirm.innerHTML;
/* Confirming sends the steps that were shown, and no plugin list. */
await go(); out.installPost = POSTS.pop();
/* The host changed after the page last read it: the confirmation re-reads first and shows the new list. */
const fresh = copy(global.SERVER_INSTALLED); fresh.copilot.plugins.docs = {version:"1", enabled:true}; global.SERVER_INSTALLED = fresh;
await click("install-all"); out.reread = state.installing; out.rereadConfirm = els.installconfirm.innerHTML;
/* Everything done between the read and the click: nothing to confirm, so no confirmation opens. */
fresh.copilot.plugins.reasoning.enabled = true; await click("install-all"); out.nothingLeft = state.installing;
/* The server refuses a list that is no longer its own: the page shows the message and the new list. */
global.SERVER_INSTALLED = copy(ORIG); global.SERVER_INSTALLED.copilot.plugins.reasoning.enabled = false;
await click("install-all"); out.beforeStale = state.installing;
global.SERVER_INSTALLED.copilot.plugins.docs = {version:"1", enabled:true};
INSTALL_REPLY = {ok: false, data: {error: "the installed plugins changed since this page showed them; review the new list and confirm again"}};
await go(); out.stalePost = POSTS.pop(); out.afterStale = state.installing; out.staleLog = JOB.last.log; INSTALL_REPLY = {ok: true, data: {}};
global.SERVER_INSTALLED = copy(ORIG);
await click("marketplace-remove");
out.remove = state.installing; out.removeConfirm = els.installconfirm.innerHTML;
await go(); out.removePost = POSTS.pop();
/* A host whose listing failed, and Claude Code plugins at project scope: nothing to confirm, and the reason is shown. */
JOB.last = null;
global.SERVER_INSTALLED = copy(ORIG); global.SERVER_INSTALLED.copilot.error = "plugin list failed";
await click("install-all"); out.errorInstall = state.installing; out.errorLog = JOB.last && JOB.last.log;
await click("marketplace-remove"); out.errorRemove = state.installing;
global.SERVER_INSTALLED = copy(ORIG);
global.SERVER_INSTALLED.claude.plugins = {docs:{version:"1", enabled:true}, review:{version:"1", enabled:true}};
global.SERVER_INSTALLED.claude.scoped = [{name:"docs", scope:"project", projectPath:"/work/app"}];
JOB.last = null; await click("marketplace-remove", {}, "claude"); out.scopedRemove = state.installing; out.scopedLog = JOB.last && JOB.last.log;
await click("install-all", {}, "claude"); out.scopedInstall = state.installing;
global.SERVER_INSTALLED = copy(ORIG); await loadInstalled();
/* Everything installed and enabled: Install all is disabled. Not registered: both are, and Remove is hidden. */
INSTALLED.copilot.plugins = {reasoning:{version:"1", enabled:true}, review:{version:"1", enabled:true}, docs:{version:"1", enabled:true}};
installTab(); out.doneBody = els.installbody.innerHTML;
INSTALLED.copilot.marketplace = null; installTab(); out.unregisteredBody = els.installbody.innerHTML;
console.log(JSON.stringify(out));
process.exit(0); /* the page's 5-second results timer would keep node alive */
});
"""


LIVE_HARNESS = """
const els = {};
const mk = () => ({innerHTML:"", textContent:"", hidden:false, style:{}, dataset:{}, scrollTop:0, setAttribute(){}, addEventListener(){},
  closest(){return null}, querySelector(){return null}, querySelectorAll(){return []}});
const forms = [];
global.CSS = {escape: s => s};
global.FormData = class { constructor(el){ this.f = el.fields; } entries(){ return Object.entries(this.f); } };
global.document = {getElementById: id => els[id] || (els[id] = mk()), querySelectorAll: sel => sel === "form[data-run]" ? forms : [],
  querySelector: () => null, addEventListener(t, f){ global["on_" + t] = f; }, documentElement:{dataset:{}}, activeElement:null, visibilityState:"visible"};
global.window = {scrollTo(){}};
global.localStorage = {getItem(){return null}, setItem(){}};
const calls = [];
let sig = "s1", down = false, hold = null;
const newData = () => Object.assign({}, DATA, {results: {"p/c": [{score: 1, host: "claude", stamp: "x", errors: [], partial: false, skippedPaid: false}]}});
global.fetch = async url => {
  calls.push(url);
  if (down) throw new Error("connection lost");
  if (url === "/api/state" && hold) await hold;
  const body = url === "/api/results" ? {signature: sig, count: 1} : url === "/api/state" ? newData() : {status: "idle"};
  return {ok: true, json: async () => body};
};
"""
LIVE_CHECKS = """
;(async () => {
  const out = {};
  const fetched = what => calls.filter(u => u === what).length;
  await new Promise(r => setTimeout(r, 20));
  clearTimeout(LIVE.timer);
  const plugin = {dataset: {pluginNav: "p"}};
  await global.on_click({target: {closest: selector => selector === "[data-plugin-nav]" ? plugin : null}});
  calls.length = 0;
  await checkResults(); clearTimeout(LIVE.timer);
  out.sameSignature = fetched("/api/state");
  /* A new result while the user types: the redraw waits, then runs once focus leaves. */
  sig = "s2"; document.activeElement = {tagName: "INPUT", closest: () => null, hasAttribute: () => false};
  await checkResults(); clearTimeout(LIVE.timer);
  out.whileTyping = fetched("/api/state"); out.pendingWhileTyping = LIVE.pending;
  forms.push({dataset: {run: "p/c"}, fields: {host: "claude", arms: "with", model: "m1", effort: "high", cost: "3"}});
  state.expanded.add("skill:p/s"); state.q = "g"; state.selected = {case: "p/c", skill: "skill:p/s"};
  document.activeElement = null;
  await checkResults(); clearTimeout(LIVE.timer);
  out.afterFocusLeaves = fetched("/api/state"); out.sig = LIVE.sig; out.pending = LIVE.pending;
  out.results = Object.keys(DATA.results); out.list = els.skilllist.innerHTML;
  out.plugin = state.plugin; out.hero = els["hero-title"].textContent; out.stats = els.stats.innerHTML;
  out.form = state.form["p/c"]; out.expanded = [...state.expanded]; out.q = state.q; out.selected = state.selected; out.view = state.view;
  /* Focus entering a field while /api/state is in flight: no redraw, still pending, fresh fetch next tick. */
  sig = "s5"; els.skilllist.innerHTML = "MARK"; calls.length = 0;
  let release; hold = new Promise(r => { release = r; });
  const inflight = checkResults(); clearTimeout(LIVE.timer);
  await new Promise(r => setTimeout(r, 20));
  document.activeElement = {tagName: "INPUT", closest: () => null, hasAttribute: () => false};
  release(); await inflight; clearTimeout(LIVE.timer);
  out.raceRedrawn = els.skilllist.innerHTML !== "MARK"; out.racePending = LIVE.pending; out.raceSig = LIVE.sig;
  document.activeElement = null; hold = null; calls.length = 0;
  await checkResults(); clearTimeout(LIVE.timer);
  out.raceAfterBlur = els.skilllist.innerHTML !== "MARK"; out.raceSigAfter = LIVE.sig; out.racePendingAfter = LIVE.pending;
  out.raceStateFetches = fetched("/api/state");
  /* A hidden page does not poll. */
  calls.length = 0; document.visibilityState = "hidden"; sig = "s3";
  await checkResults(); clearTimeout(LIVE.timer);
  out.hidden = calls.length;
  /* Becoming visible checks at once. */
  document.visibilityState = "visible"; global.on_visibilitychange(); await new Promise(r => setTimeout(r, 20)); clearTimeout(LIVE.timer);
  out.onVisible = LIVE.sig;
  /* A lost connection is silent and never opens the Run view. */
  down = true; sig = "s4";
  await checkResults(); clearTimeout(LIVE.timer);
  out.viewAfterFailure = state.view; out.sigAfterFailure = LIVE.sig; out.busyAfterFailure = LIVE.busy;
  console.log(JSON.stringify(out)); process.exit(0);
})();
"""


class LiveResults(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is needed to run the page script")
    def test_the_page_redraws_on_a_new_signature_and_keeps_what_is_open(self):
        plugins = [{"name": "p", "version": "0.1.0", "skills": [["s", "g"]],
                    "cases": [{"name": "c", "kind": "trigger", "description": "d", "prompt": "x", "graders": [],
                               "fires": ["s"], "quiet": [], "skills": ["s"]}]},
                   {"name": "other", "version": "0.1.0", "skills": [["other-skill", "g"]], "cases": []}]
        page = board.board(plugins, {}, {"token": "t", "signature": "s1"})
        script = page[page.index("<script>") + len("<script>"):page.rindex("</script>")]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "page.js")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(LIVE_HARNESS + script + LIVE_CHECKS)
            out = subprocess.run(["node", path], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(got["sameSignature"], 0, "an unchanged signature fetches no state")
        self.assertEqual(got["whileTyping"], 0, "focus in an input defers the redraw")
        self.assertTrue(got["pendingWhileTyping"])
        self.assertEqual(got["afterFocusLeaves"], 1, "the redraw runs once focus has left")
        self.assertEqual((got["sig"], got["pending"]), ("s2", False))
        self.assertEqual(got["results"], ["p/c"], "the new result is in the page data")
        self.assertEqual((got["plugin"], got["hero"]), ("p", "p"))
        self.assertIn("<b>1 / 1</b>", got["stats"])
        self.assertIn("1.00", got["list"], "the open skill is drawn again with the new score")
        self.assertNotIn("other-skill", got["list"], "the live redraw stays scoped to the selected plugin")
        self.assertEqual(got["form"], {"host": "claude", "arms": "with", "model": "m1", "effort": "high", "cost": "3"},
                         "an open run form's values are kept for the redraw")
        self.assertEqual(got["expanded"], ["skill:p/s"])
        self.assertEqual(got["q"], "g")
        self.assertEqual(got["selected"], {"case": "p/c", "skill": "skill:p/s"})
        self.assertEqual(got["view"], "evals")
        self.assertFalse(got["raceRedrawn"], "focus that arrives while the state loads blocks the redraw")
        self.assertTrue(got["racePending"])
        self.assertEqual(got["raceSig"], "s2", "the signature is not taken until the redraw runs")
        self.assertTrue(got["raceAfterBlur"], "the next tick after focus leaves redraws")
        self.assertEqual((got["raceSigAfter"], got["racePendingAfter"], got["raceStateFetches"]), ("s5", False, 1))
        self.assertEqual(got["hidden"], 0, "a hidden page makes no request")
        self.assertEqual(got["onVisible"], "s3", "becoming visible checks at once")
        self.assertEqual(got["viewAfterFailure"], "evals", "a failed poll never opens the Run view")
        self.assertEqual(got["sigAfterFailure"], "s3")
        self.assertFalse(got["busyAfterFailure"], "a failed poll is retried on the next tick")


REVIEW_HARNESS = """
const els = {};
const mk = () => ({innerHTML:"", textContent:"", hidden:false, style:{}, dataset:{}, scrollTop:0, setAttribute(){}, addEventListener(){},
  closest(){return null}, querySelector(){return null}, querySelectorAll(){return []}});
global.CSS = {escape: s => s};
global.FormData = class { constructor(el){ this.f = el.fields; } get(k){ return this.f[k]; } entries(){ return Object.entries(this.f); } };
global.document = {getElementById: id => els[id] || (els[id] = mk()), querySelectorAll: () => [], querySelector: () => null,
  addEventListener(t, f){ global["on_" + t] = f; }, documentElement:{dataset:{}}, activeElement:null, visibilityState:"hidden"};
global.window = {scrollTo(){}, matchMedia: () => ({matches:false})};
const store = {};
global.localStorage = {getItem: k => store[k] || null, setItem: (k, v) => { store[k] = v; }};
const posts = [];
let failWith = null;
global.fetch = async (url, opts) => {
  if (opts && opts.method === "POST") posts.push([url, JSON.parse(opts.body)]);
  if (failWith && opts && opts.method === "POST") return {ok: false, statusText: "x", json: async () => ({error: failWith})};
  const body = url === "/api/reviews" ? {reviews: []} : url === "/api/state" ? {plugins: [], results: {}, hosts: []} : {};
  return {ok: true, json: async () => body};
};
const ROW = {plugin:"testing", stamp:"claude-2026-12-06T10-00-00Z", case:"debug-failing-test-blames-the-test", arm:"with", run:1,
  grader:"verdict", kind:"llm", host:"claude", rubric:{context:"The reply is the evidence.", pass_all:["the test is wrong.", "the docstring says shipping is never taxed."],
    fail_any:["the code is wrong."]},
  question:null, expected:"Blames the test.", judge:{verdict:"unknown", explanation:"cannot tell from the reply"},
  prompt:"PROMPT TEXT", reply:"REPLY <b>TEXT</b>", toolCalls:[{tool:"Skill", input:"SKILL-INPUT"}], diff:"DIFF TEXT",
  transcript:"plugins/testing/evals/results/claude-2026-12-06T10-00-00Z/c-with-1.jsonl", hints:[], focus:null, notes:[]};
"""
REVIEW_CHECKS = """
;(async () => {
  const out = {};
  clearTimeout(LIVE.timer);
  REVIEWS = [ROW, Object.assign({}, ROW, {grader: "fires", kind: "code", judge: null, rubric: null, question: "Did Copilot use the skill `x`?", host: "copilot", hints: ["line one"]})];
  state.view = "review"; reviewTab(); renderReview();
  out.tabEn = els["tab-review"].textContent; out.listEn = els.reviewlist.innerHTML; out.pickEn = els.reviewpanel.innerHTML;
  state.review = reviewKey(REVIEWS[0]); renderReview();
  out.panelEn = els.reviewpanel.innerHTML;
  state.review = reviewKey(REVIEWS[1]); renderReview(); out.codePanel = els.reviewpanel.innerHTML;
  const oldRow = Object.assign({}, ROW, {grader: "old", rubric: {correct: "PASS if the test is wrong.", incorrect: "FAIL if the code is wrong."}});
  REVIEWS.push(oldRow); state.review = reviewKey(oldRow); renderReview(); out.oldPanel = els.reviewpanel.innerHTML; REVIEWS.pop();
  const emptyFail = Object.assign({}, ROW, {grader: "nofail", rubric: {pass_all: ["only this"], fail_any: []}});
  REVIEWS.push(emptyFail); state.review = reviewKey(emptyFail); renderReview(); out.noFailPanel = els.reviewpanel.innerHTML; REVIEWS.pop();
  state.review = reviewKey(REVIEWS[0]);
  lang = "vi"; renderReview(); out.listPassVi = els.reviewpanel.innerHTML; lang = "en";
  lang = "vi"; reviewTab(); state.review = null; renderReview();
  out.tabVi = els["tab-review"].textContent; out.listVi = els.reviewlist.innerHTML; out.pickVi = els.reviewpanel.innerHTML;
  state.review = reviewKey(REVIEWS[0]); renderReview(); out.panelVi = els.reviewpanel.innerHTML;
  lang = "en";
  const form = fields => ({dataset: {reviewForm: reviewKey(REVIEWS[0])}, fields});
  await saveReview(form({verdict: "", explanation: "x", reviewer: "pat"}));
  out.msgVerdict = state.reviewMsg;
  await saveReview(form({verdict: "correct", explanation: "  ", reviewer: "pat"}));
  out.msgExplanation = state.reviewMsg;
  await saveReview(form({verdict: "correct", explanation: "ok", reviewer: " "}));
  out.msgReviewer = state.reviewMsg; out.postsBefore = posts.length;
  failWith = "that grader is not waiting for review";
  await saveReview(form({verdict: "incorrect", explanation: "bad", reviewer: "pat"}));
  out.msgRefused = state.reviewMsg; failWith = null; posts.length = 0;
  REVIEWS = [ROW]; state.review = reviewKey(ROW);
  await saveReview(form({verdict: "correct", explanation: "  It is fine.  ", reviewer: "  Pat  "}));
  out.post = posts[0]; out.remembered = store["eval-board-reviewer"]; out.after = state.reviewMsg; out.formAfter = state.reviewForm;
  out.emptyList = els.reviewlist.innerHTML;
  console.log(JSON.stringify(out)); process.exit(0);
})();
"""


class ReviewTab(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node is needed to run the page script")
    def test_the_review_screen_shows_the_evidence_and_saves_a_verdict_in_both_languages(self):
        page = board.board([], {}, {"token": "t", "signature": "s"})
        script = page[page.index("<script>") + len("<script>"):page.rindex("</script>")]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "page.js")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(REVIEW_HARNESS + script + REVIEW_CHECKS)
            out = subprocess.run(["node", path], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(got["tabEn"], "Review (2)")
        self.assertIn("debug-failing-test-blames-the-test", got["listEn"])
        self.assertIn("Pick a grader to see its evidence.", got["pickEn"])
        for text in ("The reply is the evidence.", "<li>the test is wrong.</li>", "<li>the code is wrong.</li>",
                     "Correct when ALL of these hold", "Incorrect when ANY of these holds", "Context",
                     "Blames the test.", "cannot tell from the reply",
                     "PROMPT TEXT", "DIFF TEXT", "Skill SKILL-INPUT", "Your verdict",
                     "Save verdict", "Your name (required)", "Explanation (required)", "c-with-1.jsonl",
                     "/transcript?token=t&file=plugins%2Ftesting%2Fevals%2Fresults"):
            self.assertIn(text, got["panelEn"], text)
        for text in ("Correct when", "PASS if the test is wrong.", "Incorrect when", "FAIL if the code is wrong."):
            self.assertIn(text, got["oldPanel"], "a rubric in the old two-text shape still shows as two texts")
        self.assertNotIn("<ul", got["oldPanel"])
        self.assertIn("<li>only this</li>", got["noFailPanel"])
        self.assertNotIn("Incorrect when ANY", got["noFailPanel"], "an empty fail list shows no fail block")
        for text in ("Ngữ cảnh", "Đúng khi TẤT CẢ điều sau đúng", "Sai khi BẤT KỲ điều sau đúng"):
            self.assertIn(text, got["listPassVi"])
        self.assertIn("REPLY &lt;b&gt;TEXT&lt;/b&gt;", got["panelEn"], "the agent's reply is escaped, never markup")
        self.assertNotIn("<b>TEXT</b>", got["panelEn"])
        self.assertIn("Did Copilot use the skill `x`?", got["codePanel"])
        self.assertIn("line one", got["codePanel"])
        self.assertIn("The judge gave no verdict.", got["codePanel"])
        self.assertEqual(got["tabVi"], "Duyệt (2)")
        self.assertIn("Chọn một grader để xem bằng chứng.", got["pickVi"])
        for text in ("Đúng khi", "Kết luận của bạn", "Lưu kết luận", "Tên của bạn (bắt buộc)", "Giải thích (bắt buộc)"):
            self.assertIn(text, got["panelVi"], text)
        self.assertEqual((got["msgVerdict"], got["msgExplanation"], got["msgReviewer"]),
                         ("Choose Correct, Incorrect or Unknown.", "Write an explanation.", "Enter your name."))
        self.assertEqual(got["postsBefore"], 0, "nothing is sent while a required field is empty")
        self.assertEqual(got["msgRefused"], "that grader is not waiting for review", "the server's reason is shown")
        self.assertEqual(got["post"], ["/api/review", {"plugin": "testing", "stamp": "claude-2026-12-06T10-00-00Z",
                                                       "case": "debug-failing-test-blames-the-test", "arm": "with", "run": 1,
                                                       "grader": "verdict", "verdict": "correct",
                                                       "explanation": "It is fine.", "reviewer": "Pat"}])
        self.assertEqual(got["remembered"], "Pat", "the browser remembers the reviewer's name")
        self.assertEqual(got["after"], "Saved. The score is recomputed.")
        self.assertEqual(got["formAfter"], {"verdict": "", "explanation": "", "reviewer": "Pat"})
        self.assertIn("Nothing waits for review.", got["emptyList"])

    def test_the_static_page_has_no_review_tab_to_open_and_the_served_page_does(self):
        static = board.board([], {})
        self.assertIn('$("tab-review").hidden = !SERVER', static)
        self.assertIn('(view === "install" || view === "review") && !SERVER', static)
        self.assertIn('awaitingReview:"awaiting review"', static)
        self.assertIn('awaitingReview:"chờ duyệt"', static)
        self.assertIn('t("awaitingReview")', static)


class SkillsTab(unittest.TestCase):
    def test_the_tab_reads_skills_and_keeps_its_view_id(self):
        page = board.board([], {}, {"token": "t"})
        self.assertIn('tabInstall:"Skills"', page)
        self.assertEqual(page.count('tabInstall:"Skills"'), 2, "in English and in Vietnamese")
        self.assertIn('backInstall:"← Back to skills"', page)
        self.assertIn('backInstall:"← Về Skills"', page)
        self.assertIn('data-tab="install"', page)
        self.assertIn('data-view="install"', page)

    @unittest.skipUnless(shutil.which("node"), "node is needed to run the page script")
    def test_the_plugin_table_shows_enable_uninstall_all_and_stale_rows(self):
        plugins = [{"name": n, "version": "0.3.0", "skills": [["s-" + n, "g"]], "cases": []}
                   for n in ("reasoning", "review", "docs")]
        page = board.board(plugins, {}, {"token": "t"})
        start = page.index("<script>") + len("<script>")
        script = page[start:page.rindex("</script>")]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "page.js")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(HARNESS + script + LISTING)
            out = subprocess.run(["node", path], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout.strip().splitlines()[-1])
        rows = {m.group(1): m.group(2) for m in re.finditer(r'<tr><td><b class="mono">([^<]+)</b>(.*?)</tr>', got["body"], re.S)}
        self.assertEqual(sorted(rows), ["code-review", "docs", "reasoning", "review"])
        def buttons(row):
            return re.findall(r'data-install="([a-z-]+)"[^>]*data-iplugin="([^"]+)"', rows[row])
        self.assertEqual(buttons("reasoning"), [("enable", "reasoning"), ("uninstall", "reasoning")])
        self.assertEqual(buttons("review"), [("update", "review"), ("uninstall", "review")])
        self.assertEqual(buttons("docs"), [("install", "docs")])
        self.assertEqual(buttons("code-review"), [("uninstall", "code-review")], "a stale plugin offers Uninstall only")
        self.assertIn("no longer in this marketplace", rows["code-review"])
        head = re.search(r'<th><div class="slots head">(.*?)</div></th>', got["body"], re.S).group(1)
        self.assertEqual(re.findall(r'data-install="([a-z-]+)"([^>]*)data-(all|allinstalled)="1"', head)[1][::2],
                         ("uninstall", "allinstalled"))
        self.assertRegex(head, r'data-install="install-all" data-host="copilot" >Install all', "Install all sends no plugin list")
        self.assertNotRegex(head, r'data-install="install-all"[^>]*disabled')
        self.assertNotIn(" disabled>Uninstall all", head)
        self.assertEqual(got["confirm"], "copilot plugin enable reasoning")
        self.assertEqual(got["confirmClaude"], "claude plugin enable reasoning@eurus-labs")
        self.assertEqual(got["uninstall"], "copilot plugin uninstall code-review@eurus-labs")
        self.assertEqual(got["all"]["plugins"], ["reasoning", "review", "code-review"],
                         "Uninstall all names exactly what the host has installed, stale ones included")
        self.assertEqual(got["all"]["action"], "uninstall")
        # Install all: the missing plugin is installed, the disabled one enabled, the installed one skipped.
        self.assertEqual(got["installAllText"], "copilot plugin enable reasoning\ncopilot plugin install docs@eurus-labs")
        steps = [["enable", "reasoning"], ["install", "docs"]]
        self.assertEqual(got["installAll"], {"host": "copilot", "action": "install-all", "plugins": None, "expect": steps})
        self.assertEqual(got["installPost"], {"host": "copilot", "action": "install-all", "expect": steps},
                         "confirming sends the steps that were shown, and no plugin list")
        self.assertIn("copilot plugin install docs@eurus-labs", got["installAllConfirm"])
        # The confirmation re-reads what is installed: a plugin installed meanwhile is not in the list it shows.
        self.assertEqual(got["reread"]["expect"], [["enable", "reasoning"]])
        self.assertNotIn("install docs", got["rereadConfirm"])
        self.assertIn("Install all: 1 plugin in", got["rereadConfirm"])
        self.assertIsNone(got["nothingLeft"], "nothing left to do opens no confirmation")
        # The server refused a list that was no longer its own: the page shows why, re-reads and offers the new list.
        self.assertEqual(got["beforeStale"]["expect"], steps)
        self.assertEqual(got["stalePost"]["expect"], steps)
        self.assertEqual(got["afterStale"]["expect"], [["enable", "reasoning"]])
        self.assertIn("changed since this page showed them", got["staleLog"][-1])
        self.assertIn("Install all: 2 plugins in", got["installAllConfirm"])
        # Remove marketplace: every listed plugin, a stale one included, is uninstalled before the marketplace goes.
        self.assertEqual(got["removeText"], "\n".join([
            "copilot plugin uninstall reasoning@eurus-labs", "copilot plugin uninstall review@eurus-labs",
            "copilot plugin uninstall code-review@eurus-labs", "copilot plugin marketplace remove eurus-labs"]))
        remove = [["uninstall", "reasoning"], ["uninstall", "review"], ["uninstall", "code-review"], ["marketplace-remove", None]]
        self.assertEqual(got["remove"], {"host": "copilot", "action": "marketplace-remove", "plugins": None, "expect": remove})
        self.assertEqual(got["removePost"], {"host": "copilot", "action": "marketplace-remove", "expect": remove})
        # A listing that failed, or project-scope plugins on Claude Code: no confirmation, and the reason is shown.
        self.assertIsNone(got["errorInstall"])
        self.assertIsNone(got["errorRemove"])
        self.assertIn("could not be read", got["errorLog"][-1])
        self.assertIsNone(got["scopedRemove"])
        self.assertIn('cd "/work/app" && claude plugin uninstall docs@eurus-labs --scope project', got["scopedLog"][-1])
        self.assertIsNotNone(got["scopedInstall"], "Install all is not affected by plugin scope")
        self.assertIn("Remove the eurus-labs marketplace from", got["removeConfirm"])
        self.assertIn("uninstalled first", got["removeConfirm"])
        self.assertIn('data-install="marketplace-remove"', got["body"])
        self.assertRegex(got["doneBody"], r'data-install="install-all"[^>]*disabled')
        self.assertIn('data-install="marketplace-remove"', got["doneBody"])
        self.assertNotIn('data-install="marketplace-remove"', got["unregisteredBody"], "Remove needs a registered marketplace")
        self.assertRegex(got["unregisteredBody"], r'data-install="install-all"[^>]*disabled')


class HostInstallAndJudge(unittest.TestCase):
    """Plan 54, Decisions 4 and 6: install: false hosts hide install controls; results carry judgeHost."""

    def test_agy_has_install_false_and_install_controls_skip_it(self):
        by_id = {h["id"]: h for h in board.HOSTS}
        self.assertIn("agy", by_id)
        self.assertFalse(by_id["agy"]["install"])
        self.assertTrue(by_id["agy"]["canJudge"])
        self.assertTrue(by_id["claude"]["install"])
        self.assertTrue(by_id["copilot"]["install"])
        page = board.board([], {}, {"token": "t", "signature": "s"})
        self.assertIn("const installHosts = () => HOSTS.filter(h => h.install !== false);", page)
        self.assertIn('name="judge_host"', page)

    def test_load_results_carries_judge_host_and_defaults_missing_to_claude(self):
        with tempfile.TemporaryDirectory() as tmp:
            def write(name, doc):
                path = os.path.join(tmp, name, "aggregate-result.json")
                os.makedirs(os.path.dirname(path))
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(doc, fh)
                return path
            agy_res = write("agy-1", dict(result([case("a", 0.9)]), host="agy", judgeHost="agy", judgeModel="gemini-4-carbon-medium"))
            old_res = write("claude-1", dict(result([case("a", 0.8)]), host="claude", judgeModel="haiku"))
            runs = {r["stamp"]: r for r in board.load_results([("p", agy_res), ("p", old_res)])["p/a"]}
        self.assertEqual((runs["agy-1"]["judgeHost"], runs["agy-1"]["judgeModel"]), ("agy", "gemini-4-carbon-medium"))
        self.assertEqual((runs["claude-1"]["judgeHost"], runs["claude-1"]["judgeModel"]), ("claude", "haiku"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
