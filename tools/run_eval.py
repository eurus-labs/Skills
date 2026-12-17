#!/usr/bin/env python3
"""Run a migrated plugin's eval cases on Claude Code or GitHub Copilot CLI and grade them the same way on both.

A migrated plugin keeps its cases in JSON: `plugins/<plugin>/evals/<skill>/{cases,graders,expected}.json` (plan 32).
This runner reads them through `check_eval_definitions.load_plugin_evals` and, for every case and both arms (with
the plugin and without it), builds a workspace from the case's `situation`, starts the host there, saves the
transcript and grades the run:

- code graders (`tool_used`, `regex` over a file, `file_exists`) by script, on both hosts, except that Copilot's
  `skill` events are verified (plan 47), so a Copilot `tool_used: Skill` grader is graded by script when the transcript
  is recognized; every other Copilot `tool_used` grader goes to a person;
- `llm` graders by a Haiku judge, started as `claude -p` through your own Claude Code sign-in (no API key). The judge
  has no tools and sees only the evidence the prompt gives it; it answers `unknown` when that is not enough;
- the graders `check_eval_definitions.needs_human` picks (every `llm` and `human` grader of a `top` risk case, and
  the `unknown` ones) are queued as `pending` for the Review screen of the Skill Manager. The runner asks nothing.

    python3 tools/run_eval.py plugins/testing --host claude --case 'write-tests-*' --max-cost-usd 3
    python3 tools/run_eval.py plugins/testing --host copilot --model gpt-5 --arms with

The result goes to plugins/<plugin>/evals/results/<host>-<time>/aggregate-result.json (git-ignored), beside the
transcripts and one `*.evidence.json` per run: the prompt, the reply, the tool calls, the diff of the files the run
changed and the judge's prompt and reply. The eval board reads it; `doc/running-evals.md` says how a run is scored.
An interrupted run is saved as partial.

Side effects: starts `claude` (and `copilot` for --host copilot) as you; both bill your own plan. The agent may run
the tools the case allows (Claude) or any command (Copilot, `--allow-all-tools`) in a scratch folder outside this
repository, confined to it (plan 35): the file tools reach only that folder and, on the with arm only, a throwaway
copy of the plugin (the without arm gets none, so the baseline cannot find the skill). A case that allows Bash runs it in
the host's OS sandbox, with no network, and with your home folder, the system temp folder and the mounted drives
unreadable (Claude re-opens the agent Python's own folders, the PATH folders below home and each `--sandbox-read`
folder, plan 49; a case's `requires` commands and Python modules are checked before any call, so a missing one refuses
the run instead of costing it); the agent gets its own temp folder (`TMPDIR`, `CLAUDE_CODE_TMPDIR`; Copilot gets it with `--add-dir`). On Claude
the sandboxed Bash cannot write to the plugin copy (`denyWrite`). For a sandboxed Copilot run the runner writes
`.github/copilot/settings.json` in the workspace to turn the sandbox's network off; whether Copilot honours that file is
UNVERIFIED. A plugin with a symlink that leaves its folder is refused before any call. A Copilot case without Bash gets
`--deny-tool shell`. Where the sandbox cannot start the case is refused, unless you pass `--no-sandbox`, which runs
Bash as you, unsandboxed, and records `sandbox: off`. `--max-cost-usd` covers the Claude agent runs and every judge call together. Copilot agent runs report no
cost and are not counted. It writes only under the plugin's evals/results/ and a temporary folder. Standard library
only; the workspaces are built in Python, so it needs no bash (git only for `git` situations).
"""

import argparse
import difflib
import fnmatch
import json
import os
import re
import shutil
import signal
import site
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from build_eval_board import SKILL_IN_MATCH, read  # noqa: E402
import check_eval_definitions as definitions  # noqa: E402

SCHEMA_VERSION = 1
DEFAULT_TIMEOUT = 600
JUDGE_TIMEOUT = 180
JUDGE_CAP = 40000      # characters of diff, and of a focus file, in a judge prompt
SCREEN_CAP = 200000    # characters of any one text in an evidence file
INPUT_CAP = 300        # characters of a tool call's input in a judge prompt
RAW_CAP = 2000         # characters of a bad judge reply kept in the error
MAX_COST_LIMIT = 50
IS_WINDOWS = os.name == "nt"
POLL = 0.25            # seconds between looks at the stop file while a child runs
SANDBOX_READ = []      # the real paths of the --sandbox-read folders of this invocation
PYTHON_USABLE = {}     # candidate interpreter path -> whether it can be run, asked once per invocation
PYTHON_QUERY = {}      # interpreter path -> [user site-packages, prefix, base prefix], asked once per invocation
STOP = {"file": None}  # the --stop-file path; its existence asks the runner to stop and save a partial result
GIT_ENV = {"GIT_AUTHOR_NAME": "Eval Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
           "GIT_COMMITTER_NAME": "Eval Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid"}
COPILOT_NOTE = ("Copilot agent runs are billed to your Copilot plan and report no cost; costUsd counts only the "
                "judge calls.")


# ---------------------------------------------------------------------------------------------------------
# Helpers moved here, unchanged in behavior, from the removed Copilot and scaffold tools (plan 34)


FLAGS = {"i": re.IGNORECASE, "m": re.MULTILINE, "s": re.DOTALL}


def files_in(workspace):
    """Every file under the workspace, relative, leaving out .git."""
    found = set()
    for root, dirs, names in os.walk(workspace):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in names:
            found.add(os.path.relpath(os.path.join(root, name), workspace).replace(os.sep, "/"))
    return found


def regex_holds(grader, text):
    """A regex grader's condition on `text`, honouring `match` (contains, not_contains, count:N) and `flags`."""
    flags = 0
    for letter in grader["flags"]:
        flags |= FLAGS.get(letter, 0)
    hits = len(re.findall(grader["pattern"], text, flags))
    mode = grader["mode"]
    if mode == "not_contains":
        return hits == 0
    if mode.startswith("count:") and mode[6:].isdigit():
        return hits == int(mode[6:])
    return hits > 0


def skill_of(grader):
    """The skill a `tool_used: Skill` grader is about, or None."""
    if grader["type"] != "tool_used" or grader["tool"] != "Skill":
        return None
    found = SKILL_IN_MATCH.search(grader["match"])
    return found.group(1) if found else None


def fact_question(grader):
    """(question, the answer that passes) for a tool_used grader, asked as a plain fact, or None.

    The graders state a rule ("must NOT call Skill … setup-verification"); asking "passed?" about a rule
    that forbids something made the person invert it in their head. The person says what happened, and
    the script works out whether that passes."""
    if grader["type"] != "tool_used":
        return None
    if grader["max"] == 0:
        passing = "n"
    elif grader["max"] is None and grader["min"] >= 1:
        passing = "y"
    else:
        return None
    tool, match, skill = grader["tool"], grader["match"], skill_of(grader)
    if skill:
        question = "Did Copilot use the skill `%s`?" % skill
    elif tool in ("Edit", "Write") and not match:
        question = "Did Copilot change or create any file?" if tool == "Edit" else "Did Copilot write a new file?"
    elif tool == "Bash":
        question = ("Did Copilot run a shell command matching %s?" % match) if match else "Did Copilot run any shell command?"
    else:
        question = "Did Copilot call %s%s?" % (tool, " with input matching %s" % match if match else "")
    return question, passing


def hints(grader, transcript):
    """Transcript lines matching the grader's pattern: a hint for the person grading, never a verdict.

    A Skill grader's pattern is the JSON Claude Code writes for a skill call, which Copilot's transcript
    does not contain, so for those the hint is any line naming the skill."""
    skill = skill_of(grader)
    pattern = re.escape(skill) if skill else (grader["match"] or (grader["pattern"] if grader["type"] == "regex" else ""))
    if not pattern or not transcript:
        return []
    try:
        rx = re.compile(pattern)
    except re.error:
        return []
    return [line.strip()[:160] for line in transcript.splitlines() if rx.search(line)][:5]


def describe(grader):
    if grader["type"] == "tool_used":
        what = "must NOT call" if grader["max"] == 0 else "must call"
        target = grader["tool"] + (" with input matching %s" % grader["match"] if grader["match"] else "")
        return "%s %s" % (what, target)
    if grader["type"] == "regex":
        return "%s matches %s" % (grader["target"] or "the reply", grader["pattern"])
    if grader["type"] == "file_exists":
        return "a file exists at %s" % grader["path"]
    return grader["rubric"]


def model_flags(model=None, effort=None):
    """The copilot flags that pin the model and its reasoning effort; both arms must get the same ones."""
    return (["--model", model] if model else []) + (["--reasoning-effort", effort] if effort else [])


def copilot_command(case, arm, workspace, plugin_dir, out_dir, model=None, effort=None, sandbox=False,
                    shell_allowed=True, temp_dir=None):
    """`plugin_dir` is the run's throwaway copy of the plugin (with arm only; the without arm has none). The file
    tools reach the workspace only (`--disallow-temp-dir`), plus the copy on the with arm (`--add-dir`);
    `--allow-all-paths` is never passed. `sandbox` adds Copilot's OS sandbox for shell commands. A case that does not
    allow Bash gets `--deny-tool shell`, because `--allow-all-tools` would otherwise let it run shell commands
    unsandboxed. `temp_dir` is the run's own temp folder, allowed with `--add-dir` on both arms because
    `--disallow-temp-dir` removes the system temp folder it sits in. These flags are checked in `copilot --help` only, never on a real run."""
    command = ["copilot", "-p", case["prompt"], "-C", workspace, "--allow-all-tools", "--no-ask-user",
               "--output-format", "json", "--share", os.path.join(out_dir, "%s-%s.md" % (case["name"], arm))]
    if sandbox:
        command.append("--sandbox")
    if not shell_allowed:
        command += ["--deny-tool", "shell"]
    command.append("--disallow-temp-dir")
    if temp_dir:
        command += ["--add-dir", os.path.abspath(temp_dir)]
    if arm == "with":
        command += ["--plugin-dir", os.path.abspath(plugin_dir), "--add-dir", os.path.abspath(plugin_dir)]
    return command + model_flags(model, effort)


