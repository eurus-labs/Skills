# Plan 59 — Outcome-driven trial on one Clerk bug: hidden verdict files

Status: implemented
Date: 2026-12-23
Branch: `fix/living-process-hidden-verdicts`
Baseline: `main` at `c9b47a5b72fa734ad96360b7d2b97e180c02df2e` (merged in after plan 57; first written on `4318405`)
Target: `shared/scripts/clerk.py`, `tests/test_living_process.py`
Coder: sonnet — a few lines in a CI gate; sensitive code, so not the worker model

## Goal

Two things, in one small task.

1. Fix the bug: the Clerk skips a verdict file whose name starts with a dot, or ends in `.JSON`. On the Baseline,
   `gate` answers `ready: true` when such a file is broken, and also when it is a judge's `hold`.
2. Try outcome-driven development (ODD) inside LivingProcess: the card locks only the wanted result and the limits.
   The agent chooses how to build and check them, may change its mind, and logs every change.

## Decisions

1. No second process and no card-format change. The trial uses one normal task card — rejected: first adding an
   "open spec" card format to the Clerk, because nothing yet shows it helps.
2. The card locks the wanted result (the table below) and the limits, plus one test name per example, which the
   current card check requires. The test bodies, the implementation and the environment stay open — rejected:
   writing check programs into the card, which is what made earlier cards need many versions.
3. The coder writes `doc/plan-59-odd-log.md`: one line per assumption and per change of approach, with the reason.
   It is committed before the change judge runs — rejected: keeping it in the card, which is frozen.
4. Independent check: the owner confirms the examples. Three more are kept outside the repository; the coder is
   not shown them, and the planner runs them as a script after the coder returns — rejected: trusting tests
   that the same agent wrote.
5. Models: Sonnet writes the card and the code. A fresh Sonnet context judges the card. Codex judges the final
   code, once — rejected: a worker model (the task needs judgment and is small) and a stronger card judge (cost).
   This replaces "a fresh Opus judges cards" for this trial only.
6. The card is judged at most twice. After a second hold, small gaps become required work with tests. The
   final code judge runs once, then one fix round; only a security, data-loss or wrong-result finding blocks
   the merge. Stop and ask the owner only for a security or data-loss risk, a changed result, a coder that
   failed twice, or a spend that reaches 5 USD. The owner agreed to this lighter process on 23 Dec.
7. The build starts after the grading-sheet change (plan 57) is merged, because it edits the same file. The card
   is written then, in the card format of that day.

## Wanted result

Start from a card whose gate answers `ready: true`, then add one file to the card's verdict folder.

| Added file | Wanted `ready` | On the Baseline | Test name |
| --- | --- | --- | --- |
| `.hidden.json`, broken content | `false`, the reason names the file | `true` (bug) | `test_hidden_broken_verdict_blocks` |
| `.hold.json`, a valid change-judge `hold` | `false`, held | `true` (bug) | `test_hidden_hold_verdict_holds` |
| `.gitkeep` or `.DS_Store` | `true` | `true` | `test_other_hidden_file_is_ignored` |
| none | `true` | `true` | `test_no_extra_file_stays_ready` |

The rule behind it: every entry in a card's verdict folder whose name ends in `.json`, in any letter case, is read,
including names that start with a dot. Other names are ignored as today.

## Limits

- The `gate` output keeps its shape, and verdicts and cards that are valid today stay valid.
- The owner's approving review still opens a blocked gate.
- Standard library only.
- `.livingprocess/bin/clerk.py` is not edited by hand. It is refreshed in the same pull request with
  `setup_repo.py --update`, because `test_skills_shadow_mode` requires it to equal the plugin's copy.

## Scope

In:

- `shared/scripts/clerk.py` (`card_verdicts`), its generated copies, the four tests above.
- The installed copy `.livingprocess/bin/clerk.py`, through `setup_repo.py --update`.
- `living-process` and Clerk 0.5.2 (0.5.1 came with plan 57), the version pins in the tests and docs,
  marketplace entries, `CHANGELOG.md`, `catalog.json`, the log.

Out:

- The other items of the hardening list for `enforce` mode.
- The ten-task comparison of direct work, spec-driven and outcome-driven development.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `card_verdicts` in `shared/scripts/clerk.py`: `glob("*.json")`, which skips dot names | change |
| `load_verdict` in the same file: already reports broken and non-regular files | keep |
| `tests/test_living_process.py`: 161 tests pass on the Baseline; `Repo` and `verdict` helpers | reuse |
| Five generated copies under `plugins/living-process/skills/*/scripts/` | regenerate |

## Tech stack and constraints

Default: `AGENTS.md` and `CONTRIBUTING.md`.

## What the trial records

Written at the end of the log. One task can show that the process runs, not that it is better.

- Cards needed after the first freeze (target 0).
- Card judge rounds and coder runs.
- Times the owner had to step in, not counting plan approval and merge.
- Held-out examples that passed on the first try (target 3 of 3).
- Changes of approach logged.
- Anything that went badly, including gaps the judges left as required work.
- Tokens and cost, where the host reports them.

## Acceptance criteria

- [ ] The four examples hold — checked by `python3 tests/test_living_process.py GateTests.test_hidden_broken_verdict_blocks GateTests.test_hidden_hold_verdict_holds GateTests.test_other_hidden_file_is_ignored GateTests.test_no_extra_file_stays_ready`
- [ ] No Clerk regression — checked by `python3 tests/test_living_process.py`
- [ ] Generated copies are current — checked by `python3 tools/materialize.py --check`
- [ ] The installed copy is current — checked by `python3 plugins/living-process/skills/run-living-process/scripts/setup_repo.py --root . --check`
- [ ] The repository is valid — checked by `python3 tools/validate.py`
- [ ] The three held-out examples pass — run by the planner, outside the repository
- [ ] The log exists and ends with the recorded numbers — checked by reading `doc/plan-59-odd-log.md`
- [ ] The repository's required checks pass — checked by `.github/verification/verify check`

## Risks

| Risk | How it is handled |
| --- | --- |
| The same agent writes the spec and the tests and shares one wrong assumption | Owner-confirmed examples, held-out examples, a different vendor's final judge |
| Held-out examples are hidden by instruction, not by access control | The coder is told only the repository path; the log is read for signs of it |
| An existing repository has an old dot-named `.json` in a verdict folder and turns red | It is named in the reason; the gate is in shadow mode |
| The change touches `.livingprocess/bin/`, so the card counts as `owner_only` | The owner's merge is the approval; shadow mode does not block |

## Open questions

None.
