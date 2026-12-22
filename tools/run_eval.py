#!/usr/bin/env python3
"""Run a migrated plugin's eval cases on any registered eval host and grade them the same way on every host.

A migrated plugin keeps its cases in JSON: `plugins/<plugin>/evals/<skill>/{cases,graders,expected}.json` (plan 32).
This runner reads them through `check_eval_definitions.load_plugin_evals` and, for every case and both arms (with
the plugin and without it), builds a workspace from the case's `situation`, delegates execution to the host adapter
in `tools/eval_hosts/`, saves the transcript and grades the run:

- code graders (`tool_used`, `regex` over a file, `file_exists`) by script; when a host's `toolCallsVerified` is
  false, `tool_used` graders are queued for a person unless the grader is `tool: Skill` and the run's
  `skillCallsVerified` is true;
- `llm` graders by an LLM judge host (default: the host named by `eval_hosts.DEFAULT_JUDGE_HOST`). The judge has
  no tools and sees only the evidence the prompt gives it; it answers `unknown` when that is not enough;
- the graders `check_eval_definitions.needs_human` picks (every `llm` and `human` grader of a `top` risk case, and
  the `unknown` ones) are queued as `pending` for the Review screen of the Skill Manager. The runner asks nothing.

| Host | Cost reported | Tool events verified | Skill calls verified | Can judge |
| ---- | ------------- | -------------------- | -------------------- | --------- |
| Claude Code | yes (USD) | yes | yes | yes |
| Copilot CLI | no (plan) | no | recognized transcript | no |
| Antigravity CLI | no (plan) | no | no | yes |

    python3 tools/run_eval.py plugins/testing --host claude --case 'write-tests-*' --max-cost-usd 3
    python3 tools/run_eval.py plugins/testing --host copilot --model gpt-5 --arms with
    python3 tools/run_eval.py plugins/testing --host agy --judge-host agy --arms with

The result goes to plugins/<plugin>/evals/results/<host>-<time>/aggregate-result.json (git-ignored), beside the
transcripts and one `*.evidence.json` per run: the prompt, the reply, the tool calls, the diff of the files the run
changed and the judge's prompt and reply. The eval board reads it; `doc/running-evals.md` says how a run is scored.
An interrupted run is saved as partial.

Side effects: starts the chosen host executable (and the judge executable when a case has `llm` graders) as you,
billing your own plan. The agent runs in a scratch folder outside this repository, confined to it and, on the with
arm only, a throwaway copy of the plugin (the without arm gets none, so the baseline cannot find the skill). A case
that allows Bash runs it in the host's OS sandbox where supported; a plugin with a symlink that leaves its folder is
refused before any call. A case's `requires` commands and Python modules are checked before any call. `--no-sandbox`
runs Bash unsandboxed as you and records `sandbox: off`. `--max-cost-usd` covers every host call that reports USD
cost; hosts that do not report USD say so in `costNote`. Writes only under the plugin's evals/results/ and a
temporary folder. Standard library only; workspaces are built in Python (git only for `git` situations).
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
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from build_eval_board import SKILL_IN_MATCH, read  # noqa: E402
import check_eval_definitions as definitions  # noqa: E402
import eval_hosts  # noqa: E402
from eval_hosts import process  # noqa: E402
from eval_hosts.base import (  # noqa: E402
    CheckOptions,
    JUDGE_TIMEOUT,
    RAW_CAP,
    Refused,
    RunContext,
    RunRecord,
    SetupError,
)
from eval_hosts.claude import (  # noqa: E402
    ClaudeStream,
    check_isolation,
    claude_agent_command,
    claude_settings,
    judge_command,
    parse_judge,
    run_claude_agent,
)
from eval_hosts.copilot import (  # noqa: E402
    COPILOT_NOTE,
    COPILOT_SETTINGS,
    COPILOT_SETTINGS_REL,
    PREFLIGHT_HINT,
    copilot_command,
    copilot_settings_in,
    model_flags,
    preflight,
    read_copilot,
    run_copilot_agent,
    run_copilot_polled,
    write_copilot_settings,
)
from eval_hosts.process import (  # noqa: E402
    POLL,
    STOP,
    run_captured,
    run_streaming,
    stop_requested,
    tail,
    wait_polled,
)
from eval_hosts.sandbox import (  # noqa: E402
    PYTHON_QUERY,
    PYTHON_USABLE,
    SANDBOX_READ,
    agent_python,
    home_folder,
    is_home_or_parent,
    keep_readable,
    os_family,
    path_folders_under_home,
    python_prefixes,
    sandbox_read_roots,
    shared_read_denials,
    user_site_packages,
)

SCHEMA_VERSION = 1
DEFAULT_TIMEOUT = 600
JUDGE_CAP = 40000      # characters of diff, and of a focus file, in a judge prompt
SCREEN_CAP = 200000    # characters of any one text in an evidence file
INPUT_CAP = 300        # characters of a tool call's input in a judge prompt
MAX_COST_LIMIT = 50
IS_WINDOWS = process.IS_WINDOWS
GIT_ENV = {"GIT_AUTHOR_NAME": "Eval Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
           "GIT_COMMITTER_NAME": "Eval Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid"}


def kill_tree(proc):
    return process.kill_tree(proc, is_windows=IS_WINDOWS)


# ---------------------------------------------------------------------------------------------------------
# Helpers shared across hosts


FLAGS = {"i": re.IGNORECASE, "m": re.MULTILINE, "s": re.DOTALL}


def files_in(workspace, ignore=()):
    """Every file under the workspace, relative, leaving out .git and any `ignore` relative prefixes."""
    prefixes = tuple(p.strip("/") for p in ignore if p)
    found = set()
    for root, dirs, names in os.walk(workspace):
        rel_root = os.path.relpath(root, workspace).replace(os.sep, "/")
        if rel_root == ".":
            rel_root = ""
        kept = []
        for d in dirs:
            if d == ".git":
                continue
            rel_d = (rel_root + "/" + d) if rel_root else d
            if any(rel_d == p or rel_d.startswith(p + "/") for p in prefixes):
                continue
            kept.append(d)
        dirs[:] = kept
        for name in names:
            rel = (rel_root + "/" + name) if rel_root else name
            if any(rel == p or rel.startswith(p + "/") for p in prefixes):
                continue
            found.add(rel)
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


def fact_question(grader, host_name=None):
    """(question, the answer that passes) for a tool_used grader, asked as a plain fact, or None.

    The graders state a rule ("must NOT call Skill ... setup-verification"); asking "passed?" about a rule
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
    who = host_name or eval_hosts.DEFAULT_UNVERIFIED_SHORT
    tool, match, skill = grader["tool"], grader["match"], skill_of(grader)
    if skill:
        question = "Did %s use the skill `%s`?" % (who, skill)
    elif tool in ("Edit", "Write") and not match:
        question = "Did %s change or create any file?" % who if tool == "Edit" else "Did %s write a new file?" % who
    elif tool == "Bash":
        question = ("Did %s run a shell command matching %s?" % (who, match)) if match else "Did %s run any shell command?" % who
    else:
        question = "Did %s call %s%s?" % (who, tool, " with input matching %s" % match if match else "")
    return question, passing


