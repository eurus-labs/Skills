#!/usr/bin/env python3
"""The verification harness CLI: manifest.json, CI mirror, affected, checks, run, capture, clean, check, explore.

The CLI lives in `.github/verification/verify`, so it is loaded by path. Tests that need a repository build a
temporary git repository holding a copy of the script, manifest.json, and synthetic probes, so no test touches
`.verify/` of the real checkout. No network and no install; the start tests run the CLI's static-file server
on 127.0.0.1 against a stub site builder, and stop it.

The checks in `.github/verification/manifest.json` are held to CI here: a `run:` step or matrix version of the
workflows with no check, or a check whose command is gone from CI and from every written rule, fails.

    python3 tests/test_verification_kit.py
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
import time
import unittest
from unittest import mock
import urllib.error
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(REPO, ".github", "verification")
SCRIPT = os.path.join(SKILL, "verify")
WORKFLOWS = os.path.join(REPO, ".github", "workflows")

SECTIONS = ["Sub-features", "How to get to it (user POV)", "Driving it", "Expected behavior", "Suspected bugs",
            "Open questions", "Gotchas"]

GIT_ENV = {"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
           "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}


def load_cli():
    """The CLI as a module, without leaving a bytecode cache in the harness folder."""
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


def chk(name, command, kind="static analysis", applies="always", required=True,
        required_source="rule AGENTS.md: x", passes="exit 0"):
    return {
        "name": name,
        "kind": kind,
        "command": command,
        "applies": applies,
        "required": required,
        "required_source": required_source,
        "passes": passes,
    }


def load_manifest_checks(checks, areas=None, unmapped=None):
    """Write a synthetic manifest.json into a temp dir and parse it through verify.load_manifest."""
    with tempfile.TemporaryDirectory() as tmp:
        payload = {
            "schema_version": 1,
            "name": "demo",
            "checks": checks,
            "areas": areas if areas is not None else [],
            "intentionally_unmapped": unmapped if unmapped is not None else [],
        }
        with open(os.path.join(tmp, "manifest.json"), "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        return verify.load_manifest(tmp)["checks"]


class ManifestTests(unittest.TestCase):
    def test_a_command_with_shell_pipes_works_in_manifest(self):
        rows = load_manifest_checks([chk("loop", "for t in a b; do echo $t || exit 1; done")])
        self.assertEqual(rows[0]["command"], "for t in a b; do echo $t || exit 1; done")
        self.assertEqual(len(rows), 1)

    def test_invalid_or_missing_manifest_fields_are_an_error_not_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            mpath = os.path.join(tmp, "manifest.json")
            with open(mpath, "w", encoding="utf-8") as fh:
                fh.write("{not json")
            with self.assertRaises(verify.Fail) as caught:
                verify.load_manifest(tmp)
            self.assertEqual(caught.exception.code, 2)

        for bad in (
            [chk("a", "true"), {"name": "broken", "kind": "tests", "command": "true"}],
            [chk("a", "true"), chk("a", "false")],
            [chk("bad-req", "true", required="yes")],
            [chk("bad-applies", "true", applies=[])],
        ):
            with self.assertRaises(verify.Fail) as caught:
                load_manifest_checks(bad)
            self.assertEqual(caught.exception.code, 2)

    def test_a_null_or_dash_command_is_a_kind_with_no_tool(self):
        rows = load_manifest_checks([
            chk("lint-null", None, kind="lint", required=False, required_source="none", passes="no linter"),
            chk("lint-dash", "—", kind="lint", required=False, required_source="none", passes="no linter"),
        ])
        self.assertIsNone(rows[0]["command"])
        self.assertIsNone(rows[1]["command"])

    def test_the_real_manifest_reads_and_every_check_cites_a_source(self):
        rows = verify.load_manifest(SKILL)["checks"]
        self.assertGreaterEqual(len(rows), 20)
        for each in rows:
            self.assertIsNotNone(verify.rule_names(each), each["name"])

    def test_checks_prints_every_manifest_entry(self):
        proc = subprocess.run([sys.executable, SCRIPT, "checks"], cwd=REPO, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        for row in verify.load_manifest(SKILL)["checks"]:
            self.assertIn(row["name"], proc.stdout)
            self.assertIn(row["kind"], proc.stdout)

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
        rows.append(chk("validate-py" + tag, "python3.%s tools/validate.py" % v.split(".")[1],
                        required_source="CI validate: Structural validation"))
        rows.append(chk("thing-py" + tag, "python3.%s -c \"import thing\"" % v.split(".")[1], kind="presence",
                        required_source="CI validate: Tool install"))
    for v in node:
        rows.append(chk("site-node%s" % v, "node --test site/test/", kind="tests", required_source="CI site: Site tests"))
    return load_manifest_checks(rows)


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
        rows = synthetic_rows() + load_manifest_checks([chk("gone", "python3 tools/gone.py",
                                                            required_source="CI validate: Removed step")])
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

    def test_a_package_ci_installs_needs_a_presence_row_that_checks_it(self):
        text = workflow().replace("pip install thing", "pip install --quiet --disable-pip-version-check thing other-pkg")
        found = self.problems(synthetic_rows(), text)
        self.assertTrue(any("other-pkg" in p and "no row checks" in p for p in found), found)
        self.assertEqual(self.problems(synthetic_rows(), workflow().replace("pip install thing", "pip install --quiet thing")), [])

    def test_a_presence_row_for_a_package_ci_no_longer_installs_fails(self):
        rows = synthetic_rows()
        for each in rows:
            if each["name"].startswith("thing"):
                each["command"] = each["command"].replace("import thing", "import thing, ghost")
        found = self.problems(rows, workflow())
        self.assertTrue(any("ghost" in p and "does not install" in p for p in found), found)

    def test_a_package_whose_import_name_differs_is_matched_through_the_alias_table(self):
        text = workflow().replace("pip install thing", "pip install python-pptx Pillow")
        rows = load_manifest_checks([
            chk("validate-py312", "python3.12 tools/validate.py", required_source="CI validate: Structural validation"),
            chk("validate-py313", "python3.13 tools/validate.py", required_source="CI validate: Structural validation"),
            chk("pptx-py312", 'python3.12 -c "import pptx, PIL"', kind="presence", required_source="CI validate: Tool install"),
            chk("pptx-py313", 'python3.13 -c "import pptx, PIL"', kind="presence", required_source="CI validate: Tool install"),
            chk("site-node18", "node --test site/test/", kind="tests", required_source="CI site: Site tests", passes="x"),
            chk("site-node22", "node --test site/test/", kind="tests", required_source="CI site: Site tests", passes="x"),
        ])
        self.assertEqual(self.problems(rows, text), [])
        weaker = [dict(r, command=r["command"].replace(", PIL", "")) for r in rows]
        self.assertTrue(any("Pillow" in p for p in self.problems(weaker, text)))

    def test_a_row_that_cites_a_rule_the_file_does_not_state_fails(self):
        with open(os.path.join(self.root, "RULES.md"), "w") as fh:
            fh.write("Run `python3 tools/one.py --check` before a pull request.\n")
        good = load_manifest_checks([chk("one", "python3 tools/one.py --check", required_source="rule RULES.md: x")])
        bad = load_manifest_checks([chk("two", "python3 tools/two.py --check", required_source="rule RULES.md: x")])
        missing_file = load_manifest_checks([chk("three", "true", required_source="rule NOPE.md: x")])
        self.assertEqual(verify.mirror_problems(good, [], self.root), [])
        self.assertTrue(verify.mirror_problems(bad, [], self.root))
        self.assertTrue(verify.mirror_problems(missing_file, [], self.root))

    def test_a_row_that_cites_nothing_fails(self):
        rows = load_manifest_checks([chk("orphan", "true", required_source="manual")])
        self.assertTrue(verify.mirror_problems(rows, [], self.root))


@unittest.skipUnless(os.path.isdir(WORKFLOWS), "the workflows are not in this tree")
class RealMirrorTests(unittest.TestCase):
    """The checks in manifest.json against this repository's own workflows and rules."""

    @classmethod
    def setUpClass(cls):
        cls.rows = verify.load_manifest(SKILL)["checks"]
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

    def test_a_package_added_to_the_real_workflow_fails_the_mirror(self):
        edited = [text.replace("sphinx myst-parser sphinxcontrib-plantuml", "sphinx myst-parser sphinxcontrib-plantuml extra-pkg")
                  for text in self.workflows]
        self.assertNotEqual(edited, self.workflows)
        found = verify.mirror_problems(self.rows, edited, REPO)
        self.assertTrue(any("extra-pkg" in p for p in found), found)

    def test_a_package_dropped_from_the_real_workflow_leaves_a_row_with_no_source(self):
        edited = [text.replace("sphinx myst-parser sphinxcontrib-plantuml", "sphinx myst-parser") for text in self.workflows]
        found = verify.mirror_problems(self.rows, edited, REPO)
        self.assertTrue(any("sphinxcontrib" in p and "does not install" in p for p in found), found)

    def test_the_sphinx_row_checks_all_three_packages_ci_installs(self):
        command = next(r["command"] for r in self.rows if r["name"] == "sphinx")
        for name in ("sphinx-build", "myst_parser", "sphinxcontrib.plantuml"):
            self.assertIn(name, command)
        weaker = [dict(r, command="sphinx-build --version") if r["name"] == "sphinx" else r for r in self.rows]
        found = verify.mirror_problems(weaker, self.workflows, REPO)
        self.assertTrue(any("myst-parser" in p for p in found), found)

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


