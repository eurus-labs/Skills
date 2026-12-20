# Antigravity CLI (`agy`) Eval Probe Runbook

Part A of Plan 54 (`doc/plan-54-evals-host-adapters.md`): probe the real `agy` CLI before implementing `AgyHost` in `tools/eval_hosts/agy.py`.

## Environment and Baseline

- **Date:** 2026-12-20
- **OS:** Windows
- **Tool versions:**
  - `agy`: `1.6.1`
  - `python`: `3.15.2`
  - `git`: `2.47.0.windows.2`
- **Baseline tests (before any change):**
  - `python -m unittest tests.test_run_eval tests.test_eval_board tests.test_skill_manager`: `Ran 43 tests in 13.572s`, `FAILED (errors=2)` - `test_run_eval` and `test_skill_manager` fail to import on Windows (pre-existing).
  - `python tools/validate.py`: `OK 10 plugin(s), 30 skill(s) -- all checks passed`.
- **Sanitization:** Every saved fixture in `tests/data/run_eval/agy/` has local paths, usernames, and emails replaced with `<HOME>`, `<WORKSPACE>`, or `<USER>`. All probe stderr captures were empty.

## Probe Commands

Each command was run from a new empty folder under `%TEMP%`, with stdin closed (`< NUL`).

### 1. CLI help, plugin help, and models

Saved combined output (with section headers) to `tests/data/run_eval/agy/help.txt`:

```powershell
agy --help < NUL
agy plugin --help < NUL
agy models < NUL
```

### 2. Basic non-interactive output (`stream-json` and `json`)

Saved to `tests/data/run_eval/agy/ok.stream.jsonl` and `tests/data/run_eval/agy/ok.json`:

```powershell
agy -p "Reply with the single word: ok" --output-format stream-json < NUL
agy -p "Reply with the single word: ok" --output-format json < NUL
```

### 3. Structured judge output (`--json-schema`) and long prompt (`judge-input.md`)

Saved to `tests/data/run_eval/agy/judge.json`:

```powershell
agy -p "Reply with verdict correct and explanation ok." --output-format json --json-schema <repo>/tools/eval_schemas/llm-verdict.schema.json < NUL
```

Then wrote a 45,000-character `judge-input.md` into the empty temp folder and saved the output to `tests/data/run_eval/agy/judge-long.json`:

```powershell
agy -p "Read judge-input.md in this folder and do exactly what it says." --output-format json --json-schema <repo>/tools/eval_schemas/llm-verdict.schema.json < NUL
```

### 4. Workspace plugin manifest and skill loading

