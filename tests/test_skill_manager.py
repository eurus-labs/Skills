#!/usr/bin/env python3
"""tools/skill_manager.py must run only real cases, only for its own page, and ask the grading on the page.

The server starts commands on the user's machine from a browser, so the tests pin what a request
can and cannot do: no token or another Host is refused, unknown cases and odd options are refused,
one run at a time, `--trust-plugin` never appears. They also drive a whole run through the API with
the runners replaced, so nothing is billed and no agent runs.

    python3 tests/test_skill_manager.py
"""

import http.client
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import skill_manager as ebs  # noqa: E402
import results_guard  # noqa: E402
import test_build_catalog as fixture  # noqa: E402

RESULTS_BEFORE = results_guard.snapshot()


def tearDownModule():
    """No test of this module may leave run results in the real checkout (see tests/results_guard.py)."""
    results_guard.check(RESULTS_BEFORE)

REAL_WHICH = shutil.which


def on_path(*tools):
    return lambda name: ("/usr/bin/%s" % name) if name in tools else REAL_WHICH(name)


class Server(unittest.TestCase):
    def setUp(self):
        self.server, self.url = ebs.serve(0, token="t0k3n")
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, body=None, token="t0k3n", host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Host": host or "127.0.0.1:%d" % self.port, "Content-Type": "application/json"}
        if token is not None:
            headers["X-Board-Token"] = token
        conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
        res = conn.getresponse()
        data = res.read()
        conn.close()
        try:
            return res.status, json.loads(data)
        except ValueError:
            return res.status, data.decode("utf-8")

    def wait_for(self, predicate, timeout=10):
        deadline = time.time() + timeout
        while time.time() < deadline:
            _, job = self.request("GET", "/api/job")
            if predicate(job):
                return job
            time.sleep(0.05)
        self.fail("timed out; last job state: %r" % job)


class Access(Server):
    def test_the_page_needs_the_token_in_its_url(self):
        self.assertEqual(self.request("GET", "/", token=None)[0], 403)
        status, page = self.request("GET", "/?token=t0k3n", token=None)
        self.assertEqual(status, 200)
        self.assertRegex(page, r'const SERVER = \{"token": "t0k3n", "signature": "[0-9a-f]{40}"\};')
        self.assertIn('data-view="run"', page)
        self.assertIn('"hosts": [{"id": "copilot"', page, "the page draws its hosts from the server's list")

    def test_the_server_and_the_page_read_one_host_list(self):
        self.assertEqual(ebs.HOSTS, {h["id"]: h["exe"] for h in ebs.board.HOSTS})
        self.assertEqual(self.request("GET", "/api/state")[1]["hosts"], ebs.board.HOSTS)

    def test_the_api_needs_the_token_header(self):
        self.assertEqual(self.request("GET", "/api/job", token=None)[0], 403)
        self.assertEqual(self.request("GET", "/api/job", token="wrong")[0], 403)
        self.assertEqual(self.request("GET", "/api/job")[0], 200)

    def test_another_host_name_is_refused(self):
        # A page on another site that rebinds its DNS name to 127.0.0.1 still sends its own Host.
        self.assertEqual(self.request("GET", "/api/job", host="evil.example:%d" % self.port)[0], 403)
        self.assertEqual(self.request("GET", "/api/job", host="localhost:%d" % self.port)[0], 200)

    def test_only_real_cases_and_sane_options_run(self):
        with patch("shutil.which", side_effect=on_path("copilot", "claude")):
            bad = [
                {"plugin": "verification", "case": "no-such-case", "host": "copilot"},
                {"plugin": "../../etc", "case": "passwd", "host": "copilot"},
                {"plugin": "verification", "case": "none-implement-feature", "host": "bash"},
                {"plugin": "verification", "case": "none-implement-feature", "host": "copilot", "model": "x; rm -rf /"},
                {"plugin": "verification", "case": "none-implement-feature", "host": "copilot", "effort": "huge"},
                {"plugin": "verification", "case": "none-implement-feature", "host": "claude", "max_cost_usd": 500},
            ]
            for body in bad:
                status, data = self.request("POST", "/api/run", body)
                self.assertEqual(status, 400, (body, data))

    def test_a_missing_runner_is_reported(self):
        with patch("shutil.which", side_effect=lambda name: None if name == "copilot" else REAL_WHICH(name)):
            status, data = self.request("POST", "/api/run",
                                        {"plugin": "verification", "case": "none-implement-feature", "host": "copilot"})
        self.assertEqual(status, 400)
        self.assertIn("not on PATH", data["error"])