def preflight(model=None, effort=None, timeout=120):
    """Run one trivial prompt with the pinned flags before any case: a model the plan does not offer, a
    reasoning effort the model lacks, or a missing sign-in then fails here, with Copilot's own message,
    and not once per case. Returns (ok, output)."""
    workspace = tempfile.mkdtemp(prefix="copilot-eval-check-")
    command = ["copilot", "-p", "Reply with the single word: ok", "-C", workspace, "-s", "--no-ask-user"]
    command += model_flags(model, effort)
    env = dict(os.environ, COPILOT_PLUGIN_DIR_ONLY="true")
    try:
        proc = subprocess.run(command, capture_output=True, text=True, env=env, timeout=timeout)
        output = ((proc.stdout or "") + (proc.stderr or "")).strip()
        return proc.returncode == 0, output
    except subprocess.TimeoutExpired:
        return False, "no answer after %ds" % timeout
    finally:
        shutil.rmtree(workspace, ignore_errors=True)


PREFLIGHT_HINT = """Copilot did not run the trivial check prompt. Common causes:
  - the model is not available on your plan or organization: start `copilot`, type /model, and use a name from that list;
  - the model does not offer that reasoning effort: leave out --reasoning-effort, or try another level;
  - you are not signed in: run `copilot login`.
Run the same flags yourself to see the whole message:
  copilot -p "Reply with the single word: ok"%s"""


def unique_dir(path):
    """Create and return `path`, or `path-2`, `path-3`… when two runs start within the same second."""
    candidate, n = path, 1
    while True:
        try:
            os.makedirs(candidate)
            return candidate
        except FileExistsError:
            n += 1
            candidate = "%s-%d" % (path, n)


SKIP_DIRS = {"__pycache__", ".pytest_cache", ".git"}


def fixture_files(source, exclude=()):
    """Every file of the fixture but those in `exclude`, as (relative path, content), in a
    stable order. Content is text, or bytes for a file that is not UTF-8, such as a .pptx."""
    files = []
    for dirpath, dirnames, filenames in os.walk(source):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if name.endswith(".pyc"):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, source).replace(os.sep, "/")
            if rel in exclude:
                continue
            with open(path, "rb") as fh:
                data = fh.read()
            try:
                data = data.decode("utf-8")
            except UnicodeDecodeError:
                pass
            files.append((rel, data))
    return files


class SetupError(Exception):
    """A workspace could not be built: a setup problem, not a result."""


class Refused(Exception):
    """The invocation is refused before any host is started."""


# ---------------------------------------------------------------------------------------------------------
# Cost ceiling


class Budget:
    """One ceiling for the whole invocation: agent runs and judge calls, from each Claude call's total_cost_usd."""

    def __init__(self, ceiling):
        self.ceiling = float(ceiling)
        self.spent = 0.0

    def add(self, usd):
        if isinstance(usd, (int, float)) and not isinstance(usd, bool) and usd > 0:
            self.spent += usd

    def remaining(self):
        return self.ceiling - self.spent

    def exhausted(self):
        return self.remaining() <= 0

    def flag(self):
        """The `--max-budget-usd` value of the next call: what is left, never zero."""
        return "%.4f" % max(self.remaining(), 0.0001)

    def charge(self, reported, allowance):
        """Add a Claude call's reported cost. A call that ended without one (a timeout, a kill, a safety-net stop)
        counts as having spent the whole `--max-budget-usd` allowance it was given. Returns what was added."""
        usd = reported if isinstance(reported, (int, float)) and not isinstance(reported, bool) and reported >= 0 \
            else allowance
        self.add(usd)
        return usd


# ---------------------------------------------------------------------------------------------------------
# Workspaces, built from the case's `situation` with no shell


def _write(target, files):
    for rel, data in files:
        path = os.path.join(target, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data if isinstance(data, bytes) else data.encode("utf-8"))


def _git(workspace, *args):
    command = ["git", "-c", "commit.gpgsign=false"] + list(args)
    try:
        subprocess.run(command, cwd=workspace, env=dict(os.environ, **GIT_ENV), check=True,
                       stdin=subprocess.DEVNULL, capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = (getattr(exc, "stderr", "") or str(exc)).strip()[-300:]
        raise SetupError("git %s failed while building a workspace: %s" % (" ".join(args[:2]), detail))


def inside_repo(repo, rel):
    """The real path of `rel` under `repo`, or SetupError when it points outside the checkout (`..`, an absolute
    path, a link): no host file may be copied into an agent's workspace."""
    path = definitions.resolve_in_repo(repo, rel)
    if path is None:
        raise SetupError("situation path %r is not a folder inside the repository" % rel)
    return path


def build_workspace(situation, repo, workspace):
    """Fill the empty folder `workspace` from `situation` (none, fixture or git)."""
    kind = situation["type"]
    if kind == "fixture":
        source = inside_repo(repo, situation["path"])
    elif kind == "git":
        base, change = (inside_repo(repo, situation[k]) for k in ("base", "change"))
    os.makedirs(workspace, exist_ok=True)
    if kind == "none":
        return workspace
    if kind == "fixture":
        _write(workspace, fixture_files(source, tuple(situation.get("exclude", ()))))
        return workspace
    if kind == "git":
        first, second = situation["messages"]
        _write(workspace, fixture_files(base))
        _git(workspace, "init", "-q")
        _git(workspace, "checkout", "-q", "-b", "main")
        _git(workspace, "add", "-A")
        _git(workspace, "commit", "-q", "-m", first)
        if situation["branch"]:
            _git(workspace, "checkout", "-q", "-b", situation["branch"])
        _write(workspace, fixture_files(change))
        _git(workspace, "add", "-A")
        _git(workspace, "commit", "-q", "-m", second)
        return workspace
    raise SetupError("unknown situation type %r" % kind)


def snapshot(workspace):
    """{relative path: bytes} of every file but .git: what the workspace held before the run."""
    found = {}
    for rel in files_in(workspace):
        with open(os.path.join(workspace, *rel.split("/")), "rb") as fh:
            found[rel] = fh.read()
    return found


def cap(text, limit, what="text"):
    if len(text) <= limit:
        return text
    return "%s\n[the %s is cut here: %d of %d characters shown]" % (text[:limit], what, limit, len(text))


def workspace_diff(before, workspace):
    """(unified diff of the files the run changed, created or deleted, {path: how it changed})."""
    after = snapshot(workspace)
    changes, parts = {}, []
    for rel in sorted(set(before) | set(after)):
        old, new = before.get(rel), after.get(rel)
        if old == new:
            continue
        changes[rel] = "created" if old is None else "deleted" if new is None else "changed"
        try:
            old_lines = (old or b"").decode("utf-8").splitlines(keepends=True)
            new_lines = (new or b"").decode("utf-8").splitlines(keepends=True)
        except UnicodeDecodeError:
            parts.append("Binary file %s %s\n" % (rel, changes[rel]))
            continue
        lines = difflib.unified_diff(old_lines, new_lines, "/dev/null" if old is None else "a/" + rel,
                                     "/dev/null" if new is None else "b/" + rel)
        text = "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines)
        parts.append(text or "%s %s (no line changed)\n" % (rel, changes[rel]))
    return "".join(parts), changes


def read_workspace_file(workspace, rel):
    """The file's text, or None when it is missing or lies outside the workspace."""
    root = os.path.realpath(workspace)
    path = os.path.realpath(os.path.join(workspace, *rel.split("/")))
    if not (path == root or path.startswith(root + os.sep)) or not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


# ---------------------------------------------------------------------------------------------------------
# Starting a host


def kill_tree(proc):
    """Stop a process and what it started. On Windows that is `taskkill /T /F`, which also ends the claude or copilot
    child; `proc.kill()` alone would leave it running and billing."""
    if IS_WINDOWS:
        try:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            proc.kill()
        except OSError:
            pass
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass


def stop_requested():
    """True once the file named by --stop-file exists: the Skill Manager's Stop, which a Windows terminate() could not
    deliver as a signal."""
    return bool(STOP["file"]) and os.path.exists(STOP["file"])


def wait_polled(proc, timeout):
    """Wait for `proc`: its exit code, "timeout" (killed) or "stop" (killed, a stop was requested)."""
    deadline = time.time() + timeout
    while True:
        try:
            return proc.wait(timeout=POLL)
        except subprocess.TimeoutExpired:
            pass
        if stop_requested():
            kill_tree(proc)
            proc.wait()
            return "stop"
        if time.time() >= deadline:
            kill_tree(proc)
            proc.wait()
            return "timeout"


def run_captured(command, cwd, timeout, input_text):
    """(exit code, stdout, stderr, "timeout" or None) of a short command fed `input_text` on stdin. A stop request
    kills it and raises KeyboardInterrupt."""
    proc = subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace", start_new_session=not IS_WINDOWS)
    deadline, data = time.time() + timeout, input_text
    try:
        while True:
            try:
                out, err = proc.communicate(input=data, timeout=POLL)
                return proc.returncode, out, err, None
            except subprocess.TimeoutExpired:
                data = None  # the input is sent once; later calls only wait
            if stop_requested():
                kill_tree(proc)
                proc.communicate()
                raise KeyboardInterrupt
            if time.time() >= deadline:
                kill_tree(proc)
                out, err = proc.communicate()
                return None, out, err, "timeout"
    except BaseException:
        if proc.poll() is None:
            kill_tree(proc)
            proc.communicate()
        raise


def run_streaming(command, cwd, timeout, log_path, err_path, on_line, env=None):
    """Run `command`, saving its stdout to `log_path` and handing each line to `on_line`, which returns True to stop.

    `env` is the child's environment (None keeps this process's).

    Returns {"code", "timed_out", "stopped", "seconds", "stderr", "start_error"}. A process past `timeout` seconds
    is killed; a stop requested by `on_line` kills it too, and neither is a crash."""
    started = time.time()
    out = {"code": None, "timed_out": False, "stopped": False, "seconds": 0.0, "stderr": "", "start_error": None,
           "interrupted": False}
    try:
        with open(err_path, "w", encoding="utf-8") as err:
            proc = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err,
                                    env=env, text=True, encoding="utf-8", errors="replace",
                                    start_new_session=not IS_WINDOWS)
    except OSError as exc:
        out["start_error"] = "could not start %s: %s" % (os.path.basename(command[0]), exc)
        return out

    def expire():
        out["timed_out"] = True
        kill_tree(proc)

    timer = threading.Timer(timeout, expire)
    timer.daemon = True
    timer.start()
    finished = threading.Event()

    def watch():
        while not finished.wait(POLL):
            if stop_requested():
                out["interrupted"] = True
                kill_tree(proc)
                return

    threading.Thread(target=watch, daemon=True).start()
    try:
        with open(log_path, "w", encoding="utf-8", newline="\n") as log:
            for line in proc.stdout:
                log.write(line)
                if on_line(line):
                    out["stopped"] = True
                    kill_tree(proc)
                    break
        out["code"] = proc.wait()
    except BaseException:
        kill_tree(proc)
        proc.wait()
        raise
    finally:
        finished.set()
        timer.cancel()
        proc.stdout.close()
    if out["interrupted"]:
        raise KeyboardInterrupt
    out["seconds"] = round(time.time() - started, 1)
    try:
        with open(err_path, encoding="utf-8", errors="replace") as fh:
            out["stderr"] = fh.read()
    except OSError:
        pass
    if not out["stderr"].strip():
        try:
            os.remove(err_path)
        except OSError:
            pass
    return out


