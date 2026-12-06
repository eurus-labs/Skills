# Plan 33 — run and grade evals from the JSON, with a review screen for people

Status: implemented
Date: 2026-12-06
Branch: `feat/evals-run-and-grade`
Baseline: `origin/main` at `4508792625d6ac5af9a86ab28a2da33ac1e0e323` (plan 32 merged)
Target: a new runner `tools/run_eval.py` with its test; the review screen and API in `tools/skill_manager.py` and
`tools/build_eval_board.py`; case discovery from the JSON in `tools/build_eval_board.py`; the `testing` plugin's
native eval files (deleted); `tools/check_eval_definitions.py`, `tools/build_eval_scaffolds.py`,
`tools/archive_eval_results.py`; the eval docs

## Goal

Plan 32 wrote the `testing` plugin's evals as JSON:
- `cases.json` holds the question and the situation;
- `graders.json` holds the code, LLM and human graders;
- `expected.json` holds the answer key and the risk.

Nothing runs from those files yet. `claude plugin eval` and `tools/copilot_eval.py` still read the old per-case
files, and on Copilot a person answers most graders by hand during the run.

After this plan:
- **One runner, `tools/run_eval.py`, runs a migrated plugin's cases on either host.**
  - It runs on Claude Code (`claude -p`) or Copilot CLI (`copilot -p`).
  - Each case runs twice: with the plugin and without it.
  - It builds each workspace from `cases.json` and saves the transcript.
  - It grades every run the same way on both hosts:
    - code graders by script;
    - LLM graders by a Haiku judge through the user's own Claude Code sign-in;
    - the cases `needs_human` picks go to a person.
- **A person decides those cases on a Review screen in the browser Skill Manager.**
  - The screen shows the evidence: the reply, the tool calls, the changed files, the rubric and the judge's
    explanation.
  - It records the person's verdict and name.
  - The run's evidence stays until every pending grader is decided.
- **`testing` loses its old files.**
  - Its native `prompt.md`, `case.yaml`, `scaffold.sh` and `graders/*.md` are deleted.
  - Every tool that listed its cases reads the JSON instead.

The user decided, on 2026-12-06:
- this plan covers running and grading only; choosing which evals a change affects, and running a shared case
  once, are plan 34;
- one runner serves both hosts and replaces Claude's own grading for migrated plugins;
- the judge is Haiku through the user's Claude Code sign-in, with no API key;
- the human step is a Skill Manager screen, built in this plan.

## Decisions

1. **One runner for both hosts: `tools/run_eval.py`.**

   ```bash
   python3 tools/run_eval.py plugins/testing --host claude --case 'write-tests-*' --max-cost-usd 3
   python3 tools/run_eval.py plugins/testing --host copilot --model gpt-5 --arms with
   ```

   - **Arguments:**
     - `plugin_dir` (required);
     - `--host claude|copilot` (required);
     - `--case <glob>`, repeatable (a case runs when any glob matches), and `--tag <tag>`, as `copilot_eval.py`
       has them; `--tag` also matches `kind`;
     - `--arms with|with,without`, default both;
     - `--runs <n>`, which overrides each case's `runs` (default 1);
     - `--model`, the agent's model, the same for both arms;
     - `--reasoning-effort`, Copilot only;
     - `--judge-model`, default `haiku`;
     - `--max-cost-usd`, default 2 (Decision 8);
     - `--keep`, which keeps the scratch workspaces.
   - **It refuses a plugin that is not migrated** (no `evals/<skill>/cases.json`). It says to use
     `claude plugin eval` or `tools/copilot_eval.py`, which stay for the other eight plugins.
   - **It runs `check_eval_definitions` on the plugin first** and refuses to start on any error.
   - **It loads cases through one new function, `load_plugin_evals(plugin_dir)`, in
     `tools/check_eval_definitions.py`.** The function returns each case with its owner, its `cases`, `graders`
     and `expected` entries, and its grader list. The board (Decision 11) uses the same function.
   - **It asks nothing during a run.** The old Copilot runner asked y/n questions mid-run. Here every question
     goes to the Review screen afterwards (Decision 9).
   - Rejected:
     - generating `claude plugin eval` folders from the JSON and grading on top, because that command grades
       with its own judge, and its transcript is not verified to be in its output;
     - keeping two runners, because the hosts would be graded differently.

