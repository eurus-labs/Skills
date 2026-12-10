#!/usr/bin/env python3
"""export_internal.py writes an export with no outside data, fails loudly on drift, and is repeatable.

Most cases run the exporter on a small throwaway git repository with its own mapping, so each failure mode is
reached on purpose. The rest run it on this repository's HEAD and check what comes out, with the self-check on, so
the export is proven to pass its own validation and tests under the lowest Python it finds.
"""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import configure
import export_internal as exporter

EXPORTER = os.path.join(REPO, "tools", "export_internal.py")
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
GIT_ENV = dict(ENV, GIT_AUTHOR_NAME="Test Author", GIT_AUTHOR_EMAIL="author@example.test",
               GIT_COMMITTER_NAME="Test Author", GIT_COMMITTER_EMAIL="author@example.test")

# The terms and hosts the plan says an export must not hold, written out here so the test does not trust the mapping.
TERMS = ["eurus", "Eurus7895", "56497078", "codex", "codeql", "github.com/eurus-labs", "raw.githubusercontent.com/eurus-labs"]
HOSTS = [r"https?://(?:www\.)?github\.com/", r"https?://raw\.githubusercontent\.com", r"https?://[a-z0-9.-]*\.github\.io",
         r"https?://code\.claude\.com"]
ALLOWED_HOST_PATHS = [r"^plugins/[^/]+/evals/archive/", r"^\.gitignore$", r"^plugins/review/README\.md$",
                      r"^\.github/workflows/validate\.yml$", r"^tests/test_port_scan\.py$"]


def run(args, cwd=None, env=ENV, timeout=1500):
    done = subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=env, timeout=timeout)
    return done.returncode, done.stdout, done.stderr


def export(out, *extra, repo=None, mapping=None):
    cmd = [sys.executable, EXPORTER, "--out", out] + list(extra)
    if repo:
        cmd += ["--repo", repo]
    if mapping:
        cmd += ["--mapping", mapping]
    return run(cmd)


def tree_hashes(root):
    out = {}
    for base, _dirs, names in os.walk(root):
        for name in names:
            full = os.path.join(base, name)
            with open(full, "rb") as fh:
                out[os.path.relpath(full, root)] = (hashlib.sha256(fh.read()).hexdigest(), os.stat(full).st_mode & 0o777)
    return out


def slurp(path, mode="r"):
    with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as fh:
        return fh.read()


def scratch():
    path = tempfile.mkdtemp(prefix="export-test-")
    return path