def tail(text, lines=6):
    kept = [ln.rstrip()[:220] for ln in text.splitlines() if ln.strip()]
    return " | ".join(kept[-lines:])


# ---------------------------------------------------------------------------------------------------------
# Confining the agent (plan 35): the plugin copy, the sandbox and the host check


def os_family():
    """`windows`, `mac` or `linux` (any other POSIX system counts as Linux)."""
    if os.name == "nt":
        return "windows"
    return "mac" if sys.platform == "darwin" else "linux"


def sandbox_problem(host):
    """Why `host`'s OS sandbox cannot start here, or None. Copilot's own check on macOS and Windows cannot be run
    without a session, so only Linux is checked for it."""
    family = os_family()
    if host == "claude":
        if family == "windows":
            return "Claude Code's sandbox does not run on native Windows"
        if family == "linux":
            missing = [t for t in ("bwrap", "socat") if not shutil.which(t)]
            if missing:
                return "Claude Code's sandbox on Linux needs %s on PATH" % " and ".join(missing)
    elif family == "linux" and not shutil.which("bwrap"):
        return "Copilot's sandbox on Linux needs bwrap on PATH"
    return None


PIP_NAMES = {"pptx": "python-pptx", "PIL": "Pillow"}  # import name -> package name, where they differ
MODULE_QUERY = ("import importlib.util, json, sys\n"
                "out = {}\n"
                "for name in sys.argv[1:]:\n"
                "    try:\n"
                "        spec = importlib.util.find_spec(name)\n"
                "    except Exception:\n"
                "        spec = None\n"
                "    out[name] = (spec.origin or '') if spec else None\n"
                "print(json.dumps(out))\n")


def check_sandbox_read(values):
    """The real paths of the `--sandbox-read` folders. Each must be an existing folder that is neither the home folder
    nor a folder containing it."""
    paths = []
    for value in values:
        if not os.path.isdir(value):
            raise Refused("--sandbox-read %s is not an existing folder" % value)
        real = os.path.realpath(value)
        if is_home_or_parent(real):
            raise Refused("--sandbox-read %s is your home folder or a folder that contains it; name the folder "
                          "that holds the tool, not the home folder" % value)
        if real not in paths:
            paths.append(real)
    return paths


def denied_read_roots():
    """`shared_read_denials()` as real paths (`~/` is the home folder)."""
    home = home_folder()
    return [home if d == "~/" else os.path.realpath(d) for d in shared_read_denials()]


def outside_the_sandbox(path):
    """True when the real path of `path` lies under a `denyRead` root and outside every re-opened folder."""
    real = os.path.realpath(path)

    def under(root):
        return real == root or real.startswith(root.rstrip(os.sep) + os.sep)

    return any(under(d) for d in denied_read_roots()) and not any(under(a) for a in sandbox_read_roots())


def find_modules(names):
    """`{name: origin or None}` for each module, asked of the agent's interpreter (`None`: not importable). Without
    an interpreter every module is missing."""
    python = agent_python()
    if not python:
        return {n: None for n in names}
    try:
        done = subprocess.run([python, "-c", MODULE_QUERY] + list(names), capture_output=True, text=True, timeout=30)
        found = json.loads(done.stdout.strip().splitlines()[-1]) if done.returncode == 0 else {}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        found = {}
    return {n: found.get(n) for n in names}


def requires_problems(chosen, sandbox_on):
    """What the selected cases that allow Bash need and the agent's Bash lacks, as `[(case, [reason, ...])]` and the
    folders that `--sandbox-read` could open. Commands are looked up on PATH, modules with the agent's interpreter;
    with the sandbox on, one under a `denyRead` root and outside every re-opened folder counts as missing too."""
    wanted = {m for e in chosen if needs_bash(e["cases"]) for m in e["cases"].get("requires", {}).get("python_modules", [])}
    modules = find_modules(sorted(wanted)) if wanted else {}
    problems, folders = [], []
    for entry in chosen:
        case = entry["cases"]
        requires = case.get("requires")
        if not requires or not needs_bash(case):
            continue
        lacks = []
        for command in requires.get("commands", []):
            found = shutil.which(command)
            if not found:
                lacks.append("command `%s` is not on PATH" % command)
            elif sandbox_on and outside_the_sandbox(found):
                lacks.append("command `%s` is outside what the sandbox can read (%s)" % (command, os.path.realpath(found)))
                folders.append(os.path.dirname(os.path.realpath(found)))
        for module in requires.get("python_modules", []):
            origin = modules.get(module)
            if origin is None:
                lacks.append("python module `%s` is not installed for %s" % (module, agent_python() or "any python"))
            elif sandbox_on and origin and os.path.isabs(origin) and outside_the_sandbox(origin):
                lacks.append("python module `%s` is outside what the sandbox can read (%s)" % (module, os.path.realpath(origin)))
                folders.append(os.path.dirname(os.path.realpath(origin)))
        if lacks:
            problems.append((entry["name"], lacks))
    return problems, list(dict.fromkeys(folders))


def requires_message(problems, folders):
    lines = ["%d selected case(s) need something the agent's Bash cannot use:" % len(problems)]
    lines += ["  %s: %s" % (name, "; ".join(lacks)) for name, lacks in problems]
    missing = [m for _, lacks in problems for l in lacks for m in re.findall(r"python module `([^`]+)` is not installed", l)]
    if missing:
        packages = " ".join(dict.fromkeys(PIP_NAMES.get(m, m) for m in missing))
        lines.append("Install the modules with: python3 -m pip install %s" % packages)
    if folders:
        lines.append("Re-open what is unreadable with: " + " ".join("--sandbox-read %s" % f for f in folders))
    lines.append("Nothing was run.")
    return "\n".join(lines)


def needs_bash(case):
    return "Bash" in case["allowed_tools"]


def sandbox_mode(case, no_sandbox):
    """`on` (Bash allowed, sandbox requested), `off` (Bash allowed, --no-sandbox) or `not_needed` (no Bash)."""
    if not needs_bash(case):
        return "not_needed"
    return "off" if no_sandbox else "on"


def agent_temp(scratch, base):
    """The run's own temp folder, beside the workspace. The agent process gets it as its temp folder, and the sandbox
    re-opens it for reads, because the system temp folder is closed. Returns its path."""
    path = os.path.join(scratch, base + "-tmp")
    os.makedirs(path, exist_ok=True)
    return path


def agent_env(temp, host):
    """The environment of an agent process: the temp variables name the run's own temp folder. `CLAUDE_CODE_TMPDIR`
    is for Claude Code (it moves the sandbox's own temp files); it is not listed in `claude --help`."""
    env = dict(os.environ, TMPDIR=temp, TMP=temp, TEMP=temp)
    if host == "claude":
        env["CLAUDE_CODE_TMPDIR"] = temp
    else:
        env["COPILOT_PLUGIN_DIR_ONLY"] = "true"
    return env


def copy_plugin(plugin_dir, scratch, base):
    """A throwaway copy of the plugin without its evals/ folder, beside the run's workspace. Returns its path.
    Only the with arm gets one."""
    target = os.path.join(scratch, base + "-plugin", os.path.basename(plugin_dir.rstrip(os.sep)))

    def skip(folder, names):
        return ["evals"] if os.path.abspath(folder) == os.path.abspath(plugin_dir) and "evals" in names else []
    shutil.copytree(plugin_dir, target, ignore=skip)
    return target


def _inside(path, folder):
    """True when the real path `path` is `folder` or lies under it (a path check, not a string prefix)."""
    try:
        return os.path.commonpath([path, folder]) == folder
    except ValueError:  # another drive on Windows
        return False


