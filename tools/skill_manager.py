#!/usr/bin/env python3
"""Skill manager: see every skill's goal, install state and eval status, install plugins, and run evals.

For people who develop the skills in this repository. It serves one local page with three tabs:

- Evals: the eval board (tools/build_eval_board.py). One row per skill with its goal, its plugin's
  version, its install state per host, eval coverage in three directions (must fire, must stay quiet,
  behavior), the latest score per host, and a status, including "changed since last run". Search and
  filter the skills; a skill opens to a "Run all" bar and its cases, and a case opens in a side panel
  with its prompt, graders, runs and a Run form.
- Skills: one platform at a time, with its marketplace registration and a plugin table whose
  Install/Update (Enable for a disabled plugin) and Uninstall buttons sit in fixed slots. Install all,
  Update all and Uninstall all act on many plugins. A plugin the host has installed from this
  marketplace that the checkout no longer lists (a renamed one) gets a row with Uninstall only.
  Install all installs the plugins the host lacks and enables the disabled ones. Remove marketplace uninstalls
  every plugin the host lists from the marketplace, then removes the marketplace, stopping at the first failure.
  Both are refused when the host's plugin listing could not be read, and Remove marketplace is refused, with the
  command to run in each project folder, while Claude Code lists a plugin at project or local scope. Before it
  confirms, the page re-reads what is installed and sends the steps it showed as `expect`; the server computes the
  steps itself and runs them only if they equal `expect`, so the confirmation is exactly what runs.
- Review: the graders a person has to decide after a tools/run_eval.py run (the judge was unsure, a `top` risk case,
  Copilot's unverified tool events). A row opens the evidence (the rubric, the judge's explanation, the prompt, the
  reply, the tool calls, the diff, the transcript); the form records Correct, Incorrect or Unknown, an explanation
  and the reviewer's name in the result file and recomputes its scores (`GET /api/reviews`, `POST /api/review`).

An open page picks up a new or rewritten eval result within about 5 seconds, whatever wrote it (a run
here, a terminal, or folders copied in), and keeps the open skill, case, search and forms.

A run opens a Run view: progress through its cases, Stop, the transcripts and the live output. It starts
tools/run_eval.py on either host and asks nothing during the run: every question goes to the Review tab. The hosts are
build_eval_board.HOSTS.

    python3 tools/skill_manager.py              # opens http://127.0.0.1:<port>/?token=…
    python3 tools/skill_manager.py --port 8765 --no-open

`GET /api/catalog` returns catalog.json's schema (tools/build_catalog.py) built from the runs in results/ and archive/, so a run
finished a moment ago shows up.

What it can do, and what it refuses:
- It listens on 127.0.0.1 only, accepts only Host 127.0.0.1 or localhost, and every request needs
  the random token printed at start (in the URL for the page, in a header for the API), so another
  web page cannot drive it.
- It runs only eval cases that exist under plugins/*/evals and plugin commands it builds itself for
  plugins listed in the marketplace, with validated options, one job at a time. It never runs a
  command given by the page.
- A review request names a listed plugin, a results folder under that plugin and a grader still waiting there; it
  writes only that result file, atomically, under a lock, once per grader.
- An eval run is billed to your plan (Copilot) or key (Claude), and lets the agent run commands in a
  scratch workspace as you. Installing changes your Copilot or Claude Code configuration. The page
  asks you to confirm both.
- It never passes `--trust-plugin`.

Standard library only.
"""

import argparse
import glob
import hashlib
import html
import json
import os
import queue
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_catalog  # noqa: E402
import build_eval_board as board  # noqa: E402
import check_eval_definitions as definitions  # noqa: E402
import eval_hosts  # noqa: E402
import run_eval  # noqa: E402

REPO = board.REPO
MARKETPLACE = "eurus-labs"
PLUGIN_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
GITHUB_SOURCE = "eurus-labs/Skills"
MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")
EFFORTS = ("",) + tuple(dict.fromkeys(e for h in eval_hosts.HOSTS.values() for e in h.efforts))
# "[y/n/s=skip]": a label may not contain "/" or "]", so each option matches one way only (no backtracking).
CHOICES = re.compile(r"\[([a-z](?:/[a-z](?:=[^\]/]*)?)+)\]\s*$")
HOSTS = {h["id"]: h["exe"] for h in board.HOSTS}  # host id -> executable; the page reads the same list


def install_hosts():
    """Host id -> executable for hosts that support plugin install actions."""
    return {h["id"]: h["exe"] for h in board.HOSTS if h.get("install", True)}
STOP = object()
STOP_GRACE = 10.0  # seconds a run_eval process gets to save a partial result after the stop file appears
spawn = subprocess.Popen  # the one place a long-running command starts; the tests replace it


