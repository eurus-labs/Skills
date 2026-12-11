# Plan 47 — Grade Copilot skill calls by code, not by a person

Status: draft
Date: 2026-12-11
Branch: `fix/evals-copilot-skill-grading`
Baseline: `main` at `f40475de487c835d4f607b2e636c74b684e20b4b`
Target: `tools/run_eval.py`, `tests/test_run_eval.py`, `tests/data/run_eval/`, `doc/running-evals.md`, `CHANGELOG.md`
Coder: sonnet — new reader logic plus a trust gate and tests; small change, some judgment left to the coder

## Goal

On `--host copilot`, every `tool_used` grader whose `tool` is `Skill` (132 of the 155 `tool_used` graders; every
trigger case has them) is graded by script from Copilot's own skill events, the same way the Claude host grades
them. Today all of them go to a person (`grade_run`, branch `copilot and grader["type"] == "tool_used"`), so a
Copilot trigger run gives no score until someone opens the Review tab. The user asked for this on 2026-12-11
("vậy có thể check bằng code mà") after a Copilot trigger case looked like a broken run.

## Decisions

1. **Only `tool: Skill` graders move to code on Copilot.** `Bash` (16), `Edit` (5) and `Write` (2) graders stay
   queued for a person with today's question and hints.
   - Rejected: mapping every Claude tool name to a Copilot one now, because Copilot's names for its shell and file
     tools are not checked against a real transcript, and a wrong map would give confident wrong verdicts.
2. **A skill call is Copilot's `skill` tool.** A real Copilot CLI 1.0.112 run forced to use `/write-tests`
   (2026-12-11) streamed `assistant.tool_call_delta` events with `toolName: "skill"` and input `{"skill": "wri…`.
   So Copilot triggers a skill by calling a tool named `skill` whose `skill` argument is the skill name, like
   Claude's `Skill` tool. `read_copilot` already turns each `tool.execution_start` into a call
   `{"tool": data.toolName, "input": data.arguments}`; the change is that a call to `skill` is recorded as tool
   `Skill`, so `grade_tool_used` and every grader's existing `input_match` work unchanged (they already accept an
   optional `<plugin>:` prefix). A `skill.invoked` event (documented for the Copilot SDK: `name`, `path`, optional
   `pluginName`) is also read as a `Skill` call when present. Calls are de-duplicated by `toolCallId` (or by
   name within one turn for `skill.invoked`), so one skill use counts once. The `tool.execution_start` line of
   the skill call is confirmed before coding (Open question 1).
   - Rejected: reading the streamed `assistant.tool_call_delta` pieces, because they are fragments of the input
     and the complete call is in `tool.execution_start`.
   - Rejected: counting a read of `SKILL.md` with the file tool as a skill call, because that is not how the host
     triggers a skill, and the Claude host counts only the Skill tool.
3. **Code grading needs a transcript the reader recognizes; otherwise the grader goes to a person as today.**
   A transcript is recognized when `read_copilot` parses at least one `assistant.message` event from it (the
   stream is the JSON shape the reader knows). A run whose log is empty, not JSON, or has no such event keeps
   today's review path, and the evidence says why ("Copilot's transcript was not recognized").
   - Rejected: grading every run by script, because a format change would then turn every "must call" grader
     into a silent false failure.
4. **The evidence says the verdict came from Copilot's skill events.** The grader's evidence names the matching
   `skill` calls (as `grade_tool_used` already does for Claude calls). The run's evidence file gets
   `"skillCallsVerified": true` when Decision 3's gate held; `toolCallsVerified` stays `false`, because the other
   tool events are still unverified.
5. **The canned Copilot transcript in tests becomes the real shape.** `tests/data/run_eval/copilot-run.jsonl` is
   rebuilt from the user's real transcript (trimmed, local paths replaced with placeholders), not from a guess.
   - Rejected: keeping the hand-written canned lines, because only a fixture taken from a real run shows the
     reader matches Copilot.

## Scope

In:

- `tools/run_eval.py`: `read_copilot` (skill events, recognized flag), `grade_run` (Skill graders by code on
  Copilot behind the gate), the module docstring sentence on Copilot `tool_used` graders.
- `tests/test_run_eval.py` and `tests/data/run_eval/copilot-run.jsonl` (plus one unrecognized-log fixture).
- `doc/running-evals.md` (the `tool_used` row and the Copilot host row), `CHANGELOG.md` under Unreleased/Changed.

Out:

- `Bash`, `Edit`, `Write` graders on Copilot (Decision 1).
- `tools/skill_manager.py` Review screen: it already shows only pending graders, so fewer appear. No change.
- Re-grading old results in `evals/results/` or the archive.
- Any change to how the workspace is built: a trigger case's empty workspace (`situation: none`) is by design.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `tools/run_eval.py` `read_copilot` (reads `tool…start` events) | change: `skill` becomes `Skill`; add `skill.invoked`; de-duplicate; return whether the stream was recognized |
| `tools/run_eval.py` `run_copilot_agent` record (`toolCallsVerified: False`) | change: add `skillCallsVerified` |
| `tools/run_eval.py` `grade_run` Copilot `tool_used` branch | change: Skill graders go to `grade_code` when recognized |
| `tools/run_eval.py` `grade_tool_used`, `skill_of`, `fact_question`, `hints` | keep |
| `tests/data/run_eval/copilot-run.jsonl` (guessed shape) | replace with the real shape |
| `tests/test_run_eval.py` `test_the_copilot_reader_returns_a_reply_and_unverified_tool_events` | change to the new shape |

## Tech stack and constraints

Default (stdlib-only Python 3.12+, tests with `unittest`, no model is called in tests).

## Acceptance criteria

- [ ] A Copilot run whose transcript has a `skill` call for `write-tests` grades `fires-write-tests` as correct and
  `quiet-debug-failing-test` / `quiet-review-tests` as correct, with nothing pending — checked by a new test in
  `tests/test_run_eval.py` that runs the fake `copilot` on the trigger case.
- [ ] A recognized transcript with no `skill` call grades `fires-…` as incorrect (failure case).
- [ ] A transcript with a `skill` call for a sibling grades that `quiet-…` grader as incorrect (failure case).
- [ ] An unrecognized transcript (empty, or no `assistant.message`) leaves every Skill grader pending, as today.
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
| The `skill` call's `arguments` in `tool.execution_start` are not `{"skill": "<name>"}` | Open question 1: confirmed from the forced run before coding |
| Copilot changes its event format later | Decision 3: unrecognized logs fall back to a person, never to a false fail |
| A skill of the same name from outside the plugin copy fires on the without arm | `COPILOT_PLUGIN_DIR_ONLY=true` is already set; the evidence names `pluginName`/`path` so a person can see it |
| The real transcript holds the user's local paths | Decision 5: paths replaced with placeholders before it is committed |

## Open questions

1. **What does a real Copilot transcript show for a skill call?** Asked of the user on 2026-12-11 (the
   `write-tests-low-coverage-with-1.jsonl` of their run). If it shows `skill.invoked`, Decision 2 stands. If it
   shows only another shape (for example a `tool.execution_start` with a tool named `skill`), Decision 2 is
   rewritten to that shape before the plan is approved. If it shows no skill event at all, this plan stops and the
   planner reports back.
   - Seen so far (an excerpt the user pasted, Copilot CLI with `claude-haiku-5.5`): `assistant.message` carries
     `data.content` and `data.toolRequests[]` (`toolCallId`, `name`, `arguments`), e.g. `name: "glob"`;
     `tool.execution_complete` carries `toolCallId`, `success`, `result`, `toolTelemetry`; also
     `assistant.message_delta`, `assistant.reasoning`, `assistant.reasoning_delta`. The excerpt has no skill event:
     in that run the agent listed the plugin copy by hand with `view` and `glob` and did not seem to use a skill.
     A forced `/write-tests` run then streamed `assistant.tool_call_delta` with `toolName: "skill"`. Still
     needed: that run's `tool.execution_start` line for `skill` (its `arguments`), and whether `skill.invoked`
     appears.
2. **Did Copilot load the plugin's skills at all in that run?** If the transcript has no sign of the plugin being
   loaded, a missing skill call may mean "not loaded" rather than "not chosen". That would be a separate bug in
   how the runner passes `--plugin-dir`, and grading by code would then report a false FAIL for it.
   - Answered 2026-12-11: yes. With `COPILOT_PLUGIN_DIR_ONLY=true` and `--plugin-dir plugins/testing`, Copilot
     CLI 1.0.112 listed `write-tests`, `review-tests` and `debug-failing-test` (plus `microsoft-foundry`,
     `customize-cloud-agent`, `github-pr-media`, `pr-stack`, which are not from this plugin). So the run above saw
     the skill and did not choose it: a FAIL for `fires-write-tests` there is a true result.