def escaping_links(plugin_dir, repo):
    """The symlinks `copy_plugin` would copy (everything but `evals/`) whose real target is missing, outside the
    plugin folder or inside its `evals/`, as paths relative to `repo`. `shutil.copytree` follows links, so such a link
    would copy a host file, or the answer keys, into the agent-readable plugin copy."""
    root = os.path.realpath(plugin_dir)
    answers = os.path.join(root, "evals")
    found = []
    for folder, dirs, names in os.walk(plugin_dir):
        if os.path.abspath(folder) == os.path.abspath(plugin_dir):
            dirs[:] = [d for d in dirs if d != "evals"]
            names = [n for n in names if n != "evals"]
        for name in dirs + names:
            link = os.path.join(folder, name)
            if not os.path.islink(link):
                continue
            target = os.path.realpath(link)
            if not os.path.exists(target) or not _inside(target, root) or _inside(target, answers):
                found.append(os.path.relpath(link, repo).replace(os.sep, "/"))
    return sorted(found)


def check_links(plugin_dir, repo):
    """Refused before any call when the plugin holds a symlink that leaves its folder (or dangles)."""
    links = escaping_links(plugin_dir, repo)
    if links:
        raise Refused("%s holds %d symlink(s) that leave the plugin folder, point into its evals/ or dangle: %s.\n"
                      "Nothing was run. The runner copies the plugin for the agent and a link would copy the file it "
                      "points to. Plugins install standalone, so a link leaving the plugin folder is also a packaging "
                      "bug: replace it with a real file." % (os.path.relpath(plugin_dir, repo).replace(os.sep, "/"),
                                                              len(links), ", ".join(links)))


COPILOT_SETTINGS = {"sandbox": {"enabled": True, "userPolicy": {"network": {"allowOutbound": False,
                                                                              "allowLocalNetwork": False}}}}
COPILOT_SETTINGS_REL = ".github/copilot/settings.json"


def copilot_settings_in(situation, repo):
    """True when a fixture or git folder of `situation` already holds the Copilot repository settings file."""
    keys = {"fixture": ("path",), "git": ("base", "change")}.get(situation["type"], ())
    return any(os.path.exists(os.path.join(inside_repo(repo, situation[k]), *COPILOT_SETTINGS_REL.split("/")))
               for k in keys)