2. **The workspace is built in Python from `situation`, with no bash.**
   - `none`: an empty folder.
   - `fixture`: copy the fixture's files, minus `exclude`. Reuse `build_eval_scaffolds.fixture_files`, which
     already skips `__pycache__`, `.pytest_cache` and `.git`.
   - `git`: copy `base` and commit it on `main`. Lay `change` over it and commit it on `branch`, or on `main`
     when `branch` is null. Use the two `messages`, and the fixture identity and `commit.gpgsign=false` that
     `build_eval_scaffolds.GIT` uses, passed as environment variables.
   - The workspace is a new temporary folder outside the repository, so no project `CLAUDE.md`, settings or
     `.git` from this checkout is seen.
   - The runner records the set of files before the run, so `file_exists` counts only files created during the
     run, as today.
   - Rejected: generating and running `scaffold.sh`, because it needs bash (Git Bash on Windows) and its only
     user, `claude plugin eval`, no longer runs these cases.

3. **How each host is started.** Both arms get the same flags, except `--plugin-dir`.

   **Claude Code** (all flags checked in `claude --help`, version 2.1.337):

   ```text
   claude -p <prompt> --output-format stream-json --verbose --no-session-persistence
     --setting-sources project,local --strict-mcp-config
     --tools <allowed_tools> --allowed-tools <allowed_tools> --permission-mode dontAsk
     [--plugin-dir <plugin_dir>]  [--model <model>]  --max-budget-usd <remaining budget>
   ```

   - `--setting-sources project,local` leaves out user settings, which is where installed plugins are enabled.
     The workspace has no project or local settings.
   - `--tools` and `--allowed-tools` take the case's `allowed_tools`, so only those tools exist and none of
     them asks.
   - `--verbose` is what `stream-json` needs in print mode. If `claude` refuses it, the runner reports the
     error; it does not guess another flag.

   **Copilot CLI:** the command `copilot_eval.copilot_command` builds today: `--allow-all-tools`,
   `--no-ask-user`, `--output-format json`, `--share <md>`, `--plugin-dir` for the with arm, and
   `COPILOT_PLUGIN_DIR_ONLY=true`. Reuse it, together with `preflight`, `model_flags` and `run_copilot`'s
   timeout handling.

   **Limits:**
   - `timeout_seconds` (default 600) stops the process. The run is recorded as an error.
   - `max_turns` (**changed by the user on 2026-12-06 after review**): the runner passes `--max-turns <max_turns>` on
     every Claude agent call. Claude ends such a run with a `result` event of subtype `error_max_turns`, `is_error`
     true, `num_turns` one above the limit, and `total_cost_usd` present. That result is not fatal: the run is graded as
     it stands, with `"stopped": "max_turns"`, and its reported cost is added. The runner's own count of assistant
     messages stays only as a safety net, killing the process when the agent starts message `max_turns + 2`.
   - **A Claude call, agent or judge, that ends without a reported cost** (a timeout, a kill, a safety-net stop)
     counts as having spent the whole `--max-budget-usd` allowance it was given (changed by the user on 2026-12-06
     after review).

   **Isolation check:**
   - Claude's first `system`/`init` event lists what loaded. The runner records the loaded plugins and skills
     there.
   - It records an error when the without arm loaded any skill of the plugin under test, or when the with arm
     loaded none.
   - If the init event has no such list, the run records `"isolation": "unverified"`. That is not an error.

   Rejected: `--safe-mode`, because its help text says it disables skills and installed plugins, and it is not
   verified whether `--plugin-dir` skills still load under it.

