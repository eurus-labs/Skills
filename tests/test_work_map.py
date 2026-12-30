#!/usr/bin/env python3
"""The work-map script of the `validate` skill (plan 56, part A).

No test uses the network or a real `gh`: the answers GitHub would give are built here as a `--save` file and
replayed with `--offline`, or served by a fake `gh` process.

    python3 tests/test_work_map.py
"""

import ast
import base64
import contextlib
import glob
import hashlib
import html
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
from types import SimpleNamespace
from unittest import mock
from urllib.parse import quote

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(REPO, "plugins", "verify", "skills", "validate")
SCRIPT = os.path.join(SKILL, "scripts", "work_map.py")
FIXTURE = os.path.join(REPO, "fixtures", "24-work-map")
sys.path.insert(0, os.path.dirname(SCRIPT))
import work_map  # noqa: E402

PASSED, FAILED, NOT_RUN = "passed", "failed", "not run"
WAITING, NA = "waiting (person)", "not applicable"
MISSING_KEY = object()
NOW = "2026-12-22T10:00:00Z"
APP = "northwind-tools/checkout"
PLAN = "doc/plan-1-retry.md"
BRANCH = "feat/retry"
SEARCH = re.compile(r"/pulls\?state=all&head=")


def sha(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def plan_text(status="implemented", branch=BRANCH, target="`src/`", scope="- `tests/`\n", title="Retry"):
    lines = ["# Plan 1 \u2014 %s" % title, ""]
    if status:
        lines.append("Status: %s" % status)
    if branch:
        lines.append("Branch: `%s`" % branch)
    if target:
        lines.append("Target: %s" % target)
    lines += ["", "## Decisions", "", "1. Retry twice.", "2. Then stop.", "", "## Scope", "", "In:", "", scope,
              "Out:", "", "- `docs/`", "", "## Acceptance criteria", "", "- [ ] AC1 retries", "- [ ] AC2 stops", ""]
    return "\n".join(lines)


class World:
    """The answers GitHub would give, keyed by request path, in the format `--save` writes."""

    def __init__(self, *repos):
        self.responses = {}
        for name in repos or (APP,):
            self.repo(name)

    def put(self, path, body=None, status=200, error=None):
        record = {"error": error} if error else {"status": status}
        if status == 200 and not error:
            record["body"] = body
        self.responses[path] = record

    def repo(self, name):
        self.put("repos/%s" % name, {"full_name": name, "default_branch": "main"})

    @staticmethod
    def file_path(repo, path, ref):
        return "repos/%s/contents/%s?ref=%s" % (repo, quote(path, safe="/"), quote(ref, safe="/"))

    def file(self, repo, path, ref, text):
        content = base64.b64encode(text.encode("utf-8")).decode("ascii")
        self.put(self.file_path(repo, path, ref), {"type": "file", "encoding": "base64", "content": content})

    def no_file(self, repo, path, ref):
        self.put(self.file_path(repo, path, ref), status=404)

    @staticmethod
    def search_path(repo, branch, page=1):
        head = quote("%s:%s" % (repo.split("/")[0], branch), safe=":/")
        return "repos/%s/pulls?state=all&head=%s&per_page=100&page=%d" % (repo, head, page)

    def search(self, repo, branch, *pulls):
        for pull in pulls:
            pull["head"]["ref"] = branch
        self.put(self.search_path(repo, branch), list(pulls))

    @staticmethod
    def files_path(repo, number, page=1):
        return "repos/%s/pulls/%d/files?per_page=100&page=%d" % (repo, number, page)

    @staticmethod
    def checks_path(repo, head, page=1):
        return "repos/%s/commits/%s/check-runs?per_page=100&page=%d" % (repo, head, page)

    def checks(self, repo, head, *runs):
        """Each run is a conclusion, or `running`."""
        items = [{"id": n + 1, "name": "test-%d" % n, "status": "in_progress" if r == "running" else "completed",
                  "conclusion": None if r == "running" else r, "head_sha": head} for n, r in enumerate(runs)]
        self.put(self.checks_path(repo, head), {"total_count": len(items), "check_runs": items})

    def pull(self, number, files, repo=APP, state="merged", body="", title="Retry payments", checks=("success",),
             listed=False):
        """A pull request with its file list and check runs; returns the object a search would hold."""
        head = sha("%s#%d" % (repo, number))
        data = {"number": number, "state": "open" if state == "open" else "closed", "title": title, "body": body,
                "merged_at": "2026-12-18T09:30:00Z" if state == "merged" else None, "head": {"sha": head, "ref": BRANCH}}
        if listed:
            self.put("repos/%s/pulls/%d" % (repo, number), data)
        self.put(self.files_path(repo, number), [{"filename": f, "status": "modified"} for f in files])
        self.checks(repo, head, *checks)
        return data

    def judge(self, pull, card="T-1", verdict="pass", repo=APP, changed=(), supersedes="", status="ahead",
              name="change-judge-1.json", commit=None, text=None):
        """The card and verdict a PR holds; `changed` are the files `compare` names after the verdict."""
        head, number = pull["head"]["sha"], pull["number"]
        commit = commit or sha("judged %s %s" % (card, head))
        card_path = ".livingprocess/cards/%s.md" % card
        verdict_path = ".livingprocess/verdicts/%s/%s" % (card, name)
        listed = self.responses[self.files_path(repo, number)]["body"]
        for path in (card_path, verdict_path):
            if path not in [f["filename"] for f in listed]:
                listed.append({"filename": path, "status": "added"})
        header = "supersedes: %s\n" % supersedes if supersedes else ""
        self.file(repo, card_path, head, "---\ncard: %s\n%s---\n\n## Goal\nRetry.\n" % (card, header))
        document = {"card": card, "commit": commit, "verdict": verdict, "judge": {"role": "change-judge"}}
        self.file(repo, verdict_path, head, text if text is not None else json.dumps(document))
        files = [{"filename": f, "status": "modified"} for f in changed or [verdict_path]]
        self.put(self.compare_path(repo, commit, head), {"status": status, "files": files})
        return commit

    @staticmethod
    def compare_path(repo, commit, head):
        return "repos/%s/compare/%s...%s" % (repo, commit, head)

    def planned(self, path=PLAN, text=None, repo=APP, ref="main", branch=BRANCH, pulls=()):
        """A plan on `ref`, the same file at every PR head, and the branch search."""
        text = text if text is not None else plan_text(branch=branch)
        self.file(repo, path, ref, text)
        for pull in pulls:
            self.file(repo, path, pull["head"]["sha"], text)
        if branch:
            self.search(repo, branch, *pulls)

    def good(self, number=7, path=PLAN, branch=BRANCH, **kwargs):
        """A merged PR that carries its implemented plan, with CI and a current change-judge pass."""
        files = kwargs.pop("files", [path, "src/retry.py", "tests/test_retry.py"])
        judged = kwargs.pop("judged", True)
        pull = self.pull(number, files, **kwargs)
        if judged:
            self.judge(pull, repo=kwargs.get("repo", APP))
        return pull


def problem(pid="W-1", plans=PLAN, prs="", no_plan="", confirmed="", title="Payments fail", repo=APP):
    lines = ["## %s %s" % (pid, title), 'Problem: "A payment fails once and stays failed." (owner, 2026-12-10)']
    if plans:
        refs = [p if ":" in p else "%s:%s" % (repo, p) for p in plans.split(",")]
        lines.append("Plans: " + ", ".join(refs))
    if no_plan:
        lines.append("No plan: " + no_plan)
    if prs:
        lines.append("PRs: " + ", ".join(p if "/" in p else repo + p for p in prs.split(",")))
    if confirmed:
        lines.append("Confirmed: " + confirmed)
    return "\n".join(lines) + "\n"


class Result:
    def __init__(self, code, stdout, stderr):
        self.code, self.stdout, self.stderr = code, stdout, stderr
        self.document = self.page = self.path = None
        if stdout:
            first, self.path = stdout.splitlines()[0], stdout.splitlines()[-1]
            self.document = json.loads(first)
            with open(self.path, encoding="utf-8") as handle:
                self.page = handle.read()

    def links(self, rule, number=0):
        return [x for x in self.document["problems"][number]["links"] if x["rule"] == rule]

    def results(self, rule, number=0):
        return [x["result"] for x in self.links(rule, number)]

    def one(self, rule, number=0):
        found = self.links(rule, number)
        assert len(found) == 1, (rule, found)
        return found[0]

    def status(self, number=0):
        return self.document["problems"][number]["status"]


def invoke(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = work_map.main(argv)
    return code, out.getvalue(), err.getvalue()


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="test-work-map-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        return path

    def saved(self, world, name="saved.json"):
        return self.write(name, json.dumps({"format": "work-map.responses/1", "generated_at": NOW,
                                            "responses": world.responses}))

    def check(self, world, text, *extra):
        argv = ["check", self.write("work-map.md", text), "--offline", self.saved(world),
                "--out", os.path.join(self.dir, "out")]
        return Result(*invoke(argv + list(extra)))

    def one_good(self, **kwargs):
        world = World()
        pull = world.good(**kwargs)
        world.planned(pulls=[pull])
        return world, pull


# ---------------------------------------------------------------------------------------------------------
# AC1


R = {"P": PASSED, "F": FAILED, "N": NOT_RUN, "W": WAITING, "-": NA}
TABLE = """
W-1  P P P P P P P P solved
W-2  P P P P P P P W waiting
W-3  P P W - - - - N waiting
W-4  P P P N - - - N progress
W-5  P P P F - - - N broken
W-6  P - - P - P N N unproven
W-7  F - - - - - - N broken
W-8  P F - - - - - N broken
W-9  P N - - - - - N unproven
W-10 P P F N - - - N broken
W-11 P P P P F P P N broken
W-12 P P P P F P P N broken
W-13 P P P P P P P W waiting
W-14 P P P P P F - N broken
W-15 P P P P P W W N waiting
W-16 P P P P P P F N broken
W-17 P P P P P P F N broken
W-18 P P P P P P F N broken
W-19 P P P P P P N N unproven
W-20 P P P P P P P P solved
W-21 P P P P N P P N unproven
W-22 P P P N - - - N progress
W-23 P - - F - - - N broken
W-24 P P P P N P N N unproven
"""
STATUS = {"solved": "solved", "waiting": "waiting (person)", "progress": "in progress", "broken": "broken",
          "unproven": "not proven"}


def expected_table():
    rows = {}
    for line in TABLE.split("\n"):
        if line.strip():
            parts = line.split()
            rows[parts[0]] = ([R[c] for c in parts[1:9]], STATUS[parts[9]])
    return rows


def run_fixture(out):
    argv = ["check", os.path.join(FIXTURE, "work-map.md"), "--offline", os.path.join(FIXTURE, "responses.json"),
            "--out", out]
    return Result(*invoke(argv))


class TestRules(Case):
    def test_truth_table(self):
        result = run_fixture(self.dir)
        self.assertEqual(result.code, 1)
        self.assertEqual(result.document["verdict"], "failed")
        expected = expected_table()
        self.assertEqual(len(expected), 24)
        got = {}
        for number, entry in enumerate(result.document["problems"]):
            cells = []
            for rule in range(1, 9):
                values = set(result.results("R%d" % rule, number))
                self.assertEqual(len(values), 1, (entry["id"], rule, values))
                cells.append(values.pop())
            got[entry["id"]] = (cells, entry["status"])
        self.assertEqual([p["id"] for p in result.document["problems"]], list(expected))
        for pid, row in expected.items():
            self.assertEqual(got[pid], row, pid)
        # No fixture link fits two columns, so the order between them is checked on its own.
        self.assertEqual(work_map.decide(["f"], ["w"], ["n"]), FAILED)
        self.assertEqual(work_map.decide(waiting=["w"], not_run=["n"]), WAITING)


# ---------------------------------------------------------------------------------------------------------
# AC2


class TestPlanAndPr(Case):
    def test_shared_branch_three_plans(self):
        world = World()
        paths = ["doc/plan-%d.md" % n for n in (1, 2, 3)]
        closed = world.good(11, paths[0], state="closed", judged=False)
        second = world.good(12, paths[1])
        third = world.good(13, paths[2])
        for path, own in zip(paths, (closed, second, third)):
            world.file(APP, path, "main", plan_text())
            world.file(APP, path, own["head"]["sha"], plan_text())
        world.search(APP, BRANCH, closed, second, third)
        result = self.check(world, problem(plans=",".join(paths)))
        pairs = [(x["from"].split("#")[1], x["to"].split(":")[1]) for x in result.links("R5")]
        self.assertEqual(pairs, [("11", paths[0]), ("12", paths[1]), ("13", paths[2])])
        self.assertEqual(result.results("R4"), [PASSED] * 3)
        self.assertEqual([x["to"] for x in result.links("R4")], [APP + "#11", APP + "#12", APP + "#13"])
        self.assertEqual(result.results("R6"), [FAILED, PASSED, PASSED])

    def test_listed_pr_taken_by_plan(self):
        world = World()
        pull = world.good(listed=True)
        world.planned(text=plan_text(branch=""), branch="", pulls=[pull])
        result = self.check(world, problem(prs="#7"))
        self.assertEqual(result.one("R4")["to"], APP + "#7")
        self.assertEqual(result.results("R4"), [PASSED])
        self.assertEqual(result.one("R5")["result"], PASSED)
        self.assertEqual(len(result.links("R6")), 1)

    def test_listed_pr_checked_alone(self):
        world, pull = self.one_good()
        other = world.pull(8, ["src/other.py"], listed=True, checks=("failure",))
        result = self.check(world, problem(prs="#8"))
        self.assertEqual([x["to"] for x in result.links("R4")], [APP + "#7", APP + "#8"])
        self.assertEqual([x["from"] for x in result.links("R5")], [APP + "#7"])
        self.assertEqual([x["from"] for x in result.links("R6")], [APP + "#7", APP + "#8"])
        self.assertEqual(result.results("R7"), [PASSED, FAILED])
        self.assertEqual(result.status(), "broken")
        self.assertEqual(other["number"], 8)
        self.assert_listed_pr_that_cannot_be_read_has_its_own_link_and_box()

    def assert_listed_pr_that_cannot_be_read_has_its_own_link_and_box(self):
        url = "https://github.com/%s/pull/8" % APP
        for status, expected, mark in ((404, FAILED, "\u2717"), (403, NOT_RUN, "\u25cb")):
            with self.subTest(status=status):
                world, _ = self.one_good()
                world.put("repos/%s/pulls/8" % APP, status=status)
                result = self.check(world, problem(prs="#8"))
                link = result.one("R4")
                self.assertEqual((link["result"], link["to"]), (expected, "%s#7, %s#8" % (APP, APP)))
                lane = lanes(result.page)["W-1"]
                self.assertIn(url, {a.get("href") for a in lane.iter(SVG + "a")})
                self.assertIn('href="%s"' % url, result.page[result.page.index("<h2>Summary"):])
                box_ = next(g for g in lane.findall(SVG + "g") if "#8notfoundornotreadable" in joined(g))
                self.assertIn(mark, words(box_))
                self.assertNotIn("NoPRfound", joined(lane))

    def test_closed_beside_merged(self):
        world = World()
        merged = world.good()
        closed = world.pull(8, ["src/retry.py"], state="closed", listed=True)
        world.planned(pulls=[merged])
        world.search(APP, BRANCH, merged, closed)
        result = self.check(world, problem(prs="#8"))
        self.assertEqual(result.one("R4")["to"], APP + "#7")
        self.assertEqual([x["from"] for x in result.links("R6")], [APP + "#7"])
        self.assertEqual(result.results("R6"), [PASSED])
        self.assertNotIn("#8", json.dumps(result.document))

    def test_branch_line_with_prose(self):
        for line, branch in (("Branch: `feat/a` \u2014 the only branch `this` host may push", "feat/a"),
                             ("Branch: feat/b and some more words", "feat/b"),
                             ("Branch: the planner picks `feat/c`", "feat/c")):
            with self.subTest(line=line):
                world = World()
                text = plan_text(branch="").replace("Target:", line + "\nTarget:")
                pull = world.good()
                world.planned(text=text, branch=branch, pulls=[pull])
                result = self.check(world, problem())
                self.assertEqual(result.one("R4")["result"], PASSED)
                self.assertEqual(result.one("R4")["to"], APP + "#7")
        self.assert_branch_is_taken_as_written()
        self.assert_fences_in_a_plan()
        self.assert_comments_in_a_plan()

    def assert_comments_in_a_plan(self):
        hidden = "Status: implemented\n"
        cases = [("<!--\n%s-->\n" % hidden, "draft"), ("   <!-- note\n%s  end --> x\n" % hidden, "draft"),
                 ("<!-- closed on its own line -->\n", "draft"), ("<!--\n```\n~~~\n%s-->\n" % hidden, "draft"),
                 ("```\n<!--\n%s```\n" % hidden, "draft"), ("A `<!--` starts a comment.\n", "draft"),
                 ("text <!--\n", "draft"), ("    <!--\n", "draft"), ("<!-->\n%s-->\n" % hidden, "draft")]
        for before, word in cases:
            with self.subTest(before=before):
                self.assertEqual(work_map.plan_status("# P\n\n%sStatus: draft\n" % before), word)
        for text in ("<!--\n%s" % hidden, "<!--\n%s-->\n" % hidden, "<!-- %s" % hidden):
            with self.subTest(text=text):
                self.assertEqual(work_map.plan_status("# P\n\n" + text), "")
        self.assertEqual(work_map.plan_branch("<!--\nBranch: `feat/a`\n-->\nBranch: `feat/b`\n"), "feat/b")
        world = World()
        pull = world.good()
        world.planned(text=plan_text("draft").replace("Status:", "<!--\n%s-->\nStatus:" % hidden), pulls=[pull])
        self.assertEqual(self.check(world, problem()).one("R3")["result"], WAITING)

    def assert_branch_is_taken_as_written(self):
        for line, branch in (("Branch: feat/retry.", "feat/retry."), ("Branch: feat/retry, then", "feat/retry,"),
                             ("Branch: ` feat/retry `", " feat/retry "), ("Branch: `feat/retry `", "feat/retry ")):
            with self.subTest(line=line):
                self.assertEqual(work_map.plan_branch("# P\n%s\n" % line), branch)
        world = World()
        world.planned(text=plan_text(branch="").replace("Target:", "Branch: ` feat/retry `\nTarget:"), branch="")
        link = self.check(world, problem()).one("R4")
        self.assertIn("not a usable branch name", link["gap"])
        self.assertEqual(link["result"], NOT_RUN)

    def assert_fences_in_a_plan(self):
        inside = "Status: implemented\n"
        for fence in ("````\n```\n%s```\n````\n", "```\n~~~\n%s```\n", "~~~\n```\n%s~~~\n",
                      "```\n``` not-a-close\n%s```\n", "```\n%s"):
            with self.subTest(fence=fence):
                self.assertEqual(work_map.plan_status("# P\n\n%sStatus: draft\n" % (fence % inside)),
                                 "" if fence == "```\n%s" else "draft")
        self.assertEqual(work_map.plan_status("``` `inline` ```\nStatus: draft\n"), "draft")
        for pad in ("    ", "\t", " " * 8):
            with self.subTest(pad=pad):
                text = "# P\n\n%s```\n%s%s```\t\nStatus: draft\n" % (pad, inside, pad)
                self.assertEqual(work_map.plan_status(text), "draft")
                self.assertEqual(work_map.plan_status("# P\n\n%s```\n%s" % (pad, inside)), "")

    def test_implemented_without_branch(self):
        world = World()
        world.planned(text=plan_text(branch=""), branch="")
        result = self.check(world, problem())
        self.assertEqual(result.one("R4")["result"], NOT_RUN)
        self.assertIn("without a `Branch:`", result.one("R4")["gap"])
        self.assertEqual(result.status(), "in progress")

    def test_open_pr_still_approved(self):
        for carried, expected in ((True, NOT_RUN), (False, FAILED)):
            with self.subTest(carried=carried):
                world = World()
                files = ([PLAN] if carried else []) + ["src/retry.py"]
                pull = world.good(files=files, state="open")
                world.planned(text=plan_text("approved"), pulls=[pull])
                result = self.check(world, problem())
                self.assertEqual(result.one("R5")["result"], expected)
                self.assertEqual("does not carry" in result.one("R5")["gap"], not carried)
                self.assertNotIn("not `implemented`", result.one("R5")["gap"])
        self.assert_status_is_a_whole_word()

    def assert_status_is_a_whole_word(self):
        for line, word in (("approved", "approved"), ("approved (owner)", "approved"), ("approved, then", "approved"),
                           ("implemented.", "implemented"), ("draft; later", "draft"), ("approved123", ""),
                           ("implemented-x", ""), ("approved_x", ""), ("approved\u00e9", "")):
            with self.subTest(line=line):
                self.assertEqual(work_map.plan_status("# P\n\nStatus: %s\n" % line), word)

    def test_scope_warning(self):
        self.assert_many_stars_finish()
        target = "`src/*.py`, `lib/**/gen.py`, `config`, `assets/`, `site/img`, `gen/*/*/*/*/*/*/*.txt`"
        scope = "- `tests/fixtures`\nOut of scope:\n\n- `secret/keys.py`\n"
        inside = [PLAN, "src/a.py", "lib/x/y/gen.py", "lib/gen.py", "assets/a/b.png", "site/img/x.png",
                  "tests/fixtures/one/two.json", ".livingprocess/records/r.json", "gen/a/b/c/d/e/f/g.txt"]
        outside = ["src/deep/b.py", "lib/x/other.py", "site/index.html", "secret/keys.py", "tests/test_a.py",
                   "gen/a/g.txt"]
        world = World()
        pull = world.good(files=inside + outside)
        world.planned(text=plan_text(target=target, scope=scope), pulls=[pull])
        link = self.check(world, problem()).one("R5")
        self.assertEqual(link["result"], PASSED)
        warned = sorted(re.findall(r"warning: (\S+) is outside the plan", link["gap"]))
        self.assertEqual(warned, sorted(outside))
        self.assert_rename_touches_both_names()

    def assert_rename_touches_both_names(self):
        world = World()
        pull = world.good()
        listed = world.responses[world.files_path(APP, 7)]["body"]
        listed.append({"filename": "src/moved.py", "status": "renamed", "previous_filename": "forbidden/old.py"})
        world.planned(pulls=[pull])
        result = self.check(world, problem())
        link = result.one("R5")
        self.assertIn("warning: forbidden/old.py is outside the plan", link["gap"])
        self.assertIn("%d file(s), 1 outside the plan" % len(listed), link["evidence"])
        for old in (None, "", 7):
            with self.subTest(previous=old):
                listed[-1] = {"filename": "src/moved.py", "status": "renamed", "previous_filename": old}
                result = self.check(world, problem())
                self.assertEqual((result.one("R5")["result"], result.one("R7")["result"]), (NOT_RUN, NOT_RUN))
                self.assertIn("renamed", result.one("R5")["gap"])
        for entry in ({"filename": "src/moved.py"}, {"filename": "src/moved.py", "status": "odd"},
                      {"filename": "", "status": "added"}):
            with self.subTest(entry=entry):
                listed[-1] = entry
                self.assertEqual(self.check(world, problem()).one("R5")["result"], NOT_RUN)

    def assert_many_stars_finish(self):
        """In a child process, so that a matcher that backtracks fails at the time limit and does not hang."""
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import work_map; "
                "p, f = '**a' * 12 + 'c', 'a' * 120; "
                "print(work_map.covers(p, f), work_map.covers(p, f + 'c'))")
        run = subprocess.run([sys.executable, "-c", code, os.path.dirname(work_map.__file__)],
                             capture_output=True, text=True, timeout=10)
        self.assertEqual(run.stdout.split(), ["False", "True"], run.stderr)

    def test_failed_wins_in_r5(self):
        world = World()
        pull = world.good(files=["src/retry.py"])
        world.planned(text=plan_text(target="", scope="- words only\n"), pulls=[pull])
        link = self.check(world, problem()).one("R5")
        self.assertEqual(link["result"], FAILED)
        self.assertIn("does not carry the plan file", link["gap"])
        self.assertIn("names no scope path", link["gap"])

    def test_no_plan_without_prs(self):
        result = self.check(World(), problem(plans="", no_plan="too small for a plan"))
        self.assertEqual(result.one("R1")["result"], FAILED)
        self.assertIn("`No plan:` without `PRs:`", result.one("R1")["gap"])
        self.assertEqual((result.status(), result.code), ("broken", 1))


# ---------------------------------------------------------------------------------------------------------
# AC3


class TestEvidence(Case):
    def evidence(self, checks=("success",), judged=True, body="", state="merged", change=None):
        world = World()
        pull = world.good(checks=checks, judged=judged, body=body, state=state)
        if change:
            change(world, pull)
        world.planned(pulls=[pull])
        return self.check(world, problem())

    def test_ci_states(self):
        cases = [(("success", "neutral", "skipped"), "merged", PASSED), (("success", "failure"), "merged", FAILED),
                 (("cancelled",), "merged", FAILED), (("timed_out",), "merged", FAILED),
                 ((None,), "merged", FAILED), (("success", "running"), "open", WAITING),
                 (("running", "failure"), "open", FAILED), ((), "merged", NOT_RUN)]
        for checks, state, expected in cases:
            with self.subTest(checks=checks):
                link = self.evidence(checks=checks, state=state).one("R7")
                self.assertEqual(link["result"], expected, link)
        self.assert_check_runs_name_the_head()
        link = self.evidence(checks=("success", "running", "running"), state="open").one("R7")
        note = "running (1 of 3 done), 1/3 checks passed @" + sha("%s#7" % APP)[:7]
        self.assertIn("CI is running", link["gap"])
        result = self.evidence(checks=("success", "running", "running"), state="open")
        self.assertIn(re.sub(r"\s+", "", note), joined(lanes(result.page)["W-1"]))

    def assert_check_runs_name_the_head(self):
        for head_sha, status in (("0" * 40, "completed"), (None, "completed"), (7, "completed"), ("", "completed"),
                                 (True, "odd")):
            with self.subTest(head_sha=head_sha, status=status):
                def change(world, pull):
                    head = pull["head"]["sha"]
                    run = {"id": 1, "name": "a", "status": status, "conclusion": "success",
                           "head_sha": head if head_sha is True else head_sha}
                    world.put(world.checks_path(APP, head), {"total_count": 1, "check_runs": [run]})
                link = self.evidence(change=change).one("R7")
                self.assertEqual(link["result"], NOT_RUN, link)
                self.assertIn("malformed check run", link["gap"])
        for bad in (MISSING_KEY, None, "1", 1.0, True):
            with self.subTest(id=bad):
                def change(world, pull):
                    head = pull["head"]["sha"]
                    run = {"id": bad, "name": "a", "status": "completed", "conclusion": "success", "head_sha": head}
                    if bad is MISSING_KEY:
                        del run["id"]
                    world.put(world.checks_path(APP, head), {"total_count": 1, "check_runs": [run]})
                link = self.evidence(change=change).one("R7")
                self.assertEqual(link["result"], NOT_RUN, link)
                self.assertIn("malformed check run", link["gap"])

    def test_verdict_currency(self):
        cases = [(dict(changed=[".livingprocess/records/a.json", PLAN]), PASSED),
                 (dict(status="identical"), PASSED), (dict(changed=["src/retry.py"]), NOT_RUN),
                 (dict(status="diverged"), NOT_RUN), (dict(status="behind"), NOT_RUN),
                 (dict(changed=[".livingprocess/x%d" % n for n in range(299)]), PASSED),
                 (dict(changed=[".livingprocess/x%d" % n for n in range(300)]), NOT_RUN),
                 (dict(verdict="hold"), FAILED), (dict(verdict="hold", changed=["src/retry.py"]), NOT_RUN)]
        for kwargs, expected in cases:
            with self.subTest(kwargs={k: (v if k != "changed" else len(v)) for k, v in kwargs.items()}):
                result = self.evidence(judged=False, change=lambda w, p: w.judge(p, **kwargs))
                self.assertEqual(result.one("R7")["result"], expected, result.one("R7"))
        self.assert_renames_and_odd_comparisons_are_not_current()
        self.assert_only_the_change_judge_counts()
        self.assert_a_verdict_counts_only_for_its_card()

    def assert_only_the_change_judge_counts(self):
        for role, word in (("plan-judge", "hold"), ("plan-judge", "pass"), (None, "hold"), ("change-judge", "HOLD")):
            with self.subTest(role=role, word=word):
                def change(world, pull):
                    world.judge(pull)
                    text = json.dumps({"card": "T-1", "commit": sha("x"), "verdict": word, "judge": {"role": role}})
                    world.judge(pull, name="change-judge-2.json", text=text, commit=sha("x"))
                link = self.evidence(judged=False, change=change).one("R7")
                self.assertEqual(link["result"], PASSED, link)
                self.assertIn("change-judge-2.json does not count", link["gap"])

    def assert_a_verdict_counts_only_for_its_card(self):
        for other, word in ((other, word) for other in ("T-999", "t-1", None, 1) for word in ("pass", "hold")):
            with self.subTest(card=other, word=word):
                document = {"commit": sha("x"), "verdict": word, "judge": {"role": "change-judge"}}
                if other is not None:
                    document["card"] = other
                text = json.dumps(document)

                def alone(world, pull):
                    world.judge(pull, text=text, commit=sha("x"))

                def beside_a_pass(world, pull):
                    world.judge(pull)
                    world.judge(pull, name="change-judge-2.json", text=text, commit=sha("x"))

                for change, expected, name in ((alone, NOT_RUN, "change-judge-1.json"),
                                               (beside_a_pass, PASSED, "change-judge-2.json")):
                    link = self.evidence(judged=False, change=change).one("R7")
                    self.assertEqual(link["result"], expected, link)
                    self.assertIn(name + " does not count: its `card` is not `T-1`", link["gap"])

    def assert_renames_and_odd_comparisons_are_not_current(self):
        card = ".livingprocess/cards/T-1.md"
        renamed = {"filename": card, "status": "renamed"}
        cases = [({"status": "ahead", "files": [dict(renamed, previous_filename="src/retry.py")]}, "not current"),
                 ({"status": "ahead", "files": [renamed]}, "not readable"),
                 ({"status": "ahead", "files": [{"filename": card}]}, "not readable"),
                 ({"status": "odd", "files": []}, "not readable")]
        for body, reason in cases:
            with self.subTest(body=body):
                def change(world, pull):
                    commit = world.judge(pull)
                    world.put(world.compare_path(APP, commit, pull["head"]["sha"]), body)
                link = self.evidence(judged=False, change=change).one("R7")
                self.assertEqual(link["result"], NOT_RUN, link)
                self.assertIn(reason, link["gap"])

    def test_three_cards_need_three_passes(self):
        def cards(third):
            def change(world, pull):
                world.judge(pull, "T-1")
                world.judge(pull, "T-2")
                if third:
                    world.judge(pull, "T-3")
                else:
                    world.judge(pull, "T-3", name="plan-judge-1.json")
            return change
        self.assertEqual(self.evidence(judged=False, change=cards(True)).one("R7")["result"], PASSED)
        link = self.evidence(judged=False, change=cards(False)).one("R7")
        self.assertEqual(link["result"], NOT_RUN)
        self.assertIn("no current pass for T-3", link["gap"])
        self.assert_stale_card_named_once()
        self.assert_stale_verdict_hides_no_missing_card()

    def test_superseded_card_skipped(self):
        def change(world, pull):
            world.judge(pull, "T-1", verdict="hold")
            world.judge(pull, "T-2", supersedes="T-0, T-1")
        link = self.evidence(judged=False, change=change).one("R7")
        self.assertEqual(link["result"], PASSED, link)
        self.assertIn("pass on T-2", link["evidence"])
        self.assertNotIn("T-1", link["evidence"] + link["gap"])
        self.assert_quoted_supersedes()
        self.assert_supersedes_loops_are_kept()

    def assert_supersedes_loops_are_kept(self):
        def r7(*cards):
            def change(world, pull):
                for card, verdict, supersedes in cards:
                    name = "change-judge-1.json" if verdict else "plan-judge-1.json"
                    world.judge(pull, card, verdict=verdict or "pass", supersedes=supersedes, name=name)
            return self.evidence(judged=False, change=change).one("R7")

        for name, cards, held in (
                ("names itself", [("T-1", "hold", "T-1"), ("T-2", "pass", "")], "T-1"),
                ("two-card loop", [("T-1", "hold", "T-2"), ("T-2", "pass", "T-1")], "T-1"),
                ("loop through a second name", [("T-1", "hold", "T-0, T-2"), ("T-2", "pass", "T-1")], "T-1")):
            with self.subTest(name):
                link = r7(*cards)
                self.assertEqual(link["result"], FAILED, link)
                self.assertIn("hold on %s" % held, link["gap"])
        with self.subTest("a loop card without a verdict"):
            link = r7(("T-1", "pass", "T-2"), ("T-2", "", "T-1"))
            self.assertEqual(link["result"], NOT_RUN, link)
            self.assertIn("no current pass for T-2", link["gap"])
        for name, cards, passed in (
                ("a chain", [("T-1", "hold", ""), ("T-2", "hold", "T-1"), ("T-3", "pass", "T-2")], "pass on T-3"),
                ("superseded by a loop card", [("T-0", "hold", ""), ("T-1", "pass", "T-2, T-0"),
                                               ("T-2", "pass", "T-1")], "pass on T-1, T-2")):
            with self.subTest(name):
                link = r7(*cards)
                self.assertEqual(link["result"], PASSED, link)
                self.assertIn(passed, link["evidence"])

    def assert_quoted_supersedes(self):
        for value in ('"T-1"', "'T-1'", "'T-0', \"T-1\"  # old"):
            with self.subTest(value=value):
                def change(world, pull):
                    world.judge(pull, "T-1", verdict="hold")
                    world.judge(pull, "T-2", supersedes=value)
                link = self.evidence(judged=False, change=change).one("R7")
                self.assertEqual(link["result"], PASSED, link)

    def test_verify_block(self):
        head = sha("%s#7" % APP)

        def block(word, named):
            return "```json\n%s\n```\n" % json.dumps({"verdict": word, "change": {"head": named}})

        cases = [(block("verified", head[:7]), PASSED), (block("verified", head), PASSED),
                 (block("failed", head[:7]), FAILED), (block("verification incomplete", head), NOT_RUN),
                 (block("verified", head[:6]), NOT_RUN), (block("verified", "f" * 9), NOT_RUN),
                 (block("failed", head) + block("verified", head), PASSED),
                 (block("verified", head) + block("verification incomplete", head), NOT_RUN),
                 (block("verified", head) + block("failed", "f" * 9), PASSED),
                 (block("verified", head) + block("approved", head), PASSED),
                 ("verdict: verified", NOT_RUN), ('```json\n{"verdict": "verified", "change": NaN}\n```', NOT_RUN)]
        for body, expected in cases:
            with self.subTest(body=body):
                link = self.evidence(judged=False, body=body).one("R7")
                self.assertEqual(link["result"], expected, link)
        self.assert_an_unclosed_block_is_no_proof(head)
        self.assert_a_commented_block_is_no_proof(head)
        self.assert_no_layout_hides_a_later_failure(head)
        self.assert_a_broken_last_block_is_no_proof(head)
        self.assert_a_mid_line_opener_hides(head)

    def assert_a_mid_line_opener_hides(self, head):
        def block(word):
            return "```json\n%s\n```\n" % json.dumps({"verdict": word, "change": {"head": head}})

        good = block("verified")
        for opener in ("<div><!--", "text <!--", "<!-- a --> <!--", "<!--\nx\n--> <!--", "text <!--\n--> and <!--",
                       "`a` <!--", "` <!--", "`` <!-- `", "\\`<!--\\`"):
            with self.subTest(opener=opener):
                self.assertEqual(work_map.verify_block(opener + "\n" + good + "-->\n", head), "")
                self.assertEqual(work_map.verify_block(opener + "\n" + block("failed"), head), "failed")
                later = good + opener + "\n" + block("verification incomplete")
                self.assertEqual(work_map.verify_block(later, head), "")
        for before in ("Write `<!--` first.", "Write ``<!--`` first.", "```a ` <!-- ```b", "text <!-- x -->",
                       "text <!--\nx -->", "<div><!--\n<!-- x -->", "a `b` <!-- ` --> c"):
            with self.subTest(before=before):
                self.assertEqual(work_map.verify_block(before + "\n" + good, head), "verified")
        link = self.evidence(judged=False, body="<div><!--\n" + good + "-->\n").one("R7")
        self.assertEqual(link["result"], NOT_RUN, link)
        for unit in ("`", "<!--", "`a", "<!---->", "\\`"):
            with self.subTest(long=unit):
                line = (unit * 65000)[:65000]
                start = time.monotonic()
                work_map.verify_block("x " + line + "\n" + good, head)
                self.assertLess(time.monotonic() - start, 1)
        ticks = " ".join("`" * n for n in range(1, 360))       # no run has a closer
        start = time.monotonic()
        work_map.verify_block(ticks + " <!--\n" + good, head)
        self.assertLess(time.monotonic() - start, 1)

    def assert_no_layout_hides_a_later_failure(self, head):
        def fenced(word, pad="", close="```", first=None):
            data = json.dumps({"verdict": word, "change": {"head": head}}, indent=1)
            lines = ["```json"] + data.split("\n") + [close]
            return "".join((first if first is not None and n == 0 else pad) + line + "\n"
                           for n, line in enumerate(lines))

        good = fenced("verified")
        for name, later in (("tab after the closing fence", fenced("failed", close="```\t")),
                            ("spaces and tabs after it", fenced("failed", close="``` \t ")),
                            ("in a list item", "1. run\n\n" + fenced("failed", "    ")),
                            ("indented by a tab", "- run\n\n" + fenced("failed", "\t")),
                            ("indented far", fenced("failed", " " * 12)),
                            ("on the line of the list marker", fenced("failed", "  ", first="- ")),
                            ("in a quote", fenced("failed", "> ")),
                            ("after a literal fence in indented code", "    ```\n\n" + fenced("failed")),
                            ("after an indented comment opener", "    <!--\n\n" + fenced("failed"))):
            with self.subTest(name):
                word = work_map.verify_block(good + later, head)
                self.assertNotEqual(word, "verified")
                if not name.startswith("after a literal"):
                    self.assertEqual(word, "failed")
        for name, body, word in (("a list item alone", "- run\n\n" + fenced("verified", "    "), "verified"),
                                 ("an indented pass after a failure", fenced("failed") + fenced("verified", "\t"),
                                  "verified"),
                                 ("an indented comment", "- x\n\n    <!--\n" + fenced("verified", "    ") + "    -->\n",
                                  ""),
                                 ("a quoted pass alone", fenced("verified", "> "), "")):
            with self.subTest(name):
                self.assertEqual(work_map.verify_block(body, head), word)
        link = self.evidence(judged=False, body=good + "1. again\n\n" + fenced("failed", "    ")).one("R7")
        self.assertEqual(link["result"], FAILED, link)

    def assert_a_broken_last_block_is_no_proof(self, head):
        data = json.dumps({"verdict": "failed", "change": {"head": head[:12]}})
        good = "```json\n%s\n```\n" % data.replace("failed", "verified")
        for name, later in (("not closed", "```json\n%s\n" % data),
                            ("closed by the other character", "```json\n%s\n~~~\n" % data),
                            ("a trailing comma", "```json\n%s,}\n```\n" % data[:-1]),
                            ("text after the JSON", "```json\n%s\nsee above\n```\n" % data)):
            with self.subTest(name):
                # GitHub renders a block that is not closed to the end of the body: its failure counts
                self.assertEqual(work_map.verify_block(good + later, head), "failed" if name == "not closed" else "")
                self.assertEqual(work_map.verify_block(later + good, head), "" if "```\n" not in later
                                 else "verified")
        for word in ("verified", "verification incomplete"):
            with self.subTest(open_block=word):
                later = "```json\n%s\n" % data.replace("failed", word)
                self.assertEqual(work_map.verify_block(good + later, head), "")
        link = self.evidence(body="```json\n%s\n" % data.replace(head[:12], head)).one("R7")
        self.assertEqual(link["result"], FAILED, link)
        self.assertIn("verify failed", link["gap"])
        for later in ('```\n{"verdict": "failed", "change": {"head": "fffffffff"},}\n```\n',
                      "```\npytest %s failed\n```\n" % head, "```\nnot closed\n"):
            with self.subTest(later=later):
                self.assertEqual(work_map.verify_block(good + later, head), "verified")

    def assert_a_commented_block_is_no_proof(self, head):
        data = json.dumps({"verdict": "verified", "change": {"head": head}})
        block = "```json\n%s\n```\n" % data
        for body, word in (("<!--\n%s-->\n" % block, ""), ("<!-- example:\n%s" % block, ""),
                           ("<!-- a comment -->\n" + block, "verified"), ("<!--\n```\n-->\n" + block, "verified"),
                           ("Write `<!--` first.\n" + block, "verified"),
                           ("```\n<!--\n```\n" + block, "verified"),
                           (block + "<!--\n%s-->\n" % block.replace("verified", "failed"), "verified")):
            with self.subTest(body=body):
                self.assertEqual(work_map.verify_block(body, head), word)
        link = self.evidence(judged=False, body="<!--\n%s-->\n" % block).one("R7")
        self.assertEqual(link["result"], NOT_RUN, link)

    def assert_an_unclosed_block_is_no_proof(self, head):
        data = json.dumps({"verdict": "verified", "change": {"head": head}})
        for body in ("```json\n%s\n```not-a-closing-fence\n" % data, "````json\n%s\n```\n" % data,
                     "```json\n%s\n~~~\n" % data, "```json\n%s\n" % data):
            with self.subTest(body=body):
                self.assertEqual(work_map.verify_block(body, head), "")
        for body in ("````json\n%s\n`````  \n" % data, "~~~\r\n%s\r\n~~~\r\n" % data):
            self.assertEqual(work_map.verify_block(body, head), "verified")

    def test_failed_source_wins(self):
        head = sha("%s#7" % APP)
        bad = '```json\n{"verdict": "failed", "change": {"head": "%s"}}\n```' % head
        good = bad.replace('"failed"', '"verified"')
        for kwargs, source in ((dict(body=bad), "verify"), (dict(body=good, checks=("failure",)), "CI"),
                               (dict(body=good, judged=False,
                                     change=lambda w, p: w.judge(p, verdict="hold")), "change-judge")):
            with self.subTest(source=source):
                link = self.evidence(**kwargs).one("R7")
                self.assertEqual(link["result"], FAILED)
                self.assertIn("%s failed" % source, link["gap"])

    def test_reasons_named(self):
        result = run_fixture(self.dir)
        ids = [p["id"] for p in result.document["problems"]]
        wanted = {("W-3", "R3"): "owner approval", ("W-6", "R7"): "merged without evidence",
                  ("W-8", "R2"): "broken link", ("W-11", "R5"): "does not carry the plan file",
                  ("W-12", "R5"): "is `approved`, not `implemented`"}
        for (pid, rule), reason in wanted.items():
            with self.subTest(problem=pid):
                self.assertIn(reason, result.one(rule, ids.index(pid))["gap"])
        self.assert_a_broken_source_is_nowhere_passed()

    def assert_a_broken_source_is_nowhere_passed(self):
        def repair(world, pull):
            world.judge(pull)
            world.judge(pull, name="change-judge-2.json", text="[]")

        def unread(world, pull):
            world.judge(pull)
            world.put(world.files_path(APP, 7, 1), world.responses[world.files_path(APP, 7)]["body"] + [None])

        def lost_checks(world, pull):
            world.judge(pull)
            head = pull["head"]["sha"]
            run = {"id": 1, "name": "a", "status": "completed", "conclusion": "success", "head_sha": head}
            world.put(world.checks_path(APP, head), {"total_count": 2, "check_runs": [run]})

        for change, source in ((repair, "change-judge"), (unread, "change-judge"), (lost_checks, "CI")):
            with self.subTest(source=source, change=change.__name__):
                result = self.evidence(judged=False, change=change)
                link = result.one("R7")
                self.assertEqual(link["result"], NOT_RUN, link)
                self.assertNotIn(source + ": ", link["evidence"])
                card = next(g for g in lanes(result.page)["W-1"].findall(SVG + "g") if "Evidence" in words(g))
                texts = words(card)
                line = next(i for i, t in enumerate(texts) if t.startswith(source + " #7:"))
                self.assertEqual(texts[line - 1], "\u25cb", texts)

    def assert_stale_card_named_once(self):
        def change(world, pull):
            for number in (1, 2, 3):
                for card in ("T-1", "T-2"):
                    world.judge(pull, card, name="change-judge-%d.json" % number, changed=["src/retry.py"],
                                commit=sha("%s %d" % (card, number)))
            world.judge(pull, "T-3")
        link = self.evidence(judged=False, change=change).one("R7")
        self.assertEqual(link["result"], NOT_RUN)
        self.assertEqual((link["gap"].count("T-1:"), link["gap"].count("T-2:")), (1, 1), link["gap"])

    def assert_stale_verdict_hides_no_missing_card(self):
        def change(world, pull):
            world.judge(pull, "T-1", name="change-judge-0.json", changed=["src/retry.py"], commit=sha("old"))
            world.judge(pull, "T-1")
            world.judge(pull, "T-2", name="plan-judge-1.json")
        gap = self.evidence(judged=False, change=change).one("R7")["gap"]
        self.assertIn("no current pass for T-2", gap)
        self.assertNotIn("T-1", gap)


# ---------------------------------------------------------------------------------------------------------
# AC4


class TestVerdict(Case):
    def test_status_order(self):
        order = [("broken", [FAILED, "unread", WAITING, NOT_RUN]), ("not proven", ["unread", WAITING, NOT_RUN]),
                 ("waiting (person)", [WAITING, NOT_RUN]), ("in progress", [NOT_RUN]), ("solved", [])]
        for status, extra in order:
            with self.subTest(status=status):
                links = [work_map.Link("R%d" % n, [], [], NOT_RUN if x == "unread" else x, unread=x == "unread")
                         for n, x in enumerate(extra, 2)]
                links.append(work_map.Link("R8", [], [], PASSED))
                report = work_map.Report(None, links)
                self.assertEqual(work_map.problem_status(report), status)
        merged = work_map.Pull(work_map.PrRef(APP, 1), "", "", "merged", "x", "a" * 40)
        for rule, expected in (("R5", "not proven"), ("R7", "not proven"), ("R4", "waiting (person)")):
            links = [work_map.Link(rule, [], [], NOT_RUN, pull=merged), work_map.Link("R6", [], [], WAITING)]
            self.assertEqual(work_map.problem_status(work_map.Report(None, links)), expected)

    def test_exit_codes(self):
        world, _ = self.one_good()
        for text, verdict, code in (
                (problem(confirmed="owner, 2026-12-20"), "validated", 0),
                (problem(), "validation incomplete", 2),
                (problem(confirmed="owner, today") + problem("W-2", plans="", no_plan="none"), "failed", 1)):
            with self.subTest(verdict=verdict):
                result = self.check(world, text)
                self.assertEqual((result.document["verdict"], result.code), (verdict, code))

    def test_malformed_maps_exit_3_with_line(self):
        head = "# Work map\n\n## W-1 Title\n"
        good = 'Problem: "x" (owner)\n'
        ref = "Plans: %s:%s\n" % (APP, PLAN)
        cases = [("", 1), ("# Work map\n\nnothing here\n", 3), ("# Work map\n\n", 1),
                 (head + good + "Plans: %s:../secret\n" % APP, 5), (head + good + "PRs: %s#0\n" % APP, 5),
                 (head + good + "PRs: %s#1,\n" % APP, 5), (head + good + "## W-1 Again\n", 5), (head + good + "## W-1 Again\n" + good, 5),
                 (head + good + good, 5), (head + good + "Owner: me\n", 5), (head + good + "free text\n", 5),
                 (head + ref, 3), (head + ref + "\n## W-2 Next\n" + good, 3),
                 (head + good + ref + "No plan: y\n", 6), (head + good + "No plan: y\n" + ref, 6),
                 (head + good + "Done when:\n", 5), (head + "Problem:   \n", 4), ("## W-1\n" + good, 1),
                 (good + head, 1)]
        for text, line in cases:
            with self.subTest(text=text):
                result = self.check(World(), text)
                self.assertEqual(result.code, 3)
                self.assertEqual(result.stdout, "")
                self.assertIn("work map line %d:" % line, result.stderr)
        path = os.path.join(self.dir, "latin.md")
        with open(path, "wb") as handle:
            handle.write(b'## W-1 T\nProblem: "caf\xe9"\n')
        code, out, err = invoke(["check", path, "--out", self.dir])
        self.assertEqual((code, out), (3, ""))
        self.assertIn("line 2:", err)
        self.assert_line_numbers_and_one_title(path)

    def assert_line_numbers_and_one_title(self, path):
        for data, line in ((b'## W-1 T\rProblem: "caf\xe9"\r', 2), (b'## W-1 T\r\n\r\nProblem: "\xe9"', 3),
                           (b'\xef\xbb\xbf# M\r## W-1 T\n\xff', 3), (b'# Map\n\n# Again\n## W-1 T\nProblem: x\n', 3)):
            with self.subTest(data=data):
                with open(path, "wb") as handle:
                    handle.write(data)
                code, out, err = invoke(["check", path, "--out", self.dir])
                self.assertEqual((code, out), (3, ""))
                self.assertIn("work map line %d:" % line, err)

    def test_other_errors_exit_3(self):
        world, _ = self.one_good()
        work, saved = self.write("work-map.md", problem()), self.saved(world)
        out = os.path.join(self.dir, "out")
        blocker = self.write("a-file", "x")
        cases = [[], ["check"], ["other", work], ["check", work, "--nope"],
                 ["check", os.path.join(self.dir, "absent.md")],
                 ["check", work, "--offline", os.path.join(self.dir, "absent.json")],
                 ["check", work, "--offline", self.write("bad.json", "{")],
                 ["check", work, "--offline", self.write("nan.json", '{"x": NaN}')],
                 ["check", work, "--offline", self.write("list.json", "[]")],
                 ["check", work, "--offline", saved, "--out", blocker],
                 ["check", work, "--offline", saved, "--out", out, "--save", self.dir],
                 ["check", work, "--offline", saved, "--out", out, "--save",
                  os.path.join(self.dir, "no", "such.json")],
                 ["check", work, "--offline", saved, "--out", out, "--save", work]]
        for argv in cases:
            with self.subTest(argv=argv):
                code, stdout, stderr = invoke(argv)
                self.assertEqual((code, stdout), (3, ""))
                self.assertIn("work_map: ", stderr)
        self.assert_an_empty_option_is_refused(work, saved)

    def assert_an_empty_option_is_refused(self, work, saved):
        folder = os.path.join(self.dir, "empty-option")
        os.makedirs(folder)
        out = os.path.join(folder, "out")
        asked = mock.Mock(side_effect=AssertionError("refused before any GitHub call"))
        before = os.getcwd()
        os.chdir(folder)
        try:
            for extra in (["--offline", "", "--out", out], ["--offline", saved, "--out", out, "--save", ""],
                          ["--offline", saved, "--out", ""], ["--save=", "--out", out], ["--offline="]):
                made = mock.Mock(side_effect=AssertionError("refused before anything is made"))
                with self.subTest(extra=extra), mock.patch.object(work_map.GitHub, "get", asked), \
                        mock.patch.object(work_map, "output_folder", made):
                    code, stdout, stderr = invoke(["check", work] + extra)
                    self.assertEqual((code, stdout), (3, ""))
                    self.assertRegex(stderr, "work_map: --(offline|save|out) is empty")
        finally:
            os.chdir(before)
        self.assertEqual(os.listdir(folder), [])

    def test_map_file_unchanged(self):
        world, _ = self.one_good()
        path = os.path.join(self.dir, "work-map.html")          # the worst case: the map has the page's name
        data = b"\xef\xbb\xbf" + problem().replace("\n", "\r\n").encode("utf-8")
        with open(path, "wb") as handle:
            handle.write(data)
        code, _, err = invoke(["check", path, "--offline", self.saved(world), "--out", self.dir])
        self.assertEqual(code, 3, err)
        code, _, err = invoke(["check", path, "--offline", self.saved(world), "--out",
                               os.path.join(self.dir, "out")])
        self.assertEqual(code, 2, err)
        with open(path, "rb") as handle:
            self.assertEqual(handle.read(), data)


# ---------------------------------------------------------------------------------------------------------
# AC5


def reference():
    with open(os.path.join(SKILL, "references", "work-map-format.md"), encoding="utf-8") as handle:
        return handle.read()


class TestFormat(Case):
    def test_reference_example_parses(self):
        example = re.search(r"```markdown\n(.*?)```", reference(), re.S).group(1)
        first, second = work_map.parse_map(example)
        self.assertEqual((first.id, first.title), ("W-1", "Judges grade badly"))
        self.assertEqual(first.quote, '"The plan-judge misses errors and gives a different answer each round." '
                                      "(owner, 2026-12-19)")
        self.assertEqual(first.done_when, "the judge lists all findings in one pass; after 2 holds the owner decides")
        self.assertEqual([str(p) for p in first.plans], [
            "northwind-tools/checkout:doc/plan-52-one-run-check.md",
            "northwind-tools/checkout:doc/plan-53-consistent-judge.md@feat/consistent-judge"])
        self.assertEqual((first.confirmed, first.prs, first.no_plan), ("owner, 2026-12-20", [], ""))
        self.assertEqual((second.id, second.no_plan, second.plans), ("W-2", "small change, AGENTS.md only", []))
        self.assertEqual([str(p) for p in second.prs], ["northwind-tools/billing#1"])

    def test_reference_lists_every_key(self):
        self.assertIn("first character is a letter or a digit", " ".join(reference().split()))
        for pid in ("-1", ".1", "_1"):
            with self.assertRaisesRegex(work_map.UsageError, "line 1"):
                work_map.parse_map("## %s T\nProblem: x\n" % pid)
        listed = re.findall(r"^\| `([^`:]+):` \|", reference(), re.M)
        self.assertEqual(sorted(listed), sorted(work_map.KEYS))
        for key in listed:
            work_map.parse_map("## W-1 T\n%s%s\n" % (
                "" if key == "Problem" else "Problem: x\n",
                "%s: %s" % (key, {"Plans": APP + ":a.md", "PRs": APP + "#1"}.get(key, "value"))))

    def test_plan_ref_branch(self):
        world = World()
        world.file(APP, PLAN, "main", plan_text("draft", branch=""))
        world.file(APP, PLAN, "feat/next", plan_text("approved", branch=""))
        for ref, status, used in ((PLAN, "draft", "main"), (PLAN + "@feat/next", "approved", "feat/next")):
            with self.subTest(ref=ref):
                result = self.check(world, problem(plans=ref))
                self.assertEqual(result.one("R3")["to"], "Status: " + status)
                self.assertEqual(result.one("R2")["evidence"], "found at " + used)

    def test_unsafe_refs(self):
        plans = [APP + ":" + p for p in (
            "doc/../x.md", "-x.md", "doc/a b.md", "doc/a&b.md", "doc/a?b.md", "doc/a#b.md", "doc/a%2e.md",
            "/etc/x.md", "doc//x.md", "doc/./x.md", "x.md@", "x.md@..", "x.md@-b", "x.md@a b", "x.md@a&b",
            "x.md@a?b", "x.md@a#b", "x.md@https://evil.example/x")]
        plans += ["https://github.com/%s:x.md" % APP, "-o/r:x.md", "o/..:x.md", "o/-r:x.md", "o r/x:x.md", "o:x.md",
                  "o/r/s:x.md"]
        prs = ["https://github.com/%s#1" % APP, "-o/r#1", "o/r#-1", "o/r#1?x", "o/r#", "o/r"]
        for key, refs in (("Plans", plans), ("PRs", prs)):
            for ref in refs:
                with self.subTest(ref=ref):
                    with self.assertRaisesRegex(work_map.UsageError, "line 3"):
                        work_map.parse_map("## W-1 T\nProblem: x\n%s: %s\n" % (key, ref))


# ---------------------------------------------------------------------------------------------------------
# AC6


class FakeGh:
    """Stands in for the `gh` process: serves a World's answers and records how it was started."""

    def __init__(self, world, hang=None):
        self.world, self.calls, self.killed, self.hang = world, [], 0, hang
        self.timeouts = []

    def __call__(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        fake = self
        path = argv[-1]

        class Process:
            returncode = 0

            def communicate(self, timeout=None):
                fake.timeouts.append(timeout)
                if fake.hang and fake.hang in path:
                    raise subprocess.TimeoutExpired(argv, timeout)
                record = fake.world.responses.get(path, {"status": 404})
                if "error" in record:
                    self.returncode = 4 if "signed in" in record["error"] else 1
                    return b"", b"To get started with GitHub CLI, please run:  gh auth login"
                if record["status"] != 200:
                    self.returncode = 1
                    return b'{"message":"no"}', b"gh: no (HTTP %d)" % record["status"]
                return json.dumps(record["body"]).encode("utf-8"), b""

            def kill(self):
                fake.killed += 1

            def wait(self):
                return -9

        return Process()


@contextlib.contextmanager
def fake_gh(fake, path=None):
    path = path or os.path.join(os.path.abspath(os.sep), "usr", "bin", "gh")
    with mock.patch.object(work_map.shutil, "which", lambda name: path), \
            mock.patch.object(work_map.subprocess, "Popen", fake):
        yield


SHAPES = [r"repos/([^/]+/[^/?]+)", r"repos/([^/]+/[^/]+)/contents/[^?&#]+\?ref=[^&#?]+",
          r"repos/([^/]+/[^/]+)/pulls\?state=all&head=[^&#?]+:[^&#?]+&per_page=100&page=\d+",
          r"repos/([^/]+/[^/]+)/pulls/\d+", r"repos/([^/]+/[^/]+)/pulls/\d+/files\?per_page=100&page=\d+",
          r"repos/([^/]+/[^/]+)/commits/[0-9a-f]{40}/check-runs\?per_page=100&page=\d+",
          r"repos/([^/]+/[^/]+)/compare/[0-9a-f]{7,40}\.\.\.[0-9a-f]{40}"]


class TestGitHub(Case):
    def live(self, world, text, *extra, **kwargs):
        fake = FakeGh(world, **kwargs)
        work = self.write("work-map.md", text)
        with fake_gh(fake):
            result = Result(*invoke(["check", work, "--out", os.path.join(self.dir, "out")] + list(extra)))
        return result, fake

    @staticmethod
    def good_listed(world):
        """A second good PR of the same plan, named in `PRs:` and not on the branch."""
        other = world.good(8, listed=True)
        world.file(APP, PLAN, other["head"]["sha"], plan_text())

    def full(self):
        world, pull = self.one_good()
        self.good_listed(world)
        return world, pull, problem(prs="#8", confirmed="owner, today")

    def test_only_the_seven_get_shapes(self):
        world, _, text = self.full()
        result, fake = self.live(world, text)
        self.assertEqual(result.code, 0, result.document)
        used = set()
        for argv, kwargs in fake.calls:
            self.assertEqual(argv[1:4], ["api", "--method", "GET"])
            self.assertEqual(len(argv), 5)
            self.assertFalse(kwargs.get("shell"))
            self.assertEqual(kwargs["env"]["GH_HOST"], "github.com")
            matches = [(n, m) for n, m in ((n, re.fullmatch(s, argv[4])) for n, s in enumerate(SHAPES)) if m]
            self.assertEqual(len(matches), 1, argv[4])
            used.add(matches[0][0])
            self.assertEqual(matches[0][1].group(1), APP)
        self.assertEqual(used, set(range(7)))
        self.assertEqual(set(fake.timeouts), {60})

    def test_branch_search_all_states(self):
        world, _, text = self.full()
        _, fake = self.live(world, text)
        searches = [argv[4] for argv, _ in fake.calls if "/pulls?" in argv[4]]
        self.assertEqual(searches, ["repos/%s/pulls?state=all&head=northwind-tools:feat/retry&per_page=100&page=1"
                                    % APP])
        self.assert_search_answer_names_the_branch()

    def assert_search_answer_names_the_branch(self):
        for ref in ("feat/unrelated", "Feat/retry", None, 7):
            with self.subTest(head_ref=ref):
                world, pull = self.one_good()
                world.put(world.search_path(APP, BRANCH), [dict(pull, head={"sha": pull["head"]["sha"], "ref": ref})])
                result = self.check(world, problem(confirmed="owner, today"))
                self.assertEqual(result.one("R4")["result"], NOT_RUN, result.one("R4"))
                self.assertEqual(result.status(), "not proven")

    def test_untrusted_values_not_requested(self):
        for status, expected in (("implemented", NOT_RUN), ("approved", NOT_RUN)):
            with self.subTest(status=status):
                world = World()
                world.file(APP, PLAN, "main", plan_text(status, branch="feat/x&state=open"))
                result, fake = self.live(world, problem())
                self.assertEqual(result.one("R4")["result"], expected)
                self.assertIn("feat/x&state=open", result.one("R4")["gap"])
                self.assertFalse([a for a, _ in fake.calls if "/pulls" in a[4]])
        head = sha("%s#7" % APP)
        verified = '```json\n{"verdict": "verified", "change": {"head": "%s"}}\n```' % head
        for body, expected in (("", NOT_RUN), (verified, PASSED)):
            with self.subTest(commit="bad", body=bool(body)):
                world = World()
                pull = world.good(judged=False, body=body)
                world.judge(pull, commit="main&x=1")
                world.planned(pulls=[pull])
                result, fake = self.live(world, problem())
                self.assertEqual(result.one("R7")["result"], expected)
                self.assertFalse([a for a, _ in fake.calls if "/compare/" in a[4]])
                if not body:
                    self.assertIn("is not a commit id", result.one("R7")["gap"])
        bad_paths = [(dict(card="T 2"), "fails the pattern"), (dict(name="change-judge-a&b.json"), "fails the"),
                     (dict(text="[1, 2]"), "not a JSON object"), (dict(text="{"), "not a JSON object")]
        for kwargs, reason in bad_paths:
            with self.subTest(**kwargs):
                world = World()
                pull = world.good(body=verified)
                world.judge(pull, **kwargs)
                world.planned(pulls=[pull])
                result, fake = self.live(world, problem())
                self.assertEqual(result.one("R7")["result"], NOT_RUN, result.one("R7"))
                self.assertIn(reason, result.one("R7")["gap"])
                self.assertEqual(result.status(), "not proven")
                self.assertFalse([a for a, _ in fake.calls if "T%202" in a[4] or "&b" in a[4] or "T 2" in a[4]])
        self.assert_next_step_names_who_can_act()
        self.assert_unsafe_paths_come_first()
        self.assert_unusable_commit_is_named_beside_verify()
        self.assert_a_verdict_of_no_card_of_the_pr_is_read_too()

    def assert_a_verdict_of_no_card_of_the_pr_is_read_too(self):
        head = sha("%s#7" % APP)
        verified = '```json\n{"verdict": "verified", "change": {"head": "%s"}}\n```' % head
        path = ".livingprocess/verdicts/orphan/change-judge-1.json"
        other = json.dumps({"card": "orphan", "commit": head, "verdict": "hold", "judge": {"role": "change-judge"}})
        for text, expected, reason in (("[]", NOT_RUN, "%s is not a JSON object" % path),
                                       ("{", NOT_RUN, "%s is not a JSON object" % path),
                                       (None, NOT_RUN, "%s is not readable" % path),
                                       (other, PASSED, "warning: the verdict %s does not count" % path),
                                       ("{}", PASSED, "warning: the verdict %s does not count" % path)):
            for judged in (False, True):
                with self.subTest(text=text, judged=judged):
                    world = World()
                    pull = world.good(judged=judged, body=verified)
                    world.responses[world.files_path(APP, 7)]["body"].append({"filename": path, "status": "added"})
                    if text is None:
                        world.put(world.file_path(APP, path, head), status=403)
                    else:
                        world.file(APP, path, head, text)
                    world.planned(pulls=[pull])
                    link = self.check(world, problem()).one("R7")
                    self.assertEqual(link["result"], expected, link)
                    self.assertIn(reason, link["gap"])
                    self.assertNotIn("hold on", link["gap"])
        world = World()                                   # one removed by the PR, or of a superseded card
        pull = world.good(body=verified)
        world.judge(pull, "T-2", supersedes="orphan")
        world.responses[world.files_path(APP, 7)]["body"].append({"filename": path, "status": "added"})
        world.file(APP, path, head, "[]")
        world.planned(pulls=[pull])
        link = self.check(world, problem()).one("R7")
        self.assertEqual((link["result"], link["gap"]), (PASSED, ""), link)

    def assert_unsafe_paths_come_first(self):
        head = sha("%s#7" % APP)
        verified = '```json\n{"verdict": "verified", "change": {"head": "%s"}}\n```' % head
        for path, extra in ((".livingprocess/verdicts/orphan/change-judge-bad&x.json", {}),
                            (".livingprocess/verdicts/T-1/change-judge-bad&x.json", {"supersedes": "T-1"}),
                            (".livingprocess/cards/a b.md", {})):
            with self.subTest(path=path):
                world = World()
                pull = world.good(body=verified)
                if extra:
                    world.judge(pull, "T-2", **extra)
                world.responses[world.files_path(APP, 7)]["body"].append({"filename": path, "status": "added"})
                world.planned(pulls=[pull])
                link = self.check(world, problem()).one("R7")
                self.assertEqual(link["result"], NOT_RUN, link)
                self.assertIn(path, link["gap"])
                self.assertIn("fails the pattern", link["gap"])

    def assert_unusable_commit_is_named_beside_verify(self):
        head = sha("%s#7" % APP)
        world = World()
        pull = world.good(judged=False, body='```json\n{"verdict": "verified", "change": {"head": "%s"}}\n```' % head)
        world.judge(pull, commit="x&y")
        world.planned(pulls=[pull])
        result = self.check(world, problem())
        link = result.one("R7")
        self.assertEqual(link["result"], PASSED, link)
        self.assertIn("is not a commit id", link["gap"])
        self.assertIn("isnotacommitid", joined(lanes(result.page)["W-1"]))

    def assert_next_step_names_who_can_act(self):
        card = ".livingprocess/cards/T-1.md"
        verdict = ".livingprocess/verdicts/T-1/change-judge-1.json"
        for kwargs, path in ((dict(card="T 2"), ".livingprocess/cards/T 2.md"),
                             (dict(name="change-judge-a&b.json"),
                              ".livingprocess/verdicts/T-1/change-judge-a&b.json"),
                             (dict(text="[1, 2]"), verdict), (dict(text="{"), verdict)):
            with self.subTest(**kwargs):
                world = World()
                pull = world.good()
                world.judge(pull, **kwargs)
                world.planned(pulls=[pull])
                step = self.check(world, problem()).document["problems"][0]["next_step"]
                self.assertTrue(step.startswith("Agent: repair "), step)
                self.assertIn(path, step)
                self.assertNotIn("Owner", step)
        for broken in (card, verdict):
            with self.subTest(not_utf8=broken):
                world, pull = self.one_good()
                record = world.responses[world.file_path(APP, broken, pull["head"]["sha"])]
                record["body"]["content"] = base64.b64encode(b"\xff\xfe").decode("ascii")
                step = self.check(world, problem()).document["problems"][0]["next_step"]
                self.assertTrue(step.startswith("Agent: repair "), step)
                self.assertIn(broken, step)
        # A real read failure stays the owner's, also beside a file that needs repair.
        world = World()
        pull = world.good()
        world.judge(pull, text="[1]")
        world.planned(pulls=[pull])
        world.put(world.checks_path(APP, pull["head"]["sha"]), status=403)
        step = self.check(world, problem()).document["problems"][0]["next_step"]
        self.assertTrue(step.startswith("Owner: make GitHub readable"), step)

    def test_all_pages_read(self):
        world, pull = self.one_good()
        head = pull["head"]["sha"]
        many = [{"filename": "src/f%d.py" % n, "status": "modified"} for n in range(100)]
        rest = world.responses[world.files_path(APP, 7)]["body"]
        world.put(world.files_path(APP, 7), many)
        world.put(world.files_path(APP, 7, 2), rest)
        ok = {"id": 1, "name": "a", "status": "completed", "conclusion": "success", "head_sha": head}
        runs = [dict(ok, id=n) for n in range(100)]
        world.put(world.checks_path(APP, head), {"total_count": 101, "check_runs": runs})
        world.put(world.checks_path(APP, head, 2),
                  {"total_count": 101, "check_runs": [dict(ok, id=100, conclusion="failure")]})
        others = [dict(pull, number=n, state="closed", merged_at=None) for n in range(100, 199)]
        for other in others:
            world.put(world.files_path(APP, other["number"]), [])
        world.put(world.search_path(APP, BRANCH), [pull] + others)
        world.put(world.search_path(APP, BRANCH, 2), [])
        result, fake = self.live(world, problem())
        self.assertEqual(result.one("R5")["result"], PASSED)
        self.assertEqual(result.one("R7")["result"], FAILED)
        asked = [a[4] for a, _ in fake.calls]
        for path in (world.files_path(APP, 7, 2), world.checks_path(APP, head, 2), world.search_path(APP, BRANCH, 2)):
            self.assertIn(path, asked)
        world.put(world.checks_path(APP, head), {"total_count": 5, "check_runs": [ok]})
        result, _ = self.live(world, problem())
        self.assertEqual(result.one("R7")["result"], NOT_RUN)
        self.assertIn("shorter than GitHub says", result.one("R7")["gap"])
        self.assert_counts_and_long_lists()

    def assert_counts_and_long_lists(self):
        world, pull = self.one_good()
        head = pull["head"]["sha"]
        ok = {"id": 1, "name": "a", "status": "completed", "conclusion": "success", "head_sha": head}
        for total in (-1, 0, 2, 1.0, "1", None, True):
            with self.subTest(total=total):
                world.put(world.checks_path(APP, head), {"total_count": total, "check_runs": [ok]})
                self.assertEqual(self.check(world, problem()).one("R7")["result"], NOT_RUN)
        runs = [dict(ok, id=n) for n in range(100)]
        world.put(world.checks_path(APP, head), {"total_count": 101, "check_runs": runs})
        world.put(world.checks_path(APP, head, 2), {"total_count": 100, "check_runs": [dict(ok, id=100)]})
        self.assertEqual(self.check(world, problem()).one("R7")["result"], NOT_RUN)
        for number in range(1, 103):                        # more than 100 pages are read to the last one
            items = [dict(ok, id=1000 * number + n) for n in range(100 if number < 102 else 1)]
            if number == 102:
                items[0]["conclusion"] = "failure"
            world.put(world.checks_path(APP, head, number), {"total_count": 10101, "check_runs": items})
        self.assertEqual(self.check(world, problem()).one("R7")["result"], FAILED)
        page = world.responses[world.checks_path(APP, head)]["body"]
        world.put(world.checks_path(APP, head, 2), page)
        link = self.check(world, problem()).one("R7")
        self.assertEqual(link["result"], NOT_RUN, link)
        self.assertIn("repeats", link["gap"])
        self.assert_an_item_read_twice_is_an_unread_list()

    def assert_an_item_read_twice_is_an_unread_list(self):
        """A list that changes while its pages are read shifts an item onto the next one."""
        world, pull = self.one_good()
        head = pull["head"]["sha"]
        runs = [{"id": n, "name": "a", "status": "completed", "conclusion": "success", "head_sha": head}
                for n in range(100)]
        world.put(world.checks_path(APP, head), {"total_count": 101, "check_runs": runs})
        world.put(world.checks_path(APP, head, 2), {"total_count": 101, "check_runs": [runs[-1]]})
        link = self.check(world, problem()).one("R7")
        self.assertEqual(link["result"], NOT_RUN, link)
        self.assertIn("changed while it was read", link["gap"])
        self.assertNotIn("CI: ", link["evidence"])
        world.put(world.checks_path(APP, head, 2),                  # a failure after the repeat still counts
                  {"total_count": 101, "check_runs": [dict(runs[0], id=5, conclusion="failure")]})
        self.assertEqual(self.check(world, problem()).one("R7")["result"], FAILED)

        world, pull = self.one_good()
        listed = world.responses[world.files_path(APP, 7)]["body"]
        many = listed + [{"filename": "src/f%d.py" % n, "status": "modified"} for n in range(100 - len(listed))]
        for name, pages in (("on the next page", (many, [many[-1]])), ("on one page", (listed + [listed[0]],))):
            with self.subTest(name):
                for number, body in enumerate(pages, 1):
                    world.put(world.files_path(APP, 7, number), body)
                result = self.check(world, problem())
                for rule in ("R5", "R7"):
                    self.assertEqual(result.one(rule)["result"], NOT_RUN, result.one(rule))
                    self.assertIn("changed while it was read", result.one(rule)["gap"])

        world, pull = self.one_good()
        others = [dict(pull, number=n, state="closed", merged_at=None) for n in range(100, 199)]
        for other in others:
            world.put(world.files_path(APP, other["number"]), [])
        world.put(world.search_path(APP, BRANCH), [pull] + others)
        world.put(world.search_path(APP, BRANCH, 2), [others[-1]])
        link = self.check(world, problem()).one("R4")
        self.assertEqual(link["result"], NOT_RUN, link)
        self.assertIn("changed while it was read", link["gap"])

    def test_404_needs_readable_repository(self):
        world = World()
        world.no_file(APP, PLAN, "main")
        result, _ = self.live(world, problem())
        self.assertEqual((result.one("R2")["result"], result.status()), (FAILED, "broken"))
        world.put("repos/%s" % APP, status=404)
        for text in (problem(), problem(plans=PLAN + "@main")):
            result, _ = self.live(world, text)
            self.assertEqual((result.one("R2")["result"], result.status()), (NOT_RUN, "not proven"))
            self.assertIn("not readable", result.one("R2")["gap"])
        result, _ = self.live(world, problem(plans="", no_plan="x", prs="#3"))
        self.assertEqual(result.one("R4")["result"], NOT_RUN)
        world.repo(APP)
        result, _ = self.live(world, problem(plans="", no_plan="x", prs="#3"))
        self.assertEqual(result.one("R4")["result"], FAILED)
        # A verdict whose comparison is gone is not current; a card or verdict the PR removed is not counted.
        world, pull = self.one_good()
        commit = sha("judged T-1 %s" % pull["head"]["sha"])
        world.put(world.compare_path(APP, commit, pull["head"]["sha"]), status=404)
        result, _ = self.live(world, problem())
        self.assertEqual(result.one("R7")["result"], NOT_RUN)
        self.assertNotIn("not readable", result.one("R7")["gap"])
        world, pull = self.one_good()
        world.judge(pull, "T-2", verdict="hold")
        head = pull["head"]["sha"]
        for entry in world.responses[world.files_path(APP, 7)]["body"]:
            if "T-2" in entry["filename"]:
                entry["status"] = "removed"
        world.no_file(APP, ".livingprocess/cards/T-2.md", head)
        world.no_file(APP, ".livingprocess/verdicts/T-2/change-judge-1.json", head)
        result, _ = self.live(world, problem())
        self.assertEqual(result.one("R7")["result"], PASSED, result.one("R7"))
        for entry in world.responses[world.files_path(APP, 7)]["body"]:      # listed as there, but not found
            entry["status"] = "added"
        result, _ = self.live(world, problem())
        self.assertEqual(result.one("R7")["result"], NOT_RUN, result.one("R7"))
        self.assertIn("though the PR lists it", result.one("R7")["gap"])

    def unread(self, broken, state="merged", **kwargs):
        """A good PR beside a passed `verify`, with the requests holding `broken` answered 403."""
        head = sha("%s#7" % APP)
        world = World()
        pull = world.good(body='```json\n{"verdict": "verified", "change": {"head": "%s"}}\n```' % head, state=state)
        world.planned(pulls=[pull])
        self.good_listed(world)
        hits = [p for p in world.responses if broken in p]
        self.assertTrue(hits, broken)
        for path in hits:
            world.put(path, status=403)
        return self.live(world, problem(prs="#8", confirmed="owner, today"), **kwargs)[0]

    def test_unreadable_is_not_run(self):
        head = sha("%s#7" % APP)
        for broken, rule in (("/pulls?", "R4"), ("/pulls/8", "R4"), ("/pulls/7/files", "R5"),
                             ("/pulls/7/files", "R7"), ("contents/doc/plan-1-retry.md?ref=" + head, "R5"),
                             ("/commits/" + head, "R7"), ("/compare/", "R7"), ("/cards/", "R7"),
                             ("/verdicts/", "R7")):
            with self.subTest(broken=broken, rule=rule):
                result = self.unread(broken)
                link = result.links(rule)[-1 if broken == "/pulls/8" else 0]
                self.assertEqual(link["result"], NOT_RUN, link)
                self.assertIn("HTTP 403", link["gap"])
                self.assertEqual((result.status(), result.one("R8")["result"]), ("not proven", NOT_RUN))
        world, _ = self.one_good()
        work = self.write("work-map.md", problem(confirmed="owner, today"))
        out = os.path.join(self.dir, "out")
        with mock.patch.object(work_map.shutil, "which", lambda name: None):
            result = Result(*invoke(["check", work, "--out", out]))
        self.assertEqual(result.one("R2")["result"], NOT_RUN)
        self.assertIn("gh is not installed", result.one("R2")["gap"])
        self.assertEqual((result.status(), result.code), ("not proven", 2))
        for name in ("gh.cmd", "gh.BAT"):
            fake = FakeGh(world)
            with fake_gh(fake, os.path.abspath(name)):
                result = Result(*invoke(["check", work, "--out", out]))
            self.assertIn("which is not run", result.one("R2")["gap"])
            self.assertEqual((fake.calls, result.status()), ([], "not proven"))
        fake = FakeGh(world)
        with fake_gh(fake, "gh"):                 # found in the current folder, not on PATH
            result = Result(*invoke(["check", work, "--out", out]))
        self.assertEqual((fake.calls, result.status()), ([], "not proven"))
        signed_out = World()
        signed_out.put("repos/%s" % APP, error="gh is not signed in")
        result, _ = self.live(signed_out, problem())
        self.assertIn("gh is not signed in", result.one("R2")["gap"])
        self.assertNotIn("auth login", result.page)
        result, fake = self.live(world, problem(), hang="/commits/")
        self.assertEqual(result.one("R7")["result"], NOT_RUN)
        self.assertIn("longer than 60 s", result.one("R7")["gap"])
        self.assertEqual(fake.killed, 1)
        del world.responses[world.search_path(APP, BRANCH)]
        result = self.check(world, problem())
        self.assertEqual(result.one("R4")["result"], NOT_RUN)
        self.assertIn("not in the saved file", result.one("R4")["gap"])
        for body in ([], None, {"default_branch": None}, {"default_branch": "a b"}):
            odd = World()
            odd.put("repos/%s" % APP, body)
            self.assertEqual(self.check(odd, problem()).one("R2")["result"], NOT_RUN)
        self.assert_missing_merged_at_is_not_closed()
        self.assert_numbers_out_of_range_are_refused()
        self.assert_strict_pull_answers()
        self.assert_undecodable_gh_output_is_refused()
        self.assert_no_missing_field_still_validates()

    def assert_no_missing_field_still_validates(self):
        """Every field a rule reads, taken away one at a time from the answers of a validated map."""
        world, pull = self.one_good()
        head = pull["head"]["sha"]
        commit = sha("judged T-1 %s" % head)
        answers = [(world.search_path(APP, BRANCH), lambda b: [b[0], b[0]["head"]]),
                   (world.files_path(APP, 7), lambda b: [b[0]]),
                   (world.checks_path(APP, head), lambda b: [b, b["check_runs"][0]]),
                   (world.compare_path(APP, commit, head), lambda b: [b, b["files"][0]])]
        text = problem(confirmed="owner, today")
        self.assertEqual(self.check(world, text).document["verdict"], "validated")
        for path, objects in answers:
            kept = world.responses[path]
            for number, found in enumerate(objects(kept["body"])):
                for key in set(found) - {"name", "full_name"}:
                    with self.subTest(path=path, number=number, key=key):
                        world.responses[path] = json.loads(json.dumps(kept))
                        del objects(world.responses[path]["body"])[number][key]
                        self.assertNotEqual(self.check(world, text).document["verdict"], "validated")
            world.responses[path] = kept

    def assert_strict_pull_answers(self):
        world, pull = self.one_good()
        head = dict(pull["head"])
        cases = [dict(merged_at="junk"), dict(merged_at=""), dict(merged_at="2026-13-18T09:30:00Z"),
                 dict(merged_at="2026-12-18T09:30:00+00:00"), dict(merged_at="2026-12-18 09:30:00Z"),
                 dict(merged_at="2026-12-18T09:30:00Z", state="open"), dict(head=dict(head, sha=head["sha"][:7])),
                 dict(body=MISSING_KEY), dict(title=MISSING_KEY)]
        for change in cases:
            with self.subTest(change=change):
                odd = {k: v for k, v in dict(pull, **change).items() if v is not MISSING_KEY}
                world.put(world.search_path(APP, BRANCH), [odd])
                result = self.check(world, problem(confirmed="owner, today"))
                self.assertIn("malformed pull request answer", result.one("R4")["gap"])
                self.assertEqual((result.results("R6"), result.status()), ([NA], "not proven"))

    def assert_undecodable_gh_output_is_refused(self):
        record = work_map.gh_record(0, b'{"default_branch": "main", "x": "\xff"}', b"")
        self.assertNotIn("status", record)
        self.assertIn("UTF-8", record["error"])
        self.assertEqual(work_map.gh_record(1, b"\xff", b"gh: \xff (HTTP 404)"), {"status": 404})

    def test_malformed_answers_are_not_run(self):
        world, pull = self.one_good()
        head = pull["head"]["sha"]
        cases = [(world.search_path(APP, BRANCH), {"items": []}, "R4"),
                 (world.search_path(APP, BRANCH), [None], "R4"),
                 (world.search_path(APP, BRANCH), [dict(pull, head=None)], "R4"),
                 (world.search_path(APP, BRANCH), [dict(pull, head={"sha": "x&y"})], "R4"),
                 (world.files_path(APP, 7), {"filename": PLAN}, "R5"),
                 (world.files_path(APP, 7), [{"filename": None}], "R5"),
                 (world.checks_path(APP, head), [], "R7"),
                 (world.checks_path(APP, head), {"total_count": 1, "check_runs": [None]}, "R7"),
                 (world.file_path(APP, PLAN, "main"), [], "R2"),
                 (world.file_path(APP, PLAN, "main"), {"type": "file", "encoding": "none", "content": ""}, "R2")]
        for path, body, rule in cases:
            with self.subTest(path=path, body=body):
                kept = world.responses[path]
                world.put(path, body)
                result = self.check(world, problem(confirmed="owner, today"))
                world.responses[path] = kept
                self.assertEqual(result.links(rule)[0]["result"], NOT_RUN, result.links(rule))
                self.assertEqual(result.status(), "not proven")

    def assert_missing_merged_at_is_not_closed(self):
        world, pull = self.one_good()
        kept = dict(pull)
        del kept["merged_at"]
        kept["state"] = "closed"
        world.search(APP, BRANCH, kept)
        result = self.check(world, problem())
        self.assertEqual(result.one("R4")["result"], NOT_RUN)
        self.assertIn("malformed pull request answer", result.one("R4")["gap"])
        self.assertEqual((result.results("R6"), result.status()), ([NA], "not proven"))

    def assert_numbers_out_of_range_are_refused(self):
        for text in ("1e999", "[-1e999]", "NaN"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                work_map.strict_json(text)
        self.assertEqual(work_map.strict_json("[1.5, -2e3]"), [1.5, -2000.0])

    def test_non_ascii_letters_survive(self):
        world = World()
        pull = world.good(title="Caf\u00e9 retry")
        world.planned(text=plan_text(title="Caf\u00e9 plan"), pulls=[pull])
        result, _ = self.live(world, problem(title="Caf\u00e9 fails"))
        self.assertEqual(result.document["problems"][0]["title"], "Caf\u00e9 fails")
        drawn = joined(lanes(result.page)["W-1"])
        for word in ("Caf\u00e9retry", "Caf\u00e9plan", "Caf\u00e9fails"):
            self.assertIn(word, drawn)

    def test_interrupt_stops_gh_and_writes_nothing(self):
        world, _ = self.one_good()
        work, saved = self.write("work-map.md", problem()), os.path.join(self.dir, "save.json")
        out = os.path.join(self.dir, "out")
        fake = FakeGh(world)

        def interrupted(argv, **kwargs):
            process = fake(argv, **kwargs)
            process.communicate = mock.Mock(side_effect=KeyboardInterrupt)
            return process

        for started, killed in ((interrupted, 1), (mock.Mock(side_effect=KeyboardInterrupt), 1)):
            with fake_gh(started):
                code, stdout, stderr = invoke(["check", work, "--out", out, "--save", saved])
            self.assertEqual((code, stdout, fake.killed), (3, "", killed))
            self.assertIn("interrupted", stderr)
            self.assertEqual((os.listdir(out), os.path.exists(saved)), ([], False))

    def test_save_then_offline(self):
        world, _, text = self.full()
        del world.responses[world.search_path(APP, BRANCH)]          # a 404 answer is saved as well
        saved = os.path.join(self.dir, "saved-by-run.json")
        live, _ = self.live(world, text, "--save", saved)
        work = os.path.join(self.dir, "work-map.md")
        refuse = mock.Mock(side_effect=AssertionError("--offline must not start a process"))
        with mock.patch.object(work_map.subprocess, "Popen", refuse), \
                mock.patch.object(work_map.shutil, "which", refuse):
            replay = Result(*invoke(["check", work, "--offline", saved, "--out", os.path.join(self.dir, "two")]))
        self.assertEqual(replay.stdout.splitlines()[0], live.stdout.splitlines()[0])
        self.assertEqual(replay.code, live.code)
        with open(saved, encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data["generated_at"], live.document["generated_at"])
        self.assertIn({"status": 404}, data["responses"].values())

    def test_standard_library_only(self):
        with open(SCRIPT, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                names.add(node.module.split(".")[0])
        self.assertEqual(names - set(sys.stdlib_module_names), set())


# ---------------------------------------------------------------------------------------------------------
# AC7


def page_json(page):
    return json.loads(html.unescape(re.search(r'<pre id="verdict-json">(.*?)</pre>', page, re.S).group(1)))


def files_under(folder):
    return sorted(os.path.relpath(os.path.join(d, f), folder).replace(os.sep, "/")
                  for d, _, names in os.walk(folder) for f in names)


class TestOutput(Case):
    def setUp(self):
        super().setUp()
        world, _ = self.one_good()
        self.work, self.offline = self.write("work-map.md", problem()), self.saved(world)

    def run_in(self, folder, *extra):
        before = os.getcwd()
        os.chdir(folder)
        try:
            return Result(*invoke(["check", self.work, "--offline", self.offline] + list(extra)))
        finally:
            os.chdir(before)

    def test_one_file_written(self):
        folder = os.path.join(self.dir, "empty")
        os.makedirs(folder)
        out = os.path.join(folder, "out")
        result = self.run_in(folder, "--out", out)
        self.assertEqual(files_under(folder), ["out/work-map.html"])
        self.assertEqual(os.path.realpath(result.path), os.path.realpath(os.path.join(out, "work-map.html")))
        self.run_in(folder, "--out", out)
        self.assertEqual(files_under(folder), ["out/work-map.html"])
        self.assert_save_is_never_the_page(folder, out)

    def assert_save_is_never_the_page(self, folder, out):
        page = os.path.join(out, "work-map.html")
        with open(page, encoding="utf-8") as handle:
            before = handle.read()
        hard = os.path.join(folder, "hard.json")
        os.link(page, hard)
        for save in (page, os.path.join(out, "WORK-MAP.HTML"), os.path.join(out, "Work-Map.html"), hard):
            with self.subTest(save=save):
                result = self.run_in(folder, "--out", out, "--save", save)
                self.assertEqual((result.code, result.stdout), (3, ""))
                self.assertIn("--save cannot be the page", result.stderr)
                with open(page, encoding="utf-8") as handle:
                    self.assertEqual(handle.read(), before)
        os.remove(hard)
        self.assert_an_alias_seen_only_after_writing(folder, out, page)

    def assert_an_alias_seen_only_after_writing(self, folder, out, page):
        """A file system may join two names that look apart; the page is then not written over the answers."""
        other, write = os.path.join(out, "answers.json"), work_map.write_file

        def joining(path, text):
            write(path, text)
            if path == other:
                os.remove(page)
                os.link(other, page)

        with mock.patch.object(work_map, "write_file", joining):
            result = self.run_in(folder, "--out", out, "--save", other)
        self.assertEqual((result.code, result.stdout), (3, ""))
        with open(page, encoding="utf-8") as handle:
            self.assertIn("work-map.responses/1", handle.read())
        os.remove(other)

    def test_output_folders(self):
        root = os.path.join(self.dir, "repo")
        below = os.path.join(root, "src")
        os.makedirs(os.path.join(root, ".git"))
        os.makedirs(below)
        temporary = os.path.realpath(tempfile.gettempdir())
        result = self.run_in(below)                        # a Git root without the harness manifest
        folder = os.path.dirname(result.path)
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        self.assertEqual(os.path.realpath(os.path.dirname(folder)), temporary)
        self.assertFalse(os.path.exists(os.path.join(root, ".verify")))
        os.makedirs(os.path.join(root, ".github", "verification"))
        with open(os.path.join(root, ".github", "verification", "manifest.json"), "w", encoding="utf-8") as handle:
            handle.write("{}")
        result = self.run_in(below)
        relative = os.path.relpath(os.path.realpath(result.path), os.path.realpath(root)).replace(os.sep, "/")
        self.assertRegex(relative, r"^\.verify/validate-[0-9TZ]+-[0-9a-f]+/work-map\.html$")
        result = self.run_in(below, "--out", os.path.join(self.dir, "chosen"))
        self.assertEqual(os.path.realpath(os.path.dirname(result.path)),
                         os.path.realpath(os.path.join(self.dir, "chosen")))
        self.assert_junction_on_the_way_is_refused(root)

    def assert_junction_on_the_way_is_refused(self, root):
        """A Windows junction, stood in for by a plain folder that `isjunction` names, so it runs anywhere."""
        junction = os.path.join(root, "joined")
        os.makedirs(os.path.join(junction, "deep", "er"))
        plain = os.path.abspath(junction)
        with mock.patch.object(work_map.os.path, "isjunction", lambda path: os.path.abspath(path) == plain,
                               create=True):
            for extra in (["--out", os.path.join("..", "joined", "deep", "er")],
                          ["--out", os.path.join(junction, "new", "folder")],
                          ["--out", os.path.join(self.dir, "o2"), "--save", os.path.join(junction, "deep", "s.json")]):
                with self.subTest(extra=extra):
                    result = self.run_in(os.path.join(root, "src"), *extra)
                    self.assertEqual((result.code, result.stdout), (3, ""))
                    self.assertIn("symlink", result.stderr)
        self.assertEqual(files_under(junction), [])
        self.assertFalse(os.path.exists(os.path.join(junction, "new")))

    @unittest.skipUnless(hasattr(os, "symlink") and os.name != "nt", "symlinks need privileges on Windows")
    def test_symlink_refused(self):
        real = os.path.join(self.dir, "real")
        os.makedirs(real)
        victim = self.write("victim.txt", "keep")
        out = os.path.join(self.dir, "out")
        os.makedirs(out)
        os.symlink(victim, os.path.join(out, "work-map.html"))
        linked = os.path.join(self.dir, "linked")
        os.symlink(real, linked)
        save = os.path.join(self.dir, "save.json")
        os.symlink(victim, save)
        repo = os.path.join(self.dir, "repo")
        os.makedirs(os.path.join(repo, ".git"))
        os.makedirs(os.path.join(repo, ".github", "verification"))
        with open(os.path.join(repo, ".github", "verification", "manifest.json"), "w", encoding="utf-8") as handle:
            handle.write("{}")
        os.symlink(real, os.path.join(repo, ".verify"))
        fine = os.path.join(self.dir, "fine")
        cases = [(self.dir, ["--out", out]), (self.dir, ["--out", linked]), (repo, []),
                 (self.dir, ["--out", fine, "--save", save]),
                 (self.dir, ["--out", fine, "--save", os.path.join(linked, "s.json")])]
        for folder, extra in cases:
            with self.subTest(extra=extra):
                result = self.run_in(folder, *extra)
                self.assertEqual((result.code, result.stdout), (3, ""))
                self.assertIn("symlink", result.stderr)
        self.assertEqual(os.listdir(real), [])
        self.assertFalse(os.path.exists(fine))          # refused before anything was made or asked
        # A later refusal would hide a missing earlier one, so each is also called on its own.
        for refused in (lambda: work_map.output_folder(linked),
                        lambda: work_map.write_file(os.path.join(linked, "s.json"), "x"),
                        lambda: work_map.check_target(os.path.join(linked, "s.json"), [])):
            with self.assertRaisesRegex(work_map.UsageError, "symlink"):
                refused()
        self.assertEqual(os.listdir(real), [])
        with open(victim, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "keep")
        self.assert_links_further_up(repo, real)

    def assert_links_further_up(self, repo, real):
        """Inside the repository (or the current folder) no folder on the way may be a link; above it may."""
        os.makedirs(os.path.join(real, "deep"))
        inside = os.path.join(repo, "linked")
        os.symlink(real, inside)
        plain = os.path.join(self.dir, "plain")
        os.makedirs(os.path.join(plain, "sub"))
        os.symlink(real, os.path.join(plain, "sub", "linked"))
        asked = mock.Mock(side_effect=AssertionError("refused before any GitHub call"))
        for folder, link in ((repo, inside), (plain, os.path.join(plain, "sub", "linked"))):
            for extra in (["--out", os.path.join(link, "deep")], ["--out", os.path.join(link, "new", "er")],
                          ["--out", os.path.join(self.dir, "o3"), "--save", os.path.join(link, "deep", "s.json")]):
                with self.subTest(extra=extra), mock.patch.object(work_map.GitHub, "get", asked):
                    result = self.run_in(folder, *extra)
                    self.assertEqual((result.code, result.stdout), (3, ""))
                    self.assertIn("symlink", result.stderr)
        self.assertEqual(files_under(real), [])
        self.assertFalse(os.path.exists(os.path.join(real, "new")))
        above = os.path.join(self.dir, "above")                # like /tmp or /var on macOS
        os.symlink(real, above)
        result = self.run_in(repo, "--out", os.path.join(above, "deep", "out"))
        self.assertEqual(result.code, 2, result.stderr)

    def test_stdout_two_lines(self):
        done = subprocess.run([sys.executable, SCRIPT, "check", self.work, "--offline", self.offline,
                               "--out", self.dir], capture_output=True, encoding="utf-8")
        self.assertEqual(done.returncode, 2, done.stderr)
        lines = done.stdout.split("\n")
        self.assertEqual(len(lines), 3, lines)
        self.assertEqual(json.loads(lines[0])["verdict"], "validation incomplete")
        self.assertEqual(os.path.realpath(lines[1]), os.path.realpath(os.path.join(self.dir, "work-map.html")))
        self.assertEqual(lines[2], "")

    def test_page_json_equals_stdout(self):
        result = run_fixture(self.dir)
        self.assertEqual(page_json(result.page), result.document)
        self.assertEqual(set(result.document), {"verdict", "generated_at", "source", "problems"})
        self.assertEqual(result.document["generated_at"], NOW)
        for entry in result.document["problems"]:
            self.assertEqual(set(entry), {"id", "title", "status", "links", "next_step"})
            for link in entry["links"]:
                self.assertEqual(set(link), {"rule", "from", "to", "result", "evidence", "gap"})


# ---------------------------------------------------------------------------------------------------------
# AC8


SVG = "{http://www.w3.org/2000/svg}"
CHAR_WIDTH = 6.0          # px per character at 12.5 px: a sans-serif average, this test's own measure
COLOURS = {PASSED: "#1e8e3e", FAILED: "#d93025", NOT_RUN: "#5f6368", WAITING: "#e37400"}
STATUS_COLOUR = {"solved": "#1e8e3e", "broken": "#d93025", "waiting (person)": "#e37400",
                 "in progress": "#5f6368", "not proven": "#5f6368"}


def svg_of(page):
    return ET.fromstring(re.search(r"<svg .*?</svg>", page, re.S).group(0))


def lanes(page):
    return {g.get("data-problem"): g for g in svg_of(page).iter(SVG + "g") if g.get("class") == "lane"}


def words(element):
    return [t.text or "" for t in element.iter(SVG + "text")]


def joined(element):
    """The element's text with wrapping undone, so a value may be looked for whole."""
    return re.sub(r"\s+", "", "".join(words(element)))


def box(rect):
    x, y = float(rect.get("x")), float(rect.get("y"))
    return x, y, x + float(rect.get("width")), y + float(rect.get("height"))


class TestPage(Case):
    def setUp(self):
        super().setUp()
        self.result = run_fixture(self.dir)
        self.page = self.result.page
        self.problems = {p["id"]: p for p in self.result.document["problems"]}

    def lane(self, pid):
        return joined(lanes(self.page)[pid])

    def assertHolds(self, pid, *values):
        text = self.lane(pid)
        for value in values:
            self.assertIn(re.sub(r"\s+", "", value), text, "%s lacks %r" % (pid, value))

    def test_order_and_tables(self):
        marks = [self.page.index(m) for m in ("<svg ", "<h2>Summary</h2>", '<section id="problem-W-1">',
                                             '<pre id="verdict-json">')]
        self.assertEqual(marks, sorted(marks))
        summary = self.page[marks[1]:marks[2]]
        rows = re.findall(r"<tr><td>(.*?)</td><td>(.*?)</td><td[^>]*>(.*?)</td><td>(.*?)</td></tr>", summary)
        self.assertEqual([tuple(html.unescape(c) for c in r) for r in rows],
                         [(p["id"], p["title"], p["status"], p["next_step"]) for p in self.problems.values()])
        sections = re.findall(r'<section id="problem-([^"]+)">(.*?)</section>', self.page, re.S)
        self.assertEqual([s[0] for s in sections], list(self.problems))
        for pid, body in sections:
            tables = re.findall(r"<table[^>]*>.*?</table>", body, re.S)
            self.assertEqual(len(tables), len(self.problems[pid]["links"]), pid)
            self.assertEqual(len({re.search("<colgroup>.*?</colgroup>", t).group(0) for t in tables}), 1)
            for table in tables:
                self.assertEqual((table.count("<th>"), table.count("<tr><td")), (6, 1), pid)
            self.assertEqual(sum('class="next"' in t for t in tables), len(tables) - 1)
            rows = re.findall(r"<tr><td>(.*?)</tr>", body)
            self.assertEqual(len(rows), len(self.problems[pid]["links"]), pid)
            for row, link in zip(rows, self.problems[pid]["links"]):
                cells = [html.unescape(re.sub(r"<[^>]+>", "", c)) for c in re.split(r"</td><td[^>]*>", row)]
                cells[-1] = cells[-1].replace("</td>", "")
                self.assertEqual(cells, [link[k] for k in ("rule", "from", "to", "result", "evidence", "gap")])

    def test_picture_fields(self):
        with open(os.path.join(FIXTURE, "work-map.md"), encoding="utf-8") as handle:
            mapped = work_map.parse_map(handle.read())
        for item in mapped:
            entry = self.problems[item.id]
            repos = [x.repo for x in item.plans + item.prs]
            quote_start = " ".join(item.quote.split()[:5])
            self.assertHolds(item.id, item.id, item.title, quote_start, entry["status"].upper(), "Next:",
                             *repos)
            if item.done_when:
                self.assertHolds(item.id, "Done when: " + " ".join(item.done_when.split()[:4]))
        head = sha("northwind-tools/checkout#101")[:7]
        self.assertHolds("W-1", "Plan 1 \u2014 Retry a failed payment once", "Status: implemented",
                         "Branch: feat/payment-retry", "Criteria: 2 \u00b7 Decisions: 2", "Link problem\u2192plan: passed",
                         "PR #101 \u2014 merged 2026-12-18 09:30", "Carries plan-1-payment-retry.md: yes",
                         "Plan Status at head: implemented", "all inside the plan", "Link plan\u2192PR: passed",
                         "CI #101: 3/3 checks passed @" + head, "change-judge #101: pass on T-1",
                         "verify #101: not run", "No gap", "Next: Nobody, solved and confirmed.")
        self.assertHolds("W-2", "verify #102: verified", "change-judge #102: not run", "no `Confirmed:` line")
        self.assertHolds("W-4", "No PR found", "Searched head branch: feat/address-autocomplete",
                         "Link plan\u2192PR: not run")
        self.assertHolds("W-5", "No PR found", "no PR: the plan is implemented")
        self.assertHolds("W-6", "No plan (allowed)", "Reason: wording change only", "PR #6 \u2014 merged",
                         "Link problem\u2192PR: passed", "merged without evidence")
        self.assertHolds("W-11", "Carries plan-11-currency-format.md: no")
        self.assertHolds("W-12", "Plan Status at head: approved")
        self.assertHolds("W-13", "1 outside the plan:",
                         "src/payments/shared/formatting/currency_rounding_helpers_for_receipts.py", "warning:")
        self.assertHolds("W-14", "closed without merge", "no evidence needed")
        self.assertHolds("W-15", "PR #115 \u2014 open", "running (1 of 3 done)")
        self.assertHolds("W-24", "not readable", "Carries plan-24-export-totals.md: unknown")
        self.assert_every_problem_drawn()
        self.assert_plan_number_shown()
        self.assert_long_plan_name_keeps_its_answer()
        self.assert_one_reason_is_one_gap()
        self.assert_warnings_listed_last()
        self.assert_every_gap_is_drawn()
        self.assert_closed_pr_alone_shows_its_files()

    def assert_every_gap_is_drawn(self):
        """Also a reason on a passed or not applicable link, and the one of R8."""
        def card(page):
            return next(g for g in lanes(page)["W-1"].findall(SVG + "g") if "Gapsandnextstep" in joined(g))

        world = World()
        pull = world.good(listed=True)
        world.planned(text=plan_text(branch="feat/x&y"), branch="", pulls=[pull])
        result = self.check(world, problem(prs="#7", confirmed="owner, today"))
        link = result.one("R4")
        self.assertEqual((link["result"], result.status()), (PASSED, "solved"), link)
        self.assertNotIn("warning:", link["gap"])
        self.assertIn(re.sub(r"\s+", "", link["gap"]), joined(card(result.page)))
        self.assertNotIn("Nogap", joined(card(result.page)))

        world = World()
        world.planned(text=plan_text("draft"), pulls=[])
        result = self.check(world, problem())
        self.assertEqual(result.results("R4"), [NA])
        text = joined(card(result.page))
        waiting, later, note = (re.sub(r"\s+", "", result.one(rule)["gap"]) for rule in ("R3", "R8", "R4"))
        self.assertLess(text.index(waiting), text.index(later))           # real gaps first, then notes
        self.assertLess(text.index(later), text.index(note))
        self.assertNotIn("Nogap", text)

    def assert_closed_pr_alone_shows_its_files(self):
        seen = []
        for status, shown in ((200, "Files:2"), (403, "Files:notreadable")):
            with self.subTest(status=status):
                world = World()
                world.pull(7, ["src/retry.py", "docs/a.md"], state="closed", listed=True)
                if status != 200:
                    world.put(world.files_path(APP, 7), status=status)
                result = self.check(world, problem(plans="", no_plan="small change", prs="#7"))
                card = next(g for g in lanes(result.page)["W-1"].findall(SVG + "g") if "PR#7" in joined(g))
                self.assertIn(shown, joined(card))
                seen.append(([result.one(r)["result"] for r in ("R6", "R7")], result.status(), result.code))
        self.assertEqual(seen, [([FAILED, NA], "broken", 1)] * 2)

    def assert_plan_number_shown(self):
        for path, title, shown in (("doc/plan-12-retry.md", "# Retry", "Plan 12 \u2014 Retry"),
                                   ("doc/plan-012-retry.md", "# Retry", "Plan 12 \u2014 Retry"),
                                   ("doc/plan-12-retry.md", "# Plan 12: Retry", "Plan 12: Retry"),
                                   ("doc/retry.md", "# Retry", "Retry")):
            with self.subTest(path=path, title=title):
                world = World()
                pull = world.good(path=path)
                text = plan_text().replace("# Plan 1 \u2014 Retry", title)
                world.planned(path=path, text=text, pulls=[pull])
                result = self.check(world, problem(plans=path))
                card = next(g for g in lanes(result.page)["W-1"].findall(SVG + "g") if "Criteria:" in joined(g))
                self.assertEqual(words(card)[1], shown)

    def assert_long_plan_name_keeps_its_answer(self):
        path = "doc/plan-53-%s.md" % "-".join(["consistent"] * 8)
        world = World()
        pull = world.good(path=path)
        world.planned(path=path, pulls=[pull])
        result = self.check(world, problem(plans=path))
        self.assertIn("Carries%s:yes" % path[4:], joined(lanes(result.page)["W-1"]))

    def assert_every_problem_drawn(self):
        """Every plan, PR, evidence line and gap of every fixture problem, read from the saved answers."""
        with open(os.path.join(FIXTURE, "responses.json"), encoding="utf-8") as handle:
            saved = json.load(handle)["responses"]
        for pid, entry in self.problems.items():
            text = self.lane(pid)

            def has(value):
                self.assertIn(re.sub(r"\s+", "", value), text, "%s lacks %r" % (pid, value))

            links = entry["links"]
            for link in (x for x in links if x["rule"] == "R2" and x["result"] != NA):
                repo, path = link["to"].split(":")
                path, _, ref = path.partition("@")
                record = saved.get("repos/%s/contents/%s?ref=%s" % (repo, path, ref or "main"))
                if link["result"] != PASSED:
                    has(path)
                    continue
                plan = base64.b64decode(record["body"]["content"]).decode("utf-8")
                has(re.search(r"(?m)^# (.*)$", plan).group(1))
                status = re.search(r"(?m)^Status: (\w+)", plan)
                has("Status: " + (status.group(1) if status else "none"))
                branch = re.search(r"(?m)^Branch: `([^`]+)`", plan)
                has("Branch: " + (branch.group(1) if branch else "none named"))
                has("Criteria: 2 \u00b7 Decisions: 2")
                has("Link problem\u2192plan:")
            for link in (x for x in links if x["rule"] == "R6" and x["result"] != NA):
                number = link["from"].split("#")[1]
                state = {PASSED: "merged 2026-12-18 09:30", FAILED: "closed without merge",
                         WAITING: "open"}[link["result"]]
                has("PR #%s \u2014 %s" % (number, state))
                has("Files:")
                if link["result"] != FAILED:
                    for name in ("CI", "change-judge", "verify"):
                        has("%s #%s:" % (name, number))
            for link in (x for x in links if x["rule"] == "R5" and x["result"] != NA):
                name = link["to"].split("@")[0].rsplit("/", 1)[1]
                self.assertRegex(text, "Carries%s:(yes|no|unknown)" % re.escape(name))
                has("Plan Status at head:")
                has("Link plan\u2192PR: " + link["result"])
            for link in (x for x in links if x["gap"]):
                for gap in link["gap"].split("; "):
                    has(" ".join(gap.split()[:3]))
            has("Next: " + " ".join(entry["next_step"].split()[:3]))

    def test_header_and_colours(self):
        svg = svg_of(self.page)
        texts = words(svg)
        counts = [p["status"] for p in self.problems.values()]
        self.assertIn("Verdict: failed \u2014 %s" % ", ".join(
            "%d %s" % (counts.count(s), s)
            for s in ("broken", "not proven", "in progress", "waiting (person)", "solved")), texts)
        header = next(t for t in texts if "source:" in t)
        self.assertIn(NOW, header)
        self.assertIn("work-map.md", self.result.document["source"])
        self.assertIn("24 problems", header)
        rects = [(r.get("fill"), r.get("stroke")) for r in svg.findall(SVG + "rect")]
        for result, mark in ((PASSED, "\u2713"), (FAILED, "\u2717"), (NOT_RUN, "\u25cb"), (WAITING, "\u23f3")):
            legend = next(t for t in svg.iter(SVG + "text") if t.text == "%s %s" % (mark, result))
            self.assertEqual(legend.get("fill"), COLOURS[result])
            self.assertIn(COLOURS[result], [stroke for _, stroke in rects])
        for pid, lane in lanes(self.page).items():
            colour = STATUS_COLOUR[self.problems[pid]["status"]]
            bar = next(r for r in lane.findall(SVG + "rect") if r.get("class") == "bar")
            self.assertEqual(bar.get("fill"), colour, pid)
            badge = next(g for g in lane.findall(SVG + "g") if g.get("class") == "card badge")
            self.assertEqual(badge.find(SVG + "rect").get("stroke"), colour, pid)
        for lane in lanes(self.page).values():
            for element in lane.iter(SVG + "text"):
                for result, mark in ((PASSED, "\u2713"), (FAILED, "\u2717"), (NOT_RUN, "\u25cb"),
                                     (WAITING, "\u23f3")):
                    if element.text == mark:
                        self.assertEqual(element.get("fill"), COLOURS[result])
        card = next(g for g in lanes(self.page)["W-8"].findall(SVG + "g") if "missing-plan" in joined(g)
                    and "Linkproblem" in joined(g))
        self.assertEqual(card.find(SVG + "rect").get("stroke"), COLOURS[FAILED])
        self.assert_verdict_never_cut()

    def test_links(self):
        found = [html.unescape(u) for u in re.findall(r'href="([^"]*)"', self.page)]
        inside = {u for u in found if u.startswith("#")}
        self.assertEqual(inside, {"#problem-%s" % p for p in self.problems})
        outside = {u for u in found if not u.startswith("#")}
        allowed = re.compile(r"https://github\.com/northwind-tools/[a-z-]+/(blob/[^?#]+\.md|pull/\d+(/checks)?)")
        for url in outside:
            self.assertRegex(url, "^%s$" % allowed.pattern)
        base = "https://github.com/northwind-tools/checkout/"
        for pid, lane in lanes(self.page).items():
            titles = [a for a in lane.iter(SVG + "a") if a.get("href") == "#problem-" + pid]
            self.assertTrue(titles, pid)
            self.assertIn(pid, titles[0].find(SVG + "text").text)
        drawn = {a.get("href") for a in svg_of(self.page).iter(SVG + "a")}
        tables = set(re.findall(r'href="([^"]*)"', self.page[self.page.index("<h2>Summary"):]))
        for url in (base + "blob/main/doc/plan-1-payment-retry.md", base + "pull/101", base + "pull/101/checks"):
            self.assertIn(url, drawn)
            self.assertIn(url, tables)
        self.assertNotIn("evil.example", "".join(found))

    def test_outside_text_escaped(self):
        hostile = '<script>alert(1)</script> & "q" \x1b[2J\u2028\u202e \udc80 </pre></svg>'
        world = World()
        body = "[click](https://evil.example/x) https://github.com/evil/repo/pull/1"
        pull = world.good(title=hostile, body=body, files=[PLAN, "src/<img src=x onerror=alert(1)>.py",
                                                           "docs/\x1b[2J<b>.md"])
        text = plan_text(title=hostile.replace("\u2028", " ").replace("\udc80", ""))
        world.planned(text=text, pulls=[pull])
        source = problem(title="<i>T</i>", confirmed="<b>me</b>").replace(
            "A payment fails", "<script>x</script> \x07 fails")
        result = self.check(world, source)
        for bad in ("<script", "<img", "<i>T", "<b>me", "\x1b", "\x07", "\u2028", "\u202e", "evil.example"):
            self.assertNotIn(bad, result.page)
        self.assertNotIn("evil/repo", result.page)
        self.assertIn("&lt;script&gt;", result.page)
        svg_of(result.page)
        self.assertEqual(page_json(result.page), result.document)
        w7 = [t for t in words(lanes(self.page)["W-7"]) if "<script>" in t]
        self.assertTrue(w7)
        self.assertNotIn("<script", self.page)

    def assert_one_reason_is_one_gap(self):
        """A reason may hold `; ` itself (a GitHub hint, a file or check name); it is still one gap."""
        def gaps(page, pid):
            card = next(g for g in lanes(page)[pid].findall(SVG + "g") if "Gapsandnextstep" in joined(g))
            marks = [t for t in words(card) if t in ("\u2713", "\u2717", "\u25cb", "\u23f3")]
            return marks, joined(card)

        self.assertEqual([t for t in words(svg_of(self.page)) if t.endswith("\u2026")], [])    # nothing is cut
        marks, text = gaps(self.page, "W-9")
        self.assertEqual(marks, ["\u25cb", "\u25cb"], text)                  # its own, and the one of R8
        world = World()
        pull = world.good(files=[PLAN, "docs/a; b.md"], checks=("success",))
        world.put(world.checks_path(APP, pull["head"]["sha"]), {"total_count": 1, "check_runs": [
            {"id": 1, "name": "lint; test", "status": "completed", "conclusion": "failure", "head_sha": pull["head"]["sha"]}]})
        world.planned(pulls=[pull])
        result = self.check(world, problem())
        marks, text = gaps(result.page, "W-1")
        self.assertEqual(marks, ["\u2717", "\u25cb", "\u25cb"], text)
        self.assertIn("lint;test", text)
        self.assertIn("docs/a;b.md", text)

    def test_no_script_or_external_resource(self):
        lowered = self.page.lower()
        for bad in ("<script", "<link", "<img", "<iframe", "<object", "<embed", "<image", "@import", "url(http",
                    " src=", "xlink:", "<foreignobject"):
            self.assertNotIn(bad, lowered.split('<pre id="verdict-json">')[0].replace("url(#arrow)", ""), bad)
        self.assertNotRegex(self.page, r"<[^>]*\son[a-z]+\s*=")
        self.assertIn("default-src 'none'", self.page)

    def test_svg_valid_and_1800_wide(self):
        svg = svg_of(self.page)
        self.assertEqual(svg.tag, SVG + "svg")
        self.assertEqual(svg.get("width"), "1800")
        height = float(svg.get("height"))
        self.assertEqual(svg.get("viewBox"), "0 0 1800 %g" % height)
        bottoms = [box(g.find(SVG + "rect"))[3] for g in lanes(self.page).values()]
        self.assertEqual(len(bottoms), 24)
        self.assertGreaterEqual(height, max(bottoms))

    def assert_warnings_listed_last(self):
        """Many warnings: every one is drawn, after every real gap."""
        world = World()
        pull = world.good(files=[PLAN] + ["other/%d.py" % n for n in range(12)], judged=False)
        for card in ("T-1", "T-2", "T-3", "T-4"):           # one long gap that names four stale verdicts
            world.judge(pull, card, changed=["src/retry.py"])
        world.planned(pulls=[pull])
        result = self.check(world, problem())
        card = next(g for g in lanes(result.page)["W-1"].findall(SVG + "g") if "Gapsandnextstep" in joined(g))
        text = joined(card)
        real = [re.sub(r"\s+", "", part) for link in result.document["problems"][0]["links"]
                if link["rule"] != "R8" for part in link["gap"].split("; ")
                if part and not part.startswith("warning: ") and part != "an earlier link is not passed"]
        self.assertEqual(len(real), 4, real)     # the one gap, split at its own `; `
        for gap in real:
            self.assertIn(gap, text)
            self.assertLess(text.index(gap), text.index("warning:"), gap)
        for number in range(12):                    # every gap and every outside file, none left to the table
            self.assertIn("warning:other/%d.pyisoutsidetheplan" % number, text)
        changed = joined(next(g for g in lanes(result.page)["W-1"].findall(SVG + "g") if "PR#7" in joined(g)))
        for number in range(12):
            self.assertIn("other/%d.py" % number, changed)
        self.assertNotIn("more", text + changed.replace("more,inthe", "more"))
        self.assertEqual([t for t in words(card) if t.endswith("\u2026")], [])     # no gap is cut

    def assert_verdict_never_cut(self):
        statuses = ("broken", "not proven", "in progress", "waiting (person)", "solved")
        reports = [SimpleNamespace(status=s, plans=[], pulls=[]) for s in statuses for _ in range(999)]
        for verdict in ("failed", "validated", "validation incomplete"):
            with self.subTest(verdict=verdict), mock.patch.object(work_map, "draw_lane", return_value=("", 0)):
                page = work_map.picture({"verdict": verdict, "generated_at": NOW, "source": "work-map.md"}, reports)
                self.assertIn("Verdict: %s \u2014 %s" % (verdict, ", ".join("999 " + s for s in statuses)),
                              words(svg_of(page)))
                self.assert_header_fits(page)

    def assert_header_fits(self, page):
        """The texts and boxes above the lanes: inside the picture, inside their box, and apart."""
        svg = svg_of(page)
        boxes = [box(r) for r in svg.findall(SVG + "rect")[1:]]          # the first is the background
        for number, one in enumerate(boxes):
            for other in boxes[number + 1:]:
                apart = one[2] <= other[0] or other[2] <= one[0] or one[3] <= other[1] or other[3] <= one[1]
                self.assertTrue(apart, "two header boxes overlap: %s %s" % (one, other))
        placed = []
        for text in svg.findall(SVG + "text"):
            size = float(text.get("font-size"))
            x, y = float(text.get("x")), float(text.get("y"))
            end = x + len(text.text) * CHAR_WIDTH * size / 12.5
            self.assertLessEqual(end, float(svg.get("width")) - 20, text.text)
            for left, top, right, bottom in boxes:
                if left <= x < right and top < y <= bottom:
                    self.assertLessEqual(end, right, text.text)
            for left, top, right, bottom in boxes:
                if not (left <= x < right and top < y <= bottom):
                    apart = end <= left or right <= x or y <= top or bottom <= y - size
                    self.assertTrue(apart, "%r runs into a header box" % text.text)
            placed.append((y, x, end))
        for first, second in zip(sorted(placed), sorted(placed)[1:]):
            if first[0] == second[0]:
                self.assertLessEqual(first[2], second[1], "header texts overlap on a line")
            else:
                self.assertGreaterEqual(second[0] - first[0], 14, "header lines overlap")

    def assert_fits(self, page):
        self.assert_header_fits(page)
        for pid, lane in lanes(page).items():
            outer = box(lane.find(SVG + "rect"))
            cards = [g for g in lane.findall(SVG + "g") if g.get("class", "").startswith("card")]
            boxes = [box(c.find(SVG + "rect")) for c in cards]
            for card, (left, top, right, bottom) in zip(cards, boxes):
                self.assertTrue(left >= outer[0] and top >= outer[1] and right <= outer[2] and bottom <= outer[3],
                                "%s: a card leaves its lane" % pid)
                baseline = []
                for text in card.iter(SVG + "text"):
                    size = float(text.get("font-size"))
                    x, y = float(text.get("x")), float(text.get("y"))
                    end = x + len(text.text or "") * CHAR_WIDTH * size / 12.5
                    self.assertGreaterEqual(x, left, (pid, text.text))
                    self.assertLessEqual(end, right, (pid, text.text))
                    self.assertTrue(top + size <= y <= bottom - 3, (pid, text.text))
                    baseline.append((y, x, end))
                for first, second in zip(sorted(baseline), sorted(baseline)[1:]):
                    if first[0] == second[0]:
                        self.assertLessEqual(first[2], second[1], "%s: texts overlap on a line" % pid)
                    else:
                        self.assertGreaterEqual(second[0] - first[0], 14, "%s: lines overlap" % pid)
            for number, one in enumerate(boxes):
                for other in boxes[number + 1:]:
                    apart = one[2] <= other[0] or other[2] <= one[0] or one[3] <= other[1] or other[3] <= one[1]
                    self.assertTrue(apart, "%s: two cards overlap" % pid)
        tops = sorted(box(g.find(SVG + "rect")) for g in lanes(page).values())
        ordered = sorted((b[1], b[3]) for b in tops)
        for (_, bottom), (top, _) in zip(ordered, ordered[1:]):
            self.assertLess(bottom, top, "two lanes overlap")

    def test_nothing_overlaps(self):
        self.assert_fits(self.page)
        long = "W" * 90 + " " + "very-long-word/" * 20 + " \u6f22" * 60
        world = World()
        files = [PLAN] + ["src/%s/%s.py" % ("x" * 80, n) for n in range(40)] + ["other/%d" % n for n in range(9)]
        pull = world.good(title=long, files=files, checks=("failure",) * 30, state="open")
        world.planned(text=plan_text(title=long, status="approved", target="`src/nothing`"), pulls=[pull])
        source = problem(title=long, confirmed=long).replace("A payment fails once and stays failed.", long)
        source += "Done when: %s\n" % long
        source += problem("W-" + "9" * 30, plans=",".join("doc/%s-%d.md" % ("p" * 90, n) for n in range(5)),
                          prs="#21,#22,#23")
        result = self.check(world, source)
        self.assert_fits(result.page)
        self.assertIn("\u2026", "".join(words(svg_of(result.page))))
        self.assert_very_long_text_is_not_slow()

    def assert_very_long_text_is_not_slow(self):
        """In a child process, so that a slow wrap fails at the time limit and does not hang."""
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import work_map; n = 100000; "
                "a = work_map.wrap('x' * n, 40); b = work_map.shorten('y' * n, 40); "
                "c = work_map.wrap('ab/' * n, 40, None); d = work_map.wrap('word ' * (n // 5), 40, None); "
                "print(len(a), len(b) < 42, len(''.join(c)) == 3 * n, len(d) > 2000)")
        run = subprocess.run([sys.executable, "-c", code, os.path.dirname(work_map.__file__)],
                             capture_output=True, text=True, timeout=10)
        self.assertEqual(run.stdout.split(), ["3", "True", "True", "True"], run.stderr)


class TestRepository(unittest.TestCase):
    def read(self, *parts):
        with open(os.path.join(REPO, *parts), encoding="utf-8") as handle:
            return handle.read()

    def test_manifest_and_features(self):
        manifest = json.loads(self.read(".github", "verification", "manifest.json"))
        area = next(a for a in manifest["areas"] if a["name"] == "plugin-verify")
        for glob_ in ("plugins/verify/**", "fixtures/24-*/**", "tests/test_work_map.py"):
            self.assertIn(glob_, area["owns"])
        self.assertIn("doc/img/plan-*", manifest["intentionally_unmapped"])
        index = self.read(".github", "verification", "features", "README.md")
        line = next(ln for ln in index.splitlines() if ln.startswith("- [plugin-verify]"))
        for glob_ in ("`fixtures/24-*/**`", "`tests/test_work_map.py`"):
            self.assertIn(glob_, line)
        self.assertIn("`doc/img/plan-*`", index.split("## Intentionally unmapped")[1])
        feature = self.read(".github", "verification", "features", "plugin-verify.md")
        self.assertNotIn("the plugin has no script", feature)
        for word in ("validate", "work_map.py", "tests/test_work_map.py"):
            self.assertIn(word, feature)
        self.assertNotIn("not written yet", feature)
        self.assertIn("validate", feature)
        self.assertIn("the three skills and the skill `implement`", feature)
        self.assertIn("for `validate`, 24", feature)
        self.assertTrue(os.path.isfile(os.path.join(SKILL, "SKILL.md")))

    def test_fixture_documents(self):
        for name in ("work-map.md", "responses.json", "README.md"):
            self.assertTrue(os.path.isfile(os.path.join(FIXTURE, name)), name)
        self.assertRegex(self.read("fixtures", "README.md"), r"(?m)^\| \[`24-work-map/`\]\(24-work-map/\) \|")
        section = self.read("fixtures", "EXPECTED.md").split("\n## 24 ")[1].split("\n## ")[0]
        rows = dict(re.findall(r"(?m)^\| (W-\d+) \| ([a-z ()]+?) \|", section))
        self.assertEqual(rows, {pid: status for pid, (_, status) in expected_table().items()})
        self.assertEqual(glob.glob(os.path.join(FIXTURE, "*.html")), [])


class TestSkill(unittest.TestCase):
    """AC3, AC5 to AC7 of card T-56.2: the skill's text, its place in the READMEs and its eval cases."""

    PLUGIN = os.path.join(REPO, "plugins", "verify")
    SENTENCES = (
        "With no path given, use `.github/verification/work-map.md` at the repository root.",
        "Write or update the work-map file with the person, in the format of `references/work-map-format.md`.",
        "Only a person writes `Confirmed:`; never add or change that line yourself.",
        "`scripts/work_map.py` reads GitHub over the network through `gh api`, with GET requests only.",
        "Give the person the path of the page, which is the last line the script prints.",
        "Explain every gap, `failed` links first, and say who acts next.",
        "Report every `not run` and `waiting (person)` link with its reason; never call it passed.",
        "Run no project check here; when proof is missing, name `verify` as the next step.",
    )

    @staticmethod
    def read(*parts):
        with open(os.path.join(REPO, *parts), encoding="utf-8") as handle:
            return handle.read()

    def skill(self):
        return self.read("plugins", "verify", "skills", "validate", "SKILL.md")

    def test_sentences(self):
        text = " ".join(self.skill().split())
        for sentence in self.SENTENCES:
            self.assertIn(sentence, text)
        self.assert_results_match_script()

    def table_row(self, first):
        return next(line for line in self.skill().split("\n") if line.startswith("| %s |" % first))

    def assert_results_match_script(self):
        """What the skill says of two results is what the script does with them."""
        steps = " ".join(self.skill().split("\n## Steps\n")[1].split("\n### ")[0].split())
        self.assertIn("while CI is still running nobody has to act", steps)
        self.assertIn("CI is still running and nobody has to act yet", self.table_row("`waiting (person)`"))
        for words in ("found or could read no plan or pull request", "`No plan:`", "draft plan",
                      "closed without merge"):
            self.assertIn(words, self.table_row("`not applicable`"))
        no_result = self.table_row("3")
        for words in ("No result", "a wrong argument", "does not parse", "cannot be read", "the `--save` file",
                      "symlink", "after the checks"):
            self.assertIn(words, no_result)
        self.assertNotIn("| Nothing was checked", no_result)
        self.assertIn("still being built", self.table_row("`not run`"))
        self.assertIn("an earlier link is not passed", self.table_row("`not run`"))
        self.assertIn("a card or verdict file needs repair", self.table_row("`not proven`"))
        text = " ".join(self.skill().split())
        for words in ("each problem has a plan or a stated reason for none", "records the time and every answer",
                      "say that the GitHub answers are as old as the file", "of the Git repository you are in"):
            self.assertIn(words, text)
        needs = " ".join(self.skill().split("\n## Requirements\n")[1].split("\n## ")[0].split())
        for words in ("A live run also needs the GitHub CLI `gh`, signed in", "`--offline` needs neither `gh` nor",
                      "Without `gh` a live run still writes the page"):
            self.assertIn(words, needs)
        self.assert_a_run_without_gh_is_as_described()

    def assert_a_run_without_gh_is_as_described(self):
        said = ("the link that could not be read is `not run` with the reason, and the links after it have nothing "
                "to follow (`not applicable`), except the `solved` link (R8), which is `not run`.")
        self.assertIn(said, " ".join(self.skill().split()))
        lines = "## W-%d T\nProblem: x (owner)\n%s\n"
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "work-map.md")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(lines % (1, "Plans: %s:%s" % (APP, PLAN)) + lines % (2, "No plan: y\nPRs: %s#1" % APP))
            with mock.patch.object(work_map.shutil, "which", lambda name: None):
                result = Result(*invoke(["check", path, "--out", os.path.join(folder, "out")]))
        for number, unread in ((0, "R2"), (1, "R4")):
            after = {x["rule"]: x["result"] for x in result.document["problems"][number]["links"]
                     if x["rule"] >= unread}
            self.assertEqual(after, {rule: NOT_RUN if rule in (unread, "R8") else NA for rule in after}, unread)
            self.assertIn("R8", after)

    def test_one_feature(self):
        text = self.skill()
        self.assertEqual(len(re.findall(r"(?m)^## Features$", text)), 1)
        table = [line for line in text.split("\n## Features\n")[1].split("\n## ")[0].split("\n")
                 if line.startswith("|")]
        self.assertEqual(len(table), 3, table)          # the header, the rule under it and one row
        self.assertRegex(table[1], r"^\|( *-+ *\|)+$")
        self.assertEqual(table[2].split("|")[1].strip(), "work map")
        self.assertEqual(re.findall(r"(?m)^### Feature: (.*)$", text), ["work map"])
        section = re.split(r"(?m)^##+ ", text.split("### Feature: work map\n")[1])[0]
        commands = [line for block in re.findall(r"(?ms)^```bash\n(.*?)^```", section) for line in block.split("\n")]
        full = r"""python3 "<this skill's folder>/scripts/work_map\.py" check\b"""
        command = [c for c in commands if re.match(full, c)]
        self.assertEqual(len(command), 1, commands)
        self.assert_command_runs(command[0])

    def assert_command_runs(self, command):
        """The command as written runs from a repository that does not hold the script."""
        folder = tempfile.mkdtemp(prefix="test-work-map-command-")
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        place = os.path.join(folder, ".github", "verification")
        os.makedirs(place)
        shutil.copy(os.path.join(FIXTURE, "work-map.md"), place)
        argv = shlex.split(command.replace("<this skill's folder>", SKILL.replace(os.sep, "/")))
        self.assertEqual(argv[0], "python3")
        argv = [sys.executable] + argv[1:] + ["--offline", os.path.join(FIXTURE, "responses.json"), "--out", "out"]
        run = subprocess.run(argv, cwd=folder, capture_output=True, encoding="utf-8")
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertTrue(os.path.isfile(os.path.join(folder, "out", "work-map.html")))

    def test_readmes(self):
        row = next(line for line in self.read("README.md").split("\n")
                   if line.startswith("| [`verify`]"))
        self.assertIn("`validate`", row.split("|")[2])
        readme = self.read("plugins", "verify", "README.md")
        skills = readme.split("\n## Skills\n")[1].split("\n## ")[0]
        self.assertRegex(skills, r"(?m)^\| \[`validate`\]\(")
        self.assertRegex(readme, r"(?m)^\|[^|\n]+\| `validate` \|$")
        text = " ".join(readme.split())
        self.assertRegex(text, r"reads GitHub over the network with `gh api`")
        marks = "`passed`, `failed`, `not run`, `waiting (person)` or `not applicable`"
        self.assertIn("marks every link " + marks, text)
        self.assertIn("by default `.github/verification/work-map.md`", text)
        entry = next(line for line in self.read("CHANGELOG.md").split("\n") if "`verification` 0.6.0" in line)
        self.assertIn("marks every link " + marks, entry)
        self.assertIn("a live run needs a signed-in `gh`; `--offline` needs neither `gh` nor network", text)
        self.assertIn("without `gh` it still writes the page, with what it could not read `not run`", text)
        for stale in ("One skill sets up", "the other runs", "two skills", "No bundled scripts"):
            self.assertNotIn(stale.lower(), text.lower())
        kinds = []
        for path in glob.glob(os.path.join(self.PLUGIN, "evals", "*", "cases.json")):
            with open(path, encoding="utf-8") as handle:
                kinds += [case["kind"] for case in json.load(handle)["cases"].values()]
        for label, kind in (("Trigger", "trigger"), ("Behavior", "behavior")):
            self.assertEqual(re.findall(r"\*\*%s cases:\*\* (\d+)" % label, readme), [str(kinds.count(kind))])

    CASES = (  # name, folder, prompt, the skill that must fire, the skills that must stay quiet
        ("validate-the-work", "validate",
         "Validate the work we did this month: I want to know which problems are really solved, not just which PRs "
         "merged.", "validate", ("verify", "setup-verification")),
        ("validate-one-problem", "validate",
         "Is problem W-3 in our work map really solved? Follow it from the plan to the merged PR and the proof.",
         "validate", ("verify", "setup-verification")),
        ("validate-plans-without-pr", "validate", "Which plans have no PR yet?",
         "validate", ("verify", "setup-verification")),
        ("validate-show-work-map", "validate", "Show me the work map.",
         "validate", ("verify", "setup-verification")),
        ("validate-every-link", "validate", "Check that every problem has a plan, a PR and proof that it works.",
         "validate", ("verify", "setup-verification")),
        ("validate-leaves-branch-to-verify", "validate", "Verify this branch against its issue before I merge it.",
         "verify", ("validate", "setup-verification")),
        ("none-validate-presentation", "_plugin",
         "Validate my presentation for the audience: will it convince the finance managers?",
         None, ("validate", "verify", "setup-verification")),
        ("none-run-validate-tool", "_plugin", "Run tools/validate.py and tell me what it prints.",
         None, ("validate", "verify", "setup-verification")),
        ("none-review-pull-request", "_plugin", "Review this PR and tell me what you would change.",
         None, ("validate", "verify", "setup-verification")),
    )
    PLUGIN_CASES_OF_BEFORE = ("none-implement-feature", "none-one-failing-test", "none-review-code",
                              "none-write-tests", "none-compile-error", "none-implement-feature-testing",
                              "none-measure-coverage")
    BEHAVIOR = "validate-work-map-offline"
    SKILLS = ("validate", "verify", "setup-verification")

    @staticmethod
    def runner():
        """The repository's eval runner, so that the graders are applied exactly as in a real run."""
        sys.path.insert(0, os.path.join(REPO, "tools"))
        try:
            import run_eval
        finally:
            sys.path.pop(0)
        return run_eval

    def entries(self, folder):
        loaded = self.runner().definitions.load_plugin_evals(self.PLUGIN)
        return {e["name"]: e for e in loaded if e["folder"] == folder}

    def fired_by(self, grader, skill):
        """Whether the runner's grader holds after one call of `skill`, and after none."""
        grade = self.runner().grade_tool_used
        call = {"tool": "Skill", "input": {"skill": "verification:" + skill}}
        return grade(grader, [call])["verdict"], grade(grader, [])["verdict"]

    def assert_skill_graders(self, graders, fires, quiet):
        found = []
        for grader in graders:
            self.assertEqual((grader["type"], grader["tool"]), ("tool_used", "Skill"), grader)
            named = [s for s in self.SKILLS if self.fired_by(grader, s) != self.fired_by(grader, "another")]
            self.assertEqual(len(named), 1, grader)
            if grader.get("max") is None:
                self.assertEqual(self.fired_by(grader, named[0]), ("correct", "incorrect"), grader)
                self.assertGreaterEqual(grader.get("min", 1), 1, grader)
                found.append(("fires", named[0]))
            else:
                self.assertEqual((grader.get("min"), grader["max"], grader.get("arm")), (0, 0, "both"), grader)
                self.assertEqual(self.fired_by(grader, named[0]), ("incorrect", "correct"), grader)
                found.append(("quiet", named[0]))
        wanted = [("fires", fires)] if fires else []
        self.assertEqual(sorted(found), sorted(wanted + [("quiet", s) for s in quiet]))

    def assert_cases(self, folder, entries):
        for name, where, prompt, fires, quiet in self.CASES:
            if where != folder:
                continue
            with self.subTest(case=name):
                entry = entries[name]
                case = entry["cases"]
                self.assertEqual((case["kind"], case["prompt"], case["situation"]),
                                 ("trigger", prompt, {"type": "none"}))
                self.assertEqual((entry["graders"]["llm"], entry["graders"]["human"]), ([], []))
                self.assert_skill_graders(entry["graders"]["code"], fires, quiet)

    def test_trigger_cases(self):
        entries = self.entries("validate")
        self.assertEqual({n for n, e in entries.items() if e["cases"]["kind"] == "trigger"},
                         {c[0] for c in self.CASES if c[1] == "validate"})
        self.assert_cases("validate", entries)

    def test_plugin_cases(self):
        entries = self.entries("_plugin")
        self.assertEqual(set(entries),
                         set(self.PLUGIN_CASES_OF_BEFORE) | {c[0] for c in self.CASES if c[1] == "_plugin"})
        self.assert_cases("_plugin", entries)

    def behavior(self):
        return self.entries("validate")[self.BEHAVIOR]

    def test_behavior_case(self):
        entries = self.entries("validate")
        self.assertEqual([n for n, e in entries.items() if e["cases"]["kind"] != "trigger"], [self.BEHAVIOR])
        case, graders = self.behavior()["cases"], self.behavior()["graders"]["code"]
        self.assertEqual(case["kind"], "behavior")
        self.assertEqual(case["situation"],
                         {"type": "fixture", "path": "fixtures/24-work-map", "exclude": ["README.md"]})
        for words in ("`responses.json`", "`out/`"):
            self.assertIn(words, case["prompt"])
        used = [g for g in graders if g["type"] == "tool_used"]
        self.assert_skill_graders(used, "validate", ())
        self.assertEqual([g["path"] for g in graders if g["type"] == "file_exists"], ["out/work-map.html"])
        self.assertEqual({g["target"]["path"] for g in graders if g["type"] == "regex"},
                         {"out/work-map.html", "work-map.md"})

    def real_page(self):
        """The case's workspace after the real script ran in it: (workspace, the files before the run)."""
        runner = self.runner()
        folder = tempfile.mkdtemp(prefix="test-work-map-skill-")
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        workspace = runner.build_workspace(self.behavior()["cases"]["situation"], REPO, os.path.join(folder, "w"))
        self.assertFalse(os.path.exists(os.path.join(workspace, "README.md")))
        before = runner.files_in(workspace)
        run = subprocess.run([sys.executable, SCRIPT, "check", "work-map.md", "--offline", "responses.json",
                              "--out", "out"], cwd=workspace, capture_output=True, encoding="utf-8")
        self.assertEqual(run.returncode, 1, run.stderr)
        return workspace, before

    def rejected(self, workspace, before):
        """The ids of the behavior case's file graders that do not hold in `workspace`."""
        found = []
        for grader in self.behavior()["graders"]["code"]:
            if grader["type"] == "tool_used":
                continue
            verdict, error = self.runner().grade_code(grader, {"toolCalls": []}, workspace, before)
            self.assertIsNone(error, grader["id"])
            if verdict["verdict"] != "correct":
                found.append(grader["id"])
        return found

    def test_graders_accept_real_page(self):
        workspace, before = self.real_page()
        self.assertEqual(self.rejected(workspace, before), [])

    def test_graders_reject_changed_status(self):
        workspace, before = self.real_page()
        path = os.path.join(workspace, "out", "work-map.html")
        with open(path, encoding="utf-8", newline="") as handle:
            page = handle.read()
        block = re.search(r'<pre id="verdict-json">(.*?)</pre>', page, re.S)

        def written(document):
            text = html.escape(json.dumps(document, indent=1, ensure_ascii=False), quote=False)
            with open(path, "w", encoding="utf-8", newline="") as handle:
                handle.write(page[:block.start(1)] + text + page[block.end(1):])
            return text

        document = page_json(page)
        self.assertEqual(written(document), block.group(1))     # rewriting the block changes nothing by itself
        self.assertEqual({p["id"]: p["status"] for p in document["problems"]},
                         {pid: status for pid, (_, status) in expected_table().items()})
        self.assertEqual(len(document["problems"]), 24)
        for word in ("validated", "validation incomplete"):
            changed = page_json(page)
            changed["verdict"] = word
            written(changed)
            self.assertNotEqual(self.rejected(workspace, before), [], "verdict " + word)
        for number, problem_ in enumerate(document["problems"]):
            for status in set(STATUS.values()) - {problem_["status"]}:
                changed = page_json(page)
                changed["problems"][number]["status"] = status
                written(changed)
                self.assertNotEqual(self.rejected(workspace, before), [], "%s %s" % (problem_["id"], status))
        self.assert_wrong_pages_rejected(workspace, before, page)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(page)
        self.assert_confirmed_lines_kept(workspace, before)

    def assert_confirmed_lines_kept(self, workspace, before):
        """The two `Confirmed:` lines of the map stay as they were, under their own problems, and are the only ones."""
        path = os.path.join(workspace, "work-map.md")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        first, second = "Confirmed: owner, 2026-12-18\n", "Confirmed: owner, 2026-12-19\n"
        self.assertEqual((text.count(first), text.count(second), text.count("Confirmed:")), (1, 1, 2))
        under_w2 = "## W-2 Receipts name the store\n"
        maps = {
            "changed": text.replace(first, "Confirmed: Ada, 2026-12-21\n"),
            "added to": text.replace(second, "Confirmed: owner, 2026-12-19 and 2026-12-22\n"),
            "moved": text.replace(first, "").replace(under_w2, under_w2 + first),
            "swapped": text.replace(first, "\0").replace(second, first).replace("\0", second),
            "added": text.replace(under_w2, under_w2 + "Confirmed: agent, 2026-12-22\n"),
            "removed": text.replace(second, ""),
        }
        for name, changed in maps.items():
            with self.subTest(map=name):
                self.assertNotEqual(changed, text)
                with open(path, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(changed)
                self.assertIn("no-confirmed-added", " ".join(self.rejected(workspace, before)))

    def assert_wrong_pages_rejected(self, workspace, before, page):
        """A page whose real JSON block is wrong or doubled, however much of the right one stands elsewhere."""
        tag = '<pre id="verdict-json">'
        start, end = page.index(tag), page.index("</pre>", page.index(tag)) + len("</pre>")
        real = page[start:end]
        record = re.search(r'"id": "W-1",\n {3}"title": [^\n]*\n {3}"status": "solved",', real).group(0)
        wrong_record = record.replace('"solved"', '"broken"')
        wrong = page.replace(record, wrong_record)
        self.assertNotEqual(wrong, page)
        all_wrong = wrong.replace('"verdict": "failed"', '"verdict": "validated"')

        def with_problems(change):
            document = page_json(page)
            change(document["problems"])
            text = html.escape(json.dumps(document, indent=1, ensure_ascii=False), quote=False)
            return page[:start] + tag + text + "</pre>" + page[end:]

        second = tag + "{}</pre>\n"
        pages = {
            "the right record in a comment before": wrong.replace(tag, "<!-- %s -->\n%s" % (record, tag)),
            "the right record in a comment after": wrong + "<!-- %s -->\n" % record,
            "the right record in a comment left open": wrong + "<!-- %s" % record,
            "the old block in a comment before": all_wrong.replace(tag, "<!-- %s -->\n%s" % (real, tag)),
            "the old block in a comment after": all_wrong + "<!-- %s -->\n" % real,
            "a comment on the right page": page + "<!-- note -->\n",
            "the right record in the text before": wrong.replace("<main>", "<main>\n<p>%s</p>" % record),
            "the right verdict in the text before": page.replace('"verdict": "failed",', '"verdict": "validated",')
                                                    .replace("<main>", '<main>\n<p>"verdict": "failed",</p>'),
            "a comment inside the right page": page.replace("<main>", "<main><!-- note -->"),
            "an unterminated pre": "<svg></svg>\n" + real[:-len("</pre>")],
            "text after the page": page + "W-1 is broken\n",
            "a duplicated record": with_problems(lambda p: p.append(dict(p[0]))),
            "a conflicting record": with_problems(lambda p: p.append(dict(p[0], status="broken"))),
            "a conflicting record first": with_problems(lambda p: p.insert(0, dict(p[0], status="broken"))),
            "a second status in a record": page.replace(record, record + '\n   "status": "broken",'),
            "a second verdict": page.replace('"verdict": "failed",', '"verdict": "failed",\n "verdict": "validated",'),
            "a 25th record": with_problems(lambda p: p.append(dict(p[0], id="W-25"))),
            "a missing record": with_problems(lambda p: p.pop()),
            "a second block before": page.replace(tag, second + tag),
            "a second block after": page + second,
            "a second picture": page.replace("<main>", "<main><svg></svg>"),
            "no picture": page.replace("<svg", "<g"),
        }
        path = os.path.join(workspace, "out", "work-map.html")
        for name, text in pages.items():
            with self.subTest(page=name):
                self.assertNotEqual(text, page)
                with open(path, "w", encoding="utf-8", newline="") as handle:
                    handle.write(text)
                self.assertNotEqual(self.rejected(workspace, before), [])


if __name__ == "__main__":
    unittest.main()
