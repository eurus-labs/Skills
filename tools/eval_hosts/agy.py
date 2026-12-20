"""Antigravity CLI (`agy`) eval host adapter (agent runs and LLM judge)."""

import json
import os
import shutil
import sys
import tempfile

from . import process
from . import sandbox as sandbox_mod
from .base import Host, JUDGE_TIMEOUT, RAW_CAP, Refused, RunContext, RunRecord, SetupError
from .claude import check_isolation

_TOOLS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)
import check_eval_definitions as definitions  # noqa: E402

AGY_NOTE = ("Antigravity agent and judge runs are billed to your Antigravity plan and report no cost; costUsd counts "
            "only calls on hosts that report USD.")
AGY_PLUGINS_REL = ".agents/plugins"
AGY_MANIFEST_REL = ".antigravity-plugin/plugin.json"
AGY_JUDGE_PROMPT = "Read judge-input.md in this folder and do exactly what it says."
AGY_EMPTY_OUTPUT_ERROR = "agy printed no result (see agy issue 76)"
AGY_SANDBOX_PROBLEM = "agy's sandbox is not verified to confine reads and network"


def _read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def global_plugin_dir(plugin):
    """Antigravity's global plugin directory for `plugin` (`~/.gemini/config/plugins/<plugin>`)."""
    return os.path.join(sandbox_mod.home_folder(), ".gemini", "config", "plugins", plugin)


def agy_plugins_in(situation, repo):
    """True when a fixture or git folder of `situation` already holds `.agents/plugins/`."""
    keys = {"fixture": ("path",), "git": ("base", "change")}.get(situation["type"], ())
    for k in keys:
        path = definitions.resolve_in_repo(repo, situation[k])
        if path is None:
            raise SetupError("situation path %r is not a folder inside the repository" % situation[k])
        if os.path.exists(os.path.join(path, *AGY_PLUGINS_REL.split("/"))):
            return True
    return False


