# Plan 53 — Make the plan judge complete and consistent: code checks first, a fixed checklist, bounded holds

Status: implemented
Date: 2026-12-20
Branch: `claude/project-thread-pieif8` — the only branch this planning host may push (AGENTS.md asks for
`feat/living-process-judge-checklist`); the pull request says so
Baseline: `main` at `a9602d01dc32800e674afe8ce1ae78e59e1d1cd4`
Target: `shared/scripts/clerk.py`, `plugins/living-process/`, `fixtures/living-process/`, `tests/test_living_process.py`
Coder: sonnet — new Clerk checks and checklist logic with tests, plus skill text; built in two parts (decision 9)

## Goal

On 2026-12-19/20 a fresh plan judge held every card of LivingAgent plan 1 for five rounds (17 holds). Reading
the verdicts showed two faults in the judge itself, not only in the cards: it did not list every gap in one
round (about two thirds of later findings were on plan text present since round 1), and it was not consistent
(the same part passed `one-run` three times, then failed it with unchanged scope). The owner asked to fix both
the way the `verification` plugin works (checks by code first, evidence that can fail, every item accounted for)
and the way Skills evals grade (code graders first, an LLM rubric only for what code cannot decide). After this
plan: every rule a program can decide is decided by the Clerk, the same way every time; the AI judge answers a
fixed checklist the Clerk builds, and the Clerk refuses a verdict that skips an item; after two plan-judge holds
the person decides; and consistency is measured by repeated eval runs.

## Decisions

1. **The card states what it covers and touches, so code can check it.** Three optional header keys:
   `plan: <path>` (the plan document the card comes from), `decisions: <comma list>` (the plan's decision or
   requirement ids this card owns, for example `3, 4a, 6`), `files: <comma list of paths or globs>` (what the card
   may change). Each criterion may end with `[covers: <ids>]`. `card check` (errors, so the card cannot freeze):
   with `decisions:`, every listed id is covered by at least one criterion; a `[covers:]` id not listed in
   `decisions:` is an error too. Without `plan:` the keys are not required (small cards stay simple). — rejected:
   the AI judge finding uncovered decisions by reading, because that is what it missed across rounds.
2. **One check per claim, by code, for cards that come from a plan.** On a card with a `plan:` header (owner's
   choice 2026-12-20: existing fixture cards and small cards without `plan:` are not affected), `card check`
   errors when a criterion's check is a Python test runner
   (`python -m unittest`, `python3 -m unittest`, `pytest`) whose targets are a module or class only, not a test
   (`mod.Class.test_x` or `path::test_x`), and when a criterion lists N cases with `;` and names fewer than N
   test targets (counted only for those runners). Other commands are allowed. Config `check_granularity:
   "test" | "any"` (default `"test"`). — rejected: leaving it to the judge, because it flagged this only in some
   rounds.
3. **`one-run` is decided by numbers only.** With `files:`, `clerk size` counts those paths (globs expanded
   against the head tree, not-yet-existing paths counted as written); the criteria count comes from the card. The
   judge's `one-run` row copies the Clerk result; "two features in one goal" becomes a non-blocking note in the
   verdict's `reason`, never a `failed` row. — rejected: the AI deciding "one change", because it was not
   consistent.
