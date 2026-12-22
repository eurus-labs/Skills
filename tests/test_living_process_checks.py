#!/usr/bin/env python3
"""The Clerk's clean-copy checks and its `expect` helpers (shared/scripts/clerk.py).

Each test builds a temporary git repository and runs the Clerk on it. GitHub is a stand-in `gh` on the path: no
network and no model call; nothing writes to this checkout.

    python3 tests/test_living_process_checks.py
"""

import contextlib
import importlib.util
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True

import test_living_process as lp  # noqa: E402  (the module, so that its tests are not collected twice)

INDEX = os.path.join(lp.REPO, ".github", "verification", "features", "README.md")
# A path shlex.split reads the same way on every system.
PYTHON = shlex.quote(sys.executable.replace("\\", "/"))

SHOW = """import os, sys
print("cwd=" + os.getcwd())
for name in sys.argv[1:]:
    with open(name, "rb") as fh:
        print(repr(fh.read()))
"""


def card_text(*commands, edits=None):
    criteria = "".join("- AC%d claim %d - check: `%s` [confirmed: owner, 2026-12-22]\n" % (i, i, command)
                       for i, command in enumerate(commands, 1))
    text = lp.CARD.replace("- AC1 expired coupon raises — check: `python3 -c pass` [confirmed: owner, 2026-12-18]\n",
                           criteria)
    if edits is not None:
        text += "\n## Exact edits\n\n```json\n%s\n```\n" % (edits if isinstance(edits, str) else json.dumps(edits))
    return text


def write(repo, path, data):
    full = repo.path(*path.split("/"))
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "wb") as fh:
        fh.write(data.encode("utf-8") if isinstance(data, str) else data)


def save(repo, files, message="change"):
    """Write `files` ({path: text or bytes, or None to delete}) and commit them."""
    for path, data in files.items():
        if data is None:
            os.remove(repo.path(*path.split("/")))
        else:
            write(repo, path, data)
    return lp.commit(repo.root, message)


def packet_results(text):
    """{criterion label: result text} of a packet's checks."""
    found = {}
    section = text.split("## Checks named by the card", 1)[1]
    for block in section.split("\n- AC")[1:]:
        label = "AC" + block.split(":", 1)[0]
        found[label] = "\n".join(line[2:] for line in block.split("\n")[1:])
    return found


def worktrees(root):
    return [ln for ln in lp.git(root, "worktree", "list", "--porcelain").split("\n") if ln.startswith("worktree ")]


def outside_folder(test):
    path = os.path.realpath(tempfile.mkdtemp(prefix="lp-out-"))
    test.addCleanup(shutil.rmtree, path, ignore_errors=True)
    return path


