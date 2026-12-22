#!/usr/bin/env python3
"""A stand-in for `claude`, `copilot` and `agy` in tests/test_run_eval.py. It calls no model and no network.

The test's bin folder holds tiny scripts named `claude`, `copilot` and `agy` that run this file. What it does comes
from the JSON file named by $FAKE_SCENARIO:

    {"log": "<file each call is appended to>",
     "agent": {"with": STEP, "without": STEP},          # a Claude agent run, by whether --plugin-dir was given
     "agent_by_prompt": {"<text in the prompt>": {"with": STEP, "without": STEP}},
     "judge": {"mode": "valid", "verdict": "correct", "cost": 0.01},
     "copilot": STEP,
     "agy": STEP or {"with": STEP, "without": STEP},
     "agy_judge": {"mode": "valid", "verdict": "correct", "file": "agy/judge.json"}}
    STEP = {"transcript": "<file in this folder>", "files": {"<path>": "<text>"}, "sleep": 0, "exit": 0,
            "plugin_files": {"<path>": "<text>"}}   # plugin_files go into the --plugin-dir folder

The canned Claude transcripts follow the stream-json shape of plan 33, Decision 4. The canned Copilot ones use the
field names of real Copilot CLI 1.0.112 runs (plan 47), with local paths replaced by placeholders. The canned
Antigravity (`agy`) transcripts under `agy/` come from real `agy 1.6.1` probe runs (plan 54, Part A).
"""

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def log(scenario, entry):
    if scenario.get("log"):
        with open(scenario["log"], "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")


TEMP_VARS = ("TMPDIR", "TMP", "TEMP", "CLAUDE_CODE_TMPDIR")


def temp_env():
    """The temp variables the runner gave this process."""
    return {name: os.environ.get(name) for name in TEMP_VARS}


def read_text(folder, rel):
    """The text of `rel` under `folder` as the agent finds it when it starts, or None when there is no such file."""
    path = os.path.join(folder, *rel.split("/"))
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def plugin_listing(argv):
    """What the --plugin-dir folder holds when the agent starts (None without the flag)."""
    if "--plugin-dir" not in argv:
        return None
    folder = argv[argv.index("--plugin-dir") + 1]
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else "missing"


