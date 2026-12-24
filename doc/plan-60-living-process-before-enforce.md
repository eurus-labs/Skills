# Plan 60 — What the living-process gate needs before `enforce`

Status: implemented
Date: 2026-12-23
Branch: `fix/living-process-before-enforce`
Baseline: `main` at `1e3e8925061b50bd9ad6e6dc00985c14378b671a`
Target: `shared/scripts/clerk.py`, three `living-process` skill texts, `tests/test_living_process.py`
Coder: middle tier — a CI gate and skill texts, with design left to the coder

## Goal

The gate runs in shadow mode: it reports and does not block. This plan closes the few gaps that would make `enforce`
either open by accident or lock the owner out. Everything rarer is listed under Known limits and is not built.

## Decisions

1. A verdict file of a card that is in the pull request's commits and gone at its head counts as deleted, whichever
   commit removed it, a merge commit included. Merging the base branch in never counts as a deletion by itself.
   Rejected: forbidding merge commits, because the repository uses them to keep verdicts valid.
2. `judge-plan`, `judge-change` and `write-task-card` run `.livingprocess/bin/clerk.py` when the repository has it.
   Rejected: always the plugin's copy, because a newer plugin writes sheets that the repository's older Clerk refuses.
3. This repository's test of its own settings accepts every value the owner may choose, and still protects the four
   `owner_only` paths. Rejected: changing the test on the day `enforce` is turned on, because that pull request
   would then need a coder.
4. A person's `reject` or `veto` in a verdict file holds that version of the card, whatever the other verdict files
   say. Only a new version of the card or the owner's approving review of the head commit clears it. Rejected:
   ignoring it as today, because the format allows the words and a person who writes them expects them to count.
5. When the repository's settings name gates, a new card needs a grading sheet, because only a sheet carries the gates to
   the judges. Rejected: asking it of every card, because cards without a sheet are still a valid format.
6. `enforce` stays off until pull requests are opened by a bot account. GitHub does not let an author approve their
   own pull request, and agents that work with the owner's account could write any other sign the Clerk might
   accept. The bot is the one already planned for the LivingAgent harness. No code here. Rejected: a comment such
   as `/approve` read by the Clerk.

## Scope

In: the two cards below, built in this order in one pull request. They lock results only (plan 62), and they are the
two cards that plan 62's Decision 8 measures: no new version after the first freeze, at most one fix run each.

| Card | Decisions | Files |
| --- | --- | --- |
| T-60.1 | 1, 2, 3 | Clerk and copies, three `living-process` skills, tests, next free versions |
| T-60.2 | 4, 5 | Clerk and copies, `verdict.md`, tests |

Out: signed verdicts (LivingAgent) and turning on `enforce`. Two results this plan first held are on `main` since
plan 62: `coder-handoff` opens a pull request that only waits for the owner, and a part without a card stops the hand-off.

## Known limits, not built

Tried on Clerk 0.5.0 (`ec01909`) unless it says read. Except for the first, none lets a pull request through the
CI check.

| Limit | Why it can stay |
| --- | --- |
| Whoever can push can write a false verdict | Only signing solves it; it belongs to the LivingAgent harness |
| An edited old card is not reported when a newer card replaces it | The newer card has its own lock and its own judges |
| Two costs of 1e308 print `Infinity` | The answer ready or not ready stays right |
| A `reason` of the wrong type is accepted in a verdict row | The gate does not use it |
| A very deeply nested `config.json` crashes the Clerk | Only in a local run; CI reads the base's config |
| Backslash, junctions (also inside the repository) and `\\?\` paths on Windows (read) | Only in a local run on Windows; CI runs on Linux |
| File names that are not UTF-8 can count as one file (read) | It changes a file count, not a protected path |
| `coder-handoff` and `judge-change` run the Clerk of the coder's branch (read) | CI uses the Clerk of the base |
| An old commit of the base, where a verdict file was missing for a while, merged in: the loss is not seen | The base keeps the file; the same person could write a false verdict |
| The hand-off texts do not name a person's no among the cards that still get a pull request | In `enforce` a card that a person refused opens nothing; a new version of the card goes on |
| A `veto` of a program in a verdict file is ignored | No program here writes one |
| Four long-name tests fail on Windows (read) | CI runs them on Linux |
| A test accepts an empty owner list in the workflow (read) | An empty list approves nothing |
| One red check when a repository goes from Clerk 0.3.0 to this one (LivingAgent) | It happens once, and the check is not required there |

## Approach (open)

The builder may leave this.

- `deleted_files` in `shared/scripts/clerk.py` reads `git log --diff-filter=D`, which shows nothing for merge commits. A
  trial on Clerk 0.5.0 also counted every verdict file that a commit between base and head added or changed and that is
  gone at the head: it caught the merge commit and kept the plain deletion working. Merging the base was not tried.
- One rule under "Hard rules" can serve the three skills: use the repository's Clerk in place of `scripts/clerk.py` in
  every command below.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `deleted_files` in `shared/scripts/clerk.py`: reads `git log --diff-filter=D`, which shows nothing for merges | change |
| `TestAutoGate.test_skills_shadow_mode`: wants `mode` `shadow` and the settings file equal to the template | change |
| `evaluate_card` in `shared/scripts/clerk.py`: skips a person's verdict unless it approves the plan step | change |

## Tech stack and constraints

Default: `AGENTS.md` and `CONTRIBUTING.md`.

## Acceptance criteria

- [ ] Every criterion of T-60.1 and T-60.2 — checked by its own command
- [ ] A hold that is dropped in a merge commit keeps the gate closed — checked by `python3 -m unittest tests.test_living_process.GateTests.test_verdict_deleted_in_a_merge_holds`
- [ ] The repository's required checks pass — checked by `.github/verification/verify check`

## Risks

| Risk | How it is handled |
| --- | --- |
| The follow-up of plan 62 (Clerk 0.6.1) changes the Clerk and the same skill texts | It changes no sheet template; the cards name results only, and the build starts with it merged in |
| A new template in the Clerk refuses cards sealed before it | No template changes until this plan is merged |

## Open questions

None.
