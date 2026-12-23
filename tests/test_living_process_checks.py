#!/usr/bin/env python3
"""The Clerk's clean-copy checks, its `expect` helpers and `card lint` (shared/scripts/clerk.py).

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


    def test_expect_is_found_without_regard_to_case(self):
        fake = "print('fake clerk')\n"
        save(self.repo, {"tools/clerk.py": fake, "shop/cart.py": "X = 1\n"})
        commands = ("PYTHON.EXE tools/clerk.py expect absent shop", "python3 tools/Clerk.py expect absent shop",
                    "Python3 -B tools/CLERK.PY expect absent shop")
        results = self.packet(self.repo, *commands)
        for label, command in zip(("AC1", "AC2", "AC3"), commands):
            with self.subTest(command):
                self.assertIn("exit 1", results[label])
                self.assertIn('"helper": "absent"', results[label])
                self.assertNotIn("fake clerk", results[label])

    def test_packet_refuses_an_expect_path_that_loses_its_backslash(self):
        save(self.repo, {"src/a.py": "X = 1\n"})
        call = "python3 .livingprocess/bin/clerk.py expect absent "
        results = self.packet(self.repo, call + "src\\a.py", call + "'src\\a.py'", call + '"src\\a.py"')
        with self.subTest("unquoted"):
            self.assertIn("not run", results["AC1"])
            self.assertIn("quote the path or write it with `/`", results["AC1"])
        for label in ("AC2", "AC3"):
            with self.subTest("quoted", label=label):
                self.assertIn("exit 1", results[label])


def py(program):
    """A card command that runs `program` with this interpreter."""
    return "%s -c %s" % (PYTHON, shlex.quote(program))


FAILS = py("raise SystemExit(1)")
PASSES = py("pass")


def lint_text(*criteria, edits=None, header="", cid="T-1"):
    """A card whose criteria are `criteria`: a command, (command, text after it) or a whole line starting `- `."""
    lines = []
    for i, item in enumerate(criteria, 1):
        if isinstance(item, str) and item.startswith("- "):
            lines.append(item + "\n")
            continue
        command, after = item if isinstance(item, tuple) else (item, "")
        lines.append("- AC%d claim %d - check: `%s` %s[confirmed: owner, 2026-12-22]\n" % (i, i, command, after))
    text = card_text("x", edits=edits).replace("- AC1 claim 1 - check: `x` [confirmed: owner, 2026-12-22]\n",
                                                "".join(lines))
    return text.replace("card: T-1\n", "card: %s\n%s" % (cid, header))


class LintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The Clerk as a module: the many lint calls below need not start Python each time.
        spec = importlib.util.spec_from_file_location("clerk_for_lint", lp.CLERK)
        cls.clerk = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.clerk)

    def setUp(self):
        self.repo = lp.Repo(self)

    def card(self, action, path, *args):
        """(exit code, JSON object) of `clerk.py card <action>` run in this process."""
        out = io.StringIO()
        with mock.patch.dict(os.environ, lp.GIT_ENV), contextlib.redirect_stdout(out):
            code = self.clerk.main(["--root", self.repo.root, "card", action, path, *args])
        return code, json.loads(out.getvalue())

    def put(self, text, cid="T-1"):
        path = self.repo.path(".livingprocess", "cards", cid + ".md")
        lp.spit(path, text)
        return path

    def lint(self, *criteria, edits=None, header="", args=(), cid="T-1"):
        """The JSON object of `card lint` on a card that is not committed; its exit code matches `ok`."""
        path = self.put(lint_text(*criteria, edits=edits, header=header, cid=cid), cid)
        return self.run_lint(path, *args)

    def run_lint(self, path, *args):
        code, out = self.card("lint", path, *args)
        self.assertEqual(sorted(out), ["card", "errors", "ok", "warnings"])
        self.assertEqual((code, out["ok"]), (1, False) if out["errors"] else (0, True), out)
        return out

    def assert_found(self, entries, *needles, label="AC1"):
        """One entry of `label` per needle, and no other entry."""
        self.assertEqual(len(entries), len(needles), entries)
        for entry, needle in zip(entries, needles):
            self.assertTrue(entry.startswith(label + ": "), entry)
            self.assertIn(needle, entry)

    def test_criterion_without_one_command(self):
        marker = os.path.join(outside_folder(self), "ran")
        touch = py("open(%r, 'w')" % marker.replace("\\", "/"))
        cases = (("no check", "- AC1 claim [confirmed: owner, 2026-12-22]", "no command"),
                 ("no backticks", "- AC1 claim - check: run the tests", "no command"),
                 ("empty backticks", "- AC1 claim - check: ``", "backtick"),
                 ("only spaces", "- AC1 claim - check: `  `", "no command"),
                 ("two places", "- AC1 claim - check: `%s` then check: `%s`" % (touch, touch), "two places"),
                 ("marked in the claim too", "- AC1 the `check:` word - check: `%s`" % touch, "two places"))
        for case, line, needle in cases:
            with self.subTest(case):
                errors = self.lint(line)["errors"]
                self.assertTrue(errors and all(e.startswith("AC1: ") for e in errors), errors)
                self.assertIn(needle, " ".join(errors))
                self.assertFalse(os.path.exists(marker), "the command ran")
        with self.subTest("`check:` inside the command is no second place"):
            self.assertEqual(self.lint(py("raise SystemExit('check:')"))["errors"], [])
        with self.subTest("a card without a criterion"):
            text = lint_text("- ").replace("- \n", "")
            self.assert_found(self.run_lint(self.put(text))["errors"], "no acceptance criterion", label="card")

    def test_unparsable_command_and_inner_backtick(self):
        cases = (("unclosed single quote", "grep 'abc README.md", "does not parse"),
                 ("unclosed double quote", 'grep "abc README.md', "does not parse"),
                 ("backtick in quotes", "grep 'a`b' README.md", "backtick"),
                 ("backticks around a word", "echo `date` x", "backtick"),
                 ("double backtick span", "`grep a`b README.md`", "backtick"))
        for case, command, needle in cases:
            with self.subTest(case):
                errors = self.lint(command)["errors"]
                self.assertTrue(errors and all(e.startswith("AC1: ") for e in errors), errors)
                self.assertIn(needle, " ".join(errors))

    def test_placeholders(self):
        for case, command, names in (
                ("an argument", "git clone <clone>", ["<clone>"]),
                ("with a hyphen", "gh pr checks <LivingOS-pr-url>", ["<LivingOS-pr-url>"]),
                ("in quotes", "grep '<pr-url>' README.md", ["<pr-url>"]),
                ("inside a python program", py("open('<clone>/x')"), ["<clone>"]),
                ("an HTML tag", "grep '<div>' README.md", ["<div>"])):
            with self.subTest(case):
                errors = self.lint(command)["errors"]
                self.assertEqual(len(errors), 1, errors)
                for name in names:
                    self.assertIn("placeholder " + name, errors[0])
        with self.subTest("two commands of one line"):
            command = "gh pr checks <one-pr-url> && gh pr checks <two-pr-url>"
            self.assert_found(self.lint(command)["errors"], "<one-pr-url>, <two-pr-url>", "needs a shell (&&)")
        for case, program in (("a comparison", "a, b = 1, 2; raise SystemExit(a < b)"),
                              ("a comparison of both sides", "raise SystemExit(1 < 2 > 0)"),
                              ("a regex group", "import re; re.match('(?P<name>x)', 'y').group()"),
                              ("a group reference", "import re; raise SystemExit(re.sub('(?P<n>a)', r'\\g<n>', 'a'))")):
            with self.subTest(case):
                self.assertEqual(self.lint(py(program))["errors"], [])

    def test_shell_words(self):
        marker = os.path.join(outside_folder(self), "ran")
        touch = py("open(%r, 'w')" % marker.replace("\\", "/"))
        for case, tail, operator in (
                ("and", " && true", "&&"), ("or", " || true", "||"), ("pipe", " | cat", "|"),
                ("to a file", " > out", ">"), ("from a file", " < in", "<"), ("background", " &", "&"),
                ("semicolon", " ; true", ";"), ("attached and", " a&&b", "&&"), ("to null", " >/dev/null", ">"),
                ("error output", " 2>&1", ">&"), ("attached semicolon", " x;", ";"),
                ("after quotes", " 'a'|cat", "|")):
            with self.subTest(case):
                self.assert_found(self.lint(touch + tail)["errors"], "needs a shell (%s)" % operator)
                self.assertFalse(os.path.exists(marker), "the command ran")
        for case, tail in (("single quotes", " 'a && b | c > d ; e'"), ("double quotes", ' "a || b < c & d"'),
                           ("escaped", " \\; \\|"), ("inside a word", " x'>'y")):
            with self.subTest(case):
                self.assertEqual(self.lint(FAILS + tail)["errors"], [])

    def test_script_without_interpreter(self):
        for case, command in (("extensionless", ".github/verification/verify check"),
                              ("python file", "tools/x.py"), ("leading ./", "./run"), ("bare name", "x.py"),
                              ("shell script", "tools/x.sh a"), ("the Clerk", "bin/clerk.py expect absent x")):
            with self.subTest(case):
                self.assert_found(self.lint(command)["errors"], "without its interpreter")
        save(self.repo, {"tools/x.py": "raise SystemExit(1)\n"})
        for case, command in (("with an interpreter", "%s tools/x.py" % PYTHON), ("on the path", "git no-such"),
                              ("a program by its full path", FAILS)):
            with self.subTest(case):
                self.assertEqual(self.lint(command)["errors"], [])

    def test_program_that_does_not_compile(self):
        for case, command in (("syntax error", py("if x print(1)")), ("indentation", py(" x = 1")),
                              ("after a flag", "python3 -B -c 'def f('"), ("joined flags", "python3 -Ic '1 +'"),
                              ("attached to -c", "python3 '-c1 +'")):
            with self.subTest(case):
                self.assert_found(self.lint(command)["errors"], "does not compile")
        with self.subTest("a script's own -c is not a program"):
            save(self.repo, {"s.py": "raise SystemExit(1)\n"})
            self.assertEqual(self.lint("%s s.py -c '1 +'" % PYTHON)["errors"], [])

    def test_command_that_cannot_run_on_the_base(self):
        with self.subTest("not installed"):
            self.assert_found(self.lint("lp-no-such-program x")["errors"],
                              "cannot run on the base: lp-no-such-program is not installed")
        with self.subTest("over the time limit"):
            with mock.patch.object(self.clerk, "CHECK_TIMEOUT", 1):
                errors = self.lint(py("import time; time.sleep(30)"))["errors"]
            self.assert_found(errors, "cannot run on the base: timed out after 1 s")
        with self.subTest("a failing command is the expected state"):
            self.assertEqual(self.lint("%s no-such-file.py" % PYTHON)["errors"], [])

    def test_expect_usage_error(self):
        clerk = "python3 .livingprocess/bin/clerk.py expect "
        for case, call in (("no path", "absent"), ("unknown helper", "nothing x"),
                           ("unknown revision", "unchanged --since nosuch README.md"),
                           ("no Exact edits", "edits --card T-1 --since HEAD")):
            with self.subTest(case):
                self.assert_found(self.lint(clerk + call)["errors"], "usage error of the expect call")
        with self.subTest("a claim that is false is no usage error"):
            self.assertEqual(self.lint(clerk + "absent README.md")["errors"], [])

    def test_expect_path_that_loses_its_backslash(self):
        call = "python3 .livingprocess/bin/clerk.py expect absent "
        self.assert_found(self.lint(call + "shop\\cart.py")["errors"], "quote the path or write it with `/`")
        for path in ("'shop\\cart.py'", '"shop\\cart.py"', "shop/cart.py"):
            with self.subTest(path):
                self.assertEqual(self.lint(call + path)["errors"], [])

    def test_passing_on_the_base_needs_the_keeps_tag(self):
        with self.subTest("no tag"):
            self.assert_found(self.lint(PASSES)["errors"], "already passes on the base")
        with self.subTest("the tag only named in the claim"):
            line = "- AC1 without `[keeps]` - check: `%s` [confirmed: owner, 2026-12-22]" % PASSES
            self.assert_found(self.lint(line)["errors"], "already passes on the base")
        with self.subTest("tagged"):
            self.assertEqual(self.lint((PASSES, "[keeps] "))["errors"], [])
        with self.subTest("one command of two criteria, one tagged"):
            self.assert_found(self.lint((PASSES, "[keeps] "), PASSES)["errors"], "already passes", label="AC2")
        old = lp.git(self.repo.root, "rev-parse", "HEAD")
        save(self.repo, {"built.txt": "x\n"})
        write(self.repo, "disk.txt", "x\n")
        exists = "git cat-file -e HEAD:built.txt"
        with self.subTest("--base HEAD"):
            self.assert_found(self.lint(exists)["errors"], "already passes on the base")
        with self.subTest("--base older commit"):
            self.assertEqual(self.lint(exists, args=("--base", old))["errors"], [])
        with self.subTest("a file only on disk is not in the base"):
            self.assertEqual(self.lint(py("open('disk.txt')"))["errors"], [])

    def test_keeps_check_must_pass_on_the_base(self):
        with self.subTest("fails"):
            self.assert_found(self.lint((FAILS, "[keeps] "))["errors"], "tagged [keeps] but fails on the base")
        old = lp.git(self.repo.root, "rev-parse", "HEAD")
        save(self.repo, {"built.txt": "x\n"})
        exists = ("git cat-file -e HEAD:built.txt", "[keeps] ")
        with self.subTest("--base HEAD"):
            self.assertEqual(self.lint(exists)["errors"], [])
        with self.subTest("--base older commit"):
            self.assert_found(self.lint(exists, args=("--base", old))["errors"], "fails on the base")
        os.remove(self.repo.path("built.txt"))
        with self.subTest("deleted on disk, still in the base"):
            self.assertEqual(self.lint((py("open('built.txt')"), "[keeps] "))["errors"], [])

    def test_exact_edits_must_match_once(self):
        save(self.repo, {"t.txt": "one two two\n"})
        write(self.repo, "t.txt", "three\n")

        def edit(old, new, path="t.txt"):
            return {"path": path, "old": old, "new": new}

        cases = (("not there", [edit("three", "x")], "exactly once"), ("twice", [edit("two", "x")], "exactly once"),
                 ("an earlier edit made it twice", [edit("one", "three"), edit("three", "two"),
                                                    edit("two", "x")], "exactly once"),
                 ("an earlier edit removed it", [edit("one", "x"), edit("one", "y")], "exactly once"),
                 ("no such file", [edit("a", "b", "no.txt")], "not a file"), ("empty list", [], "at least one"),
                 ("not JSON", "[{", "not valid JSON"), ("no block", "", "not valid JSON"))
        for case, edits, needle in cases:
            with self.subTest(case):
                self.assert_found(self.lint(FAILS, edits=edits)["errors"], needle, label="card")
        with self.subTest("an old text that an earlier edit brings in"):
            out = self.lint((FAILS, "[keeps] "), edits=[edit("one", "new"), edit("new", "x")])
            self.assertNotIn("card:", " ".join(out["errors"]))

    def edits_call(self, since=None):
        return "python3 .livingprocess/bin/clerk.py expect edits --card T-1 --since %s" % (since or self.repo.base)

    def test_expect_check_that_fails_after_the_edits(self):
        edits = [{"path": "shop/cart.py", "old": "X = 1", "new": "X = 2"}]
        with self.subTest("the helper asks for more than the edits give"):
            out = self.lint("python3 x/clerk.py expect absent shop", edits=edits)
            self.assert_found(out["errors"], "expect check still fails after the exact edits")
        with self.subTest("the edits make it hold"):
            self.assertEqual(self.lint(self.edits_call(), edits=edits)["errors"], [])

    def test_other_check_that_fails_after_the_edits_warns(self):
        edits = [{"path": "shop/cart.py", "old": "X = 1", "new": "X = 2"}]
        out = self.lint("git grep -q 'X = 3' HEAD -- shop", edits=edits)
        self.assertEqual(out["errors"], [])
        self.assert_found(out["warnings"], "fails after the exact edits (exit 1)")
        with self.subTest("a check that passes then"):
            out = self.lint("git grep -q 'X = 2' HEAD -- shop", edits=edits)
            self.assertEqual((out["errors"], out["warnings"]), ([], []))

    def state(self):
        root = self.repo.root
        files = {}
        for folder, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d != ".git"]
            for name in names:
                with open(os.path.join(folder, name), "rb") as fh:
                    files[os.path.relpath(os.path.join(folder, name), root)] = fh.read()
        with open(os.path.join(root, ".git", "index"), "rb") as fh:
            index = fh.read()
        return (files, index, lp.git(root, "show-ref"), lp.git(root, "symbolic-ref", "HEAD"), len(worktrees(root)))

    def test_dry_build_leaves_the_repository_alone(self):
        since = save(self.repo, {"crlf.txt": b"a\r\nb\r\n"})
        write(self.repo, "shop/cart.py", "uncommitted\n")
        write(self.repo, "staged.txt", "staged\n")
        lp.git(self.repo.root, "add", "staged.txt")
        lp.git(self.repo.root, "config", "core.autocrlf", "true")
        edits = [{"path": "shop/cart.py", "old": "X = 1", "new": "X = 2"},
                 {"path": "crlf.txt", "old": "a\r\n", "new": "c\r\n"}]
        bytes_check = py("raise SystemExit(open('crlf.txt', 'rb').read() != b'c\\r\\nb\\r\\n')")
        path = self.put(lint_text(self.edits_call(since), bytes_check, edits=edits))
        before = self.state()
        out = self.run_lint(path)
        self.assertEqual(out["errors"], [])
        self.assertNotIn("after the exact edits", " ".join(out["warnings"]))
        self.assertEqual(self.state(), before)

    def test_an_uncommitted_card_can_use_expect_edits(self):
        edits = [{"path": "shop/cart.py", "old": "X = 1", "new": "X = 2"}]
        for case in ("never committed", "committed with other edits"):
            with self.subTest(case):
                out = self.lint(self.edits_call(), edits=edits)
                self.assertEqual((out["errors"], out["warnings"]), ([], []))
            save(self.repo, {".livingprocess/cards/T-1.md": lint_text(PASSES) + "<!-- %s -->\n" % case})
        with self.subTest("a card outside the cards folder"):
            path = os.path.join(outside_folder(self), "draft.md")
            lp.spit(path, lint_text(self.edits_call(), edits=edits))
            self.assertEqual(self.run_lint(path)["errors"], [])

    def assert_warns(self, needle, *commands, tag=""):
        """One card with a criterion per command: each command gets a warning that holds `needle`."""
        out = self.lint(*[(command, tag) for command in commands])
        self.assertEqual(out["errors"], [])
        for i, command in enumerate(commands, 1):
            with self.subTest(command):
                self.assertTrue(any(w.startswith("AC%d: " % i) and needle in w for w in out["warnings"]), out)

    def test_warns_on_reading_the_disk(self):
        calls = ("open('README.md')", "__import__('pathlib').Path('x').read_text()",
                 "__import__('pathlib').Path('x').read_bytes()", "__import__('pathlib').Path('x').exists()")
        self.assert_warns("reads files on disk", *[py(call + "; raise SystemExit(1)") for call in calls])
        with self.subTest("urlopen is not open"):
            self.assertEqual(self.lint(py("urlopen = 1; raise SystemExit('urlopen(x)')"))["warnings"], [])

    def test_warns_on_git_commands_that_read_the_disk(self):
        self.assert_warns("git grep names no commit", "git grep -q nothing", "git grep -q nothing shop",
                          "git grep -q nothing -- README.md", "git grep -q -e HEAD",
                          "git grep -q --cached nothing HEAD", "git -C . grep -q nothing")
        write(self.repo, "README.md", "changed\n")
        self.assert_warns("fewer than two commits", "git diff --exit-code", "git diff --exit-code HEAD",
                          "git diff --exit-code HEAD -- shop", "git diff --exit-code HEAD README.md",
                          "git diff --exit-code --cached HEAD", tag="[keeps] ")

    def test_no_warning_for_git_commands_that_name_their_commits(self):
        save(self.repo, {"a.txt": "a\n"})
        base = self.repo.base
        commands = ("git grep -q x HEAD", "git grep -q -e x HEAD -- shop", "git grep -q -C 1 x %s" % base,
                    "git diff --exit-code %s HEAD" % base, "git diff --exit-code %s..HEAD" % base,
                    "git diff --exit-code %s...HEAD" % base, "git diff --exit-code %s.." % base)
        warnings = self.lint(*commands)["warnings"]
        for i, command in enumerate(commands, 1):
            with self.subTest(command):
                self.assertEqual([w for w in warnings if w.startswith("AC%d: " % i)], [])

    def test_warns_on_any_all_and_substring_tests(self):
        for needle, programs in (("any() or all()", ("any([0])", "all([1])")),
                                 ("substring", ("t = 'a'; 'x' in t", "t = 'a'; 'a' not in t",
                                                "t = 'a'; f'{t}' in t"))):
            self.assert_warns(needle, *[py(program + "; raise SystemExit(1)") for program in programs])
        cases = (("membership in a list", "'x' in ['x']"), ("a name, not a text", "x = 1; x in [1]"),
                 ("a loop", "[c for c in 'ab']"), ("a longer name", "def anyof(): pass\nanyof()"))
        warnings = self.lint(*[py(program + "\nraise SystemExit(1)") for _, program in cases])["warnings"]
        for i, (case, _) in enumerate(cases, 1):
            with self.subTest(case):
                self.assertEqual([w for w in warnings if w.startswith("AC%d: " % i)], [])

    def test_warns_on_results_that_change_without_a_commit(self):
        self.assert_warns("change without a commit", "git rev-parse --verify origin/main",
                          py("import subprocess; subprocess.run(['gh', 'x']); raise SystemExit(1)"))
        with self.subTest("gh itself"):  # it may not be installed here, which is an error of its own
            self.assertIn("change without a commit", " ".join(self.lint("gh --no-such-flag")["warnings"]))

    def card_with_files(self, cid, files, note="", supersedes=None):
        header = "files: %s\n" % files + ("supersedes: %s\n" % supersedes if supersedes else "")
        text = lint_text(FAILS, header=header, cid=cid).replace("## Goal\n", "## Goal\n%s\n" % note)
        return self.put(text, cid)

    def shared(self, path, *args):
        out = self.run_lint(path, *args)
        self.assertEqual(out["errors"], [])
        return out["warnings"]

    def test_warns_when_two_live_cards_share_a_file(self):
        save(self.repo, {"src/a.py": "a\n"})
        old = lp.git(self.repo.root, "rev-parse", "HEAD")
        for case, mine, theirs in (("the same path", "src/a.py", "src/b.py, src/a.py"),
                                   ("their glob", "src/a.py", "src/*.py"), ("my glob", "src/*.py", "src/a.py"),
                                   ("a glob and a file not there yet", "src/**", "src/new/x.py"),
                                   ("two globs with a common file", "src/a*", "*/a.py")):
            with self.subTest(case):
                self.card_with_files("T-2", theirs)
                found = self.shared(self.card_with_files("T-1", mine))
                self.assertEqual(len(found), 1, found)
                self.assertTrue(found[0].startswith("card: card T-2 also lists "), found)
        with self.subTest("a longer id is not the other card's id"):
            self.card_with_files("T-2", "src/a.py")
            self.assertEqual(len(self.shared(self.card_with_files("T-1", "src/a.py", "After T-2-v2."))), 1)
        lp.commit(self.repo.root, "cards")
        path = self.card_with_files("T-1", "src/a.py")
        with self.subTest("committed before the base"):
            self.assertEqual(self.shared(path), [])
        with self.subTest("committed since --base"):
            self.assertEqual(len(self.shared(path, "--base", old)), 1)
        with self.subTest("no common file"):
            self.card_with_files("T-3", "src/other.py")
            self.assertEqual(self.shared(self.card_with_files("T-1", "shop/cart.py")), [])

    def test_no_shared_file_warning_when_named_or_superseded(self):
        for case, mine, theirs in (("this card names it", "Built after T-2.", ""),
                                   ("it names this card", "", "Built after T-1."),
                                   ("named by its file", "See cards/T-2.md", "")):
            with self.subTest(case):
                self.card_with_files("T-2", "src/a.py", theirs)
                self.assertEqual(self.shared(self.card_with_files("T-1", "src/a.py", mine)), [])
        with self.subTest("superseded by another card"):
            self.card_with_files("T-2", "src/a.py")
            self.card_with_files("T-3", "other.py", supersedes="T-2")
            self.assertEqual(self.shared(self.card_with_files("T-1", "src/a.py")), [])
        os.remove(self.repo.path(".livingprocess", "cards", "T-3.md"))
        with self.subTest("superseded by the card being linted, also through a chain"):
            self.card_with_files("T-0", "src/a.py")
            self.card_with_files("T-2", "src/a.py", supersedes="T-0")
            self.assertEqual(self.shared(self.card_with_files("T-1", "src/a.py", supersedes="T-2")), [])

    def freeze(self, *criteria, header="plan: doc/plan-1.md\n", args=()):
        path = self.put(lint_text(*criteria, header=header))
        code, out = self.card("freeze", path, *args)
        return code, out, os.path.isfile(path[:-3] + ".lock")

    def test_freeze_refuses_a_plan_card_with_a_lint_error(self):
        for case, command, needle in (("static", FAILS + " | cat", "needs a shell"),
                                      ("passes on the base", PASSES, "already passes on the base")):
            with self.subTest(case):
                code, out, locked = self.freeze(command)
                self.assertEqual((code, out["ok"], locked), (1, False, False), out)
                self.assert_found(out["errors"], needle)
        old = lp.git(self.repo.root, "rev-parse", "HEAD")
        save(self.repo, {"built.txt": "x\n"})
        exists = "git cat-file -e HEAD:built.txt"
        with self.subTest("--base HEAD by default"):
            self.assertEqual(self.freeze(exists)[::2], (1, False))
        with self.subTest("--base older commit"):
            self.assertEqual(self.freeze(exists, args=("--base", old))[::2], (0, True))
        with self.subTest("an already frozen card is not linted again"):
            code, out, _ = self.freeze(exists)
            self.assertEqual((code, out["ok"]), (0, True), out)
        with self.subTest("a plan card outside a git repository"):
            folder = outside_folder(self)
            path = os.path.join(folder, "T-1.md")
            lp.spit(path, lint_text(FAILS, header="plan: doc/plan-1.md\n"))
            proc = lp.clerk("card", "freeze", path, root=folder)
            self.assertEqual(proc.returncode, 2, proc.stdout)
            self.assertIn("not in a git repository", proc.stderr)
            self.assertFalse(os.path.exists(os.path.join(folder, "T-1.lock")))

    def test_freeze_accepts_warnings(self):
        code, out, locked = self.freeze("git grep -q nothing")
        self.assertEqual((code, out["ok"], locked), (0, True, True), out)
        self.assertIn("AC1: git grep names no commit", " ".join(out["warnings"]))

    def test_freeze_without_a_plan_runs_nothing(self):
        marker = os.path.join(outside_folder(self), "ran")
        touch = py("open(%r, 'w')" % marker.replace("\\", "/"))
        code, out, locked = self.freeze(touch, "tools/x.py | cat", header="")
        self.assertEqual((code, out["ok"], locked), (0, True, True), out)
        self.assertFalse(os.path.exists(marker), "a command ran")

    def test_a_correct_card_has_no_error_and_no_warning(self):
        save(self.repo, {"keep.py": "raise SystemExit(0)\n"})
        edits = [{"path": "shop/cart.py", "old": "X = 1", "new": "X = 2"}]
        path = self.put(lint_text("git grep -q 'X = 2' HEAD -- shop", ("%s keep.py" % PYTHON, "[keeps] "),
                                  self.edits_call(), edits=edits, header="plan: doc/plan-1.md\n"))
        code, out = lp.clerk_json("card", "lint", path, root=self.repo.root)  # as a command
        self.assertEqual((code, out), (0, {"ok": True, "card": "T-1", "errors": [], "warnings": []}))


class FeatureIndexTests(unittest.TestCase):
    def test_the_index_lists_this_test_file(self):
        lines = [ln for ln in lp.slurp(INDEX).split("\n") if ln.startswith("- [plugin-living-process]")]
        self.assertEqual(len(lines), 1)
        owns = lines[0].split("owns:", 1)[1].split("uses:", 1)[0]
        self.assertIn("`tests/test_living_process_checks.py`", owns)


if __name__ == "__main__":
    unittest.main()
