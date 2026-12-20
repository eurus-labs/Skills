# Plan 54 — One small adapter per eval host, then add Antigravity (`agy`) as a host and as a judge

Status: draft
Date: 2026-12-20
Branch: `refactor/evals-host-adapters`
Baseline: `main` at `4b86a13d7a78da200bbd25fc52c1cbe0d276bd35`
Target: `tools/run_eval.py`, new `tools/eval_hosts/`, `tools/build_eval_board.py`, `tools/skill_manager.py`,
`tests/test_run_eval.py`, `tests/data/run_eval/`, `doc/running-evals.md`,
`plugins/skill-authoring/skills/evaluate-skill/SKILL.md`
Coder: sonnet — a behaviour-preserving split of a 1,764-line script plus one new adapter with tests; judgment
needed on module boundaries. The owner may name Antigravity instead (open question 1)

## Goal

`tools/run_eval.py` runs a plugin's eval cases on Claude Code or Copilot CLI. What each host does differently
(its command line, how its transcript is read, whether it reports cost, whether its tool events can be trusted,
its sandbox, its per-workspace settings, its preflight) is spread over about 20 places in one 1,764-line file,
joined by `if args.host == "claude"` / `copilot = record["host"] == "copilot"` branches (`run`, `run_one`,
`grade_run`, `agent_env`, `sandbox_problem`, the summary print). The owner finds this too complex to add more
providers. After this plan, each host is one file in `tools/eval_hosts/` that fills in one small, documented
interface; `run_eval.py` holds only what is the same for every host (workspaces, graders, judge prompt,
scoring, the result file) and never names a host. Adding a provider is: one new file, one line in the host
list, one canned transcript and one test class. The first new host is Antigravity CLI (`agy`, Gemini), both
as an agent host and as the LLM judge, so an eval can run with no Claude call at all.

## Decisions