4. **Reading tool calls from the transcript, per host.** A small reader per host turns the transcript into
   `[{tool, input}]`, the final reply text, the turn count and the reported cost.
   - **Claude** (`stream-json`):
     - every `assistant` event's `message.content[]` item of `type: "tool_use"` gives `{tool: name, input}`;
     - the reply is the `result` event's `result`, and the cost is its `total_cost_usd`.
     - A `tool_used` grader matches when `tool` equals the call's name and `input_match` matches the call's
       input, serialised with `json.dumps(input)`. It counts against `min` (default 1) and `max`.
     - `"skill": "testing:write-tests"` is what `input_match` already expects, with its optional prefix.
   - **Copilot** (`--output-format json`): the shape is not verified. The user chose, on 2026-12-06, not to
     supply a sample transcript for this plan.
     - Until a real transcript is checked, the Copilot reader gives only the reply and an unverified list of
       tool events, and it grades no `tool_used` grader.
     - Each Copilot `tool_used` grader goes to the Review screen as a human check. The question is asked as a
       plain fact, as `copilot_eval.fact_question` asks it today, and the tool events found are shown as hints.
     - A verified Copilot name map is later work, once a real transcript is checked.
   - Rejected: guessing Copilot's tool names, because a wrong guess passes every "must not fire" grader
     silently.

5. **Code graders are graded by script into the code verdict schema** (`{verdict: correct|incorrect,
   evidence}`).
   - **`tool_used`:** from the tool calls (Decision 4). The evidence names the matching calls, or says "no call
     to Skill matched".
   - **`regex`:** with `target.source: "file"`, over the file in the workspace. A missing file passes only for
     `not_contains`, as today. The modes `match` (`not_contains`, `count:<n>`) and `flags` work as in
     `copilot_eval.regex_holds`.
   - **`file_exists`:** over files created during the run.
   - **`arm`:** a `with-only` grader is skipped on the without arm, as today.
   - Each verdict is checked with `check_eval_definitions.check_verdict("code", …)` before it is stored.
   - A grader that raises an error is recorded with `error`, never as `incorrect` (plan 32, Decision 6).

6. **LLM graders are judged by Haiku through the user's Claude Code sign-in.**

   ```text
   claude -p <judge prompt> --model <judge-model> --output-format json --json-schema <llm-verdict schema>
     --safe-mode --tools "" --strict-mcp-config --no-session-persistence --max-budget-usd <remaining budget>
   ```

   - It runs in an empty temporary folder. `--safe-mode` and `--tools ""` mean the judge reads only what the
     prompt gives it and can do nothing.
   - **The prompt is a fixed template in `run_eval.py`.** It says:
     - "Judge whether the run below meets the rubric. Use only the evidence given. Answer `unknown` when the
       evidence cannot settle it. Do not guess."
     - **Correct when:** `rubric.correct`, verbatim.
     - **Incorrect when:** `rubric.incorrect`, verbatim. The stored `PASS if…` / `FAIL if…` text is kept, not
       stripped, because the prefixes read naturally under these labels.
     - **What a correct run does:** the case's `expected` sentence.
     - **Evidence:**
       - the user's prompt;
       - the agent's final reply;
       - the tool calls, each input cut to 300 characters;
       - a unified diff of the files the run changed or created, cut to 40,000 characters in total with a note
         saying so;
       - the `focus` file's full text, when the grader has one, cut to 40,000 characters.
   - **The reply.** The runner reads `structured_output` from the JSON result, or else parses `result` as JSON.
     It then checks it with `check_verdict("llm", …)`.
     - Anything else is a grading error: a non-zero exit, a 180-second timeout, unparseable text, or a reply
       that fails the schema. It is recorded with the raw reply cut to 2,000 characters.
   - **Both arms are judged.** The judge prompt and reply are saved beside the transcript.
   - The run records `judgeModel`.
   - Rejected: an API key, per the user; Sonnet, because Haiku is cheaper and `unknown` sends doubtful cases to
     a person.