class LiveResults(Server):
    def make_repo(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        return tmp

    def write_result(self, repo, stamp, text='{"schemaVersion": 1, "cases": []}'):
        folder = os.path.join(repo, "plugins", "verification", "evals", "results", stamp)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "aggregate-result.json")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def pointed_at(self, repo):
        """Make the server list result files under `repo` instead of the real checkout."""
        real = ebs.board.result_files
        for patcher in (patch.object(ebs.board, "result_files", lambda r=None: real(repo)), patch.object(ebs, "REPO", repo)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_signature_needs_the_token(self):
        self.assertEqual(self.request("GET", "/api/results", token=None)[0], 403)
        self.assertEqual(self.request("GET", "/api/results", token="wrong")[0], 403)
        status, data = self.request("GET", "/api/results")
        self.assertEqual(status, 200)
        self.assertRegex(data["signature"], r"^[0-9a-f]{40}$")
        self.assertIsInstance(data["count"], int)

    def test_the_signature_follows_the_result_files(self):
        repo = self.make_repo()
        self.pointed_at(repo)
        empty = self.request("GET", "/api/results")[1]
        self.assertEqual(empty["count"], 0)
        self.assertEqual(self.request("GET", "/api/results")[1], empty, "stable across calls")
        first = self.write_result(repo, "20260101-000000")
        one = self.request("GET", "/api/results")[1]
        self.assertEqual(one["count"], 1)
        self.assertNotEqual(one["signature"], empty["signature"], "a new result folder changes it")
        self.assertEqual(self.request("GET", "/api/results")[1], one)
        with open(first, "w", encoding="utf-8") as fh:
            fh.write('{"schemaVersion": 1, "cases": [], "note": "rewritten, longer"}')
        rewritten = self.request("GET", "/api/results")[1]
        self.assertEqual(rewritten["count"], 1)
        self.assertNotEqual(rewritten["signature"], one["signature"], "a rewritten file changes it")
        stat = os.stat(first)
        os.utime(first, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5000000000))
        self.assertNotEqual(self.request("GET", "/api/results")[1]["signature"], rewritten["signature"],
                            "a new mtime alone changes it")
        self.write_result(repo, "20260102-000000")
        self.assertEqual(self.request("GET", "/api/results")[1]["count"], 2)

    def test_the_signature_covers_the_archive_folder(self):
        repo = self.make_repo()
        self.write_result(repo, "20260101-000000")
        before = ebs.results_signature(repo)
        folder = os.path.join(repo, "plugins", "verification", "evals", "archive", "20260102-000000")
        os.makedirs(folder)
        with open(os.path.join(folder, "aggregate-result.json"), "w", encoding="utf-8") as fh:
            fh.write('{"schemaVersion": 1, "cases": []}')
        after = ebs.results_signature(repo)
        self.assertEqual((before[1], after[1]), (1, 2), "an archived run is counted")
        self.assertNotEqual(before[0], after[0], "archiving a run changes the signature")

    def test_a_file_that_vanishes_before_its_stat_is_left_out(self):
        repo = self.make_repo()
        keep = self.write_result(repo, "20260101-000000")
        gone = os.path.join(repo, "plugins", "verification", "evals", "results", "20260102-000000", "aggregate-result.json")
        with patch.object(ebs.board, "result_files", lambda r=None: [keep, gone]):
            signature, count = ebs.results_signature(repo)
        self.assertEqual(count, 1)
        self.assertRegex(signature, r"^[0-9a-f]{40}$")

    def test_a_half_written_result_changes_the_signature_and_breaks_nothing(self):
        repo = self.make_repo()
        self.pointed_at(repo)
        before = self.request("GET", "/api/results")[1]["signature"]
        self.write_result(repo, "20260101-000000", '{"schemaVersion": 1, "cases": [')
        status, after = self.request("GET", "/api/results")
        self.assertEqual(status, 200)
        self.assertNotEqual(after["signature"], before)
        self.assertEqual(after["count"], 1)
        with patch("sys.stderr", new_callable=io.StringIO), patch("sys.stdout", new_callable=io.StringIO):
            status, data = self.request("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(data["results"], {}, "the bad file is skipped as before")

    def test_the_page_carries_the_first_signature(self):
        signature = self.request("GET", "/api/results")[1]["signature"]
        _, page = self.request("GET", "/?token=t0k3n", token=None)
        self.assertIn('"signature": "%s"' % signature, page)


class Transcripts(Server):
    def test_only_result_transcripts_are_served(self):
        folder = os.path.join(ebs.REPO, "plugins", "verification", "evals", "results", "copilot-2099-01-06T00-00-00Z")
        os.makedirs(folder)
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        with open(os.path.join(folder, "c-with.md"), "w") as fh:
            fh.write("# transcript\n")
        ok = "/transcript?token=t0k3n&raw=1&file=plugins/verification/evals/results/copilot-2099-01-06T00-00-00Z/c-with.md"
        status, body = self.request("GET", ok, token=None)
        self.assertEqual((status, body), (200, "# transcript\n"))
        for bad in ("AGENTS.md", "fixtures/EXPECTED.md", "plugins/verification/evals/results/../../../AGENTS.md",
                    "plugins/verification/evals/trigger/none-implement-feature/prompt.md"):
            status, _ = self.request("GET", "/transcript?token=t0k3n&file=" + bad, token=None)
            self.assertEqual(status, 404, bad)
        self.assertEqual(self.request("GET", ok.replace("t0k3n", "nope"), token=None)[0], 403)



SAMPLE_SHARE = """# Copilot CLI Session

> [!NOTE]
> - **Session ID:** `99931c43`
> - **Duration:** 35s

---

<sub>6s</sub>

### User

Write an architecture overview of this codebase.

---

<sub>9s</sub>

### `powershell`

**List repository files**

<details>
<summary>Arguments</summary>

```json
{
  "command": "Get-ChildItem -Recurse -File -Depth 3 | Select-Object -First 3"
}
```

</details>

<details>
<summary>14 lines</summary>

```
C:\\\\ws\\\\pyproject.toml
<script>alert(1)</script>
```

</details>

### Copilot

Done. See `docs/architecture.md`.
"""


class TranscriptPage(unittest.TestCase):
    def test_the_share_markdown_renders_roles_tools_and_folded_sections(self):
        page = ebs.render_transcript(SAMPLE_SHARE, "plugins/x/evals/results/r/c-with.md")
        self.assertIn('<h3 class="role user">User</h3>', page)
        self.assertIn('<h3 class="role copilot">Copilot</h3>', page)
        self.assertIn('<h3 class="tool"><span>tool</span> powershell</h3>', page)
        self.assertIn("<details>", page)
        self.assertIn("<summary>Arguments</summary>", page)
        self.assertIn('<div class="time">9s</div>', page)
        self.assertIn("<code>docs/architecture.md</code>", page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page, "code output stays text")

    def test_nothing_the_agent_wrote_becomes_markup(self):
        hostile = "\n".join([
            "<script>alert(1)</script>",
            "### <img src=x onerror=alert(1)>",
            "<summary><img src=x onerror=alert(2)></summary>",
            "<details open ontoggle=alert(3)>",
            "<sub><svg onload=alert(4)></sub>",
            "> <iframe src=//evil.example></iframe>",
            "- <a href=javascript:alert(5)>x</a>",
            "**<b onclick=alert(6)>bold</b>**",
            "`<x onmouseover=alert(7)>`",
        ])
        page = ebs.render_transcript(hostile, "t")
        body = page.split("<main>", 1)[1].rsplit("</main>", 1)[0]
        allowed = {"p", "br", "b", "code", "pre", "h1", "h2", "h3", "h4", "details", "summary", "div", "hr",
                   "blockquote", "ul", "li", "span"}
        tags = re.findall(r"<(/?)([A-Za-z0-9]+)([^>]*)>", body)
        self.assertTrue(tags)
        for closing, name, attrs in tags:
            self.assertIn(name.lower(), allowed, "a tag the agent wrote became markup: <%s%s>" % (name, attrs))
            self.assertRegex(attrs, r'^(\s+class="[a-z ]+")?$', "attributes on <%s>: %r" % (name, attrs))

    def test_list_continuations_stay_with_their_item_and_blocks_keep_their_order(self):
        page = ebs.render_transcript("\n".join([
            "Before",
            "- Run the baseline tests",
            "  Result: FAILED",
            "- Run the updated tests",
            "  Result: PASSED",
            "After",
        ]), "t")
        self.assertIn("<p>Before</p><ul><li>Run the baseline tests<br>Result: FAILED</li>"
                      "<li>Run the updated tests<br>Result: PASSED</li></ul><p>After</p>",
                      page.replace("\n", ""))

    def test_a_longer_fence_keeps_inner_fences_and_headings_as_code(self):
        page = ebs.render_transcript("\n".join([
            "````markdown",
            "```bash",
            "## not a heading",
            "<details>",
            "```",
            "````",
            "## Copilot",
        ]), "t")
        block = page.split("<pre><code>", 1)[1].split("</code></pre>", 1)[0]
        self.assertEqual(block, "```bash\n## not a heading\n&lt;details&gt;\n```")
        self.assertIn('<h2 class="role copilot">Copilot</h2>', page, "the outer fence closed")
        self.assertEqual(page.count("<pre>"), 1)


class TranscriptServe(Server):
    def test_markdown_is_served_as_a_page_without_scripts_and_raw_on_request(self):
        folder = os.path.join(ebs.REPO, "plugins", "verification", "evals", "results", "copilot-2099-01-07T00-00-00Z")
        os.makedirs(folder)
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        with open(os.path.join(folder, "c-with.md"), "w") as fh:
            fh.write(SAMPLE_SHARE)
        path = "/transcript?token=t0k3n&file=plugins/verification/evals/results/copilot-2099-01-07T00-00-00Z/c-with.md"
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", path, headers={"Host": "127.0.0.1:%d" % self.port})
        res = conn.getresponse()
        body = res.read().decode("utf-8")
        conn.close()
        self.assertEqual(res.status, 200)
        self.assertTrue(res.getheader("Content-Type").startswith("text/html"))
        self.assertIn("default-src 'none'", res.getheader("Content-Security-Policy"))
        self.assertIn('<h3 class="tool"><span>tool</span> powershell</h3>', body)
        status, raw = self.request("GET", path + "&raw=1", token=None)
        self.assertEqual(status, 200)
        self.assertTrue(raw.startswith("# Copilot CLI Session"))


class SkillRuns(Server):
    def test_a_list_with_an_unknown_case_is_refused(self):
        with patch("shutil.which", side_effect=on_path("copilot")):
            status, data = self.request("POST", "/api/run", {"plugin": "verification", "host": "copilot",
                                                             "cases": ["verify-change-pr-vs-issue", "rm -rf"]})
        self.assertEqual(status, 400)


class Answers(Server):
    """The question path stays in Skill Manager and the extension's API, unused by run_eval.py (plan 34, Decision 6)."""

    def test_an_answer_counts_once_and_only_for_the_question_shown(self):
        seen = []
        job = ebs.Job({"kind": "eval", "title": "t", "host": "copilot"})

        def asker():
            seen.append(job.ask("  Did Copilot use the skill `a`? [y/n/s=skip] "))
            seen.append(job.ask("  Did Copilot use the skill `b`? [y/n/s=skip] "))

        thread = threading.Thread(target=asker, daemon=True)
        thread.start()
        deadline = time.time() + 5
        while job.question is None and time.time() < deadline:
            time.sleep(0.01)
        first = job.question
        self.assertEqual(first["choices"], ["y", "n", "s"])
        self.assertIsNone(job.answer(first["id"], "n"))
        self.assertEqual(job.answer(first["id"], "y"), "that question is no longer waiting", "a double click is refused")
        deadline = time.time() + 5
        while (job.question is None or job.question["id"] == first["id"]) and time.time() < deadline:
            time.sleep(0.01)
        second = job.question
        self.assertIn("`b`", second["text"])
        self.assertEqual(job.answer(999, "y"), "that question is no longer waiting")
        self.assertIsNone(job.answer(second["id"], "s"))
        thread.join(5)
        self.assertEqual(seen, ["n", "s"])
        self.assertEqual(job.tally, {"n": 1, "s": 1})

    def test_the_api_refuses_an_answer_when_nothing_waits(self):
        self.assertEqual(self.request("POST", "/api/answer", {"id": 1, "reply": "y"})[0], 409)


class Catalog(Server):
    """GET /api/catalog is the schema of catalog.json plus the runs in results/, behind the usual checks."""

    def setUp(self):
        super().setUp()
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo, True)
        fixture.build_repo_with_runs(self.repo)
        patcher = patch.object(ebs, "REPO", self.repo)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_it_needs_the_token_and_this_servers_host(self):
        self.assertEqual(self.request("GET", "/api/catalog", token=None)[0], 403)
        self.assertEqual(self.request("GET", "/api/catalog", token="wrong")[0], 403)
        self.assertEqual(self.request("GET", "/api/catalog", host="evil.example:%d" % self.port)[0], 403)
        self.assertEqual(self.request("GET", "/api/catalog")[0], 200)

    def test_it_returns_the_schema_with_a_run_from_results(self):
        status, before = self.request("GET", "/api/catalog")
        self.assertEqual(status, 200)
        self.assertEqual(before["schemaVersion"], 1)
        self.assertEqual([p["name"] for p in before["plugins"]], ["beta", "alpha"])
        alpha = before["plugins"][1]
        self.assertEqual(len(alpha["runs"]), 4)
        fixture.archive(self.repo, "2026-02-01T00-00-00Z", [fixture.case_doc("two-works", 0.2)], folder="results")
        _, after = self.request("GET", "/api/catalog")
        alpha = after["plugins"][1]
        self.assertEqual(len(alpha["runs"]), 5)
        self.assertEqual(alpha["runs"][-1]["stamp"], "2026-02-01T00-00-00Z")
        self.assertEqual(alpha["skills"][1]["evals"]["hosts"]["claude"]["score"], 0.2)

    def test_a_broken_featured_file_is_reported_not_crashed(self):
        fixture.put_json(os.path.join(self.repo, "tools", "featured.json"), {"plugin": "nope", "note": "n", "text": "t"})
        status, data = self.request("GET", "/api/catalog")
        self.assertEqual(status, 500)
        self.assertIn("nope", data["error"])