def write_agy_manifest(plugin_root, plugin_name):
    """Write `.antigravity-plugin/plugin.json` into the throwaway plugin copy from its `.claude-plugin/plugin.json`
    (Part A showed agy 1.6.1 ignores `.claude-plugin/plugin.json` and loads skills only when the Antigravity manifest
    is present)."""
    manifest_path = os.path.join(plugin_root, *AGY_MANIFEST_REL.split("/"))
    if os.path.isfile(manifest_path):
        return manifest_path
    source_data = {}
    for rel in ((".claude-plugin", "plugin.json"), (".github", "plugin", "plugin.json")):
        candidate = os.path.join(plugin_root, *rel)
        if os.path.isfile(candidate):
            try:
                loaded = json.loads(_read(candidate))
                if isinstance(loaded, dict):
                    source_data = loaded
                    break
            except ValueError:
                pass
    manifest = {
        "name": source_data.get("name") or plugin_name,
        "version": source_data.get("version") or "0.0.1",
        "description": source_data.get("description") or plugin_name,
    }
    os.makedirs(os.path.dirname(manifest_path), exist_ok=True)
    with open(manifest_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(manifest, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    return manifest_path


def install_workspace_plugin(workspace, plugin_copy, plugin):
    """Place the throwaway plugin copy at `<workspace>/.agents/plugins/<plugin>/` with `.antigravity-plugin/plugin.json`.
    Refuses if `.agents/plugins` already exists in the workspace."""
    plugins_root = os.path.join(workspace, *AGY_PLUGINS_REL.split("/"))
    if os.path.exists(plugins_root):
        raise SetupError("the workspace already has %s; the runner will not overwrite it" % AGY_PLUGINS_REL)
    target = os.path.join(plugins_root, plugin)
    shutil.copytree(plugin_copy, target)
    write_agy_manifest(target, plugin)
    exclude = os.path.join(workspace, ".git", "info", "exclude")
    if os.path.isdir(os.path.dirname(exclude)):
        with open(exclude, "a", encoding="utf-8") as fh:
            fh.write(".agents/plugins/\n")
    return target


def agy_agent_command(agy, case, model=None, effort=None, timeout=600):
    """Build the headless `agy` agent command (Part A verified flags for agy 1.6.1)."""
    command = [agy, "-p", case["prompt"], "--output-format", "stream-json",
               "--print-timeout", "%ds" % int(timeout)]
    if model:
        command += ["--model", model]
    if effort:
        command += ["--effort", effort]
    return command


class AgyStream:
    """Reads Antigravity CLI's `--output-format stream-json` NDJSON, line by line.

    Verified against real `agy 1.6.1` transcripts (Part A, `doc/runbooks/agy-eval-probe.md`):
    - `init`: `{"event": "init", "init": {"cwd": ..., "tools": [...], "permission_mode": ...}}` (no plugins/skills).
    - `step_update`: `agent_response` steps carry `text_delta` (and `usage` on `DONE`); `tool` steps emit `ACTIVE`
      and `DONE` sharing `step_index` with `tool_name` and `tool_info` (`name`, `parameters`), deduplicated here by
      `step_index`.
    - `result`: `{"event": "result", "result": {"status": "SUCCESS", "response": "...", "usage": {...}}}`.
    """

    def __init__(self):
        self.init = None
        self.tool_calls = []
        self.result = None
        self.usage = None
        self._tool_index = {}
        self._response_steps = []
        self._texts = {}

    def feed(self, line):
        """Process one line; returns False (agy has no runner-side turn kill)."""
        try:
            event = json.loads(line)
        except ValueError:
            return False
        if not isinstance(event, dict):
            return False
        kind = event.get("event")
        if kind == "init" and self.init is None:
            self.init = event.get("init") if isinstance(event.get("init"), dict) else event
        elif kind == "step_update":
            update = event.get("step_update") if isinstance(event.get("step_update"), dict) else {}
            step_index = update.get("step_index")
            step_type = update.get("step_type")
            if step_type == "agent_response":
                key = step_index if step_index is not None else "step-%d" % len(self._response_steps)
                if key not in self._texts:
                    self._response_steps.append(key)
                    self._texts[key] = []
                if isinstance(update.get("text_delta"), str):
                    self._texts[key].append(update["text_delta"])
                if isinstance(update.get("usage"), dict):
                    self.usage = update["usage"]
            elif step_type == "tool":
                info = update.get("tool_info") if isinstance(update.get("tool_info"), dict) else {}
                name = info.get("name") or update.get("tool_name") or "?"
                params = info.get("parameters") if isinstance(info.get("parameters"), dict) else {}
                if step_index is not None and step_index in self._tool_index:
                    entry = self.tool_calls[self._tool_index[step_index]]
                    if name != "?":
                        entry["tool"] = name
                    if params:
                        entry["input"] = params
                else:
                    if step_index is not None:
                        self._tool_index[step_index] = len(self.tool_calls)
                    self.tool_calls.append({"tool": name, "input": params})
        elif kind == "result":
            res = event.get("result") if isinstance(event.get("result"), dict) else event
            self.result = res
            if isinstance(res.get("usage"), dict):
                self.usage = res["usage"]
        return False

    def reply(self):
        if isinstance(self.result, dict) and isinstance(self.result.get("response"), str) and self.result["response"].strip():
            return self.result["response"]
        for key in reversed(self._response_steps):
            text = "".join(self._texts[key])
            if text.strip():
                return text
        return ""


def run_agy_agent(agy, case, arm, workspace, plugin, out_dir, base, model, effort, timeout, temp=None, skills=()):
    """One agent run on Antigravity CLI. Returns a `RunRecord`."""
    stream = AgyStream()
    log = os.path.join(out_dir, base + ".jsonl")
    command = agy_agent_command(agy, case, model, effort, timeout)
    env = AgyHost().env(temp) if temp else None
    ran = process.run_streaming(command, workspace, timeout, log, os.path.join(out_dir, base + ".stderr.txt"),
                                stream.feed, env)
    reply = stream.reply()
    error, fatal = None, False
    if ran["start_error"]:
        error, fatal = ran["start_error"], True
    elif ran["timed_out"]:
        error, fatal = "timed out after %ds" % timeout, True
    elif ran["code"] not in (0, None) and not ran["stopped"]:
        detail = process.tail(ran["stderr"])
        error, fatal = "agy exited %s%s" % (ran["code"], ": " + detail if detail else ""), True
    elif isinstance(stream.result, dict) and str(stream.result.get("status", "SUCCESS")).upper() not in ("SUCCESS", "OK", ""):
        detail = stream.result.get("error") or stream.result.get("status")
        error, fatal = "agy reported %s" % detail, True
    elif stream.result is None and not reply.strip():
        error, fatal = AGY_EMPTY_OUTPUT_ERROR, True
    iso, problem, loaded = check_isolation(stream.init, plugin, skills, arm)
    if problem and not error:
        error = problem
    has_result_reply = (isinstance(stream.result, dict) and isinstance(stream.result.get("response"), str)
                        and bool(stream.result["response"].strip()))
    transcript_text = _read(log) if os.path.isfile(log) else ""
    return RunRecord(
        host="agy",
        transcript=[os.path.basename(log)],
        seconds=ran["seconds"],
        costUsd=None,
        toolCalls=stream.tool_calls,
        toolCallsVerified=False,
        skillCallsVerified=False,
        reply=reply,
        replySource="result" if has_result_reply else "agent_response",
        stopped=None,
        error=error,
        fatal=fatal,
        isolation=iso,
        loaded=loaded,
        command=command,
        transcriptText=transcript_text,
        usage=stream.usage,
    )


def agy_judge_command(agy, schema_path, model=None, timeout=JUDGE_TIMEOUT):
    """The agy judge command: reads `judge-input.md` from an empty temp folder with stdin closed."""
    command = [agy, "-p", AGY_JUDGE_PROMPT, "--output-format", "json",
               "--json-schema", schema_path, "--print-timeout", "%ds" % int(timeout)]
    if model:
        command += ["--model", model]
    return command


def parse_agy_judge(stdout):
    """(verdict, None) or (None, the problem). `structured_output`, else `response` parsed as JSON; then the schema."""
    try:
        doc = json.loads(stdout)
    except ValueError:
        return None, "the reply is not JSON"
    if not isinstance(doc, dict):
        return None, "the reply is not a JSON object"
    status = doc.get("status")
    if isinstance(status, str) and status.upper() not in ("SUCCESS", "OK", ""):
        return None, "agy judge reported %s" % status
    verdict = doc.get("structured_output")
    if not isinstance(verdict, dict):
        response = doc.get("response")
        try:
            verdict = json.loads(response) if isinstance(response, str) and response.strip() else None
        except ValueError:
            return None, "the response is not JSON"
    if not isinstance(verdict, dict):
        return None, "the reply holds no verdict"
    problems = definitions.check_verdict("llm", verdict)
    if problems:
        return None, "the verdict is not valid: %s" % "; ".join(problems)
    return verdict, None


class AgyHost(Host):
    id = "agy"
    label = "Antigravity CLI"
    short = "Antigravity"
    exe = "agy"
    reports_cost = False
    tool_events_verified = False
    skill_events_verified = False
    can_judge = True
    install_actions = False
    efforts = ("none", "low", "medium", "high", "xhigh", "max")
    cost_note = AGY_NOTE
    default_judge_model = None
    sandbox_read_supported = False
    version_key = None
    missing_judge_message = "agy not found on PATH; install Antigravity CLI and sign in"
    ignored_workspace_paths = (AGY_PLUGINS_REL,)

    def check(self, options):
        super().check(options)
        clash = [e["name"] for e in options.chosen if agy_plugins_in(e["cases"]["situation"], options.repo)]
        if clash:
            raise Refused("%d selected case(s) have a fixture with %s, which the runner must write itself on the with "
                          "arm: %s.\nNothing was run." % (len(clash), AGY_PLUGINS_REL, ", ".join(clash)))
        global_copy = global_plugin_dir(options.plugin)
        if os.path.exists(global_copy):
            raise Refused("a global Antigravity plugin named %r is installed at %s and would load on both arms; "
                          "move or rename that folder before running evals for %s.\nNothing was run."
                          % (options.plugin, global_copy, options.plugin))
        if not shutil.which(self.exe):
            raise Refused("agy not found on PATH; install Antigravity CLI and sign in")

    def sandbox_problem(self):
        return AGY_SANDBOX_PROBLEM

    def prepare(self, run: RunContext) -> None:
        if run.arm == "with" and run.plugin_copy:
            install_workspace_plugin(run.workspace, run.plugin_copy, run.plugin)

    def run_agent(self, run: RunContext) -> RunRecord:
        agy = shutil.which(self.exe) or self.exe
        return run_agy_agent(
            agy, run.case, run.arm, run.workspace, run.plugin, run.out_dir, run.base,
            run.model, run.effort, run.timeout, run.temp_dir, run.skills,
        )

    def judge(self, prompt, schema, model, budget, timeout=JUDGE_TIMEOUT):
        agy = shutil.which(self.exe) or self.exe
        tmp = tempfile.mkdtemp(prefix="run-eval-agy-judge-")
        work = os.path.join(tmp, "work")
        schema_path = os.path.join(tmp, "llm-verdict.schema.json")
        try:
            os.makedirs(work)
            with open(os.path.join(work, "judge-input.md"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(prompt)
            with open(schema_path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(schema)
            command = agy_judge_command(agy, schema_path, model or self.default_judge_model, timeout)
            try:
                code, raw, err, status = process.run_captured(command, work, timeout, input_text=None)
            except OSError as exc:
                return None, "could not start the judge: %s" % exc, ""
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        raw = raw or ""
        if status == "timeout":
            return None, "the judge timed out after %ds" % timeout, ""
        if code != 0:
            return None, "the judge exited %d: %s" % (code, process.tail((err or "") + raw)), raw[:RAW_CAP]
        verdict, problem = parse_agy_judge(raw)
        if problem:
            return None, "%s (reply: %s)" % (problem, raw[:RAW_CAP]), raw[:RAW_CAP]
        return verdict, None, raw[:RAW_CAP]
