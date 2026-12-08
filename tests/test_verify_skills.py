#!/usr/bin/env python3
"""The verify-skills CLI: its table parser, the CI mirror, affected, capture, clean, check and the feature map.

The CLI lives in `.github/skills/verify-skills/scripts/verify`, so it is loaded by path. Tests that need a
repository build a temporary git repository holding a copy of the script and a small synthetic skill, so no
test touches `.verify/` of the real checkout. No network and no install; the start tests run the CLI's static-file
server on 127.0.0.1 against a stub site builder, and stop it.

The checks table of the real SKILL.md is held to CI here: a `run:` step or matrix version of the workflows
with no row, or a row whose command is gone from CI and from every written rule, fails.

    python3 tests/test_verify_skills.py
"""

import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request

REPO =os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(REPO, ".github", "skills", "verify-skills")
SCRIPT = os.path.join(SKILL, "scripts", "verify")
WORKFLOWS = os.path.join(REPO, ".github", "workflows")

SECTIONS = ["Sub-features", "How to get to it (user POV)", "Driving it", "Expected behavior", "Suspected bugs",
            "Open questions", "Gotchas"]

GIT_ENV = {"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
           "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}


def load_cli():
    """The CLI as a module, without leaving a bytecode cache in the skill folder."""
    keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader = importlib.machinery.SourceFileLoader("verify_cli", SCRIPT)
        spec = importlib.util.spec_from_loader("verify_cli", loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = keep
    return module


verify = load_cli()


def slurp(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def git(cwd, *args):
    env = dict(os.environ)
    env.update(GIT_ENV)
    return subprocess.run(["git", "-C", cwd] + list(args), capture_output=True, text=True, env=env, check=True).stdout


def table(rows, header=None):
    """A `## Checks` section with the given rows, each a tuple of the six cells, as Markdown."""
    header = header or ("Check", "Kind", "Command", "Applies when", "Required", "Passes when")
    lines = ["## Checks", "", "| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines) + "\n"


def row(name, command, kind="static analysis", applies="always", required="yes (rule AGENTS.md: x)", passes="exit 0"):
    return (name, kind, "`%s`" % command, applies, required, passes)


class TableTests(unittest.TestCase):
    def test_a_command_with_escaped_pipes_survives_the_table(self):
        text = table([row("loop", 'for t in a b; do echo $t \\|\\| exit 1; done')])
        rows = verify.parse_checks(text)
        self.assertEqual(rows[0]["command"], "for t in a b; do echo $t || exit 1; done")
        self.assertEqual(len(rows), 1)

    def test_a_row_with_the_wrong_number_of_cells_is_an_error_not_skipped(self):
        text = table([row("a", "true"), ("broken", "tests", "`true`", "always")])
        with self.assertRaises(verify.Fail) as caught:
            verify.parse_checks(text)
        self.assertIn("unreadable checks row", str(caught.exception))

    def test_a_changed_header_and_a_repeated_name_are_errors(self):
        with self.assertRaises(verify.Fail):
            verify.parse_checks(table([row("a", "true")], header=("Check", "Kind", "Cmd", "Applies when", "Required", "Passes when")))
        with self.assertRaises(verify.Fail):
            verify.parse_checks(table([row("a", "true"), row("a", "false")]))

    def test_a_dash_command_is_a_kind_with_no_tool(self):
        rows = verify.parse_checks(table([("lint", "lint", "—", "always", "no (none)", "the project has no linter")]))
        self.assertIsNone(rows[0]["command"])

    def test_the_real_table_reads_and_every_row_cites_a_source(self):
        with open(os.path.join(SKILL, "SKILL.md"), encoding="utf-8") as fh:
            rows = verify.parse_checks(fh.read())
        self.assertGreaterEqual(len(rows), 10)
        for each in rows:
            self.assertIsNotNone(verify.rule_names(each), each["name"])

    def test_globs(self):
        self.assertTrue(verify.glob_match("site/**", "site/test/a.js"))
        self.assertTrue(verify.glob_match("plugins/*/evals/**", "plugins/docs/evals/x/cases.json"))
        self.assertFalse(verify.glob_match("plugins/*/evals/**", "plugins/docs/skills/x/SKILL.md"))
        self.assertTrue(verify.glob_match("tests/test_*_findings.py", "tests/test_review_findings.py"))
        self.assertFalse(verify.glob_match("*.md", "doc/a.md"))
        self.assertTrue(verify.glob_match("README.md", "README.md"))
        self.assertFalse(verify.glob_match("README.md", "docs/README.md"))
        self.assertTrue(verify.glob_match("fixtures/10-*/**", "fixtures/10-required-check-blocked/app.py"))


WORKFLOW = """\
name: validate
jobs:
  validate:
    strategy:
      matrix:
        python-version: [%(py)s]
    steps:
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}
      - name: Structural validation
        run: python3 tools/validate.py
      - name: Tool install
        run: |
          python3 -m pip install thing
  site:
    strategy:
      matrix:
        node-version: [%(node)s]
    steps:
      - name: Site tests
        run: node --test site/test/
"""


def workflow(py='"3.12", "3.13"', node='"18", "22"'):
    return WORKFLOW % {"py": py, "node": node}


def synthetic_rows(py=("3.12", "3.13"), node=("18", "22")):
    rows = []
    for v in py:
        tag = v.replace(".", "")
        rows.append(row("validate-py" + tag, "python3.%s tools/validate.py" % v.split(".")[1],
                        required="yes (CI validate: Structural validation)"))
        rows.append(row("thing-py" + tag, "python3.%s -c \"import thing\"" % v.split(".")[1], kind="presence",
                        required="yes (CI validate: Tool install)"))
    for v in node:
        rows.append(row("site-node%s" % v, "node --test site/test/", kind="tests", required="yes (CI site: Site tests)"))
    return verify.parse_checks(table(rows))


class MirrorTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)

    def problems(self, rows, text):
        return verify.mirror_problems(rows, [text], self.root)

    def test_a_table_that_covers_every_step_and_version_has_no_problem(self):
        self.assertEqual(self.problems(synthetic_rows(), workflow()), [])

    def test_a_python_version_added_to_the_matrix_fails_until_the_table_has_its_row(self):
        found = self.problems(synthetic_rows(), workflow(py='"3.12", "3.13", "3.14"'))
        self.assertTrue(any("python3.14" in p for p in found), found)

    def test_a_node_version_added_to_the_matrix_fails(self):
        found = self.problems(synthetic_rows(), workflow(node='"18", "20", "22"'))
        self.assertTrue(any("node 20" in p for p in found), found)

    def test_a_python_version_dropped_from_ci_leaves_a_row_with_no_source(self):
        found = self.problems(synthetic_rows(), workflow(py='"3.13"'))
        self.assertTrue(any("python3.12" in p and "does not test" in p for p in found), found)

    def test_a_step_with_no_row_fails(self):
        extra = workflow() + "      - name: A new check\n        run: python3 tools/new_check.py\n"
        found = self.problems(synthetic_rows(), extra)
        self.assertTrue(any("A new check" in p and "no row" in p for p in found), found)

    def test_a_row_for_a_step_that_left_ci_fails(self):
        rows = synthetic_rows() + verify.parse_checks(table([row("gone", "python3 tools/gone.py",
                                                                required="yes (CI validate: Removed step)")]))
        found = self.problems(rows, workflow())
        self.assertTrue(any("Removed step" in p for p in found), found)

    def test_a_changed_ci_command_leaves_the_row_stale(self):
        text = workflow().replace("python3 tools/validate.py", "python3 tools/validate.py --strict")
        found = self.problems(synthetic_rows(), text)
        self.assertTrue(any("--strict" in p for p in found), found)

    def test_an_install_step_needs_a_presence_row(self):
        rows = [r for r in synthetic_rows() if not r["name"].startswith("thing")]
        found = self.problems(rows, workflow())
        self.assertTrue(any("Tool install" in p for p in found), found)

    def test_a_row_that_cites_a_rule_the_file_does_not_state_fails(self):
        with open(os.path.join(self.root, "RULES.md"), "w") as fh:
            fh.write("Run `python3 tools/one.py --check` before a pull request.\n")
        good = verify.parse_checks(table([row("one", "python3 tools/one.py --check", required="yes (rule RULES.md: x)")]))
        bad = verify.parse_checks(table([row("two", "python3 tools/two.py --check", required="yes (rule RULES.md: x)")]))
        missing_file = verify.parse_checks(table([row("three", "true", required="yes (rule NOPE.md: x)")]))
        self.assertEqual(verify.mirror_problems(good, [], self.root), [])
        self.assertTrue(verify.mirror_problems(bad, [], self.root))
        self.assertTrue(verify.mirror_problems(missing_file, [], self.root))

    def test_a_row_that_cites_nothing_fails(self):
        rows = verify.parse_checks(table([row("orphan", "true", required="yes")]))
        self.assertTrue(verify.mirror_problems(rows, [], self.root))


@unittest.skipUnless(os.path.isdir(WORKFLOWS), "the workflows are not in this tree")
class RealMirrorTests(unittest.TestCase):
    """The checks table of this skill against this repository's own workflows and rules."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(SKILL, "SKILL.md"), encoding="utf-8") as fh:
            cls.rows = verify.parse_checks(fh.read())
        cls.workflows = []
        for name in sorted(os.listdir(WORKFLOWS)):
            if name.endswith((".yml", ".yaml")):
                with open(os.path.join(WORKFLOWS, name), encoding="utf-8") as fh:
                    cls.workflows.append(fh.read())

    def test_the_table_matches_ci_and_the_written_rules(self):
        self.assertEqual(verify.mirror_problems(self.rows, self.workflows, REPO), [])

    def test_the_table_has_a_row_per_python_version_of_the_matrix(self):
        jobs = {}
        for text in self.workflows:
            jobs.update(verify.parse_workflow(text))
        self.assertTrue(jobs["validate"]["python"], "the validate matrix was not read")
        for version in jobs["validate"]["python"]:
            self.assertTrue(any("python%s " % ("3." + version.split(".")[1]) in (r["command"] or "") + " " for r in self.rows), version)
        for version in jobs["site"]["node"]:
            self.assertTrue(any(r["name"].endswith("-node" + version) for r in self.rows), version)

    def test_removing_one_python_versions_rows_makes_the_mirror_fail(self):
        thinned = [r for r in self.rows if not r["name"].endswith("-py312")]
        found = verify.mirror_problems(thinned, self.workflows, REPO)
        self.assertTrue(any("python3.12" in p for p in found), found)

    def test_a_matrix_version_added_to_the_real_workflow_fails_the_mirror(self):
        edited = [text.replace('python-version: ["3.12", "3.13"]', 'python-version: ["3.12", "3.13", "3.14"]') for text in self.workflows]
        self.assertNotEqual(edited, self.workflows)
        found = verify.mirror_problems(self.rows, edited, REPO)
        self.assertTrue(any("python3.14" in p for p in found), found)


# A stand-in for tools/build_site.py: it writes a one-page site into --out, and refuses a folder with files in it.
SITE_STUB = ("import os, sys\n"
             "out = sys.argv[sys.argv.index('--out') + 1]\n"
             "if os.path.isdir(out) and os.listdir(out):\n"
             "    sys.exit('build_site: %s is not empty' % out)\n"
             "os.makedirs(out, exist_ok=True)\n"
             "open(os.path.join(out, 'index.html'), 'w').write('<html>demo site</html>')\n")


class Sandbox(unittest.TestCase):
    """A temporary git repository holding a copy of the CLI and a synthetic skill."""

    SKILL_TEXT = "---\nname: verify-demo\n---\n\n# Verify demo\n\n" + table([
        row("always-ok", "true", required="yes (rule AGENTS.md: x)"),
        row("src-only", "true", applies="`src/**`", required="no (none)"),
    ]) + "\n## Isolation\nx\n"
    INDEX = ("# Feature map\n\n## Index\n\n"
             "- [alpha](alpha.md) — owns: `src/a.py` — uses: `src/shared.py` — the alpha area.\n"
             "- [beta](beta.md) — owns: `src/b.py` — uses: `src/shared.py` — the beta area.\n\n"
             "## Intentionally unmapped\n\n`docs/ignored.md`\n")

    def make_repo(self):
        """A new temporary repository with the CLI, the synthetic skill and a stub site builder; returns (repo, cli)."""
        repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, repo, True)
        git(repo, "init", "-q")
        skill = os.path.join(repo, ".github", "skills", "verify-demo")
        os.makedirs(os.path.join(skill, "scripts"))
        os.makedirs(os.path.join(skill, "references", "features"))
        shutil.copy(SCRIPT, os.path.join(skill, "scripts", "verify"))
        self.write(".github/skills/verify-demo/SKILL.md", self.SKILL_TEXT, repo)
        self.write(".github/skills/verify-demo/references/features/README.md", self.INDEX, repo)
        self.write("tools/build_site.py", SITE_STUB, repo)
        for name in ("src/a.py", "src/b.py", "src/shared.py", "src/c.py", "docs/x.md", "docs/ignored.md"):
            self.write(name, "x = 1\n", repo)
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "base")
        return repo, os.path.join(skill, "scripts", "verify")

    def setUp(self):
        self.repo, self.cli = self.make_repo()

    def write(self, rel, text, repo=None):
        path = os.path.join(repo or self.repo, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def run_cli(self, *args, ok=None, repo=None, cli=None):
        proc = subprocess.run([sys.executable, cli or self.cli] + list(args), cwd=repo or self.repo,
                              capture_output=True, text=True)
        if ok is not None:
            self.assertEqual(proc.returncode == 0, ok, proc.stdout + proc.stderr)
        return proc

    def run_path(self):
        with open(os.path.join(self.repo, ".verify", "CURRENT")) as fh:
            return os.path.join(self.repo, ".verify", fh.read().strip())


class AffectedTests(Sandbox):
    def test_it_reports_an_owner_a_via_area_and_an_unmapped_path(self):
        self.write("src/a.py", "x = 2\n")
        self.write("src/shared.py", "x = 2\n")
        self.write("docs/x.md", "changed\n")
        self.write("docs/ignored.md", "changed\n")
        out = self.run_cli("affected", "HEAD", ok=True).stdout
        self.assertRegex(out, r"area alpha: .*owns src/a\.py")
        self.assertIn("area beta:", out)
        self.assertRegex(out, r"area beta: .*via src/shared\.py")
        self.assertIn("unmapped: docs/x.md", out)
        self.assertNotIn("docs/ignored.md", out)
        self.assertRegex(out, r"checks: always-ok \(required\)")

    def test_an_untracked_file_counts_and_a_check_is_selected_by_its_paths(self):
        self.write("src/new.py", "x = 3\n")
        out = self.run_cli("affected", "HEAD", ok=True).stdout
        self.assertIn("unmapped: src/new.py", out)
        self.assertIn("src-only", out)

    def test_a_commit_range_reads_the_files_between_the_two_commits(self):
        self.write("src/b.py", "x = 2\n")
        git(self.repo, "commit", "-q", "-am", "second")
        self.write("src/c.py", "x = 9\n")
        out = self.run_cli("affected", "HEAD~1..HEAD", ok=True).stdout
        self.assertIn("area beta:", out)
        self.assertNotIn("src/c.py", out)

    def test_the_feature_index_is_required(self):
        os.remove(os.path.join(self.repo, ".github/skills/verify-demo/references/features/README.md"))
        proc = self.run_cli("affected", "HEAD")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("no feature index", proc.stderr)


class CaptureTests(Sandbox):
    def test_a_capture_is_fresh_until_the_tree_changes_and_stale_after(self):
        self.run_cli("doctor", ok=True)
        self.run_cli("capture", "first", "--", "echo", "hello", ok=True)
        run = self.run_path()
        with open(os.path.join(run, "first.json")) as fh:
            self.assertFalse(json.load(fh)["stale"])
        self.write("src/a.py", "x = 99\n")
        self.run_cli("capture", "second", "--", "echo", "hi", ok=True)
        with open(os.path.join(run, "second.json")) as fh:
            self.assertTrue(json.load(fh)["stale"])
        report = self.run_cli("report", ok=True).stdout
        self.assertRegex(report, r"first\s+0\s+yes")
        self.assertRegex(report, r"second\s+0\s+yes")
        self.assertEqual(slurp(os.path.join(run, "first.stdout")), "hello\n")

    def test_the_evidence_folder_never_makes_a_capture_stale(self):
        self.run_cli("doctor", ok=True)
        self.run_cli("capture", "a", "--", "echo", "1", ok=True)
        self.run_cli("capture", "b", "--", "echo", "2", ok=True)
        with open(os.path.join(self.run_path(), "b.json")) as fh:
            self.assertFalse(json.load(fh)["stale"])

    def test_a_failing_command_is_saved_and_the_capture_exits_non_zero(self):
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("capture", "bad", "--", "sh", "-c", "echo out; echo err >&2; exit 3")
        self.assertEqual(proc.returncode, 3)
        run = self.run_path()
        self.assertEqual(slurp(os.path.join(run, "bad.exit")).strip(), "3")
        self.assertEqual(slurp(os.path.join(run, "bad.stderr")), "err\n")

    def test_capture_needs_a_run_and_a_clean_label(self):
        self.assertNotEqual(self.run_cli("capture", "x", "--", "true").returncode, 0)
        self.run_cli("doctor", ok=True)
        self.assertNotEqual(self.run_cli("capture", "../escape", "--", "true").returncode, 0)

    def test_the_manager_token_never_reaches_a_saved_command_or_output(self):
        self.run_cli("doctor", ok=True)
        run = self.run_path()
        with open(os.path.join(run, "manager.token"), "w") as fh:
            fh.write("s3cretvalue\n")
        refused = self.run_cli("capture", "leak", "--", "echo", "s3cretvalue")
        self.assertNotEqual(refused.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(run, "leak.json")))
        self.assertEqual(verify.redact(b"a s3cretvalue b ?token=s3cretvalue", ["s3cretvalue"]), b"a <token> b ?<token-removed>")


class CleanAndStopTests(Sandbox):
    def make_runs(self):
        self.run_cli("doctor", ok=True)
        first = self.run_path()
        self.run_cli("doctor", ok=True)
        return first, self.run_path()

    def record(self, run, argv, pid):
        with open(os.path.join(run, "site.json"), "w") as fh:
            json.dump({"pid": pid, "argv": argv, "url": "http://127.0.0.1:1"}, fh)

    def test_clean_deletes_nothing_without_yes(self):
        first, current = self.make_runs()
        proc = self.run_cli("clean", "--keep", "0", ok=True)
        self.assertIn("would delete", proc.stdout)
        self.assertIn("nothing deleted", proc.stdout)
        self.assertTrue(os.path.isdir(first))
        self.assertTrue(os.path.isdir(current))

    def test_clean_with_yes_keeps_the_current_run_and_the_newest(self):
        first, current = self.make_runs()
        self.run_cli("clean", "--keep", "0", "--yes", ok=True)
        self.assertFalse(os.path.exists(first))
        self.assertTrue(os.path.isdir(current))
        self.run_cli("doctor", ok=True)
        newest = self.run_path()
        self.run_cli("clean", "--keep", "1", "--yes", ok=True)
        self.assertTrue(os.path.isdir(newest))

    def test_clean_refuses_while_a_run_it_would_delete_has_a_live_process(self):
        first, current = self.make_runs()
        sleeper = subprocess.Popen(["sleep", "60"])
        self.addCleanup(sleeper.wait)
        self.addCleanup(sleeper.kill)
        self.record(first, ["sleep", "60"], sleeper.pid)
        proc = self.run_cli("clean", "--keep", "0", "--yes")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("running server", proc.stderr)
        self.assertTrue(os.path.isdir(first))
        sleeper.kill()
        sleeper.wait()
        self.run_cli("clean", "--keep", "0", "--yes", ok=True)
        self.assertFalse(os.path.exists(first))

    def test_a_pid_that_is_not_the_recorded_process_is_neither_live_nor_killed(self):
        first, current = self.make_runs()
        sleeper = subprocess.Popen(["sleep", "60"])
        self.addCleanup(sleeper.wait)
        self.addCleanup(sleeper.kill)
        self.record(current, ["python3", "-m", "http.server"], sleeper.pid)
        self.run_cli("stop", ok=True)
        self.assertIsNone(sleeper.poll(), "stop killed a process it did not start")

    def test_stop_ends_only_the_process_this_run_started(self):
        first, current = self.make_runs()
        sleeper = subprocess.Popen(["sleep", "60"], start_new_session=True)
        self.addCleanup(sleeper.kill)
        self.record(current, ["sleep", "60"], sleeper.pid)
        out = self.run_cli("stop", ok=True).stdout
        self.assertIn("stopped: site", out)
        self.assertIsNotNone(sleeper.wait(timeout=15))
        with open(os.path.join(current, "site.json")) as fh:
            self.assertIsNone(json.load(fh)["pid"])


def fetch(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.status, response.read()
    except (urllib.error.URLError, OSError):
        return 0, b""


class StartTests(Sandbox):
    def stop_all(self, repo, cli):
        self.run_cli("stop", repo=repo, cli=cli)

    def test_two_runs_in_two_checkouts_overlap_on_two_ports_and_stop_cleanly(self):
        other, other_cli = self.make_repo()
        urls = []
        for repo, cli in ((self.repo, self.cli), (other, other_cli)):
            self.run_cli("doctor", ok=True, repo=repo, cli=cli)
            self.run_cli("start", "site", ok=True, repo=repo, cli=cli)
            self.addCleanup(self.stop_all, repo, cli)
            urls.append(self.run_cli("url", "site", ok=True, repo=repo, cli=cli).stdout.strip())
        self.assertNotEqual(urls[0], urls[1])
        for url in urls:
            status, body = fetch(url + "/index.html")
            self.assertEqual((status, body), (200, b"<html>demo site</html>"), url)
        for repo, cli in ((self.repo, self.cli), (other, other_cli)):
            self.assertIn("stopped: site", self.run_cli("stop", ok=True, repo=repo, cli=cli).stdout)
        for url in urls:
            self.assertEqual(fetch(url + "/index.html")[0], 0, "still listening: " + url)

    def test_a_second_start_in_one_run_after_stop_serves_on_its_own_port(self):
        self.run_cli("doctor", ok=True)
        self.addCleanup(self.stop_all, self.repo, self.cli)
        self.run_cli("start", "site", ok=True)
        first = self.run_cli("url", "site", ok=True).stdout.strip()
        self.assertNotEqual(self.run_cli("start", "site").returncode, 0, "a running site must not start twice")
        self.run_cli("stop", ok=True)
        self.run_cli("start", "site", ok=True)
        second = self.run_cli("url", "site", ok=True).stdout.strip()
        self.assertEqual(fetch(second + "/index.html")[0], 200)
        self.run_cli("stop", ok=True)
        self.assertEqual(fetch(first + "/index.html")[0], 0)

    def test_url_names_a_server_that_is_not_running_as_an_error(self):
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("url", "site")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("not running", proc.stderr)

    def test_a_failing_site_build_stops_the_start_and_leaves_nothing_running(self):
        self.write("tools/build_site.py", "import sys\nsys.exit('boom')\n")
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("start", "site")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("build_site.py failed", proc.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.run_path(), "site.json")))


class CheckTests(Sandbox):
    def set_table(self, rows):
        self.write(".github/skills/verify-demo/SKILL.md", "---\nname: verify-demo\n---\n\n" + table(rows))

    def test_it_prints_one_line_per_row_and_exits_zero_when_every_required_row_passed(self):
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check", ok=True)
        for name in ("always-ok", "src-only"):
            self.assertRegex(proc.stdout, r"(?m)^%s\s" % name)
        self.assertRegex(proc.stdout, r"always-ok\s+yes\s+passed")

    def test_a_required_row_that_cannot_run_is_not_run_and_the_exit_is_non_zero(self):
        self.set_table([row("needs-old-python", 'python3.99 -c "pass"', kind="presence"), row("fine", "true")])
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check")
        self.assertNotEqual(proc.returncode, 0)
        self.assertRegex(proc.stdout, r"needs-old-python\s+yes\s+not run\s+python3\.99 is not installed")
        self.assertRegex(proc.stdout, r"fine\s+yes\s+passed")
        self.assertIn("needs-old-python", proc.stderr)

    def test_a_not_required_row_that_cannot_run_does_not_fail_the_exit(self):
        self.set_table([row("optional", 'python3.99 -c "pass"', required="no (none)"), row("fine", "true")])
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check", ok=True)
        self.assertRegex(proc.stdout, r"optional\s+no\s+not run")

    def test_a_presence_row_whose_tool_fails_is_not_run_not_failed(self):
        self.set_table([row("lib", 'python3 -c "import no_such_module_xyz"', kind="presence")])
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check")
        self.assertNotEqual(proc.returncode, 0)
        self.assertRegex(proc.stdout, r"lib\s+yes\s+not run")

    def test_a_failing_required_row_is_failed_and_the_exit_is_non_zero(self):
        self.set_table([row("breaks", "echo nope >&2; exit 4")])
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check")
        self.assertNotEqual(proc.returncode, 0)
        self.assertRegex(proc.stdout, r"breaks\s+yes\s+failed\s+exit 4: nope")

    def test_named_rows_leave_the_others_not_requested(self):
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check", "always-ok", ok=True)
        self.assertRegex(proc.stdout, r"src-only\s+no\s+not requested")
        self.assertNotEqual(self.run_cli("check", "no-such-row").returncode, 0)

    def test_affected_marks_a_row_whose_paths_do_not_match_not_applicable(self):
        self.write("docs/x.md", "changed\n")
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check", "--affected", "HEAD", ok=True)
        self.assertRegex(proc.stdout, r"src-only\s+no\s+not applicable\s+no changed path matches")
        self.assertRegex(proc.stdout, r"always-ok\s+yes\s+passed")

    def test_a_tests_row_reports_the_skipped_tests_beside_passed(self):
        loop = ('for test in tests/test_*.py; do echo "== $test"; python3 "$test" \\|\\| exit 1; done')
        self.set_table([row("tests", loop, kind="tests")])
        self.write("tests/test_one.py", "import unittest\nclass T(unittest.TestCase):\n"
                   "    @unittest.skip('no ssh-keygen')\n    def test_a(self): pass\n"
                   "    def test_b(self): pass\n"
                   "if __name__ == '__main__':\n    unittest.main()\n")
        self.write("tests/test_two.py", "print('skip: python-pptx not installed')\n")
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check", ok=True)
        self.assertRegex(proc.stdout, r"tests\s+yes\s+passed\s+2 test files; 2 skipped")
        self.assertIn("no ssh-keygen", proc.stdout)
        self.assertIn("python-pptx not installed", proc.stdout)


class FeatureMapTests(unittest.TestCase):
    FEATURES = os.path.join(SKILL, "references", "features")

    def test_every_feature_file_has_exactly_the_seven_sections(self):
        names = sorted(n for n in os.listdir(self.FEATURES) if n.endswith(".md") and n != "README.md")
        self.assertGreater(len(names), 10)
        for name in names:
            with open(os.path.join(self.FEATURES, name), encoding="utf-8") as fh:
                headings = re.findall(r"(?m)^## (.+?)\s*$", fh.read())
            self.assertEqual(headings, SECTIONS, name)

    def test_the_index_lists_every_feature_file_and_nothing_else(self):
        areas, _ = verify.parse_index(self.FEATURES)
        listed = sorted(a["file"] for a in areas)
        present = sorted(n for n in os.listdir(self.FEATURES) if n.endswith(".md") and n != "README.md")
        self.assertEqual(listed, present)
        for area in areas:
            self.assertTrue(area["owns"], area["name"] + " owns nothing")

    def test_the_entry_contract_in_the_index_names_the_same_sections(self):
        with open(os.path.join(self.FEATURES, "README.md"), encoding="utf-8") as fh:
            text = fh.read()
        for name in SECTIONS:
            self.assertIn("`%s`" % name, text)

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, ".git")), "the file list needs git history")
    def test_every_tracked_path_belongs_to_an_area_or_is_listed_as_unmapped(self):
        areas, unmapped_ok = verify.parse_index(self.FEATURES)
        tracked = subprocess.run(["git", "-C", REPO, "ls-files", "-z"], capture_output=True, check=True).stdout
        paths = [p.decode("utf-8") for p in tracked.split(b"\0") if p]
        _, unmapped = verify.map_paths(areas, unmapped_ok, paths)
        self.assertEqual(unmapped, [], "add these paths to an area's owns: or uses: in references/features/README.md")

    def test_no_feature_file_gives_a_pass_criterion_an_untagged_behavior(self):
        for name in sorted(os.listdir(self.FEATURES)):
            if name in ("README.md",) or not name.endswith(".md"):
                continue
            with open(os.path.join(self.FEATURES, name), encoding="utf-8") as fh:
                text = fh.read()
            body = re.search(r"(?ms)^## Expected behavior\s*$(.*?)(?=^## )", text).group(1)
            for line in body.splitlines():
                if line.startswith("- "):
                    self.assertRegex(line, r"\[(observed|confirmed: (spec|user|test) [^\]]+)\]\s*$", "%s: %s" % (name, line[:70]))


class ScriptShapeTests(unittest.TestCase):
    def test_the_cli_is_an_executable_standard_library_python_script(self):
        self.assertTrue(os.access(SCRIPT, os.X_OK))
        with open(SCRIPT, encoding="utf-8") as fh:
            text = fh.read()
        self.assertTrue(text.startswith("#!/usr/bin/env python3\n"))
        stdlib = set(sys.stdlib_module_names)
        for module in re.findall(r"(?m)^(?:import|from) ([a-z_]+)", text):
            self.assertIn(module, stdlib, module)

    def test_the_cli_names_no_outside_organization_person_or_host(self):
        forbidden = re.compile("|".join(["eur" + "us", "co" + "dex", "code" + "ql", "5649" + "7078"]), re.I)
        for root, _, files in os.walk(SKILL):
            for name in files:
                with open(os.path.join(root, name), encoding="utf-8") as fh:
                    self.assertIsNone(forbidden.search(fh.read()), os.path.join(root, name))
                self.assertIsNone(forbidden.search(name), name)


if __name__ == "__main__":
    unittest.main()