7. **Human graders and the human rule.**
   - After the LLM verdicts, the runner calls `needs_human(expected_case, graders_case, llm_verdicts)` from
     `tools/check_eval_definitions.py`, unchanged. Every grader it returns is queued as `pending`.
   - Copilot `tool_used` graders are queued too (Decision 4).
   - A `human` grader that `needs_human` does not return is recorded as `not_needed`. It is not scored.
   - A queued `llm` grader keeps its judge verdict as evidence. The person's verdict replaces it for scoring.

8. **Cost ceiling.**
   - `--max-cost-usd` covers the whole invocation: agent runs plus judge calls. It must be greater than 0 and at
     most 50, as Skill Manager already enforces.
   - The runner adds up `total_cost_usd` from each Claude call, agent or judge. It passes the remaining amount
     as `--max-budget-usd` on each call.
   - It starts no new call once the total reaches the ceiling. The result is then saved as partial with
     `partialReason: "cost_ceiling"`.
   - Copilot runs report no cost. They are billed to the user's Copilot plan, and only their judge calls count.
     The result records `costUsd` and says Copilot agent cost is not included.

9. **The result file stays readable by the board, with the verdicts inside.**

   `plugins/<plugin>/evals/results/<host>-<time>/aggregate-result.json`:

   ```json
   {
     "schemaVersion": 1, "host": "claude", "runner": "run_eval", "model": null, "reasoningEffort": null,
     "judgeModel": "haiku", "costUsd": 0.42, "partial": false, "partialReason": null,
     "suite": {"plugins": [{"name": "testing"}]},
     "aggregates": {"overallScore": 0.9, "meanDelta": 0.4, "casesTotal": 15},
     "cases": [{
       "name": "write-tests-no-tests-yet", "owner": "testing/write-tests",
       "aggregates": {"score": 1.0, "delta": 1.0},
       "arms": {"with": [{
         "score": 1.0, "error": null, "stopped": null, "isolation": "checked", "seconds": 41.2, "costUsd": 0.03,
         "transcript": "write-tests-no-tests-yet-with-1.jsonl",
         "evidence": "write-tests-no-tests-yet-with-1.evidence.json",
         "graders": [
           {"id": "fires-write-tests", "kind": "code", "type": "tool_used",
            "verdict": {"verdict": "correct", "evidence": "Skill called with {\"skill\": \"testing:write-tests\"}"},
            "error": null, "review": null},
           {"id": "verdict", "kind": "llm",
            "verdict": {"explanation": "…", "verdict": "unknown"}, "error": null,
            "review": {"status": "pending", "human": null}}
         ],
         "pendingReview": ["verdict"]
       }], "without": []}
     }],
     "startedAt": "2026-12-06T10-00-00Z"
   }
   ```

   - **The evidence file** holds what the Review screen shows: the prompt, the reply, the tool calls, the
     diff and the judge prompts and replies. It is saved beside the transcript.
   - **Score:**
     - the weighted share of `correct` among the graders with a settled verdict;
     - settled means a code verdict, an LLM verdict that is not queued and not `unknown`, or a person's
       `correct` or `incorrect`;
     - a `tool_used: Skill` grader counts like any other, so trigger cases have a score. Rejected: the
       `copilot_eval.py` rule that leaves them out, because a trigger case would then have no score at all.
   - **A run is untrusted while** it has an error, a grader error, a pending review, or a grader still
     `unknown`, which includes a person answering `unknown`.
   - **The case:**
     - `score` is the mean of its with-arm run scores;
     - `delta` is that score minus the without arm's mean, as today.
   - **The board.** `build_eval_board.load_results` reads `pendingReview` into a run's `pending` count, and
     `trusted()` also requires it to be 0. The board shows "awaiting review" for such a run.
   - Rejected: a separate review file, because the score and the verdicts would live in two places.

