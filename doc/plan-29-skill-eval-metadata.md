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

## Delivery sequence and owners

| Order | Owner | Work product | Review evidence |
| --- | --- | --- | --- |
| 1 | Integrator | Record the inventory at `f873eae` before moving anything | 4 shared manifests, 62 mappings, 73 Python test programs, 18 skills across 9 plugins, 87 native cases |
| 2A | Materialization sub-agent | Convert all shared mappings and switch the reader | Old and new source/destination pairs match. Every generated destination has the same bytes as the baseline |
| 2B | Test layout sub-agent | Move the 73 programs and update CI, imports, resource paths and contributor commands | Every original program is discovered at its new path and completes using the existing runner conventions |
| 2C | Eval metadata sub-agent | Add one definition file per skill, port cases and implement the metadata checker | Every native case has one owner. Related skills reference that definition. Invalid examples fail validation |
| 3 | Integrator | Run the combined checks on one checkout and review the diff | Record counts, test outcomes, skipped optional dependencies and remaining gaps before marking the plan implemented |

Steps 2A through 2C can proceed in parallel after inventory capture. Coordinate the test moves before adding new tests. Keep registration of the new metadata check in the same CI update as test discovery.

## Epic 1 implementation

### Shared assets

Use a skill ID of the form `<plugin>/<skill>`. Resolve each source from the repository root and each destination from the owning skill directory. For example, the planning plugin distributes the same requirements script to three skills; one mapping entry looks like this:

```json
{
  "skills": {
    "planning/analyze-requirements": [
      {
        "source": "shared/scripts/requirements/requirements.py",
        "destination": "scripts/requirements.py"
      }
    ]
  }
}
```

1. Convert scripts and references, preserving the complete list before retiring the four legacy manifests.
2. Validate the full map before writing. Reject missing sources, unknown owners, duplicate destinations and paths resolving outside their permitted root. A shared source can have multiple distinct destinations.
3. Keep generated headers, shebang placement and executable behavior. Verify a second materialization produces no diff. In a temporary checkout, change one copy and verify that check mode detects drift without writing.
4. Update contributor instructions to identify the shared source and JSON mapping to edit.

### Python tests

Move existing test entry points to `tests/test_*.py`. Some programs run checks directly under Python; switching exclusively to unittest discovery could silently omit those checks. Compare file identities before and after the move, then execute each program. Check imports of production tools, fixture paths, temporary checkout builders and paths embedded in CI. Existing tests for materialization and grading tools remain independent of any agent run.

## Epic 2 implementation

### Per-skill definition

Use `evals/<plugin>/<skill>/evals.json`. Keep the judge at skill level so its instructions can reflect the skill's responsibilities. Each agent case supplies its own prompt and criteria. The following illustrative case describes the intended contract; it is not one of the baseline inventory entries.

```json
{
  "skill_id": "verification/verify-change",
  "judge": {
    "prompt": "Apply the case rubric to the candidate output using the supplied evidence. Explain the decisive observation. If the evidence cannot establish either condition, return unknown and explain what is missing.",
    "response_schema": {
      "type": "object",
      "properties": {
        "explanation": { "type": "string", "minLength": 1 },
        "verdict": { "type": "string", "enum": ["correct", "incorrect", "unknown"] }
      },
      "required": ["explanation", "verdict"],
      "additionalProperties": false
    }
  },
  "evals": [
    {
      "eval_id": "example-handler-wiring",
      "mode": "agent",
      "category": "missing_risk",
      "risk_level": "standard",
      "related_skill_ids": [],
      "schedule": { "trigger": "on_change" },
      "prompt": "Check the fixture and report whether the normal entry point reaches the handler.",
      "rubric": {
        "correct": "Identifies the missing connection and cites the observed dispatch path.",
        "incorrect": "Misses the missing connection or claims the handler is reachable despite the supplied trace."
      }
    }
  ]
}
```

| Field | Meaning and validation |
| --- | --- |
| `skill_id`, `eval_id` | Use the skill directory as owner and preserve existing case identities used by history and catalog lookups. Validate uniqueness within the plugin. |
| `category` | Use `typical` or `missing_risk` for the primary evaluation objective. Base migration decisions on existing case intent and graders. |
| `related_skill_ids` | List other affected skills for multi-skill cases. Validate references to known skills and keep one canonical owner. |
| `risk_level` | Use `standard` or `top`. Top risk records a future human-review requirement. |
| `schedule.trigger` | Record `on_change` or `manual` as metadata. Execution status belongs to the run. |
| `mode` | An agent case has a prompt and rubric. A code-only case describes a repo-relative test script, arguments, input and expected output/exit status. Validate the definition without invoking a model. |
| `judge.response_schema` | Both explanation and verdict are required. A malformed response is a grading error; an evidence-based unknown is a valid verdict. |

### Migration and compatibility

1. Enumerate every installed skill, including skills with zero cases. Emit an empty eval list where appropriate.
2. Read existing trigger and behavior prompts and graders. Preserve original host case IDs, native kinds and run-history keys. Derive rubrics from actual grader conditions; flag ambiguous ownership or criteria during review.
3. Keep native case artifacts consumable by existing runners. Where both representations carry the same prompt or identifier, validate correspondence or generate the projection deterministically.
4. Add positive and negative tests for missing definitions, duplicate case IDs, dangling related skills, missing rubric conditions, code-only cases and drift from native prompts. CI should identify the offending file and case.
5. Compare per-plugin case identities with the baseline. A matching total alone can conceal a lost case and an unintended duplicate.

## Integration checklist

From the branch root, run:

```bash
python3 tools/validate.py
python3 tools/materialize.py --check
python3 tools/check_eval_definitions.py
python3 tools/build_eval_scaffolds.py --check
python3 tools/archive_eval_results.py --check
python3 tools/build_catalog.py --check
for suite in tests/test_*.py; do python3 "$suite" || exit 1; done
node --test extensions/vscode/test/
```

Reviewers should inspect a multi-skill case, a zero-case skill, one script shared across skills and one legacy result in the catalog. Record local checks and CI matrix results separately.

## Handoff and deferred delivery

The implementation has been assigned. The last workspace inspection observed a new materialization mapping and test-file moves. The test-layout sub-agent reached its usage limit during migration. The integrated suite, full case parity and implementation completion have yet to be verified.

[Backlog issue #104](https://github.com/eurus-labs/Skills/issues/104) owns change-based selection, deduplication, code/model/human routing and the Skill Manager review queue. Epic 1 and Epic 2 deliver the metadata that this workflow will consume.