def hints(grader, transcript):
    """Transcript lines matching the grader's pattern: a hint for the person grading, never a verdict.

    A Skill grader's pattern matches structured skill-call JSON, which an unverified host's transcript may
    not contain, so for those the hint is any line naming the skill."""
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


def unique_dir(path):
    """Create and return `path`, or `path-2`, `path-3`... when two runs start within the same second."""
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


# ---------------------------------------------------------------------------------------------------------
# Cost ceiling


class Budget:
    """One ceiling for the whole invocation: agent runs and judge calls that report USD cost."""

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
        """Add a call's reported cost. A call that ended without one (a timeout, a kill, a safety-net stop)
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


def snapshot(workspace, ignore=()):
    """{relative path: bytes} of every file but .git and `ignore`: what the workspace held before the run."""
    found = {}
    for rel in files_in(workspace, ignore):
        with open(os.path.join(workspace, *rel.split("/")), "rb") as fh:
            found[rel] = fh.read()
    return found


def cap(text, limit, what="text"):
    if len(text) <= limit:
        return text
    return "%s\n[the %s is cut here: %d of %d characters shown]" % (text[:limit], what, limit, len(text))


def workspace_diff(before, workspace, ignore=()):
    """(unified diff of the files the run changed, created or deleted, {path: how it changed})."""
    after = snapshot(workspace, ignore)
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
# Confining the agent (plan 35): the plugin copy, the sandbox check and `requires`


def sandbox_problem(host):
    """Why `host`'s OS sandbox cannot start here, or None."""
    return eval_hosts.get(host).sandbox_problem()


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
    """The environment of an agent process for `host`."""
    return eval_hosts.get(host).env(temp)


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