1. **One interface, one file per host.** New package `tools/eval_hosts/`:
   - `base.py`: class `Host` with the attributes `id`, `label`, `short`, `exe`, `reports_cost` (bool: its agent
     runs report USD and count against `--max-cost-usd`), `tool_events_verified` (bool: `tool_used` graders are
     graded by script), `can_judge` (bool), `install_actions` (bool: the Skill Manager may install plugins in
     it), `efforts` (tuple of `--reasoning-effort` values it accepts, empty when none), and the methods
     `check(options)` (refuse before any call: executable missing, preflight failed, bad flag for this host),
     `sandbox_problem()` (why its OS sandbox cannot start here, or None), `prepare(run)` (per-workspace setup,
     for example Copilot's `.github/copilot/settings.json`), `run_agent(run) -> RunRecord`, and
     `judge(prompt, schema, model, budget) -> (verdict, error, raw)` for hosts with `can_judge`.
     Dataclasses `RunContext` (case, arm, workspace, plugin copy or None, out_dir, base name, model, effort,
     timeout, sandbox on/off, temp folder, budget, the plugin's name and skill names) and `RunRecord` (the
     fields `run_agent` returns today: host, transcript files, seconds, costUsd, toolCalls, toolCallsVerified,
     skillCallsVerified, reply, replySource, stopped, error, fatal, isolation, loaded, command, transcriptText,
     plus optional `hostVersion` and `usage`).
   - `process.py`: the host-neutral child-process helpers moved unchanged from `run_eval.py` (`kill_tree`,
     `wait_polled`, `run_captured`, `run_streaming`, `stop_requested`, the `STOP` holder, `tail`).
   - `claude.py`, `copilot.py`, `agy.py`: one class each. `claude.py` takes `claude_settings`,
     `claude_agent_command`, `ClaudeStream`, `check_isolation`, `run_claude_agent`, the judge command and
     `parse_judge`; `copilot.py` takes `model_flags`, `copilot_command`, `preflight`, `PREFLIGHT_HINT`,
     `read_copilot`, `run_copilot_polled`, `run_copilot_agent`, the Copilot settings helpers and `COPILOT_NOTE`.
   - `__init__.py`: `HOSTS = {"claude": ClaudeHost(), "copilot": CopilotHost(), "agy": AgyHost()}` and
     `get(host_id)`. This is the only host list in the repository (decision 6).
   — rejected: a plugin system that discovers host files at run time, because three to five hosts do not need
   it and an explicit list is easier to read and test; rejected: one class per host kept inside `run_eval.py`,
   because the file stays 1,700 lines and the owner's complaint is its size.
2. **The split changes no behaviour of `claude` and `copilot`.** Same command lines, same result and evidence
   JSON, same console lines, same refusals. The sandbox-path helpers shared by hosts (`sandbox_read_roots`,
   `shared_read_denials`, `agent_python` and their caches) stay in `run_eval.py` or move to
   `tools/eval_hosts/sandbox.py`, the coder's choice. `run_eval.py` re-exports every name the tests use today
   (the list is `grep -o "run_eval\.[a-zA-Z_]*" tests/test_run_eval.py`), so the existing tests pass without
   edits; new tests import from `tools/eval_hosts/`. — rejected: rewriting the existing tests to new import
   paths in the same change, because then a test edit could hide a behaviour change.
3. **`run_eval.py` asks the host, never names it.** Every `args.host == ...` and `record["host"] == "copilot"`
   branch becomes a host attribute or method: the argparse `--host` choices come from `HOSTS`; the cost note
   and the "(judge calls only)" text come from `reports_cost`; `grade_run` sends a `tool_used` grader to a
   person when `not record.toolCallsVerified` and it is not a `Skill` grader with `record.skillCallsVerified`
   (today's Copilot rule, now for any host); `--reasoning-effort` is refused when the value is not in the
   host's `efforts`. A test greps `run_eval.py` for the literal strings `"copilot"`, `"agy"` and
   `host == "claude"` and fails if any is found (the claude default of the judge is a constant in
   `eval_hosts`).
4. **The judge host is a flag.** New `--judge-host` (default `claude`, so nothing changes without it) and the
   existing `--judge-model` (default: the judge host's own default, `haiku` for claude). Only hosts with
   `can_judge` are allowed (claude and agy; Copilot has no JSON-schema flag). The judge prompt and the
   `llm-verdict` schema check stay in `run_eval.py`; the host only runs the prompt and returns the parsed
   verdict. The result file gets `judgeHost` next to `judgeModel`; a result without it means `claude`.
   — rejected: tying the judge to the agent host, because a cross-vendor judge (agent on Gemini, judge on
   Claude, or the other way) is the useful case and the board already shows `judgeModel`.
5. **The `agy` host, built from Antigravity's documented headless interface and fixed by Part A's probe.**
   - Command: `agy -p <prompt> --output-format stream-json --print-timeout <timeout>s` with `--model` when given
     and `--effort` when given (its `efforts` are the levels Part A finds), working directory the workspace,
     stdin closed (`subprocess.DEVNULL`; a known agy bug hangs or prints nothing when stdin is an open pipe,
     github.com/google-antigravity/antigravity-cli issue 76). The runner also kills it at `timeout`.
   - Plugin on the with arm: the throwaway plugin copy is put at `<workspace>/.agents/plugins/<plugin>/`
     (agy loads workspace plugins from there), with an `.antigravity-plugin/plugin.json` written into the copy
     from its `.claude-plugin/plugin.json` (`name`, `version`, `description`) if Part A shows agy does not read
     the Claude manifest. The without arm gets nothing. The runner leaves `.agents/plugins/` out of the before
     and after file lists, so the copy is not part of the diff, and refuses a case whose `situation` already
     has `.agents/plugins/` (as it refuses a Copilot fixture with `.github/copilot/settings.json`).
     — rejected: `agy plugin install`, because it changes the owner's global agy setup.
   - Isolation: a plugin with the same name in agy's global folder (`~/.gemini/config/plugins/<plugin>`, path
     confirmed by Part A) would load on both arms, so `check` refuses the run and says which folder to move.
     When agy's `init` event lists plugins or skills, the run is checked like Claude's (`checked`); otherwise
     `unverified`.
   - Transcript: `init`, `step_update` and `result` events. The reply is the `result` event's `response` (or
     the last `agent_response` text); tool calls come from `tool` steps' `tool_info`; `usage` (tokens) is kept;
     `reports_cost` is false (agy reports no USD), so agy agent and judge calls do not count against
     `--max-cost-usd` and the console says so, like Copilot. `tool_events_verified` is false;
     `skillCallsVerified` is true for a run only when Part A found a distinct skill-load event and the
     transcript is recognized, otherwise every agy `tool_used` grader goes to a person.
   - Empty output: exit 0 with no `result` event and no reply is a fatal run error
     `agy printed no result (see agy issue 76)`, not a zero score. Reading agy's own transcript files under
     `~/.gemini/` as a fallback is out of scope.
   - Judge: the judge prompt (up to about 45,000 characters, too long for a Windows command line, and stdin
     must stay closed) is written to `judge-input.md` in an empty temp folder; agy runs there with
     `-p "Read judge-input.md in this folder and do exactly what it says."`, `--output-format json` and
     `--json-schema <llm-verdict schema>`, no plugin. The verdict is `structured_output`, else `response` parsed
     as JSON, then the same schema check as today. If Part A shows a direct way to pass a long prompt (a file
     argument or `--input-format stream-json` with stdin closed after one message), the coder uses that instead
     and says so.
6. **One host list for the runner, the board and the Skill Manager.** `build_eval_board.HOSTS` is built from
   `eval_hosts.HOSTS` (`id`, `label`, `short`, `exe`, plus `install`: `install_actions`). The board shows agy
   results and the Skill Manager's run form offers agy; install, update, enable, Install all and Remove
   marketplace are not offered for a host with `install: false` (agy), and `skill_manager.installed()` skips
   it. — rejected: agy plugin install actions in the Skill Manager now, because it is a separate feature with
   its own risks (it writes the owner's global agy config) and the owner asked for evals.
7. **Bash cases on agy are refused until the sandbox is shown to confine.** `AgyHost.sandbox_problem()` returns
   "agy's sandbox is not verified to confine reads and network" unless Part A's probe showed, with `--sandbox`,
   that the home folder is unreadable and the network is off; then the runner passes `--sandbox` and the run
   records `sandbox: on`. Until then the 40 of 162 cases that allow Bash run on agy only with `--no-sandbox`
   (as you, recorded `sandbox: off`), the same rule as native Windows today. Cases without Bash run normally,
   with agy's file access limited to the workspace (`allowNonWorkspaceAccess: false` in a per-run settings
   file passed with `--settings`, if Part A shows the flag and key work; else `unverified` in the docs).
   — rejected: running Bash cases with an unverified `--sandbox` and a warning (Copilot's network rule today),
   because an eval case is untrusted input and agy would run its commands as the owner.
8. **Built and checked in three parts, in order.**
   - **Part A — probe real agy (on the owner's Windows PC, no code change).** A short runbook
     (`doc/runbooks/agy-eval-probe.md`, written by the coder) for the owner's Remote Control session: record
     `agy --version`, `agy --help`, `agy plugin --help`, `agy models`; run four trivial prompts and save their
     raw output with local paths replaced: (1) `Reply with the single word: ok` in stream-json and json,
     (2) the same with `--json-schema` of `llm-verdict`, (3) a prompt that should load a skill from a tiny plugin
     placed at `.agents/plugins/probe/` with only `.claude-plugin/plugin.json`, then again with
     `.antigravity-plugin/plugin.json`, (4) with `--sandbox`: try to read a file in the home folder and to fetch
     `https://example.com`. These four transcripts become the canned fixtures in `tests/data/run_eval/agy/`.
     Cost: agy bills the owner's Antigravity plan, no USD.
   - **Part B — the split (decisions 1–3, 6 without agy).** Pure refactor; all existing tests pass unchanged.
   - **Part C — the agy host and judge (decisions 4, 5, 7, agy entry of 6), docs and tests.**
   Each part is its own commit series; Part C starts only after Part A's fixtures are committed. — rejected:
   coding agy from the docs alone, because the docs and third-party notes disagree (one says there is no JSON
   output), and plan 47 showed Copilot's real events differed from its docs.

## Scope

In:

- `tools/eval_hosts/` (new): `__init__.py`, `base.py`, `process.py`, `claude.py`, `copilot.py`, `agy.py`,
  optionally `sandbox.py`.
- `tools/run_eval.py`: host code moved out; `--host` choices from `HOSTS`; `--judge-host`; re-exports; module
  docstring rewritten to describe hosts in general plus a short table of what each host verifies.
- `tools/build_eval_board.py`: `HOSTS` from `eval_hosts`, `install` key; the page hides install controls for
  `install: false`; shows `judgeHost` where it shows `judgeModel`.
- `tools/skill_manager.py`: run form and `run_eval_command` pass `--judge-host`; install code skips hosts
  without `install`; effort choices from the host's `efforts`.
- `tests/test_run_eval.py` (new classes `HostInterface`, `AgyRuns`, `AgyJudge`, `NoHostNamesInRunner`),
  `tests/data/run_eval/fake_host.py` (answers as `agy` too), `tests/data/run_eval/agy/` (Part A fixtures),
  `tests/test_eval_board.py` and `tests/test_skill_manager.py` for the `install` flag and `--judge-host`.
- `doc/running-evals.md`: a "Hosts" section with the per-host table and "How to add a host" (the four steps of
  the Goal); `doc/runbooks/agy-eval-probe.md`.
- `plugins/skill-authoring/skills/evaluate-skill/SKILL.md`: name `--host agy` and `--judge-host`; bump the
  plugin's patch version, `marketplace.json` and `catalog.json` as the repository requires.

Out:

- New hosts other than agy (Codex, Gemini CLI, DeepSeek through `claude` with `ANTHROPIC_BASE_URL`); each is a
  later one-file change.
- Plugin install actions for agy in the Skill Manager.
- Recovering agy replies from its files under `~/.gemini/` when stdout is empty.
- Running any real eval. Part A's probe uses trivial prompts only.
- Changing graders, scoring, case or result schemas beyond the optional `judgeHost` field.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `tools/run_eval.py` (1,764 lines; hosts branch in `run`, `run_one`, `grade_run`, `agent_env`, `sandbox_problem`) | Split: host code to `tools/eval_hosts/`, the rest stays |
| `tools/run_eval.py` `claude_agent_command`, `ClaudeStream`, `check_isolation`, `run_claude_agent`, `judge_command`, `parse_judge`, `run_judge` | Move to `claude.py` (`run_judge`'s budget logic stays host-neutral) |
| `tools/run_eval.py` `copilot_command`, `preflight`, `read_copilot`, `run_copilot_polled`, `run_copilot_agent`, Copilot settings helpers | Move to `copilot.py` |
| `tools/run_eval.py` `Budget`, workspaces, graders, `judge_prompt`, scoring, `summarize`, `main` | Keep in `run_eval.py` |
| `tools/build_eval_board.py` `HOSTS` (claude, copilot) | Built from `eval_hosts.HOSTS`, adds `install` |
| `tools/skill_manager.py` `HOSTS`, `installed()`, `plugin_command`, `run_eval_command` | Read `install`; pass `--judge-host` |
| `tests/test_run_eval.py` (2,013 lines, 15 classes) and `tests/data/run_eval/fake_host.py` | Keep unchanged in Part B; add classes in Part C |
| `doc/running-evals.md`, `doc/plan-47-evals-copilot-skill-grading.md` (how Copilot events were verified) | Update the first; follow the second's method for agy |

## Tech stack and constraints

Default: standard-library Python 3.12+, no new dependency, CI on Python 3.12 and 3.13. The runner must keep
working on native Windows (the owner's PC), where agy runs.

## Acceptance criteria

- [ ] Part A fixtures exist and are free of local paths — checked by `ls tests/data/run_eval/agy/` (four
  transcripts and `help.txt`) and `grep -rniE "c:\\\\users|/home/|@gmail|\.gemini/antigravity-cli/brain" tests/data/run_eval/agy/`
  printing nothing.
- [ ] Every existing runner, board and manager test passes with no edit to those test methods — checked by
  `git diff origin/main -- tests/test_run_eval.py` showing only added lines, and
  `python3 -m unittest tests.test_run_eval tests.test_eval_board tests.test_skill_manager`.
- [ ] `run_eval.py` names no host — checked by
  `python3 -m unittest tests.test_run_eval.NoHostNamesInRunner.test_no_host_literals`.
- [ ] A host is one file and one list entry — checked by
  `python3 -m unittest tests.test_run_eval.HostInterface.test_every_host_fills_the_interface` (every entry of
  `HOSTS` sets every attribute of decision 1 and `run_agent` returns a `RunRecord`).
- [ ] An agy agent run on both arms is graded from its stream-json — checked by
  `python3 -m unittest tests.test_run_eval.AgyRuns.test_with_and_without_arms_graded` (with arm: the copy is at
  `.agents/plugins/<plugin>/`, it is not in the diff; without arm: no `.agents/plugins/`).
- [ ] agy's empty-output bug is a fatal run error, not a score — checked by
  `python3 -m unittest tests.test_run_eval.AgyRuns.test_empty_output_is_fatal`.
- [ ] A Bash case on agy is refused without `--no-sandbox` (unless Part A proved the sandbox) — checked by
  `python3 -m unittest tests.test_run_eval.AgyRuns.test_bash_case_refused_without_no_sandbox`.
- [ ] A global agy plugin with the plugin's name refuses the run — checked by
  `python3 -m unittest tests.test_run_eval.AgyRuns.test_global_plugin_refused`.
- [ ] agy `tool_used` graders go to a person unless its skill event is verified — checked by
  `python3 -m unittest tests.test_run_eval.AgyRuns.test_tool_used_goes_to_person`.
- [ ] `--judge-host agy` judges with `--json-schema` and records `judgeHost` — checked by
  `python3 -m unittest tests.test_run_eval.AgyJudge.test_agy_judge_verdict`; a bad agy reply is a grading error —
  `python3 -m unittest tests.test_run_eval.AgyJudge.test_invalid_reply_is_error`; `--judge-host copilot` is
  refused — `python3 -m unittest tests.test_run_eval.AgyJudge.test_copilot_cannot_judge`.
- [ ] The Skill Manager offers agy for runs but no install action — checked by
  `python3 -m unittest tests.test_skill_manager` (new tests for `install: false` and `--judge-host`).
- [ ] `--help` lists `agy` and `--judge-host` — checked by `python3 tools/run_eval.py --help`.
- [ ] One real agy smoke run on the owner's PC passes (owner-run, not CI) — checked by
  `python tools/run_eval.py plugins/testing --host agy --judge-host agy --case <one trigger case without Bash> --arms with`
  writing an `aggregate-result.json` with `"host": "agy"` and no run error.
- [ ] The repository's required checks pass — checked by `python3 tools/validate.py`,
  `python3 tools/build_catalog.py --check`, and `.github/verification/verify check` (the evals and tools rows).

## Risks

| Risk | How it is handled |
| --- | --- |
| The split changes Claude or Copilot behaviour by accident | Part B adds no feature; the existing 2,013 lines of tests run unchanged (re-exports); a reviewer diffs command lines in the fake-host logs before and after |
| agy's real events differ from its docs | Part A probe first; fixtures are real transcripts; tool events stay unverified, graders go to a person |
| agy prints nothing or hangs without a terminal (issue 76) | stdin closed; runner's own timeout; empty output is a fatal error, not a score |
| agy runs a case's commands as the owner | Bash cases refused on agy until the sandbox is proven (decision 7) |
| The owner's global agy plugins contaminate the without arm | `check` refuses when a same-name global plugin exists; isolation recorded `unverified` when agy does not list loaded plugins |
| agy costs are invisible to `--max-cost-usd` | Stated in the console and the result (`costNote`), as for Copilot; agy bills the owner's plan, not USD |
| A Bosch (company) plugin is evaluated through agy, sending code to Google | Not a new risk (Claude and Copilot already send it), but `doc/running-evals.md` names it per host |

## Open questions

1. **Coder.** Project rule: a Sonnet subagent writes code. On 2026-12-20 the owner asked to move execution to
   Antigravity. Who builds Parts B and C: Sonnet (this plan's `Coder:` line) or agy through the owner's Remote
   Control session? Part A runs on the owner's PC either way.
2. **Judge default.** Keep `--judge-host claude` (haiku) as the default (decision 4), or make `agy` the default?