def play(step, argv=()):
    for rel, text in (step.get("plugin_files") or {}).items():  # written into the --plugin-dir copy
        path = os.path.join(argv[list(argv).index("--plugin-dir") + 1], *rel.split("/"))
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
    for rel, text in (step.get("files") or {}).items():
        path = os.path.join(os.getcwd(), *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
    if step.get("transcript"):
        with open(os.path.join(HERE, step["transcript"]), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        for i, line in enumerate(lines):
            print(line, flush=True)
            if step.get("sleep") and i == 0:
                time.sleep(step["sleep"])
    elif step.get("sleep"):
        time.sleep(step["sleep"])
    sys.exit(step.get("exit", 0))


def claude(argv, scenario):
    if "--json-schema" in argv:
        judge = scenario.get("judge") or {}
        log(scenario, {"kind": "judge", "argv": argv, "cwd": os.getcwd(), "listing": sorted(os.listdir(".")),
                       "prompt": sys.stdin.read(), "pid": os.getpid()})
        mode = judge.get("mode", "valid")
        if mode == "sleep":
            time.sleep(30)
        if mode == "exit1":
            print("judge failed", file=sys.stderr)
            sys.exit(1)
        verdict = {"verdict": judge.get("verdict", "correct"), "explanation": "Because of the evidence."}
        if mode == "missing-explanation":
            verdict.pop("explanation")
        if mode == "bad-enum":
            verdict["verdict"] = "maybe"
        if mode == "invalid-json":
            print("this is not JSON " + "x" * 3000)
            sys.exit(0)
        doc = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": judge.get("cost", 0.01)}
        if mode == "result-string":
            doc["result"] = json.dumps(verdict)
        else:
            doc["result"] = ""
            doc["structured_output"] = verdict
        print(json.dumps(doc))
        sys.exit(0)
    arm = "with" if "--plugin-dir" in argv else "without"
    prompt = argv[argv.index("-p") + 1] if "-p" in argv else ""
    log(scenario, {"kind": "agent", "arm": arm, "argv": argv, "cwd": os.getcwd(), "listing": sorted(os.listdir(".")),
                   "plugin_listing": plugin_listing(argv), "pid": os.getpid(), "temp_env": temp_env(),
                   "temp_exists": os.path.isdir(os.environ.get("TMPDIR", "")),
                   "scratch_listing": sorted(os.listdir(os.path.dirname(os.getcwd())))})
    steps = scenario.get("agent") or {}
    for text, by_arm in (scenario.get("agent_by_prompt") or {}).items():
        if text in prompt:
            steps = by_arm
            break
    play(steps.get(arm) or {}, argv)


def copilot(argv, scenario):
    if "-s" in argv:
        log(scenario, {"kind": "preflight", "argv": argv})
        print("ok")
        sys.exit(0)
    work = argv[argv.index("-C") + 1] if "-C" in argv else os.getcwd()
    log(scenario, {"kind": "copilot", "argv": argv, "env": os.environ.get("COPILOT_PLUGIN_DIR_ONLY"),
                   "cwd": os.getcwd(), "plugin_listing": plugin_listing(argv), "pid": os.getpid(),
                   "temp_env": temp_env(), "repo_settings": read_text(work, ".github/copilot/settings.json"),
                   "git_exclude": read_text(work, ".git/info/exclude")})
    step = scenario.get("copilot") or {}
    if "--share" in argv:
        with open(argv[argv.index("--share") + 1], "w", encoding="utf-8") as fh:
            fh.write(step.get("share", "# Copilot\n\nDone.\n"))
    os.chdir(work)
    play(step, argv)


def agy(argv, scenario):
    if "--json-schema" in argv:
        judge = scenario.get("agy_judge") or scenario.get("judge") or {}
        schema_arg = argv[argv.index("--json-schema") + 1]
        schema_text = read_text(os.path.dirname(schema_arg), os.path.basename(schema_arg)) if os.path.isfile(schema_arg) else schema_arg
        log(scenario, {"kind": "agy_judge", "argv": argv, "cwd": os.getcwd(), "listing": sorted(os.listdir(".")),
                       "judge_input": read_text(os.getcwd(), "judge-input.md"), "schema": schema_text, "pid": os.getpid()})
        if judge.get("file"):
            with open(os.path.join(HERE, judge["file"]), encoding="utf-8") as fh:
                print(fh.read().rstrip("\n"))
            sys.exit(judge.get("exit", 0))
        mode = judge.get("mode", "valid")
        if mode == "sleep":
            time.sleep(30)
        if mode == "exit1":
            print("agy judge failed", file=sys.stderr)
            sys.exit(1)
        if mode == "invalid-json":
            print("this is not JSON " + "x" * 3000)
            sys.exit(0)
        verdict = {"verdict": judge.get("verdict", "correct"), "explanation": "Because of the evidence."}
        if mode == "missing-explanation":
            verdict.pop("explanation")
        if mode == "bad-enum":
            verdict["verdict"] = "maybe"
        doc = {"conversation_id": "fake-agy-judge", "status": "SUCCESS", "response": json.dumps(verdict) + "\n",
               "duration_seconds": 1.0, "num_turns": 1}
        if mode != "response-string":
            doc["structured_output"] = verdict
        print(json.dumps(doc))
        sys.exit(0)
    plugins_root = os.path.join(os.getcwd(), ".agents", "plugins")
    arm = "with" if os.path.isdir(plugins_root) else "without"
    agy_plugins = {}
    if os.path.isdir(plugins_root):
        for name in sorted(os.listdir(plugins_root)):
            pdir = os.path.join(plugins_root, name)
            if os.path.isdir(pdir):
                agy_plugins[name] = {
                    "listing": sorted(os.listdir(pdir)),
                    "manifest": read_text(pdir, ".antigravity-plugin/plugin.json"),
                }
    log(scenario, {"kind": "agy", "arm": arm, "argv": argv, "cwd": os.getcwd(), "listing": sorted(os.listdir(".")),
                   "agy_plugins": agy_plugins, "git_exclude": read_text(os.getcwd(), ".git/info/exclude"),
                   "pid": os.getpid(), "temp_env": temp_env()})
    steps = scenario.get("agy") or {}
    if isinstance(steps, dict) and ("with" in steps or "without" in steps):
        step = steps.get(arm) or {}
    else:
        step = steps
    play(step, argv)


if __name__ == "__main__":
    name = os.path.basename(sys.argv[1])
    with open(os.environ["FAKE_SCENARIO"], encoding="utf-8") as fh:
        scenario = json.load(fh)
    {"claude": claude, "copilot": copilot, "agy": agy}[name](sys.argv[2:], scenario)