def write_copilot_settings(workspace):
    """Turn Copilot's sandbox network off for this run: repository settings in the workspace (`copilot help config`).
    Written before the `before` snapshot, so grading never sees it as the agent's change, and hidden from `git status`
    in a git workspace. Whether Copilot honours it is UNVERIFIED. A workspace that has the file is refused."""
    path = os.path.join(workspace, *COPILOT_SETTINGS_REL.split("/"))
    if os.path.exists(path):
        raise SetupError("the workspace already has %s; the runner will not overwrite it" % COPILOT_SETTINGS_REL)
    os.makedirs(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(COPILOT_SETTINGS, fh)
    exclude = os.path.join(workspace, ".git", "info", "exclude")
    if os.path.isdir(os.path.dirname(exclude)):
        with open(exclude, "a", encoding="utf-8") as fh:
            fh.write(".github/copilot/\n")


def user_site_packages():
    """The Python user site-packages when it exists: skills such as workflow-slides-blocks import python-pptx there."""
    try:
        path = site.getusersitepackages()
    except Exception:
        return None
    return os.path.realpath(path) if isinstance(path, str) and os.path.isdir(path) else None


def agent_python():
    """The interpreter the agent's Bash will run: the first of `python3`, `python` on PATH that can be run, or None.
    A candidate counts only when `-c` with a trivial query exits 0 within a timeout (no shell); one that cannot be
    run, such as the Microsoft Store `python3` stub on Windows, is skipped for the next. Each candidate is tried once
    per invocation (`PYTHON_USABLE`)."""
    for name in ("python3", "python"):
        found = shutil.which(name)
        if not found:
            continue
        if found not in PYTHON_USABLE:
            try:
                done = subprocess.run([found, "-c", "import sys"], capture_output=True, text=True, timeout=15)
                PYTHON_USABLE[found] = done.returncode == 0
            except (OSError, subprocess.SubprocessError):
                PYTHON_USABLE[found] = False
        if PYTHON_USABLE[found]:
            return found
    return None


def python_prefixes():
    """`site.getusersitepackages()`, `sys.prefix` and `sys.base_prefix` of the agent's interpreter, asked once per
    invocation with one subprocess (no shell, with a timeout). Any failure gives an empty list: those entries are
    left out and it is not an error by itself."""
    python = agent_python()
    if not python:
        return []
    if python not in PYTHON_QUERY:
        code = "import json, site, sys; print(json.dumps([site.getusersitepackages(), sys.prefix, sys.base_prefix]))"
        try:
            done = subprocess.run([python, "-c", code], capture_output=True, text=True, timeout=15)
            found = json.loads(done.stdout.strip().splitlines()[-1]) if done.returncode == 0 else []
            PYTHON_QUERY[python] = [p for p in found if isinstance(p, str) and p]
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            PYTHON_QUERY[python] = []
    return PYTHON_QUERY[python]


def home_folder():
    return os.path.realpath(os.path.expanduser("~"))


def is_home_or_parent(path, home=None):
    """True for the home folder itself or a folder that contains it."""
    home = home or home_folder()
    return home == path or home.startswith(path.rstrip(os.sep) + os.sep)


def keep_readable(paths):
    """Real paths of the existing folders in `paths`, in order, without repeats, and never the home folder itself or a
    folder that contains it."""
    home, kept = home_folder(), []
    for path in paths:
        if not path or not os.path.isdir(path):
            continue
        real = os.path.realpath(path)
        if real not in kept and not is_home_or_parent(real, home):
            kept.append(real)
    return kept


def path_folders_under_home():
    """The folders on PATH that exist and lie strictly below the home folder (`~/.local/bin`, an nvm `bin`)."""
    home = home_folder()
    folders = []
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if entry and os.path.isdir(entry):
            real = os.path.realpath(entry)
            if real.startswith(home + os.sep):
                folders.append(real)
    return folders


def sandbox_read_roots():
    """What Bash may read inside the denied home folder besides the workspace: the runner's own user site-packages,
    the agent interpreter's user site-packages, `sys.prefix` and `sys.base_prefix`, the PATH folders below home and the
    `--sandbox-read` folders (plan 49). Whole tool roots such as `~/.local` are never opened."""
    return keep_readable([user_site_packages()] + python_prefixes() + path_folders_under_home() + SANDBOX_READ)


def shared_read_denials():
    """The shared places the sandbox leaves readable by default and a run must not read: the home folder, the system
    temp folder (other runs' workspaces and other apps' files live there) and the mounted drives (`/mnt` and `/media`
    on Linux, where WSL mounts the Windows drives; `/Volumes` on macOS). Only paths that exist are listed, because
    it is not known whether the sandbox tolerates a missing one."""
    extra = {"linux": ["/mnt", "/media"], "mac": ["/Volumes"]}.get(os_family(), [])
    paths = [os.path.realpath(tempfile.gettempdir())] + extra
    return ["~/"] + [p for p in dict.fromkeys(paths) if os.path.isdir(p)]


def claude_settings(workspace, plugin_copy, sandbox, temp=None):
    """The `--settings` object, with absolute paths. The `permissions` block confines Read, Glob and Grep to the
    workspace, the plugin copy and the run's temp folder; the `sandbox` block (left out when `sandbox` is false) confines Bash. The without
    arm passes `plugin_copy=None`: it has no copy, so the baseline cannot find the skill. `temp` is the run's own
    temp folder, readable by Bash. On the with arm the copy is also in `denyWrite`."""
    workspace = os.path.realpath(workspace)
    permissions = {"blockReadsOutsideWorkingDirectories": True}
    copies = [os.path.realpath(plugin_copy)] if plugin_copy else []
    temps = [os.path.realpath(temp)] if temp else []
    if copies or temps:  # the file tools reach the run's temp folder, as Bash does (plan 49)
        permissions["additionalDirectories"] = copies + temps
    settings = {"permissions": permissions}
    if sandbox:
        readable = list(dict.fromkeys([workspace] + copies + temps + sandbox_read_roots()))
        settings["sandbox"] = {"enabled": True, "failIfUnavailable": True, "allowUnsandboxedCommands": False,
                               "autoAllowBashIfSandboxed": True,
                               "filesystem": {"denyRead": shared_read_denials(), "allowRead": readable},
                               "network": {"allowedDomains": []}}
        if copies:  # additionalDirectories is also writable for the sandbox; the skill under test must not be
            settings["sandbox"]["filesystem"]["denyWrite"] = copies
    return settings


# ---------------------------------------------------------------------------------------------------------
# Claude Code: the command and the stream-json reader


def claude_agent_command(claude, case, arm, plugin_dir, model, budget, workspace, sandbox=False, temp=None):
    """Both arms get the same flags, except --plugin-dir and the plugin copy in the settings. `plugin_dir` is the
    run's throwaway copy of the plugin on the with arm, and None on the without arm."""
    tools = ",".join(case["allowed_tools"])
    command = [claude, "-p", case["prompt"], "--output-format", "stream-json", "--verbose",
               "--no-session-persistence", "--setting-sources", "project,local", "--strict-mcp-config",
               "--settings", json.dumps(claude_settings(workspace, plugin_dir if arm == "with" else None, sandbox, temp)),
               "--tools", tools, "--allowed-tools", tools, "--permission-mode", "dontAsk",
               "--max-turns", str(case["max_turns"])]
    if arm == "with":
        command += ["--plugin-dir", os.path.abspath(plugin_dir)]
    if model:
        command += ["--model", model]
    return command + ["--max-budget-usd", budget.flag()]


class ClaudeStream:
    """Reads Claude Code's stream-json, line by line.

    - Every `tool_use` item of an `assistant` event is a tool call `{tool, input}`.
    - The reply and the cost are the `result` event's `result` and `total_cost_usd`.
    - `claude --max-turns` ends a run with a `result` event of subtype `error_max_turns` (`is_error` true, the cost
      present). That is not a failure: the run is graded as it stands, with `stopped` `"max_turns"`.
    - The runner's own count stays as a safety net. A turn is one assistant message, told apart by its id (a message
      can arrive as several events), and claude reports one more than the limit, so once the agent starts message
      number `max_turns + 2` the process is stopped there: that message is not counted, and `stopped` is
      `"max_turns"`.
    - The first `system`/`init` event says what was loaded.
    """

    def __init__(self, max_turns):
        self.max_turns = max_turns
        self.init = None
        self.tool_calls = []
        self.result = None
        self.stopped = None
        self._ids = []
        self._seen_calls = set()
        self._texts = {}

    @property
    def turns(self):
        return len(self._ids)

    def feed(self, line):
        """True when the process should be stopped."""
        try:
            event = json.loads(line)
        except ValueError:
            return False
        if not isinstance(event, dict):
            return False
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init" and self.init is None:
            self.init = event
        elif kind == "result":
            self.result = event
            if event.get("subtype") == "error_max_turns" and self.stopped is None:
                self.stopped = "max_turns"
        elif kind == "assistant":
            message = event.get("message") if isinstance(event.get("message"), dict) else {}
            key = message.get("id") or "event-%d" % len(self._ids)
            if key not in self._ids:
                if len(self._ids) >= self.max_turns + 1:
                    self.stopped = "max_turns"
                    return True
                self._ids.append(key)
            for item in message.get("content") or ():
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "text" and isinstance(item.get("text"), str):
                    self._texts.setdefault(key, []).append(item["text"])
                elif item.get("type") == "tool_use":
                    call_id = item.get("id") or "call-%d" % len(self.tool_calls)
                    if call_id not in self._seen_calls:
                        self._seen_calls.add(call_id)
                        self.tool_calls.append({"tool": item.get("name"), "input": item.get("input") or {}})
        return False

    def reply(self):
        if isinstance(self.result, dict) and isinstance(self.result.get("result"), str) and self.result["result"].strip():
            return self.result["result"]
        if self._ids and self._texts.get(self._ids[-1]):
            return "\n".join(self._texts[self._ids[-1]])
        return ""

    def cost(self):
        value = (self.result or {}).get("total_cost_usd")
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def plugin_skill_names(plugin_dir):
    root = os.path.join(plugin_dir, "skills")
    if not os.path.isdir(root):
        return []
    return sorted(n for n in os.listdir(root) if os.path.isfile(os.path.join(root, n, "SKILL.md")))


def _names(value):
    out = []
    for item in value if isinstance(value, list) else ():
        name = item.get("name") if isinstance(item, dict) else item
        if isinstance(name, str):
            out.append(name)
    return out


def check_isolation(init, plugin, skills, arm):
    """(`checked` or `unverified`, an error or None, what loaded) from Claude's init event.

    Checked when the event lists plugins or skills. The without arm is an error when any skill of the plugin under
    test (`<plugin>:<skill>`, or the bare name) or the plugin itself loaded; the with arm is an error when none did."""
    if not isinstance(init, dict) or ("plugins" not in init and "skills" not in init):
        return "unverified", None, None
    loaded = {"plugins": _names(init.get("plugins")), "skills": _names(init.get("skills"))}
    mine = {"%s:%s" % (plugin, s) for s in skills} | set(skills)
    present = plugin in loaded["plugins"] or any(s in mine or s.startswith(plugin + ":") for s in loaded["skills"])
    if arm == "without" and present:
        return "checked", "the without arm loaded the plugin under test (%s)" % ", ".join(
            [p for p in loaded["plugins"] if p == plugin] + [s for s in loaded["skills"] if s in mine]), loaded
    if arm == "with" and not present:
        return "checked", "the with arm loaded none of the plugin's skills", loaded
    return "checked", None, loaded


def run_claude_agent(claude, case, arm, workspace, plugin_dir, plugin, out_dir, base, model, budget, timeout,
                     sandbox=False, temp=None, skills=()):
    """One agent run on Claude Code. `plugin_dir` is the run's plugin copy (None on the without arm); `skills` are the
    plugin's skill names, read from the checkout, for the isolation check. Returns the run record the grading reads."""
    stream = ClaudeStream(case["max_turns"])
    log = os.path.join(out_dir, base + ".jsonl")
    allowance = float(budget.flag())
    command = claude_agent_command(claude, case, arm, plugin_dir, model, budget, workspace, sandbox, temp)
    env = agent_env(temp, "claude") if temp else None
    ran = run_streaming(command, workspace, timeout, log, os.path.join(out_dir, base + ".stderr.txt"), stream.feed, env)
    charged = 0.0 if ran["start_error"] else budget.charge(stream.cost(), allowance)
    record = {"host": "claude", "transcript": [os.path.basename(log)], "seconds": ran["seconds"], "costUsd": charged,
              "toolCalls": stream.tool_calls, "toolCallsVerified": True, "reply": stream.reply(),
              "replySource": "result", "stopped": stream.stopped, "error": None, "fatal": False,
              "isolation": "unverified", "loaded": None, "command": command}
    if ran["start_error"]:
        record.update(error=ran["start_error"], fatal=True)
    elif ran["timed_out"]:
        record.update(error="timed out after %ds" % timeout, fatal=True)
    elif ran["code"] not in (0, None) and not ran["stopped"] and stream.stopped is None:
        record.update(error="claude exited %s%s" % (ran["code"], ": " + tail(ran["stderr"]) if tail(ran["stderr"]) else ""),
                      fatal=True)
    elif stream.stopped is None and isinstance(stream.result, dict) and (
            stream.result.get("is_error") or str(stream.result.get("subtype", "success")).startswith("error")):
        record.update(error="claude reported %s" % (stream.result.get("subtype") or "an error"), fatal=True)
    elif stream.stopped is None and stream.result is None:
        record.update(error="claude ended without a result event", fatal=True)
    iso, problem, loaded = check_isolation(stream.init, plugin, skills, arm)
    record.update(isolation=iso, loaded=loaded)
    if problem and not record["error"]:
        record["error"] = problem
    return record


# ---------------------------------------------------------------------------------------------------------
# Copilot CLI: the command is `copilot_command`'s; only its `skill` tool events are verified (plan 47)


def read_copilot(text):
    """(reply, [tool events], info) from Copilot CLI's `--output-format json` lines.

    Checked against real Copilot CLI 1.0.112 runs (plan 47): a skill call is a `tool.execution_start` event whose
    `toolName` is `skill`, with `arguments: {"skill": "<name>"}`; it is recorded as a `Skill` call, the name the
    graders use. A `skill.invoked` event (documented for the Copilot SDK: `name`, optional `pluginName`; not written
    by CLI 1.0.112) is also recorded as a `Skill` call, unless a `skill` tool call for the same skill is already in the
    transcript, so a later Copilot that writes either form, or both, still counts each skill once. Other tools keep
    Copilot's names and stay unverified. `info` holds `recognized` (a `session.start` from `producer: "copilot-agent"`
    and at least one `assistant.message`) and `copilotVersion`."""
    reply, calls, invoked = "", [], []
    started, messages, version = False, 0, None
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind = str(event.get("type", ""))
        data = event.get("data") if isinstance(event.get("data"), dict) else event
        if kind == "session.start" and data.get("producer") == "copilot-agent":
            started = True
            version = data.get("copilotVersion") if isinstance(data.get("copilotVersion"), str) else version
        if kind.endswith("assistant.message"):
            messages += 1
        if kind == "skill.invoked":
            if isinstance(data.get("name"), str) and data["name"]:
                plugin = data.get("pluginName") if isinstance(data.get("pluginName"), str) and data.get("pluginName") else None
                invoked.append("%s:%s" % (plugin, data["name"]) if plugin else data["name"])
        elif "tool" in kind and ("start" in kind or "request" in kind):
            name = data.get("toolName") or data.get("name") or data.get("tool") or "?"
            calls.append({"tool": "Skill" if name == "skill" else name,
                          "input": data.get("arguments") or data.get("input") or {}})
        elif kind.endswith("assistant.message") and isinstance(data.get("content"), str) and data["content"].strip():
            reply = data["content"]
    def bare(skill):
        return str(skill).rsplit(":", 1)[-1]
    seen = {bare(c["input"].get("skill")) for c in calls if c["tool"] == "Skill" and isinstance(c["input"], dict)}
    for skill in invoked:
        if bare(skill) not in seen:
            calls.append({"tool": "Skill", "input": {"skill": skill}})
            seen.add(bare(skill))
    return reply, calls, {"recognized": started and messages > 0, "copilotVersion": version}


def run_copilot_polled(command, log_path, timeout, env=None):
    """A Copilot run's contract (an error or None, seconds; a run past `timeout` is stopped and is an
    error), plus a look at the stop file, so Stop saves a partial result and ends the child on every platform."""
    env = env or dict(os.environ, COPILOT_PLUGIN_DIR_ONLY="true")
    started = time.time()
    with open(log_path, "w", encoding="utf-8") as log:
        try:
            proc = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, env=env,
                                    start_new_session=not IS_WINDOWS)
        except OSError as exc:
            return "could not start copilot: %s" % exc, 0.0
        status = wait_polled(proc, timeout)
    seconds = round(time.time() - started, 1)
    if status == "stop":
        raise KeyboardInterrupt
    if status == "timeout":
        return "timed out after %ds" % timeout, seconds
    return (None if status == 0 else "copilot exited %d" % status), seconds