# A stand-in for tools/skill_manager.py. Like the real one it prints `Skill manager: <url>?token=<token>` on stdout,
# needs the token (query for the page, X-Board-Token for /api/), puts the token in the page and in JSON bodies, and
# on SIGTERM prints a last line (here with the token again). The token is also written to $STUB_TOKEN_OUT, a file
# outside the repository, so a test can look for it. STUB_OPEN=1 makes it skip the check, as a broken server would.
MANAGER_STUB = '''\
import http.server, os, secrets, signal, sys, json
token = secrets.token_hex(12)
if os.environ.get("STUB_TOKEN_OUT"):
    with open(os.environ["STUB_TOKEN_OUT"], "w") as fh:
        fh.write(token)


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, body, kind="application/json"):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path.startswith("/api/"):
            allowed = self.headers.get("X-Board-Token") == token
        else:
            allowed = query == "token=" + token
        if not allowed and not os.environ.get("STUB_OPEN"):
            return self.reply(403, json.dumps({"error": "forbidden"}))
        if path == "/":
            return self.reply(200, "<html><title>Stub board</title><script>const T = '%s'; link = '?token=' + T;</script></html>" % token, "text/html")
        if path in ("/api/state", "/api/catalog", "/api/results", "/api/reviews", "/api/installed", "/api/job"):
            return self.reply(200, json.dumps({"path": path, "token": token, "home": os.environ.get("HOME")}))
        self.reply(404, json.dumps({"error": "not found"}))


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
print("Skill manager: http://127.0.0.1:%d/?token=%s" % (server.server_address[1], token), flush=True)
print("Only this machine can reach it. Press Ctrl+C to stop.", flush=True)


def stop(signum, frame):
    raise KeyboardInterrupt


signal.signal(signal.SIGTERM, stop)
try:
    server.serve_forever()
except KeyboardInterrupt:
    print("\\nstopped (token %s)" % token, flush=True)
'''


PROBES_STUB = '''\
def run_area(area_name, cli, root, run_path):
    if area_name == "skill-manager":
        try:
            _, summary = cli.probe_manager(root, run_path)
        except cli.Fail as exc:
            return "failed", str(exc)
        return "passed", summary
    if area_name in ("alpha", "beta"):
        meta = cli.save_capture(
            root, run_path, "probe-" + area_name, "true",
            lambda: cli.run_command(["true"], root, run_path), [],
        )
        if meta["exit"] != 0:
            return "failed", "capture failed"
        return "passed", "%s probe passed" % area_name
    return "not run", "no probe for %s" % area_name
'''


class Sandbox(unittest.TestCase):
    """A temporary git repository holding a copy of the CLI and a synthetic verification harness."""

    DEFAULT_CHECKS = [
        chk("always-ok", "true"),
        chk("src-only", "true", applies=["src/**"], required=False, required_source="none"),
    ]
    DEFAULT_AREAS = [
        {"name": "alpha", "file": "alpha.md", "summary": "the alpha area.",
         "owns": ["src/a.py"], "uses": ["src/shared.py"]},
        {"name": "beta", "file": "beta.md", "summary": "the beta area.",
         "owns": ["src/b.py"], "uses": ["src/shared.py"]},
    ]
    DEFAULT_UNMAPPED = ["docs/ignored.md"]
    INDEX = ("# Feature map\n\n## Index\n\n"
             "- [alpha](alpha.md) — owns: `src/a.py` — uses: `src/shared.py` — the alpha area.\n"
             "- [beta](beta.md) — owns: `src/b.py` — uses: `src/shared.py` — the beta area.\n")

    def set_manifest(self, checks=None, areas=None, unmapped=None, repo=None):
        payload = {
            "schema_version": 1,
            "name": "demo",
            "checks": self.DEFAULT_CHECKS if checks is None else checks,
            "areas": self.DEFAULT_AREAS if areas is None else areas,
            "intentionally_unmapped": self.DEFAULT_UNMAPPED if unmapped is None else unmapped,
        }
        self.write(".github/verification/manifest.json", json.dumps(payload, indent=2) + "\n", repo)

    def make_repo(self):
        """A new temporary repository with the CLI, synthetic harness, and stub builders; returns (repo, cli)."""
        repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, repo, True)
        git(repo, "init", "-q")
        harness = os.path.join(repo, ".github", "verification")
        os.makedirs(os.path.join(harness, "probes"))
        os.makedirs(os.path.join(harness, "features"))
        shutil.copy(SCRIPT, os.path.join(harness, "verify"))
        self.write(".github/verification/README.md", "# Demo harness\n\n## Isolation\nx\n", repo)
        self.write(".github/verification/probes/__init__.py", "", repo)
        self.write(".github/verification/probes/registry.py", PROBES_STUB, repo)
        self.write(".github/verification/features/README.md", self.INDEX, repo)
        self.set_manifest(repo=repo)
        self.write("tools/build_site.py", SITE_STUB, repo)
        self.write("tools/skill_manager.py", MANAGER_STUB, repo)
        for name in ("src/a.py", "src/b.py", "src/shared.py", "src/c.py", "docs/x.md", "docs/ignored.md"):
            self.write(name, "x = 1\n", repo)
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "base")
        return repo, os.path.join(harness, "verify")

    def setUp(self):
        self.repo, self.cli = self.make_repo()

    def write(self, rel, text, repo=None):
        path = os.path.join(repo or self.repo, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def run_cli(self, *args, ok=None, repo=None, cli=None, env=None):
        environment = dict(os.environ)
        environment.update(env or {})
        proc = subprocess.run([sys.executable, cli or self.cli] + list(args), cwd=repo or self.repo,
                              capture_output=True, text=True, env=environment)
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

    def test_the_manifest_is_required(self):
        os.remove(os.path.join(self.repo, ".github/verification/manifest.json"))
        proc = self.run_cli("affected", "HEAD")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("unreadable manifest", proc.stderr)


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

    def test_a_current_pointer_that_leaves_the_evidence_folder_is_refused(self):
        self.run_cli("doctor", ok=True)
        outside = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outside, True)
        os.makedirs(os.path.join(self.repo, "x"))
        pointer = os.path.join(self.repo, ".verify", "CURRENT")
        for value in (outside, "../x", "..", ".", "", "20261208T000000000-zzzz", os.path.join(outside, "..")):
            with open(pointer, "w") as fh:
                fh.write(value + "\n")
            for command in (("report",), ("capture", "evil", "--", "echo", "hi"), ("stop",)):
                proc = self.run_cli(*command)
                self.assertNotEqual(proc.returncode, 0, "%r with %s" % (value, command))
            self.assertEqual(os.listdir(outside), [], "wrote into " + outside)
            self.assertEqual(os.listdir(os.path.join(self.repo, "x")), [])

    def test_a_symlinked_run_folder_pointing_outside_is_refused(self):
        outside = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outside, True)
        os.makedirs(os.path.join(self.repo, ".verify"))
        run_id = "20261208T000000000-abcd"
        os.symlink(outside, os.path.join(self.repo, ".verify", run_id))
        with open(os.path.join(self.repo, ".verify", "CURRENT"), "w") as fh:
            fh.write(run_id + "\n")
        self.assertNotEqual(self.run_cli("capture", "evil", "--", "echo", "hi").returncode, 0)
        self.assertEqual(os.listdir(outside), [])

    def test_the_run_id_doctor_writes_is_accepted(self):
        self.run_cli("doctor", ok=True)
        self.run_cli("report", ok=True)