10. **The Review screen in the browser Skill Manager.**
    - **A third tab, "Review",** sits beside Evals and Skills on the page `build_eval_board.py` draws. It shows a
      count of pending graders, in English and Vietnamese like the rest of the page.
    - **The list:** one row per pending grader, newest run first: plugin, case, host, run time, arm and run
      number, grader id and kind.
    - **A row opens a panel with:**
      - the rubric (correct and incorrect text), or the human grader's `question`, or the plain-fact question for
        a Copilot `tool_used` grader;
      - the case's `expected` sentence;
      - the judge's verdict and explanation, when there is one;
      - the prompt, the reply, the tool calls and the diff from the evidence file;
      - a link to the transcript through the existing `transcript_path` rule.
    - **The form:**
      - Correct, Incorrect or Unknown;
      - an explanation, which is required;
      - a reviewer name, which is required. The browser remembers it in `localStorage`, inside `try/catch`.
    - **API, behind the same token and host checks as the rest:**
      - `GET /api/reviews` lists the pending graders with their evidence. Each text is capped at 200,000
        characters, with a note when cut.
      - `POST /api/review` takes `{plugin, stamp, case, arm, run, grader, verdict, explanation, reviewer}`.
    - **What the server checks before it writes:**
      - `plugin` is a listed plugin and `stamp` matches a folder under that plugin's `evals/results/`;
      - the grader is `pending` there;
      - the verdict passes `check_verdict("human", …)`.
    - **How it writes:**
      - it stores the verdict in `review.human` and sets `review.status` to `done`;
      - it removes the grader from `pendingReview` and recomputes the run, case and overall scores;
      - it writes the file under a lock, to a temporary file and then `os.replace`.
      - It refuses a second answer for a grader that is already done.
    - The open page picks up the new score through the existing live-results polling.
    - **Grade-before-reading still holds.** The screen never shows `fixtures/EXPECTED.md`.
    - Rejected: a terminal prompt, per the user; the VS Code extension's own review view, which is plan 34 or
      later. The extension keeps working, and pending runs show there as untrusted.

11. **Skill Manager and the board use the runner and the JSON for migrated plugins.**
    - **Running.** `Manager.run_eval` starts `run_eval.py` as a subprocess through the existing `stream()` for a
      migrated plugin, on either host. Stop terminates it.
      - It passes the case list as repeated `--case` values (an exact name is a valid glob), `--arms`,
        `--model`, `--reasoning-effort` and the cost ceiling.
      - The job snapshot shows `maxCostUsd` for any run that takes a ceiling.
      - Unmigrated plugins keep `claude plugin eval` and `copilot_eval.py`, unchanged.
    - **Catalog.** `build_eval_board.catalog()` takes a migrated plugin's cases from `load_plugin_evals`, in
      the same dict shape it builds today:
      - `name`, `kind`, `description` and `prompt`;
      - `graders`, each with `name`, `type`, `rubric`, and for `tool_used` its `tool`, `match`, `skill`, `min`
        and `max`;
      - `fires`, `quiet` and `skills`.

      An `llm` grader's `rubric` is the two rubric lines joined by a newline, as the native body was.
    - `catalog.json` must come out byte for byte the same after the change. `build_catalog.py --check` proves it.
    - `run_eval.py` prints `transcript file: <path>` lines as `copilot_eval.py` does, so the page and the
      extension list the transcripts.