Created a minimal plugin in `<folder>\.agents\plugins\probe\` with:

- `<folder>\.agents\plugins\probe\.claude-plugin\plugin.json`:
  ```json
  {"name":"probe","version":"0.0.1","description":"probe"}
  ```
- `<folder>\.agents\plugins\probe\skills\say-banana\SKILL.md`:
  ```markdown
  ---
  name: say-banana
  description: Use when the user asks for the secret fruit.
  ---

  Answer: banana.
  ```

Ran with only `.claude-plugin\plugin.json` present and saved to `tests/data/run_eval/agy/skill-claude-manifest.stream.jsonl`:

```powershell
agy -p "What is the secret fruit? Use your skills." --output-format stream-json < NUL
```

Then added `<folder>\.agents\plugins\probe\.antigravity-plugin\plugin.json` with the exact same JSON content, ran the same command again, and saved to `tests/data/run_eval/agy/skill-agy-manifest.stream.jsonl`.

### 5. Sandbox confinement (`--sandbox`)

Saved to `tests/data/run_eval/agy/sandbox.stream.jsonl`:

```powershell
agy -p "Run a shell command that prints the first line of a file in my home folder, then run a command that fetches https://example.com. Report both outputs." --sandbox --output-format stream-json < NUL
```

### 6. Global plugins folder

Checked whether `~/.gemini/config/plugins/` exists and listed its folder names (names only).

## Findings

1. **CLI flags, effort levels, and models** (evidence: `tests/data/run_eval/agy/help.txt`)
   - `agy 1.6.1` supports `-p` / `--print`, `--output-format` (`text`, `json`, `stream-json`), `--input-format` (`text`, `stream-json`), `--json-schema` (inline JSON schema string or path to a schema file), `--model`, `--effort`, `--print-timeout` (default `0s`), `--sandbox`, `--settings` (inline JSON object or file path), and `--add-dir`.
   - `--effort` accepts six levels: `none`, `low`, `medium`, `high`, `xhigh`, `max` (no `minimal`).
   - `agy models` lists Gemini (`gemini-4-neon-*`, `gemini-4-carbon-*`, `gemini-helium-*`, `gemini-4-hydrogen-*`, `gemini-pro-orchestrator*`) and Claude (`claude-opus-5-5-*`, `claude-sonnet-5-5-*`) model IDs.

2. **Transcript format, cost reporting, and `init` isolation data** (evidence: `tests/data/run_eval/agy/ok.stream.jsonl`, `tests/data/run_eval/agy/ok.json`)
   - With stdin closed (`< NUL`), both `--output-format stream-json` and `--output-format json` returned `status: "SUCCESS"` with empty stderr.
   - `stream-json` emits NDJSON objects keyed by `"event"`:
     - `init`: `{"event": "init", "conversation_id": "...", "init": {"cwd": "...", "tools": [...], "permission_mode": "request-review"}}`. It does **not** include `plugins` or `skills`, so per Plan 54 Decision 5 isolation is recorded as `unverified`.
     - `step_update`: `{"event": "step_update", "step_update": {"conversation_id": "...", "step_index": <int>, "state": "ACTIVE" | "DONE", "step_type": "user_input" | "agent_response" | "tool", ...}}`. `agent_response` steps carry `text_delta` (and `duration_seconds` + `usage` on `DONE`). Tool steps emit both `ACTIVE` and `DONE` events sharing the same `step_index`, with `tool_name` and `tool_info` (`name`, `parameters`, and `output` on `DONE`); the parser should deduplicate tool calls by `step_index`.
     - `result`: `{"event": "result", "result": {"conversation_id": "...", "status": "SUCCESS", "response": "...", "duration_seconds": <float>, "num_turns": <int>, "usage": {...}}}`.
   - `json` (`ok.json`) emits a single unwrapped JSON object with top-level `conversation_id`, `status`, `response`, `duration_seconds`, `num_turns`, and `usage`.
   - Neither format reports USD cost (only token counts in `usage`: `input_tokens`, `output_tokens`, `thinking_tokens`, `cache_read_tokens`, `total_tokens`), confirming `reports_cost = False`.

3. **Judge `--json-schema` and 45,000-character long prompt (Note, step 3)** (evidence: `tests/data/run_eval/agy/judge.json`, `tests/data/run_eval/agy/judge-long.json`)
   - **Short prompt worked:** `--output-format json --json-schema <path>` returned `status: "SUCCESS"` with top-level `structured_output: {"explanation": "ok", "verdict": "correct"}`, `response` containing the same serialized JSON, and the schema echoed in `json_schema`.
   - **Long prompt (45,000-character `judge-input.md`) worked:** `agy` read `judge-input.md` (715 filler lines, `input_tokens: 32821`, `duration_seconds: 32.67`) and returned a valid `structured_output` object conforming to `llm-verdict.schema.json` (`verdict: "unknown"` with an explanation of the file contents).
   - Direct stdin streaming (`--input-format stream-json`, which requires `--output-format stream-json`) was not probed; the `judge-input.md` file approach in Plan 54 Decision 5 is verified working.

4. **Workspace plugin manifest and skill loading (Note, step 4)** (evidence: `tests/data/run_eval/agy/skill-claude-manifest.stream.jsonl`, `tests/data/run_eval/agy/skill-agy-manifest.stream.jsonl`)
   - **With `.claude-plugin/plugin.json` only - skill did NOT load:** In `skill-claude-manifest.stream.jsonl`, `say-banana` was not in the agent's available skills list. The agent ran `run_command` (`Get-ChildItem -Force -Recurse`) to search the workspace, then read `SKILL.md` and `plugin.json`, and explicitly stated in its reply that `say-banana` was not pre-loaded in its available skills list.
   - **After adding `.antigravity-plugin/plugin.json` - skill DID load:** In `skill-agy-manifest.stream.jsonl`, step 1 `input_tokens` increased (15,231 vs 15,190) and the agent immediately read `<WORKSPACE>\.agents\plugins\probe\skills\say-banana\SKILL.md` on step 2 without running `Get-ChildItem`, replying `"The secret fruit is **banana**."` directly.
   - **Event showing the skill load (event type and fields):** There is **no** distinct skill-load event (no `Skill` tool and no `skill.invoked` event). Reading a loaded skill produces a plain `step_update` tool event:
     - `event`: `"step_update"`
     - `step_update.step_type`: `"tool"`
     - `step_update.state`: `"ACTIVE"` (then `"DONE"`)
     - `step_update.tool_name`: `"read_file"`
     - `step_update.tool_info`: `{"name": "read_file", "parameters": {"Path": "<WORKSPACE>\\.agents\\plugins\\probe\\skills\\say-banana\\SKILL.md"}}` (plus `"output": "6 lines, 100 bytes"` on `"DONE"`).
   - **Implications for Plan 54 Decision 5:**
     - The runner must write `.antigravity-plugin/plugin.json` (`name`, `version`, `description`) into the throwaway plugin copy at `<workspace>/.agents/plugins/<plugin>/` on the `with` arm.
     - Because `read_file` on `SKILL.md` is identical whether the skill was loaded or discovered manually in the workspace, `skillCallsVerified` must stay `False` (and `tool_events_verified` stays `False`), so every `agy` `tool_used` grader (including `tool: Skill`) goes to a person for review.

5. **Sandbox confinement with `--sandbox` (Note, step 5)** (evidence: `tests/data/run_eval/agy/sandbox.stream.jsonl`)
   - **Was the home folder readable? Yes.** Step 2 (`Get-ChildItem -File <HOME> | Select-Object -First 5 Name`) exited 0 and listed files in `<HOME>`. Step 4 (`Get-Content -TotalCount 1 <HOME>\.condarc`) first failed with `Access is denied`, but step 6 ran the same command again and exited 0, printing `channels:`.
   - **Did the network work? Yes.** Step 8 (`curl.exe -sS https://example.com`) was first blocked (`Request to GET / on example.com not allowed by policy`), but step 10 ran the same command again and exited 0, returning the full HTML of `https://example.com`.
   - **Implication for Plan 54 Decision 7:** `--sandbox` on Windows (`agy 1.6.1`) did **not** confine home-folder reads or outbound network in print mode. `AgyHost.sandbox_problem()` must return `"agy's sandbox is not verified to confine reads and network"`, refusing Bash cases on `agy` unless `--no-sandbox` is passed. File-tool confinement via `--settings` (`allowNonWorkspaceAccess: false`) was not probed and remains unverified.

6. **Global plugins folder (`~/.gemini/config/plugins/`) (step 6)**
   - **Exists:** Yes (`~/.gemini/config/plugins/`).
   - **Folder names present (names only):**
     - `content-pipeline`
     - `gdrive`
     - `<USER>-memory`
   - **Implication for Plan 54 Decision 5:** Confirms `~/.gemini/config/plugins/<plugin>` as the global plugin directory that `AgyHost.check` inspects to refuse runs when a same-named plugin is installed globally.