FAKE_BROWSER = """#!%(python)s
import os, sys
with open(os.environ["FAKE_BROWSER_LOG"], "a") as log:
    log.write(os.path.basename(sys.argv[0]) + " " + " ".join(sys.argv[1:]) + "\\n")
if os.environ.get("FAKE_BROWSER_MODE") == "empty":
    sys.exit(0)
for arg in sys.argv[1:]:
    if arg.startswith("--screenshot="):
        with open(arg.split("=", 1)[1], "wb") as out:
            out.write(b"\\x89PNG\\r\\n\\x1a\\n" + b"fake")
"""


FAKE_NODE = """#!%(python)s
import sys
if sys.argv[1:] == ["-e", "require('playwright')"]:
    sys.exit(0)
sys.stderr.write("playwright: browser executable missing\\n")
sys.exit(1)
"""


class ScreenshotTests(Sandbox):
    """`capture --screenshot` with no Playwright: a Chrome or Chromium binary on PATH, else `not run` with exit 3."""

    def bin_dir(self, *browsers, node=False):
        """A PATH that holds git and the named fake browsers and nothing else, so no node and no real browser.
        With `node` it also holds a fake node that loads `playwright` but fails to take the screenshot."""
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        os.symlink(shutil.which("git"), os.path.join(folder, "git"))
        if node:
            path = os.path.join(folder, "node")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(FAKE_NODE % {"python": sys.executable})
            os.chmod(path, 0o755)
        for name in browsers:
            path = os.path.join(folder, name)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(FAKE_BROWSER % {"python": sys.executable})
            os.chmod(path, 0o755)
        return folder

    def shoot(self, folder, mode=""):
        log = os.path.join(folder, "browser.log")
        proc = self.run_cli("capture", "shot", "--screenshot", "http://127.0.0.1:9/page",
                            env={"PATH": folder, "FAKE_BROWSER_LOG": log, "FAKE_BROWSER_MODE": mode})
        return proc, log

    def test_a_chromium_binary_on_path_writes_a_png(self):
        self.run_cli("doctor", ok=True)
        folder = self.bin_dir("chromium")
        proc, log = self.shoot(folder)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("screenshot", proc.stdout)
        with open(os.path.join(self.run_path(), "shot.png"), "rb") as fh:
            self.assertEqual(fh.read(8), b"\x89PNG\r\n\x1a\n")
        with open(log, encoding="utf-8") as fh:
            called = fh.read()
        self.assertIn("--headless", called)
        self.assertIn("--screenshot=", called)
        self.assertIn("http://127.0.0.1:9/page", called)

    def test_google_chrome_is_tried_before_chromium(self):
        self.run_cli("doctor", ok=True)
        folder = self.bin_dir("chromium", "google-chrome")
        proc, log = self.shoot(folder)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        with open(log, encoding="utf-8") as fh:
            self.assertTrue(fh.read().startswith("google-chrome "))

    def test_with_no_browser_tool_it_is_not_run_with_the_reason_and_exit_3(self):
        self.run_cli("doctor", ok=True)
        folder = self.bin_dir()
        proc, _ = self.shoot(folder)
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        self.assertIn("screenshot not run", proc.stderr)
        self.assertIn("none of google-chrome, chromium, chromium-browser is on PATH", proc.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.run_path(), "shot.png")))
        with open(os.path.join(self.run_path(), "shot.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["result"], "not run")

    def test_a_browser_that_writes_no_image_is_not_reported_as_a_screenshot(self):
        self.run_cli("doctor", ok=True)
        folder = self.bin_dir("chromium")
        proc, _ = self.shoot(folder, mode="empty")
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        self.assertIn("screenshot not run", proc.stderr)
        self.assertNotIn("screenshot .verify", proc.stdout)

    def test_playwright_that_loads_but_fails_falls_back_to_chromium_on_path(self):
        self.run_cli("doctor", ok=True)
        folder = self.bin_dir("chromium", node=True)
        proc, log = self.shoot(folder)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("(chromium)", proc.stdout)
        with open(os.path.join(self.run_path(), "shot.png"), "rb") as fh:
            self.assertEqual(fh.read(8), b"\x89PNG\r\n\x1a\n")
        with open(log, encoding="utf-8") as fh:
            self.assertIn("--screenshot=", fh.read())

    def test_playwright_that_fails_with_no_browser_on_path_is_not_run_and_says_both(self):
        self.run_cli("doctor", ok=True)
        proc, _ = self.shoot(self.bin_dir(node=True))
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        self.assertIn("Playwright loaded but took no screenshot (playwright: browser executable missing)", proc.stderr)
        self.assertIn("none of google-chrome, chromium, chromium-browser is on PATH", proc.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.run_path(), "shot.png")))

    def test_playwright_and_chromium_both_failing_is_not_run_and_says_both(self):
        self.run_cli("doctor", ok=True)
        proc, _ = self.shoot(self.bin_dir("chromium", node=True), mode="empty")
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        self.assertIn("Playwright loaded but took no screenshot", proc.stderr)
        self.assertIn("chromium took no screenshot", proc.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.run_path(), "shot.png")))


class RunLifecycleTests(Sandbox):
    def test_doctor_starts_a_run_and_makes_it_the_current_one(self):
        self.run_cli("doctor", ok=True)
        first = self.run_path()
        self.assertTrue(os.path.isfile(os.path.join(first, "fingerprint")))
        self.run_cli("doctor", ok=True)
        second = self.run_path()
        self.assertNotEqual(first, second)
        self.assertTrue(os.path.isfile(os.path.join(second, "fingerprint")))
        self.assertNotEqual(self.run_cli("url", "site").returncode, 0, "a new run has no site")

    def test_url_prints_the_started_site_and_fails_once_it_is_stopped(self):
        self.run_cli("doctor", ok=True)
        self.addCleanup(self.run_cli, "stop")
        self.run_cli("start", "site", ok=True)
        url = self.run_cli("url", "site", ok=True).stdout.strip()
        self.assertRegex(url, r"^http://127\.0\.0\.1:\d+$")
        self.assertEqual(self.run_cli("url", "site", ok=True).stdout.strip(), url)
        self.run_cli("stop", ok=True)
        self.assertNotEqual(self.run_cli("url", "site").returncode, 0)


def feature_file(title, states):
    """A feature file with the seven sections and, when given, a `## States` section after `Expected behavior`."""
    return ("# %s\n\nThe %s area.\n\n## Sub-features\n- x: y.\n\n## How to get to it (user POV)\n- x.\n\n"
            "## Driving it\n- x.\n\n## Expected behavior\n- x. [observed]\n\n%s## Suspected bugs\n- None.\n\n"
            "## Open questions\n- None.\n\n## Gotchas\n- None.\n") % (title, title, states)


TOY_DIAGRAM = """```mermaid
stateDiagram-v2
    [*] --> A
    A --> B: go
    A --> C: jump
    B --> A: back
    C --> A: back
```
"""


SETUP_RAN = 'touch "$EXPLORE_DIR/setup-ran"'


def toy_states(check_go="true", source_go="[confirmed: spec doc/x.md]", diagram=TOY_DIAGRAM, back_source="[confirmed: spec doc/x.md]",
               setup=SETUP_RAN, extra_rows=""):
    return ("## States\n\n%s\nSetup: `" + setup + "`\nTeardown: `touch \"$EXPLORE_DIR/teardown-ran\"`\n\n"
            "| From | Event | To | Drive | Check | Source |\n| ---- | ----- | -- | ----- | ----- | ------ |\n"
            "| A | go | B | `true` | `%s` | %s |\n"
            "| A | jump | C | `true` | `true` | [confirmed: spec doc/x.md] |\n"
            "| B | back | A | `true` | `true` | %s |\n"
            "| C | back | A | `true` | `true` | [confirmed: spec doc/x.md] |\n" + extra_rows + "\n") % (diagram, check_go, source_go, back_source)