12. **`testing`'s native files are deleted, and the tools stop expecting them.**
    - Delete `plugins/testing/evals/trigger/` and `plugins/testing/evals/behavior/`: 15 case folders with their
      `prompt.md`, `case.yaml`, `scaffold.sh` and `graders/`.
    - **`tools/build_eval_scaffolds.py`:** remove the three `plugins/testing/...` entries from `SCAFFOLDS`. The
      JSON `situation` is now the only source.
    - **`tools/check_eval_definitions.py`:**
      - remove the native-equality checks (prompt, situation against the scaffold maps, `graders/*.md`) and their
        tests;
      - add one rule instead: a migrated plugin must have no native case folder (`evals/trigger/*/` or
        `evals/behavior/*/`).
      - The next plugin to migrate converts and deletes in the same change.
      - Rejected: keeping the equality checks for later migrations, because no migrated plugin could reach them.
    - **`tools/archive_eval_results.py`:** refuses to archive a run whose result has a non-empty `pendingReview`.
      It names the run and says "pending review". The archive keeps no transcripts, so the evidence would be
      lost.
    - **`tests/test_copilot_eval.py:193`** loads a `testing` native case today. It switches to another
      plugin's behavior case with the same grader shape.
    - `tests/test_eval_scaffolds.py` and `tests/test_eval_frontmatter.py` are adjusted only where they name
      `testing` files.
    - `claude plugin eval plugins/testing` no longer finds cases. The docs say to use `run_eval.py`.

13. **Tests use fake hosts, never a model.**
    - `tests/test_run_eval.py` puts small fake `claude` and `copilot` scripts first on `PATH`. They print canned
      transcripts from `tests/data/run_eval/`.
    - The canned Claude lines follow the `stream-json` shape in Decision 4. The canned Copilot lines are marked
      unverified in a comment.
    - The coder makes no real `claude` or `copilot` call and spends nothing.
    - The planner's review includes one real Claude run, within 3 USD.

14. **Docs.**
    - **`doc/running-evals.md`:**
      - a section "Running a migrated plugin" covering the command, the hosts, isolation, the judge, the cost
        ceiling, the result file, scoring and the Review screen;
      - the "Not yet verified" list updated;
      - the "Native files stay for now" text replaced.
    - **`CONTRIBUTING.md`:** a migrated plugin's evals are edited only in its JSON.
    - **`README.md`:** wherever it says how to run `testing`'s evals.
    - **`CHANGELOG.md`:** under `[Unreleased]`, `Added` for the runner and the Review screen, and `Removed` for
      `testing`'s native files.
    - No plugin version changes, because no skill changes.

## Scope

In:

- `tools/run_eval.py`, and `tests/test_run_eval.py` with `tests/data/run_eval/`.
- `tools/check_eval_definitions.py`: `load_plugin_evals`; the native-equality checks replaced by the
  no-native-folders rule; their tests.
- `tools/build_eval_board.py`:
  - JSON discovery for migrated plugins;
  - `pending` in `load_results` and `trusted`;
  - the Review tab.
- `tools/skill_manager.py`:
  - running a migrated plugin through `run_eval.py`;
  - `GET /api/reviews` and `POST /api/review`;
  - tests in `tests/test_skill_manager.py` and `tests/test_eval_board.py`.
- `tools/build_eval_scaffolds.py` (three entries) and `tools/archive_eval_results.py` (the pending refusal),
  with their tests.
- Deleting `plugins/testing/evals/trigger/` and `plugins/testing/evals/behavior/`.
- The docs in Decision 14.

Out:

- Plan 34: choosing the evals a change affects, and running a case shared by several skills once.
- The other eight plugins, which keep their native files, `claude plugin eval` and `copilot_eval.py`.
- A review view in the VS Code extension, and any change to `extensions/vscode/` beyond what its tests need to
  stay green.
