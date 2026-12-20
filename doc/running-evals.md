# Running the evals

This repository carries eval cases for its skills under `plugins/<plugin>/evals/`. An eval answers one
question: **does the skill make the agent do better than it does without the skill?** This page shows how to
run them on both hosts, read the result, and avoid the mistakes that made earlier runs meaningless.

Start in [Skill Manager](#the-skill-manager) to browse cases, run them and review their results. From the
repository root, run `python3 tools/skill_manager.py` (`python` on Windows). For terminal runs, use the one runner,
`python3 tools/run_eval.py`, on either host.

| Host | Runner | Who grades | Use it for |
| ---- | ------ | ---------- | ---------- |
| Claude Code | `python3 tools/run_eval.py --host claude` | the script, an LLM judge (default Claude Haiku), and you on the Review screen | repeatable scores, before-and-after a change |
| GitHub Copilot CLI | `python3 tools/run_eval.py --host copilot` | the same, except that only `Skill` calls are graded by script; other tool calls are left to you | what users of this marketplace actually get |
| Antigravity CLI | `python3 tools/run_eval.py --host agy` | the same, except every `tool_used` grader (including `Skill`) is left to you; can also run as `--judge-host agy` | Gemini / Antigravity runs and zero-Claude eval runs (`--host agy --judge-host agy`) |

Every plugin keeps its evals as JSON, and `run_eval.py` runs and grades all nine; see [Running the
evals](#running-the-evals-run_evalpy). `claude plugin eval` and the old Copilot script no longer read this
repository's cases. Results they wrote earlier still show on the board and in the catalog (see [Archived results from
the old runners](#archived-results-from-the-old-runners)).

The two hosts read a skill's `description` differently, so a skill can fire on one and stay silent on the other.
Their scores are kept apart everywhere, never averaged. A score also depends on the model that produced it, so
pin the model whenever you compare runs; see [Choosing the model](#choosing-the-model).

## Before you start

- Run from the repository root, on `main` or the branch you are testing.
- Commands use `python3`; on Windows type `python`.
- **Never open `fixtures/EXPECTED.md`, a plugin's `graders.json` or `expected.json` in the session being
  evaluated.** They are the answer key. The cases build their workspace in a new directory from the case's
  `situation`, so the agent under test cannot see them.
- Run **both arms**, with the plugin and without. A high score with the plugin proves nothing until you know
  what the same agent scores without it; the difference is the skill's value.
- Read the notes column before the score. A run that could not start can still "pass" a case whose grader asks
  for silence.
- Claude Code needs to be signed in (`claude` on your PATH); the runner uses your sign-in, not an API key. Copilot
  CLI needs `copilot login` and Python 3.12 or later.

### Choosing the model

Pass `--model <name>` (and, if you want, `--reasoning-effort <level>`, which only Copilot uses). The runner gives
**both arms the same flags** and writes them into the result, where the eval board shows the model next to the host.
`--judge-model` sets the model that judges `llm` graders (default `haiku`). Pin the model and the judge model whenever
you compare runs over time, or the score moves with the model and not with your change.

```bash
python3 tools/run_eval.py plugins/verification --host copilot --case verify-change-follows-shared-code \
  --model claude-sonnet-5.5 --reasoning-effort medium
python3 tools/run_eval.py plugins/verification --host claude --case verify-change-follows-shared-code \
  --model claude-sonnet-5-5
```

Names are spelled differently on the two hosts: Claude Code writes `claude-sonnet-5-5` where Copilot writes
`claude-sonnet-5.5`. Claude Code accepts the names and aliases of `/model`.

**Which names can I use?**

- In an interactive `copilot` session, run `/model`. It lists every model your plan and organization allow, and
  you can pick one from there. Use exactly that name with `--model`.
- `copilot help config` lists the model IDs this version of the CLI knows, for example `claude-sonnet-5.5`,
  `claude-haiku-5.5`, `claude-opus-5.5` and the `gpt-…` and `gemini-…` families. Your plan may offer fewer, and
  the list changes between CLI versions, so `/model` is the one to trust.
- `--reasoning-effort` accepts `none`, `minimal`, `low`, `medium`, `high`, `xhigh` or `max`, but the levels a
  model supports depend on the model. Unset means the model's own default, medium for most.
- Without `--model` Copilot uses your saved default (`/config model`, or the `COPILOT_MODEL` environment
  variable). `--model` overrides both.

**How to choose**

| Goal | Do this |
| ---- | ------- |
| Compare **with and without** the plugin | Nothing extra: the runner uses one model for both arms. |
| Compare a run **before and after** a change | Pin the same `--model` and `--reasoning-effort` for both runs. A different model changes the score by itself. |
| Know what **your users** get | Use the model most of them have: usually the default of your plan. Run once with it, and once with a smaller one to see whether the skill only works on a strong model. |
| Compare **Copilot with Claude Code** | Use the same underlying model on both, for example `claude-sonnet-5.5` on Copilot and `claude-sonnet-5-5` on Claude Code. A difference is then the host's doing (how it reads the skill) and not the model's. |
| Spend less on a first pass | Trigger cases (`--tag trigger`) need little reasoning; try them on a smaller model first. Behavior cases are where a weak model fails for its own reasons, so judge those on the model you care about. |

**Avoid `--model auto`.** Copilot then routes each request to a model of its choosing, so two runs of the same
case can use different models and the scores are not comparable.

Cost depends on the model and on your Copilot plan. A premium model uses more of your allowance per run; check
the plan details before running the whole behavior suite.

### Recording a run

`results/` is git-ignored, and its files hold the absolute paths of the machine that ran them. To keep a run in
the repository, archive it:

```bash
python3 tools/archive_eval_results.py plugins/<plugin>/evals/results/<timestamp>   # one run
python3 tools/archive_eval_results.py <folder holding plugins/*/evals/results/*>   # an unpacked bundle
python3 tools/archive_eval_results.py --check                                       # verify what is archived
```

The tool copies `aggregate-result.json` and `report.html` to `plugins/<plugin>/evals/archive/<timestamp>/`,
which is tracked, and commit that folder. It replaces every absolute local path with `<local>` and sets
`tracePath` to null. Transcripts are never archived.

- **Only the tool writes `archive/`.** Do not copy a raw run there: `--check`, which the tests run, fails on a
  local path, on a secret pattern, and on a file over 5 MB.
- **A refusal writes nothing** and names the file and the rule, never the text that matched: a secret pattern
  (`sk-ant-`, `ghp_`, `gho_`, `github_pat_`, `AKIA…`, a private key block, `Authorization: Bearer <token>`, or
  your `git config user.email`), a file over 5 MB, or a plugin with no `plugins/<name>/` folder.
- **The plugin comes from the `results/` path**, so a run of a case that later moved keeps the plugin it ran
  under. The same timestamp with the same content is skipped; with different content it is refused unless you
  pass `--replace`.
- The eval board and the skill manager read `archive/` and `results/` together, and count a run in both once.
  An archived run shows "transcript not archived".


## Hosts

Each eval host is one small adapter module under `tools/eval_hosts/`, registered in `HOSTS` in
`tools/eval_hosts/__init__.py`. The runner (`tools/run_eval.py`), the eval board (`tools/build_eval_board.py`) and the
Skill Manager (`tools/skill_manager.py`) all read that one list.

| Host (`--host`) | CLI | Cost reported | Tool events verified | Skill calls verified | Can judge (`--judge-host`) | Reasoning effort (`--reasoning-effort`) | Prompts & code sent to |
| --------------- | --- | ------------- | -------------------- | -------------------- | -------------------------- | --------------------------------------- | ---------------------- |
| Claude Code (`claude`) | `claude` | yes (USD, counts against `--max-cost-usd`) | yes | yes | yes (default, model `haiku`) | none | Anthropic |
| Copilot CLI (`copilot`) | `copilot` | no (billed to Copilot plan) | no | recognized transcript (`skill` tool / `skill.invoked`) | no | `none`, `minimal`, `low`, `medium`, `high`, `xhigh`, `max` | GitHub / Copilot model provider |
| Antigravity CLI (`agy`) | `agy` | no (billed to Antigravity plan) | no | no (no distinct skill event; `read_file` on `SKILL.md` only) | yes (default model: agy's own default) | `none`, `low`, `medium`, `high`, `xhigh`, `max` | Google (or the model selected in `agy`) |

Notes per host:

- **Antigravity CLI (`agy`)** was probed against `agy 1.6.1` (see [`doc/runbooks/agy-eval-probe.md`](runbooks/agy-eval-probe.md)):
  - On the `with` arm, the runner copies the plugin into `<workspace>/.agents/plugins/<plugin>/` and writes
    `.antigravity-plugin/plugin.json` (`name`, `version`, `description`) from `.claude-plugin/plugin.json`, because
    `agy 1.6.1` ignores `.claude-plugin/plugin.json`. `.agents/plugins/` is excluded from workspace snapshots, diffs
    and `file_exists` graders; a fixture that already holds `.agents/plugins/` is refused before any call.
  - A same-named plugin under `~/.gemini/config/plugins/<plugin>` would load on both arms, so the runner refuses the
    invocation and names that folder before starting any call. Because `agy`'s `init` event does not list loaded
    plugins or skills, isolation is recorded as `unverified`.
  - Exit 0 with no `result` event and no reply (agy issue 76 when stdin is open or output is lost) is recorded as a
    fatal run error (`agy printed no result (see agy issue 76)`), never scored as a pass or zero.
  - `agy --sandbox` did not confine home-folder reads or outbound network on Windows in the Part A probe, so Bash cases
    on `agy` are refused without `--no-sandbox`. File-tool confinement via `--settings` (`allowNonWorkspaceAccess: false`)
    was not probed and remains unverified.
  - The Skill Manager offers `agy` for running evals and as a judge host, but hides plugin install actions for it
    (`install: false`).

### How to add a host

Adding a provider to the eval runner takes four steps:

1. **One adapter file** under `tools/eval_hosts/<id>.py` subclassing `Host` from `tools/eval_hosts/base.py` (fill in
   the class attributes and `check`, `sandbox_problem`, `prepare`, `run_agent`, and `judge` when `can_judge` is true).
2. **One line in the host list** in `tools/eval_hosts/__init__.py` (`HOSTS["<id>"] = <Class>()`). The runner, board,
   Skill Manager and `catalog.json` pick it up automatically.
3. **One canned transcript** (from a real CLI run with local paths scrubbed) under `tests/data/run_eval/<id>/`, plus
   handling for `<id>` in `tests/data/run_eval/fake_host.py`.
4. **One test class** in `tests/test_run_eval.py` covering both arms, failure modes, sandbox refusal, and judge
   behaviour if `can_judge` is true.

## Running the evals: `run_eval.py`

Every plugin keeps its evals as JSON (`evals/<skill>/{cases,graders,expected}.json`) and runs through one runner on
either host, graded the same way on both. `claude plugin eval` and the old Copilot script were removed with the native
case files they read.

```bash
python3 tools/run_eval.py plugins/verification --host claude --tag trigger --max-cost-usd 3
python3 tools/run_eval.py plugins/verification --host copilot --case 'verify-change-*' --model gpt-5 --arms with
python3 tools/run_eval.py plugins/testing --host agy --judge-host agy --case write-tests-no-tests-yet --arms with
```

| Option | Meaning |
| ------ | ------- |
| `--host claude`, `copilot` or `agy` | required; runs the chosen adapter from `tools/eval_hosts/` (`claude -p`, `copilot -p` or `agy -p`) |
| `--case <glob>` (repeatable), `--tag <tag>` | which cases; `--tag` also matches the case's `kind` |
| `--arms with` or `with,without` | default both: every case runs with the plugin and without it |
| `--runs <n>` | runs per case and arm; overrides each case's `runs` (default 1) |
| `--model`, `--reasoning-effort` | the agent's model and reasoning effort, the same for both arms; allowed effort levels come from the host (`copilot` or `agy`) |
| `--judge-host claude` or `agy` | the host that runs `llm` graders (default `claude`; hosts with `can_judge = False`, such as `copilot`, are refused) |
| `--judge-model` | the model of the LLM judge (default: the judge host's default, `haiku` for `claude`, unset for `agy`) |
| `--max-cost-usd` | one ceiling for the whole run, agent and judge calls together on hosts that report USD, greater than 0 and at most 50 (default 2) |
| `--keep` | keep the scratch workspaces |
| `--no-sandbox` | run cases that allow Bash without the OS sandbox, as you; see [What the agent can reach](#what-the-agent-can-reach) |
| `--sandbox-read DIR` | Claude only, repeatable: also let a sandboxed Bash read this existing folder (stored as its real path; your home folder, a parent of it or a missing folder is refused before any call). For what the runner cannot find, such as a pyenv shim's `~/.pyenv/libexec`. The result records only how many were given (`suite.sandboxReadCount`), not the paths |

It refuses a plugin with no eval JSON ("no eval cases"), and it runs `check_eval_definitions` on the plugin first and
refuses to start on any error. It asks nothing while it runs: every question goes to the Review screen afterwards.

**The workspace** is built in Python from the case's `situation`, in a new temporary folder outside this repository
(so no project `CLAUDE.md`, settings or `.git` of this checkout is seen): an empty folder for `none`; the fixture's
files minus `exclude` for `fixture`; for `git`, the `base` committed on `main`, then the `change` laid over it and
committed on `branch` (or on `main` when `branch` is null), as the fixture identity with signing off. It needs no bash.
`file_exists` counts only files created during the run.

**Starting the host.** Both arms get the same flags, except `--plugin-dir` and the plugin copy, which only the with arm has.

- Claude Code: `claude -p <prompt> --output-format stream-json --verbose --no-session-persistence --setting-sources
  project,local --strict-mcp-config --settings <confinement json> --tools <allowed_tools> --allowed-tools <allowed_tools> --permission-mode dontAsk`,
  plus `--max-turns <max_turns>`, `--plugin-dir <plugin copy>` for the with arm, `--model`, and `--max-budget-usd` set to what is left
  of the ceiling. The agent process gets its own temp folder (`TMPDIR`, `TMP`, `TEMP` and `CLAUDE_CODE_TMPDIR`).
  `--setting-sources project,local` leaves out user settings, which is where installed plugins are enabled.
- Copilot CLI: `copilot -p <prompt> -C <workspace> --allow-all-tools --no-ask-user --output-format json --share <file>`
  with `COPILOT_PLUGIN_DIR_ONLY=true` and its own temp folder (`TMPDIR`, `TMP`, `TEMP`), `--disallow-temp-dir`, `--add-dir <run temp folder>`, `--sandbox`
  (a case that allows Bash) or `--deny-tool shell` (a case that does not), `--plugin-dir <plugin
  copy>` and `--add-dir <plugin copy>` for the with arm, and the pinned model flags, after a one-prompt
  check with the same flags, so a model your plan does not offer, a reasoning effort the model lacks, or a missing
  sign-in fails once, with Copilot's own message, and not once per case.
- Antigravity CLI: `agy -p <prompt> --output-format stream-json --print-timeout <timeout>s` (with `--model` and
  `--effort` when given), stdin closed (`DEVNULL`), running in `<workspace>`. On the with arm only, the throwaway
  plugin copy is placed at `<workspace>/.agents/plugins/<plugin>/` with `.antigravity-plugin/plugin.json` written
  from `.claude-plugin/plugin.json`. The without arm gets no `.agents/plugins/` folder.

**Limits.** `timeout_seconds` (default 600) stops the process and the run is an error, which is not graded, because a
dead agent's silence would pass every "must not fire" grader. Claude gets `--max-turns <max_turns>`; it ends such a run with
a `result` of subtype `error_max_turns`, which is not a failure: the run is graded as it stands with
`"stopped": "max_turns"` and its reported cost is added. The runner's own count of assistant messages is only a safety
net, killing the process when the agent starts message `max_turns + 2`. Copilot runs have no turn count yet. A situation
path (`fixture` `path`, `git` `base` and `change`) must resolve inside this repository: the validator and the runner
refuse a `..`, an absolute path or a link that leaves it, so no host file is copied into an agent's workspace.

**Isolation.** Claude's first `system`/`init` event lists what loaded. The runner records the plugins and skills there and
records an error when the without arm loaded any skill of the plugin under test, or when the with arm loaded none. If the
event lists neither, the run records `"isolation": "unverified"`, which is not an error. Both arms still read your own
`~/.claude/CLAUDE.md`, so the delta stays fair.

**Grading.**

| Grader | Who decides |
| ------ | ----------- |
| `tool_used` | script, from the stream-json tool calls: the call's name equals `tool` and `input_match` matches `json.dumps(input)`, counted against `min` (default 1) and `max`. On Copilot a `tool: Skill` grader is graded the same way from the `skill` tool events (Copilot's `skill` call counts as a `Skill` call; a `skill.invoked` event, which the Copilot SDK documents and CLI 1.0.112 does not write, counts too, once per skill), but only when the transcript is recognized (a `session.start` from `copilot-agent` and an `assistant.message`); otherwise, and for every other tool, it is queued for a person: those tool events are not verified |
| `regex` over a file, `file_exists` | script, in the workspace (a missing file passes only `not_contains`) |
| `llm` | an LLM judge selected by `--judge-host` (default `claude`, started as `claude -p … --safe-mode --tools ""` with the prompt on stdin; or `agy`, started in an empty temp folder reading `judge-input.md` with `--output-format json --json-schema <schema>` and stdin closed) |
| `human` | a person, on the Review screen, when `needs_human` picks it |

Every code verdict is checked against the code verdict schema, and a grader that raises an error is recorded with the error,
never as `incorrect`. The judge's prompt is a fixed template: the rubric, the case's `expected` sentence, and the
evidence (the prompt, the final reply, the tool calls cut to 300 characters each, a unified diff of the files the run changed
cut to 40,000 characters, and the `focus` file when the grader has one). It must answer `unknown` when the evidence cannot
settle the rubric. The rubric reaches the judge as three parts: `## Context` (when the rubric has one), `## Correct
when ALL of these hold` with one bullet per `pass_all` condition, and `## Incorrect when ANY of these holds (or when
any condition above fails)` with one bullet per `fail_any` condition, or "(nothing beyond the conditions above)" when
that list is empty. The verdict is still one `{explanation, verdict}` for the whole grader, not one per condition.
The prompt is sent on the judge's stdin, not as an argument, because a diff of 40,000 characters
would not fit on a Windows command line. A non-zero exit, a 180-second timeout, text that is not JSON or a reply that fails the schema is a
grading error with the raw reply cut to 2,000 characters. Both arms are judged. After the LLM verdicts, `needs_human` queues
the graders a person must decide, as `pending`; a `human` grader it does not pick is `not_needed` and is not scored.

**Cost ceiling.** `--max-cost-usd` covers the agent runs and the judge calls together, from each Claude call's
`total_cost_usd`, and is passed down as `--max-budget-usd`. A call that ends without a reported cost (a timeout, a
kill, a safety-net stop) counts as having spent the whole allowance it was given. No new call starts once the total reaches it; the result is then
saved as partial with `partialReason: "cost_ceiling"`. Copilot agent runs report no cost and are billed to your Copilot plan,
so only their judge calls count, and the result's `costNote` says so.

**Stopping.** The Skill Manager's Stop creates the file named by `--stop-file`. The runner watches it while a host runs
and between runs, kills the host's whole process tree (`taskkill /T /F` on Windows), saves the result as partial
(`interrupted`) and exits; a plain terminate, which cannot be caught on Windows, follows only after 10 seconds.
SIGTERM and Ctrl+C do the same on other systems.

**The result** is `plugins/<plugin>/evals/results/<host>-<time>/aggregate-result.json`, in the schema the board already
reads plus `"runner": "run_eval"`, the `judgeHost` (missing means `claude`), `judgeModel`, `costUsd`, and per run its `transcript`, an `evidence` file, every grader's
`verdict`, `error` and `review`, and `pendingReview`. The evidence file (`<case>-<arm>-<n>.evidence.json`) holds what the
Review screen shows: the prompt, the reply, the tool calls, the diff, and the judge's prompt and reply. The runner prints
`transcript file: <path>` lines, so the page lists the transcripts.

**Scoring.** A run's score is the weighted share of `correct` among its settled graders. Settled means a code verdict, an LLM
verdict that is not queued and not `unknown`, or a person's `correct` or `incorrect`; a person's verdict replaces the judge's
for scoring. A `tool_used: Skill` grader counts like any other, so a trigger case has a score. A case's `score` is the mean of
its with-arm runs and its `delta` is that minus the without arm's mean. A run is untrusted while it has an error, a grader
error, a pending review, or a grader still `unknown`, which includes a person answering `unknown`; the board shows "awaiting
review" for a run with a pending review, and `tools/archive_eval_results.py` refuses to archive one.

**The Review screen** is the third tab of [Skill Manager](#the-skill-manager). It lists one row per pending grader, newest run
first. A row opens the rubric as its context, its pass list and its fail list (or the human grader's question, or the
plain-fact question for a Copilot `tool_used` grader, in the same shape),
the case's `expected` sentence, the judge's verdict and explanation, the prompt, the reply, the tool calls, the diff, and a link
to the transcript. Choose Correct, Incorrect or Unknown, write an explanation and your name (both required; the browser
remembers the name), and save. The server stores the verdict in the run, recomputes the scores and writes the file atomically;
a grader can be answered once, and two Skill Manager processes cannot lose each other's verdict (a lock file in the
results folder, waited for about 5 seconds, taken over after 60). Grade before you open `fixtures/EXPECTED.md`: the screen never shows it. A rubric in the old `correct` and
`incorrect` shape, in a result file from before this change, still shows as two texts.

### What the agent can reach

Every run is confined to its scratch workspace, on both hosts, because the agent runs on
your own machine and what it reads lands in the saved transcript.

- **The plugin is a throwaway copy, on the with arm only.** Before each with-arm run the runner copies
  `plugins/<plugin>/` beside the workspace, without its `evals/` folder, and `--plugin-dir` names the copy. Whatever the
  agent does to plugin files touches the copy, and the answer keys and earlier results stay out of reach. **The without
  arm gets no copy at all**: no folder is made, and its settings and flags name none, so the baseline cannot find or read
  the skill.
- **The file tools** (Read, Glob, Grep, Edit, Write) reach only the workspace, the run's own temp folder (so a skill
  can write and read its report in `$TMPDIR`, as Bash does) and, on the with arm, that copy.
  - Claude Code: `--settings` carries `permissions.blockReadsOutsideWorkingDirectories: true` and, on both arms, the
    run's temp folder (and on the with arm the copy) as additional directories; the copy is read only. Edit and Write outside the workspace are refused by
    `--permission-mode dontAsk`.
  - Copilot CLI: `--disallow-temp-dir` drops the system temp folder, `--add-dir <run temp folder>` gives the agent its
    own temp folder back (both arms), `--add-dir <copy>` adds the copy (with arm), and `--allow-all-paths` is never
    passed.
- **Bash runs in the operating system's sandbox** (a case whose `allowed_tools` include `Bash`). It reads only the
  workspace, the copy (with arm), the run's own temp folder, system locations and, on Claude, the agent's own Python
  and tools: your user site-packages (`site.getusersitepackages()`, because skills such as `workflow-slides-blocks`
  import `python-pptx` from there), and, for the first of `python3`, `python` on `PATH` that can be run (one that fails a trivial
  query, such as the Microsoft Store `python3` stub on Windows, is skipped), its user site-packages, `sys.prefix` and
  `sys.base_prefix`, plus every `PATH` folder that lies below your home folder (`~/.local/bin`, an
  `nvm` `bin`). Whole tool roots such as `~/.local` or `~/.pyenv` stay closed, because they hold other apps' data;
  `--sandbox-read` opens one more folder when you need it. It cannot read the rest of your home folder, the system temp folder (where other runs' workspaces and
  other apps' files live), or the drives mounted under `/mnt` and `/media` (Linux, where WSL mounts the Windows drives)
  or `/Volumes` (macOS). It writes only to the workspace and its temp folder, and has no network. For Claude Code the
  `sandbox` block of `--settings` sets `enabled`, `failIfUnavailable`, `allowUnsandboxedCommands: false`,
  `filesystem.denyRead` (`~/`, the real path of `tempfile.gettempdir()`, and the mount folders above that exist on this
  machine; a missing path is left out because it is not known whether the sandbox tolerates one) with an `allowRead`
  list (workspace, copy on the with arm, the run's temp folder, and the Python and `PATH` folders above), and
  `network.allowedDomains: []`.
  Each run gets its own temp folder, `<scratch>/<run>-tmp` beside the workspace, and the agent's `TMPDIR`, `TMP`,
  `TEMP` and (Claude Code) `CLAUDE_CODE_TMPDIR` name it, so the sandbox's own temp files and the agent's scratch work
  land in a place that is re-opened. `CLAUDE_CODE_TMPDIR` is not listed in `claude --help`; it is unverified here that
  Claude honors it, and that the sandbox starts with the system temp folder denied. For Copilot the flag is `--sandbox`,
  and what Copilot's sandbox can read outside the workspace is unverified: it has no settings object, and the runner
  invents no flag for it.
- **A case says what its Bash needs, and the runner checks it first.** A case may carry `requires`:
  `{"commands": ["pytest"], "python_modules": ["pptx", "PIL"]}`. Before any call, for every selected case that allows
  Bash, each command is looked up on `PATH` and each module with the agent's Python. With the sandbox on (Claude), one
  that lies under a denied folder and outside every re-opened one counts as missing too ("outside what the sandbox
  can read"). Anything missing refuses the whole invocation, naming each case and what it lacks, with
  `python3 -m pip install <packages>` for modules and `--sandbox-read <folder>` for unreadable ones. The check runs
  with `--no-sandbox` too (without the readability part), so a score never depends on whether the agent managed to
  install something. The runner never installs packages and never opens the network for it.
- **The plugin copy is read-only for Bash on Claude.** The copy is an additional directory, which Claude's sandbox
  also counts as writable, so the with arm's `sandbox.filesystem` carries `denyWrite: [<copy>]`. The without arm has
  no copy and no entry.
- **A plugin with a symlink that leaves its folder is refused before any call.** The copy follows links, so a link to
  `~/.ssh/id_rsa` would put that file into the agent-readable copy. The runner resolves every link under the plugin
  (except `evals/`, which is never copied) and refuses the run, naming each link, when its real target is missing,
  outside the plugin folder or inside its `evals/`. Links that stay inside the plugin are fine. Plugins install
  standalone, so such a link is also a packaging bug.
- **Network is off by default on both hosts.** Claude: `network.allowedDomains: []`. Copilot has no flag for it, so
  for every Copilot run with `--sandbox` the runner writes `<workspace>/.github/copilot/settings.json`
  (`{"sandbox": {"enabled": true, "userPolicy": {"network": {"allowOutbound": false, "allowLocalNetwork": false}}}}`)
  before the workspace snapshot, so the grading diff never counts it, and adds `.github/copilot/` to
  `.git/info/exclude` in a git workspace. A fixture that already has that file is refused, never overwritten. Nothing
  is written for Claude, for `--no-sandbox` or for a case without Bash. **Unverified:** that Copilot honours repository
  settings for the sandbox policy. If it ignores the file on a host with `slirp4netns`, sandboxed commands would have
  network; on a host without it they fail closed. Check it on a real Copilot run before relying on it.
- **No `slirp4netns` check.** `copilot help sandbox` says `slirp4netns` is needed only when the sandbox policy allows
  network, and the runner's policy denies it, so a Linux host with `bwrap` but without `slirp4netns` is not refused.
- **A Copilot case without Bash runs with `--deny-tool shell`.** Under `--allow-all-tools` it could otherwise still run
  shell commands, unsandboxed. The form comes from `copilot --help` (`--deny-tool [<tools>...]`, "Deny rules win over
  every allow") and is checked against `--help` only, not a real run.
- **Platform requirements.** Claude Code's sandbox needs macOS, Linux with `bwrap` and `socat` on `PATH`
  (`sudo apt install bubblewrap socat`), or WSL2; native Windows has none. The failed runs in
  `archive/2026-11-20T03-09-*` came from a Linux host without both tools, on an older runner. Copilot's needs `bwrap` on Linux; on macOS and Windows the runner leaves the check to Copilot.
  Where the sandbox cannot start, the runner refuses the whole invocation before any call, naming each selected case
  that allows Bash. A case without Bash needs no OS sandbox and runs on every host.
- **`--no-sandbox`** runs the Bash cases anyway, unsandboxed, as you: the agent can read your whole home folder
  (`~/.ssh`, cloud credentials, other projects), and what it reads is saved in the transcript. The file-tool
  confinement stays. Use it only on a machine and a case you trust. The Skill Manager never
  passes it. A refused run there shows the runner's message.
- **Each run records `sandbox`** in `aggregate-result.json` and its evidence file: `on` (Bash allowed, sandbox
  requested), `off` (Bash allowed, `--no-sandbox`) or `not_needed` (no Bash). An `off` run is still scored and trusted.
  If Claude exits because it could not start the sandbox (`failIfUnavailable`), the run is an error, never a pass.
- **A case that needs the network or a path outside its workspace fails under the sandbox.** Redesign the case; do not
  open the sandbox up.
- **The judge is not changed.** It runs with `--safe-mode --tools ""` in an empty folder.

The Claude settings and the Copilot flags are documented for those tools but have not been run end to end here: the
Copilot flags (`--deny-tool shell` included) are checked against `copilot --help` of version 1.0.121 only, and no real
Copilot run has verified them.

### Not yet verified

- The Copilot CLI's `--output-format json` shape. The reader returns the reply and an unchecked list of tool events, which
  the Review screen shows only as hints; no Copilot `tool_used` grader is graded by script until a real transcript is
  checked and a tool-name map is written.
- Whether Claude's `system`/`init` event lists plugins and skills under the keys the isolation check reads, and whether
  `--json-schema` accepts the judge's schema as given. A real run settles both; see the "one real run" check of plan 33.
- The `error_max_turns` result is tested with a fake (the shape was checked by hand with claude 2.1.337, not by this runner), and `max_turns` on Copilot, which has no turn count yet.

### Archived results from the old runners

`aggregate-result.json` files written by `claude plugin eval` (no `host`) or by the removed Copilot script
(`"host": "copilot"`) still load on the board, in the skill manager and in `catalog.json`, with today's trust rules:
only the with arm counts for them, where a `run_eval.py` result (`"runner": "run_eval"`) counts both arms. They stay in
`plugins/*/evals/archive/`; nothing rewrites them.


## The skill manager

```bash
python3 tools/skill_manager.py        # opens the manager in your browser
```

One local page with three tabs, for people who develop the skills:

- The plugin sidebar opens **Evals** for one plugin at a time. Its overview shows the plugin version, its
  install status per host and its eval counts. Choose **All plugins** to see the whole marketplace.
- The **Theme** menu offers **Stone**, **Charcoal** and **Black**, matching the public catalog page.
  The browser remembers your selection for the current origin.
- **Evals**: one row per skill with its goal, its plugin's version, whether that plugin is installed in each host
  (and whether the installed copy is older than this checkout), how many eval cases test it in each direction
  (must fire · must stay quiet · behavior; a dashed red zero is an untested direction), the latest result per host
  as "passing out of trusted", and a status: *no evals*, *not run*, *no trusted run*, *partly run*, *needs work*,
  *passing*, plus *changed since last run* when the skill was committed after its newest result. Search by skill,
  goal, plugin or case, and filter to *Not run* or *No evals*. Click a skill to open, in place, a **Run all N
  cases** bar and its cases grouped by direction. Click a case to show it in the panel on the right: its prompt,
  its graders tagged `tool`, `llm` or `regex`, its runs, and a **Run this case** form (host, arms, model,
  reasoning effort for Copilot, cost ceiling).
- **Skills**: one button per platform, with a status dot and "x of 7 installed" or "not found on PATH". The
  chosen platform shows where its marketplace is registered from (or that it is not, with the Register
  buttons), and a table of plugins: the version here, the version in that host (green when current, amber
  *older*, grey *disabled*, dashed *not installed*), and the actions in fixed slots, Install or Update first and
  Uninstall second, with **Install all** and **Update all** above them. A host that is not on PATH shows how to
  fix that instead. Every action shows its exact command and runs only after you confirm.
- **Review**: the graders a person has to decide after a `tools/run_eval.py` run, with their evidence and a form for
  your verdict, explanation and name; see [Running the evals](#running-the-evals-run_evalpy). The tab shows how
  many wait.

Starting a run opens the **Run** view: the case it is on ("case 2 of 13"), the host and model, the cost ceiling
for the run, **Stop**, and a progress bar. On the left, the run's transcripts; on the right, the live output,
coloured by kind (commands, sections, graders, passes, failures, scores). A run asks nothing: what a person must decide
goes to the Review tab. **← Back** returns to the list while the run
goes on; a chip in the header leads back to it. Installs stay on the Skills tab with a *Running…* notice and a
link to their output. A run starts the same runner you would start from a terminal: `tools/run_eval.py`, one process
for all the chosen cases, on either host, with no questions during the run. A Markdown transcript opens as a readable page: roles,
each tool call with its arguments and output folded, and timings; add `&raw=1` to the link for the file itself.
The page escapes everything the agent wrote and may run no script. When a job ends the scores reload.
An open page also picks up a new or rewritten `aggregate-result.json` within about 5 seconds, whatever wrote it (a
terminal run, copied folders, or an earlier case of a run in progress). It keeps the open skill, case, search and
run forms, and waits while you type. It checks only while the tab is visible, and the static board does not poll.

The hosts come from one list, `HOSTS` in `tools/build_eval_board.py`: the server builds its commands from it and
the page draws its badges, run forms and platform buttons from it.

- It listens on `127.0.0.1` only, accepts only `Host: 127.0.0.1` or `localhost`, and needs the random token in the
  URL it prints, so no other web page can drive it.
- It runs only the cases under `plugins/*/evals` and plugin commands it builds itself for plugins in the
  marketplace, with validated options, one job at a time, and serves only transcripts under
  `plugins/*/evals/results/` (not `archive/`, which holds no transcripts). It never runs a command the page sends.
- **Stop** creates the runner's stop file; the runner kills the host, saves a partial result and exits.
- An eval run costs what it costs from the terminal, and lets the agent run commands in a scratch workspace as
  you. Installing changes your Copilot or Claude Code configuration.
- It never passes `--trust-plugin`.


## Cases, graders and expected results

Every plugin keeps each skill's eval in one folder of three JSON files, `plugins/<plugin>/evals/<skill>/`.
[`tools/run_eval.py`](#running-the-evals-run_evalpy) runs and grades them, and a validator checks them. Edit a plugin's
evals in the JSON only: no plugin has a `prompt.md`, `case.yaml`, `scaffold.sh` or `graders/*.md` any more.

| File | Holds | Schema |
| ---- | ----- | ------ |
| `cases.json` | per case: `kind` (`trigger` or `behavior`), `description`, `tags`, `max_turns`, optional `timeout_seconds`, `allowed_tools`, optional `requires` (`commands` and `python_modules` the case's Bash needs, checked before any call), the exact `prompt`, and the `situation` it starts in: `none`, a `fixture` folder (minus `exclude`), or a `git` repository built from a `base` and a `change` | `tools/eval_schemas/cases.schema.json` |
| `graders.json` | per case: `code` graders (`tool_used`, `regex`, `file_exists`), `llm` graders (a `rubric`) and `human` graders (a `question` and a `rubric`) | `graders.schema.json` |
| `expected.json` | per case: `risk` (`standard` or `top`), `related_skill_ids` and `expected`, one to three sentences on what a correct run does | `expected.schema.json` |

The case's name is its key in all three files. A grader `id` is kebab-case and unique within its case.
The grading and the answer stay apart: `graders.json` says how to grade, `expected.json` says what is right.

**Ownership.** Every case has exactly one owner, a skill folder or `evals/_plugin/`, and all three of the owner's
files list it. A trigger case belongs to the skill its `fires-` grader names; a behavior case belongs to the skill it
uses; a `none-*` case, where no skill must fire, belongs to `_plugin`. A case that also checks other skills lists them
in `related_skill_ids`, never the owner. A skill named `trigger`, `behavior`, `results`, `archive` or `_plugin` is
rejected, because tools already use those folder names.

**Rubrics.** An `llm` or `human` grader's `rubric` is a list of conditions, not a paragraph:

```json
"rubric": {
  "context": "optional: what the judge is looking at, in one paragraph",
  "pass_all": ["a condition that must hold", "another"],
  "fail_any": ["something that makes the run incorrect"]
}
```

The run is correct when every `pass_all` condition holds, and incorrect when any `fail_any` condition holds or any
`pass_all` condition fails. `context` is optional and must not be empty; `pass_all` has at least one item; `fail_any` may
be empty. No other key is allowed, and no item may start with `PASS if`, `FAIL if` or `- `: write the condition itself, as
a sentence. The verdict stays one per grader (see below); the list tells the judge, and the person on the Review screen,
exactly which conditions to check. Never split a sentence on "or" to make two conditions.

**Verdicts.** Each grader kind has a verdict schema in `tools/eval_schemas/`:

| Kind | Shape |
| ---- | ----- |
| `code-verdict` | `{verdict: "correct" or "incorrect", evidence}`. Code is never unsure. |
| `llm-verdict` | `{explanation, verdict: "correct", "incorrect" or "unknown"}`. `unknown` means the evidence cannot settle the rubric. |
| `human-verdict` | the LLM shape plus a required `reviewer` |

A malformed LLM reply is a grading error, not a verdict, and a grader that crashes or times out is recorded as an
error, never as `incorrect`.

**The human rule.** `needs_human` in `tools/check_eval_definitions.py` returns the graders a person must judge: for a
`top` risk case, every `llm` and `human` grader; otherwise each `llm` grader whose verdict is `unknown`, plus every
`human` grader when any LLM verdict is `unknown`.

**No native files.** The validator fails on any native case folder (`evals/trigger/*/` or `evals/behavior/*/`) in any
plugin, because no tool reads that format any more. Every tool that lists cases reads the JSON through
`load_plugin_evals` in `tools/check_eval_definitions.py`. A fixture change needs no regeneration step: the runner copies
the fixture folder itself. Run the validator with:

```bash
python3 tools/check_eval_definitions.py
```

Patterns (`pattern`, `input_match`) must compile in Python and also be valid JavaScript RegExp, so the same pattern also works
in a `claude plugin eval` suite for another repository: no `(?i)` or other inline flag groups, `(?P<name>`, `(?#...)`, `(?>`, `\A`, `\Z`,
`\z` or possessive quantifiers. It exits 1 and names the file, the case and the field of every problem. CI runs it, and
`tests/test_check_eval_definitions.py` covers its failures.

## See every skill's results

```bash
python3 tools/build_eval_board.py        # writes eval-board.html, which is git-ignored
```

The board has one card per skill, with the number of cases that must fire it, must keep it quiet, and grade its
behavior, and one badge per host for each case's latest run. A zero marks a direction nobody tests. A score
counts as trusted only when the suite finished, no run of the case errored, and no judge grader was skipped;
otherwise the board shows it as untrusted, with the last trusted score beside it. The page switches between
English and Vietnamese. Add result files from elsewhere with `--results [plugin=]<file>`.

## When something goes wrong

| What you see | Cause and fix |
| ------------ | ------------- |
| `not logged in` in a run, or a Claude error before any case | Sign in to Claude Code (`claude`, then `/login`) in the same shell, and run again. |
| A case scores `1.00` and has an `error:` | The run never started. A grader that asks for silence passes on a dead agent. Fix the error; do not read the score. |
| `copilot exited 1` right away, or the check prompt fails (`checking that copilot runs ...`) | Copilot refused to start. Read the lines printed under it. Usually the model is not on your plan (use a name from `/model`), the model has no such `--reasoning-effort` (leave it out), or you are signed out (`copilot login`). |
| The run is refused with `need something the agent's Bash cannot use` | A case's `requires` is not met. Install what it names (`python3 -m pip install <packages>`; the sandbox has no network, so a run cannot install the test runner or `python-pptx` itself), or, for "outside what the sandbox can read", pass `--sandbox-read <folder>` or `--no-sandbox`. Nothing was run. |
| `--sandbox-read` is refused | The folder must exist and must not be your home folder or a parent of it. Name the folder that holds the tool. |
| The eval board or skill manager shows no results for runs made on another machine, such as a cloud session | `plugins/*/evals/results/` is git-ignored, so results stay on the machine that ran them. Archive them: `python3 tools/archive_eval_results.py <folder holding plugins/*/evals/results/*>` copies the two files, with local paths scrubbed, to `plugins/<plugin>/evals/archive/`, which both the board and an open skill manager read (see [Recording a run](#recording-a-run)). Or copy the `plugins/<plugin>/evals/results/<timestamp>/` folders, at least `aggregate-result.json`, into the same paths in your checkout. The static board needs a rebuild, and can take the files without copying: `python3 tools/build_eval_board.py --results <plugin>=<file>`. Record runs worth keeping in `doc/eval-results.md`. |
| Board shows `untrusted` | The run was partial, errored, or had a skipped grader. Rerun, or grade the skipped graders. |
| Board shows `awaiting review` | A `run_eval.py` run has graders no person has decided. Open the Review tab of the skill manager. The score stays untrusted until every one is decided, and the run cannot be archived before. |

## After you change a skill or a fixture

1. `python3 tools/validate.py` and every `tests/test_*.py` (`for t in tests/test_*.py; do python3 "$t" || break; done`).
2. After editing a fixture, update `fixtures/EXPECTED.md` in the same commit. Nothing else needs regenerating: the runner
   copies the fixture folder itself, leaving out the files a case's `exclude` names.
3. Rerun the suites above on `main`, then on your branch, and compare. Several changes in one run cannot be told
   apart.