class RealExport(unittest.TestCase):
    """One export of this repository's HEAD, made once with the whole self-check on."""

    @classmethod
    def setUpClass(cls):
        cls.base = scratch()
        cls.out = os.path.join(cls.base, "export")
        cls.code, cls.stdout, cls.stderr = export(cls.out)
        cls.mapping = json.loads(slurp(os.path.join(REPO, "tools", "internal_export.json")))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base, ignore_errors=True)

    def files(self):
        for base, _dirs, names in os.walk(self.out):
            for name in sorted(names):
                full = os.path.join(base, name)
                yield os.path.relpath(full, self.out).replace(os.sep, "/"), full

    def test_the_export_succeeds_and_its_self_check_passes(self):
        self.assertEqual(self.code, 0, self.stdout + self.stderr)
        for label in ("tools/validate.py", "tools/materialize.py --check", "tools/build_catalog.py --check",
                      "tools/archive_eval_results.py --check", "tools/check_eval_definitions.py",
                      "tools/configure.py --check"):
            self.assertIn("self-check: %s -> passed" % label, self.stdout)
        self.assertRegex(self.stdout, r"self-check: \d+ tests/test_\*\.py -> passed")
        if shutil.which("node"):
            self.assertIn("self-check: node --test site/test/ -> passed", self.stdout)

    def test_the_self_check_says_which_interpreter_ran(self):
        match = re.search(r"self-check interpreter: (\S+) \(Python (\d+\.\d+)\.\d+\)", self.stdout)
        self.assertIsNotNone(match, self.stdout)
        if shutil.which("python3.12"):
            self.assertEqual(match.group(2), "3.12", "python3.12 is on PATH, so it is the one used")
            self.assertNotIn("was not found", self.stdout)
        else:
            self.assertIn("python3.12 was not found on PATH", self.stdout)

    def test_the_export_holds_no_forbidden_term_anywhere(self):
        patterns = [re.compile(re.escape(t.encode()), re.I) for t in TERMS]
        hits = []
        for rel, full in self.files():
            with open(full, "rb") as fh:
                data = fh.read()
            for p in patterns:
                if p.search(data) or p.search(rel.encode()):
                    hits.append("%s: %s" % (rel, p.pattern))
        self.assertEqual(hits, [])

    def test_an_outside_host_stays_only_in_the_allowed_paths(self):
        patterns = [re.compile(h.encode(), re.I) for h in HOSTS]
        outside = set()
        for rel, full in self.files():
            with open(full, "rb") as fh:
                data = fh.read()
            if any(p.search(data) for p in patterns) and not any(re.search(a, rel) for a in ALLOWED_HOST_PATHS):
                outside.add(rel)
        self.assertEqual(sorted(outside), [])
        listed = [a["path"] for a in self.mapping["allowed_outside_hosts"]]
        self.assertEqual(listed, ["plugins/*/evals/archive/**", ".gitignore", "plugins/review/README.md",
                                  ".github/workflows/validate.yml", "tests/test_port_scan.py"])

    def test_no_git_folder_no_plans_and_a_starter_changelog(self):
        names = [rel for rel, _ in self.files()]
        self.assertFalse([n for n in names if n.split("/")[0] == ".git"])
        self.assertFalse([n for n in names if re.match(r"doc/plan-.*\.md$", n)])
        for gone in ("doc/e2e-evaluation.md", "doc/eval-results.md", "doc/skill-manager-redesign.md",
                     "doc/internal-export.md", "tools/export_internal.py", "tools/internal_export.json",
                     "tests/test_export_internal.py", "tools/internal/INTERNAL.md"):
            self.assertNotIn(gone, names)
        for here in ("INTERNAL.md", "internal.config.json", ".internal-config.state.json", "tools/configure.py",
                     "tests/test_configure.py", "tests/test_review_findings.py", "catalog.json"):
            self.assertIn(here, names)
        self.assertNotIn("tests/test_codex_findings.py", names)
        changelog = slurp(os.path.join(self.out, "CHANGELOG.md"))
        self.assertEqual(changelog.count("\n## "), 1)
        self.assertIn("## [Unreleased]", changelog)
        self.assertLess(len(changelog.splitlines()), 10)

    def test_the_review_service_rule_stays_in_neutral_words(self):
        agents = slurp(os.path.join(self.out, "AGENTS.md"))
        self.assertIn("never put tool or AI names in branch names or PR titles", agents)
        conventions = slurp(os.path.join(self.out, ".github/instructions/org/git-conventions.instructions.md"))
        self.assertIn("a tool or AI name in a branch name or pull request title", conventions)
        self.assertIn("INTERNAL.md", agents)
        self.assertLess(len(agents.splitlines()), 120, "AGENTS.md stays under 120 lines")

    def test_the_manifests_keep_their_structure_with_the_configured_names(self):
        for rel in (".github/plugin/marketplace.json", ".claude-plugin/marketplace.json"):
            data = json.loads(slurp(os.path.join(self.out, rel)))
            self.assertEqual(data["name"], "your-org-skills")
            self.assertEqual(data["owner"], {"name": "your-org"})
            self.assertTrue(data["plugins"])
        a = slurp(os.path.join(self.out, ".github/plugin/marketplace.json"), "rb")
        b = slurp(os.path.join(self.out, ".claude-plugin/marketplace.json"), "rb")
        self.assertEqual(a, b, "the two marketplace files stay identical")
        plugin = json.loads(slurp(os.path.join(self.out, "plugins/docs/.github/plugin/plugin.json")))
        self.assertEqual(plugin["author"], {"name": "Your Name"})
        self.assertEqual(plugin["repository"], "https://git.example.internal/your-org/skills")

    def test_the_source_commit_is_recorded_in_the_state_file_and_nowhere_else(self):
        sha = subprocess.run(["git", "-C", REPO, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.assertRegex(sha, r"^[0-9a-f]{40}$")
        state = json.loads(slurp(os.path.join(self.out, configure.STATE)))
        self.assertEqual(state["source_commit"], sha)
        holders = []
        for rel, full in self.files():
            with open(full, "rb") as fh:
                if sha.encode() in fh.read():
                    holders.append(rel)
        self.assertEqual(holders, [configure.STATE])

    def test_no_machine_path_or_temp_folder_name_is_in_the_export(self):
        needles = [self.base.encode(), REPO.encode(), b".export-"]
        for rel, full in self.files():
            if rel.startswith("plugins/") and "/evals/archive/" in rel:
                continue
            with open(full, "rb") as fh:
                data = fh.read()
            for needle in needles:
                self.assertNotIn(needle, data, rel)

    def test_each_default_sits_only_where_the_state_file_says(self):
        state = json.loads(slurp(os.path.join(self.out, configure.STATE)))
        values = {k: v["default"] for k, v in state["keys"].items()}
        found = configure.count_tree(self.out, configure.pattern_for(values.values()), {v: k for k, v in values.items()})
        for key in values:
            self.assertEqual(found.get(key, {}), state["keys"][key]["files"], key)
            self.assertTrue(state["keys"][key]["files"], "%s is used somewhere" % key)

    def test_the_guideline_lists_exactly_the_mapping_keys(self):
        guide = slurp(os.path.join(REPO, "tools", "internal", "INTERNAL.md"))
        rows = re.findall(r"^\| `([a-z_]+)` \|", guide, re.M)
        self.assertEqual(sorted(rows), sorted(self.mapping["keys"]))
        self.assertEqual(len(rows), len(set(rows)), "no key is listed twice")
        shipped = slurp(os.path.join(self.out, "INTERNAL.md"))
        self.assertEqual(shipped, guide)
        self.assertEqual(sorted(json.loads(slurp(os.path.join(self.out, configure.CONFIG)))), sorted(self.mapping["keys"]))

    def install_command_files(self):
        return ["README.md"] + sorted("plugins/%s/README.md" % d for d in os.listdir(os.path.join(self.out, "plugins"))
                                      if os.path.isfile(os.path.join(self.out, "plugins", d, "README.md")))

    def test_the_install_commands_hold_the_marketplace_source_and_nothing_else(self):
        default = self.mapping["keys"]["marketplace_source"]["default"]
        self.assertTrue(default.startswith("https://") and default.endswith(".git"), default)
        lines = []
        for rel in self.install_command_files():
            for line in slurp(os.path.join(self.out, rel)).splitlines():
                if "marketplace add" in line and "marketplace add ." not in line:
                    lines.append((rel, line))
        self.assertGreaterEqual(len(lines), 10)
        for rel, line in lines:
            self.assertIn("marketplace add " + default, line, rel)
            self.assertNotIn("your-org/skills ", line + " ", rel)
        self.assertIn('GITHUB_SOURCE = "%s"' % default, slurp(os.path.join(self.out, "tools/skill_manager.py")))
        self.assertIn("const GITHUB_SOURCE = '%s';" % default, slurp(os.path.join(self.out, "site/src/commands.js")))
        state = json.loads(slurp(os.path.join(self.out, configure.STATE)))
        listed = state["keys"]["marketplace_source"]["files"]
        for rel in ("README.md", "tools/skill_manager.py", "tools/build_eval_board.py", "site/src/commands.js"):
            self.assertIn(rel, listed)
        self.assertEqual(state["keys"]["marketplace_source"]["rule"], "https")

    def test_a_marketplace_source_that_is_not_an_https_url_is_refused_and_nothing_is_written(self):
        work = os.path.join(self.base, "refused")
        shutil.copytree(self.out, work)
        before = tree_hashes(work)
        for bad in ("http://ghe.example.com/acme/skills.git", "https://ghe.example.com/acme/my skills.git",
                    "acme/skills"):
            config = json.loads(slurp(os.path.join(work, configure.CONFIG)))
            config["marketplace_source"] = bad
            with open(os.path.join(work, configure.CONFIG), "w", encoding="utf-8") as fh:
                json.dump(config, fh)
            code, out, err = run([sys.executable, os.path.join("tools", "configure.py")], cwd=work)
            self.assertEqual(code, 1, bad)
            self.assertIn("marketplace_source", err)
            after = tree_hashes(work)
            after.pop(configure.CONFIG)
            expected = dict(before)
            expected.pop(configure.CONFIG)
            self.assertEqual(after, expected, "a refusal writes nothing: %r" % bad)

    def test_the_eval_board_shows_the_configured_marketplace_source_and_its_own_test_passes(self):
        source = "https://ghe.example.com/acme/skills.git"
        work = os.path.join(self.base, "board")
        shutil.copytree(self.out, work)
        default = self.mapping["keys"]["marketplace_source"]["default"]
        page_code = "import sys; sys.path.insert(0, 'tools'); import build_eval_board as b; print(b.board([], {}))"
        code, page, err = run([sys.executable, "-c", page_code], cwd=work)
        self.assertEqual(code, 0, err)
        self.assertIn('plugin marketplace add ${source === "checkout" ? "<this checkout>" : "%s"}' % default, page)
        config = json.loads(slurp(os.path.join(work, configure.CONFIG)))
        config["marketplace_source"] = source
        with open(os.path.join(work, configure.CONFIG), "w", encoding="utf-8") as fh:
            json.dump(config, fh)
        code, out, err = run([sys.executable, os.path.join("tools", "configure.py")], cwd=work)
        self.assertEqual(code, 0, out + err)
        code, page, err = run([sys.executable, "-c", page_code], cwd=work)
        self.assertEqual(code, 0, err)
        self.assertIn('plugin marketplace add ${source === "checkout" ? "<this checkout>" : "%s"}' % source, page)
        self.assertNotIn(default, page)
        code, out, err = run([sys.executable, os.path.join("tests", "test_eval_board.py")], cwd=work)
        self.assertEqual(code, 0, out + err)

    def test_configure_applies_two_configs_to_the_export_and_it_still_validates(self):
        # "acme" occurs in fixtures and archives the state file does not list; it must not block the owner.
        work = os.path.join(self.base, "configured")
        shutil.copytree(self.out, work)
        first = {"marketplace": "acme-skills", "owner": "acme", "repository": "acme/skills",
                 "repository_url": "https://git.acme.dev/acme/skills",
                 "marketplace_source": "https://ghe.example.com/acme/skills.git",
                 "catalog_url": "https://git.acme.dev/acme/skills/raw/main/catalog.json",
                 "pages_url": "https://pages.acme.dev/skills/", "display_name": "Acme Skills", "author_name": "Acme Team"}
        second = dict(first, marketplace="omega-tools", display_name="Omega Tools")
        for config in (first, second):
            with open(os.path.join(work, configure.CONFIG), "w", encoding="utf-8") as fh:
                json.dump(config, fh)
            code, out, err = run([sys.executable, os.path.join("tools", "configure.py")], cwd=work)
            self.assertEqual(code, 0, out + err)
            code, out, err = run([sys.executable, os.path.join("tools", "configure.py"), "--check"], cwd=work)
            self.assertEqual(code, 0, out + err)
        defaults = {k: v["default"] for k, v in self.mapping["keys"].items()}
        for key, default in defaults.items():
            left = [rel for rel, text in configure.tree_files(work) if default in text]
            self.assertEqual(left, [], "%s default still in the tree" % key)
        for rel in self.install_command_files():
            self.assertIn("marketplace add https://ghe.example.com/acme/skills.git", slurp(os.path.join(work, rel)), rel)
        self.assertIn("GITHUB_SOURCE = \"https://ghe.example.com/acme/skills.git\"",
                      slurp(os.path.join(work, "tools/skill_manager.py")))
        self.assertIn("const GITHUB_SOURCE = 'https://ghe.example.com/acme/skills.git';",
                      slurp(os.path.join(work, "site/src/commands.js")))
        catalog = json.loads(slurp(os.path.join(work, "catalog.json")))
        self.assertEqual(catalog["marketplace"]["name"], "omega-tools")
        self.assertEqual(catalog["marketplace"]["source"], "acme/skills")
        for cmd in (["tools/validate.py"], ["tools/build_catalog.py", "--check"], ["tools/materialize.py", "--check"],
                    ["tools/archive_eval_results.py", "--check"], ["tests/test_build_catalog.py"]):
            code, out, err = run([sys.executable] + cmd, cwd=work)
            self.assertEqual(code, 0, " ".join(cmd) + "\n" + out + err)


class Repeatable(unittest.TestCase):
    def test_two_exports_of_the_same_commit_are_byte_identical(self):
        base = scratch()
        self.addCleanup(shutil.rmtree, base, True)
        a, b = os.path.join(base, "a"), os.path.join(base, "b")
        for out in (a, b):
            code, stdout, stderr = export(out, "--no-self-check")
            self.assertEqual(code, 0, stdout + stderr)
        self.assertEqual(tree_hashes(a), tree_hashes(b))
        self.assertEqual(sorted(os.listdir(base)), ["a", "b"], "no scratch folder is left beside the export")


def make_repo(files, mapping=None):
    """A tiny git repository holding `files` and a mapping; returns (repo, mapping path)."""
    base = scratch()
    repo = os.path.join(base, "repo")
    os.makedirs(repo)
    for rel, text in files.items():
        path = os.path.join(repo, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    for cmd in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "fixture"]):
        done = subprocess.run(["git", "-C", repo] + cmd, capture_output=True, text=True, env=GIT_ENV)
        assert done.returncode == 0, done.stderr
    path = os.path.join(base, "mapping.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(mapping if mapping is not None else base_mapping(), fh)
    return repo, path, base


def base_mapping(**changes):
    mapping = {
        "keys": {"owner": {"default": "your-org", "rule": "kebab", "meaning": "the owner"}},
        "internal_guide": "GUIDE.md",
        "remove": [{"paths": ["notes/*.md"]}],
        "remove_text": [{"path": "README.md", "text": "Internal note.\n"}],
        "rename": [{"from": "old-name.txt", "to": "new-name.txt"}],
        "replace": [{"paths": ["**"], "old": "acme-corp", "key": "owner"},
                    {"paths": ["README.md"], "old": "Joe", "new": "Someone"}],
        "write": {"CHANGELOG.md": "# Changelog\n"},
        "generated": [],
        "allowed_outside_hosts": [{"path": "docs/**"}],
        "forbidden_terms": ["acme-corp", "joe"],
        "outside_host_patterns": [r"https?://host\.test"],
    }
    mapping.update(changes)
    return mapping


FILES = {
    "README.md": "Hello from acme-corp.\nInternal note.\nBy Joe.\n",
    "GUIDE.md": "# Guide\n",
    "CHANGELOG.md": "# Old history\n",
    "notes/one.md": "notes\n",
    "old-name.txt": "the old name\n",
    "docs/page.md": "see https://host.test/page\n",
}


class Mini(unittest.TestCase):
    """Each failure mode, on a repository small enough to see which entry causes it."""

    def go(self, files=None, mapping=None, out_name="out", extra=(), prepare=None):
        repo, mapping_path, base = make_repo(files or FILES, mapping)
        self.addCleanup(shutil.rmtree, base, True)
        out = os.path.join(base, out_name)
        if prepare:
            prepare(out)
        code, stdout, stderr = export(out, "--no-self-check", *extra, repo=repo, mapping=mapping_path)
        return code, stdout, stderr, out, base

    def assert_failed_cleanly(self, code, stderr, out, base, mention):
        self.assertEqual(code, 1, stderr)
        self.assertIn(mention, stderr)
        self.assertFalse(os.path.exists(out), "a failed run leaves no export")
        self.assertEqual(sorted(os.listdir(base)), ["mapping.json", "repo"], "and no scratch folder")

    def test_a_good_mapping_exports_what_it_says(self):
        code, stdout, stderr, out, base = self.go()
        self.assertEqual(code, 0, stderr)
        self.assertEqual(slurp(os.path.join(out, "README.md")), "Hello from your-org.\nBy Someone.\n")
        self.assertEqual(slurp(os.path.join(out, "CHANGELOG.md")), "# Changelog\n")
        self.assertTrue(os.path.exists(os.path.join(out, "new-name.txt")))
        self.assertFalse(os.path.exists(os.path.join(out, "old-name.txt")))
        self.assertFalse(os.path.exists(os.path.join(out, "notes")))
        self.assertTrue(os.path.exists(os.path.join(out, "INTERNAL.md")))
        self.assertFalse(os.path.exists(os.path.join(out, "GUIDE.md")))
        self.assertFalse(os.path.exists(os.path.join(out, ".git")))
        state = json.loads(slurp(os.path.join(out, configure.STATE)))
        self.assertEqual(state["keys"]["owner"]["files"], {"README.md": 1})

    def test_an_entry_that_matches_nothing_is_an_error_for_every_section(self):
        cases = {
            "remove": {"remove": [{"paths": ["missing/*.md"]}]},
            "remove_text": {"remove_text": [{"path": "README.md", "text": "Not there.\n"}]},
            "rename": {"rename": [{"from": "no-such-file.txt", "to": "x.txt"}]},
            "replace": {"replace": [{"paths": ["**"], "old": "acme-corp", "key": "owner"},
                                    {"paths": ["README.md"], "old": "Nobody", "new": "x"}]},
            "write": {"write": {"MISSING.md": "x"}},
            "allowed": {"allowed_outside_hosts": [{"path": "docs/**"}, {"path": "src/**"}]},
        }
        for name, change in cases.items():
            with self.subTest(section=name):
                code, stdout, stderr, out, base = self.go(mapping=base_mapping(**change))
                self.assertEqual(code, 1, stderr)
                self.assertRegex(stderr, r"matches (no|nothing)")
                self.assertFalse(os.path.exists(out))

    def test_a_forbidden_term_left_behind_is_reported_with_path_and_line_and_deletes_the_export(self):
        files = dict(FILES, **{"src/code.txt": "line one\nthe name ACME-Corp is here\n"})
        code, stdout, stderr, out, base = self.go(files=files, mapping=base_mapping(
            replace=[{"paths": ["README.md"], "old": "acme-corp", "key": "owner"},
                     {"paths": ["README.md"], "old": "Joe", "new": "Someone"}]))
        self.assert_failed_cleanly(code, stderr, out, base, "src/code.txt:2: forbidden term 'acme-corp'")

    def test_a_forbidden_term_in_a_path_is_reported(self):
        files = dict(FILES, **{"src/joe-notes.txt": "x\n"})
        code, stdout, stderr, out, base = self.go(files=files)
        self.assert_failed_cleanly(code, stderr, out, base, "src/joe-notes.txt: the path holds the forbidden term 'joe'")

    def test_an_outside_host_outside_the_allowed_paths_is_reported(self):
        files = dict(FILES, **{"src/code.txt": "call https://host.test/api\n"})
        code, stdout, stderr, out, base = self.go(files=files)
        self.assert_failed_cleanly(code, stderr, out, base, "src/code.txt:1: outside host https://host.test")

    def test_an_allowed_path_keeps_its_host(self):
        code, stdout, stderr, out, base = self.go()
        self.assertEqual(code, 0, stderr)
        self.assertIn("https://host.test/page", slurp(os.path.join(out, "docs/page.md")))

    def test_a_default_that_occurs_where_the_mapping_did_not_put_it_is_an_error(self):
        files = dict(FILES, **{"src/code.txt": "a plain your-org mention\n"})
        code, stdout, stderr, out, base = self.go(files=files)
        self.assert_failed_cleanly(code, stderr, out, base, "src/code.txt: the default 'your-org' of owner occurs 1 time(s), the mapping put 0")

    def test_a_key_that_is_used_nowhere_is_an_error(self):
        mapping = base_mapping()
        mapping["keys"]["unused"] = {"default": "your-nothing", "rule": "kebab", "meaning": "never placed"}
        code, stdout, stderr, out, base = self.go(mapping=mapping)
        self.assert_failed_cleanly(code, stderr, out, base, "config key unused is not used anywhere")

    def test_an_invalid_default_or_a_shared_default_is_an_error(self):
        mapping = base_mapping()
        mapping["keys"]["owner"]["default"] = "Not Kebab"
        code, _o, stderr, out, base = self.go(mapping=mapping)
        self.assert_failed_cleanly(code, stderr, out, base, "the default of owner is not valid")
        mapping = base_mapping()
        mapping["keys"]["twin"] = {"default": "your-org", "rule": "kebab", "meaning": "same"}
        code, _o, stderr, out, base = self.go(mapping=mapping)
        self.assert_failed_cleanly(code, stderr, out, base, "share the default")

    def test_a_replace_entry_needs_exactly_one_of_key_and_new(self):
        mapping = base_mapping(replace=[{"paths": ["**"], "old": "acme-corp"}])
        code, _o, stderr, out, base = self.go(mapping=mapping)
        self.assert_failed_cleanly(code, stderr, out, base, "needs exactly one of a known `key` or a fixed `new`")

    def test_within_narrows_a_replacement_to_one_context(self):
        files = dict(FILES, **{"README.md": 'acme-corp\n"owner": acme-corp\nInternal note.\nBy Joe.\n'})
        mapping = base_mapping(replace=[{"paths": ["README.md"], "old": "acme-corp", "within": '"owner": acme-corp', "key": "owner"},
                                        {"paths": ["README.md"], "old": "acme-corp", "new": "plain"},
                                        {"paths": ["README.md"], "old": "Joe", "new": "Someone"}])
        code, stdout, stderr, out, base = self.go(files=files, mapping=mapping)
        self.assertEqual(code, 0, stderr)
        self.assertEqual(slurp(os.path.join(out, "README.md")), 'plain\n"owner": your-org\nBy Someone.\n')

    def test_out_that_exists_and_is_not_empty_is_refused_and_left_alone(self):
        def prepare(out):
            os.makedirs(out)
            with open(os.path.join(out, "keep.txt"), "w") as fh:
                fh.write("mine\n")
        code, stdout, stderr, out, base = self.go(prepare=prepare)
        self.assertEqual(code, 1)
        self.assertIn("exists and is not an empty folder", stderr)
        self.assertEqual(os.listdir(out), ["keep.txt"])

    def test_out_that_is_an_existing_file_is_refused(self):
        def prepare(out):
            with open(out, "w") as fh:
                fh.write("a file\n")
        code, stdout, stderr, out, base = self.go(prepare=prepare)
        self.assertEqual(code, 1)
        self.assertIn("not an empty folder", stderr)

    def test_an_existing_empty_out_is_used(self):
        code, stdout, stderr, out, base = self.go(prepare=os.makedirs)
        self.assertEqual(code, 0, stderr)
        self.assertTrue(os.path.exists(os.path.join(out, "README.md")))

    def test_out_inside_the_repository_is_refused_and_not_created(self):
        repo, mapping_path, base = make_repo(FILES, base_mapping())
        self.addCleanup(shutil.rmtree, base, True)
        for inside in (os.path.join(repo, "export"), repo, os.path.join(repo, "docs", "deeper")):
            with self.subTest(out=os.path.relpath(inside, base)):
                before = set(os.listdir(repo))
                code, stdout, stderr = export(inside, "--no-self-check", repo=repo, mapping=mapping_path)
                self.assertEqual(code, 1)
                self.assertIn("lies inside the repository", stderr)
                self.assertEqual(set(os.listdir(repo)), before)

    def test_the_export_reads_head_and_not_the_working_tree(self):
        repo, mapping_path, base = make_repo(FILES, base_mapping())
        self.addCleanup(shutil.rmtree, base, True)
        with open(os.path.join(repo, "README.md"), "w") as fh:
            fh.write("changed after the commit, with acme-corp\n")
        with open(os.path.join(repo, "untracked.txt"), "w") as fh:
            fh.write("never committed\n")
        out = os.path.join(base, "out")
        code, stdout, stderr = export(out, "--no-self-check", repo=repo, mapping=mapping_path)
        self.assertEqual(code, 0, stderr)
        self.assertIn("uncommitted changes are not exported", stdout)
        self.assertEqual(slurp(os.path.join(out, "README.md")), "Hello from your-org.\nBy Someone.\n")
        self.assertFalse(os.path.exists(os.path.join(out, "untracked.txt")))

    def test_the_executable_bit_is_kept(self):
        repo, mapping_path, base = make_repo(FILES, base_mapping())
        self.addCleanup(shutil.rmtree, base, True)
        script = os.path.join(repo, "run.sh")
        with open(script, "w") as fh:
            fh.write("#!/bin/sh\n")
        os.chmod(script, 0o755)
        for cmd in (["add", "-A"], ["commit", "-q", "-m", "script"]):
            subprocess.run(["git", "-C", repo] + cmd, check=True, capture_output=True, env=GIT_ENV)
        out = os.path.join(base, "out")
        self.assertEqual(export(out, "--no-self-check", repo=repo, mapping=mapping_path)[0], 0)
        self.assertEqual(os.stat(os.path.join(out, "run.sh")).st_mode & 0o777, 0o755)
        self.assertEqual(os.stat(os.path.join(out, "README.md")).st_mode & 0o777, 0o644)


class DefaultMapping(unittest.TestCase):
    """Without --mapping the mapping comes from the same HEAD snapshot as the files, never from the working tree."""

    def repo_with_committed_mapping(self, mapping, extra_files=None):
        files = dict(FILES, **{"tools/internal_export.json": json.dumps(mapping)})
        files.update(extra_files or {})
        repo, _unused, base = make_repo(files, mapping)
        self.addCleanup(shutil.rmtree, base, True)
        return repo, base

    def edit_working_mapping(self, repo, mapping):
        with open(os.path.join(repo, "tools", "internal_export.json"), "w", encoding="utf-8") as fh:
            json.dump(mapping, fh)

    def test_a_weakened_uncommitted_mapping_cannot_hide_a_forbidden_term(self):
        committed = base_mapping(remove=[{"paths": ["notes/*.md", "tools/internal_export.json"]}])
        repo, base = self.repo_with_committed_mapping(committed, {"src/code.txt": "Joe stays here\n"})
        self.edit_working_mapping(repo, dict(committed, forbidden_terms=[]))
        out = os.path.join(base, "out")
        code, stdout, stderr = export(out, "--no-self-check", repo=repo)
        self.assertEqual(code, 1, stdout)
        self.assertIn("src/code.txt:1: forbidden term 'joe'", stderr)
        self.assertFalse(os.path.exists(out))

    def test_an_uncommitted_edit_to_the_default_mapping_does_not_change_the_export(self):
        committed = base_mapping(remove=[{"paths": ["notes/*.md", "tools/internal_export.json"]}])
        repo, base = self.repo_with_committed_mapping(committed)
        clean = os.path.join(base, "clean")
        self.assertEqual(export(clean, "--no-self-check", repo=repo)[0], 0)
        edited = dict(committed, write={"CHANGELOG.md": "# Changed by an uncommitted edit\n"},
                      replace=committed["replace"] + [{"paths": ["README.md"], "old": "Hello", "new": "Howdy"}])
        self.edit_working_mapping(repo, edited)
        dirty = os.path.join(base, "dirty")
        code, stdout, stderr = export(dirty, "--no-self-check", repo=repo)
        self.assertEqual(code, 0, stderr)
        self.assertEqual(tree_hashes(clean), tree_hashes(dirty))

    def test_an_explicit_mapping_is_still_read_from_disk(self):
        committed = base_mapping(remove=[{"paths": ["notes/*.md", "tools/internal_export.json"]}])
        repo, base = self.repo_with_committed_mapping(committed)
        other = os.path.join(base, "other.json")
        with open(other, "w", encoding="utf-8") as fh:
            json.dump(dict(committed, write={"CHANGELOG.md": "# From the explicit mapping\n"}), fh)
        out = os.path.join(base, "out")
        code, stdout, stderr = export(out, "--no-self-check", repo=repo, mapping=other)
        self.assertEqual(code, 0, stderr)
        self.assertEqual(slurp(os.path.join(out, "CHANGELOG.md")), "# From the explicit mapping\n")

    def test_a_head_without_the_default_mapping_is_an_error(self):
        repo, _m, base = make_repo(FILES, base_mapping())
        self.addCleanup(shutil.rmtree, base, True)
        out = os.path.join(base, "out")
        code, stdout, stderr = export(out, "--no-self-check", repo=repo)
        self.assertEqual(code, 1)
        self.assertIn("tools/internal_export.json", stderr)
        self.assertFalse(os.path.exists(out))


class WritePaths(unittest.TestCase):
    """write_tree never writes outside the folder it is given."""

    BAD = ["../x", "a/../../x", "..\\..\\x", "a\\b", "/abs/x", "a//b", "./x", "a/./b", "", "a/", "x\0y"]

    def test_a_path_that_could_leave_the_folder_is_refused_and_nothing_is_written(self):
        for bad in self.BAD:
            with self.subTest(path=bad):
                base = scratch()
                self.addCleanup(shutil.rmtree, base, True)
                root = os.path.join(base, "root")
                os.makedirs(root)
                with self.assertRaises(exporter.ExportError):
                    exporter.write_tree(root, {"fine.txt": ("100644", b"ok"), bad: ("100644", b"owned")})
                self.assertEqual(sorted(os.listdir(base)), ["root"], "nothing beside the root")
                self.assertEqual(os.listdir(root), [], "and nothing before the bad path was reached")

    def test_a_symlink_in_the_way_cannot_carry_a_write_out(self):
        base = scratch()
        self.addCleanup(shutil.rmtree, base, True)
        root, outside = os.path.join(base, "root"), os.path.join(base, "outside")
        os.makedirs(root)
        os.makedirs(outside)
        os.symlink(outside, os.path.join(root, "link"))
        with self.assertRaises(exporter.ExportError):
            exporter.write_tree(root, {"link/x.txt": ("100644", b"owned")})
        self.assertEqual(os.listdir(outside), [])

    def test_ordinary_nested_paths_are_written(self):
        base = scratch()
        self.addCleanup(shutil.rmtree, base, True)
        exporter.write_tree(base, {"a/b/c.txt": ("100644", b"1"), ".hidden/x": ("100755", b"2"), "..dots/ok": ("100644", b"3")})
        self.assertEqual(slurp(os.path.join(base, "a", "b", "c.txt")), "1")
        self.assertEqual(os.stat(os.path.join(base, ".hidden", "x")).st_mode & 0o777, 0o755)

    def test_a_rename_that_leaves_the_folder_fails_the_run_and_leaves_nothing(self):
        repo, mapping_path, base = make_repo(FILES, base_mapping(rename=[{"from": "old-name.txt", "to": "a/../../escaped.txt"}]))
        self.addCleanup(shutil.rmtree, base, True)
        out = os.path.join(base, "out")
        code, stdout, stderr = export(out, "--no-self-check", repo=repo, mapping=mapping_path)
        self.assertEqual(code, 1)
        self.assertIn("a/../../escaped.txt", stderr)
        self.assertEqual(sorted(os.listdir(base)), ["mapping.json", "repo"])


class SelfCheckInterpreter(unittest.TestCase):
    """Which Python the self-check runs with, found through fakes so every branch is reached."""

    def finder(self, installed, current=(3, 13, 1)):
        paths = {name: "/fake/bin/" + name for name in installed}
        versions = {"/fake/bin/python3.12": (3, 12, 3), "/fake/bin/python3.13": (3, 13, 1),
                    "/fake/bin/python3.14": (3, 14, 0), "/fake/current": current}
        return exporter.find_python(which=paths.get, version=lambda exe: versions.get(exe), current="/fake/current")

    def test_python_3_12_on_path_is_preferred_even_when_a_newer_one_is_installed(self):
        exe, found, note = self.finder(["python3.13", "python3.12"])
        self.assertEqual((exe, found, note), ("/fake/bin/python3.12", (3, 12, 3), ""))

    def test_without_3_12_the_next_lowest_is_used_and_the_note_says_so(self):
        exe, found, note = self.finder(["python3.14", "python3.13"])
        self.assertEqual(exe, "/fake/bin/python3.13")
        self.assertIn("python3.12 was not found on PATH", note)

    def test_with_none_on_path_the_running_interpreter_is_used_and_the_note_says_so(self):
        exe, found, note = self.finder([])
        self.assertEqual((exe, found), ("/fake/current", (3, 13, 1)))
        self.assertIn("python3.12 was not found on PATH", note)
        self.assertIn("the interpreter running the exporter", note)

    def test_an_interpreter_below_the_floor_is_never_used(self):
        exe, found, note = self.finder([], current=(3, 11, 9))
        self.assertIsNone(exe)
        self.assertIn("python3.12 was not found on PATH", note)

    def test_the_report_names_the_interpreter_and_the_note(self):
        said = []
        tree, work = scratch(), scratch()
        self.addCleanup(shutil.rmtree, tree, True)
        self.addCleanup(shutil.rmtree, work, True)
        note = "python3.12 was not found on PATH; used python3.13 instead"
        failures = exporter.self_check(tree, work, False, said.append, finder=lambda: (sys.executable, (3, 13, 1), note))
        self.assertEqual(said[0], "self-check interpreter: %s (Python 3.13.1)" % sys.executable)
        self.assertEqual(said[1], "self-check: " + note)
        self.assertTrue(failures, "an empty tree has none of the tools, so the checks fail")

    def test_when_no_python_can_run_the_self_check_fails_and_says_why(self):
        said = []
        work = scratch()
        self.addCleanup(shutil.rmtree, work, True)
        failures = exporter.self_check(work, work, False, said.append, finder=lambda: (None, None, "no python at all"))
        self.assertEqual(failures, ["self-check could not run: no python at all"])


INTERNAL_MD = os.path.join(REPO, "tools", "internal", "INTERNAL.md")

# The commands of tools/internal/INTERNAL.md, one per line, run with INTERNAL, EXPORT and UPSTREAM set. A test below
# fails when the page and these lists differ, so the page stays the commands that were proven.
SETUP_COMMANDS = [
    'python3 "$EXPORT/tools/configure.py"',
    'python3 "$EXPORT/tools/configure.py" --check',
    'git -C "$INTERNAL" switch --orphan upstream',
    'cp -R "$EXPORT"/. "$INTERNAL"/',
    'git -C "$INTERNAL" add -A',
    'git -C "$INTERNAL" commit -q -m "chore: import the first export"',
    'git -C "$INTERNAL" switch -c main',
]
UPDATE_COMMANDS = [
    'cp "$INTERNAL/internal.config.json" "$EXPORT/internal.config.json"',
    'python3 "$EXPORT/tools/configure.py"',
    'git -C "$INTERNAL" worktree add "$UPSTREAM" upstream',
    'git -C "$UPSTREAM" rm -r -q .',
    'cp -R "$EXPORT"/. "$UPSTREAM"/',
    'git -C "$UPSTREAM" add -A',
    'git -C "$UPSTREAM" commit -q -m "chore: update upstream to a new export"',
    'git -C "$INTERNAL" worktree remove "$UPSTREAM"',
    'git -C "$INTERNAL" merge --no-edit upstream',
    'python3 "$INTERNAL/tools/configure.py" --check',
]
TEAM_CONFIG = {"marketplace": "acme-skills", "owner": "acme", "repository": "acme/skills",
               "repository_url": "https://git.acme.dev/acme/skills",
               "marketplace_source": "https://ghe.example.com/acme/skills.git",
               "catalog_url": "https://git.acme.dev/acme/skills/raw/main/catalog.json",
               "pages_url": "https://pages.acme.dev/skills/", "display_name": "Acme Skills",
               "author_name": "Acme Team"}


def doc_commands(text, heading):
    """The one fenced bash block of a section of INTERNAL.md that is not the `export` lines naming the folders."""
    found = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(heading), text, re.M | re.S)
    if not found:
        raise AssertionError("INTERNAL.md has no section %r" % heading)
    blocks = [b for b in re.findall(r"```bash\n(.*?)\n```", found.group(1), re.S) if not b.startswith("export ")]
    if len(blocks) != 1:
        raise AssertionError("section %r holds %d command blocks, expected 1" % (heading, len(blocks)))
    return blocks[0].splitlines()


def run_commands(commands, env):
    for line in commands:
        done = subprocess.run(["bash", "-c", line], env=env, capture_output=True, text=True)
        if done.returncode != 0:
            raise AssertionError("command failed (%d): %s\n%s%s" % (done.returncode, line, done.stdout, done.stderr))


def git_in(repo, *args):
    done = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True, env=GIT_ENV)
    if done.returncode != 0:
        raise AssertionError("git %s failed: %s" % (" ".join(args), done.stderr))
    return done.stdout