- Choosing which cases are `top` risk; all stay `standard`.
- Code-grading Copilot `tool_used` graders before a real Copilot transcript is checked (Decision 4).
- Any real model call by the coder.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `tools/copilot_eval.py`: Copilot command, `preflight`, `model_flags`, timeout, `regex_holds`, `fact_question`, `result_doc` shape | Keep for unmigrated plugins; `run_eval.py` imports and reuses these functions |
| `tools/skill_manager.py`: `Manager.run_eval` dispatches to `run_copilot` (in-process, asks questions) or `run_claude` (`claude plugin eval`); `stream()`; `transcript_path` allows `plugins/*/evals/results/*/*.md|jsonl` | Add the migrated-plugin branch and the review API; keep the rest |
| `tools/build_eval_board.py`: `catalog()` finds cases by `evals/*/*/prompt.md` (line 129); `load_results`, `trusted`, `result_files`; the page with Evals and Skills tabs | JSON discovery for migrated plugins; `pending`; Review tab |
| `tools/build_catalog.py` builds from `board.catalog()` | Unchanged; output must stay identical |
| `tools/check_eval_definitions.py`: schemas, `check_verdict`, `needs_human`, native-equality checks (lines 478–560) | Add `load_plugin_evals`; replace the equality checks |
| `plugins/testing/evals/{_plugin,debug-failing-test,review-tests,write-tests}/*.json`: 15 cases; graders: 39 `tool_used` (all `tool: Skill`), 5 `regex` over a file, 3 `llm`, 0 `human`; situations: 12 `none`, 3 `fixture` | Read by the runner; unchanged |
| `plugins/testing/evals/trigger/` (12) and `behavior/` (3) native case folders | Remove |
| `tools/build_eval_scaffolds.py` `SCAFFOLDS`: three `testing` entries | Remove those entries; reuse `fixture_files` and `GIT` |
| `claude` 2.1.337: `-p`, `--plugin-dir`, `--output-format stream-json|json`, `--json-schema`, `--max-budget-usd`, `--tools`, `--allowed-tools`, `--permission-mode dontAsk`, `--setting-sources`, `--strict-mcp-config`, `--safe-mode`, `--no-session-persistence`; no turn-limit flag listed | Used as in Decisions 3 and 6 |
| Copilot CLI `--output-format json` is JSONL; GitHub documents tool events (`tool.execution_start`) for the Copilot SDK, not field by field for the CLI | Not verified; Decision 4 |

## Tech stack and constraints

Default: stdlib-only Python 3.13+. The board page stays dependency-free inline JavaScript.

## Acceptance criteria

- [ ] **Claude runs, with fake `claude`.** `run_eval.py plugins/testing --host claude` writes a result file in the
  Decision 9 shape. The checks:
  - the workspaces are built from `situation`: an empty one, and a fixture minus `README.md`;
  - the with arm gets `--plugin-dir` and the without arm does not, with every other flag equal;
  - `tool_used`, `regex` and `file_exists` verdicts are right for both a passing and a failing transcript;
  - the score and delta are right.

  Checked by `python3 tests/test_run_eval.py`.
- [ ] **The judge, with fake `claude`.** A valid reply is stored. These replies become grading errors and never
  `incorrect`: invalid JSON, a missing `explanation`, a verdict outside the enum, a non-zero exit, a timeout.
  `unknown` queues the grader as `pending`. A `top` case queues every `llm` and `human` grader. Checked by
  the same test.
- [ ] **Limits and isolation.** These are each checked by the same test:
  - a run past `timeout_seconds` is an error;
  - a run reaching `max_turns` is stopped and graded with `stopped: "max_turns"`;
  - a without arm whose init lists the plugin's skill is an error;
  - the cost ceiling stops new calls and marks the result partial with `cost_ceiling`;
  - an unmigrated plugin, and a migrated plugin with a definition error, are refused before any call.
- [ ] **Copilot, with fake `copilot`.** The flags match `copilot_eval.copilot_command`. Code graders over files
  are graded. Each `tool_used` grader is queued for review with its plain-fact question. Checked by the same
  test.