def plugin_skill_names(plugin_dir):
    root = os.path.join(plugin_dir, "skills")
    if not os.path.isdir(root):
        return []
    return sorted(n for n in os.listdir(root) if os.path.isfile(os.path.join(root, n, "SKILL.md")))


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


def grade_file_exists(grader, workspace, before, ignore=()):
    created = files_in(workspace, ignore) - set(before)
    found = sorted(p for p in created if fnmatch.fnmatch(p, grader["path"]))
    wanted = grader.get("exists", True)
    held = bool(found) == wanted
    what = ("created during the run and matching %s: %s" % (grader["path"], ", ".join(found[:5])) if found else
            "no file created during the run matches %s" % grader["path"])
    return {"verdict": "correct" if held else "incorrect",
            "evidence": "%s (a file must %sexist)" % (what, "" if wanted else "not ")}


def grade_code(grader, record, workspace, before, ignore=()):
    """(verdict, None) or (None, the error). The verdict is checked against the code verdict schema."""
    calls = record["toolCalls"] if isinstance(record, dict) else record.toolCalls
    try:
        if grader["type"] == "tool_used":
            verdict = grade_tool_used(grader, calls)
        elif grader["type"] == "regex":
            verdict = grade_regex(grader, workspace)
        elif grader["type"] == "file_exists":
            verdict = grade_file_exists(grader, workspace, before, ignore)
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
    tool_calls = record["toolCalls"] if isinstance(record, dict) else record.toolCalls
    verified = record["toolCallsVerified"] if isinstance(record, dict) else record.toolCallsVerified
    host_id = record.get("host") if isinstance(record, dict) else record.host
    reply = record["reply"] if isinstance(record, dict) else record.reply
    calls = "\n".join("- %s %s" % (c["tool"], json.dumps(c["input"])[:INPUT_CAP]) for c in tool_calls)
    if not verified:
        who = eval_hosts.get(host_id).short if host_id in eval_hosts.HOSTS else "The host"
        calls = "(%s's tool events are not verified; treat these as hints.)\n" % who + calls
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
        reply=reply or "(no reply)", calls=calls or "(none)",
        diff=cap(diff, JUDGE_CAP, "diff") if diff else "(no file was changed or created)", focus=focus)


def judge_schema():
    schema = definitions.load_schema("llm-verdict")
    return json.dumps({k: v for k, v in schema.items() if k not in definitions.ANNOTATIONS}, separators=(",", ":"))