class Base(unittest.TestCase):
    def packet(self, repo, *commands, head="HEAD", env=None):
        lp.spit(repo.path(".livingprocess", "cards", "T-1.md"), card_text(*commands))
        with mock.patch.dict(os.environ, env or {}):
            proc = lp.clerk("packet", "--card", "T-1", "--base", repo.base, "--head", head, "--run-checks",
                            root=repo.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return packet_results(proc.stdout)


class CleanCopyTests(Base):
    def setUp(self):
        self.repo = lp.Repo(self)
        self.base = save(self.repo, {"show.py": SHOW})

    def show(self, *names):
        return "%s show.py %s" % (PYTHON, " ".join(names))

    def test_check_reads_the_commit_not_the_working_file(self):
        save(self.repo, {"note.txt": "committed\n"})
        write(self.repo, "note.txt", "uncommitted\n")
        marker = os.path.join(outside_folder(self), "hook-ran")
        hook = self.repo.path(".git", "hooks", "post-checkout")
        lp.spit(hook, "#!/bin/sh\necho x > '%s'\n" % marker.replace("\\", "/"))
        os.chmod(hook, 0o755)
        result = self.packet(self.repo, self.show("note.txt"))["AC1"]
        self.assertIn("exit 0", result)
        self.assertIn("b'committed\\n'", result)
        self.assertNotIn("uncommitted", result)
        self.assertFalse(os.path.exists(marker), "a hook of the repository ran")

    def test_check_reads_the_commit_given_as_head(self):
        old = save(self.repo, {"note.txt": "old text\n"})
        save(self.repo, {"note.txt": "new text\n"})
        result = self.packet(self.repo, self.show("note.txt"), head=old)["AC1"]
        self.assertIn("b'old text\\n'", result)
        self.assertNotIn("new text", result)

    def test_autocrlf_checkout_gives_committed_bytes(self):
        save(self.repo, {"note.txt": "one\ntwo\n"})
        lp.git(self.repo.root, "config", "core.autocrlf", "true")
        os.remove(self.repo.path("note.txt"))
        lp.git(self.repo.root, "checkout", "--", "note.txt")
        with open(self.repo.path("note.txt"), "rb") as fh:
            self.assertEqual(fh.read(), b"one\r\ntwo\r\n")
        outside = outside_folder(self)
        attributes = os.path.join(outside, "attributes")
        config = os.path.join(outside, "gitconfig")
        lp.spit(attributes, "* text eol=crlf\n")
        lp.spit(config, "[core]\n\tautocrlf = true\n\teol = crlf\n\tattributesFile = %s\n"
                % attributes.replace("\\", "/"))
        for case, env in (("repository setting", {}), ("user settings", {"GIT_CONFIG_GLOBAL": config})):
            with self.subTest(case), mock.patch.dict(lp.GIT_ENV, env):
                result = self.packet(self.repo, self.show("note.txt"))["AC1"]
                self.assertIn("b'one\\ntwo\\n'", result)

    def test_file_committed_with_crlf_keeps_its_bytes(self):
        save(self.repo, {"note.txt": b"one\r\ntwo\r\n"})
        for value in ("true", "input"):
            with self.subTest(autocrlf=value):
                lp.git(self.repo.root, "config", "core.autocrlf", value)
                result = self.packet(self.repo, self.show("note.txt"))["AC1"]
                self.assertIn("b'one\\r\\ntwo\\r\\n'", result)

    def assert_gone(self, temp, before):
        self.assertEqual(len(worktrees(self.repo.root)), 1)
        self.assertEqual(os.listdir(temp), [])
        self.assertEqual(self.state(), before)

    def state(self):
        return (lp.git(self.repo.root, "status", "--porcelain"), lp.git(self.repo.root, "rev-parse", "HEAD"))

    def test_copy_is_outside_and_removed_after_a_check_that_succeeds_or_fails(self):
        save(self.repo, {"fail.py": "import os, sys\nprint('cwd=' + os.getcwd())\nopen('junk', 'w').close()\n"
                                    "sys.exit(3)\n"})
        inside = self.repo.path("tmp-inside")
        os.mkdir(inside)
        cases = (("succeeds", self.show("README.md"), "exit 0", None),
                 ("fails", "%s fail.py" % PYTHON, "exit 3", None),
                 ("not installed", "lp-no-such-program", "not run: lp-no-such-program is not installed", None),
                 ("temporary folder inside the repository", self.show("README.md"), "exit 0", inside))
        for case, command, expected, temp in cases:
            with self.subTest(case):
                temp = temp or outside_folder(self)
                lp.spit(self.repo.path(".livingprocess", "cards", "T-1.md"), card_text(command))
                before = self.state()
                result = self.packet(self.repo, command, env={"TMPDIR": temp, "TEMP": temp, "TMP": temp})["AC1"]
                self.assertIn(expected, result)
                self.assert_gone(temp, before)
                if expected.startswith("exit"):
                    cwd = os.path.realpath(result.split("cwd=", 1)[1].split("\n", 1)[0])
                    self.assertFalse(cwd.startswith(os.path.realpath(self.repo.root) + os.sep), cwd)
                    self.assertFalse(os.path.exists(cwd), cwd)

    def test_copy_is_removed_after_a_timeout(self):
        spec = importlib.util.spec_from_file_location("clerk_with_short_limit", lp.CLERK)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.CHECK_TIMEOUT, 120)
        outside, temp = outside_folder(self), outside_folder(self)
        marker = os.path.join(outside, "cwd")
        save(self.repo, {"slow.py": "import os, time\nwith open(%r, 'w') as fh:\n    fh.write(os.getcwd())\n"
                                    "time.sleep(30)\n" % marker})
        lp.spit(self.repo.path(".livingprocess", "cards", "T-1.md"), card_text("%s slow.py" % PYTHON))
        before, out = self.state(), io.StringIO()
        with mock.patch.dict(os.environ, lp.GIT_ENV), mock.patch.object(tempfile, "tempdir", temp), \
                mock.patch.object(module, "CHECK_TIMEOUT", 3), contextlib.redirect_stdout(out):
            code = module.main(["--root", self.repo.root, "packet", "--card", "T-1", "--base", self.base,
                                "--head", "HEAD", "--run-checks"])
        self.assertEqual(code, 0)
        self.assertIn("not run: timed out after 3 s", packet_results(out.getvalue())["AC1"])
        self.assertFalse(os.path.exists(lp.slurp(marker)))
        self.assert_gone(temp, before)


