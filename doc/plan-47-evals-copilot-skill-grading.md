# Plan 47 — Grade Copilot skill calls by code, not by a person

Status: implemented
Date: 2026-12-11
Branch: `fix/evals-copilot-skill-grading`
Baseline: `main` at `f40475de487c835d4f607b2e636c74b684e20b4b`
Target: `tools/run_eval.py`, `tests/test_run_eval.py`, `tests/data/run_eval/`, `doc/running-evals.md`, `CHANGELOG.md`
Coder: sonnet — small reader and grading change with a trust gate and tests; some judgment left to the coder

## Goal

On `--host copilot`, every `tool_used` grader whose `tool` is `Skill` (132 of the 155 `tool_used` graders; every
trigger case has them) is graded by script from Copilot's own tool events, the same way the Claude host grades
them. Today all of them go to a person (`grade_run`, branch `copilot and grader["type"] == "tool_used"`), so a
Copilot trigger run gives no score until someone opens the Review tab. The user asked for this on 2026-12-11
("vậy có thể check bằng code mà") after a Copilot trigger case looked like a broken run.

## Evidence (real Copilot CLI 1.0.112 runs on the user's Windows machine, 2026-12-11)

- Copilot triggers a skill by calling a tool named `skill`. A run forced with "Use the /write-tests skill…"
  wrote:
  `{"type":"tool.execution_start","data":{"toolCallId":"toolu_…","toolName":"skill","arguments":{"skill":"write-tests"},"turnId":"0","model":"claude-haiku-5.5"},…}`
  It wrote no `skill.invoked` event (that event is documented for the Copilot SDK, not seen in the CLI).
- Other tools use the same event: `"toolName":"view","arguments":{"path":…}`, `glob`. `assistant.message` carries
  `data.content` and `data.toolRequests[]`; `session.start` carries `data.producer: "copilot-agent"` and
  `data.copilotVersion`.
- With `COPILOT_PLUGIN_DIR_ONLY=true` and `--plugin-dir plugins/testing`, Copilot listed `write-tests`,
  `review-tests` and `debug-failing-test` as usable skills. In the eval run of `write-tests-low-coverage` (with
  arm) the transcript had 0 `skill` calls: the agent saw the skill and did not choose it, so a FAIL for
  `fires-write-tests` there is a true result, not a runner bug.
- `read_copilot` already turns every `tool.execution_start` into `{"tool": data.toolName, "input":
  data.arguments}`. Only the name differs from Claude's (`skill` vs `Skill`), and `grade_run` never uses the calls.

## Decisions

1. **Only `tool: Skill` graders move to code on Copilot.** `Bash` (16), `Edit` (5) and `Write` (2) graders stay
   queued for a person with today's question and hints.
   - Rejected: mapping every Claude tool name to a Copilot one now, because only the `skill` tool's shape is
     checked against a real transcript, and a wrong map would give confident wrong verdicts.
2. **A Copilot `skill` call counts as a `Skill` call.** `read_copilot` records a `tool.execution_start` whose
   `toolName` is `skill` as `{"tool": "Skill", "input": data.arguments}`. `grade_tool_used` and every grader's
   existing `input_match` (`"skill"\s*:\s*"(?:[\w-]+:)?<name>"`, matched against `json.dumps(input)`) then work
   unchanged. Other tool names are kept as Copilot writes them.
   - Changed after review (user, 2026-12-11, on the PR's Codex finding): a `skill.invoked` event (`data.name`,
     optional `data.pluginName`) is also recorded as a `Skill` call (`<pluginName>:<name>`), unless a `skill` tool
     call for the same skill is already in the transcript, so each skill counts once. Copilot CLI 1.0.112 does not
     write it; this keeps code grading right if a later version does. Rejected then: gating on a known
     `copilotVersion`, because every new Copilot release would send all Skill graders back to a person.
   - Rejected: reading `assistant.tool_call_delta`, because those are streamed fragments of the input; the whole
     call is in `tool.execution_start`.
   - Rejected: counting a read of `SKILL.md` with `view` as a skill call, because that is not how the host
     triggers a skill, and the Claude host counts only its Skill tool.
3. **Code grading needs a transcript the reader recognizes; otherwise the grader goes to a person as today.**
   A transcript is recognized when it holds a `session.start` event with `data.producer == "copilot-agent"` and at
   least one `assistant.message` event. A run whose log is empty, not JSON, or lacks either keeps today's review
   path, and the console line and evidence say why ("Copilot's transcript was not recognized").
   - Rejected: grading every run by script, because a future format change would then turn every "must call"
     grader into a silent false failure.