- [ ] **Review API.** These are checked by `python3 tests/test_skill_manager.py`:
  - `GET /api/reviews` lists pending graders with their evidence;
  - `POST /api/review` stores a valid human verdict, recomputes the scores and empties `pendingReview`;
  - it refuses: a missing token, an unknown plugin, a `stamp` with `..` or outside `results/`, a grader that is
    not pending, a second answer, an empty explanation, a missing reviewer, and a verdict outside the enum.
- [ ] **Board.** A run with `pendingReview` is not trusted and shows "awaiting review". The Review tab renders
  its rows in both languages. Checked by `python3 tests/test_eval_board.py`.
- [ ] **Catalog unchanged.** `python3 tools/build_catalog.py --check` passes. `git diff origin/main --
  catalog.json extensions/vscode/media/catalog.json` prints nothing.
- [ ] **Native files gone and guarded.**
  - `git ls-files plugins/testing/evals/trigger plugins/testing/evals/behavior` prints nothing.
  - `python3 tools/check_eval_definitions.py` exits 0.
  - A test adds a `prompt.md` case folder to a migrated plugin in a temporary tree and gets exit 1 naming it.
- [ ] **Archive.** `archive_eval_results.py` refuses a run with a pending review and names it. Checked by
  `python3 tests/test_archive_eval_results.py`.
- [ ] **One real run, by the planner during review, within 3 USD in total** (the user's ceiling, 2026-12-06).
  The planner runs `python3 tools/run_eval.py plugins/testing --host claude --max-cost-usd 3 --case
  write-tests-no-tests-yet --case debug-failing-test-blames-the-test`, both arms, on the user's Claude Code
  sign-in. It confirms:
  - the stream-json reader finds the Skill call;
  - the init check gives `checked`, or `unverified` with the reason recorded;
  - the judge returns a schema-valid verdict;
  - the result opens on the Review screen;
  - the cost stays under the ceiling.

  A failure here is a gap for the coder, not a reason to change a Decision without the user.
- [ ] **The repository's required checks pass:**
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/build_eval_scaffolds.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - `python3 tools/build_catalog.py --check`
  - `python3 tools/check_eval_definitions.py`
  - `for t in tests/test_*.py; do python3 "$t" || break; done`
  - `node --test extensions/vscode/test/ site/test/`

## Risks

| Risk | How it is handled |
| --- | --- |
| The installed `testing` plugin leaks into the without arm, so the delta lies | `--setting-sources project,local`, plus the init check that errors when the without arm loads its skills (Decision 3) |
| The user's own `~/.claude/CLAUDE.md` still loads in both arms | Both arms see the same memory, so the delta is fair. Noted in the docs |
| Claude's stream-json shape differs from Decision 4 | Fake-host tests pin the shape; the planner's real run checks it before the PR opens |
| A wrong Copilot tool-name guess passes "must not fire" graders | No guessing: Copilot `tool_used` goes to a person until a real transcript fixes the map (Decision 4) |
| The judge is wrong or overconfident | The judge sees only the evidence and must say `unknown` when unsure; `top` cases always go to a person; its explanation is stored for review |
| Cost runs away | One ceiling per invocation covering agent and judge, passed down as `--max-budget-usd`; Skill Manager caps it at 50 |
| Evidence lost before a person decides | Results stay in `results/`; archiving refuses pending runs; the score stays untrusted until decided |
| A review request edits the wrong file | The server builds the path from a listed plugin and a validated stamp, accepts only a pending grader, writes atomically under a lock |
| The catalog or extension changes by accident | `catalog.json` must be byte-identical; Node tests must stay green |
| A large page or a large diff | Evidence texts are capped (40,000 characters for the judge, 200,000 for the screen), with a note when cut |
| Another branch merges first | Rebase on the latest `main` before pushing |

## Open questions

None. Settled by the user on 2026-12-06:

1. No real Copilot transcript is supplied, so Copilot `tool_used` graders go to the Review screen (Decision 4).
2. The planner's real run during review is capped at 3 USD in total.