4. **The Clerk builds the judge's checklist and enforces it.** `clerk packet` adds `## Checklist` with one
   numbered item per: acceptance criterion (`AC<n>`), owned decision (`D:<id>` — "does a criterion with a
   check that can fail cover this decision fully?"), file in `files:` (`F:<path>` — "is this file checked by a
   criterion?"), and the fixed card-level items `failure-case`, `scope`, `size`, `one-run`, `intent`. The same
   card and plan give the same checklist every time. `verdict check --card <id>` (new option) errors when the
   verdict lacks a row for any checklist item, or has a row for an item not on it. The `judge-plan` skill tells
   the judge to read every owned decision's text in the plan before answering and to put every gap it finds in
   this one verdict. — rejected: a free-form verdict, because free form let the judge stop after a few findings.
5. **The intent question gets a fixed method.** The `intent` row is answered by walking the checklist's `D:`
   and `F:` items: `failed` only when it names a decision text or file behavior no criterion checks, quoting the
   plan line. A finding without a quoted plan line or card line is a note, not a failed row. — rejected: an open
   question with no method, because each fresh judge found a different subset.
6. **Two plan-judge holds, then the person.** `run-living-process`: after the second plan-judge `hold` on cards
   of the same goal (`supersedes:` chain, new header key `supersedes: <card id>`), the conductor stops and asks
   the person. The person may write a verdict with `judge.kind: person`, `judge.role: plan-judge`, verdict
   `approve` (allowed words already in `verdict.md`) on the newest card's fingerprint, with a `reason` naming the
   accepted gaps. `clerk gate` accepts such a person `approve` for the plan step in place of an AI pass and
   records `outcome: person`. — rejected: unlimited rounds, because round five still found new items and cost
   about 400k tokens a round.
7. **Consistency is measured, not assumed.** `clerk calibrate` gains `consistency`: for samples graded several
   times (result files `<sample>.run<k>.json`), the share whose verdict word and set of failed rows are the same
   in every run. `calibrate-judges` asks for `--runs 3` on the plan-judge set and reports catch rate and
   consistency. New samples: `plan-8` (a card from a small plan with one decision no criterion covers; expected
   hold naming `D:<id>`) and `plan-9` (a complete card with `plan:`/`decisions:`/`files:` and covers; expected
   pass in every run). Eval cases `plan-planted-8` and `plan-clean-9` use code graders first: a `regex` grader on
   the verdict file for the checklist rows and verdict word, then an LLM rubric only for whether the named
   decision is the right one. — rejected: LLM-only grading, because Skills evals put code graders first.
8. **Versions and docs.** Clerk `0.3.0`, plugin `0.3.0` in both manifests and the marketplace;
   `shared/references/livingprocess/task-card.md` "How this plugin applies it" documents the new keys and
   `[covers:]`; `write-task-card` fills them when a card comes from a plan; catalog rebuilt; materialized copies
   regenerated. No real eval is run in this plan (cost estimate in Risks; the owner decides).
9. **Two parts, one coder run each.** Part 1: decisions 1–4 and 6 in `clerk.py` with tests (`gate`, `card
   check`, `size`, `packet`, `verdict check`). Part 2: decisions 5, 7, 8 (skill text, calibrate consistency,
   fixtures, eval cases, versions, catalog). Part 2 starts after part 1 is verified.

## Scope

In:

- `shared/scripts/clerk.py` and its materialized copies; `shared/references/livingprocess/task-card.md` and
  `verdict.md` (person approve for the plan step) and their copies.
- `plugins/living-process/skills/{write-task-card,judge-plan,run-living-process,calibrate-judges}/SKILL.md`,
  `agents/plan-judge.agent.md`, README, manifests, marketplace, `catalog.json`, `CHANGELOG.md`.
- `plugins/living-process/evals/judge-plan/{cases,expected,graders}.json` (two cases);
  `fixtures/living-process/plan/plan-8/`, `plan-9/` (and a small plan document inside each fixture).
- `tests/test_living_process.py`; `tests/test_run_eval.py` count of git situations (20 + 1 + 2 → 23).

Out:

- `judge-change` (same ideas later, separate plan); the LivingProcess spec repository; LivingAgent.
- Running any eval.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `clerk.py` `check_card`, `cmd_card` (criteria count, `one_run_max_criteria`) | Extend with decisions 1–2 |
| `clerk.py` `compute_size`, `one_run`, `cmd_size` | Read `files:` (decision 3) |
| `clerk.py` `cmd_packet` (card, files, diff, checks) | Add `## Checklist` (decision 4) |
| `clerk.py` `cmd_verdict` | Add `--card` completeness check (decision 4) |
| `clerk.py` `evaluate_card` (plan step needs an `ai` plan-judge pass) | Accept a person `approve` after two holds (decision 6) |
| `clerk.py` `cmd_calibrate` (catch rate) | Add `consistency` (decision 7) |
| `fixtures/living-process/plan/plan-7`, eval `plan-planted-7` | Pattern for plan-8/plan-9 |
| Skills `tools/eval_schemas/graders.schema.json` (`regex`, `file_exists`, `tool_used`, LLM rubric) | Use as is |

## Tech stack and constraints

Default (stdlib Python 3.9 floor for repository tools, Clerk header says 3.12+ and stays so; `tools/validate.py`;
materialized copies; Conventional Commits; no AI attribution).

## Acceptance criteria

Part 1 (Clerk), checked by `python3 -m unittest discover -s tests -p test_living_process.py -k <name>`:

- [ ] A card with `decisions: 3, 4` and no criterion `[covers: 4]` fails `card check` naming `4`; a `[covers: 9]`
  not in `decisions:` fails too — `test_uncovered_decision_is_an_error`, `test_unknown_cover_is_an_error`
- [ ] On a card with `plan:`, a criterion checked by `python3 -m unittest tests.test_x` (module only) or
  `tests.test_x.Cls` (class only) fails `card check`, and the same card without `plan:` passes; `tests.test_x.Cls.test_y` passes; `check_granularity: "any"` allows the module form —
  `test_module_level_check_is_an_error`, `test_granularity_any_allows_module`
- [ ] On a card with `plan:`, a criterion listing three cases with `;` and two test targets fails `card check` — `test_fewer_tests_than_cases_is_an_error`
- [ ] `clerk size` with a card `files:` of 21 paths gives `one_run: false` without being given paths —
  `test_size_reads_card_files`
- [ ] `clerk packet` prints the same `## Checklist` twice for the same inputs, with one item per AC, per owned
  decision, per file and the five card-level items — `test_checklist_is_complete_and_stable`
- [ ] Failure case: `verdict check --card` errors on a verdict missing a checklist row and on one with an extra
  row; passes on a complete one — `test_verdict_must_answer_every_checklist_item`
- [ ] Failure case: after one plan-judge hold, a person `approve` is not accepted; after two holds on a
  `supersedes:` chain, a person `approve` on the newest fingerprint passes the plan step with `outcome: person`
  — `test_person_approve_only_after_two_holds`

Part 2 (skills, calibration, evals):

- [ ] `clerk calibrate` reports `consistency` 1.0 for a sample with three identical runs and 0.0 when one run
  differs — checked by `python3 -m unittest discover -s tests -p test_living_process.py -k consistency`
- [ ] `plan-8` and `plan-9` are frozen and valid; `plan-8`'s uncovered decision is reported by the checklist —
  checked by `... -k plan_8` and `... -k plan_9`
- [ ] `judge-plan/SKILL.md` names the checklist, the one-verdict-for-all-gaps rule and the intent method;
  `run-living-process/SKILL.md` names the two-holds rule — checked by
  `grep -n "## Checklist" plugins/living-process/skills/judge-plan/SKILL.md` and
  `grep -n "second plan-judge" plugins/living-process/skills/run-living-process/SKILL.md`

Both parts:

- [ ] Every existing living-process test passes unchanged except counts — checked by
  `python3 -m unittest discover -s tests -p test_living_process.py`
- [ ] Repository checks — `python3 tools/materialize.py --check`, `python3 tools/check_eval_definitions.py`,
  `python3 tools/build_catalog.py --check`, `python3 tools/validate.py`,
  `python3 -m unittest discover -s tests -p test_run_eval.py`, `python3 -m unittest tests.test_export_internal`

## Risks

| Risk | How it is handled |
| --- | --- |
| Test-level rule is Python-only | Limited to the three Python runners; other commands unchanged; config can turn it off |
| Cards without `plan:` lose the new coverage checks | Intended: small cards stay simple; the checklist still covers ACs and card-level items |
| The person override becomes a habit | Only after two holds, recorded as a `person` verdict with the accepted gaps; `calibrate-judges` counts overrides |
| Measuring consistency costs money | Not run here. `--runs 3` on 9 plan samples is 27 Opus runs, about 30–55 USD; plan-8/plan-9 only, 6 runs, about 6–12 USD |
| Old verdicts lack the new rows | `verdict check --card` is used for new verdicts; `gate` still accepts older complete verdicts |

## Open questions

None for the coder. Put to the owner with this plan: decision 6 (person override after two holds) and decision 3
(no AI judgment in `one-run`).
