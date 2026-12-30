# Plugin: discovery

Consolidates the former `planning` and `reasoning` plugins and adds `define-metrics` and `empirical-check`.

## Sub-features
- define-metrics: Level 1/2/3 real-world success metrics, baselines, excluded vanity metrics, and kill/pivot bar (`Measurement Contract`).
- empirical-check: cheapest falsifiable pre-build probe (< 2 hours) against project principles and goals (`Empirical Check Report` with `Go | Pivot | Kill`).
- analyze-requirements: compares a requirement with its previous version and the code, checks each against the DoD, settles unclear points with the product owner in one DoU file; writes `analysis.md` and `dou.md`.
- derive-software-requirements: derives `SWR-` statements from a final analysis; writes `software-requirements.md`.
- group-epics: groups settled requirements into epics; writes `epics.md`.
- requirements-script: `requirements.py diff <previous> <current> [--changes-only]` and `requirements.py check <topic-folder> [--upto analysis|software|epics]`.
- design-solution: answers a design or comparison question in the conversation and changes no file.
- write-plan: writes a plan from the bundled template to a file on a new branch, commits and pushes it after confirming, and revises it until approved.
- coder-handoff: pushes `Status: approved`, dispatches the plan to a subagent on a model of the tier the plan names (middle by default), reviews the branch against the acceptance criteria, opens the pull request, and merges only when asked.
- tiers, not models: the plan's `Coder:` line gives the small, middle or strong tier; `Decisions` stays binding and `Approach (open)` may be left with a logged reason.
- with `.livingprocess/config.json`: cards hold results and limits, a part may need no card, a card held twice goes over with its failed rows, the coder keeps a log, one fix run follows the final judge, and the pull request then opens in both modes.

## How to get to it (user POV)
- Install with `<host> plugin install discovery@<marketplace>`, then give the agent a requirement document and ask it to analyze it, or point it at a final analysis.
- Install with `<host> plugin install discovery@<marketplace>`, then ask for a design, ask to save a plan, or say the plan is approved and to hand it to the coder.

## Driving it
- `$V capture usage -- python3 shared/scripts/requirements/requirements.py` → expect the usage line and exit 2.
- `$V capture nofile -- python3 shared/scripts/requirements/requirements.py check fixtures/18-final-analysis` → expect `analysis.md not found` and exit 2.
- `$V capture tests -- python3 tests/test_requirements_script.py` for the script's own cases.
- The skills are measured by `plugins/discovery/evals/`; they are not run here.
- There is nothing to run. `$V check validate-py312 validate-py313` proves the skills' structure (frontmatter, links, the "When not to use" section, the line budget).
- The behavior is measured by `plugins/discovery/evals/`, which is never run here without the user's agreement for that run and a named cost ceiling.

## Expected behavior
- With no arguments the script prints `usage: requirements.py diff <previous> <current> [--changes-only] | check <topic-folder> [--upto analysis|software|epics]` and exits 2. [observed]
- `check` on a folder with no `analysis.md` says `analysis.md not found` and exits 2. [observed]
- `diff` reads `.md`, `.rst` and `.txt`, counts added, removed and changed units, and treats the same text across `.md` and `.rst` as unchanged. [confirmed: test tests/test_requirements_script.py::the same text across md and rst, with markers and underlines, is unchanged]
- A changed number inside an otherwise identical item is `changed`. [confirmed: test tests/test_requirements_script.py::a changed number inside an otherwise identical item is changed]
- `--changes-only` drops unchanged units but keeps the count. [confirmed: test tests/test_requirements_script.py::--changes-only drops unchanged units but keeps the count]
- Every skill of the plugin passes the structural validator, and the plugin's two manifests are identical. [confirmed: test tests/test_claude_manifest.py::ClaudeManifest.test_every_real_plugin_has_the_copy]
- The plugin lists its three skills in `plugin.json` `skills`, so they install. [confirmed: spec CONTRIBUTING.md#anatomy-of-a-plugin]
- No skill, template or README of the plugin names a model. [confirmed: test tests/test_living_process_sheet.py::OutcomeCardTests.test_plan_and_handoff_name_no_model]
- The lighter rules of `coder-handoff` are the same as the conductor's. [confirmed: test tests/test_living_process_sheet.py::OutcomeCardTests.test_texts_say_the_same]

## Suspected bugs
- None found.
- None found.

## Open questions
- None.
- None.

## Gotchas
- The three skills each bundle their own copy of `requirements.py`; the source is `shared/scripts/requirements/requirements.py`.
- `fixtures/17-*` and `fixtures/18-*` are inputs of the evals; never repair them.
- The plan-handoff flow this repository itself uses is written in `AGENTS.md` under "Plan and Implement"; a change to a `reasoning` skill that changes that flow also changes that rule, and the reverse.
- The skills drive git and a pull request on the user's behalf; nothing in this skill's CLI exercises them.