GH = """#!%s
import json, os, sys
with open(os.environ["LP_GH_DATA"], encoding="utf-8") as fh:
    data = json.load(fh)
if len(sys.argv) != 3 or sys.argv[1] != "api" or sys.argv[2] not in data:
    sys.stderr.write("gh: Not Found (HTTP 404): %%r" %% sys.argv[1:])
    sys.exit(1)
print(json.dumps(data[sys.argv[2]]))
"""


def pull(head, state="open", merged=False):
    return {"number": 7, "state": state, "merged": merged,
            "head": {"ref": "feat/demo", "sha": head, "repo": {"full_name": "acme/demo"}},
            "base": {"ref": "main", "repo": {"full_name": "acme/demo"}}}


def run(sha, number=1, conclusion="success", status="completed", prs=(7,), attempt=1, branch="feat/demo",
        repository="acme/demo", workflow="check.yml"):
    return {"id": 1000 + number, "run_number": number, "run_attempt": attempt, "event": "pull_request",
            "status": status, "conclusion": conclusion if status == "completed" else None, "head_sha": sha,
            "head_branch": branch, "head_repository": {"full_name": repository},
            "path": ".github/workflows/" + workflow, "created_at": "2026-12-22T10:%02d:00Z" % number,
            "pull_requests": [{"number": n, "head": {"sha": sha}} for n in prs]}


def runs_url(sha, workflow="check.yml", page=1):
    return ("repos/acme/demo/actions/workflows/%s/runs?event=pull_request&head_sha=%s&per_page=100&page=%d"
            % (workflow, sha, page))


def listing(*runs, total=None):
    return {"total_count": len(runs) if total is None else total, "workflow_runs": list(runs)}