class Job:
    """One job started from the page: its output, its current question, and how it ended."""

    def __init__(self, spec):
        self.spec = spec
        self.status = "running"
        self.lines = deque(maxlen=5000)
        self.question = None
        self.asked = 0
        self.answer_lock = threading.Lock()
        self.answers = queue.Queue()
        self.stopping = threading.Event()
        self.proc = None
        self.stop_file = spec.get("stop_file")
        self.started = time.time()
        self.progress = None  # {"index": 1-based, "total": n, "item": the case or plugin being worked on}
        self.tally = {}  # replies given so far, by choice

    def log(self, line):
        self.lines.append(line)

    def step(self, index, total, item):
        self.progress = {"index": index, "total": total, "item": item}

    def ask(self, prompt=""):
        """A question for the page: it waits for an answer. tools/run_eval.py asks nothing during a run, so nothing
        calls this now; it stays with `answer` and /api/answer."""
        if self.stopping.is_set():
            raise KeyboardInterrupt
        text = prompt.strip()
        if text.lower().startswith("press enter"):
            return ""
        found = CHOICES.search(text)
        with self.answer_lock:
            self.asked += 1
            self.question = {"id": self.asked, "text": CHOICES.sub("", text).strip(),
                             "choices": [c.split("=")[0] for c in found.group(1).split("/")] if found else ["y", "n"]}
            self.log("? " + self.question["text"])
        reply = self.answers.get()
        if reply is STOP:
            raise KeyboardInterrupt
        return reply

    def answer(self, question_id, reply):
        """Accept one answer for the question the person saw, once. Returns None, or why it was refused.

        The id ties an answer to the question shown: a second click, or a click that reaches the server after
        the runner moved on, must not grade a question the person never saw."""
        with self.answer_lock:
            question = self.question
            if not question or question["id"] != question_id:
                return "that question is no longer waiting"
            if reply not in question["choices"]:
                return "answer one of %s" % "/".join(question["choices"])
            self.question = None
            self.tally[reply] = self.tally.get(reply, 0) + 1
            self.log("  answered: %s" % reply)
            self.answers.put(reply)
        return None

    def stop(self):
        self.stopping.set()
        with self.answer_lock:
            self.question = None  # nothing waits on it any more; a stopped job must not show answer buttons
        self.answers.put(STOP)
        if self.stop_file:
            # A cooperative stop: terminate() is TerminateProcess on Windows, which runs no handler, saves nothing and
            # leaves the claude or copilot child billing. run_eval sees the file, kills the child tree and saves.
            try:
                with open(self.stop_file, "w", encoding="utf-8"):
                    pass
            except OSError:
                self.terminate()
                return
            timer = threading.Timer(STOP_GRACE, self.terminate)
            timer.daemon = True
            timer.start()
            return
        self.terminate()

    def terminate(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    def snapshot(self):
        spec = self.spec
        return {"status": self.status, "kind": spec["kind"], "title": spec["title"],
                "host": spec["host"], "question": self.question, "log": list(self.lines),
                "seconds": round(time.time() - self.started), "progress": self.progress,
                "tally": dict(self.tally), "stopping": self.stopping.is_set(),
                "arms": spec.get("arms"), "model": spec.get("model") or None,
                "maxCostUsd": spec.get("max_cost_usd")}


def stream(job, command):
    """Run one command for a job, its output going to the job's log. Returns the exit code, or None."""
    job.log("$ " + " ".join([os.path.basename(command[0])] + command[1:]))
    try:
        job.proc = spawn(command, cwd=REPO, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, bufsize=1)
    except OSError as exc:
        job.log("could not start %s: %s" % (command[0], exc))
        return None
    for line in job.proc.stdout:
        job.log(line.rstrip("\n"))
    return job.proc.wait()


def run_eval_command(spec):
    """The tools/run_eval.py command for a plugin whose evals are JSON. An exact case name is a valid glob."""
    command = [sys.executable, os.path.join("tools", "run_eval.py"), os.path.join("plugins", spec["plugin"]),
               "--host", spec["host"], "--arms", "with" if spec["arms"] == "with" else "with,without",
               "--max-cost-usd", "%g" % spec["max_cost_usd"]]
    for case in spec["cases"]:
        command += ["--case", case]
    if spec["model"]:
        command += ["--model", spec["model"]]
    if spec["effort"]:
        command += ["--reasoning-effort", spec["effort"]]
    if spec.get("judge_host"):
        command += ["--judge-host", spec["judge_host"]]
    if spec.get("stop_file"):
        command += ["--stop-file", spec["stop_file"]]
    return command


def run_runner(job, spec):
    """One tools/run_eval.py process for all the cases. Stop creates the stop file, which makes it kill the host and
    save a partial result; terminate follows only if it has not ended after STOP_GRACE seconds."""
    try:
        code = stream(job, run_eval_command(spec))
    finally:
        if spec.get("stop_file"):
            shutil.rmtree(os.path.dirname(spec["stop_file"]), ignore_errors=True)
    if job.stopping.is_set():
        job.status = "stopped"
    elif code != 0:
        job.log("run_eval.py exited %s. Its last lines say why." % code)
        job.status = "failed"
    else:
        job.status = "done"


def plugin_command(host, action, plugin=None, source=None):
    """The CLI command for an install action, built only from validated parts."""
    exe = shutil.which(HOSTS[host])
    ref = "%s@%s" % (plugin, MARKETPLACE) if plugin else None
    if action == "enable" and host == "copilot":
        return [exe, "plugin", "enable", plugin]  # Copilot enables by name
    if action in ("install", "update", "uninstall", "enable"):
        return [exe, "plugin", action, ref]
    if action == "marketplace-add":
        return [exe, "plugin", "marketplace", "add", REPO if source == "checkout" else GITHUB_SOURCE]
    if action == "marketplace-update":
        return [exe, "plugin", "marketplace", "update", MARKETPLACE]
    if action == "marketplace-remove":
        return [exe, "plugin", "marketplace", "remove", MARKETPLACE]  # no --scope: Claude Code then removes it everywhere
    raise ValueError("unknown action")


def install_all_steps(host, names, listed):
    """(action, plugin) steps that make every catalog plugin ready: install what the host does not list, enable
    what it lists but has disabled, skip the rest whatever its version."""
    steps = []
    for name in names:
        if name not in listed:
            steps.append(("install", name))
        elif not listed[name]["enabled"]:
            steps.append(("enable", name))
    return steps


def scope_refusal(scoped):
    """The message that refuses Remove marketplace while Claude Code lists plugins at project or local scope: each
    plugin, its scope and project folder, and the command to run there. Nothing here is run."""
    lines = ["Remove marketplace runs nothing: these plugins are installed outside your user scope, and `claude plugin "
             "uninstall` defaults to the user scope and fails for them. The runner does not edit a project's settings, "
             "which may be shared with a team. Run each command in its project folder, then try again."]
    for item in scoped:
        where = item["projectPath"] or "<the project folder>"
        lines.append('%s (%s scope, %s): cd "%s" && claude plugin uninstall %s@%s --scope %s'
                     % (item["name"], item["scope"], where, where, item["name"], MARKETPLACE, item["scope"]))
    return "\n".join(lines)


def bulk_steps(host, action, entry, names):
    """The (action, plugin) steps of install-all or marketplace-remove for one host entry from installed(), computed
    here and never taken from the page. Refuses what must not run; the last remove step is ("marketplace-remove", None)."""
    if entry.get("error"):
        raise ValueError("the install state of %s could not be read (%s). Refresh and try again." % (host, entry["error"]))
    if not entry["marketplace"]:
        raise ValueError("register the marketplace in %s first" % host)
    listed = entry["plugins"]
    if action == "install-all":
        return install_all_steps(host, names, listed)
    bad = [p for p in listed if not PLUGIN_NAME.fullmatch(p)]
    if bad:
        raise ValueError("unknown plugin: %s" % bad[0])
    scoped = entry.get("scoped") or []
    if scoped:
        if any(not PLUGIN_NAME.fullmatch(i["name"]) for i in scoped):
            raise ValueError("unknown plugin: %s" % scoped[0]["name"])
        raise ValueError(scope_refusal(scoped))
    # Uninstall first, so a failed uninstall stops the run (run_commands) and the marketplace stays.
    return [("uninstall", p) for p in listed] + [("marketplace-remove", None)]


def run_commands(job, commands, items=None):
    for index, command in enumerate(commands):
        if job.stopping.is_set():
            break
        job.step(index + 1, len(commands), (items or [None] * len(commands))[index])
        code = stream(job, command)
        if code != 0 and not job.stopping.is_set():
            job.status = "failed"
            return
    job.status = "stopped" if job.stopping.is_set() else "done"


def list_json(command, timeout=60):
    """Parsed JSON from a read-only CLI listing, or (None, reason)."""
    try:
        proc = subprocess.run(command, cwd=REPO, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, str(exc)
    if proc.returncode != 0:
        return None, (proc.stderr or proc.stdout).strip()[-300:]
    try:
        return json.loads(proc.stdout), None
    except ValueError:
        return None, "could not read the output of %s" % " ".join(command[1:])


def installed():
    """What each host has: the marketplace registration and this marketplace's plugins."""
    found = {}
    for host, exe_name in install_hosts().items():
        exe = shutil.which(exe_name)
        entry = {"available": bool(exe), "marketplace": None, "plugins": {}, "error": None, "scoped": []}
        if exe:
            plugins, error = list_json([exe, "plugin", "list", "--json"])
            markets, error2 = list_json([exe, "plugin", "marketplace", "list", "--json"])
            entry["error"] = error or error2
            for market in markets or []:
                if isinstance(market, dict) and market.get("name") == MARKETPLACE:
                    entry["marketplace"] = market.get("source") if isinstance(market.get("source"), str) else "registered"
                    if market.get("path"):
                        entry["marketplace"] = "%s %s" % (market.get("source"), market["path"])
            for item in plugins or []:
                if not isinstance(item, dict):
                    continue
                if host == "copilot":
                    name, market = item.get("name"), item.get("marketplace")
                else:
                    name, _, market = (item.get("id") or "").partition("@")
                if market == MARKETPLACE and name:
                    entry["plugins"][name] = {"version": item.get("version"), "enabled": item.get("enabled") is not False}
                    # Claude Code lists a plugin per scope. One installed for a project (or locally) is not touched by
                    # `uninstall`, which defaults to the user scope, so the scope and project folder are kept apart.
                    if host == "claude" and item.get("scope") in ("project", "local"):
                        entry["scoped"].append({"name": name, "scope": item["scope"],
                                                "projectPath": item.get("projectPath") if isinstance(item.get("projectPath"), str) else None})
        found[host] = entry
    return found


def transcript_path(rel):
    """The file a transcript link names, only if it is a .md or .jsonl under plugins/*/evals/results/."""
    rel = rel.replace("\\", "/")
    if not re.match(r"^plugins/[a-z0-9-]+/evals/results/[^/]+/[^/]+\.(md|jsonl)$", rel) or ".." in rel:
        return None
    path = os.path.realpath(os.path.join(REPO, rel))
    root = os.path.realpath(os.path.join(REPO, "plugins"))
    if not path.startswith(root + os.sep) or not os.path.isfile(path):
        return None
    return path


# A transcript is written by the agent under test, so it is untrusted: every character is escaped, and only
# the few shapes Copilot's --share Markdown uses are turned back into markup, by this code and never by
# passing through what the file says. The page that shows it may run no script at all (see TRANSCRIPT_CSP).
TRANSCRIPT_CSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
FENCE = re.compile(r"^\s*(`{3,})")
HEADING = re.compile(r"^(#{1,4})\s+(.*)$")
SUMMARY = re.compile(r"^\s*<summary>(.*)</summary>\s*$")
SUB = re.compile(r"^\s*<sub>(.*)</sub>\s*$")
TOOL_HEADING = re.compile(r"^###\s+`([^`]+)`\s*$")


def inline(text):
    """Escape, then mark up `code` and **bold** in the escaped text, where no tag can hide."""
    out = html.escape(text, quote=True)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    return re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", out)


def render_transcript(markdown, title):
    """Copilot's --share Markdown as a readable page: roles, tool calls, collapsible arguments and output."""
    # Only one of para, quote and items holds lines at a time, so blocks keep the order of the file.
    # items holds one list of lines per item: its label, then its indented continuation lines.
    body, para, quote, items, code = [], [], [], [], []
    fence = ""  # the opening fence while inside a code block; only a bare fence at least as long closes it

    def flush():
        if para:
            body.append("<p>%s</p>" % "<br>".join(inline(p) for p in para))
            para.clear()
        if quote:
            body.append('<blockquote>%s</blockquote>' % "<br>".join(inline(q) for q in quote))
            quote.clear()
        if items:
            body.append("<ul>%s</ul>" % "".join(
                "<li>%s</li>" % "<br>".join(inline(i) for i in item) for item in items))
            items.clear()

    for line in markdown.splitlines():
        if fence:
            if re.match(r"^\s*`{%d,}\s*$" % len(fence), line):
                body.append("<pre><code>%s</code></pre>" % "\n".join(code))
                code.clear()
                fence = ""
            else:
                code.append(html.escape(line))
            continue
        opening = FENCE.match(line)
        if opening:
            flush()
            fence = opening.group(1)
            continue
        stripped = line.strip()
        tool = TOOL_HEADING.match(stripped)
        heading = HEADING.match(stripped)
        summary = SUMMARY.match(line)
        sub = SUB.match(line)
        if stripped in ("<details>", "</details>"):
            flush()
            body.append(stripped)
        elif summary:
            flush()
            body.append("<summary>%s</summary>" % inline(summary.group(1)))
        elif sub:
            flush()
            body.append('<div class="time">%s</div>' % html.escape(sub.group(1)))
        elif tool:
            flush()
            body.append('<h3 class="tool"><span>tool</span> %s</h3>' % html.escape(tool.group(1)))
        elif heading:
            flush()
            level, text = len(heading.group(1)), heading.group(2)
            role = text.strip().lower()
            cls = ' class="role %s"' % role if role in ("user", "copilot", "assistant") else ""
            body.append("<h%d%s>%s</h%d>" % (level, cls, inline(text), level))
        elif stripped == "---":
            flush()
            body.append("<hr>")
        elif stripped.startswith(">"):
            if not quote:
                flush()
            quote.append(stripped.lstrip(">").strip().replace("[!NOTE]", "Note"))
        elif re.match(r"^[-*]\s+", stripped):
            if not items:
                flush()
            items.append([re.sub(r"^[-*]\s+", "", stripped)])
        elif not stripped:
            flush()
        elif items and line[:1].isspace():
            items[-1].append(stripped)
        else:
            if not para:
                flush()
            para.append(stripped)
    flush()
    if fence:
        body.append("<pre><code>%s</code></pre>" % "\n".join(code))
    return TRANSCRIPT_PAGE.replace("__TITLE__", html.escape(title)).replace("__BODY__", "\n".join(body))


TRANSCRIPT_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root{--bg:#f6f7fb;--panel:#fff;--ink:#151a2d;--muted:#5b6380;--line:#dde2ee;--accent:#2f4bd8;--user:#e6eafd;--bot:#e1f3ea;--tool:#efe8fb;color-scheme:light}
@media (prefers-color-scheme: dark){:root{--bg:#0f1220;--panel:#171b2e;--ink:#e7eaf6;--muted:#9aa3c2;--line:#2a3050;--accent:#8fa2ff;--user:#232b55;--bot:#123425;--tool:#2a2148;color-scheme:dark}}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:980px;margin:0 auto;padding:24px 16px 64px}
.path{font:12px ui-monospace,Menlo,Consolas,monospace;color:var(--muted);overflow-wrap:anywhere}
h1{font-size:1.5rem;margin:.2em 0 .6em} h2{font-size:1.2rem} h3{font-size:1rem;margin:1.2em 0 .4em}
h3.role{display:inline-block;padding:3px 12px;border-radius:999px}
h3.role.user{background:var(--user)} h3.role.copilot,h3.role.assistant{background:var(--bot)}
h3.tool{font:600 .9rem ui-monospace,Menlo,Consolas,monospace;background:var(--tool);padding:6px 10px;border-radius:8px}
h3.tool span{font:500 .7rem system-ui,sans-serif;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);margin-right:6px}
.time{font:12px ui-monospace,Menlo,Consolas,monospace;color:var(--muted);margin-top:14px}
hr{border:0;border-top:1px solid var(--line);margin:14px 0}
blockquote{margin:0 0 12px;padding:10px 14px;background:var(--panel);border:1px solid var(--line);border-radius:8px;color:var(--muted);font-size:.9rem}
details{margin:6px 0;background:var(--panel);border:1px solid var(--line);border-radius:8px}
summary{cursor:pointer;padding:6px 10px;color:var(--muted);font-size:.85rem}
pre{margin:0;padding:10px 12px;overflow-x:auto;font:12px/1.5 ui-monospace,Menlo,Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere}
details pre{border-top:1px solid var(--line)}
p{margin:.4em 0;max-width:80ch} code{font:12.5px ui-monospace,Menlo,Consolas,monospace;background:var(--panel);padding:1px 5px;border-radius:4px}
</style></head><body><main><div class="path">__TITLE__</div>
__BODY__
</main></body></html>
"""


def results_signature(repo=None):
    """(signature, count) of the eval result files under results/ and archive/: SHA-1 over each file's
    repository-relative path, mtime and size. It reads no file contents, so the page can ask every few
    seconds. A file that vanishes between the listing and its stat is left out."""
    repo = repo or REPO
    entries = []
    for path in board.result_files(repo):
        try:
            st = os.stat(path)
        except OSError:
            continue
        entries.append((os.path.relpath(path, repo).replace(os.sep, "/"), st.st_mtime_ns, st.st_size))
    entries.sort()
    return hashlib.sha1(json.dumps(entries).encode("utf-8")).hexdigest(), len(entries)


# ---------------------------------------------------------------------------------------------------------
# Review: the graders a person decides after a tools/run_eval.py run

REVIEW_LOCK = threading.Lock()
LOCK_NAME = ".review.lock"
LOCK_WAIT = 5.0    # seconds to wait for another process's lock
LOCK_STALE = 60.0  # a lock file older than this is left over from a process that died
STAMP = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
REVIEW_CAPS = {"explanation": 20000, "reviewer": 120}


def listed_plugins(repo=None):
    """The plugins the marketplace lists, by name."""
    try:
        market = build_catalog.read_json(os.path.join(repo or REPO, build_catalog.MARKETPLACE_FILE))
    except build_catalog.CatalogError as exc:
        raise ValueError("cannot read the marketplace: %s" % exc)
    return [p["name"] for p in market.get("plugins") or []
            if isinstance(p, dict) and isinstance(p.get("name"), str) and PLUGIN_NAME.match(p["name"])]


def results_folder(repo, plugin, stamp):
    """plugins/<plugin>/evals/results/<stamp>, for a listed plugin and a stamp that is a folder there holding a
    result. Every part of the path is an entry the server itself listed (the marketplace's plugins, the folders of
    results/), never a string from the request, so nothing else can be opened for a review."""
    if not isinstance(plugin, str) or not isinstance(stamp, str):
        raise ValueError("name a plugin and a results folder")
    known = next((name for name in listed_plugins(repo) if name == plugin), None)
    if known is None:
        raise ValueError("unknown plugin: %s" % (plugin if len(plugin) < 80 else "?"))
    base = os.path.join(repo, "plugins", known, "evals", "results")
    try:
        folders = os.listdir(base)
    except OSError:
        folders = []
    folder_name = next((name for name in folders if name == stamp and STAMP.match(name)), None)
    if folder_name is None:
        raise ValueError("no such results folder: %s" % (stamp if len(stamp) < 80 else "?"))
    folder = os.path.join(base, folder_name)
    if not os.path.isfile(os.path.join(folder, "aggregate-result.json")):
        raise ValueError("no such results folder: %s" % folder_name)
    return folder


class review_file_lock:
    """A lock between Skill Manager processes (REVIEW_LOCK only covers threads of one): a file created with
    O_CREAT|O_EXCL in the results folder. It waits about LOCK_WAIT seconds, then refuses with a clear message; a lock
    older than LOCK_STALE seconds is taken over; whoever created it removes it, always."""

    def __init__(self, folder):
        self.path = os.path.join(folder, LOCK_NAME)
        self.held = False

    def __enter__(self):
        deadline = time.time() + LOCK_WAIT
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.path) > LOCK_STALE:
                        os.remove(self.path)
                        continue
                except OSError:
                    continue  # it vanished between the two calls: try to create it again
                if time.time() >= deadline:
                    raise RuntimeError("another Skill Manager is saving a review of this result; try again in a moment")
                time.sleep(0.05)
                continue
            os.close(fd)
            self.held = True
            return self

    def __exit__(self, *exc):
        if self.held:
            try:
                os.remove(self.path)
            except OSError:
                pass
            self.held = False
        return False


def read_json_file(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _text(value):
    return run_eval.cap(value if isinstance(value, str) else "", run_eval.SCREEN_CAP, "text")


def review_entry(plugin, stamp, doc, case, arm, run, grader, evidence, time_of_run):
    details = (evidence.get("graders") or {}).get(grader["id"]) or {}
    texts = {"prompt": evidence.get("prompt"), "reply": evidence.get("reply"), "diff": evidence.get("diff")}
    cut = [k for k, v in texts.items() if isinstance(v, str) and len(v) > run_eval.SCREEN_CAP]
    judge = grader.get("verdict") if grader.get("kind") == "llm" and isinstance(grader.get("verdict"), dict) else None
    transcript = run.get("transcript")
    safe = isinstance(transcript, str) and transcript == os.path.basename(transcript) and transcript.endswith((".jsonl", ".md"))
    focus = details.get("focus") if isinstance(details.get("focus"), dict) else None
    entry = {
        "plugin": plugin, "stamp": stamp, "case": case.get("name"), "owner": case.get("owner"),
        "host": doc.get("host") or "claude", "time": time_of_run, "arm": arm, "run": run.get("run"),
        "grader": grader["id"], "kind": grader.get("kind"), "type": grader.get("type") or details.get("type"),
        "rubric": details.get("rubric") if isinstance(details.get("rubric"), dict) else None,
        "question": details.get("question"), "expected": _text(evidence.get("expected")),
        "judge": judge, "hints": [str(h)[:300] for h in details.get("hints") or []][:10],
        "prompt": _text(texts["prompt"]), "reply": _text(texts["reply"]), "diff": _text(texts["diff"]),
        "toolCalls": [{"tool": str(c.get("tool")), "input": _text(c.get("input"))}
                      for c in (evidence.get("toolCalls") or []) if isinstance(c, dict)],
        "toolCallsVerified": bool(evidence.get("toolCallsVerified")),
        "focus": {"path": str(focus.get("path")), "text": _text(focus.get("text"))} if focus else None,
        "transcript": "plugins/%s/evals/results/%s/%s" % (plugin, stamp, transcript) if safe else None,
        "notes": (["The %s is cut to %d characters." % (", ".join(cut), run_eval.SCREEN_CAP)] if cut else []) +
                 ([] if evidence else ["The evidence file of this run is missing."]) +
                 (["Tool events are not verified for this host; the hints are not a verdict."]
                  if evidence and not evidence.get("toolCallsVerified") else []),
    }
    return entry


def list_reviews(repo=None):
    """Every grader still waiting for a person under plugins/*/evals/results/, newest run first, with its evidence."""
    repo = repo or REPO
    found = []
    for plugin in listed_plugins(repo):
        pattern = os.path.join(repo, "plugins", plugin, "evals", "results", "*", "aggregate-result.json")
        for path in glob.glob(pattern):
            try:
                doc = read_json_file(path)
            except (OSError, ValueError):
                continue
            if not isinstance(doc, dict):
                continue
            folder = os.path.dirname(path)
            stamp = os.path.basename(folder)
            when = board.stamp_time(stamp, path)
            for case in doc.get("cases") or []:
                for arm in ("with", "without"):
                    for run in (case.get("arms") or {}).get(arm) or []:
                        waiting = [g for g in run.get("graders") or []
                                   if isinstance(g, dict) and (g.get("review") or {}).get("status") == "pending"]
                        if not waiting:
                            continue
                        name = run.get("evidence")
                        try:
                            ok = isinstance(name, str) and name == os.path.basename(name) and name.endswith(".json")
                            evidence = read_json_file(os.path.join(folder, name)) if ok else {}
                        except (OSError, ValueError):
                            evidence = {}
                        for grader in waiting:
                            found.append(review_entry(plugin, stamp, doc, case, arm, run, grader,
                                                      evidence if isinstance(evidence, dict) else {}, when))
    found.sort(key=lambda r: (-(r["time"] or 0), r["plugin"], str(r["case"]), r["arm"], r["run"] or 0, r["grader"]))
    return found


def submit_review(body, repo=None):
    """Store a person's verdict for one pending grader and recompute the scores of its run, case and result.

    ValueError says why a request is refused; RuntimeError means the grader was already decided. Nothing is written
    on a refusal."""
    repo = repo or REPO
    folder = results_folder(repo, body.get("plugin"), body.get("stamp"))
    case_name, arm, number, grader_id = (body.get(k) for k in ("case", "arm", "run", "grader"))
    if not isinstance(case_name, str) or not isinstance(grader_id, str):
        raise ValueError("name the case and the grader")
    if arm not in ("with", "without"):
        raise ValueError("arm must be with or without")
    if not isinstance(number, int) or isinstance(number, bool) or number < 1:
        raise ValueError("run must be a whole number from 1")
    human = {}
    for key in ("explanation", "verdict", "reviewer"):
        value = body.get(key)
        if not isinstance(value, str):
            raise ValueError("%s is required" % key)
        human[key] = value.strip() if key != "verdict" else value
        if key in REVIEW_CAPS and len(human[key]) > REVIEW_CAPS[key]:
            raise ValueError("%s is longer than %d characters" % (key, REVIEW_CAPS[key]))
    problems = definitions.check_verdict("human", human)
    if problems:
        raise ValueError("; ".join(problems))
    path = os.path.join(folder, "aggregate-result.json")
    with REVIEW_LOCK, review_file_lock(folder):
        try:
            doc = read_json_file(path)
        except (OSError, ValueError):
            raise ValueError("the result file cannot be read")
        case = next((c for c in doc.get("cases") or [] if isinstance(c, dict) and c.get("name") == case_name), None)
        runs = ((case or {}).get("arms") or {}).get(arm) or []
        if case is None or number > len(runs):
            raise ValueError("no such run: %s, %s arm, run %s" % (case_name, arm, number))
        run = runs[number - 1]
        grader = next((g for g in run.get("graders") or [] if isinstance(g, dict) and g.get("id") == grader_id), None)
        review = (grader or {}).get("review") if isinstance((grader or {}).get("review"), dict) else {}
        if grader is None or review.get("status") not in ("pending", "done"):
            raise ValueError("grader %s is not waiting for review" % grader_id)
        if review["status"] == "done":
            by = (review.get("human") or {}).get("reviewer", "someone")
            raise RuntimeError("grader %s was already decided by %s" % (grader_id, by))
        grader["review"] = {"status": "done", "human": human, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        run_eval.summarize(doc)
        tmp = os.path.join(folder, ".aggregate-result.%d.tmp" % os.getpid())
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    return {"ok": True, "score": run.get("score"), "caseScore": case["aggregates"].get("score"),
            "pending": len(run.get("pendingReview") or []), "overallScore": doc["aggregates"].get("overallScore")}


class Manager:
    """The state the handlers share: the token and at most one job."""

    def __init__(self, token):
        self.token = token
        self.lock = threading.Lock()
        self.job = None

    def catalog(self):
        return board.catalog()

    def api_catalog(self):
        """catalog.json's schema, with the local runs in results/ as well as the archived ones."""
        return build_catalog.build(REPO, include_local=True)

    def state(self):
        return {"plugins": self.catalog(), "results": board.load_results(board.result_files()), "hosts": board.HOSTS}

    def _claim(self, spec, target):
        with self.lock:
            if self.job and self.job.status == "running":
                raise RuntimeError("another job is in progress")
            job = Job(spec)
            self.job = job
        def guarded():
            # Whatever goes wrong, the job ends: a job left "running" would block every later one.
            try:
                target(job)
            except BaseException as exc:  # noqa: B902 -- report it, never leave the job running
                job.log("the job stopped on an unexpected error: %s: %s" % (type(exc).__name__, exc))
                job.status = "failed"
            finally:
                if job.status == "running":
                    job.status = "failed"
        threading.Thread(target=guarded, daemon=True).start()
        return job.snapshot()

    def run_eval(self, body):
        catalog = {p["name"]: p for p in self.catalog()}
        plugin = str(body.get("plugin", ""))
        if plugin not in catalog:
            raise ValueError("unknown plugin: %s" % plugin)
        kinds = {c["name"]: c["kind"] for c in catalog[plugin]["cases"]}
        cases = body.get("cases") or ([body["case"]] if body.get("case") else [])
        if not isinstance(cases, list) or not cases or len(cases) > 100:
            raise ValueError("name one case, or a list of cases")
        cases = [str(c) for c in cases]
        unknown = [c for c in cases if c not in kinds]
        if unknown:
            raise ValueError("unknown case: %s/%s" % (plugin, unknown[0]))
        host = body.get("host")
        if host not in HOSTS:
            raise ValueError("host must be one of: %s" % ", ".join(HOSTS))
        judge_host = body.get("judge_host")
        if judge_host is not None:
            judge_host = str(judge_host).strip()
            if judge_host:
                if judge_host not in HOSTS:
                    raise ValueError("judge_host must be one of: %s" % ", ".join(HOSTS))
                if not eval_hosts.get(judge_host).can_judge:
                    raise ValueError("%s cannot run as the LLM judge" % eval_hosts.get(judge_host).label)
            else:
                judge_host = None
        arms = body.get("arms", "both")
        if arms not in ("both", "with"):
            raise ValueError("arms must be both or with")
        model = str(body.get("model") or "").strip()
        if model and not MODEL.match(model):
            raise ValueError("model names are letters, digits and . _ : -")
        effort = str(body.get("effort") or "").strip()
        if effort and effort not in eval_hosts.get(host).efforts:
            raise ValueError("unknown reasoning effort")
        try:
            cost = float(body.get("max_cost_usd", 2))
        except (TypeError, ValueError):
            raise ValueError("cost ceiling must be a number")
        if not 0 < cost <= 50:
            raise ValueError("cost ceiling must be between 0 and 50 USD")
        if not shutil.which(HOSTS[host]):
            raise ValueError("%s is not on PATH" % HOSTS[host])
        title = cases[0] if len(cases) == 1 else "%s: %d cases" % (body.get("label") or plugin, len(cases))
        spec = {"kind": "eval", "title": title, "plugin": plugin, "cases": cases, "host": host, "arms": arms,
                "model": model, "effort": effort, "judge_host": judge_host, "max_cost_usd": cost}
        spec["stop_file"] = os.path.join(tempfile.mkdtemp(prefix="skill-manager-stop-"), "stop")
        return self._claim(spec, lambda job: run_runner(job, spec))

    def run_install(self, body):
        host = body.get("host")
        if host not in HOSTS:
            raise ValueError("host must be one of: %s" % ", ".join(HOSTS))
        if host not in install_hosts():
            raise ValueError("plugin install is not supported for %s" % host)
        if not shutil.which(HOSTS[host]):
            raise ValueError("%s is not on PATH" % HOSTS[host])
        action = body.get("action")
        names = [p["name"] for p in self.catalog()]
        if action in ("install", "update", "uninstall", "enable"):
            plugins = body.get("plugins") or ([body["plugin"]] if body.get("plugin") else [])
            if not isinstance(plugins, list) or not plugins:
                raise ValueError("name a plugin")
            plugins = [str(p) for p in plugins]
            if action in ("enable", "uninstall"):
                # Only what this host lists from this marketplace, which includes a plugin the checkout
                # no longer has. The name still has to look like a plugin name.
                listed = installed()[host]["plugins"]
                bad = [p for p in plugins if p not in listed or not PLUGIN_NAME.fullmatch(p)]
            else:
                bad = [p for p in plugins if p not in names]
            if bad:
                raise ValueError("unknown plugin: %s" % bad[0])
            commands = [plugin_command(host, action, p) for p in plugins]
            items = plugins
            title = "%s %s" % (action, plugins[0] if len(plugins) == 1 else "%d plugins" % len(plugins))
        elif action == "marketplace-add":
            source = body.get("source")
            if source not in ("checkout", "github"):
                raise ValueError("source must be checkout or github")
            commands = [plugin_command(host, action, source=source)]
            items = None
            title = "register the marketplace from %s" % ("this checkout" if source == "checkout" else GITHUB_SOURCE)
        elif action == "marketplace-update":
            commands = [plugin_command(host, action)]
            items = None
            title = "update the marketplace"
        elif action in ("install-all", "marketplace-remove"):
            # The page sends {host, action, expect}: `expect` is the list it showed for confirmation. The steps come
            # from what the host lists now, and run only if they are exactly that list. A `plugins` field is ignored.
            expect = body.get("expect")
            if not isinstance(expect, list):
                raise ValueError("the page must send the steps it showed (expect); reload the page")
            steps = bulk_steps(host, action, installed()[host], names)
            if [[a, p] for a, p in steps] != expect:
                raise ValueError("the installed plugins changed since this page showed them; "
                                 "review the new list and confirm again")
            if action == "install-all":
                if not steps:
                    raise ValueError("every plugin is already installed and enabled")
                title = "install all: %d plugin%s" % (len(steps), "" if len(steps) == 1 else "s")
            else:
                title = "remove the marketplace"
            commands = [plugin_command(host, a, p) for a, p in steps]
            items = [p for _, p in steps]
        else:
            raise ValueError("unknown action")
        spec = {"kind": "install", "title": title, "host": host}
        return self._claim(spec, lambda job: run_commands(job, commands, items))


def make_handler(state, port_ref):
    class Handler(BaseHTTPRequestHandler):
        server_version = "SkillManager/1"

        def log_message(self, fmt, *args):  # keep the terminal for the job's own output
            pass

        def _host_ok(self):
            host = (self.headers.get("Host") or "").lower()
            return host in ("127.0.0.1:%d" % port_ref[0], "localhost:%d" % port_ref[0])

        def _send(self, code, payload, kind="application/json; charset=utf-8", csp=None):
            data = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if csp:
                self.send_header("Content-Security-Policy", csp)
            self.end_headers()
            self.wfile.write(data)

        def _authorized(self, url):
            if not self._host_ok():
                return False
            if url.path.startswith("/api/"):
                return secrets.compare_digest(self.headers.get("X-Board-Token", ""), state.token)
            return secrets.compare_digest((parse_qs(url.query).get("token") or [""])[0], state.token)

        def do_GET(self):
            url = urlparse(self.path)
            if not self._authorized(url):
                return self._send(403, {"error": "forbidden: open the URL printed by the server"})
            if url.path == "/":
                # The signature is taken before the results are read: a result written in between only
                # makes the page's first poll redraw once more, and is never missed.
                signature = results_signature()[0]
                page = board.board(state.catalog(), board.load_results(board.result_files()),
                                   {"token": state.token, "signature": signature})
                return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
            if url.path == "/transcript":
                path = transcript_path((parse_qs(url.query).get("file") or [""])[0])
                if not path:
                    return self._send(404, {"error": "no such transcript"})
                with open(path, "rb") as fh:
                    data = fh.read()
                if path.endswith(".md") and "raw" not in parse_qs(url.query):
                    page = render_transcript(data.decode("utf-8", "replace"), os.path.relpath(path, REPO))
                    return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8", csp=TRANSCRIPT_CSP)
                return self._send(200, data, "text/plain; charset=utf-8")
            if url.path == "/api/state":
                return self._send(200, state.state())
            if url.path == "/api/catalog":
                try:
                    return self._send(200, state.api_catalog())
                except build_catalog.CatalogError as exc:
                    return self._send(500, {"error": str(exc)})
            if url.path == "/api/results":
                signature, count = results_signature()
                return self._send(200, {"signature": signature, "count": count})
            if url.path == "/api/installed":
                return self._send(200, installed())
            if url.path == "/api/reviews":
                try:
                    return self._send(200, {"reviews": list_reviews()})
                except ValueError as exc:
                    return self._send(500, {"error": str(exc)})
            if url.path == "/api/job":
                return self._send(200, state.job.snapshot() if state.job else {"status": "idle"})
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            url = urlparse(self.path)
            if not self._authorized(url) or not url.path.startswith("/api/"):
                return self._send(403, {"error": "forbidden"})
            length = int(self.headers.get("Content-Length") or 0)
            if length > (70000 if url.path == "/api/review" else 10000):
                return self._send(413, {"error": "request too large"})
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("expected a JSON object")
            except ValueError as exc:
                return self._send(400, {"error": "bad JSON: %s" % exc})
            if url.path in ("/api/run", "/api/install"):
                try:
                    start = state.run_eval if url.path == "/api/run" else state.run_install
                    return self._send(200, start(body))
                except ValueError as exc:
                    return self._send(400, {"error": str(exc)})
                except RuntimeError as exc:
                    return self._send(409, {"error": str(exc)})
            if url.path == "/api/review":
                try:
                    return self._send(200, submit_review(body))
                except ValueError as exc:
                    return self._send(400, {"error": str(exc)})
                except RuntimeError as exc:
                    return self._send(409, {"error": str(exc)})
            job = state.job
            if url.path == "/api/answer":
                if not job:
                    return self._send(409, {"error": "no question is waiting"})
                refused = job.answer(body.get("id"), body.get("reply"))
                if refused:
                    return self._send(400 if refused.startswith("answer one of") else 409, {"error": refused})
                return self._send(200, {"ok": True})
            if url.path == "/api/stop":
                if not job or job.status != "running":
                    return self._send(409, {"error": "nothing is running"})
                job.stop()
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "not found"})

    return Handler


def serve(port=0, token=None):
    """(server, url) for a server on 127.0.0.1; call serve_forever() on it."""
    state = Manager(token or secrets.token_urlsafe(24))
    port_ref = [port]
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state, port_ref))
    port_ref[0] = server.server_address[1]
    server.board = state
    return server, "http://127.0.0.1:%d/?token=%s" % (port_ref[0], state.token)


def reap(proc, patience=3.0):
    """Wait for a stopped job's child so it is gone, not a zombie, when the engine exits; kill it if it will not go."""
    if proc is None:
        return
    for timeout in (patience, 1.0):
        try:
            proc.wait(timeout=timeout)
            return
        except subprocess.TimeoutExpired:
            proc.kill()
        except OSError:
            return


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: any free one)")
    parser.add_argument("--no-open", action="store_true", help="do not open the browser")
    args = parser.parse_args(argv)
    server, url = serve(args.port)
    print("Skill manager: %s" % url)
    print("Only this machine can reach it. Press Ctrl+C to stop.")
    if not args.no_open:
        webbrowser.open(url)
    # SIGTERM stops the engine the way Ctrl+C does, so a `kill` from outside, or the extension closing, ends a
    # running job (and its child) instead of orphaning it. Handlers can only be set from the main thread.
    def interrupt(signum, frame):
        raise KeyboardInterrupt

    previous = None
    try:
        previous = signal.signal(signal.SIGTERM, interrupt)
    except (AttributeError, ValueError):
        pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        if server.board.job and server.board.job.status == "running":
            server.board.job.stop()
            reap(server.board.job.proc)
        print("\nstopped")
    finally:
        server.server_close()
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)
    return 0


if __name__ == "__main__":
    sys.exit(main())
