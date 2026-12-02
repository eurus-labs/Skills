# Plan 29 — Shared script hierarchy and per-skill eval definitions

Status: approved
Date: 2026-12-02
Branch: `feat/tools-skill-eval-metadata`
Baseline: `origin/main` at `f873eae`
Target: contributor tooling, shared materialization and eval definitions

## Goal

Give contributors one inventory of shared assets and one eval definition file per skill. Carry existing tests and host-native eval behavior through the migration.

## Decisions

1. Epic 1 migrates the four plugin manifests into shared/materialization.json. Preserve script and reference destinations, generated headers and copy contents. Validate missing sources, invalid destinations and collisions.
2. Move Python test entry points out of tools into tests. Keep independent checks for the tools and shared scripts. Preserve all script-style and unittest entry points in CI.
3. Epic 2 places definitions in evals/<plugin>/<skill>/evals.json. Define a per-skill judge.prompt and judge.response_schema with required explanation and verdict (correct, incorrect, unknown). Each agent case has its own prompt and correct/incorrect rubric. Support code-only cases. Represent related skills and top risk separately from typical/missing_risk.
4. Preserve existing host-native prompts, graders, scaffolds, run history and commands; use deterministic generation or validated projection for duplicated fields. Record authorship/ownership explicitly for shared cases.

## Scope

Shared mapping, migration of existing cases and tests, validation, CI paths and contributor documentation. Automated case selection, model calls and human review queues are deferred to GitHub issue #104.

## Baseline

tools/materialize.py reads plugin shared.manifest files. Existing Python test programs live under tools. Existing hosts consume plugins/<plugin>/evals. The board and catalog expose these cases.

## Tech stack and constraints

Use existing Python standard-library tooling. Preserve compatibility with the repo's supported Python versions.

## Acceptance criteria

- Compare the old and new source/destination inventories and materialized copy bytes.
- Discover the full baseline Python test inventory from its new location and run every program.
- Validate definitions for every existing skill, coverage of all existing cases, stable identities, and code-only versus agent cases.
- Exercise invalid definitions and stale copies. Run validate.py, materialize.py --check, build_eval_scaffolds.py --check, archive_eval_results.py --check, build_catalog.py --check and the extension tests.

## Risks

Silent test loss and case duplication are checked against the pre-migration inventories. Preserve runner-native files required to use the plugins.

## Open questions

None blocking. Retain existing independent tests during this migration.