class Install(Server):
    def test_commands_match_the_table_the_site_is_tested_against(self):
        # site/test/commands.test.js checks site/src/commands.js against the same file.
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "site", "test", "commands.json")
        with open(path, encoding="utf-8") as fh:
            table = json.load(fh)
        self.assertEqual(table["exe"], ebs.install_hosts())
        self.assertEqual(table["marketplace"], ebs.MARKETPLACE)
        self.assertGreaterEqual(len(table["cases"]), 14)
        with patch("shutil.which", side_effect=on_path("copilot", "claude")):
            for row in table["cases"]:
                if row["action"].startswith("marketplace"):
                    command = ebs.plugin_command(row["host"], row["action"], source=row.get("source"))
                else:
                    command = ebs.plugin_command(row["host"], row["action"], table["plugin"])
                expected = [ebs.REPO if a == "<repo>" else a for a in row["args"]]
                self.assertEqual(command[1:], expected, row)
                self.assertEqual(os.path.basename(command[0]), table["exe"][row["host"]])

    def test_commands_are_built_for_this_marketplace_only(self):
        with patch("shutil.which", side_effect=on_path("copilot", "claude")):
            self.assertEqual(ebs.plugin_command("copilot", "install", "testing")[1:],
                             ["plugin", "install", "testing@eurus-labs"])
            self.assertEqual(ebs.plugin_command("claude", "uninstall", "docs")[1:],
                             ["plugin", "uninstall", "docs@eurus-labs"])
            self.assertEqual(ebs.plugin_command("claude", "marketplace-add", source="checkout")[-1], ebs.REPO)
            self.assertEqual(ebs.plugin_command("copilot", "marketplace-add", source="github")[-1], "eurus-labs/Skills")
            self.assertEqual(ebs.plugin_command("copilot", "marketplace-update")[1:],
                             ["plugin", "marketplace", "update", "eurus-labs"])

    def test_enable_is_built_per_host(self):
        with patch("shutil.which", side_effect=on_path("copilot", "claude")):
            self.assertEqual(ebs.plugin_command("copilot", "enable", "review")[1:], ["plugin", "enable", "review"])
            self.assertEqual(ebs.plugin_command("claude", "enable", "review")[1:],
                             ["plugin", "enable", "review@eurus-labs"])

    def fake_listing(self, plugins):
        entry = {"available": True, "marketplace": "x", "error": None, "plugins": plugins}
        return {"copilot": dict(entry), "claude": dict(entry)}

    def test_enable_and_uninstall_need_a_listed_plugin_and_stale_names_get_nothing_else(self):
        listing = self.fake_listing({"reasoning": {"version": "0.2.2", "enabled": False},
                                     "code-review": {"version": "0.2.0", "enabled": True}})
        with patch("shutil.which", side_effect=on_path("copilot", "claude")), patch.object(ebs, "installed", lambda: listing):
            for body in ({"action": "enable", "plugin": "review"},         # catalog plugin the host does not list
                         {"action": "uninstall", "plugin": "review"},
                         {"action": "enable", "plugin": "ghost"},
                         {"action": "uninstall", "plugin": "ghost"},
                         {"action": "install", "plugin": "code-review"},    # stale: uninstall only
                         {"action": "update", "plugin": "code-review"},
                         {"action": "enable", "plugin": "code-review", "plugins": ["code-review", "review"]}):
                body = dict(body, host="copilot")
                self.assertEqual(self.request("POST", "/api/install", body)[0], 400, body)
        hostile = "a;rm -rf ~"
        listing = self.fake_listing({hostile: {"version": "1", "enabled": True}, "Bad": {"version": "1", "enabled": True}})
        with patch("shutil.which", side_effect=on_path("copilot", "claude")), patch.object(ebs, "installed", lambda: listing):
            for name in (hostile, "Bad", "-x"):
                for action in ("uninstall", "enable"):
                    body = {"host": "copilot", "action": action, "plugin": name}
                    self.assertEqual(self.request("POST", "/api/install", body)[0], 400, body)

    def test_a_stale_plugin_is_uninstalled_and_a_disabled_one_enabled(self):
        started = []

        class FakeProc:
            def __init__(self, command, **kwargs):
                started.append(command)
                self.stdout = io.StringIO("ok\n")

            def wait(self):
                return 0

            def poll(self):
                return 0

            def terminate(self):
                pass

        listing = self.fake_listing({"reasoning": {"version": "0.2.2", "enabled": False},
                                     "code-review": {"version": "0.2.0", "enabled": True}})
        with patch("shutil.which", side_effect=on_path("copilot")), patch.object(ebs, "spawn", FakeProc), \
                patch.object(ebs, "installed", lambda: listing):
            self.assertEqual(self.request("POST", "/api/install", {"host": "copilot", "action": "uninstall",
                                                                   "plugin": "code-review"})[0], 200)
            self.assertEqual(self.wait_for(lambda j: j["status"] != "running")["status"], "done")
            self.assertEqual(self.request("POST", "/api/install", {"host": "copilot", "action": "enable",
                                                                   "plugin": "reasoning"})[0], 200)
            self.assertEqual(self.wait_for(lambda j: j["status"] != "running")["status"], "done")
        self.assertEqual([c[1:] for c in started], [["plugin", "uninstall", "code-review@eurus-labs"],
                                                    ["plugin", "enable", "reasoning"]])

    def test_odd_requests_are_refused(self):
        with patch("shutil.which", side_effect=on_path("copilot", "claude")):
            for body in ({"host": "copilot", "action": "install", "plugin": "not-a-plugin"},
                         {"host": "copilot", "action": "rm", "plugin": "testing"},
                         {"host": "zsh", "action": "install", "plugin": "testing"},
                         {"host": "claude", "action": "marketplace-add", "source": "https://evil.example/x"}):
                self.assertEqual(self.request("POST", "/api/install", body)[0], 400, body)

    def test_an_install_job_runs_each_plugin_and_streams_output(self):
        started = []

        class FakeProc:
            def __init__(self, command, **kwargs):
                started.append(command)
                self.stdout = io.StringIO("Plugin \"%s\" installed successfully.\n" % command[-1])

            def wait(self):
                return 0

            def poll(self):
                return 0

            def terminate(self):
                pass

        with patch("shutil.which", side_effect=on_path("copilot")), patch.object(ebs, "spawn", FakeProc):
            status, _ = self.request("POST", "/api/install", {"host": "copilot", "action": "install",
                                                              "plugins": ["testing", "docs"]})
            self.assertEqual(status, 200)
            job = self.wait_for(lambda j: j["status"] != "running")
        self.assertEqual(job["status"], "done")
        self.assertEqual([c[-1] for c in started], ["testing@eurus-labs", "docs@eurus-labs"])
        self.assertIn('Plugin "docs@eurus-labs" installed successfully.', job["log"])

    def fake_host(self, started, fail_on=None):
        """A spawn replacement that records each command and exits 1 for the command numbered `fail_on`."""
        class FakeProc:
            def __init__(self, command, **kwargs):
                started.append(command)
                self.code = 1 if fail_on is not None and len(started) == fail_on else 0
                self.stdout = io.StringIO("ok\n")

            def wait(self):
                return self.code

            def poll(self):
                return self.code

            def terminate(self):
                pass

        return FakeProc

    def catalog_names(self):
        return [p["name"] for p in ebs.board.catalog()]

    def listing_of(self, host_entry):
        return {"copilot": dict(host_entry), "claude": dict(host_entry)}

    def test_marketplace_remove_has_no_scope_and_matches_the_site_table(self):
        with patch("shutil.which", side_effect=on_path("copilot", "claude")):
            for host in ("copilot", "claude"):
                self.assertEqual(ebs.plugin_command(host, "marketplace-remove")[1:],
                                 ["plugin", "marketplace", "remove", "eurus-labs"])
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "site", "test", "commands.json")
        with open(path, encoding="utf-8") as fh:
            rows = [r for r in json.load(fh)["cases"] if r["action"] == "marketplace-remove"]
        self.assertEqual(sorted(r["host"] for r in rows), ["claude", "copilot"])

    def test_install_all_runs_install_for_the_missing_and_enable_for_the_disabled_and_nothing_else(self):
        names = self.catalog_names()
        self.assertEqual(len(names), 10)
        missing, disabled = names[2], names[4]
        for host, enable_args in (("copilot", lambda n: ["plugin", "enable", n]),
                                  ("claude", lambda n: ["plugin", "enable", n + "@eurus-labs"])):
            plugins = {n: {"version": "0.0.1", "enabled": n != disabled} for n in names if n != missing}
            plugins["old-name"] = {"version": "1", "enabled": True}  # stale: not touched by Install all
            entry = {"available": True, "marketplace": "x", "error": None, "plugins": plugins}
            started = []
            with patch("shutil.which", side_effect=on_path("copilot", "claude")),                     patch.object(ebs, "spawn", self.fake_host(started)),                     patch.object(ebs, "installed", lambda: self.listing_of(entry)):
                # A `plugins` field from the page is ignored: the server computes the list.
                status, _ = self.request("POST", "/api/install", {"host": host, "action": "install-all",
                                                                  "plugins": ["old-name", "evil;rm"],
                                                                  "expect": [["install", missing], ["enable", disabled]]})
                self.assertEqual(status, 200, host)
                job = self.wait_for(lambda j: j["status"] != "running")
            self.assertEqual(job["status"], "done")
            self.assertEqual([c[1:] for c in started],
                             [["plugin", "install", missing + "@eurus-labs"], enable_args(disabled)], host)

    def test_install_all_with_nothing_to_do_is_refused_and_runs_nothing(self):
        names = self.catalog_names()
        entry = {"available": True, "marketplace": "x", "error": None,
                 "plugins": {n: {"version": "0.0.1", "enabled": True} for n in names}}
        started = []
        with patch("shutil.which", side_effect=on_path("copilot", "claude")),                 patch.object(ebs, "spawn", self.fake_host(started)),                 patch.object(ebs, "installed", lambda: self.listing_of(entry)):
            status, data = self.request("POST", "/api/install", {"host": "claude", "action": "install-all", "expect": []})
            self.assertEqual(status, 400)
            self.assertIn("already installed", data["error"])
            self.assertEqual(self.request("GET", "/api/job")[1]["status"], "idle")
        self.assertEqual(started, [])

    def test_remove_marketplace_uninstalls_every_listed_plugin_then_removes_it(self):
        plugins = {"docs": {"version": "1", "enabled": True}, "old-name": {"version": "1", "enabled": False}}
        entry = {"available": True, "marketplace": "x", "error": None, "plugins": plugins}
        started = []
        with patch("shutil.which", side_effect=on_path("copilot", "claude")),                 patch.object(ebs, "spawn", self.fake_host(started)),                 patch.object(ebs, "installed", lambda: self.listing_of(entry)):
            status, _ = self.request("POST", "/api/install", {"host": "claude", "action": "marketplace-remove",
                                                              "plugins": ["something-else"], "plugin": "x",
                                                              "expect": [["uninstall", "docs"], ["uninstall", "old-name"],
                                                                         ["marketplace-remove", None]]})
            self.assertEqual(status, 200)
            job = self.wait_for(lambda j: j["status"] != "running")
        self.assertEqual(job["status"], "done")
        self.assertEqual([c[1:] for c in started], [["plugin", "uninstall", "docs@eurus-labs"],
                                                    ["plugin", "uninstall", "old-name@eurus-labs"],
                                                    ["plugin", "marketplace", "remove", "eurus-labs"]])

    def test_remove_marketplace_with_no_plugin_installed_is_only_the_removal(self):
        entry = {"available": True, "marketplace": "x", "error": None, "plugins": {}}
        started = []
        with patch("shutil.which", side_effect=on_path("copilot")), patch.object(ebs, "spawn", self.fake_host(started)),                 patch.object(ebs, "installed", lambda: self.listing_of(entry)):
            self.assertEqual(self.request("POST", "/api/install", {"host": "copilot", "action": "marketplace-remove",
                                                                   "expect": [["marketplace-remove", None]]})[0], 200)
            self.assertEqual(self.wait_for(lambda j: j["status"] != "running")["status"], "done")
        self.assertEqual([c[1:] for c in started], [["plugin", "marketplace", "remove", "eurus-labs"]])

    def test_a_failed_uninstall_stops_the_run_and_keeps_the_marketplace(self):
        plugins = {"docs": {"version": "1", "enabled": True}, "testing": {"version": "1", "enabled": True}}
        entry = {"available": True, "marketplace": "x", "error": None, "plugins": plugins}
        started = []
        with patch("shutil.which", side_effect=on_path("copilot")),                 patch.object(ebs, "spawn", self.fake_host(started, fail_on=1)),                 patch.object(ebs, "installed", lambda: self.listing_of(entry)):
            self.assertEqual(self.request("POST", "/api/install", {
                "host": "copilot", "action": "marketplace-remove",
                "expect": [["uninstall", "docs"], ["uninstall", "testing"], ["marketplace-remove", None]]})[0], 200)
            job = self.wait_for(lambda j: j["status"] != "running")
        self.assertEqual(job["status"], "failed")
        self.assertEqual([c[1:] for c in started], [["plugin", "uninstall", "docs@eurus-labs"]],
                         "no second uninstall and no marketplace removal")

    def test_a_failed_install_all_step_stops_the_run(self):
        names = self.catalog_names()
        entry = {"available": True, "marketplace": "x", "error": None, "plugins": {}}
        started = []
        with patch("shutil.which", side_effect=on_path("claude")),                 patch.object(ebs, "spawn", self.fake_host(started, fail_on=2)),                 patch.object(ebs, "installed", lambda: self.listing_of(entry)):
            self.assertEqual(self.request("POST", "/api/install", {"host": "claude", "action": "install-all",
                                                                   "expect": [["install", n] for n in names]})[0], 200)
            job = self.wait_for(lambda j: j["status"] != "running")
        self.assertEqual(job["status"], "failed")
        self.assertEqual(len(started), 2)
        self.assertLess(len(started), len(names))

    def test_both_bulk_actions_need_a_registered_marketplace_and_the_program_on_path(self):
        started = []
        unregistered = {"available": True, "marketplace": None, "error": None,
                        "plugins": {"docs": {"version": "1", "enabled": True}}}
        registered = {"available": True, "marketplace": "x", "error": None, "plugins": {}}
        for action in ("install-all", "marketplace-remove"):
            body = {"host": "claude", "action": action, "expect": []}
            with patch("shutil.which", side_effect=on_path("claude")), patch.object(ebs, "spawn", self.fake_host(started)):
                with patch.object(ebs, "installed", lambda: self.listing_of(unregistered)):
                    status, data = self.request("POST", "/api/install", body)
                    self.assertEqual(status, 400, action)
                    self.assertIn("register the marketplace", data["error"])
                with patch.object(ebs, "installed", lambda: self.listing_of(registered)):
                    status, data = self.request("POST", "/api/install", dict(body, host="copilot"))
                    self.assertEqual(status, 400, action)
                    self.assertIn("copilot is not on PATH", data["error"])
        self.assertEqual(started, [])

    def test_remove_marketplace_refuses_a_listed_name_that_is_not_a_plugin_name(self):
        hostile = {"available": True, "marketplace": "x", "error": None,
                   "plugins": {"a;rm -rf ~": {"version": "1", "enabled": True}}}
        started = []
        with patch("shutil.which", side_effect=on_path("claude")), patch.object(ebs, "spawn", self.fake_host(started)),                 patch.object(ebs, "installed", lambda: self.listing_of(hostile)):
            self.assertEqual(self.request("POST", "/api/install", {"host": "claude", "action": "marketplace-remove",
                                                                   "expect": [["uninstall", "a;rm -rf ~"],
                                                                              ["marketplace-remove", None]]})[0], 400)
        self.assertEqual(started, [])

    def run_bulk(self, host, action, entry, expect, **extra):
        """POST one bulk request against a fake host listing; returns (status, data, commands started)."""
        started = []
        with patch("shutil.which", side_effect=on_path("copilot", "claude")), \
                patch.object(ebs, "spawn", self.fake_host(started)), \
                patch.object(ebs, "installed", lambda: self.listing_of(entry)):
            body = dict({"host": host, "action": action}, **extra)
            if expect is not None:
                body["expect"] = expect
            status, data = self.request("POST", "/api/install", body)
            if status == 200:
                self.wait_for(lambda j: j["status"] != "running")
        return status, data, started

    def test_installed_keeps_the_scope_and_project_folder_of_claude_plugins(self):
        claude = [{"id": "docs@eurus-labs", "version": "1", "enabled": True, "scope": "user"},
                  {"id": "testing@eurus-labs", "version": "1", "enabled": True, "scope": "project", "projectPath": "/work/app"},
                  {"id": "review@eurus-labs", "version": "1", "enabled": False, "scope": "local", "projectPath": "/work/other"},
                  {"id": "x@elsewhere", "version": "1", "enabled": True, "scope": "project", "projectPath": "/work/app"}]
        copilot = [{"name": "docs", "marketplace": "eurus-labs", "version": "1", "enabled": True, "scope": "project"}]

        def fake(command, timeout=60):
            if "marketplace" in command:
                return [{"name": "eurus-labs", "source": "x"}], None
            return (claude if os.path.basename(command[0]) == "claude" else copilot), None

        with patch("shutil.which", side_effect=on_path("copilot", "claude")), patch.object(ebs, "list_json", fake):
            found = ebs.installed()
        self.assertEqual(found["claude"]["scoped"], [
            {"name": "testing", "scope": "project", "projectPath": "/work/app"},
            {"name": "review", "scope": "local", "projectPath": "/work/other"}], "only this marketplace's plugins")
        self.assertEqual(sorted(found["claude"]["plugins"]), ["docs", "review", "testing"], "a scoped plugin is still listed")
        self.assertEqual(found["claude"]["plugins"]["docs"], {"version": "1", "enabled": True})
        self.assertEqual(found["copilot"]["scoped"], [], "Copilot is unchanged")

    def test_remove_marketplace_refuses_claude_plugins_at_project_or_local_scope_and_shows_the_commands(self):
        entry = {"available": True, "marketplace": "x", "error": None,
                 "plugins": {"docs": {"version": "1", "enabled": True}, "testing": {"version": "1", "enabled": True},
                             "review": {"version": "1", "enabled": True}},
                 "scoped": [{"name": "testing", "scope": "project", "projectPath": "/work/app"},
                            {"name": "review", "scope": "local", "projectPath": "/work/other"}]}
        expect = [["uninstall", "docs"], ["uninstall", "testing"], ["uninstall", "review"], ["marketplace-remove", None]]
        status, data, started = self.run_bulk("claude", "marketplace-remove", entry, expect)
        self.assertEqual(status, 400)
        self.assertIn('testing (project scope, /work/app): cd "/work/app" && claude plugin uninstall testing@eurus-labs --scope project',
                      data["error"])
        self.assertIn('review (local scope, /work/other): cd "/work/other" && claude plugin uninstall review@eurus-labs --scope local',
                      data["error"])
        self.assertIn("does not edit a project's settings", data["error"])
        self.assertNotIn("docs", data["error"].split("\n", 1)[1], "the user-scope plugin is not listed")
        self.assertEqual(started, [], "nothing ran, not even the user-scope uninstall")
        # Install all counts a plugin listed at any scope as listed.
        missing = [n for n in self.catalog_names() if n not in entry["plugins"]]
        status, _, started = self.run_bulk("claude", "install-all", entry, [["install", n] for n in missing])
        self.assertEqual(status, 200)
        self.assertEqual([c[-1] for c in started], [n + "@eurus-labs" for n in missing])

    def test_remove_marketplace_with_user_scope_plugins_only_still_runs(self):
        entry = {"available": True, "marketplace": "x", "error": None, "scoped": [],
                 "plugins": {"docs": {"version": "1", "enabled": True}}}
        status, _, started = self.run_bulk("claude", "marketplace-remove", entry,
                                           [["uninstall", "docs"], ["marketplace-remove", None]])
        self.assertEqual(status, 200)
        self.assertEqual([c[1:] for c in started], [["plugin", "uninstall", "docs@eurus-labs"],
                                                    ["plugin", "marketplace", "remove", "eurus-labs"]])

    def test_a_failed_plugin_listing_refuses_both_actions_end_to_end(self):
        """plugin list fails while marketplace list works: installed() has the marketplace, no plugins and an error."""
        def fake(command, timeout=60):
            if "marketplace" in command:
                return [{"name": "eurus-labs", "source": "x"}], None
            return None, "plugin list exploded"

        started = []
        with patch("shutil.which", side_effect=on_path("copilot", "claude")), patch.object(ebs, "list_json", fake), \
                patch.object(ebs, "spawn", self.fake_host(started)):
            entry = ebs.installed()["claude"]
            self.assertEqual((entry["plugins"], bool(entry["marketplace"]), entry["error"]), ({}, True, "plugin list exploded"))
            for action, expect in (("install-all", [["install", n] for n in self.catalog_names()]),
                                   ("marketplace-remove", [["marketplace-remove", None]])):
                status, data = self.request("POST", "/api/install", {"host": "claude", "action": action, "expect": expect})
                self.assertEqual(status, 400, action)
                self.assertIn("could not be read", data["error"])
                self.assertIn("Refresh", data["error"])
        self.assertEqual(started, [], "nothing ran")

    def test_the_steps_run_only_when_they_equal_what_the_page_showed(self):
        names = self.catalog_names()
        entry = {"available": True, "marketplace": "x", "error": None, "scoped": [],
                 "plugins": {n: {"version": "1", "enabled": True} for n in names if n != names[0]}}
        shown = [["install", names[0]]]
        stale = "changed since this page showed them"
        # Matching: runs.
        status, _, started = self.run_bulk("claude", "install-all", entry, shown)
        self.assertEqual((status, [c[-1] for c in started]), (200, [names[0] + "@eurus-labs"]))
        # The host changed between the page and the server (someone installed it): refused, nothing runs.
        done = dict(entry, plugins={n: {"version": "1", "enabled": True} for n in names})
        status, data, started = self.run_bulk("claude", "install-all", done, shown)
        self.assertEqual(status, 400)
        self.assertIn(stale, data["error"])
        self.assertEqual(started, [])
        # A plugin appeared in the host after the page showed the remove list.
        grown = dict(entry, plugins={"docs": {"version": "1", "enabled": True}, "extra": {"version": "1", "enabled": True}})
        status, data, started = self.run_bulk("claude", "marketplace-remove", grown,
                                              [["uninstall", "docs"], ["marketplace-remove", None]])
        self.assertEqual(status, 400)
        self.assertIn(stale, data["error"])
        self.assertEqual(started, [])
        # Missing, not a list, forged, extra, reordered: all refused, nothing runs.
        both = {"docs": {"version": "1", "enabled": True}, "testing": {"version": "1", "enabled": True}}
        removal = dict(entry, plugins=both)
        end = ["marketplace-remove", None]
        for action, host_entry, forged in (
                ("install-all", entry, None), ("install-all", entry, "install everything"), ("install-all", entry, {"a": 1}),
                ("install-all", entry, [["install", "evil;rm"]]), ("install-all", entry, shown + [["install", names[1]]]),
                ("install-all", entry, [["enable", names[0]]]), ("install-all", entry, [["install", names[0], "x"]]),
                ("marketplace-remove", removal, None),
                ("marketplace-remove", removal, [end]),
                ("marketplace-remove", removal, [["uninstall", "testing"], ["uninstall", "docs"], end]),
                ("marketplace-remove", removal, [["uninstall", "docs"], ["uninstall", "testing"]]),
                ("marketplace-remove", removal, [["uninstall", "docs"], ["uninstall", "testing"], ["marketplace-remove", "x"]])):
            status, data, started = self.run_bulk("claude", action, host_entry, forged)
            self.assertEqual(status, 400, (action, forged))
            self.assertEqual(started, [], (action, forged))
        status, data, _ = self.run_bulk("claude", "install-all", entry, None)
        self.assertIn("expect", data["error"])

    def test_the_install_all_title_uses_the_singular_for_one_plugin(self):
        names = self.catalog_names()
        entry = {"available": True, "marketplace": "x", "error": None, "scoped": [],
                 "plugins": {n: {"version": "1", "enabled": True} for n in names if n != names[0]}}
        with patch("shutil.which", side_effect=on_path("claude")), patch.object(ebs, "spawn", self.fake_host([])), \
                patch.object(ebs, "installed", lambda: self.listing_of(entry)):
            self.assertEqual(self.request("POST", "/api/install", {"host": "claude", "action": "install-all",
                                                                   "expect": [["install", names[0]]]})[0], 200)
            self.assertEqual(self.wait_for(lambda j: j["status"] != "running")["title"], "install all: 1 plugin")
        entry["plugins"].pop(names[1])
        with patch("shutil.which", side_effect=on_path("claude")), patch.object(ebs, "spawn", self.fake_host([])), \
                patch.object(ebs, "installed", lambda: self.listing_of(entry)):
            self.assertEqual(self.request("POST", "/api/install", {"host": "claude", "action": "install-all",
                                                                   "expect": [["install", names[0]], ["install", names[1]]]})[0], 200)
            self.assertEqual(self.wait_for(lambda j: j["status"] != "running")["title"], "install all: 2 plugins")

    def test_the_page_offers_the_two_actions_with_english_and_vietnamese_strings(self):
        page = ebs.board.PAGE
        for needle in ('b("install-all"', 'b("marketplace-remove"'):
            self.assertIn(needle, page)
        for key in ("removeMarket:", "confirmRemove:", "confirmInstallAll:", "confirmInstallOne:", "removeNote:",
                    "unreadable:", "scopedRemove:"):
            self.assertEqual(page.count(key), 2, key)

    def test_a_missing_enabled_field_means_enabled(self):
        def fake(command, timeout=60):
            if "marketplace" in command:
                return [], None
            return [{"name": "a", "marketplace": "eurus-labs", "version": "1"},
                    {"name": "b", "marketplace": "eurus-labs", "version": "1", "enabled": False},
                    {"name": "c", "marketplace": "eurus-labs", "version": "1", "enabled": True}], None

        with patch("shutil.which", side_effect=on_path("copilot")), patch.object(ebs, "list_json", fake):
            plugins = ebs.installed()["copilot"]["plugins"]
        self.assertEqual({k: v["enabled"] for k, v in plugins.items()}, {"a": True, "b": False, "c": True})

    def test_installed_reads_both_hosts_listings(self):
        listings = {
            ("copilot", "list"): ([{"name": "testing", "marketplace": "eurus-labs", "version": "0.3.5", "enabled": True},
                                  {"name": "other", "marketplace": "awesome-copilot", "version": "1", "enabled": True}], None),
            ("copilot", "marketplace"): ([{"name": "eurus-labs", "source": "GitHub: eurus-labs/Skills"}], None),
            ("claude", "list"): ([{"id": "docs@eurus-labs", "version": "1.3.6", "enabled": True}], None),
            ("claude", "marketplace"): ([{"name": "eurus-labs", "source": "directory", "path": "/x"}], None),
        }

        def fake(command, timeout=60):
            host = os.path.basename(command[0])
            return listings[(host, "marketplace" if "marketplace" in command else "list")]

        with patch("shutil.which", side_effect=on_path("copilot", "claude")), patch.object(ebs, "list_json", fake):
            found = ebs.installed()
        self.assertEqual(found["copilot"]["plugins"], {"testing": {"version": "0.3.5", "enabled": True}})
        self.assertEqual(found["copilot"]["marketplace"], "GitHub: eurus-labs/Skills")
        self.assertEqual(found["claude"]["plugins"], {"docs": {"version": "1.3.6", "enabled": True}})
        self.assertEqual(found["claude"]["marketplace"], "directory /x")