class TerminalEdgeTests(unittest.TestCase):
    """A diagram edge to `[*]` is compared with the table like any other."""

    ROWS = ("| From | Event | To | Drive | Check | Source |\n| ---- | ----- | -- | ----- | ----- | ------ |\n"
            "| A | go | B | `true` | `true` | [observed] |\n")

    def states(self, diagram_lines, rows=""):
        return "## States\n\n```mermaid\nstateDiagram-v2\n    [*] --> A\n    A --> B: go\n%s```\n\n%s%s" % (diagram_lines, self.ROWS, rows)

    def test_a_labelled_terminal_edge_with_a_matching_row_is_accepted(self):
        text = self.states("    B --> [*]: done\n", "| B | done | [*] | `true` | `true` | [observed] |\n")
        states = verify.parse_states(text, "toy")
        self.assertIn(("B", "done", "[*]"), [(t["from"], t["event"], t["to"]) for t in states["transitions"]])

    def test_a_terminal_edge_with_no_table_row_is_refused(self):
        with self.assertRaises(verify.Fail) as caught:
            verify.parse_states(self.states("    B --> [*]: done\n"), "toy")
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("the diagram and the table differ", str(caught.exception))
        self.assertIn("('B', 'done', '[*]')", str(caught.exception))

    def test_a_table_row_to_the_end_state_with_no_edge_is_refused(self):
        with self.assertRaises(verify.Fail) as caught:
            verify.parse_states(self.states("", "| B | done | [*] | `true` | `true` | [observed] |\n"), "toy")
        self.assertIn("the diagram and the table differ", str(caught.exception))

    def test_an_unlabelled_terminal_edge_is_refused_like_any_unlabelled_arrow(self):
        with self.assertRaises(verify.Fail) as caught:
            verify.parse_states(self.states("    B --> [*]\n"), "toy")
        self.assertIn("has no event label", str(caught.exception))

    def test_a_terminal_edge_with_a_different_label_than_the_row_is_refused(self):
        text = self.states("    B --> [*]: done\n", "| B | finish | [*] | `true` | `true` | [observed] |\n")
        with self.assertRaises(verify.Fail):
            verify.parse_states(text, "toy")


