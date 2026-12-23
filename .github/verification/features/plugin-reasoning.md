# Plugin: reasoning

The `reasoning` plugin: `design-solution` (advice and comparison in the conversation), `write-plan` (a plan on its own branch, without code changes) and `coder-handoff` (dispatch an approved plan to a coder subagent, review the branch, open the pull request). It has no script of its own; its skills are text, held to their rules by tests in `tests/`.

## Sub-features
- design-solution: answers a design or comparison question in the conversation and changes no file.
- write-plan: writes a plan from the bundled template to a file on a new branch, commits and pushes it after confirming, and revises it until approved.
- coder-handoff: pushes `Status: approved`, dispatches the plan to a subagent on a model of the tier the plan names (middle by default), reviews the branch against the acceptance criteria, opens the pull request, and merges only when asked.

- tiers, not models: the plan's `Coder:` line gives the small, middle or strong tier; `Decisions` stays binding and `Approach (open)` may be left with a logged reason.
- with `.livingprocess/config.json`: cards hold results and limits, a part may need no card, a card held twice goes over with its failed rows, the coder keeps a log, one fix run follows the final judge, and the pull request then opens in both modes.

## How to get to it (user POV)
- Install with `<host> plugin install reasoning@<marketplace>`, then ask for a design, ask to save a plan, or say the plan is approved and to hand it to the coder.

## Driving it
- There is nothing to run. `$V check validate-py312 validate-py313` proves the skills' structure (frontmatter, links, the "When not to use" section, the line budget).
- The behavior is measured by `plugins/reasoning/evals/`, which is never run here without the user's agreement for that run and a named cost ceiling.

## Expected behavior
- Every skill of the plugin passes the structural validator, and the plugin's two manifests are identical. [confirmed: test tests/test_claude_manifest.py::ClaudeManifest.test_every_real_plugin_has_the_copy]
- The plugin lists its three skills in `plugin.json` `skills`, so they install. [confirmed: spec CONTRIBUTING.md#anatomy-of-a-plugin]

- No skill, template or README of the plugin names a model. [confirmed: test tests/test_living_process_sheet.py::OutcomeCardTests.test_plan_and_handoff_name_no_model]
- The lighter rules of `coder-handoff` are the same as the conductor's. [confirmed: test tests/test_living_process_sheet.py::OutcomeCardTests.test_texts_say_the_same]

## Suspected bugs
- None found.

## Open questions
- None.

## Gotchas
- The plan-handoff flow this repository itself uses is written in `AGENTS.md` under "Plan and Implement"; a change to a `reasoning` skill that changes that flow also changes that rule, and the reverse.
- The skills drive git and a pull request on the user's behalf; nothing in this skill's CLI exercises them.
