# Plugin: reasoning

The `reasoning` plugin: `design-solution` (advice and comparison in the conversation), `write-plan` (a plan on its own branch, without code changes) and `coder-handoff` (dispatch an approved plan to a coder subagent, review the branch, open the pull request). It has no script and no test of its own; its skills are text.

## Sub-features
- design-solution: answers a design or comparison question in the conversation and changes no file.
- write-plan: writes a plan from the bundled template to a file on a new branch, commits and pushes it after confirming, and revises it until approved.
- coder-handoff: pushes `Status: approved`, dispatches the plan to a subagent on a lower-tier model, reviews the branch against the acceptance criteria, opens the pull request, and merges only when asked.

## How to get to it (user POV)
- Install with `<host> plugin install reasoning@<marketplace>`, then ask for a design, ask to save a plan, or say the plan is approved and to hand it to the coder.

## Driving it
- There is nothing to run. `$V check validate-py312 validate-py313` proves the skills' structure (frontmatter, links, the "When not to use" section, the line budget).
- The behavior is measured by `plugins/reasoning/evals/`, which is never run here without the user's agreement for that run and a named cost ceiling.

## Expected behavior
- Every skill of the plugin passes the structural validator, and the plugin's two manifests are identical. [confirmed: test tests/test_claude_manifest.py::ClaudeManifest.test_every_real_plugin_has_the_copy]
- The plugin lists its three skills in `plugin.json` `skills`, so they install. [confirmed: spec CONTRIBUTING.md#anatomy-of-a-plugin]

## Suspected bugs
- None found.

## Open questions
- None.

## Gotchas
- The plan-handoff flow this repository itself uses is written in `AGENTS.md` under "Plan and Implement"; a change to a `reasoning` skill that changes that flow also changes that rule, and the reverse.
- The skills drive git and a pull request on the user's behalf; nothing in this skill's CLI exercises them.