class ExploreTests(Sandbox):
    """`explore`: a seeded walk over `## States`, replayable, in its own folder, with Teardown always run."""

    def add_area(self, name, text, owns="src/c.py", on_base=True):
        """Write and commit an area. With `on_base` the committed state is also `origin/main`, so its commands are not new."""
        features = ".github/verification/features/"
        self.write(features + name + ".md", text)
        mpath = os.path.join(self.repo, ".github", "verification", "manifest.json")
        manifest = json.loads(slurp(mpath))
        if not any(a["name"] == name for a in manifest["areas"]):
            manifest["areas"].append({
                "name": name, "file": name + ".md", "summary": "the %s area." % name,
                "owns": [owns], "uses": [],
            })
            self.write(".github/verification/manifest.json", json.dumps(manifest, indent=2) + "\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "add " + name)
        if on_base:
            git(self.repo, "update-ref", "refs/remotes/origin/main", "HEAD")

    def steps(self, out):
        return [ln for ln in out.splitlines() if ln.startswith("step ")]

    def test_the_same_seed_replays_the_same_steps(self):
        self.add_area("toy", feature_file("Toy", toy_states()))
        first = self.run_cli("explore", "toy", "--seed", "7", "--steps", "12", ok=True)
        again = self.run_cli("explore", "toy", "--seed", "7", "--steps", "12", "--replace", ok=True)
        self.assertIn("seed 7", first.stdout)
        self.assertIn("seed: 7", first.stdout)
        self.assertEqual(len(self.steps(first.stdout)), 12)
        self.assertEqual(self.steps(first.stdout), self.steps(again.stdout))
        walks = {tuple(self.steps(self.run_cli("explore", "toy", "--seed", str(n), "--steps", "12", ok=True).stdout)) for n in range(1, 6)}
        self.assertGreater(len(walks), 1, "different seeds should not all take the same walk")
        self.assertIn("explore toy --seed 7 --steps 12", first.stdout)

    def test_without_a_seed_the_seed_is_printed_and_replays(self):
        self.add_area("toy", feature_file("Toy", toy_states()))
        first = self.run_cli("explore", "toy", "--steps", "6", ok=True).stdout
        seed = re.search(r"seed: (\d+)", first).group(1)
        again = self.run_cli("explore", "toy", "--steps", "6", "--seed", seed, "--replace", ok=True).stdout
        self.assertEqual(self.steps(first), self.steps(again))

    def test_a_diagram_and_a_table_that_differ_are_refused(self):
        wrong = TOY_DIAGRAM.replace("    C --> A: back\n", "")
        self.add_area("toy", feature_file("Toy", toy_states(diagram=wrong)))
        proc = self.run_cli("explore", "toy", "--seed", "1")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("the diagram and the table differ", proc.stderr)
        self.assertIn("C", proc.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".verify", "explore-toy-1")), "nothing ran")
        doctor = self.run_cli("doctor")
        self.assertNotEqual(doctor.returncode, 0)
        self.assertIn("the diagram and the table differ", doctor.stderr)

    def test_an_area_without_states_or_with_no_confirmed_transition_is_refused(self):
        self.add_area("plain", feature_file("Plain", ""))
        proc = self.run_cli("explore", "plain")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("no `## States` section", proc.stderr)
        self.assertEqual(self.run_cli("explore", "nothing").returncode, 2)
        observed = toy_states(source_go="[observed]").replace("[confirmed: spec doc/x.md]", "[observed]")
        self.add_area("obs", feature_file("Obs", observed))
        proc = self.run_cli("explore", "obs")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--include-observed", proc.stderr)

    def test_a_failed_check_exits_non_zero_prints_the_replay_command_and_tears_down(self):
        self.add_area("toy", feature_file("Toy", toy_states(check_go="false")))
        proc = None
        for seed in range(1, 40):
            proc = self.run_cli("explore", "toy", "--seed", str(seed), "--steps", "10")
            if proc.returncode != 0:
                break
        self.assertNotEqual(proc.returncode, 0, "some seed must take the failing transition")
        self.assertIn("result: FAILED", proc.stdout)
        self.assertIn("A --go--> B [confirmed]", proc.stdout)
        self.assertRegex(proc.stdout, r"seed: \d+")
        self.assertRegex(proc.stdout, r"steps taken: \d+")
        replay = re.search(r"replay: (.*)", proc.stdout).group(1)
        self.assertIn("explore toy --seed %d --steps 10" % seed, replay)
        again = self.run_cli(*replay.split(" ")[1:])
        self.assertEqual(again.returncode, proc.returncode)
        self.assertEqual(self.steps(again.stdout), self.steps(proc.stdout))
        folder = os.path.join(self.repo, ".verify", "explore-toy-%d" % seed)
        self.assertTrue(os.path.isfile(os.path.join(folder, "setup-ran")))
        self.assertTrue(os.path.isfile(os.path.join(folder, "teardown-ran")), "Teardown runs after a failure")

    def test_an_observed_failure_is_suspected_and_exits_zero(self):
        states = toy_states(check_go="false", source_go="[observed]")
        self.add_area("toy", feature_file("Toy", states))
        by_default = self.run_cli("explore", "toy", "--seed", "3", "--steps", "10")
        self.assertEqual(by_default.returncode, 0, by_default.stdout + by_default.stderr)
        self.assertNotIn("A --go--> B", by_default.stdout, "an observed transition is not walked without the flag")
        suspected = None
        for seed in range(1, 40):
            proc = self.run_cli("explore", "toy", "--seed", str(seed), "--steps", "10", "--include-observed")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            if "suspected" in proc.stdout:
                suspected = proc
                break
        self.assertIsNotNone(suspected, "some seed must take the failing observed transition")
        self.assertIn("A --go--> B [observed] drive 0, check suspected", suspected.stdout)
        self.assertIn("result: suspected", suspected.stdout)

    def test_the_current_run_and_the_checkout_are_unchanged(self):
        self.add_area("toy", feature_file("Toy", toy_states()))
        self.run_cli("doctor", ok=True)
        status = ["status", "--porcelain", "--", ".", ":(exclude).verify"]
        before = (git(self.repo, *status), git(self.repo, "rev-parse", "HEAD"), git(self.repo, "worktree", "list"),
                  git(self.repo, "branch", "--list"), slurp(os.path.join(self.repo, ".verify", "CURRENT")),
                  sorted(os.listdir(os.path.join(self.repo, ".verify"))))
        self.run_cli("explore", "toy", "--seed", "5", "--steps", "6", ok=True)
        after = (git(self.repo, *status), git(self.repo, "rev-parse", "HEAD"), git(self.repo, "worktree", "list"),
                 git(self.repo, "branch", "--list"), slurp(os.path.join(self.repo, ".verify", "CURRENT")),
                 sorted(os.listdir(os.path.join(self.repo, ".verify"))))
        self.assertEqual(after[:5], before[:5])
        self.assertEqual(after[5], sorted(before[5] + ["explore-toy-5"]))
        run_files = os.listdir(self.run_path())
        self.assertEqual(run_files, ["fingerprint"], "no capture of the walk lands in the current run")

    def test_the_kits_own_lifecycle_walks_in_a_temporary_worktree(self):
        harness_doc = os.path.join(SKILL, "features", "verification-harness.md")
        self.add_area("verification-harness", slurp(harness_doc))
        self.addCleanup(subprocess.run, ["git", "-C", self.repo, "worktree", "prune"], capture_output=True)
        before = git(self.repo, "worktree", "list")
        proc = self.run_cli("explore", "verification-harness", "--seed", "7", "--steps", "10")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(len(self.steps(proc.stdout)), 10, proc.stdout)
        self.assertIn("seed: 7", proc.stdout)
        self.assertEqual(git(self.repo, "worktree", "list"), before, "the temporary worktree is removed")
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".verify", "explore-verification-harness-7", "wt")))
        again = self.run_cli("explore", "verification-harness", "--seed", "7", "--steps", "10", "--replace", ok=True)
        self.assertEqual(self.steps(again.stdout), self.steps(proc.stdout))

    def test_clean_lists_a_walk_folder_and_it_does_not_count_toward_keep(self):
        self.add_area("toy", feature_file("Toy", toy_states()))
        self.run_cli("doctor", ok=True)
        self.run_cli("explore", "toy", "--seed", "2", "--steps", "2", ok=True)
        out = self.run_cli("clean", "--keep", "5", ok=True).stdout
        self.assertIn("would delete .verify/explore-toy-2", out)
        self.run_cli("clean", "--keep", "5", "--yes", ok=True)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".verify", "explore-toy-2")))
        self.assertTrue(os.path.isdir(self.run_path()))


    # -- gap C: commands that are new or changed against the base are shown and refused unless --trust

    def test_unchanged_commands_run_without_trust(self):
        self.add_area("toy", feature_file("Toy", toy_states()))
        proc = self.run_cli("explore", "toy", "--seed", "1", "--steps", "3")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(os.path.isfile(os.path.join(self.repo, ".verify", "explore-toy-1", "setup-ran")))

    def test_a_changed_check_is_printed_and_refused_and_nothing_runs(self):
        self.add_area("toy", feature_file("Toy", toy_states()))
        self.add_area("toy", feature_file("Toy", toy_states(check_go="echo changed-check")), on_base=False)
        proc = self.run_cli("explore", "toy", "--seed", "1", "--steps", "3")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("echo changed-check", proc.stderr)
        self.assertIn("Check of A --go--> B", proc.stderr)
        self.assertIn("--trust", proc.stderr)
        self.assertNotIn("Setup", proc.stderr, "an unchanged command is not listed")
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".verify", "explore-toy-1")), "nothing ran, not even Setup")

    def test_a_changed_setup_is_refused_too(self):
        self.add_area("toy", feature_file("Toy", toy_states()))
        self.add_area("toy", feature_file("Toy", toy_states(setup="echo changed-setup")), on_base=False)
        proc = self.run_cli("explore", "toy", "--seed", "1")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("Setup: echo changed-setup", proc.stderr)

    def test_trust_runs_a_changed_check(self):
        self.add_area("toy", feature_file("Toy", toy_states()))
        marker = 'touch "$EXPLORE_DIR/changed-check-ran"'
        self.add_area("toy", feature_file("Toy", toy_states(check_go=marker)), on_base=False)
        refused = self.run_cli("explore", "toy", "--seed", "1", "--steps", "10")
        self.assertEqual(refused.returncode, 2)
        for seed in range(1, 30):
            proc = self.run_cli("explore", "toy", "--seed", str(seed), "--steps", "10", "--trust", "--replace")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            if os.path.isfile(os.path.join(self.repo, ".verify", "explore-toy-%d" % seed, "changed-check-ran")):
                self.assertNotIn("--trust", re.search(r"replay: (.*)", proc.stdout).group(1), "a replay is reviewed again")
                return
        self.fail("some seed must take the changed transition")

    def test_an_area_the_base_does_not_have_counts_as_all_new(self):
        self.add_area("toy", feature_file("Toy", toy_states()), on_base=False)
        proc = self.run_cli("explore", "toy", "--seed", "1")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn("Setup: touch", proc.stderr)
        self.assertIn("Teardown: touch", proc.stderr)
        self.assertEqual(proc.stderr.count("Drive of "), 4)
        self.assertEqual(proc.stderr.count("Check of "), 4)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".verify", "explore-toy-1")))

    def test_base_overrides_the_default_base(self):
        self.add_area("toy", feature_file("Toy", toy_states()))
        self.add_area("toy", feature_file("Toy", toy_states(check_go="echo changed-check")), on_base=False)
        self.assertEqual(self.run_cli("explore", "toy", "--seed", "1").returncode, 2)
        proc = self.run_cli("explore", "toy", "--seed", "1", "--base", "HEAD")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(self.run_cli("explore", "toy", "--seed", "1", "--base=--bad").returncode, 2)

    def test_a_check_does_not_see_a_secret_set_in_the_parent_environment(self):
        dump = 'env > "$EXPLORE_DIR/env.txt"'
        self.add_area("toy", feature_file("Toy", toy_states(setup=dump)))
        secrets = {"MY_API_TOKEN": "tok-123", "AWS_SECRET_ACCESS_KEY": "aws-456", "GITHUB_TOKEN": "gh-789", "LC_ALL": "C"}
        proc = self.run_cli("explore", "toy", "--seed", "1", "--steps", "2", env=secrets)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        seen = slurp(os.path.join(self.repo, ".verify", "explore-toy-1", "env.txt"))
        for name in ("MY_API_TOKEN", "AWS_SECRET_ACCESS_KEY", "GITHUB_TOKEN"):
            self.assertNotIn(name, seen)
        for name in ("PATH=", "HOME=", "V=", "EXPLORE_DIR=", "VERIFY_RUN=", "LC_ALL=C"):
            self.assertIn(name, seen)

    def test_a_check_that_needs_the_secret_fails_because_it_is_scrubbed(self):
        self.add_area("toy", feature_file("Toy", toy_states(check_go='test -n "$MY_API_TOKEN"')))
        for seed in range(1, 30):
            proc = self.run_cli("explore", "toy", "--seed", str(seed), "--steps", "10", env={"MY_API_TOKEN": "tok"})
            if proc.returncode != 0:
                self.assertIn("result: FAILED", proc.stdout)
                return
        self.fail("a Check that needs the parent's secret must fail: the variable is not passed down")

    # -- gap E: one folder per area and seed

    def test_two_areas_with_the_same_seed_keep_both_folders(self):
        self.add_area("toy", feature_file("Toy", toy_states()))
        self.add_area("toy2", feature_file("Toy2", toy_states()))
        self.run_cli("explore", "toy", "--seed", "4", "--steps", "2", ok=True)
        self.run_cli("explore", "toy2", "--seed", "4", "--steps", "2", ok=True)
        for name in ("explore-toy-4", "explore-toy2-4"):
            self.assertTrue(os.path.isfile(os.path.join(self.repo, ".verify", name, "setup-ran")), name)

    def test_rerunning_the_same_area_and_seed_is_refused_without_replace_and_keeps_the_folder(self):
        self.add_area("toy", feature_file("Toy", toy_states()))
        self.run_cli("explore", "toy", "--seed", "4", "--steps", "2", ok=True)
        folder = os.path.join(self.repo, ".verify", "explore-toy-4")
        keep = os.path.join(folder, "my-notes")
        with open(keep, "w") as fh:
            fh.write("evidence\n")
        proc = self.run_cli("explore", "toy", "--seed", "4", "--steps", "2")
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn(".verify/explore-toy-4", proc.stderr)
        self.assertIn("--replace", proc.stderr)
        self.assertIn("clean", proc.stderr)
        self.assertTrue(os.path.isfile(keep), "a refused run deletes nothing")
        self.run_cli("explore", "toy", "--seed", "4", "--steps", "2", "--replace", ok=True)
        self.assertFalse(os.path.exists(keep), "--replace overwrites the folder")
        self.assertTrue(os.path.isfile(os.path.join(folder, "setup-ran")))

    def test_the_replay_line_names_the_area_and_seed_folder_and_replace(self):
        self.add_area("toy", feature_file("Toy", toy_states()))
        out = self.run_cli("explore", "toy", "--seed", "4", "--steps", "2", ok=True).stdout
        self.assertIn("--seed 4 --steps 2 --replace", re.search(r"replay: (.*)", out).group(1))
        self.assertIn("evidence: .verify/explore-toy-4", out)

    # -- gap F: `[*]` ends the walk

    def test_a_walk_that_reaches_the_end_state_stops(self):
        diagram = TOY_DIAGRAM.replace("    C --> A: back\n", "    C --> A: back\n    C --> [*]: quit\n")
        rows = "| C | quit | [*] | `true` | `true` | [confirmed: spec doc/x.md] |\n"
        self.add_area("toy", feature_file("Toy", toy_states(diagram=diagram, extra_rows=rows)))
        for seed in range(1, 60):
            out = self.run_cli("explore", "toy", "--seed", str(seed), "--steps", "30", ok=True).stdout
            if "C --quit--> [*]" in out:
                self.assertIn("stop: reached the end state [*]", out)
                self.assertLess(len(self.steps(out)), 30)
                self.assertIn("result: passed", out)
                return
        self.fail("some seed must reach the end state")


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