def process_alive(pid):
    """Is the process running? A zombie (state Z in /proc) is dead: an init that does not reap leaves one behind."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:
        with open("/proc/%d/stat" % pid) as handle:
            return handle.read().rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return True


@unittest.skipIf(os.name == "nt", "SIGTERM and shell scripts are POSIX")
class Sigterm(unittest.TestCase):
    """The engine process treats SIGTERM like Ctrl+C: it stops a running job and exits 0."""

    def start(self, env=None, checkout=None):
        """The engine, run from `checkout` (a temporary one when given), so a run writes its results there."""
        root = checkout or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        proc = subprocess.Popen([sys.executable, "-u", os.path.join(root, "tools", "skill_manager.py"), "--no-open"],
                                cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        url = proc.stdout.readline().strip()
        match = re.match(r"Skill manager: http://127\.0\.0\.1:(\d+)/\?token=(\S+)$", url)
        self.assertTrue(match, url)
        return proc, int(match.group(1)), match.group(2)

    def finish(self, proc):
        try:
            code = proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            self.fail("the engine did not exit within 5 s of SIGTERM")
        out = proc.stdout.read()
        proc.stdout.close()
        return code, out

    def test_sigterm_prints_stopped_and_exits_zero(self):
        proc, _, _ = self.start()
        proc.send_signal(signal.SIGTERM)
        code, out = self.finish(proc)
        self.assertEqual(code, 0)
        self.assertIn("stopped", out)

    def test_sigterm_with_a_job_running_stops_its_child(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        pid_file = os.path.join(tmp, "pid")
        fake = os.path.join(tmp, "claude")
        with open(fake, "w") as handle:
            handle.write("#!/bin/sh\necho $$ > '%s'\nexec sleep 60\n" % pid_file)
        os.chmod(fake, 0o755)
        env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"])
        checkout = results_guard.temp_checkout(os.path.join(tmp, "checkout"))
        proc, port, token = self.start(env, checkout)
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("POST", "/api/run", body=json.dumps({"plugin": "verification", "case": "none-implement-feature", "host": "claude"}),
                     headers={"Host": "127.0.0.1:%d" % port, "X-Board-Token": token, "Content-Type": "application/json"})
        self.assertEqual(conn.getresponse().status, 200)
        conn.close()
        deadline = time.time() + 10
        while not os.path.exists(pid_file) and time.time() < deadline:
            time.sleep(0.05)
        self.assertTrue(os.path.exists(pid_file), "the fake claude never started")
        time.sleep(0.1)
        with open(pid_file) as handle:
            child = int(handle.read().strip())
        proc.send_signal(signal.SIGTERM)
        code, out = self.finish(proc)
        self.assertEqual(code, 0)
        self.assertIn("stopped", out)
        deadline = time.time() + 5
        alive = True
        while alive and time.time() < deadline:
            alive = process_alive(child)
            if alive:
                time.sleep(0.05)
        if alive:
            os.kill(child, signal.SIGKILL)
        self.assertFalse(alive, "the job's child outlived the engine")


class Choices(unittest.TestCase):
    def test_choices_parse_and_a_hostile_prompt_cannot_stall_the_parser(self):
        self.assertEqual(ebs.CHOICES.search("  passed? [y/n/s=skip] ").group(1), "y/n/s=skip")
        hostile = "[a/a=" + "/a=" * 20000 + "x"
        started = time.time()
        self.assertIsNone(ebs.CHOICES.search(hostile))
        self.assertLess(time.time() - started, 1.0)


STAMP_DIR = "claude-2026-12-06T10-00-00Z"


def make_review_repo(root, copilot_grader=True):
    """A repository with the marketplace listing `demo` and one tools/run_eval.py result that waits for a person:
    the with arm has a code grader, an llm grader the judge was unsure of and a human grader; the without arm is done."""
    def put(rel, doc):
        path = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=2)
    put(".github/plugin/marketplace.json", {"name": "m", "plugins": [{"name": "demo", "version": "0.1.0"}]})
    code = {"id": "wrote", "kind": "code", "type": "file_exists", "weight": 1.0, "error": None, "review": None,
            "verdict": {"verdict": "correct", "evidence": "notes.md created"}}
    llm = {"id": "verdict", "kind": "llm", "weight": 1.0, "error": None,
           "verdict": {"verdict": "unknown", "explanation": "cannot tell"}, "review": {"status": "pending", "human": None}}
    human = {"id": "ask", "kind": "human", "weight": 1.0, "error": None, "verdict": None,
             "review": {"status": "pending", "human": None}}
    done = dict(code, id="wrote", verdict={"verdict": "incorrect", "evidence": "no file"})
    doc = {"schemaVersion": 1, "host": "claude", "runner": "run_eval", "model": None, "partial": False, "partialReason": None,
           "suite": {"plugins": [{"name": "demo"}]}, "aggregates": {}, "startedAt": "2026-12-06T10-00-00Z",
           "cases": [{"name": "judged", "owner": "demo/alpha", "aggregates": {}, "arms": {
               "with": [{"run": 1, "score": 1.0, "error": None, "stopped": None, "isolation": "checked", "seconds": 1.0,
                         "costUsd": 0.1, "transcript": "judged-with-1.jsonl", "evidence": "judged-with-1.evidence.json",
                         "graders": [code, llm, human], "pendingReview": ["verdict", "ask"]}],
               "without": [{"run": 1, "score": 0.0, "error": None, "stopped": None, "isolation": "checked", "seconds": 1.0,
                            "costUsd": 0.1, "transcript": "judged-without-1.jsonl", "evidence": "judged-without-1.evidence.json",
                            "graders": [done], "pendingReview": []}]}}]}
    base = "plugins/demo/evals/results/" + STAMP_DIR + "/"
    put(base + "aggregate-result.json", doc)
    put(base + "judged-with-1.evidence.json", {
        "case": "judged", "arm": "with", "run": 1, "prompt": "Write the notes.", "expected": "Writes notes.md.",
        "reply": "I wrote notes.md.", "toolCalls": [{"tool": "Write", "input": "{\"file_path\": \"notes.md\"}"}],
        "toolCallsVerified": True, "diff": "+++ b/notes.md\n+hello\n",
        "graders": {"verdict": {"kind": "llm", "rubric": {"correct": "PASS if written.", "incorrect": "FAIL if not."},
                                "focus": {"path": "notes.md", "text": "hello"}},
                    "ask": {"kind": "human", "question": "Is it polite?", "rubric": {"correct": "PASS", "incorrect": "FAIL"}}},
        "judge": {}})
    with open(os.path.join(root, "plugins", "demo", "evals", "results", STAMP_DIR, "judged-with-1.jsonl"), "w") as fh:
        fh.write("a transcript line\n")
    return os.path.join(root, *base.split("/"), "aggregate-result.json")


class ReviewApi(Server):
    def setUp(self):
        super().setUp()
        self.repo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.repo, True)
        self.path = make_review_repo(self.repo)
        patcher = patch.object(ebs, "REPO", self.repo)
        patcher.start()
        self.addCleanup(patcher.stop)

    def body(self, **changes):
        base = {"plugin": "demo", "stamp": STAMP_DIR, "case": "judged", "arm": "with", "run": 1, "grader": "verdict",
                "verdict": "correct", "explanation": "The reply says the file was written.", "reviewer": "Pat"}
        base.update(changes)
        return base

    def raw(self):
        with open(self.path, "rb") as fh:
            return fh.read()

    def doc(self):
        return json.loads(self.raw())

    def test_both_endpoints_need_the_token_and_this_servers_host(self):
        self.assertEqual(self.request("GET", "/api/reviews", token=None)[0], 403)
        self.assertEqual(self.request("GET", "/api/reviews", token="wrong")[0], 403)
        self.assertEqual(self.request("GET", "/api/reviews", host="evil.example:%d" % self.port)[0], 403)
        before = self.raw()
        self.assertEqual(self.request("POST", "/api/review", self.body(), token=None)[0], 403)
        self.assertEqual(self.request("POST", "/api/review", self.body(), token="wrong")[0], 403)
        self.assertEqual(self.request("POST", "/api/review", self.body(), host="evil.example:%d" % self.port)[0], 403)
        self.assertEqual(self.raw(), before)

    def test_the_list_holds_each_pending_grader_with_its_evidence(self):
        status, data = self.request("GET", "/api/reviews")
        self.assertEqual(status, 200)
        rows = data["reviews"]
        self.assertEqual([r["grader"] for r in rows], ["ask", "verdict"])
        llm = rows[1]
        self.assertEqual((llm["plugin"], llm["stamp"], llm["case"], llm["arm"], llm["run"], llm["kind"], llm["host"]),
                         ("demo", STAMP_DIR, "judged", "with", 1, "llm", "claude"))
        self.assertEqual(llm["rubric"], {"correct": "PASS if written.", "incorrect": "FAIL if not."})
        self.assertEqual(llm["judge"], {"verdict": "unknown", "explanation": "cannot tell"})
        self.assertEqual((llm["prompt"], llm["reply"], llm["expected"]),
                         ("Write the notes.", "I wrote notes.md.", "Writes notes.md."))
        self.assertEqual(llm["toolCalls"], [{"tool": "Write", "input": "{\"file_path\": \"notes.md\"}"}])
        self.assertIn("+hello", llm["diff"])
        self.assertEqual(llm["focus"], {"path": "notes.md", "text": "hello"})
        self.assertEqual(llm["transcript"], "plugins/demo/evals/results/%s/judged-with-1.jsonl" % STAMP_DIR)
        self.assertEqual(rows[0]["question"], "Is it polite?")
        self.assertIsNone(rows[0]["judge"])
        self.assertNotIn("EXPECTED.md", json.dumps(data), "the screen never shows the answer key")

    def test_the_transcript_link_is_served_by_the_existing_rule(self):
        link = self.request("GET", "/api/reviews")[1]["reviews"][0]["transcript"]
        status, body = self.request("GET", "/transcript?token=t0k3n&raw=1&file=" + link, token=None)
        self.assertEqual((status, body), (200, "a transcript line\n"))

    def test_a_long_text_is_cut_with_a_note(self):
        evidence = os.path.join(os.path.dirname(self.path), "judged-with-1.evidence.json")
        with open(evidence, encoding="utf-8") as fh:
            doc = json.load(fh)
        doc["diff"] = "x" * 250000
        with open(evidence, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        row = self.request("GET", "/api/reviews")[1]["reviews"][1]
        self.assertLess(len(row["diff"]), 200200)
        self.assertIn("is cut here", row["diff"])
        self.assertTrue(any("diff is cut" in n for n in row["notes"]))

    def test_a_missing_evidence_file_still_lists_the_grader(self):
        os.remove(os.path.join(os.path.dirname(self.path), "judged-with-1.evidence.json"))
        row = self.request("GET", "/api/reviews")[1]["reviews"][1]
        self.assertEqual(row["grader"], "verdict")
        self.assertTrue(any("evidence file" in n for n in row["notes"]))

    def test_a_valid_verdict_is_stored_scores_are_recomputed_and_the_run_is_cleared_once_all_are_decided(self):
        status, data = self.request("POST", "/api/review", self.body())
        self.assertEqual((status, data["ok"], data["pending"]), (200, True, 1), data)
        doc = self.doc()
        run = doc["cases"][0]["arms"]["with"][0]
        llm = [g for g in run["graders"] if g["id"] == "verdict"][0]
        self.assertEqual(llm["review"]["status"], "done")
        self.assertEqual(llm["review"]["human"], {"explanation": "The reply says the file was written.",
                                                  "verdict": "correct", "reviewer": "Pat"})
        self.assertEqual(llm["verdict"]["verdict"], "unknown", "the judge's verdict stays as evidence")
        self.assertEqual(run["pendingReview"], ["ask"])
        self.assertEqual(run["score"], 1.0)
        status, data = self.request("POST", "/api/review", self.body(grader="ask", verdict="incorrect", explanation="Rude."))
        self.assertEqual(status, 200)
        doc = self.doc()
        run = doc["cases"][0]["arms"]["with"][0]
        self.assertEqual(run["pendingReview"], [])
        self.assertAlmostEqual(run["score"], 0.6667, msg="one code and one llm correct, one human incorrect")
        self.assertEqual(doc["cases"][0]["aggregates"], {"score": 0.6667, "delta": 0.6667})
        self.assertEqual(doc["aggregates"], {"overallScore": 0.6667, "meanDelta": 0.6667, "casesTotal": 1})
        self.assertEqual(self.request("GET", "/api/reviews")[1]["reviews"], [])

    def test_the_board_reads_the_decided_result_as_trusted_and_the_pending_one_as_not(self):
        import build_eval_board as board
        run = board.load_results([self.path])["demo/judged"][0]
        self.assertEqual(run["pending"], 2)
        self.assertFalse(board.trusted(run))
        self.request("POST", "/api/review", self.body())
        self.request("POST", "/api/review", self.body(grader="ask"))
        run = board.load_results([self.path])["demo/judged"][0]
        self.assertEqual((run["pending"], run["errors"]), (0, []))
        self.assertTrue(board.trusted(run))

    def test_a_persons_unknown_settles_nothing_and_leaves_the_run_untrusted(self):
        import build_eval_board as board
        self.request("POST", "/api/review", self.body(verdict="unknown", explanation="Cannot tell either."))
        self.request("POST", "/api/review", self.body(grader="ask", verdict="correct"))
        run = board.load_results([self.path])["demo/judged"][0]
        self.assertEqual(run["pending"], 0)
        self.assertFalse(board.trusted(run))
        self.assertEqual(self.doc()["cases"][0]["arms"]["with"][0]["score"], 1.0)

    def test_a_lock_held_by_another_process_makes_the_request_wait_then_refuse_and_stays(self):
        lock = os.path.join(os.path.dirname(self.path), ebs.LOCK_NAME)
        with open(lock, "w", encoding="utf-8"):
            pass
        before = self.raw()
        with patch.object(ebs, "LOCK_WAIT", 0.3):
            started = time.time()
            status, data = self.request("POST", "/api/review", self.body())
        self.assertEqual(status, 409)
        self.assertIn("another Skill Manager is saving", data["error"])
        self.assertGreaterEqual(time.time() - started, 0.25, "it retried before refusing")
        self.assertEqual(self.raw(), before)
        self.assertTrue(os.path.exists(lock), "a lock that is not ours is never removed")

    def test_a_request_waits_for_a_lock_that_is_released(self):
        folder = os.path.dirname(self.path)
        holder = ebs.review_file_lock(folder)
        holder.__enter__()
        threading.Timer(0.4, holder.__exit__).start()
        status, _ = self.request("POST", "/api/review", self.body())
        self.assertEqual(status, 200)
        self.assertFalse(os.path.exists(os.path.join(folder, ebs.LOCK_NAME)))

    def test_a_stale_lock_is_taken_over_and_our_lock_is_always_removed(self):
        folder = os.path.dirname(self.path)
        lock = os.path.join(folder, ebs.LOCK_NAME)
        with open(lock, "w", encoding="utf-8"):
            pass
        old = time.time() - 120
        os.utime(lock, (old, old))
        self.assertEqual(self.request("POST", "/api/review", self.body())[0], 200)
        self.assertFalse(os.path.exists(lock))
        self.assertEqual(self.request("POST", "/api/review", self.body(reviewer="Sam"))[0], 409, "refused after the lock")
        self.assertFalse(os.path.exists(lock), "removed when the request fails inside the lock too")
        with self.assertRaises(ZeroDivisionError):
            with ebs.review_file_lock(folder):
                1 / 0
        self.assertFalse(os.path.exists(lock), "removed when the body raises")

    def test_the_path_is_built_from_listed_names_only(self):
        folder = ebs.results_folder(self.repo, "demo", STAMP_DIR)
        self.assertEqual(folder, os.path.join(self.repo, "plugins", "demo", "evals", "results", STAMP_DIR))
        for plugin, stamp in (("demo/../demo", STAMP_DIR), ("demo", STAMP_DIR + "/"), ("demo", "./" + STAMP_DIR),
                              ("demo", STAMP_DIR.lower()), (None, STAMP_DIR), ("demo", None)):
            with self.assertRaises(ValueError, msg=(plugin, stamp)):
                ebs.results_folder(self.repo, plugin, stamp)

    def test_every_bad_request_is_refused_and_writes_nothing(self):
        before = self.raw()
        os.makedirs(os.path.join(self.repo, "plugins", "demo", "evals", "results", "empty-folder"))
        bad = [
            ("an unknown plugin", self.body(plugin="nope")),
            ("a path as the plugin", self.body(plugin="../demo")),
            ("a stamp with ..", self.body(stamp="..")),
            ("a stamp that climbs out", self.body(stamp="../results/" + STAMP_DIR)),
            ("a stamp that is a path", self.body(stamp="/etc")),
            ("a stamp outside results/", self.body(stamp="../../skills")),
            ("a stamp that is not a folder there", self.body(stamp="claude-2030-01-01T00-00-00Z")),
            ("a folder with no result", self.body(stamp="empty-folder")),
            ("a stamp that is not text", self.body(stamp=7)),
            ("a grader that is not pending", self.body(grader="wrote")),
            ("a grader that does not exist", self.body(grader="ghost")),
            ("an unknown case", self.body(case="ghost")),
            ("an unknown arm", self.body(arm="both")),
            ("a run past the last", self.body(run=2)),
            ("run zero", self.body(run=0)),
            ("a run that is text", self.body(run="1")),
            ("an empty explanation", self.body(explanation="")),
            ("a blank explanation", self.body(explanation="   \n")),
            ("a missing explanation", {k: v for k, v in self.body().items() if k != "explanation"}),
            ("a missing reviewer", {k: v for k, v in self.body().items() if k != "reviewer"}),
            ("a blank reviewer", self.body(reviewer="  ")),
            ("a verdict outside the enum", self.body(verdict="maybe")),
            ("a missing verdict", {k: v for k, v in self.body().items() if k != "verdict"}),
            ("a reviewer that is too long", self.body(reviewer="x" * 500)),
        ]
        for why, body in bad:
            status, data = self.request("POST", "/api/review", body)
            self.assertIn(status, (400, 409), (why, data))
            self.assertIn("error", data, why)
            self.assertEqual(self.raw(), before, why)
        left = [n for n in os.listdir(os.path.dirname(self.path)) if n.startswith(".")]
        self.assertEqual(left, [], "no temporary file is left behind")

    def test_a_second_answer_for_the_same_grader_is_refused_and_the_first_stays(self):
        self.assertEqual(self.request("POST", "/api/review", self.body(reviewer="Pat"))[0], 200)
        after_first = self.raw()
        status, data = self.request("POST", "/api/review", self.body(reviewer="Sam", verdict="incorrect"))
        self.assertEqual(status, 409)
        self.assertIn("already decided by Pat", data["error"])
        self.assertEqual(self.raw(), after_first)

    def test_two_answers_at_once_store_exactly_one(self):
        results = []

        def send(name):
            results.append(self.request("POST", "/api/review", self.body(reviewer=name))[0])
        threads = [threading.Thread(target=send, args=(n,)) for n in ("Pat", "Sam", "Lee", "Kim")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), [200, 409, 409, 409])
        llm = [g for g in self.doc()["cases"][0]["arms"]["with"][0]["graders"] if g["id"] == "verdict"][0]
        self.assertIn(llm["review"]["human"]["reviewer"], ("Pat", "Sam", "Lee", "Kim"))

    def test_a_large_explanation_fits_but_a_huge_request_does_not(self):
        self.assertEqual(self.request("POST", "/api/review", self.body(explanation="x" * 15000))[0], 200)
        self.assertEqual(self.request("POST", "/api/review", self.body(grader="ask", explanation="x" * 80000))[0], 413)

    def test_an_unlisted_plugin_folder_is_never_read(self):
        os.makedirs(os.path.join(self.repo, "plugins", "hidden", "evals", "results", STAMP_DIR))
        shutil.copy(self.path, os.path.join(self.repo, "plugins", "hidden", "evals", "results", STAMP_DIR))
        self.assertEqual([r["plugin"] for r in self.request("GET", "/api/reviews")[1]["reviews"]], ["demo", "demo"])
        self.assertEqual(self.request("POST", "/api/review", self.body(plugin="hidden"))[0], 400)


class MigratedRun(Server):
    """A plugin whose evals are JSON runs through tools/run_eval.py, on either host; nothing is started for real."""

    def run_and_wait(self, body, which=("copilot", "claude"), code=0):
        commands = []

        class FakeProc:
            def __init__(self, command, *a, **k):
                commands.append(command)
                self.stdout = io.StringIO("transcript file: plugins/testing/evals/results/x/a-with-1.jsonl\nwrote it\n")
                self.terminated = False

            def wait(self):
                return code

            def poll(self):
                return code

            def terminate(self):
                self.terminated = True

        with patch("shutil.which", side_effect=on_path(*which)), patch.object(ebs, "spawn", FakeProc):
            status, data = self.request("POST", "/api/run", body)
            self.assertEqual(status, 200, data)
            job = self.wait_for(lambda j: j["status"] != "running")
        return commands, job

    def test_a_claude_run_is_one_run_eval_process_with_every_case_and_option(self):
        body = {"plugin": "testing", "cases": ["write-tests-no-tests-yet", "review-tests-why-not-caught"], "host": "claude",
                "arms": "with", "model": "sonnet", "max_cost_usd": 3}
        commands, job = self.run_and_wait(body)
        self.assertEqual(len(commands), 1)
        self.assertEqual(commands[0][:-2], [sys.executable, os.path.join("tools", "run_eval.py"), "plugins/testing", "--host", "claude",
                                            "--arms", "with", "--max-cost-usd", "3", "--case", "write-tests-no-tests-yet",
                                            "--case", "review-tests-why-not-caught", "--model", "sonnet"])
        self.assertEqual(commands[0][-2], "--stop-file")
        self.assertFalse(os.path.exists(os.path.dirname(commands[0][-1])), "the stop file's folder is removed after the run")
        self.assertEqual(job["status"], "done")
        self.assertEqual(job["maxCostUsd"], 3.0)
        self.assertIn("transcript file: plugins/testing/evals/results/x/a-with-1.jsonl", job["log"],
                      "the page and the extension list the transcripts from these lines")
        self.assertIsNone(job["question"], "a run_eval run asks nothing")

    def test_a_copilot_run_goes_through_run_eval_too_and_shows_its_ceiling(self):
        body = {"plugin": "testing", "case": "write-tests-no-tests-yet", "host": "copilot", "effort": "low", "model": "gpt-5"}
        commands, job = self.run_and_wait(body)
        self.assertEqual(commands[0][commands[0].index("--host") + 1], "copilot")
        self.assertEqual(commands[0][commands[0].index("--arms") + 1], "with,without")
        self.assertEqual(commands[0][commands[0].index("--reasoning-effort") + 1], "low")
        self.assertEqual(commands[0][commands[0].index("--max-cost-usd") + 1], "2")
        self.assertEqual(job["maxCostUsd"], 2.0, "Copilot judge calls are covered by the ceiling")
        self.assertEqual(job["host"], "copilot")

    def test_a_failed_run_says_so_and_an_unknown_case_is_refused(self):
        commands, job = self.run_and_wait({"plugin": "testing", "case": "write-tests-no-tests-yet", "host": "claude"}, code=1)
        self.assertEqual(job["status"], "failed")
        self.assertIn("run_eval.py exited 1", "\n".join(job["log"]))
        with patch("shutil.which", side_effect=on_path("claude")):
            self.assertEqual(self.request("POST", "/api/run", {"plugin": "testing", "case": "ghost", "host": "claude"})[0], 400)

    def test_stop_creates_the_stop_file_and_the_runner_saves_before_any_terminate(self):
        started = threading.Event()
        seen = []

        class Cooperative:
            """Like run_eval.py: it ends by itself once the stop file appears."""

            def __init__(self, command, *a, **k):
                self.stop_file = command[command.index("--stop-file") + 1]
                self.terminated = False
                outer = self

                class Out:
                    def __iter__(inner):
                        started.set()
                        deadline = time.time() + 10
                        while not os.path.exists(outer.stop_file) and time.time() < deadline:
                            time.sleep(0.02)
                        seen.append(os.path.exists(outer.stop_file))
                        return iter(["interrupted; saving what was graded\n"])
                self.stdout = Out()

            def wait(self):
                return 0

            def poll(self):
                return None

            def terminate(self):
                self.terminated = True

        procs = []
        original = Cooperative.__init__

        def tracking(self, *a, **k):
            original(self, *a, **k)
            procs.append(self)
        Cooperative.__init__ = tracking
        with patch("shutil.which", side_effect=on_path("claude")), patch.object(ebs, "spawn", Cooperative), \
                patch.object(ebs, "STOP_GRACE", 5.0):
            self.request("POST", "/api/run", {"plugin": "testing", "case": "write-tests-no-tests-yet", "host": "claude"})
            self.assertTrue(started.wait(10))
            self.assertEqual(self.request("POST", "/api/stop", {})[0], 200)
            job = self.wait_for(lambda j: j["status"] != "running")
        self.assertEqual(job["status"], "stopped")
        self.assertEqual(seen, [True], "the stop file was there for the runner")
        self.assertFalse(procs[0].terminated, "no terminate while the runner is saving")

    def test_stop_terminates_the_process_and_the_job_is_stopped(self):
        started = threading.Event()
        release = threading.Event()
        procs = []

        class Blocking:
            def __init__(self, command, *a, **k):
                procs.append(self)
                self.terminated = False

                class Out:
                    def __iter__(inner):
                        started.set()
                        release.wait(10)
                        return iter(["partial\n"])
                self.stdout = Out()

            def wait(self):
                return 0

            def poll(self):
                return None if not self.terminated else 0

            def terminate(self):
                self.terminated = True
                release.set()

        with patch("shutil.which", side_effect=on_path("claude")), patch.object(ebs, "spawn", Blocking), \
                patch.object(ebs, "STOP_GRACE", 0.1):
            self.request("POST", "/api/run", {"plugin": "testing", "case": "write-tests-no-tests-yet", "host": "claude"})
            self.assertTrue(started.wait(10))
            self.assertEqual(self.request("POST", "/api/stop", {})[0], 200)
            job = self.wait_for(lambda j: j["status"] != "running")
        self.assertEqual(job["status"], "stopped")
        self.assertTrue(procs[0].terminated)

    def test_every_plugin_on_either_host_starts_run_eval(self):
        for plugin, case in (("verification", "none-implement-feature"), ("docs", "none-chat-question"),
                             ("testing", "write-tests-no-tests-yet")):
            for host in ("claude", "copilot"):
                with self.subTest(plugin=plugin, host=host):
                    commands, job = self.run_and_wait({"plugin": plugin, "case": case, "host": host})
                    self.assertEqual(len(commands), 1)
                    self.assertEqual(commands[0][:3], [sys.executable, os.path.join("tools", "run_eval.py"),
                                                       "plugins/" + plugin])
                    self.assertEqual(commands[0][commands[0].index("--host") + 1], host)
                    self.assertNotIn("plugin", commands[0][1:2])
                    self.assertEqual(job["maxCostUsd"], 2.0)

    def test_a_plugin_with_no_eval_cases_has_nothing_to_run(self):
        with patch("shutil.which", side_effect=on_path("claude")):
            status, data = self.request("POST", "/api/run", {"plugin": "nosuchplugin", "case": "a", "host": "claude"})
        self.assertEqual(status, 400)

    def test_install_false_host_is_offered_for_runs_only(self):
        self.assertIn("agy", ebs.HOSTS)
        self.assertNotIn("agy", ebs.install_hosts())
        with patch("shutil.which", side_effect=on_path("copilot", "claude", "agy")), \
                patch.object(ebs, "list_json", return_value=([], None)):
            found = ebs.installed()
        self.assertNotIn("agy", found)
        with patch("shutil.which", side_effect=on_path("agy")):
            status, data = self.request("POST", "/api/install", {"host": "agy", "action": "install", "plugin": "testing"})
            self.assertEqual(status, 400)
            self.assertIn("not supported", data["error"])
            status, data = self.request("POST", "/api/run",
                                        {"plugin": "testing", "case": "write-tests-no-tests-yet", "host": "agy",
                                         "effort": "minimal"})
            self.assertEqual(status, 400)
            self.assertIn("reasoning effort", data["error"])
        commands, job = self.run_and_wait({"plugin": "testing", "case": "write-tests-no-tests-yet", "host": "agy",
                                           "effort": "medium"}, which=("agy",))
        self.assertEqual(job["status"], "done")
        self.assertEqual(commands[0][commands[0].index("--host") + 1], "agy")
        self.assertEqual(commands[0][commands[0].index("--reasoning-effort") + 1], "medium")

    def test_judge_host_is_passed_to_run_eval_and_copilot_judge_is_refused(self):
        commands, job = self.run_and_wait({"plugin": "testing", "case": "write-tests-no-tests-yet", "host": "agy",
                                           "judge_host": "agy"}, which=("agy",))
        self.assertEqual(job["status"], "done")
        self.assertEqual(commands[0][commands[0].index("--judge-host") + 1], "agy")
        with patch("shutil.which", side_effect=on_path("agy", "copilot")):
            status, data = self.request("POST", "/api/run",
                                        {"plugin": "testing", "case": "write-tests-no-tests-yet", "host": "agy",
                                         "judge_host": "copilot"})
        self.assertEqual(status, 400)
        self.assertIn("cannot run as the LLM judge", data["error"])


class StaticPage(unittest.TestCase):
    def test_the_static_board_has_no_run_controls(self):
        import build_eval_board as board
        page = board.board([], {})
        self.assertIn("const SERVER = null;", page)


if __name__ == "__main__":
    unittest.main(verbosity=1)