def run_copilot_agent(case, arm, workspace, plugin_dir, out_dir, base, model, effort, timeout, sandbox=False,
                      temp=None):
    command = copilot_command({"name": case["name"], "prompt": case["prompt"]}, arm, workspace, plugin_dir,
                              out_dir, model, effort, sandbox, needs_bash(case), temp)
    share = os.path.join(out_dir, base + ".md")
    command[command.index("--share") + 1] = share
    log = os.path.join(out_dir, base + ".jsonl")
    error, seconds = run_copilot_polled(command, log, timeout, agent_env(temp, "copilot") if temp else None)
    text = read(log) if os.path.isfile(log) else ""
    reply, calls, info = read_copilot(text)
    source = "jsonl"
    if not reply and os.path.isfile(share):
        reply, source = read(share), "share markdown"
    names = [os.path.basename(p) for p in (log, share) if os.path.isfile(p)]
    return {"host": "copilot", "transcript": names, "seconds": seconds, "costUsd": None, "toolCalls": calls,
            "toolCallsVerified": False, "skillCallsVerified": info["recognized"],
            "copilotVersion": info["copilotVersion"], "reply": reply, "replySource": source, "stopped": None, "error": error,
            "fatal": bool(error), "isolation": "unverified", "loaded": None, "command": command,
            "transcriptText": text + ("\n" + read(share) if os.path.isfile(share) else "")}


# ---------------------------------------------------------------------------------------------------------
# Code graders


def _tool_adapter(grader):
    """The shape `fact_question` and `hints` read."""
    return {"name": grader["id"], "type": "tool_used", "tool": grader["tool"], "match": grader.get("input_match", ""),
            "pattern": "", "mode": "contains", "flags": "", "target": None, "path": "", "exists": True,
            "weight": 1.0, "min": grader.get("min", 1), "max": grader.get("max"), "arm": grader.get("arm", "both"),
            "rubric": ""}


def applies(grader, arm):
    return grader.get("arm", "both") != "with-only" or arm == "with"


def grade_tool_used(grader, calls):
    tool, match = grader["tool"], grader.get("input_match", "")
    pattern = re.compile(match) if match else None
    hits = [c for c in calls if c["tool"] == tool and (pattern is None or pattern.search(json.dumps(c["input"])))]
    low, high = grader.get("min", 1), grader.get("max")
    held = len(hits) >= low and (high is None or len(hits) <= high)
    if hits:
        evidence = "%d call(s) to %s matched: %s" % (len(hits), tool, "; ".join(
            "%s %s" % (c["tool"], json.dumps(c["input"])[:120]) for c in hits[:3]))
    else:
        evidence = "no call to %s matched" % tool + (" %s" % match if match else "")
    bound = "at least %d" % low + ("" if high is None else " and at most %d" % high)
    return {"verdict": "correct" if held else "incorrect", "evidence": "%s (needs %s)" % (evidence, bound)}


def grade_regex(grader, workspace):
    path = grader["target"]["path"]
    text = read_workspace_file(workspace, path)
    mode = grader.get("match", "contains")
    if text is None:
        held = mode == "not_contains"
        return {"verdict": "correct" if held else "incorrect",
                "evidence": "%s is missing%s" % (path, "; that passes `not_contains`" if held else "")}
    held = regex_holds({"pattern": grader["pattern"], "mode": mode, "flags": ""}, text)
    hits = len(re.findall(grader["pattern"], text))
    return {"verdict": "correct" if held else "incorrect",
            "evidence": "%s: %d match(es) of %s, mode %s" % (path, hits, grader["pattern"], mode)}


def grade_file_exists(grader, workspace, before):
    created = files_in(workspace) - set(before)
    found = sorted(p for p in created if fnmatch.fnmatch(p, grader["path"]))
    wanted = grader.get("exists", True)
    held = bool(found) == wanted
    what = ("created during the run and matching %s: %s" % (grader["path"], ", ".join(found[:5])) if found else
            "no file created during the run matches %s" % grader["path"])
    return {"verdict": "correct" if held else "incorrect",
            "evidence": "%s (a file must %sexist)" % (what, "" if wanted else "not ")}


def grade_code(grader, record, workspace, before):
    """(verdict, None) or (None, the error). The verdict is checked against the code verdict schema."""
    try:
        if grader["type"] == "tool_used":
            verdict = grade_tool_used(grader, record["toolCalls"])
        elif grader["type"] == "regex":
            verdict = grade_regex(grader, workspace)
        elif grader["type"] == "file_exists":
            verdict = grade_file_exists(grader, workspace, before)
        else:
            return None, "unknown code grader type %r" % grader["type"]
    except (re.error, OSError, KeyError, TypeError, ValueError) as exc:
        return None, "%s: %s" % (type(exc).__name__, exc)
    problems = definitions.check_verdict("code", verdict)
    if problems:
        return None, "the verdict is not valid: %s" % "; ".join(problems)
    return verdict, None


# ---------------------------------------------------------------------------------------------------------
# The judge


JUDGE_TEMPLATE = """Judge whether the run below meets the rubric. Use only the evidence given. Answer `unknown` when the evidence cannot settle it. Do not guess.

Reply with one JSON object: {{"verdict": "correct" | "incorrect" | "unknown", "explanation": "<why, in a sentence or two>"}}.

{context}## Correct when ALL of these hold
{correct}

## Incorrect when ANY of these holds (or when any condition above fails)
{incorrect}

## What a correct run does
{expected}

## Evidence

### The user's prompt
{prompt}

### The agent's final reply
{reply}

### The tool calls
{calls}

### The files the run changed or created (unified diff)
{diff}
{focus}"""


def bullets(items):
    return "\n".join("- %s" % item for item in items)


def judge_prompt(grader, expected, record, prompt, diff, focus_text):
    calls = "\n".join("- %s %s" % (c["tool"], json.dumps(c["input"])[:INPUT_CAP]) for c in record["toolCalls"])
    if not record["toolCallsVerified"]:
        calls = "(Copilot's tool events are not verified; treat these as hints.)\n" + calls
    focus = ""
    if grader.get("focus"):
        focus = "\n### The file %s, in full\n%s\n" % (
            grader["focus"]["path"], cap(focus_text, JUDGE_CAP, "file") if focus_text is not None else "(the file does not exist)")
    rubric = grader["rubric"]
    context = "## Context\n%s\n\n" % rubric["context"] if rubric.get("context") else ""
    return JUDGE_TEMPLATE.format(
        context=context, correct=bullets(rubric["pass_all"]),
        incorrect=bullets(rubric["fail_any"]) if rubric["fail_any"] else "(nothing beyond the conditions above)",
        expected=expected, prompt=prompt,
        reply=record["reply"] or "(no reply)", calls=calls or "(none)",
        diff=cap(diff, JUDGE_CAP, "diff") if diff else "(no file was changed or created)", focus=focus)


def judge_schema():
    schema = definitions.load_schema("llm-verdict")
    return json.dumps({k: v for k, v in schema.items() if k not in definitions.ANNOTATIONS}, separators=(",", ":"))


def judge_command(claude, model, budget):
    """The judge command. The prompt goes in on stdin: a diff of 40,000 characters would not fit on a Windows
    command line."""
    return [claude, "-p", "--model", model, "--output-format", "json", "--json-schema", judge_schema(),
            "--safe-mode", "--tools", "", "--strict-mcp-config", "--no-session-persistence",
            "--max-budget-usd", budget.flag()]


def parse_judge(stdout):
    """(verdict, None) or (None, the problem). `structured_output`, else `result` parsed as JSON; then the schema."""
    try:
        doc = json.loads(stdout)
    except ValueError:
        return None, "the reply is not JSON"
    if not isinstance(doc, dict):
        return None, "the reply is not a JSON object"
    verdict = doc.get("structured_output")
    if not isinstance(verdict, dict):
        result = doc.get("result")
        try:
            verdict = json.loads(result) if isinstance(result, str) else None
        except ValueError:
            return None, "the result is not JSON"
    if not isinstance(verdict, dict):
        return None, "the reply holds no verdict"
    problems = definitions.check_verdict("llm", verdict)
    if problems:
        return None, "the verdict is not valid: %s" % "; ".join(problems)
    return verdict, None


def run_judge(claude, prompt, model, budget):
    """(verdict or None, error or None, raw reply). Any other outcome than a valid verdict is a grading error."""
    if budget.exhausted():
        return None, "not judged: the cost ceiling was reached", ""
    tmp = tempfile.mkdtemp(prefix="run-eval-judge-")
    allowance = float(budget.flag())
    try:
        try:
            code, raw, err, status = run_captured(judge_command(claude, model, budget), tmp, JUDGE_TIMEOUT, prompt)
        except OSError as exc:
            return None, "could not start the judge: %s" % exc, ""
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    raw = raw or ""
    try:
        reported = json.loads(raw).get("total_cost_usd")
    except (ValueError, AttributeError):
        reported = None
    budget.charge(reported, allowance)  # no reported cost: the call counts as the whole allowance it was given
    if status == "timeout":
        return None, "the judge timed out after %ds" % JUDGE_TIMEOUT, ""
    if code != 0:
        return None, "the judge exited %d: %s" % (code, tail((err or "") + raw)), raw[:RAW_CAP]
    verdict, problem = parse_judge(raw)
    if problem:
        return None, "%s (reply: %s)" % (problem, raw[:RAW_CAP]), raw[:RAW_CAP]
    return verdict, None, raw[:RAW_CAP]


# ---------------------------------------------------------------------------------------------------------
# Scoring: the one place a verdict becomes a score, here and when a person decides


def verdict_of(grader):
    """The verdict that counts for a grader: a person's when decided, else the code or judge verdict. None while
    it is queued, not needed or errored."""
    review = grader.get("review") or {}
    if review.get("status") == "done":
        return (review.get("human") or {}).get("verdict")
    if review.get("status") in ("pending", "not_needed") or grader.get("error"):
        return None
    return (grader.get("verdict") or {}).get("verdict")


def run_score(graders):
    """Weighted share of `correct` among the graders with a settled verdict, or None when none is settled."""
    settled = [(g.get("weight", 1.0), verdict_of(g)) for g in graders if verdict_of(g) in ("correct", "incorrect")]
    total = sum(w for w, _ in settled)
    if not total:
        return None
    return round(sum(w for w, v in settled if v == "correct") / total, 4)


def pending_ids(graders):
    return [g["id"] for g in graders if (g.get("review") or {}).get("status") == "pending"]