PROBE_LABELS = ("manager-page", "manager-state", "manager-catalog", "manager-results", "manager-reviews",
                "manager-installed", "manager-job")


class ProbeTests(Sandbox):
    """`probe manager`: the token lives in the CLI's memory only, never in a file and never on stdout."""

    def probe(self, **env):
        token_file = os.path.join(tempfile.mkdtemp(), "token")
        self.addCleanup(shutil.rmtree, os.path.dirname(token_file), True)
        self.run_cli("doctor", ok=True)
        env["STUB_TOKEN_OUT"] = token_file
        proc = self.run_cli("probe", "manager", env=env)
        token = slurp(token_file) if os.path.exists(token_file) else None
        return proc, token

    def files_under(self, folder):
        for root, _, names in os.walk(folder):
            for name in names:
                yield os.path.join(root, name)

    def test_no_file_under_the_run_folder_and_nothing_printed_contains_the_token(self):
        proc, token = self.probe()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(token and len(token) >= 16)
        self.assertNotIn(token, proc.stdout)
        self.assertNotIn(token, proc.stderr)
        run = self.run_path()
        files = list(self.files_under(run))
        self.assertTrue(files)
        for path in files:
            with open(path, "rb") as fh:
                self.assertNotIn(token.encode(), fh.read(), path)
        self.assertEqual([p for p in files if os.path.basename(p) in ("manager.token", "manager.json")], [])

    def test_it_saves_the_status_and_body_of_every_read_only_get_and_the_refusal(self):
        proc, token = self.probe()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        run = self.run_path()
        for label in PROBE_LABELS:
            meta = json.loads(slurp(os.path.join(run, label + ".json")))
            self.assertEqual(meta["status"], 200, label)
            self.assertEqual(meta["exit"], 0, label)
            self.assertTrue(meta["command"].startswith("GET /"), meta["command"])
            self.assertTrue(slurp(os.path.join(run, label + ".stdout")), label)
        self.assertIn("<token>", slurp(os.path.join(run, "manager-state.stdout")))
        self.assertIn("Stub board", slurp(os.path.join(run, "manager-page.stdout")))
        refused = json.loads(slurp(os.path.join(run, "manager-no-token.json")))
        self.assertEqual((refused["status"], refused["exit"]), (403, 0))
        report = self.run_cli("report", ok=True).stdout
        for label in PROBE_LABELS + ("manager-no-token",):
            self.assertIn(label, report)

    def test_the_server_runs_with_the_run_folders_home_and_is_stopped_afterwards(self):
        proc, token = self.probe()
        run = self.run_path()
        state = slurp(os.path.join(run, "manager-state.stdout"))
        self.assertIn(os.path.join(run, "home"), state)
        log = slurp(os.path.join(run, "manager.log"))
        self.assertIn("stopped", log)
        self.assertIn("Skill manager: http://127.0.0.1:", log)
        self.assertNotIn(token, log)
        self.assertNotIn("token=", log)
        self.assertEqual(self.run_cli("stop", ok=True).stdout.strip(), "stopped: nothing was running")

    def test_a_server_that_does_not_refuse_the_missing_token_fails_the_probe(self):
        proc, token = self.probe(STUB_OPEN="1")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("manager-no-token", proc.stderr + proc.stdout)
        run = self.run_path()
        for path in self.files_under(run):
            with open(path, "rb") as fh:
                self.assertNotIn(token.encode(), fh.read(), path)

    def test_a_manager_that_never_prints_its_url_fails_and_leaves_no_process(self):
        pid_file = os.path.join(tempfile.mkdtemp(), "pid")
        self.addCleanup(shutil.rmtree, os.path.dirname(pid_file), True)
        self.write("tools/skill_manager.py", "import os, time\nopen(os.environ['STUB_PID_OUT'], 'w').write(str(os.getpid()))\n"
                   "print('no url here', flush=True)\ntime.sleep(60)\n")
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("probe", "manager", env={"VERIFY_PROBE_WAIT": "2", "STUB_PID_OUT": pid_file})
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("did not print its address", proc.stderr)
        pid = int(slurp(pid_file))
        def alive():
            try:
                state = slurp("/proc/%d/stat" % pid).rsplit(")", 1)[1].split()[0]
            except OSError:
                return False
            return state != "Z"  # a zombie has stopped running; nobody has collected it yet

        for _ in range(50):
            if not alive():
                break
            time.sleep(0.1)
        else:
            os.kill(pid, 9)
            self.fail("the manager outlived the failed probe")

    def test_the_token_commands_and_the_manager_start_are_gone(self):
        self.run_cli("doctor", ok=True)
        self.assertNotEqual(self.run_cli("start", "manager").returncode, 0)
        self.assertNotEqual(self.run_cli("url", "manager", "--with-token").returncode, 0)
        self.assertNotEqual(self.run_cli("url", "manager").returncode, 0)
        with open(SCRIPT, encoding="utf-8") as fh:
            text = fh.read()
        for gone in ("manager.token", "--with-token", "{token:manager}", "{query:manager}", "scrub_log"):
            self.assertNotIn(gone, text)

    def test_redact_removes_the_token_and_its_query_form(self):
        self.assertEqual(verify.redact(b"a s3cret b ?token=s3cret", ["s3cret"]), b"a <token> b ?<token-removed>")