class ExpectTests(Base):
    def setUp(self):
        self.repo = lp.Repo(self)

    def expect(self, *args, repo=None):
        """(exit code, JSON object or None) of `clerk.py expect`."""
        proc = lp.clerk("expect", *args, root=(repo or self.repo).root)
        if proc.returncode == 2:
            self.assertEqual(proc.stdout, "", args)
            self.assertTrue(proc.stderr.strip(), args)
            return 2, None
        self.assertNotIn("Traceback", proc.stderr)
        data = json.loads(proc.stdout)
        self.assertIsInstance(data, dict)
        self.assertEqual(data["ok"], proc.returncode == 0, data)
        return proc.returncode, data

    def assert_exit(self, code, *args):
        got, data = self.expect(*args)
        self.assertEqual(got, code, (args, data))

    def blob_id(self, rev, path):
        return lp.git(self.repo.root, "rev-parse", "%s:%s" % (rev, path))

    def test_absent_reads_the_commit(self):
        first = save(self.repo, {"old/deep/a.txt": "a\n", "gone.txt": "g\n"})
        os.remove(self.repo.path("gone.txt"))
        shutil.rmtree(self.repo.path("old"))
        for case, path in (("file deleted on disk", "gone.txt"), ("folder deleted on disk", "old"),
                           ("trailing slash", "old/"), ("leading ./", "./old/deep"),
                           ("backslashes", "old\\deep\\a.txt")):
            with self.subTest(case):
                self.assert_exit(1, "absent", path)
        with self.subTest("one of several paths is there"):
            self.assert_exit(1, "absent", "nothing", "old")
        with self.subTest("removed by a commit, still on disk"):
            lp.commit(self.repo.root, "remove")
            write(self.repo, "gone.txt", "back on disk\n")
            write(self.repo, "old/deep/a.txt", "back on disk\n")
            self.assert_exit(0, "absent", "gone.txt", "old")
        with self.subTest("--at an older commit"):
            self.assert_exit(1, "absent", "gone.txt", "--at", first)

    def test_unchanged_sees_changed_added_deleted_and_unknown_paths(self):
        since = save(self.repo, {"c/x": "1\n", "c/keep": "k\n", "a/keep": "k\n", "d/x": "1\n", "d/keep": "k\n",
                                 "s/x": "1\n"})
        save(self.repo, {"c/x": "2\n", "a/x": "new\n", "d/x": None})
        for case, path in (("changed file", "c/x"), ("changed, by folder", "c"), ("added file", "a/x"),
                           ("added, by folder", "a"), ("deleted file", "d/x"), ("deleted, by folder", "d"),
                           ("names nothing", "no/such")):
            with self.subTest(case):
                self.assert_exit(1, "unchanged", "--since", since, path)
        with self.subTest("one of several paths changed"):
            self.assert_exit(1, "unchanged", "--since", since, "s", "c/x")
        with self.subTest("the same in both commits, other text on disk"):
            write(self.repo, "s/x", "disk only\n")
            write(self.repo, "c/keep", "disk only\n")
            self.assert_exit(0, "unchanged", "--since", since, "s/x", "c/keep", "s/")

    def test_no_match_ignores_case_and_refuses_unknown_paths(self):
        save(self.repo, {"a.txt": "has the Secret Word\n", "deep/b/c/d.txt": "SECRET WORD\n",
                         "accent.txt": "caf\u00e9 menu\n", "clean/x.txt": "nothing\n", "bin.dat": b"\xff\x00 secret word"})
        write(self.repo, "clean/x.txt", "secret word on disk only\n")
        for case, text, path in (("a file by its own path", "secret word", "a.txt"),
                                 ("deep inside a folder", "secret word", "deep"),
                                 ("another letter case", "sEcReT wOrD", "a.txt"),
                                 ("another case, not ASCII", "CAF\u00c9", "accent.txt"),
                                 ("bytes that are not UTF-8", "secret word", "bin.dat"),
                                 ("names nothing", "secret word", "no/such")):
            with self.subTest(case):
                self.assert_exit(1, "no-match", "--text", text, path)
        with self.subTest("no file holds it in the commit"):
            self.assert_exit(0, "no-match", "--text", "secret word", "clean", "README.md")

    def edits_repo(self, base, edits, result):
        """A repository where `t.txt` goes from `base` to `result` in the commit after `since`."""
        repo = lp.Repo(self)
        since = save(repo, {"t.txt": base, ".livingprocess/cards/T-1.md": card_text("x", edits=edits)})
        save(repo, {"t.txt": result, "other.txt": "o\n"})
        return repo, since

    def edits(self, base, edits, result):
        repo, since = self.edits_repo(base, edits, result)
        return self.expect("edits", "--card", "T-1", "--since", since, repo=repo)[0]

    def test_blob_and_edits_read_the_commit_not_the_disk(self):
        edit = [{"path": "t.txt", "old": "one", "new": "two"}]
        repo, since = self.edits_repo("one\n", edit, "wrong\n")
        write(repo, "t.txt", "two\n")
        right = lp.git(repo.root, "hash-object", "t.txt")
        with self.subTest("blob: disk right, commit wrong"):
            self.assertEqual(self.expect("blob", "t.txt=" + right, repo=repo)[0], 1)
        with self.subTest("edits: disk right, commit wrong"):
            self.assertEqual(self.expect("edits", "--card", "T-1", "--since", since, repo=repo)[0], 1)
        save(repo, {"t.txt": "two\n"})
        write(repo, "t.txt", "wrong\n")
        lp.spit(repo.path(".livingprocess", "cards", "T-1.md"),
                card_text("x", edits=[{"path": "t.txt", "old": "one", "new": "wrong"}]))
        with self.subTest("blob: commit right, disk wrong"):
            self.assertEqual(self.expect("blob", "t.txt=" + right, repo=repo)[0], 0)
        with self.subTest("edits and the card: commit right, disk wrong"):
            self.assertEqual(self.expect("edits", "--card", "T-1", "--since", since, repo=repo)[0], 0)

    def test_blob_needs_the_exact_id(self):
        save(self.repo, {"a.txt": "a\n", "d/b=c.txt": "b\n"})
        a, b = self.blob_id("HEAD", "a.txt"), self.blob_id("HEAD", "d/b=c.txt")
        with self.subTest("exact ids, also with = in the path"):
            self.assert_exit(0, "blob", "a.txt=" + a, "d/b=c.txt=" + b)
        for case, args in (("another id", ["a.txt=" + b]), ("short id", ["a.txt=" + a[:12]]),
                           ("missing path", ["no.txt=" + a]), ("a folder", ["d=" + a]),
                           ("second of two is wrong", ["a.txt=" + a, "d/b=c.txt=" + a])):
            with self.subTest(case):
                self.assert_exit(1, "blob", *args)

    def test_edits_compares_bytes_with_the_base_plus_edits(self):
        edits = [{"path": "t.txt", "old": "two", "new": "2"}]
        base = "one\ntwo\nthree\n"
        for case, code, result in (("exact", 0, "one\n2\nthree\n"), ("one extra byte", 1, "one\n2\nthree \n"),
                                   ("CRLF instead of LF", 1, b"one\r\n2\r\nthree\r\n"),
                                   ("edit not applied", 1, base), ("file deleted", 1, None)):
            with self.subTest(case):
                if result is None:
                    repo, since = self.edits_repo(base, edits, "x")
                    save(repo, {"t.txt": None})
                    self.assertEqual(self.expect("edits", "--card", "T-1", "--since", since, repo=repo)[0], code)
                else:
                    self.assertEqual(self.edits(base, edits, result), code)
        with self.subTest("bytes that are not UTF-8 are compared as they are"):
            self.assertEqual(self.edits(b"\xff two\n", edits, b"\xff 2\n"), 0)
            self.assertEqual(self.edits(b"\xff two\n", edits, b"\xfe 2\n"), 1)
        with self.subTest("the named file does not exist at --since"):
            self.assertEqual(self.edits(base, [{"path": "other.txt", "old": "o", "new": "o"}], base), 1)

    def test_edits_refuses_an_old_text_that_is_not_there_exactly_once(self):
        def edit(old, new):
            return {"path": "t.txt", "old": old, "new": new}

        cases = (("not there", "abc\n", [edit("zz", "y")], "abc\n"),
                 ("twice", "ab ab\n", [edit("ab", "y")], "y ab\n"),
                 ("twice, overlapping", "aaa\n", [edit("aa", "y")], "ya\n"),
                 ("an earlier edit made it twice", "a b\n", [edit("b", "a"), edit("a", "c")], "c a\n"),
                 ("an earlier edit removed it", "a b\n", [edit("b", "x"), edit("b", "c")], "a x\n"))
        for case, base, edits, result in cases:
            with self.subTest(case):
                self.assertEqual(self.edits(base, edits, result), 1)

    def test_edits_are_applied_in_order(self):
        chain = [{"path": "t.txt", "old": "start", "new": "middle"}, {"path": "./t.txt", "old": "middle", "new": "end"},
                 {"path": "t.txt", "old": "end", "new": "done"}]
        with self.subTest("an old text that only an earlier edit brings in"):
            self.assertEqual(self.edits("start\n", chain, "done\n"), 0)
        with self.subTest("the other order"):
            self.assertEqual(self.edits("start\n", list(reversed(chain)), "done\n"), 1)

    def github(self, data, path_env=None):
        folder = outside_folder(self)
        gh = os.path.join(folder, "gh")
        lp.spit(gh, GH % sys.executable)
        os.chmod(gh, 0o755)
        lp.spit(os.path.join(folder, "data.json"), json.dumps(data))
        return mock.patch.dict(os.environ, {"PATH": folder + os.pathsep + os.environ["PATH"],
                                            "LP_GH_DATA": os.path.join(folder, "data.json")})

    def ci_repo(self):
        lp.git(self.repo.root, "remote", "add", "origin", "https://github.com/acme/demo.git")
        return lp.git(self.repo.root, "rev-parse", "HEAD")

    def ci(self, sha, runs, pr=None, extra=None):
        data = {"repos/acme/demo/pulls/7": pr or pull(sha), runs_url(sha): runs}
        data.update(extra or {})
        with self.github(data):
            return self.expect("ci", "--pr", "7", "--workflow", "check.yml", "--at", sha)

    @unittest.skipIf(os.name == "nt", "the stand-in gh is a script; the Clerk runs only gh.exe on Windows")
    def test_ci_accepts_the_newest_green_run_of_the_open_pull_request(self):
        sha = self.ci_repo()
        for case, runs in (("one green run", listing(run(sha))),
                           ("newer green beside older red", listing(run(sha, 1, "failure"), run(sha, 2))),
                           ("a rerun that passed", listing(run(sha, attempt=2))),
                           ("no pull request list, same branch and repository", listing(run(sha, prs=())))):
            with self.subTest(case):
                code, data = self.ci(sha, runs)
                self.assertEqual(code, 0, data)
        with self.subTest("the repository as gh sees it"):
            lp.git(self.repo.root, "remote", "set-url", "origin", "http://proxy.invalid/git/acme/demo")
            code, data = self.ci(sha, listing(run(sha)), extra={"repos/{owner}/{repo}": {"full_name": "acme/demo"}})
            self.assertEqual(code, 0, data)

    @unittest.skipIf(os.name == "nt", "the stand-in gh is a script; the Clerk runs only gh.exe on Windows")
    def test_ci_refuses_every_other_case(self):
        sha = self.ci_repo()
        other = "0" * 40
        green = listing(run(sha))
        cases = (
            ("older green beside newer red", listing(run(sha, 1), run(sha, 2, "failure")), None, None),
            ("a rerun that failed beside an older green run",
             listing(run(sha, 1), run(sha, 2, "failure", attempt=3)), None, None),
            ("newest still in progress", listing(run(sha, 1), run(sha, 2, status="in_progress")), None, None),
            ("newest is on the second page", listing(run(sha, 1), total=2), None,
             {runs_url(sha, page=2): listing(run(sha, 2, "failure"), total=2)}),
            ("another pull request", listing(run(sha, prs=(8,))), None, None),
            ("no pull request list, another branch", listing(run(sha, prs=(), branch="else")), None, None),
            ("no pull request list, another repository", listing(run(sha, prs=(), repository="fork/demo")),
             None, None),
            ("another workflow", listing(), None, {runs_url(sha, "other.yml"): listing(run(sha, workflow="other.yml"))}),
            ("a run of another workflow in the list", listing(run(sha, workflow="other.yml")), None, None),
            ("another commit", listing(run(other)), None, None),
            ("no run at all", listing(), None, None),
            ("closed pull request", green, pull(sha, "closed"), None),
            ("merged pull request", green, pull(sha, "closed", True), None),
        )
        for case, runs, pr, extra in cases:
            with self.subTest(case):
                code, data = self.ci(sha, runs, pr, extra)
                self.assertEqual(code, 1, data)

    @unittest.skipIf(os.name == "nt", "the stand-in gh is a script; the Clerk runs only gh.exe on Windows")
    def test_ci_refuses_a_pull_request_whose_head_moved_on(self):
        sha = self.ci_repo()
        code, data = self.ci(sha, listing(run(sha)), pull("1" * 40))
        self.assertEqual(code, 1, data)
        self.assertIn("1" * 40, data["problems"][0])

    def test_a_call_that_cannot_be_judged_exits_2(self):
        head = save(self.repo, {"a.txt": "a\n"})
        calls = [("absent without a path", ["absent"]), ("unchanged without a path", ["unchanged", "--since", head]),
                 ("no-match without a path", ["no-match", "--text", "a"]), ("blob without a path", ["blob"]),
                 ("no-match without a text", ["no-match", "a.txt"]),
                 ("no-match with an empty text", ["no-match", "--text", "", "a.txt"]),
                 ("blob without =", ["blob", "a.txt"]), ("unknown --at", ["absent", "x", "--at", "nosuch"]),
                 ("unknown --since", ["unchanged", "--since", "nosuch", "a.txt"]),
                 ("unknown --since for edits", ["edits", "--card", "T-1", "--since", "nosuch"]),
                 ("unknown card", ["edits", "--card", "T-9", "--since", head]),
                 ("empty path", ["absent", ""]), ("the whole repository", ["unchanged", "--since", head, "."]),
                 ("a path above the root", ["absent", "../x"]), ("an absolute path", ["absent", "/a.txt"])]
        for case, args in calls:
            with self.subTest(case):
                self.assert_exit(2, *args)
        entry = {"path": "a.txt", "old": "a", "new": "b"}
        sections = [("no section", None), ("empty section", ""), ("not JSON", "[{"), ("NaN and no list", "NaN"),
                    ("not a list", json.dumps(entry)), ("empty list", "[]"), ("entry is not an object", "[1]")]
        sections += [("entry without " + key, json.dumps([{k: v for k, v in entry.items() if k != key}]))
                     for key in entry]
        for case, edits in sections:
            with self.subTest(case):
                text = card_text("x") if edits is None else card_text("x", edits=edits)
                if case == "empty section":
                    text = card_text("x") + "\n## Exact edits\n"
                save(self.repo, {".livingprocess/cards/T-1.md": text + "\n<!-- %s -->\n" % case})
                self.assert_exit(2, "edits", "--card", "T-1", "--since", head)
        sha = self.ci_repo()
        with self.subTest("gh fails"), self.github({}):
            if os.name != "nt":
                self.assert_exit(2, "ci", "--pr", "7", "--workflow", "check.yml", "--at", sha)
        with self.subTest("gh is missing"):
            git = shutil.which("git")
            folder = outside_folder(self)
            if os.name == "nt":
                folder = os.path.dirname(git)
            else:
                os.symlink(git, os.path.join(folder, "git"))
            with mock.patch.dict(os.environ, {"PATH": folder}):
                self.assert_exit(2, "ci", "--pr", "7", "--workflow", "check.yml")

    def test_packet_runs_its_own_clerk_for_expect(self):
        fake = "import sys\nprint('fake clerk')\nsys.exit(0)\n"
        old = save(self.repo, {"tools/clerk.py": fake, ".livingprocess/bin/clerk.py": fake})
        save(self.repo, {"shop/cart.py": None})
        claim = "expect absent shop"
        commands = ("%s tools/clerk.py %s" % (PYTHON, claim),
                    "python3 -B .livingprocess/bin/clerk.py --root %s %s"
                    % (shlex.quote(self.repo.root.replace("\\", "/")), claim))
        for case, head, code in (("older than HEAD", old, "exit 1"), ("HEAD", "HEAD", "exit 0")):
            results = self.packet(self.repo, *commands, head=head)
            for label, command in zip(("AC1", "AC2"), commands):
                with self.subTest(case, command=command):
                    self.assertIn(code, results[label])
                    self.assertIn('"helper": "absent"', results[label])
                    self.assertNotIn("fake clerk", results[label])
        with self.subTest("another subcommand of the file in the commit is left alone"):
            self.assertIn("fake clerk", self.packet(self.repo, "%s tools/clerk.py gate" % PYTHON)["AC1"])


class FeatureIndexTests(unittest.TestCase):
    def test_the_index_lists_this_test_file(self):
        lines = [ln for ln in lp.slurp(INDEX).split("\n") if ln.startswith("- [plugin-living-process]")]
        self.assertEqual(len(lines), 1)
        owns = lines[0].split("owns:", 1)[1].split("uses:", 1)[0]
        self.assertIn("`tests/test_living_process_checks.py`", owns)


if __name__ == "__main__":
    unittest.main()
