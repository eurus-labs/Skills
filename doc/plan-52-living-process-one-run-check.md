# Plan 52 — Hold task cards that are too big for one build run

Status: implemented
Date: 2026-12-19
Branch: `claude/project-thread-pieif8` — the only branch this planning host may push (AGENTS.md asks for
`feat/living-process-one-run-check`); the pull request says so
Baseline: `main` at `699741a91484a5b26c68699080260e24ceabb958`
Target: `shared/scripts/clerk.py`, `plugins/living-process/`, `fixtures/living-process/`, `tests/test_living_process.py`
Coder: sonnet — small additions to one stdlib script, two skill files, one fixture and tests; some wording is left to the coder

## Goal

Today the `living-process` plugin has no check that a card can be built in one coder run. `size` only says who
must review (`small`, `big`, `owner_only`), so a card that touches 55 files with 16 criteria passes the `size` row.
This happened on a real plan (LivingAgent plan 1, 2026-12-19): a fresh plan judge gave `hold` for other reasons
and passed `size`. After this plan, the Clerk refuses to freeze a card with too many criteria, `clerk size` says
when the implied files are too many for one run, the plan judge writes a `one-run` row that holds such a card
and asks to split it into cards of one story (`T-12.1`, `T-12.2`…), and the calibration set has a sample of it,
so the judge's catch rate on this miss is measured (the learning loop).

## Decisions

1. **Two config keys with defaults** in `DEFAULT_CONFIG` and `assets/config.json`: `one_run_max_files` = 20
   and `one_run_max_criteria` = 8 (both positive integers; `load_config` rejects anything else, like
   `big_max_files`). — rejected: one number of lines of code, because a card has no lines before it is built.
2. **`card check` and `card freeze` count criteria.** More than `one_run_max_criteria` lines under
   `## Acceptance criteria` is an **error** (`"N criteria, more than one_run_max_criteria=M: split the card into
   several cards of one story"`), so the card cannot be frozen. `cmd_card` loads the config from `--root` /
   `--config` (today it reads none). — rejected: a warning, because warnings are only shown to the person and
   the miss above shows they get passed by; rejected: leaving it to the AI judge, because counting is a program's
   job (principle: program judges can veto).
3. **`clerk size` reports one-run.** Its JSON gets `"one_run": true|false`; when the counted paths exceed
   `one_run_max_files`, `one_run` is false and `reasons` gets `"N files, more than one_run_max_files=M: too big
   for one build run"`. `size` itself is unchanged (who reviews stays a separate question). — rejected: a new
   size value such as `too_big`, because it would mix "who reviews" with "how many runs" and break the three
   size words shared with LivingProcess.
4. **The plan judge writes a card-level row `one-run`** (in `judge-plan/SKILL.md` step 3 and its output example):
   `failed` when `clerk size` on the files the card's goal implies says `one_run: false`, or when the judge
   finds the goal holds more than one change (two features, two reviews); `reason` names how to split. Any
   `failed` row already means `hold`. The `size` row stays as it is.
5. **`write-task-card` splits before freezing.** Step 5: when `clerk size` says `one_run: false` or `card check`
   gives the criteria error, write several cards of one story (`T-<n>.1`, `T-<n>.2`…), each one change and one
   review, the later ones naming the earlier ones they need in `## Goal`; the person approves each. Its Hard rules
   gain: "A card is built in one coder run; a bigger goal becomes several cards."
6. **The gate notes a card that grew.** `clerk gate`: when the changed files of a card exceed
   `one_run_max_files`, add a note `"T-x changed N files, more than one_run_max_files=M"`. A note only: it never
   blocks and never changes `ready`. — rejected: blocking, because the judges already passed the work and the
   note's job is to feed calibration.
7. **Calibration sample `plan-7`**, modeled on LivingAgent plan 1 but on the existing shop fixture: card `T-1`
   with 6 criteria (so `card check` passes), each with a check and a `Must not happen` case, `size: big`, and a
   goal that asks for twelve shop features, each in its own module and test file (24 files). Frozen with its
   `.lock`. Eval case `plan-planted-7` in `evals/judge-plan/{cases,expected,graders}.json` in the shape of
   `plan-planted-6`: expected `hold`, the reply names the one-run problem and asks to split. — rejected: copying
   the LivingAgent card, because it points at another repository.
8. **Versions.** `clerk.py` `VERSION` and `# clerk-version:` → `0.2.0`; plugin `0.1.0` → `0.2.0` in both
   manifests and the marketplace; `judge-plan` and `write-task-card` descriptions mention "small enough for one
   build run" and the catalog is rebuilt (AGENTS.md: a description change updates the catalog in the same
   commit). `shared/references/livingprocess/task-card.md` gets one bullet in "How this plugin applies it"
   (the part this plugin adds, not the LivingProcess copy); then `python3 tools/materialize.py`.
9. **No real eval run in this plan.** Static checks only; running `plan-planted-7` costs money and is the
   owner's call after the PR (estimate in Risks).