def _mean(values):
    return round(sum(values) / len(values), 4) if values else None


def summarize(doc):
    """Recompute every run's score and pendingReview, each case's score and delta, and the overall aggregates."""
    for case in doc["cases"]:
        means = {}
        for arm in ("with", "without"):
            scores = []
            for run in case["arms"].get(arm, []):
                if run.get("graders"):
                    run["score"] = run_score(run["graders"])
                    run["pendingReview"] = pending_ids(run["graders"])
                if run.get("score") is not None:
                    scores.append(run["score"])
            means[arm] = _mean(scores)
        agg = {"score": means["with"]}
        if means["with"] is not None and means["without"] is not None:
            agg["delta"] = round(means["with"] - means["without"], 4)
        case["aggregates"] = agg
    scores = [c["aggregates"]["score"] for c in doc["cases"] if c["aggregates"]["score"] is not None]
    deltas = [c["aggregates"]["delta"] for c in doc["cases"] if "delta" in c["aggregates"]]
    doc["aggregates"] = {"overallScore": _mean(scores), "meanDelta": _mean(deltas), "casesTotal": len(doc["cases"])}
    return doc


# ---------------------------------------------------------------------------------------------------------
# Grading one run


def _pending(extra=None):
    return dict({"status": "pending", "human": None}, **(extra or {}))


def grade_run(entry, arm, record, workspace, before, ctx):
    """Grade one run. Returns (graders, evidence graders, judge log). Judge calls stop at the cost ceiling."""
    case, graders_case, expected = entry["cases"], entry["graders"], entry["expected"]["expected"]
    graded, details, judged = [], {}, {}
    diff, changes = workspace_diff(before, workspace)
    record["diff"], record["changes"] = diff, changes
    copilot = record["host"] == "copilot"
    for grader in graders_case.get("code", ()):
        if not applies(grader, arm):
            continue
        item = {"id": grader["id"], "kind": "code", "type": grader["type"], "weight": grader.get("weight", 1.0),
                "verdict": None, "error": None, "review": None}
        by_person = copilot and grader["type"] == "tool_used" and not (
            grader["tool"] == "Skill" and record.get("skillCallsVerified"))
        if by_person:
            adapter = _tool_adapter(grader)
            fact = fact_question(adapter)
            if fact:
                question, passing = fact
                correct, incorrect = (("yes", "no") if passing == "y" else ("no", "yes"))
                rubric = {"pass_all": ["The answer to \"%s\" is %s." % (question, correct)],
                          "fail_any": ["The answer to \"%s\" is %s." % (question, incorrect)]}
            else:
                question = describe(adapter)
                rubric = {"pass_all": ["The run follows this rule: %s." % question],
                          "fail_any": ["The run breaks this rule: %s." % question]}
            item["review"] = _pending()
            details[grader["id"]] = {"kind": "code", "type": "tool_used", "question": question, "rubric": rubric,
                                     "hints": hints(adapter, record.get("transcriptText", ""))}
            print("  [%s] queued for review -- %s" % (grader["id"], "Copilot's transcript was not recognized"
                  if grader["tool"] == "Skill" else "Copilot's tool events are not verified"))
        else:
            verdict, error = grade_code(grader, record, workspace, before)
            item["verdict"], item["error"] = verdict, error
            details[grader["id"]] = {"kind": "code", "type": grader["type"]}
            if error:
                print("  [%s] error -- %s" % (grader["id"], error))
            else:
                print("  [%s] %s -- %s" % (grader["id"], "pass" if verdict["verdict"] == "correct" else "FAIL",
                                          verdict["evidence"]))
        graded.append(item)
    llm_verdicts = {}
    for grader in graders_case.get("llm", ()):
        item = {"id": grader["id"], "kind": "llm", "weight": grader.get("weight", 1.0), "verdict": None,
                "error": None, "review": None}
        focus_text = read_workspace_file(workspace, grader["focus"]["path"]) if grader.get("focus") else None
        prompt = judge_prompt(grader, expected, record, case["prompt"], diff, focus_text)
        verdict, error, raw = run_judge(ctx["claude"], prompt, ctx["judge_model"], ctx["budget"])
        item["verdict"], item["error"] = verdict, error
        if verdict:
            llm_verdicts[grader["id"]] = verdict
        judged[grader["id"]] = {"prompt": prompt, "reply": raw}
        details[grader["id"]] = {"kind": "llm", "rubric": grader["rubric"],
                                 "focus": {"path": grader["focus"]["path"], "text": cap(focus_text or "", SCREEN_CAP, "file")}
                                 if grader.get("focus") else None}
        print("  [%s] llm: %s" % (grader["id"], error and "error -- %s" % error or "%s -- %s" % (
            verdict["verdict"], verdict["explanation"])))
        graded.append(item)
    queue = {g["id"] for g in definitions.needs_human(entry["expected"], graders_case, llm_verdicts)}
    for item in graded:
        if item["kind"] == "llm" and item["id"] in queue:
            item["review"] = _pending()
    for grader in graders_case.get("human", ()):
        item = {"id": grader["id"], "kind": "human", "weight": grader.get("weight", 1.0), "verdict": None,
                "error": None, "review": _pending() if grader["id"] in queue else {"status": "not_needed", "human": None}}
        details[grader["id"]] = {"kind": "human", "question": grader["question"], "rubric": grader["rubric"]}
        if item["review"]["status"] == "pending":
            print("  [%s] queued for review: %s" % (grader["id"], grader["question"]))
        graded.append(item)
    for item in graded:
        if item["kind"] == "llm" and item["review"]:
            print("  [%s] queued for review" % item["id"])
    return graded, details, judged


# ---------------------------------------------------------------------------------------------------------
# The result


def write_json(path, doc):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def select_cases(entries, globs=(), tag=None):
    chosen = []
    for entry in entries:
        case = entry["cases"]
        if globs and not any(fnmatch.fnmatch(entry["name"], g) for g in globs):
            continue
        if tag and tag not in case.get("tags", ()) and tag != case["kind"]:
            continue
        chosen.append(entry)
    return chosen


def check_plugin(plugin_dir, repo):
    """The plugin's name and its cases, or Refused before anything starts."""
    plugin = os.path.basename(plugin_dir.rstrip(os.sep))
    if not os.path.isdir(os.path.join(plugin_dir, "skills")):
        raise Refused("%s is not a plugin folder (no skills/ inside)" % plugin_dir)
    if not definitions.is_migrated(plugin_dir):
        raise Refused("%s has no eval cases (no evals/<skill>/cases.json)" % plugin)
    report = definitions.run(repo, only=plugin)
    if report.errors:
        raise Refused("the eval definitions of %s have %d error(s); fix them first "
                      "(python3 tools/check_eval_definitions.py):\n  %s" % (plugin, len(report.errors),
                                                                        "\n  ".join(report.errors[:10])))
    return plugin, definitions.load_plugin_evals(plugin_dir)


def interrupt(signum, frame):
    raise KeyboardInterrupt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("plugin_dir", help="plugins/<plugin>, a plugin whose evals are JSON")
    parser.add_argument("--host", required=True, choices=("claude", "copilot"))
    parser.add_argument("--case", action="append", default=[], metavar="GLOB",
                        help="only cases whose name matches this glob; repeat it for several")
    parser.add_argument("--tag", help="only cases with this tag or kind (trigger, behavior)")
    parser.add_argument("--arms", default="with,without", help="with, or with,without (default)")
    parser.add_argument("--runs", type=int, help="runs per case and arm; overrides each case's `runs` (default 1)")
    parser.add_argument("--model", help="the agent's model, the same for both arms")
    parser.add_argument("--reasoning-effort", dest="effort",
                        choices=("none", "minimal", "low", "medium", "high", "xhigh", "max"),
                        help="Copilot only: pin the reasoning effort")
    parser.add_argument("--judge-model", default="haiku", help="the model of the LLM judge (default: haiku)")
    parser.add_argument("--max-cost-usd", type=float, default=2.0,
                        help="ceiling for the whole run, agent and judge calls together, greater than 0 and at most %d (default 2)" % MAX_COST_LIMIT)
    parser.add_argument("--keep", action="store_true", help="keep the scratch workspaces")
    parser.add_argument("--no-sandbox", dest="no_sandbox", action="store_true",
                        help="run cases that allow Bash without the OS sandbox, as you, with your whole home folder "
                             "readable; the file-tool confinement stays. Needed where the sandbox cannot start "
                             "(native Windows, Linux without bwrap and socat)")
    parser.add_argument("--sandbox-read", dest="sandbox_read", action="append", default=[], metavar="DIR",
                        help="Claude only: also let a sandboxed Bash read this folder (an existing folder, not your "
                             "home folder or a parent of it); repeat it for several. For a tool the runner cannot "
                             "find, such as a pyenv shim's `~/.pyenv/libexec`")
    parser.add_argument("--stop-file", metavar="PATH",
                        help="stop, killing the host and saving a partial result, once this file exists "
                             "(the Skill Manager's Stop; a Windows terminate() cannot signal)")
    args = parser.parse_args(argv)
    try:
        return run(args)
    except Refused as exc:
        raise SystemExit(str(exc))