def run_judge(judge_host, prompt, model, budget, timeout=None):
    """(verdict or None, error or None, raw reply). Any other outcome than a valid verdict is a grading error."""
    if judge_host.reports_cost and budget.exhausted():
        return None, "not judged: the cost ceiling was reached", ""
    verdict, error, raw = judge_host.judge(
        prompt, judge_schema(), model, budget, timeout=JUDGE_TIMEOUT if timeout is None else timeout
    )
    if error:
        return None, error, raw
    problems = definitions.check_verdict("llm", verdict)
    if problems:
        return None, "the verdict is not valid: %s (reply: %s)" % ("; ".join(problems), raw[:RAW_CAP]), raw[:RAW_CAP]
    return verdict, None, raw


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
    """Grade one run. Returns (graders, evidence graders, judge log, diff, changes). Judge calls stop at the cost ceiling."""
    case, graders_case, expected = entry["cases"], entry["graders"], entry["expected"]["expected"]
    graded, details, judged = [], {}, {}
    host = eval_hosts.get(record.host)
    ignore = host.ignored_workspace_paths
    diff, changes = workspace_diff(before, workspace, ignore)
    for grader in graders_case.get("code", ()):
        if not applies(grader, arm):
            continue
        item = {"id": grader["id"], "kind": "code", "type": grader["type"], "weight": grader.get("weight", 1.0),
                "verdict": None, "error": None, "review": None}
        by_person = not record.toolCallsVerified and grader["type"] == "tool_used" and not (
            grader["tool"] == "Skill" and record.skillCallsVerified)
        if by_person:
            adapter = _tool_adapter(grader)
            fact = fact_question(adapter, host.short)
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
                                     "hints": hints(adapter, record.transcriptText)}
            reason = ("%s's transcript was not recognized" % host.short
                      if grader["tool"] == "Skill" and host.skill_events_verified
                      else "%s's tool events are not verified" % host.short)
            print("  [%s] queued for review -- %s" % (grader["id"], reason))
        else:
            verdict, error = grade_code(grader, record, workspace, before, ignore)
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
        verdict, error, raw = run_judge(ctx["judge_host"], prompt, ctx["judge_model"], ctx["budget"])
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
    return graded, details, judged, diff, changes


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
    efforts = tuple(dict.fromkeys(e for h in eval_hosts.HOSTS.values() for e in h.efforts))
    judge_hosts = tuple(k for k, h in eval_hosts.HOSTS.items() if h.can_judge)
    default_judge = eval_hosts.get(eval_hosts.DEFAULT_JUDGE_HOST)
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("plugin_dir", help="plugins/<plugin>, a plugin whose evals are JSON")
    parser.add_argument("--host", required=True, choices=tuple(eval_hosts.HOSTS))
    parser.add_argument("--case", action="append", default=[], metavar="GLOB",
                        help="only cases whose name matches this glob; repeat it for several")
    parser.add_argument("--tag", help="only cases with this tag or kind (trigger, behavior)")
    parser.add_argument("--arms", default="with,without", help="with, or with,without (default)")
    parser.add_argument("--runs", type=int, help="runs per case and arm; overrides each case's `runs` (default 1)")
    parser.add_argument("--model", help="the agent's model, the same for both arms")
    parser.add_argument("--reasoning-effort", dest="effort", choices=efforts,
                        help="pin the reasoning effort (for hosts that support it)")
    parser.add_argument("--judge-host", dest="judge_host", default=eval_hosts.DEFAULT_JUDGE_HOST,
                        choices=tuple(eval_hosts.HOSTS),
                        help="the host that runs LLM graders (supported: %s; default: %s)"
                             % (", ".join(judge_hosts), eval_hosts.DEFAULT_JUDGE_HOST))
    parser.add_argument("--judge-model", default=None,
                        help="the model of the LLM judge (default: the judge host's default, %s for %s)"
                             % (default_judge.default_judge_model, default_judge.id))
    parser.add_argument("--max-cost-usd", type=float, default=2.0,
                        help="ceiling for the whole run, agent and judge calls together, greater than 0 and at most %d (default 2)" % MAX_COST_LIMIT)
    parser.add_argument("--keep", action="store_true", help="keep the scratch workspaces")
    parser.add_argument("--no-sandbox", dest="no_sandbox", action="store_true",
                        help="run cases that allow Bash without the OS sandbox, as you, with your whole home folder "
                             "readable; the file-tool confinement stays. Needed where the sandbox cannot start "
                             "(native Windows, Linux without bwrap and socat)")
    parser.add_argument("--sandbox-read", dest="sandbox_read", action="append", default=[], metavar="DIR",
                        help="also let a sandboxed Bash read this folder (an existing folder, not your "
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
    host = eval_hosts.get(args.host)
    if args.effort and args.effort not in host.efforts:
        if not host.efforts:
            raise Refused("--reasoning-effort is not supported by %s" % host.label)
        raise Refused("--reasoning-effort for %s must be one of: %s" % (host.label, ", ".join(host.efforts)))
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
    problems, folders = requires_problems(chosen, host.sandbox_read_supported and not args.no_sandbox)
    if problems:
        raise Refused(requires_message(problems, folders))
    check_links(plugin_dir, repo)
    judge_host_id = getattr(args, "judge_host", eval_hosts.DEFAULT_JUDGE_HOST) or eval_hosts.DEFAULT_JUDGE_HOST
    judge_host = eval_hosts.get(judge_host_id)
    if not judge_host.can_judge:
        raise Refused("%s cannot run as the LLM judge" % judge_host.label)
    judge_model = args.judge_model if args.judge_model is not None else judge_host.default_judge_model
    needs_judge = any(e["graders"].get("llm") for e in chosen)
    host.check(CheckOptions(
        chosen=chosen, repo=repo, plugin=plugin, plugin_dir=plugin_dir,
        model=args.model, effort=args.effort, no_sandbox=args.no_sandbox,
    ))
    if needs_judge and not shutil.which(judge_host.exe):
        raise Refused(judge_host.missing_judge_message or "%s not found on PATH" % judge_host.exe)

    started = time.strftime("%Y-%m-%dT%H-%M-%SZ", time.gmtime())
    out_dir = unique_dir(os.path.join(plugin_dir, "evals", "results", "%s-%s" % (args.host, started)))
    scratch = tempfile.mkdtemp(prefix="run-eval-")
    ctx = {"host": host, "judge_host": judge_host, "judge_model": judge_model, "budget": Budget(args.max_cost_usd)}
    doc = {"schemaVersion": SCHEMA_VERSION, "host": args.host, "runner": "run_eval", "model": args.model,
           "reasoningEffort": args.effort, "judgeHost": judge_host.id, "judgeModel": judge_model, "costUsd": 0.0,
           "partial": False, "partialReason": None,
           "suite": {"plugins": [{"name": plugin}], "sandboxReadCount": len(SANDBOX_READ)},
           "aggregates": {}, "cases": [], "startedAt": started}
    if host.cost_note:
        doc["costNote"] = host.cost_note
    elif not judge_host.reports_cost:
        doc["costNote"] = "Judge calls on %s report no cost; costUsd counts only the agent calls." % judge_host.label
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
    if host.reports_cost and judge_host.reports_cost:
        cost_scope = ""
    elif not host.reports_cost and judge_host.reports_cost:
        cost_scope = " (judge calls only)"
    elif host.reports_cost and not judge_host.reports_cost:
        cost_scope = " (agent calls only)"
    else:
        cost_scope = " (neither agent nor judge reports USD)"
    print("\ncost: $%.4f of the $%g ceiling%s" % (doc["costUsd"], args.max_cost_usd, cost_scope))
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
    host = ctx["host"]
    base = "%s-%s-%d" % (entry["name"], arm, number)
    workspace = build_workspace(case["situation"], repo, os.path.join(scratch, base))
    mode = sandbox_mode(case, args.no_sandbox)
    timeout = case.get("timeout_seconds", DEFAULT_TIMEOUT)
    copy = copy_plugin(plugin_dir, scratch, base) if arm == "with" else None
    temp = agent_temp(scratch, base)
    run_ctx = RunContext(
        case=case, arm=arm, workspace=workspace, plugin_copy=copy, out_dir=out_dir, base=base,
        model=args.model, effort=args.effort, timeout=timeout, sandbox=(mode == "on"),
        temp_dir=temp, budget=ctx["budget"], plugin=plugin, skills=tuple(plugin_skill_names(plugin_dir)),
    )
    host.prepare(run_ctx)
    before = snapshot(workspace, host.ignored_workspace_paths)
    record = host.run_agent(run_ctx)
    print("%s after %ss" % (record.error or "%s finished" % host.id, record.seconds))
    for name in record.transcript:
        path = os.path.join(out_dir, name)
        print("transcript file: %s" % os.path.relpath(path, repo).replace(os.sep, "/"))
    run = {"run": number, "score": None, "error": record.error, "stopped": record.stopped,
           "isolation": record.isolation, "sandbox": mode, "seconds": record.seconds,
           "costUsd": record.costUsd, "transcript": record.transcript[0] if record.transcript else None,
           "evidence": base + ".evidence.json", "graders": [], "pendingReview": []}
    evidence = {"schemaVersion": SCHEMA_VERSION, "case": entry["name"], "arm": arm, "run": number,
                "prompt": case["prompt"], "expected": entry["expected"]["expected"],
                "reply": cap(record.reply, SCREEN_CAP, "reply"), "replySource": record.replySource,
                "toolCalls": [{"tool": c["tool"], "input": json.dumps(c["input"])[:SCREEN_CAP]} for c in record.toolCalls],
                "toolCallsVerified": record.toolCallsVerified,
                "transcripts": record.transcript,
                "isolation": {"state": record.isolation, "loaded": record.loaded}, "sandbox": mode, "diff": "",
                "changes": {}, "graders": {}, "judge": {}}
    if record.skillCallsVerified is not None:
        for target in (run, evidence):
            target["skillCallsVerified"] = record.skillCallsVerified
    if host.version_key:
        for target in (run, evidence):
            target[host.version_key] = record.hostVersion
    if record.usage is not None:
        for target in (run, evidence):
            target["usage"] = record.usage
    if record.fatal:
        print("  -> not graded: a run that did not finish would pass every `must not` grader")
    else:
        graders, details, judged, diff, changes = grade_run(entry, arm, record, workspace, before, ctx)
        run["graders"] = graders
        evidence.update(diff=cap(diff, SCREEN_CAP, "diff"), changes=changes, graders=details, judge=judged)
        run["score"] = run_score(graders)
        run["pendingReview"] = pending_ids(graders)
        print("  -> score %s" % ("—" if run["score"] is None else "%.2f" % run["score"]) +
              ("; %d waiting for review" % len(run["pendingReview"]) if run["pendingReview"] else ""))
    write_json(os.path.join(out_dir, run["evidence"]), evidence)
    return run


if __name__ == "__main__":
    sys.exit(main())