4. **The evidence says where the verdict came from.** The grader's evidence names the matching `skill` calls (as
   `grade_tool_used` already does). The run's record and evidence file get `"skillCallsVerified": true|false`
   (Decision 3's gate) and `"copilotVersion"` from `session.start`; `toolCallsVerified` stays `false`, because the
   other tools are still unverified.
5. **The canned Copilot transcript in tests is built from the real lines above.** `tests/data/run_eval/copilot-run.jsonl`
   holds a `session.start`, a `tool.execution_start` for `skill` with `{"skill": "write-tests"}`, and an
   `assistant.message`, in the real field names, with local paths replaced by placeholders. Add one transcript
   that is recognized but has no `skill` call, and one that is not recognized.
   - Rejected: keeping the hand-written lines, because only real field names show the reader matches Copilot.

## Scope

In:

- `tools/run_eval.py`: `read_copilot` (name mapping, recognized flag, version), `run_copilot_agent` record,
  `grade_run` (Skill graders by code on Copilot behind the gate), the module docstring sentence on Copilot
  `tool_used` graders.
- `tests/test_run_eval.py` and `tests/data/run_eval/` (the three transcripts of Decision 5).
- `doc/running-evals.md` (the `tool_used` row and the Copilot host row), `CHANGELOG.md` under Unreleased/Changed.

Out:

- `Bash`, `Edit`, `Write` graders on Copilot (Decision 1).
- `tools/skill_manager.py` Review screen: it shows only pending graders, so fewer appear. No change.
- Re-grading old results in `evals/results/` or the archive.
- The workspace build: a trigger case's empty workspace (`situation: none`) is by design.
- Copilot skills from outside the plugin (`microsoft-foundry`, `customize-cloud-agent`, `github-pr-media`,
  `pr-stack` were listed even with `COPILOT_PLUGIN_DIR_ONLY=true`) and the user's machine having a git repository
  at `C:\` (Copilot reported `gitRoot: "C:\\"`). Both touch isolation, not grading; recorded for a later plan.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `tools/run_eval.py` `read_copilot` (reads `tool…start` events) | change: `skill` becomes `Skill`; return recognized flag and `copilotVersion` |
| `tools/run_eval.py` `run_copilot_agent` record (`toolCallsVerified: False`) | change: add `skillCallsVerified`, `copilotVersion` |
| `tools/run_eval.py` `grade_run` Copilot `tool_used` branch | change: Skill graders go to `grade_code` when recognized |
| `tools/run_eval.py` `grade_tool_used`, `skill_of`, `fact_question`, `hints` | keep |
| `tests/data/run_eval/copilot-run.jsonl` (hand-written) | replace with real field names (Decision 5) |
| `tests/test_run_eval.py` `test_the_copilot_reader_returns_a_reply_and_unverified_tool_events` | change to the new shape |

## Tech stack and constraints

Default (stdlib-only Python 3.12+, tests with `unittest`, no model is called in tests).

## Acceptance criteria

- [ ] A Copilot run whose transcript has a `skill` call for `write-tests` grades `fires-write-tests`,
  `quiet-debug-failing-test` and `quiet-review-tests` as correct, with nothing pending — checked by a new test in
  `tests/test_run_eval.py` that runs the fake `copilot` on a trigger case.
- [ ] A recognized transcript with no `skill` call grades `fires-…` as incorrect (failure case).
- [ ] A transcript with a `skill` call for a sibling grades that `quiet-…` grader as incorrect (failure case).
- [ ] An unrecognized transcript (empty, or no `session.start`/`assistant.message`) leaves every Skill grader
  pending, as today (failure case).
- [ ] A Copilot `Bash` grader is still queued for a person.
- [ ] The Claude host's grading is unchanged — checked by the existing Claude tests passing.
- [ ] `python3 -m unittest tests/test_run_eval.py` and `python3 tools/validate.py` pass.
- [ ] The required checks of `.github/skills/skills-verification-kit/SKILL.md` pass on Python 3.12 and 3.13; any
  row that cannot run here is reported by name before a push.
- [ ] On the user's Windows machine, `python3 tools/run_eval.py plugins/testing --host copilot --case
  write-tests-low-coverage --arms with --max-cost-usd 1` prints a pass or FAIL verdict for `fires-write-tests`
  instead of "queued for review" (run by the user; it bills their Copilot plan).

## Risks

| Risk | How it is handled |
| --- | --- |
| A later Copilot version renames the `skill` tool or its argument | Decision 3 gate plus `copilotVersion` in evidence; a FAIL streak on every Copilot trigger case is visible on the board |
| Copilot changes its event format | Decision 3: unrecognized logs fall back to a person, never to a false fail |
| A same-named skill from outside the plugin fires on the without arm | Out of scope here; the call's `arguments` are kept in evidence so a person can see it |
| Real transcript lines hold the user's local paths | Decision 5: paths replaced with placeholders |

## Open questions

None. (The event shape and plugin loading were confirmed from the user's real runs; see Evidence.)