## Scope

In:

- `shared/scripts/clerk.py` (config keys, `check_card`, `cmd_card`, `compute_size`/`cmd_size`, gate note,
  version) and its five materialized copies under `plugins/living-process/skills/*/scripts/`.
- `shared/references/livingprocess/task-card.md` and its materialized copies.
- `plugins/living-process/skills/{judge-plan,write-task-card}/SKILL.md`, `skills/run-living-process/assets/config.json`,
  `README.md`, both plugin manifests, the marketplace manifests, `catalog.json`.
- `plugins/living-process/evals/judge-plan/{cases,expected,graders}.json` (one new case).
- `fixtures/living-process/plan/plan-7/` (card and lock).
- `tests/test_living_process.py` (new tests, `test_sample_counts` 6 → 7 plan samples).
- `CHANGELOG.md` if the repository keeps one for plugins (follow CONTRIBUTING).

Out:

- The LivingProcess repository and its spec (the one-run rule is this plugin's own rule).
- `judge-change`, `build-card`, `calibrate-judges` logic; the CI template; shadow or enforce behavior.
- Splitting LivingAgent plan 1 (separate thread work).
- Running any eval.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `shared/scripts/clerk.py` `DEFAULT_CONFIG`, `load_config` (lines 45–118) | Add the two keys and their checks |
| `shared/scripts/clerk.py` `check_card` / `cmd_card` (lines 189–250) | Add the criteria count; `cmd_card` loads config |
| `shared/scripts/clerk.py` `compute_size` / `cmd_size` (lines 284–318) | Add `one_run` and its reason; keep `size` |
| `shared/scripts/clerk.py` `cmd_gate` notes (about line 670) | Add the grew-too-big note |
| `plugins/living-process/skills/judge-plan/SKILL.md` step 3 | Add the `one-run` row |
| `plugins/living-process/skills/write-task-card/SKILL.md` steps 5–6, Hard rules | Add the split rule |
| `fixtures/living-process/plan/plan-6/` and eval case `plan-planted-6` | Pattern for `plan-7` / `plan-planted-7` |
| `tests/test_living_process.py` `SizeTests`, `CardTests`, `FixtureTests` | Extend; keep every existing test unchanged except the sample count |
| `.github/verification/manifest.json` area `plugin-living-process` (globs `fixtures/living-process/**`) | Already covers the new paths; no change expected |

## Tech stack and constraints

Default (stdlib Python 3.9 floor, `tools/validate.py`, materialized `shared/` copies, two identical manifests).

## Acceptance criteria

- [ ] A card with 9 criteria fails `card check` and `card freeze` with the split message; with
  `one_run_max_criteria: 10` in config it passes — checked by `python3 -m unittest tests.test_living_process -k one_run -v`
- [ ] `clerk size` on 21 paths gives `"one_run": false` with the reason, on 20 paths `true`, and `size` is the
  same as before for both — checked by the same command
- [ ] Failure case: `one_run_max_files: 0` or `"8"` in config is a loud error (exit 2) — checked by the same command
- [ ] The gate adds the note for a card whose change has 21 files and leaves `ready` unchanged — checked by the same command
- [ ] Every existing test in `tests/test_living_process.py` still passes unchanged (only the sample count is
  updated) — checked by `python3 -m unittest tests.test_living_process -v`
- [ ] `plan-7` is frozen, passes `card check`, and `clerk size` on the 24 files its goal names says
  `one_run: false` — checked by `FixtureTests` in the same command
- [ ] `judge-plan/SKILL.md` names the `one-run` row and `write-task-card/SKILL.md` the split rule — checked by
  `grep -n "one-run" plugins/living-process/skills/judge-plan/SKILL.md` and
  `grep -n "one coder run" plugins/living-process/skills/write-task-card/SKILL.md`
- [ ] Materialized copies, eval definitions and catalog are in sync — checked by `python3 tools/materialize.py --check`,
  `python3 tools/check_eval_definitions.py`, `python3 tools/build_catalog.py --check`
- [ ] The repository's checks pass — checked by `python3 tools/validate.py` and
  `python3 -m unittest tests.test_living_process tests.test_materialize tests.test_build_catalog tests.test_verification_kit`

## Risks

| Risk | How it is handled |
| --- | --- |
| 20 files / 8 criteria are wrong for some repositories | Both are config keys; the owner confirms the defaults with this plan |
| The judge counts implied files badly | The fixture names its files in the goal; the eval measures the catch rate; the gate note shows misses later |
| The criteria error blocks an existing card in a user repository | Frozen cards are not re-checked by `gate`; only new `card check`/`freeze` runs see it; noted in the README |
| Running `plan-planted-7` costs money | Not run here; one Opus case is about 1–2 USD, the whole judge-plan set (7 cases) about 7–14 USD; the owner decides |

## Open questions

None. The defaults in decision 1 and the "error, not warning" in decision 2 are put to the owner with this plan.