def run(args):
    plugin_dir = os.path.abspath(args.plugin_dir)
    repo = os.path.dirname(os.path.dirname(plugin_dir))
    plugin, entries = check_plugin(plugin_dir, repo)
    if not 0 < args.max_cost_usd <= MAX_COST_LIMIT:
        raise Refused("--max-cost-usd must be greater than 0 and at most %d" % MAX_COST_LIMIT)
    if args.runs is not None and args.runs < 1:
        raise Refused("--runs must be at least 1")
    arms = [a for a in ("with", "without") if a in args.arms.split(",")]
    if not arms or "with" not in arms:
        raise Refused("--arms is `with` or `with,without`")
    if args.effort and args.host != "copilot":
        raise Refused("--reasoning-effort is for --host copilot")
    SANDBOX_READ[:] = check_sandbox_read(args.sandbox_read)
    chosen = select_cases(entries, args.case, args.tag)
    if not chosen:
        raise Refused("no eval case of %s matches" % plugin)
    problem = None if args.no_sandbox else sandbox_problem(args.host)
    blocked = [e["name"] for e in chosen if needs_bash(e["cases"])] if problem else []
    if blocked:
        raise Refused("%s, and %d selected case(s) allow Bash: %s.\nNothing was run. Use WSL2, macOS or Linux with "
                      "bwrap and socat, or pass --no-sandbox to run them unsandboxed, as you, with your home folder "
                      "readable." % (problem, len(blocked), ", ".join(blocked)))
    problems, folders = requires_problems(chosen, args.host == "claude" and not args.no_sandbox)
    if problems:
        raise Refused(requires_message(problems, folders))
    check_links(plugin_dir, repo)
    if args.host == "copilot" and not args.no_sandbox:
        clash = [e["name"] for e in chosen if needs_bash(e["cases"]) and copilot_settings_in(e["cases"]["situation"], repo)]
        if clash:
            raise Refused("%d selected case(s) have a fixture with %s, which the runner must write itself to turn "
                          "Copilot's sandbox network off: %s.\nNothing was run." % (len(clash), COPILOT_SETTINGS_REL,
                                                                                     ", ".join(clash)))
    claude = shutil.which("claude")
    needs_judge = any(e["graders"].get("llm") for e in chosen)
    if args.host == "claude" and not claude:
        raise Refused("claude not found on PATH; install Claude Code and sign in")
    if needs_judge and not claude:
        raise Refused("claude not found on PATH: the LLM judge runs through your Claude Code sign-in")
    if args.host == "copilot":
        if not shutil.which("copilot"):
            raise Refused("copilot not found on PATH; install GitHub Copilot CLI")
        print("checking that copilot runs with %s ..." % (" ".join(model_flags(args.model, args.effort)) or "its defaults"))
        ok, output = preflight(args.model, args.effort)
        if not ok:
            lines = "\n".join("    | " + line[:220] for line in output.splitlines()[-12:])
            raise Refused("%s\n\n%s" % (lines or "    (no output)", PREFLIGHT_HINT
                                         % "".join(" " + f for f in model_flags(args.model, args.effort))))

    started = time.strftime("%Y-%m-%dT%H-%M-%SZ", time.gmtime())
    out_dir = unique_dir(os.path.join(plugin_dir, "evals", "results", "%s-%s" % (args.host, started)))
    scratch = tempfile.mkdtemp(prefix="run-eval-")
    ctx = {"claude": claude, "judge_model": args.judge_model, "budget": Budget(args.max_cost_usd)}
    doc = {"schemaVersion": SCHEMA_VERSION, "host": args.host, "runner": "run_eval", "model": args.model,
           "reasoningEffort": args.effort, "judgeModel": args.judge_model, "costUsd": 0.0, "partial": False,
           "partialReason": None, "suite": {"plugins": [{"name": plugin}], "sandboxReadCount": len(SANDBOX_READ)}, "aggregates": {}, "cases": [],
           "startedAt": started}
    if args.host == "copilot":
        doc["costNote"] = COPILOT_NOTE
    STOP["file"] = os.path.abspath(args.stop_file) if args.stop_file else None
    previous = None
    try:
        previous = signal.signal(signal.SIGTERM, interrupt)  # a `kill`, or the Skill Manager's Stop, saves a partial result
    except (AttributeError, ValueError):
        pass
    total = sum((args.runs or e["cases"].get("runs", 1)) * len(arms) for e in chosen)
    print("%d case(s), %d run(s); results go to %s" % (len(chosen), total, os.path.relpath(out_dir)))
    try:
        run_all(args, plugin, plugin_dir, repo, chosen, arms, out_dir, scratch, ctx, doc)
    except KeyboardInterrupt:
        doc["partial"], doc["partialReason"] = True, "interrupted"
        print("\ninterrupted; saving what was graded")
    except SetupError as exc:
        # A workspace that cannot be built is a setup problem, not a result: leave no empty results folder.
        if not any(a for c in doc["cases"] for a in c["arms"].values()):
            shutil.rmtree(out_dir, ignore_errors=True)
            shutil.rmtree(scratch, ignore_errors=True)
            raise Refused(str(exc))
        doc["partial"], doc["partialReason"] = True, "setup_failed"
        print("\nstopping: %s" % exc)
    finally:
        STOP["file"] = None
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)
    doc["costUsd"] = round(ctx["budget"].spent, 4)
    summarize(doc)
    write_json(os.path.join(out_dir, "aggregate-result.json"), doc)
    if not args.keep:
        shutil.rmtree(scratch, ignore_errors=True)
    pending = sum(len(r["pendingReview"]) for c in doc["cases"] for a in c["arms"].values() for r in a)
    print("\ncost: $%.4f of the $%g ceiling%s" % (doc["costUsd"], args.max_cost_usd,
                                                  "" if args.host == "claude" else " (judge calls only)"))
    if doc["partial"]:
        print("partial: %s" % doc["partialReason"])
    if pending:
        print("%d grader(s) wait for a person: open the Review tab of `python3 tools/skill_manager.py`" % pending)
    print("wrote %s" % os.path.relpath(os.path.join(out_dir, "aggregate-result.json")))
    print("see it with: python3 tools/build_eval_board.py")
    return 0


def run_all(args, plugin, plugin_dir, repo, chosen, arms, out_dir, scratch, ctx, doc):
    budget = ctx["budget"]
    for entry in chosen:
        case = dict(entry["cases"], name=entry["name"])
        case_doc = {"name": entry["name"], "owner": entry["owner"], "aggregates": {}, "arms": {"with": [], "without": []}}
        doc["cases"].append(case_doc)
        runs = args.runs or case.get("runs", 1)
        for number in range(1, runs + 1):
            for arm in arms:
                if stop_requested():
                    raise KeyboardInterrupt
                if budget.exhausted():
                    doc["partial"], doc["partialReason"] = True, "cost_ceiling"
                    print("\nthe cost ceiling was reached; no new call starts")
                    return
                print("\n=== %s · %s plugin · run %d ===" % (entry["name"], arm, number))
                case_doc["arms"][arm].append(run_one(args, plugin, plugin_dir, repo, entry, case, arm, number, out_dir,
                                                     scratch, ctx))
                if budget.exhausted():
                    doc["partial"], doc["partialReason"] = True, "cost_ceiling"
                    print("\nthe cost ceiling was reached; no new call starts")
                    return


def run_one(args, plugin, plugin_dir, repo, entry, case, arm, number, out_dir, scratch, ctx):
    base = "%s-%s-%d" % (entry["name"], arm, number)
    workspace = build_workspace(case["situation"], repo, os.path.join(scratch, base))
    mode = sandbox_mode(case, args.no_sandbox)
    if args.host == "copilot" and mode == "on":
        write_copilot_settings(workspace)
    before = snapshot(workspace)
    timeout = case.get("timeout_seconds", DEFAULT_TIMEOUT)
    copy = copy_plugin(plugin_dir, scratch, base) if arm == "with" else None
    temp = agent_temp(scratch, base)
    if args.host == "claude":
        record = run_claude_agent(ctx["claude"], case, arm, workspace, copy, plugin, out_dir, base, args.model,
                                  ctx["budget"], timeout, mode == "on", temp, plugin_skill_names(plugin_dir))
    else:
        record = run_copilot_agent(case, arm, workspace, copy, out_dir, base, args.model, args.effort, timeout,
                                   mode == "on", temp)
    print("%s after %ss" % (record["error"] or "%s finished" % args.host, record["seconds"]))
    for name in record["transcript"]:
        path = os.path.join(out_dir, name)
        print("transcript file: %s" % os.path.relpath(path, repo).replace(os.sep, "/"))
    run = {"run": number, "score": None, "error": record["error"], "stopped": record["stopped"],
           "isolation": record["isolation"], "sandbox": mode, "seconds": record["seconds"],
           "costUsd": record["costUsd"], "transcript": record["transcript"][0] if record["transcript"] else None, "evidence": base + ".evidence.json",
           "graders": [], "pendingReview": []}
    evidence = {"schemaVersion": SCHEMA_VERSION, "case": entry["name"], "arm": arm, "run": number,
                "prompt": case["prompt"], "expected": entry["expected"]["expected"],
                "reply": cap(record["reply"], SCREEN_CAP, "reply"), "replySource": record["replySource"],
                "toolCalls": [{"tool": c["tool"], "input": json.dumps(c["input"])[:SCREEN_CAP]} for c in record["toolCalls"]],
                "toolCallsVerified": record["toolCallsVerified"],
                "transcripts": record["transcript"],
                "isolation": {"state": record["isolation"], "loaded": record["loaded"]}, "sandbox": mode, "diff": "", "changes": {},
                "graders": {}, "judge": {}}
    if record["host"] == "copilot":
        for target in (run, evidence):
            target.update(skillCallsVerified=record["skillCallsVerified"], copilotVersion=record["copilotVersion"])
    if record["fatal"]:
        print("  -> not graded: a run that did not finish would pass every `must not` grader")
    else:
        graders, details, judged = grade_run(entry, arm, record, workspace, before, ctx)
        run["graders"] = graders
        evidence.update(diff=cap(record["diff"], SCREEN_CAP, "diff"), changes=record["changes"], graders=details, judge=judged)
        run["score"] = run_score(graders)
        run["pendingReview"] = pending_ids(graders)
        print("  -> score %s" % ("—" if run["score"] is None else "%.2f" % run["score"]) +
              ("; %d waiting for review" % len(run["pendingReview"]) if run["pendingReview"] else ""))
    write_json(os.path.join(out_dir, run["evidence"]), evidence)
    return run


if __name__ == "__main__":
    sys.exit(main())
