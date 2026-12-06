# Running the evals

This repository carries eval cases for its skills under `plugins/<plugin>/evals/`. An eval answers one
question: **does the skill make the agent do better than it does without the skill?** This page shows how to
run them on both hosts, read the result, and avoid the mistakes that made earlier runs meaningless.

Start in [Skill Manager](#the-skill-manager) to browse cases, run them and review their results. From the
repository root, run `python3 tools/skill_manager.py` (`python` on Windows). For terminal runs, choose the
runner for your host below.

| Host | Runner | Who grades | Use it for |
| ---- | ------ | ---------- | ---------- |
| Claude Code | `claude plugin eval` | the graders in each case, automatically | repeatable scores, before-and-after a change |
| GitHub Copilot CLI | `python3 tools/copilot_eval.py` | the script for file checks, you for the rest | what users of this marketplace actually get |
| Either | `python3 tools/run_eval.py` | the script, a Haiku judge, and you on the Review screen | a plugin whose evals are JSON (`testing`); see [Running a migrated plugin](#running-a-migrated-plugin) |

The two hosts read a skill's `description` differently, so a skill can fire on one and stay silent on the other.
Their scores are kept apart everywhere, never averaged. A score also depends on the model that produced it, so
pin the model whenever you compare runs; see [Claude Code](#choosing-the-model-claude-code) and [Copilot](#choosing-the-model-copilot).

## Before you start

- Run from the repository root, on `main` or the branch you are testing.
- Commands use `python3`; on Windows type `python`.
- **Never open `fixtures/EXPECTED.md`, a case's `graders/` folder or a migrated plugin's `graders.json` and
  `expected.json` in the session being evaluated.** They are the answer key. The cases build their workspace in a new
  directory (from `scaffold.sh`, or from the JSON for a migrated plugin) so the agent under test cannot see them.
- Run **both arms**, with the plugin and without. A high score with the plugin proves nothing until you know
  what the same agent scores without it; the difference is the skill's value.
- Read the notes column before the score. A run that could not start can still "pass" a case whose grader asks
  for silence.

## Claude Code: `claude plugin eval`

Needs Claude Code 2.1.269 or later and a credential that a child process can use.

1. **Sign in for the runner.** Each run happens in an isolated temporary directory and cannot use your
   interactive `/login`. Export a credential in the same shell you run the command from, and never paste it
   into a chat or a file:

   ```powershell
   $env:ANTHROPIC_API_KEY = "<your key>"      # PowerShell
   ```

   ```bash
   export ANTHROPIC_API_KEY="<your key>"      # bash
   ```

   Runs are billed to that key.

2. **Probe with one case and a small ceiling.** The first run in a repository asks `Trust this plugin
   directory?`. Answering yes trusts the whole repository, including the fixtures that contain deliberately
   broken code. Do not pass `--trust-plugin` for a repository you have not read.

   ```bash
   claude plugin eval plugins/verification --tag trigger --runs 1 --ablation none --no-publish --max-cost-usd 1
   ```

   The first lines must read `Plugin under test: "verification" version "…"`. If they say
   `none resolved`, the plugin did not load and every score below measures Claude without it.

3. **Run the suites.** Trigger cases are cheap; behavior cases run the whole task twice per case.

   ```bash
   # Does each skill fire on the right requests and stay quiet on the wrong ones?
   claude plugin eval plugins/verification --tag trigger --ablation none --no-publish --max-cost-usd 3 --scaffold

   # Does it do the work well? Both arms, with the tools the tasks need.
   claude plugin eval plugins/verification --tag behavior --no-publish --max-cost-usd 30 \
     --scaffold --allow-tools Bash Write Edit
   ```

   Useful flags: `--case <glob>` for one case, `--model <model>` to run every case on one model,
   `--judge-model <model>` for the model that grades `llm` graders (default `haiku`), `--json results.json`
   to write the full result, `-j <n>` to run up to 8 at once, `--keep-temp` to keep each run's workspace.
   Pin `--model` and `--judge-model` whenever you compare runs; see
   [Choosing the model](#choosing-the-model-claude-code). A plugin's README lists its own suite and the
   commands for it.

4. **Find the result.** It is written to `plugins/<plugin>/evals/results/<timestamp>/` as
   `aggregate-result.json` and `report.html`. That folder is git-ignored, so a run stays on your machine until
   you archive it; see [Recording a run](#recording-a-run). Record the numbers of a run worth keeping in
   [`eval-results.md`](eval-results.md).

### Choosing the model (Claude Code)

By default each case runs on the model Claude Code would use for you. Two flags change that:

| Flag | Sets | Default |
| ---- | ---- | ------- |
| `--model <model>` | the model that does the task, for every case | Claude Code's default for your account |
| `--judge-model <model>` | the model that grades `llm` graders | `haiku` |

Pin **both** when you compare runs over time, or the score moves with the model and not with your change. Use
the same model on both arms (the runner does) and, to compare with Copilot, the same one as the Copilot run.
Names and aliases are the ones your Claude Code accepts, as in `/model`. They are spelled differently from
Copilot's: Claude Code writes `claude-sonnet-5-5` where Copilot writes `claude-sonnet-5.5`.

### What a good run looks like

- No `invalid YAML frontmatter` lines, and `Plugin under test` names the plugin.
- No `error:` on any case, and no `partial` in the summary line (`stopped: authentication failed`,
  cost ceiling, interrupted). A partial run is incomplete; do not chart it.
- The `Δ` column (with minus without) is positive for the cases that should need the skill.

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

### Cleaning up

A run that fails keeps its temporary directory and prints a `Remove-Item` (or `rm -rf`) command for it. Run
that command, and do not run `git` or anything that reads configuration inside it: the agent may have written
there.

## GitHub Copilot CLI: `tools/copilot_eval.py`

Copilot CLI has no runner for the case format, so the script does what a runner would: it builds a fresh
workspace from the case's `scaffold.sh`, runs Copilot there once with the plugin and once without, and records
a pass or fail for each grader.

### Requirements

- GitHub Copilot CLI, signed in (`copilot login`).
- Python 3.13 or later.
- **bash.** On Windows install [Git for Windows](https://git-scm.com/download/win) and use its Git Bash. The
  `bash.exe` in `C:\Windows\System32` starts WSL and cannot run the scaffolds; the script skips it, and stops
  with a message when it finds no other bash.

### Run a case by hand

```bash
python3 tools/copilot_eval.py plugins/verification --case verify-change-follows-shared-code
```

For each arm the script builds the workspace, prints the `copilot` command to start there (with
`--plugin-dir` for the with-plugin arm only, none for the other), and prints the prompt to paste. Press Enter
when the agent finishes. The script checks what it can on files and asks you `passed? [y/n/s]` for the rest,
showing the lines of the transcript that match the grader's pattern as a hint.

### Let the script run Copilot

```bash
python3 tools/copilot_eval.py plugins/verification --case verify-change-follows-shared-code --run
```

With `--run` the script first sends Copilot one trivial prompt with the flags you pinned, so a model your plan
does not offer, a reasoning effort the model lacks, or a missing sign-in fails **once, with Copilot's own
message**, and not once per case (`--no-check` skips this). Then it starts `copilot -p` for each arm in the
workspace, stops it at the case's `timeout_seconds`, and saves the transcript next to the result. You still
grade whatever the script cannot check.

If Copilot exits with an error, the last lines of its log are printed and the run is **not** put to you for
grading: a dead agent passes every "must stay quiet" grader. If the very first run fails, the suite stops and is
saved as partial, since nothing has worked yet.

**`--run` lets the agent run any command in a scratch directory as you, and is billed to your Copilot plan.**

### Choosing cases

```bash
python3 tools/copilot_eval.py plugins/verification --tag trigger --run          # trigger cases
python3 tools/copilot_eval.py plugins/verification --case "none-*" --run        # must-stay-quiet cases
python3 tools/copilot_eval.py plugins/verification --arms with --run            # skip the baseline arm
```

`--keep` keeps the scratch workspaces so you can look at what the agent did. To pin the model, see below.

### Choosing the model (Copilot)

Pass `--model <name>` (and, if you want, `--reasoning-effort <level>`). The script gives **both arms the same
flags**, prints them in the command it shows you when you run Copilot by hand, and writes them into the result,
where the eval board shows the model next to the host.

```bash
python3 tools/copilot_eval.py plugins/verification --case verify-change-follows-shared-code --run \
  --model claude-sonnet-5.5 --reasoning-effort medium
```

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
| Compare **with and without** the plugin | Nothing extra: the script uses one model for both arms. |
| Compare a run **before and after** a change | Pin the same `--model` and `--reasoning-effort` for both runs. A different model changes the score by itself. |
| Know what **your users** get | Use the model most of them have: usually the default of your plan. Run once with it, and once with a smaller one to see whether the skill only works on a strong model. |
| Compare **Copilot with Claude Code** | Use the same underlying model on both, for example `claude-sonnet-5.5` here and the same Sonnet through `claude plugin eval --model` there. A difference is then the host's doing (how it reads the skill) and not the model's. |
| Spend less on a first pass | Trigger cases (`--tag trigger`) need little reasoning; try them on a smaller model first. Behavior cases are where a weak model fails for its own reasons, so judge those on the model you care about. |

**Avoid `--model auto`.** Copilot then routes each request to a model of its choosing, so two runs of the same
case can use different models and the scores are not comparable.

Cost depends on the model and on your Copilot plan. A premium model uses more of your allowance per run; check
the plan details before running the whole behavior suite.

### How a run is graded

| Grader type | Who decides |
| ----------- | ----------- |
| `file_exists`, `regex` over a file | the script, in the workspace (honours `match: not_contains`, `count:N`, `flags`; `file_exists` counts only files created during the run) |
| `tool_used` | you, from the transcript, asked as a plain fact ("Did Copilot use the skill `verify-change`?"); the script works out whether that passes |
| `regex` over the reply | you, from the transcript |
| `llm` | you, from the rubric in the grader file |

- Grade **before** you open `fixtures/EXPECTED.md`.
- `tool_used: Skill` only shows whether the plugin fired; it is not part of the score.
- The score is the weighted share of graded graders that passed.
- Pressing `s` to skip a scored grader is recorded and marks the run as not fully graded. The board never
  counts such a run as a trusted score.

The result is written to `plugins/<plugin>/evals/results/copilot-<time>/aggregate-result.json` with
`"host": "copilot"`.

### Not yet verified on a real run

- Whether Copilot stops to ask to trust the scratch folder when started with `-p`.
- The shape of the JSONL transcript. Until a real file is checked against it, the script uses transcripts only
  as hints and does not grade `tool_used` graders itself.
- Whether Copilot reports which skill it used. If it does not, judge from the reply: a table of checks, one
  verdict and a JSON block mean `verify-change` ran.

## Running a migrated plugin

A plugin whose evals are JSON (`evals/<skill>/{cases,graders,expected}.json`; today `testing`) runs through one
runner on either host, and is graded the same way on both. `claude plugin eval` and `tools/copilot_eval.py` stay for
the other eight plugins; `claude plugin eval plugins/testing` no longer finds any case.

```bash
python3 tools/run_eval.py plugins/testing --host claude --case 'write-tests-*' --max-cost-usd 3
python3 tools/run_eval.py plugins/testing --host copilot --model gpt-5 --arms with
```

| Option | Meaning |
| ------ | ------- |
| `--host claude` or `copilot` | required; Claude Code is started as `claude -p`, Copilot CLI as `copilot -p` |
| `--case <glob>` (repeatable), `--tag <tag>` | which cases; `--tag` also matches the case's `kind` |
| `--arms with` or `with,without` | default both: every case runs with the plugin and without it |
| `--runs <n>` | runs per case and arm; overrides each case's `runs` (default 1) |
| `--model`, `--reasoning-effort` | the agent's model, the same for both arms; the effort is Copilot only |
| `--judge-model` | the LLM judge, default `haiku` |
| `--max-cost-usd` | one ceiling for the whole run, default 2, at most 50 |
| `--keep` | keep the scratch workspaces |

It refuses a plugin that is not migrated, and it runs `check_eval_definitions` on the plugin first and refuses to start
on any error. It asks nothing while it runs: every question goes to the Review screen afterwards.

**The workspace** is built in Python from the case's `situation`, in a new temporary folder outside this repository
(so no project `CLAUDE.md`, settings or `.git` of this checkout is seen): an empty folder for `none`; the fixture's
files minus `exclude` for `fixture`; for `git`, the `base` committed on `main`, then the `change` laid over it and
committed on `branch` (or on `main` when `branch` is null), as the fixture identity with signing off. It needs no bash.
`file_exists` counts only files created during the run.

**Starting the host.** Both arms get the same flags, except `--plugin-dir`.

- Claude Code: `claude -p <prompt> --output-format stream-json --verbose --no-session-persistence --setting-sources
  project,local --strict-mcp-config --tools <allowed_tools> --allowed-tools <allowed_tools> --permission-mode dontAsk`,
  plus `--max-turns <max_turns>`, `--plugin-dir` for the with arm, `--model`, and `--max-budget-usd` set to what is left
  of the ceiling.
  `--setting-sources project,local` leaves out user settings, which is where installed plugins are enabled.
- Copilot CLI: the command `tools/copilot_eval.py` builds (`--allow-all-tools`, `--no-ask-user`,
  `--output-format json`, `--share`, `COPILOT_PLUGIN_DIR_ONLY=true`), after the same one-prompt check.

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
| `tool_used` | script, from the stream-json tool calls: the call's name equals `tool` and `input_match` matches `json.dumps(input)`, counted against `min` (default 1) and `max`. On Copilot it is queued for a person: the tool events are not verified |
| `regex` over a file, `file_exists` | script, in the workspace (a missing file passes only `not_contains`) |
| `llm` | a Haiku judge started as `claude -p … --safe-mode --tools ""` through your Claude Code sign-in, no API key |
| `human` | a person, on the Review screen, when `needs_human` picks it |

Every code verdict is checked against the code verdict schema, and a grader that raises an error is recorded with the error,
never as `incorrect`. The judge's prompt is a fixed template: the rubric verbatim, the case's `expected` sentence, and the
evidence (the prompt, the final reply, the tool calls cut to 300 characters each, a unified diff of the files the run changed
cut to 40,000 characters, and the `focus` file when the grader has one). It must answer `unknown` when the evidence cannot
settle the rubric. The prompt is sent on the judge's stdin, not as an argument, because a diff of 40,000 characters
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
reads plus `"runner": "run_eval"`, the `judgeModel`, `costUsd`, and per run its `transcript`, an `evidence` file, every grader's
`verdict`, `error` and `review`, and `pendingReview`. The evidence file (`<case>-<arm>-<n>.evidence.json`) holds what the
Review screen shows: the prompt, the reply, the tool calls, the diff, and the judge's prompt and reply. The runner prints
`transcript file: <path>` lines, so the page and the extension list the transcripts.

**Scoring.** A run's score is the weighted share of `correct` among its settled graders. Settled means a code verdict, an LLM
verdict that is not queued and not `unknown`, or a person's `correct` or `incorrect`; a person's verdict replaces the judge's
for scoring. A `tool_used: Skill` grader counts like any other, so a trigger case has a score. A case's `score` is the mean of
its with-arm runs and its `delta` is that minus the without arm's mean. A run is untrusted while it has an error, a grader
error, a pending review, or a grader still `unknown`, which includes a person answering `unknown`; the board shows "awaiting
review" for a run with a pending review, and `tools/archive_eval_results.py` refuses to archive one.

**The Review screen** is the third tab of [Skill Manager](#the-skill-manager). It lists one row per pending grader, newest run
first. A row opens the rubric (or the human grader's question, or the plain-fact question for a Copilot `tool_used` grader),
the case's `expected` sentence, the judge's verdict and explanation, the prompt, the reply, the tool calls, the diff, and a link
to the transcript. Choose Correct, Incorrect or Unknown, write an explanation and your name (both required; the browser
remembers the name), and save. The server stores the verdict in the run, recomputes the scores and writes the file atomically;
a grader can be answered once, and two Skill Manager processes cannot lose each other's verdict (a lock file in the
results folder, waited for about 5 seconds, taken over after 60). Grade before you open `fixtures/EXPECTED.md`: the screen never shows it.

### Not yet verified (`run_eval.py`)

- The Copilot CLI's `--output-format json` shape. The reader returns the reply and an unchecked list of tool events, which
  the Review screen shows only as hints; no Copilot `tool_used` grader is graded by script until a real transcript is
  checked and a tool-name map is written.
- Whether Claude's `system`/`init` event lists plugins and skills under the keys the isolation check reads, and whether
  `--json-schema` accepts the judge's schema as given. A real run settles both; see the "one real run" check of plan 33.
- The `error_max_turns` result is tested with a fake (the shape was checked by hand with claude 2.1.337, not by this runner), and `max_turns` on Copilot, which has no turn count yet.

## The skill manager

```bash
python3 tools/skill_manager.py        # opens the manager in your browser
```

One local page with three tabs, for people who develop the skills:

- The plugin sidebar opens **Evals** for one plugin at a time. Its overview shows the plugin version, its
  install status per host and its eval counts. Choose **All plugins** to see the whole marketplace.
- The **Theme** menu offers **Stone**, **Charcoal** and **Black**, matching the Eurus Skills extension.
  The browser remembers your selection for the current origin.
- **Evals**: one row per skill with its goal, its plugin's version, whether that plugin is installed in each host
  (and whether the installed copy is older than this checkout), how many eval cases test it in each direction
  (must fire · must stay quiet · behavior; a dashed red zero is an untested direction), the latest result per host
  as "passing out of trusted", and a status: *no evals*, *not run*, *no trusted run*, *partly run*, *needs work*,
  *passing*, plus *changed since last run* when the skill was committed after its newest result. Search by skill,
  goal, plugin or case, and filter to *Not run* or *No evals*. Click a skill to open, in place, a **Run all N
  cases** bar and its cases grouped by direction. Click a case to show it in the panel on the right: its prompt,
  its graders tagged `tool`, `llm` or `regex`, its runs, and a **Run this case** form (host, arms, model,
  reasoning effort for Copilot, cost ceiling for Claude).
- **Skills**: one button per platform, with a status dot and "x of 7 installed" or "not found on PATH". The
  chosen platform shows where its marketplace is registered from (or that it is not, with the Register
  buttons), and a table of plugins: the version here, the version in that host (green when current, amber
  *older*, grey *disabled*, dashed *not installed*), and the actions in fixed slots, Install or Update first and
  Uninstall second, with **Install all** and **Update all** above them. A host that is not on PATH shows how to
  fix that instead. Every action shows its exact command and runs only after you confirm.
- **Review**: the graders a person has to decide after a `tools/run_eval.py` run, with their evidence and a form for
  your verdict, explanation and name; see [Running a migrated plugin](#running-a-migrated-plugin). The tab shows how
  many wait.

Starting a run opens the **Run** view: the case it is on ("case 2 of 13"), the host and model, the cost ceiling
for Claude, **Stop**, and a progress bar. On the left, the waiting grading question with **✓ Yes**, **✕ No** and
**→ Skip**, the run's transcripts and a tally of your answers; on the right, the live output, coloured by kind
(commands, sections, graders, passes, failures, questions, scores). **← Back** returns to the list while the run
goes on; a chip in the header leads back to it. Installs stay on the Skills tab with a *Running…* notice and a
link to their output. A run starts the same runner you would start from a terminal: `tools/run_eval.py` for a plugin
whose evals are JSON (one process for all the chosen cases, on either host, with no questions during the run), otherwise
`tools/copilot_eval.py --run` or `claude plugin eval`. A Markdown transcript opens as a readable page: roles,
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
- **Stop** takes effect at the next question or when the current command ends.
- An eval run costs what it costs from the terminal, and lets the agent run commands in a scratch workspace as
  you. Installing changes your Copilot or Claude Code configuration.
- It never passes `--trust-plugin`: if `claude plugin eval` refuses an untrusted directory, run it once in a
  terminal and answer the prompt.

### Running evals from VS Code

The VS Code extension in `extensions/vscode/` runs the same engine from the plugin page, so a contributor does
not need the browser. Open this repository in VS Code, open a plugin from the Eurus Skills sidebar, and use the
Skills tab: **Run all N cases** on the bar, **Run N cases** on a skill's chevron, or **Run** on one case. Each
asks first, names who is billed (your Claude key with the `eurusSkills.evalMaxCostUsd` ceiling, 2 by default, or
your Copilot plan), and shows the command. The extension starts `python3 -u tools/skill_manager.py --no-open`
(`eurusSkills.python` changes the Python), calls its API with the token it prints, and shows progress, grading
questions, **Stop** and transcripts in a tray under the page. It does not start the engine in a workspace you
have not trusted. The engine runs one job at a time, so Run buttons wait for the run in progress. A finished run
shows within about 5 seconds, because the extension reads `GET /api/catalog` while the page is visible. That
endpoint returns the schema of `catalog.json` with the runs in `results/` as well as `archive/`. If
`claude plugin eval` refuses an untrusted folder, run it once in a terminal; the extension never passes
`--trust-plugin`. The browser page above stays available as **Eurus Skills: Open skill manager in browser**.

## Cases, graders and expected results

A migrated plugin keeps each skill's eval in one folder of three JSON files, `plugins/<plugin>/evals/<skill>/`.
Only `testing` is migrated so far. [`tools/run_eval.py`](#running-a-migrated-plugin) runs and grades them, and a validator
checks them. Edit a migrated plugin's evals in the JSON only: it has no `prompt.md`, `case.yaml`, `scaffold.sh` or
`graders/*.md`.

| File | Holds | Schema |
| ---- | ----- | ------ |
| `cases.json` | per case: `kind` (`trigger` or `behavior`), `description`, `tags`, `max_turns`, optional `timeout_seconds`, `allowed_tools`, the exact `prompt`, and the `situation` it starts in: `none`, a `fixture` folder (minus `exclude`), or a `git` repository built from a `base` and a `change` | `tools/eval_schemas/cases.schema.json` |
| `graders.json` | per case: `code` graders (`tool_used`, `regex`, `file_exists`), `llm` graders (`rubric.correct` and `rubric.incorrect`) and `human` graders (a `question` and a rubric) | `graders.schema.json` |
| `expected.json` | per case: `risk` (`standard` or `top`), `related_skill_ids` and `expected`, one to three sentences on what a correct run does | `expected.schema.json` |

The case's name is its key in all three files, and a grader keeps its native file name, without `.md`, as its `id`.
The grading and the answer stay apart: `graders.json` says how to grade, `expected.json` says what is right.

**Ownership.** Every case has exactly one owner, a skill folder or `evals/_plugin/`, and all three of the owner's
files list it. A trigger case belongs to the skill its `fires-` grader names; a behavior case belongs to the skill it
uses; a `none-*` case, where no skill must fire, belongs to `_plugin`. A case that also checks other skills lists them
in `related_skill_ids`, never the owner. A skill named `trigger`, `behavior`, `results`, `archive` or `_plugin` is
rejected, because tools already use those folder names.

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

**No native files.** `testing`'s `prompt.md`, `case.yaml`, `scaffold.sh` and `graders/*.md` are deleted, and the validator
fails on any native case folder (`evals/trigger/*/` or `evals/behavior/*/`) in a migrated plugin. The next plugin to migrate
converts its cases and deletes its native files in the same change. Every tool that lists cases reads the JSON through
`load_plugin_evals` in `tools/check_eval_definitions.py`. Run the validator with:

```bash
python3 tools/check_eval_definitions.py
```

Patterns (`pattern`, `input_match`) must compile in Python and also be valid JavaScript RegExp, which is how
`claude plugin eval` runs them: no `(?i)` or other inline flag groups, `(?P<name>`, `(?#...)`, `(?>`, `\A`, `\Z`,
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
| `invalid YAML frontmatter` on a case | A description with `: ` or ` #` must be quoted. `tests/test_eval_frontmatter.py` catches this; run the tests. |
| `Plugin under test: none resolved` | `claude plugin eval` reads `plugin.json` or `.claude-plugin/plugin.json`. Every plugin needs both copies, identical; `tools/validate.py` checks. |
| `Not logged in · Please run /login` | Export `ANTHROPIC_API_KEY` in the same shell and run again. |
| `grader threw: Invalid regular expression`, or a `regex` grader that never matches | `type: regex` patterns run as JavaScript RegExp: no inline flags such as `(?i)`, and no `\Z` or `\A`. Use character classes for case (`[Gg]rouping`) and `$` for the end of input. |
| A case scores `1.00` and has an `error:` | The run never started. A grader that asks for silence passes on a dead agent. Fix the error; do not read the score. |
| `no usable bash found` (Copilot script, Windows) | Install Git for Windows. |
| `copilot exited 1` right away, or the check prompt fails | Copilot refused to start. Read the lines printed under it. Usually the model is not on your plan (use a name from `/model`), the model has no such `--reasoning-effort` (leave it out), or you are signed out (`copilot login`). |
| `the scaffold of <case> failed` | The message names the bash used. Run that `bash` on `plugins/.../scaffold.sh` by hand in an empty directory to see the error. |
| `Sandbox required but unavailable: … bubblewrap (bwrap) not installed, socat not installed` on every behavior run | A case that grants Bash needs the OS sandbox. On Linux, install `bubblewrap` and `socat` (for example `apt-get install -y bubblewrap socat`). |
| A behavior run says the workspace or `$TMPDIR` is a `Read-only file system` | Seen once, running as root in a Linux container: the run's temp directory was under `/tmp`, which the sandbox denied writing to. Run with `TMPDIR` set to a directory outside `/tmp`, for example `TMPDIR="$HOME/evaltmp" claude plugin eval …`. |
| A `testing` behavior case fails with the plugin because `pip install pytest` was blocked | The sandbox has no network, so a run cannot install the test runner, and the skill will not write tests it cannot run. Install the fixture's runner (`python3 -m pip install pytest`) for the Python the runs use, then rerun. |
| The eval board or skill manager shows no results for runs made on another machine, such as a cloud session | `plugins/*/evals/results/` is git-ignored, so results stay on the machine that ran them. Archive them: `python3 tools/archive_eval_results.py <folder holding plugins/*/evals/results/*>` copies the two files, with local paths scrubbed, to `plugins/<plugin>/evals/archive/`, which both the board and an open skill manager read (see [Recording a run](#recording-a-run)). Or copy the `plugins/<plugin>/evals/results/<timestamp>/` folders, at least `aggregate-result.json`, into the same paths in your checkout. The static board needs a rebuild, and can take the files without copying: `python3 tools/build_eval_board.py --results <plugin>=<file>`. Record runs worth keeping in `doc/eval-results.md`. |
| Board shows `untrusted` | The run was partial, errored, or had a skipped grader. Rerun, or grade the skipped graders. |
| Board shows `awaiting review` | A `run_eval.py` run has graders no person has decided. Open the Review tab of the skill manager. The score stays untrusted until every one is decided, and the run cannot be archived before. |

## After you change a skill or a fixture

1. `python3 tools/validate.py` and every `tests/test_*.py` (`for t in tests/test_*.py; do python3 "$t" || break; done`).
2. After editing a fixture: `python3 tools/build_eval_scaffolds.py`, and update `fixtures/EXPECTED.md` in the same
   commit.
3. Rerun the suites above on `main`, then on your branch, and compare. Several changes in one run cannot be told
   apart.