def source_repo(base):
    """A throwaway git repository holding this repository's HEAD files, so a test can change the 'public' side."""
    src = os.path.join(base, "source")
    os.makedirs(src)
    tar = subprocess.run(["git", "-C", REPO, "archive", "--format=tar", "HEAD"], capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as archive:
        archive.extractall(src, filter="data")
    for cmd in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "snapshot of the public repository"]):
        git_in(src, *cmd)
    return src


def edit(path, old, new):
    text = slurp(path)
    assert old in text, (path, old)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text.replace(old, new, 1))


TEAM_ENTRY = """    },
    {
      "name": "team-extra",
      "source": "./plugins/team-extra",
      "description": "The team's own plugin.",
      "version": "0.1.0"
    }
  ]
}
"""


class UpdateFlow(unittest.TestCase):
    """The documented upstream flow, run with git on temporary repositories."""

    @classmethod
    def setUpClass(cls):
        cls.base = scratch()
        src = source_repo(cls.base)
        with open(os.path.join(src, "doc", "old-note.md"), "w", encoding="utf-8") as fh:
            fh.write("A public note that a later export no longer has.\n")
        git_in(src, "add", "-A")
        git_in(src, "commit", "-q", "-m", "add a public note")
        cls.export1 = os.path.join(cls.base, "export1")
        code, out, err = export(cls.export1, "--no-self-check", repo=src)
        assert code == 0, out + err
        # The next public state: one file deleted, one changed.
        git_in(src, "rm", "-q", "doc/old-note.md")
        with open(os.path.join(src, "README.md"), "a", encoding="utf-8") as fh:
            fh.write("\nA later public paragraph. Install with `plugin install testing@eurus-labs`.\n")
        git_in(src, "commit", "-q", "-am", "delete the note and change the readme")
        cls.export2 = os.path.join(cls.base, "export2")
        code, out, err = export(cls.export2, "--no-self-check", repo=src)
        assert code == 0, out + err

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base, ignore_errors=True)

    def first_setup(self):
        work = tempfile.mkdtemp(prefix="flow-", dir=self.base)
        internal = os.path.join(work, "internal")
        os.makedirs(internal)
        git_in(internal, "init", "-q")
        export_dir = os.path.join(work, "export")
        shutil.copytree(self.export1, export_dir)
        with open(os.path.join(export_dir, configure.CONFIG), "w", encoding="utf-8") as fh:
            json.dump(TEAM_CONFIG, fh, indent=2)
        env = dict(GIT_ENV, INTERNAL=internal, EXPORT=export_dir, UPSTREAM=os.path.join(work, "upstream"))
        run_commands(SETUP_COMMANDS, env)
        return work, internal, env

    def add_internal_work(self, internal):
        """What the team does on main: a plugin of its own, its catalog row, and one changed README line."""
        plugin = os.path.join(internal, "plugins", "team-extra")
        for rel in (".github/plugin", ".claude-plugin", "skills/team-skill"):
            os.makedirs(os.path.join(plugin, *rel.split("/")))
        manifest = {"name": "team-extra", "description": "The team's own plugin.", "version": "0.1.0",
                    "skills": ["./skills/team-skill/"]}
        for rel in (".github/plugin/plugin.json", ".claude-plugin/plugin.json"):
            with open(os.path.join(plugin, *rel.split("/")), "w", encoding="utf-8") as fh:
                json.dump(manifest, fh, indent=2)
                fh.write("\n")
        with open(os.path.join(plugin, "README.md"), "w", encoding="utf-8") as fh:
            fh.write("# team-extra\n\nThe team's own plugin.\n")
        with open(os.path.join(plugin, "skills", "team-skill", "SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write("---\nname: team-skill\ndescription: Does the team's own thing. Use when the team asks for it.\n---\n\n"
                     "# Team skill\n\n## When not to use this skill\n\n- For anything else, do it directly.\n")
        for rel in (".github/plugin/marketplace.json", ".claude-plugin/marketplace.json"):
            edit(os.path.join(internal, rel), "    }\n  ]\n}\n", TEAM_ENTRY)
        edit(os.path.join(internal, "README.md"), "Start with Skill Manager to browse",
             "Start with the team's Skill Manager to browse")
        edit(os.path.join(internal, "README.md"), "| [`testing`]",
             "| [`team-extra`](plugins/team-extra/) | `team-skill` | The team's own. |\n| [`testing`]")
        code, out, err = run([sys.executable, "tools/build_catalog.py"], cwd=internal)
        self.assertEqual(code, 0, out + err)
        git_in(internal, "add", "-A")
        git_in(internal, "commit", "-q", "-m", "feat: add the team plugin")

    def take_second_export(self, work, env, commands):
        export_dir = os.path.join(work, "export2")
        shutil.copytree(self.export2, export_dir)
        run_commands(commands, dict(env, EXPORT=export_dir))

    def test_the_first_setup_makes_upstream_hold_the_configured_export_and_main_start_from_it(self):
        work, internal, env = self.first_setup()
        self.assertEqual(git_in(internal, "rev-parse", "--abbrev-ref", "HEAD").strip(), "main")
        self.assertEqual(git_in(internal, "rev-parse", "main").strip(), git_in(internal, "rev-parse", "upstream").strip())
        self.assertEqual(git_in(internal, "rev-list", "--count", "upstream").strip(), "1")
        self.assertEqual(git_in(internal, "status", "--porcelain").strip(), "")
        self.assertTrue(os.path.isfile(os.path.join(internal, "doc", "old-note.md")))
        self.assertIn("marketplace add https://ghe.example.com/acme/skills.git", slurp(os.path.join(internal, "README.md")))
        self.assertEqual(run([sys.executable, "tools/configure.py", "--check"], cwd=internal)[0], 0)

    def test_an_update_deletes_what_was_deleted_keeps_the_teams_work_and_the_values(self):
        work, internal, env = self.first_setup()
        self.add_internal_work(internal)
        self.take_second_export(work, env, UPDATE_COMMANDS)
        # What the public repository deleted is gone; its change is in, with the configured values.
        self.assertFalse(os.path.exists(os.path.join(internal, "doc", "old-note.md")),
                         "a file the new export no longer has survived the update")
        readme = slurp(os.path.join(internal, "README.md"))
        self.assertIn("A later public paragraph.", readme)
        self.assertIn("plugin install testing@acme-skills", readme)
        self.assertIn("marketplace add https://ghe.example.com/acme/skills.git", readme)
        self.assertNotIn("git.example.internal", readme)
        # What the team did is kept.
        self.assertIn("Start with the team's Skill Manager to browse", readme)
        self.assertTrue(os.path.isfile(os.path.join(internal, "plugins", "team-extra", "README.md")))
        files = []
        for rel in (".github/plugin/marketplace.json", ".claude-plugin/marketplace.json"):
            files.append(slurp(os.path.join(internal, rel)))
            names = [p["name"] for p in json.loads(files[-1])["plugins"]]
            self.assertIn("team-extra", names)
            self.assertIn("testing", names)
        self.assertEqual(files[0], files[1], "the two marketplace files stay identical")
        # The worktree is gone, upstream holds both exports, and the whole tree checks.
        self.assertEqual(git_in(internal, "worktree", "list", "--porcelain").count("worktree "), 1)
        self.assertEqual(git_in(internal, "rev-list", "--count", "upstream").strip(), "2")
        self.assertEqual(git_in(internal, "show", "upstream:internal.config.json"),
                         slurp(os.path.join(internal, "internal.config.json")))
        self.assertEqual(run([sys.executable, "tools/configure.py", "--check"], cwd=internal)[0], 0)
        code, out, err = run([sys.executable, "tools/validate.py"], cwd=internal)
        self.assertEqual(code, 0, out + err)
        code, out, err = run([sys.executable, "tools/build_catalog.py", "--check"], cwd=internal)
        self.assertEqual(code, 0, out + err)
        self.assertEqual(git_in(internal, "status", "--porcelain").strip(), "")

    def test_without_the_git_rm_step_the_deleted_file_survives(self):
        # The step that deletes is needed: drop it and the update keeps a file the export no longer has.
        work, internal, env = self.first_setup()
        without = [c for c in UPDATE_COMMANDS if " rm " not in c]
        self.assertEqual(len(without), len(UPDATE_COMMANDS) - 1)
        self.take_second_export(work, env, without)
        self.assertTrue(os.path.exists(os.path.join(internal, "doc", "old-note.md")))

    def test_a_config_that_misses_a_key_is_refused_before_anything_is_committed(self):
        work, internal, env = self.first_setup()
        config = json.loads(slurp(os.path.join(internal, configure.CONFIG)))
        del config["marketplace_source"]
        with open(os.path.join(internal, configure.CONFIG), "w", encoding="utf-8") as fh:
            json.dump(config, fh)
        git_in(internal, "commit", "-q", "-am", "chore: drop a key")
        before = git_in(internal, "rev-parse", "upstream")
        with self.assertRaises(AssertionError) as caught:
            self.take_second_export(work, env, UPDATE_COMMANDS)
        self.assertIn("missing 'marketplace_source'", str(caught.exception))
        self.assertEqual(git_in(internal, "rev-parse", "upstream"), before, "nothing was committed on upstream")


class InternalGuide(unittest.TestCase):
    """INTERNAL.md and the commands this file runs are the same commands."""

    def test_the_page_holds_exactly_the_commands_the_flow_test_runs(self):
        text = slurp(INTERNAL_MD)
        self.assertEqual(doc_commands(text, "Set it up"), SETUP_COMMANDS)
        self.assertEqual(doc_commands(text, "Take a new export"), UPDATE_COMMANDS)

    def test_a_changed_command_in_the_page_is_caught(self):
        text = slurp(INTERNAL_MD)
        edited = text.replace('git -C "$UPSTREAM" rm -r -q .', 'git -C "$UPSTREAM" rm -q .', 1)
        self.assertNotEqual(edited, text)
        self.assertNotEqual(doc_commands(edited, "Take a new export"), UPDATE_COMMANDS)
        dropped = text.replace('git -C "$UPSTREAM" rm -r -q .\n', "", 1)
        self.assertNotEqual(doc_commands(dropped, "Take a new export"), UPDATE_COMMANDS)

    def test_the_page_names_each_part_of_the_guide(self):
        text = slurp(INTERNAL_MD)
        for heading in ("Set it up", "Take a new export", "Install from GitHub Enterprise", "CI on GitHub Enterprise",
                        "Internal plugins", "What an export does not carry"):
            self.assertRegex(text, r"(?m)^## %s$" % re.escape(heading))
        self.assertIn("not verified", text.lower())


class Globs(unittest.TestCase):
    def test_star_stays_in_one_folder_and_double_star_crosses_folders(self):
        self.assertTrue(exporter.matches("doc/plan-1-x.md", ["doc/plan-*.md"]))
        self.assertFalse(exporter.matches("doc/sub/plan-1-x.md", ["doc/plan-*.md"]))
        self.assertTrue(exporter.matches("plugins/a/evals/archive/x/report.html", ["plugins/*/evals/archive/**"]))
        self.assertTrue(exporter.matches("a.json", ["**"]))
        self.assertTrue(exporter.matches("x/y/z.json", ["**/z.json"]))
        self.assertTrue(exporter.matches("z.json", ["**/z.json"]))
        self.assertFalse(exporter.matches("docs-plan-1.md", ["doc/plan-*.md"]))
        self.assertFalse(exporter.matches("doc/plan-1.mdx", ["doc/plan-*.md"]))


if __name__ == "__main__":
    unittest.main()
