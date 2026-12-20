"""Claude Code eval host adapter (agent runs and LLM judge)."""

import json
import os
import shutil
import sys
import tempfile

from . import process
from . import sandbox as sandbox_mod
from .base import Host, JUDGE_TIMEOUT, RAW_CAP, Refused, RunContext, RunRecord

_TOOLS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)
import check_eval_definitions as definitions  # noqa: E402


def claude_settings(workspace, plugin_copy, sandbox, temp=None):
    """The `--settings` object, with absolute paths. The `permissions` block confines Read, Glob and Grep to the
    workspace, the plugin copy and the run's temp folder; the `sandbox` block (left out when `sandbox` is false)
    confines Bash. The without arm passes `plugin_copy=None`: it has no copy, so the baseline cannot find the skill.
    `temp` is the run's own temp folder, readable by Bash. On the with arm the copy is also in `denyWrite`."""
    workspace = os.path.realpath(workspace)
    permissions = {"blockReadsOutsideWorkingDirectories": True}
    copies = [os.path.realpath(plugin_copy)] if plugin_copy else []
    temps = [os.path.realpath(temp)] if temp else []
    if copies or temps:  # the file tools reach the run's temp folder, as Bash does (plan 49)
        permissions["additionalDirectories"] = copies + temps
    settings = {"permissions": permissions}
    if sandbox:
        readable = list(dict.fromkeys([workspace] + copies + temps + sandbox_mod.sandbox_read_roots()))
        settings["sandbox"] = {"enabled": True, "failIfUnavailable": True, "allowUnsandboxedCommands": False,
                               "autoAllowBashIfSandboxed": True,
                               "filesystem": {"denyRead": sandbox_mod.shared_read_denials(), "allowRead": readable},
                               "network": {"allowedDomains": []}}
        if copies:  # additionalDirectories is also writable for the sandbox; the skill under test must not be
            settings["sandbox"]["filesystem"]["denyWrite"] = copies
    return settings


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
    plugin's skill names, read from the checkout, for the isolation check. Returns a `RunRecord`."""
    stream = ClaudeStream(case["max_turns"])
    log = os.path.join(out_dir, base + ".jsonl")
    allowance = float(budget.flag())
    command = claude_agent_command(claude, case, arm, plugin_dir, model, budget, workspace, sandbox, temp)
    env = ClaudeHost().env(temp) if temp else None
    ran = process.run_streaming(command, workspace, timeout, log, os.path.join(out_dir, base + ".stderr.txt"),
                                stream.feed, env)
    charged = 0.0 if ran["start_error"] else budget.charge(stream.cost(), allowance)
    error, fatal = None, False
    if ran["start_error"]:
        error, fatal = ran["start_error"], True
    elif ran["timed_out"]:
        error, fatal = "timed out after %ds" % timeout, True
    elif ran["code"] not in (0, None) and not ran["stopped"] and stream.stopped is None:
        detail = process.tail(ran["stderr"])
        error, fatal = "claude exited %s%s" % (ran["code"], ": " + detail if detail else ""), True
    elif stream.stopped is None and isinstance(stream.result, dict) and (
            stream.result.get("is_error") or str(stream.result.get("subtype", "success")).startswith("error")):
        error, fatal = "claude reported %s" % (stream.result.get("subtype") or "an error"), True
    elif stream.stopped is None and stream.result is None:
        error, fatal = "claude ended without a result event", True
    iso, problem, loaded = check_isolation(stream.init, plugin, skills, arm)
    if problem and not error:
        error = problem
    return RunRecord(
        host="claude",
        transcript=[os.path.basename(log)],
        seconds=ran["seconds"],
        costUsd=charged,
        toolCalls=stream.tool_calls,
        toolCallsVerified=True,
        skillCallsVerified=None,
        reply=stream.reply(),
        replySource="result",
        stopped=stream.stopped,
        error=error,
        fatal=fatal,
        isolation=iso,
        loaded=loaded,
        command=command,
    )


def _default_judge_schema():
    schema = definitions.load_schema("llm-verdict")
    return json.dumps({k: v for k, v in schema.items() if k not in definitions.ANNOTATIONS}, separators=(",", ":"))


def judge_command(claude, model, budget, schema=None):
    """The judge command. The prompt goes in on stdin: a diff of 40,000 characters would not fit on a Windows
    command line."""
    return [claude, "-p", "--model", model, "--output-format", "json",
            "--json-schema", _default_judge_schema() if schema is None else schema,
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


class ClaudeHost(Host):
    id = "claude"
    label = "Claude Code"
    short = "Claude"
    exe = "claude"
    reports_cost = True
    tool_events_verified = True
    skill_events_verified = True
    can_judge = True
    install_actions = True
    efforts = ()
    cost_note = None
    default_judge_model = "haiku"
    sandbox_read_supported = True
    version_key = None
    missing_judge_message = "claude not found on PATH: the LLM judge runs through your Claude Code sign-in"

    def env(self, temp):
        env = super().env(temp)
        env["CLAUDE_CODE_TMPDIR"] = temp  # moves the sandbox's own temp files; not listed in `claude --help`
        return env

    def check(self, options):
        super().check(options)
        if not shutil.which(self.exe):
            raise Refused("claude not found on PATH; install Claude Code and sign in")

    def sandbox_problem(self):
        family = sandbox_mod.current_os_family()
        if family == "windows":
            return "Claude Code's sandbox does not run on native Windows"
        if family == "linux":
            missing = [t for t in ("bwrap", "socat") if not shutil.which(t)]
            if missing:
                return "Claude Code's sandbox on Linux needs %s on PATH" % " and ".join(missing)
        return None

    def run_agent(self, run: RunContext) -> RunRecord:
        claude = shutil.which(self.exe) or self.exe
        return run_claude_agent(
            claude, run.case, run.arm, run.workspace, run.plugin_copy, run.plugin, run.out_dir, run.base,
            run.model, run.budget, run.timeout, run.sandbox, run.temp_dir, run.skills,
        )

    def judge(self, prompt, schema, model, budget, timeout=JUDGE_TIMEOUT):
        claude = shutil.which(self.exe) or self.exe
        tmp = tempfile.mkdtemp(prefix="run-eval-judge-")
        allowance = float(budget.flag())
        try:
            try:
                code, raw, err, status = process.run_captured(
                    judge_command(claude, model or self.default_judge_model, budget, schema), tmp, timeout, prompt
                )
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
            return None, "the judge timed out after %ds" % timeout, ""
        if code != 0:
            return None, "the judge exited %d: %s" % (code, process.tail((err or "") + raw)), raw[:RAW_CAP]
        verdict, problem = parse_judge(raw)
        if problem:
            return None, "%s (reply: %s)" % (problem, raw[:RAW_CAP]), raw[:RAW_CAP]
        return verdict, None, raw[:RAW_CAP]