class CheckTests(Sandbox):
    def set_table(self, checks):
        self.set_manifest(checks=checks, areas=[], unmapped=[])

    def test_it_prints_one_line_per_row_and_exits_zero_when_every_required_row_passed(self):
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check", ok=True)
        for name in ("always-ok", "src-only"):
            self.assertRegex(proc.stdout, r"(?m)^%s\s" % name)
        self.assertRegex(proc.stdout, r"always-ok\s+yes\s+passed")

    def quick_table(self, failing=None):
        def marker(name):
            return chk(name, 'python3 -c "open(\'ran-%s\', \'w\').close(); raise SystemExit(%d)"' % (name, 1 if name == failing else 0))
        self.set_table([marker("lint-py312"), marker("lint-py313"), marker("site-tests-node18"), marker("site-tests-node22"),
                        marker("plain")])

    def ran(self, name):
        return os.path.exists(os.path.join(self.repo, "ran-" + name))

    def test_quick_skips_the_second_legs_says_so_and_never_counts_them(self):
        self.quick_table()
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check", "--quick", ok=True)
        for name in ("lint-py313", "site-tests-node18"):
            self.assertRegex(proc.stdout, r"%s\s+yes\s+skipped \(quick\)" % name)
            self.assertFalse(self.ran(name), name)
        for name in ("lint-py312", "site-tests-node22", "plain"):
            self.assertRegex(proc.stdout, r"%s\s+yes\s+passed" % name)
            self.assertTrue(self.ran(name), name)
        self.assertIn("quick run: 2 row(s) skipped; this is not the CI parity run", proc.stdout)

    def test_a_full_check_still_runs_every_row_and_prints_no_quick_line(self):
        self.quick_table()
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check")
        # A machine without Node 18 reports that row `not run`; every other row runs, the 3.13 twin included.
        for name in ("lint-py312", "lint-py313", "site-tests-node22", "plain"):
            self.assertTrue(self.ran(name), name)
            self.assertRegex(proc.stdout, r"%s\s+yes\s+passed" % name)
        self.assertRegex(proc.stdout, r"site-tests-node18\s+yes\s+(passed|not run)")
        self.assertNotIn("skipped (quick)", proc.stdout)
        self.assertNotIn("quick run", proc.stdout)

    def test_a_quick_run_still_fails_when_a_required_row_it_ran_fails(self):
        self.quick_table(failing="lint-py312")
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check", "--quick")
        self.assertNotEqual(proc.returncode, 0)
        self.assertRegex(proc.stdout, r"lint-py312\s+yes\s+failed")
        self.assertIn("quick run: 2 row(s) skipped", proc.stdout)
        self.assertIn("lint-py312", proc.stderr)
        self.assertNotIn("lint-py313", proc.stderr, "a skipped row is not a failed one")

    def test_quick_with_row_names_is_refused_with_exit_2_and_runs_nothing(self):
        self.quick_table()
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check", "--quick", "plain")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--quick", proc.stderr)
        self.assertFalse(self.ran("plain"))

    def test_quick_combines_with_affected(self):
        self.quick_table()
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check", "--quick", "--affected", "HEAD", ok=True)
        self.assertFalse(self.ran("lint-py313"))
        self.assertIn("quick run:", proc.stdout)

    def test_a_required_row_that_cannot_run_is_not_run_and_the_exit_is_non_zero(self):
        self.set_table([chk("needs-old-python", 'python3.99 -c "pass"', kind="presence"), chk("fine", "true")])
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check")
        self.assertNotEqual(proc.returncode, 0)
        self.assertRegex(proc.stdout, r"needs-old-python\s+yes\s+not run\s+python3\.99 is not installed")
        self.assertRegex(proc.stdout, r"fine\s+yes\s+passed")
        self.assertIn("needs-old-python", proc.stderr)

    def test_a_not_required_row_that_cannot_run_does_not_fail_the_exit(self):
        self.set_table([chk("optional", 'python3.99 -c "pass"', required=False, required_source="none"), chk("fine", "true")])
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check", ok=True)
        self.assertRegex(proc.stdout, r"optional\s+no\s+not run")

    def test_a_presence_row_whose_tool_fails_is_not_run_not_failed(self):
        self.set_table([chk("lib", 'python3 -c "import no_such_module_xyz"', kind="presence")])
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check")
        self.assertNotEqual(proc.returncode, 0)
        self.assertRegex(proc.stdout, r"lib\s+yes\s+not run")

    def test_a_row_whose_first_tool_is_there_but_second_package_is_missing_is_not_run(self):
        # The shape of the sphinx row: the executable exists, a package it needs does not.
        self.set_table([chk("sphinx", 'true && python3 -c "import no_such_myst_parser_xyz"', kind="presence")])
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("check")
        self.assertNotEqual(proc.returncode, 0)
        self.assertRegex(proc.stdout, r"sphinx\s+yes\s+not run")

    def test_a_failing_required_row_is_failed_and_the_exit_is_non_zero(self):
        self.set_table([chk("breaks", "echo nope >&2; exit 4")])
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
        loop = 'for test in tests/test_*.py; do echo "== $test"; python3 "$test" || exit 1; done'
        self.set_table([chk("tests", loop, kind="tests")])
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


class RunTests(Sandbox):
    def test_run_executes_named_areas_and_marks_others_not_requested(self):
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("run", "alpha", ok=True)
        self.assertRegex(proc.stdout, r"alpha\s+passed")
        self.assertRegex(proc.stdout, r"beta\s+not requested")
        self.assertTrue(os.path.isfile(os.path.join(self.run_path(), "probe-alpha.json")))
        self.assertFalse(os.path.exists(os.path.join(self.run_path(), "probe-beta.json")))

    def test_run_all_executes_every_area(self):
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("run", ok=True)
        self.assertRegex(proc.stdout, r"alpha\s+passed")
        self.assertRegex(proc.stdout, r"beta\s+passed")
        self.assertTrue(os.path.isfile(os.path.join(self.run_path(), "probe-alpha.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.run_path(), "probe-beta.json")))

    def test_run_affected_selects_changed_and_via_areas(self):
        self.write("src/a.py", "x = 2\n")
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("run", "--affected", "HEAD", ok=True)
        self.assertRegex(proc.stdout, r"alpha\s+passed")
        self.assertRegex(proc.stdout, r"beta\s+not requested")
        self.write("src/shared.py", "x = 2\n")
        proc = self.run_cli("run", "--affected", "HEAD", ok=True)
        self.assertRegex(proc.stdout, r"alpha\s+passed")
        self.assertRegex(proc.stdout, r"beta\s+passed")

    def test_run_rejects_unknown_area_and_conflicting_flags_with_exit_2(self):
        self.run_cli("doctor", ok=True)
        bad = self.run_cli("run", "nonexistent-area")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("no such area: nonexistent-area", bad.stderr)
        conflict = self.run_cli("run", "--affected", "HEAD", "alpha")
        self.assertEqual(conflict.returncode, 2)
        self.assertIn("--affected and area names", conflict.stderr)

    def test_run_writes_no_pycache_under_probes(self):
        self.run_cli("doctor", ok=True)
        self.run_cli("run", "alpha", ok=True)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".github", "verification", "probes", "__pycache__")))

    def test_run_skill_manager_probe_stops_server_and_redacts_token(self):
        self.set_manifest(areas=[{"name": "skill-manager", "file": "skill-manager.md",
                                  "summary": "manager", "owns": ["tools/skill_manager.py"], "uses": []}])
        out_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, out_dir, True)
        token_file = os.path.join(out_dir, "token")
        self.run_cli("doctor", ok=True)
        proc = self.run_cli("run", "skill-manager", ok=True, env={"STUB_TOKEN_OUT": token_file})
        self.assertRegex(proc.stdout, r"skill-manager\s+passed")
        token = slurp(token_file).strip()
        self.assertNotIn(token, proc.stdout + proc.stderr)
        run = self.run_path()
        for root_dir, _, files in os.walk(run):
            for name in files:
                with open(os.path.join(root_dir, name), "rb") as fh:
                    self.assertNotIn(token.encode(), fh.read(), name)
        self.assertEqual(self.run_cli("stop", ok=True).stdout.strip(), "stopped: nothing was running")


