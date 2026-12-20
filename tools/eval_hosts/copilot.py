"""GitHub Copilot CLI eval host adapter."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

from . import process
from . import sandbox as sandbox_mod
from .base import Host, Refused, RunContext, RunRecord, SetupError

_TOOLS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)
import check_eval_definitions as definitions  # noqa: E402

COPILOT_NOTE = ("Copilot agent runs are billed to your Copilot plan and report no cost; costUsd counts only the "
                "judge calls.")
COPILOT_SETTINGS = {"sandbox": {"enabled": True, "userPolicy": {"network": {"allowOutbound": False,
                                                                              "allowLocalNetwork": False}}}}
COPILOT_SETTINGS_REL = ".github/copilot/settings.json"
PREFLIGHT_HINT = """Copilot did not run the trivial check prompt. Common causes:
  - the model is not available on your plan or organization: start `copilot`, type /model, and use a name from that list;
  - the model does not offer that reasoning effort: leave out --reasoning-effort, or try another level;
  - you are not signed in: run `copilot login`.
Run the same flags yourself to see the whole message:
  copilot -p "Reply with the single word: ok"%s"""


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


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
    `--disallow-temp-dir` removes the system temp folder it sits in. These flags are checked in `copilot --help` only,
    never on a real run."""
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


def copilot_settings_in(situation, repo):
    """True when a fixture or git folder of `situation` already holds the Copilot repository settings file."""
    keys = {"fixture": ("path",), "git": ("base", "change")}.get(situation["type"], ())
    for k in keys:
        path = definitions.resolve_in_repo(repo, situation[k])
        if path is None:
            raise SetupError("situation path %r is not a folder inside the repository" % situation[k])
        if os.path.exists(os.path.join(path, *COPILOT_SETTINGS_REL.split("/"))):
            return True
    return False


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
                                    start_new_session=not process.IS_WINDOWS)
        except OSError as exc:
            return "could not start copilot: %s" % exc, 0.0
        status = process.wait_polled(proc, timeout)
    seconds = round(time.time() - started, 1)
    if status == "stop":
        raise KeyboardInterrupt
    if status == "timeout":
        return "timed out after %ds" % timeout, seconds
    return (None if status == 0 else "copilot exited %d" % status), seconds


def run_copilot_agent(case, arm, workspace, plugin_dir, out_dir, base, model, effort, timeout, sandbox=False,
                      temp=None):
    command = copilot_command({"name": case["name"], "prompt": case["prompt"]}, arm, workspace, plugin_dir,
                              out_dir, model, effort, sandbox, "Bash" in case["allowed_tools"], temp)
    share = os.path.join(out_dir, base + ".md")
    command[command.index("--share") + 1] = share
    log = os.path.join(out_dir, base + ".jsonl")
    env = CopilotHost().env(temp) if temp else None
    error, seconds = run_copilot_polled(command, log, timeout, env)
    text = _read(log) if os.path.isfile(log) else ""
    reply, calls, info = read_copilot(text)
    source = "jsonl"
    if not reply and os.path.isfile(share):
        reply, source = _read(share), "share markdown"
    names = [os.path.basename(p) for p in (log, share) if os.path.isfile(p)]
    return RunRecord(
        host="copilot",
        transcript=names,
        seconds=seconds,
        costUsd=None,
        toolCalls=calls,
        toolCallsVerified=False,
        skillCallsVerified=info["recognized"],
        hostVersion=info["copilotVersion"],
        reply=reply,
        replySource=source,
        stopped=None,
        error=error,
        fatal=bool(error),
        isolation="unverified",
        loaded=None,
        command=command,
        transcriptText=text + ("\n" + _read(share) if os.path.isfile(share) else ""),
    )


class CopilotHost(Host):
    id = "copilot"
    label = "Copilot CLI"
    short = "Copilot"
    exe = "copilot"
    reports_cost = False
    tool_events_verified = False
    skill_events_verified = True
    can_judge = False
    install_actions = True
    efforts = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
    cost_note = COPILOT_NOTE
    default_judge_model = None
    sandbox_read_supported = False
    version_key = "copilotVersion"
    missing_judge_message = ""

    def env(self, temp):
        env = super().env(temp)
        env["COPILOT_PLUGIN_DIR_ONLY"] = "true"
        return env

    def check(self, options):
        super().check(options)
        if not options.no_sandbox:
            clash = [e["name"] for e in options.chosen
                     if "Bash" in e["cases"]["allowed_tools"]
                     and copilot_settings_in(e["cases"]["situation"], options.repo)]
            if clash:
                raise Refused("%d selected case(s) have a fixture with %s, which the runner must write itself to turn "
                              "Copilot's sandbox network off: %s.\nNothing was run."
                              % (len(clash), COPILOT_SETTINGS_REL, ", ".join(clash)))
        if not shutil.which(self.exe):
            raise Refused("copilot not found on PATH; install GitHub Copilot CLI")
        print("checking that copilot runs with %s ..."
              % (" ".join(model_flags(options.model, options.effort)) or "its defaults"))
        ok, output = preflight(options.model, options.effort)
        if not ok:
            lines = "\n".join("    | " + line[:220] for line in output.splitlines()[-12:])
            raise Refused("%s\n\n%s" % (lines or "    (no output)", PREFLIGHT_HINT
                                         % "".join(" " + f for f in model_flags(options.model, options.effort))))

    def sandbox_problem(self):
        if sandbox_mod.current_os_family() == "linux" and not shutil.which("bwrap"):
            return "Copilot's sandbox on Linux needs bwrap on PATH"
        return None

    def prepare(self, run: RunContext) -> None:
        if run.sandbox:
            write_copilot_settings(run.workspace)

    def run_agent(self, run: RunContext) -> RunRecord:
        return run_copilot_agent(
            run.case, run.arm, run.workspace, run.plugin_copy, run.out_dir, run.base,
            run.model, run.effort, run.timeout, run.sandbox, run.temp_dir,
        )