class FeatureMapTests(unittest.TestCase):
    FEATURES = os.path.join(SKILL, "features")

    def test_the_real_probe_registry_matches_every_manifest_area(self):
        manifest = verify.load_manifest(SKILL)
        registry = verify.load_probe_registry(SKILL)
        self.assertEqual(set(registry.PROBES), {area["name"] for area in manifest["areas"]})

    def test_lifecycle_probes_preserve_the_predecessors_checks(self):
        registry = verify.load_probe_registry(SKILL)
        expected = {
            "plugin-build": [["tests/test_port_scan.py"]],
            "plugin-discovery": [["tests/test_requirements_script.py"], ["tests/test_handoff_spec.py"]],
            "plugin-docs": [
                ["tests/test_product_scope.py"], ["tests/test_pipeline.py"],
                ["tests/test_workflow_slides.py"], ["tests/test_presentation_prep.py"],
            ],
            "plugin-verify": [
                ["tests/test_check_env.py"],
                ["shared/scripts/detect_stack.py", "fixtures/02-wrong-test"],
                ["shared/scripts/detect_stack.py", "fixtures/04-security"],
                ["tests/test_verification_contract.py"],
            ],
        }
        for area, commands in expected.items():
            with self.subTest(area), mock.patch.object(
                registry.importlib.util, "find_spec", return_value=object()
            ), mock.patch.object(registry, "_run_steps", return_value=("passed", "steps passed")) as run:
                self.assertEqual(registry.run_area(area, None, REPO, "unused")[0], "passed")
                run.assert_called_once()
                _, _, _, label, steps = run.call_args.args
                self.assertEqual(label, area)
                self.assertEqual([argv for _, argv in steps], [[sys.executable, *cmd] for cmd in commands])
                self.assertEqual(len({suffix for suffix, _ in steps}), len(steps))

    def test_docs_probe_keeps_docs_results_when_presentation_tools_are_missing(self):
        registry = verify.load_probe_registry(SKILL)
        for docs_result, expected in (("passed", "not run"), ("failed", "failed")):
            with self.subTest(docs_result), mock.patch.object(
                registry.importlib.util, "find_spec", return_value=None
            ), mock.patch.object(registry, "_run_steps", return_value=(docs_result, "docs result")) as run:
                status, detail = registry.run_area("plugin-docs", None, REPO, "unused")
                self.assertEqual(status, expected)
                self.assertIn("docs result", detail)
                self.assertIn("presentation not run: missing optional Python package(s)", detail)
                run.assert_called_once()
                steps = run.call_args.args[-1]
                self.assertEqual(
                    [argv[-1] for _, argv in steps], ["tests/test_product_scope.py", "tests/test_pipeline.py"]
                )

    def test_every_feature_file_has_the_seven_sections_and_at_most_one_states_section_after_expected_behavior(self):
        names = sorted(n for n in os.listdir(self.FEATURES) if n.endswith(".md") and n != "README.md")
        self.assertGreater(len(names), 10)
        for name in names:
            with open(os.path.join(self.FEATURES, name), encoding="utf-8") as fh:
                headings = re.findall(r"(?m)^## (.+?)\s*$", fh.read())
            with_states = SECTIONS[:4] + ["States"] + SECTIONS[4:]
            self.assertIn(headings, (SECTIONS, with_states), name)

    def test_the_index_lists_every_feature_file_and_nothing_else(self):
        manifest = verify.load_manifest(SKILL)
        manifest_files = sorted(a["file"] for a in manifest["areas"])
        index_areas, _ = verify.parse_index(self.FEATURES)
        index_files = sorted(a["file"] for a in index_areas)
        present = sorted(n for n in os.listdir(self.FEATURES) if n.endswith(".md") and n != "README.md")
        self.assertEqual(manifest_files, present)
        self.assertEqual(index_files, present)
        for area in manifest["areas"]:
            self.assertTrue(area["owns"], area["name"] + " owns nothing")

    def test_the_entry_contract_in_the_index_names_the_same_sections(self):
        with open(os.path.join(self.FEATURES, "README.md"), encoding="utf-8") as fh:
            text = fh.read()
        for name in SECTIONS + ["States"]:
            self.assertIn("`%s`" % name, text)

    def test_every_confirmed_state_transition_cites_a_test_that_exists(self):
        cited = 0
        for name in sorted(os.listdir(self.FEATURES)):
            if not name.endswith(".md") or name == "README.md":
                continue
            states = verify.parse_states(slurp(os.path.join(self.FEATURES, name)), name)
            for transition in (states or {"transitions": []})["transitions"]:
                found = re.match(r"\[confirmed: test ([\w/.]+)::(\w+)\.(\w+)\]$", transition["source"])
                if not transition["confirmed"]:
                    continue
                self.assertTrue(found, "%s: %s" % (name, transition["source"]))
                cited += 1
                path, klass, method = found.groups()
                text = slurp(os.path.join(REPO, *path.split("/")))
                self.assertRegex(text, r"(?ms)^class %s\b.*?^    def %s\(" % (klass, method), transition["source"])
        self.assertGreater(cited, 0)

    def test_the_real_verification_harness_area_has_states_with_one_start(self):
        states = verify.parse_states(slurp(os.path.join(self.FEATURES, "verification-harness.md")), "verification-harness")
        self.assertEqual(states["start"], "NoRun")
        self.assertIn("git worktree add", states["setup"])
        self.assertIn("git worktree remove", states["teardown"])
        self.assertGreaterEqual(len(states["transitions"]), 5)

    @unittest.skipUnless(os.path.exists(os.path.join(REPO, ".git")), "the file list needs git history")
    def test_every_tracked_path_belongs_to_an_area_or_is_listed_as_unmapped(self):
        manifest = verify.load_manifest(SKILL)
        tracked = subprocess.run(["git", "-C", REPO, "ls-files", "-z"], capture_output=True, check=True).stdout
        paths = [p.decode("utf-8") for p in tracked.split(b"\0") if p]
        _, unmapped = verify.map_paths(manifest["areas"], manifest["intentionally_unmapped"], paths)
        self.assertEqual(unmapped, [], "add these paths to an area's owns/uses or intentionally_unmapped in manifest.json")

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


SETUP_SKILL = os.path.join(REPO, "plugins", "verify", "skills", "setup-verification", "SKILL.md")


def generated_template():
    """The markdown block under `### The generated README.md` in setup-verification's SKILL.md."""
    text = slurp(SETUP_SKILL)
    part = text.split("### The generated `README.md`", 1)[1]
    return re.search(r"(?s)```markdown\n(.*?)\n```\n", part).group(1)


class TemplateTests(unittest.TestCase):
    """What setup-verification writes: plain README.md, manifest, probes, no SKILL.md or trigger phrases."""

    def test_the_generated_readme_has_no_yaml_frontmatter_and_hands_verdicts_to_verify(self):
        template = generated_template()
        self.assertFalse(template.lstrip().startswith("---"))
        self.assertNotIn("verify this", template.lower())
        self.assertIn("`verify`", template)

    def test_the_generated_template_has_commands_and_no_verdict_procedure(self):
        template = generated_template()
        headings = re.findall(r"(?m)^## (.+?)\s*$", template)
        for required in ("Rules", "Checks", "Known failures", "Isolation", "Commands", "Feature map"):
            self.assertIn(required, headings)
        self.assertNotIn("Running the checks", headings)
        self.assertNotIn("Verifying a change", headings)

    def test_the_generated_rules_leave_out_what_verify_states(self):
        rules = re.search(r"(?ms)^## Rules\n(.*?)^## ", generated_template()).group(1)
        self.assertIn("$V stop", rules)
        for gone in ("worktree", "not run", "pre-existing", "Change no code"):
            self.assertNotIn(gone, rules)

    def test_this_repositorys_harness_is_trimmed_the_same_way(self):
        text = slurp(os.path.join(SKILL, "README.md"))
        headings = re.findall(r"(?m)^## (.+?)\s*$", text)
        for required in ("Rules", "Checks", "Known failures", "Isolation", "Commands", "Feature map"):
            self.assertIn(required, headings)
        self.assertNotIn("Running the checks", headings)
        self.assertNotIn("Verifying a change", headings)
        self.assertFalse(text.lstrip().startswith("---"))
        rules = re.search(r"(?ms)^## Rules\n(.*?)^## ", text).group(1)
        self.assertNotIn("git worktree", rules)
        self.assertIn("$V stop", rules)
        self.assertFalse(os.path.exists(os.path.join(SKILL, "SKILL.md")))
        self.assertFalse(os.path.exists(os.path.join(REPO, ".github", "skills", "skills-" + "verification-kit")))

    def test_the_harness_folder_has_manifest_cli_probes_and_features(self):
        self.assertEqual(os.path.basename(SKILL), "verification")
        self.assertTrue(os.path.isfile(os.path.join(SKILL, "manifest.json")))
        self.assertTrue(os.path.isfile(os.path.join(SKILL, "probes", "registry.py")))
        self.assertTrue(os.path.isfile(os.path.join(SKILL, "features", "verification-harness.md")))


class ScriptShapeTests(unittest.TestCase):
    def test_the_cli_and_probes_are_standard_library_python(self):
        self.assertTrue(os.access(SCRIPT, os.X_OK))
        stdlib = set(sys.stdlib_module_names)
        for path in (SCRIPT, os.path.join(SKILL, "probes", "__init__.py"), os.path.join(SKILL, "probes", "registry.py")):
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            if path == SCRIPT:
                self.assertTrue(text.startswith("#!/usr/bin/env python3\n"))
            for module in re.findall(r"(?m)^(?:import|from) ([a-z_]+)", text):
                self.assertIn(module, stdlib, "%s imports non-stdlib %s" % (path, module))

    def test_the_harness_names_no_outside_organization_person_or_host_and_has_no_pycache(self):
        forbidden = re.compile("|".join(["eur" + "us", "co" + "dex", "code" + "ql", "5649" + "7078"]), re.I)
        for root, dirs, files in os.walk(SKILL):
            self.assertNotIn("__pycache__", dirs, root)
            for name in files:
                with open(os.path.join(root, name), encoding="utf-8") as fh:
                    self.assertIsNone(forbidden.search(fh.read()), os.path.join(root, name))
                self.assertIsNone(forbidden.search(name), name)


if __name__ == "__main__":
    unittest.main()
