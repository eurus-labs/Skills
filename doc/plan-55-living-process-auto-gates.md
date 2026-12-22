# Plan 55 — Run living-process automatically: plan-step gate in write-plan and coder-handoff, Clerk gate in CI

Status: implemented
Date: 2026-12-20
Branch: `feat/living-process-auto-gates`
Baseline: `main` at `4b86a13d7a78da200bbd25fc52c1cbe0d276bd35`
Target: `shared/scripts/clerk.py`, `plugins/living-process/`, `plugins/reasoning/skills/write-plan/`,
`plugins/reasoning/skills/coder-handoff/`, `tests/test_living_process.py`, and one setup pull request in each of
LivingOS, livingprocess and LivingAgent (part 3)
Coder: sonnet — new Clerk option and setup script with tests, plus skill text; three parts (decision 9). The owner
may route the parts to Antigravity through the single laptop session instead; the plan does not change.

## Goal

Today the rule "every code change goes through living-process" lives only in the project's written instructions. Nothing
runs it, so a session that forgets skips it, and nobody notices. After this plan two gates make the steps happen
without anyone remembering: (1) `write-plan` writes and freezes a task card for each part of the plan and gets a
fresh plan judge on it, and `coder-handoff` refuses to dispatch a part whose card has no plan-step pass; (2) every pull
request in Skills, LivingOS, livingprocess and LivingAgent runs the Clerk from the base commit, and a pull request
without a frozen, judged card (or the owner's approval of its head commit) fails the check. Gate 2 stops every
author, whatever tool wrote the code (Claude Code, Antigravity, Copilot), because it runs on GitHub.

## Decisions

1. **Gate 1 lives in the skills that already start code work, and only where the repository opted in.** In a
   repository that has `.livingprocess/config.json`, `write-plan` adds two steps after committing the plan: write one
   task card per plan part with the `write-task-card` skill (living-process plugin; header `plan: <plan path>`,
   `decisions:`, `files:`), freeze it, and run the `judge-plan` skill on each card in a fresh context (the
   `plan-judge` agent where the host has it). It commits cards and verdicts on the plan's branch and reports each
   verdict beside the plan. Without `.livingprocess/config.json` nothing changes. When the living-process plugin is not
   installed, `write-plan` stops and says which plugin to install; it never skips the step silently. — rejected: a
   Claude Code hook, because Antigravity and Copilot do not run Claude Code hooks, and gate 2 already catches every
   author (owner's choice, 2026-12-20).
2. **`coder-handoff` checks the plan step before dispatch and the whole gate before the pull request.** New step
   between Approve and Dispatch: for every card whose `plan:` header names this plan, run
   `python3 .livingprocess/bin/clerk.py gate --card <id> --base <Baseline>` and read the record's `stage`. A stage of
   `card` or `plan` (no plan-step pass and no person approve) stops the dispatch and reports the reasons. The coder
   prompt names the card id and says cards and verdicts are never edited. Before opening the pull request, run the
   `judge-change` skill in a fresh context on the head commit for each card, commit the verdicts, then run
   `clerk.py gate --changed-since <Baseline>`; in `enforce` mode open nothing while it is not ready, in `shadow` mode
   put its record in the pull request body. — rejected: checking only in CI, because a coder run on an unjudged card
   wastes a run before CI says no.
3. **`write-plan` and `coder-handoff` call the Clerk the repository holds, never a path inside another plugin.**
   They run `.livingprocess/bin/clerk.py` from the target repository and name the living-process skills in plain
   text, as `write-plan` already names `implement`. This keeps the AGENTS.md rule that a `SKILL.md` never links outside
   its own plugin. — rejected: materializing `clerk.py` into the reasoning plugin, because a second copy would drift
   from the copy the repository's CI runs.
4. **The owner's approval of the head commit clears the gate.** `clerk.py gate` gets `--reviews <file.json>` and
   `--owners <comma list>`. The file is the GitHub list of reviews of the pull request, which the workflow fetches;
   the Clerk stays offline and only reads it. When a review has `state` `APPROVED`, `commit_id` equal to the head
   commit and `user.login` in `--owners`, the gate is ready, with the note `approved by the owner on <sha>` and the
   reasons it would have given otherwise. A review on an older commit does not count. This also lets a `big` or
   `owner_only` card pass in `enforce` mode: today the Clerk marks it `needs_you` and the check could never go green.
   The owner chose (2026-12-20) that this approval also clears a pull request with no card, for tiny fixes. — rejected: a `no-card` label, because anyone with write access can set a label.
5. **The owner list is a repository variable, not a file in the repository.** The workflow passes
   `--owners "${{ vars.LP_OWNER_LOGINS }}"` through an environment variable; only a repository admin can set it. When it
   is empty, no review counts. — rejected: a login written in `config.json`, because the project keeps the owner's name
   out of code and a pull request could edit a file.
6. **The workflow runs on pull requests and on reviews.** Triggers `pull_request` (opened, synchronize, reopened) and
   `pull_request_review` (submitted, dismissed); permissions `contents: read`, `pull-requests: read`. It fetches
   `repos/<repo>/pulls/<n>/reviews` with `gh api` and `GITHUB_TOKEN` into `reviews.json`, then runs the base's Clerk
   on the head as today. The job name stays `clerk`, so the required check keeps one name. — rejected: a
   scheduled job, because it would lag behind the review.
7. **One setup script for every repository.** New `plugins/living-process/skills/run-living-process/scripts/setup_repo.py
   --root <repo> [--check]`: creates `.livingprocess/config.json` (from `assets/config.json`, `mode` from Decision 8),
   `cards/`, `verdicts/`, `records/`, copies the sibling `clerk.py` to `.livingprocess/bin/clerk.py`, writes
   `.github/workflows/living-process-check.yml` from `references/`, and prints the owner's settings checklist. Without
   `--update` it never overwrites a different existing file; it reports it. `--update` (owner's choice 2026-12-20)
   replaces an older `.livingprocess/bin/clerk.py` and `.github/workflows/living-process-check.yml` with the plugin's,
   and never touches `config.json`, cards, verdicts or records. `--check` writes nothing and exits 1 when the
   repository's Clerk version or workflow differs from the plugin's. The `run-living-process` Setup section calls it. — rejected:
   copying by hand in four repositories, because the project rule turns work repeated three or more times into code.
8. **Start in shadow, the owner switches to enforce.** The setup writes `"mode": "shadow"`. After one pull request per
   repository shows the expected record, the owner changes `mode` to `enforce` (an `owner_only` file, so that change
   needs the owner's approval too) and marks `living-process-check / clerk` as a required check. (Owner's choice, 2026-12-20.)
9. **Three parts, one card each, built in order:**
   - Part 1 (Skills, Clerk and CI): Decisions 4–7 in `shared/scripts/clerk.py` (materialized), the workflow template,
     `setup_repo.py`, tests in `tests/test_living_process.py`, living-process 0.4.0 (`clerk-version: 0.4.0`).
   - Part 2 (Skills, skill text): Decisions 1–3 in `write-plan` and `coder-handoff`, reasoning 0.8.0, plugin READMEs
     and root catalog rows if a description changes.
   - Part 3 (rollout, owner's choice 2026-12-20: all four repositories): run `setup_repo.py` in Skills (on this plan's branch), LivingOS and livingprocess (one setup
     pull request each, branch `ci/living-process-gate`), and in LivingAgent once it has a `main` branch; write the
     owner's settings guide `doc/living-process-gate-setup.md` in Skills. — rejected: one card for everything, because
     plan 52's limit is 8 criteria and 20 files per card.

## Scope

In:

- `shared/scripts/clerk.py` and its materialized copies: `gate --reviews --owners`, version 0.4.0.
- `plugins/living-process/`: workflow template, `setup_repo.py`, `run-living-process` Setup section, README, versions.
- `plugins/reasoning/skills/write-plan/SKILL.md`, `plugins/reasoning/skills/coder-handoff/SKILL.md`, reasoning version,
  root `README.md` catalog rows only if a skill's description changes.
- `tests/test_living_process.py`, `.github/verification/` entries for the new script if the kit test asks for them.
- `.livingprocess/` and `.github/workflows/living-process-check.yml` in Skills, LivingOS, livingprocess, LivingAgent.
- `doc/living-process-gate-setup.md` (owner's settings: required check, `LP_OWNER_LOGINS`, CODEOWNERS, enforce).

Out:

- Changing repository settings (required checks, rulesets, variables): only the owner can, the guide lists them.
- Signing verdicts so a forged verdict is caught: LivingAgent's harness (`lp`) does that later.
- Claude Code or Copilot hooks, a dashboard, a bot.
- Changing the judges, the card format or the verdict schema.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `shared/scripts/clerk.py` `cmd_gate` (already blocks a change with no card: "the change names no task card") | change: add `--reviews`, `--owners` |
| `clerk.py` `evaluate_card` (big or owner_only card ends at `stage: person`, `ready: false`) | keep; Decision 4 clears it with an owner review |
| `plugins/living-process/skills/run-living-process/references/living-process-check.yml` (base Clerk on head, `pull_request` only) | change: Decision 6 |
| `plugins/living-process/skills/run-living-process/SKILL.md` Setup (manual copy steps) | change: call `setup_repo.py` |
| `plugins/living-process/skills/run-living-process/assets/config.json` (`mode: shadow`) | keep |
| `plugins/reasoning/skills/write-plan/SKILL.md` (writes only the plan) | change: Decision 1, hard rule 1 allows cards and verdicts |
| `plugins/reasoning/skills/coder-handoff/SKILL.md` (steps 2–7) | change: Decision 2; `Status` values unchanged |
| `tests/test_handoff_spec.py` (holds `coder-handoff` text to the TLA+ model's Status values) | keep passing |
| LivingAgent `.livingprocess/` (Clerk 0.3.0, branch `claude/project-thread-pieif8`, no `main`) | update with `setup_repo.py --update` once `main` exists |

## Tech stack and constraints

Default: stdlib Python 3.12+, `python3 tools/validate.py`, `python3 tools/materialize.py` after editing `shared/`, the
verification kit. The workflow is the only place that uses the network (`gh api` with `GITHUB_TOKEN`); the Clerk never
does. No `${{ }}` inside a `run:` line (existing test); values go through `env:`.

## Acceptance criteria

Part 1:

- [ ] AC1 An `APPROVED` review on the head commit by a login in `--owners` makes a no-card change ready — checked by
  `python3 -m unittest tests.test_living_process.TestAutoGate.test_owner_review_on_head_clears_gate`
- [ ] AC2 Failure cases: a review on an older commit, a review by another login, a `COMMENTED` review, or an empty
  `--owners` does not clear the gate, and `enforce` exits 1 — checked by
  `python3 -m unittest tests.test_living_process.TestAutoGate.test_review_not_counted_cases`
- [ ] AC3 A small card with both judges passed is ready with no review at all — checked by
  `python3 -m unittest tests.test_living_process.TestAutoGate.test_judged_card_ready_without_review`
- [ ] AC4 The workflow template has both triggers, `pull-requests: read`, `vars.LP_OWNER_LOGINS` only through `env:`,
  and job name `clerk` — checked by `python3 -m unittest tests.test_living_process.TestAutoGate.test_workflow_template`
- [ ] AC5 `setup_repo.py` sets up an empty git repository, refuses to overwrite a different file, `--check` exits 1
  after the Clerk copy is changed, and `--update` then replaces the Clerk copy and workflow while `config.json` stays
  byte-identical — checked by `python3 -m unittest tests.test_living_process.TestAutoGate.test_setup_repo`

Part 2:

- [ ] AC6 `write-plan` and `coder-handoff` name the living-process steps, run only `.livingprocess/bin/clerk.py`, and
  link nothing outside their plugin — checked by `python3 tools/validate.py` and
  `python3 -m unittest tests.test_living_process.TestAutoGate.test_reasoning_skills_name_the_gate`
- [ ] AC7 The hand-off model still matches the text — checked by `python3 tests/test_handoff_spec.py`

Part 3:

- [ ] AC8 Each of Skills, LivingOS and livingprocess has the setup, and `setup_repo.py --check --root <repo>` exits 0
  there; each setup pull request's `living-process-check / clerk` job ran and passed (base has no Clerk yet) — checked
  by the command per repository and the pull requests' check list
- [ ] The repository's required checks pass — checked by `.github/verification/verify check` (Python 3.12 and 3.13)

## Risks

| Risk | How it is handled |
| --- | --- |
| Two triggers report the same check name; GitHub might read the older run | GitHub uses the newest run of a check name on the head commit; part 3 confirms it on one pull request (review after a push) before the owner makes the check required |
| A forged verdict file passes the gate (an agent can write JSON) | stated in the README as today; verdict signing comes with LivingAgent's `lp` |
| The workflow file comes from the pull request, so a pull request can weaken it | the guide asks for CODEOWNERS with required review on `.github/workflows/**`, `.livingprocess/config.json`, `.livingprocess/bin/**` (as today) |
| `enforce` blocks pull requests already open without a card | shadow first (Decision 8); the owner's approval clears them (Decision 4) |
| Gate 1 costs a plan judge per part, on a low quota | the judge runs where the owner points it (Antigravity on the laptop); the plan does not fix the model |
| LivingAgent has no `main`, so its setup has no base to run from | part 3 does LivingAgent only after the owner creates `main`; reported, not guessed |

## Open questions

None. The owner answered on 2026-12-20: all four repositories (LivingAgent once it has `main`), shadow first then the
owner switches to enforce, the owner's approval of the head commit also clears a pull request with no card, and no
Claude Code hook.

## Owner update (2026-12-22)

LivingAgent setup is deferred until Plan 1 is complete. This supersedes the earlier rollout timing in Decision 9; the three other repositories stay in the current shadow-mode rollout.

## Owner update 2 (2026-12-22): fixes to finish pull request 139

The owner decided these on 2026-12-22, after Codex stopped on PR 139. Sonnet writes the code, Codex judges.

10. **The internal export leaves `main`.** `tools/export_internal.py`, `tools/configure.py`, `tools/internal_export.json`,
    `tools/internal/`, `doc/internal-export.md`, `tests/test_export_internal.py`, `tests/test_configure.py` and the
    `internal-export` verification area are removed from `main`, with every live mention in `AGENTS.md`, `README.md`,
    `.github/instructions/`, `.github/verification/` and a `CHANGELOG.md` entry. The export stays on the branch
    `feat/internal-export-demo` (today equal to `main` at `a0ec292`). Old plans in `doc/` keep their text (they are logs).
    — rejected: excluding `.livingprocess/` from the export, because the owner wants the export off `main`.
11. **The gate skips a card that another card in the change supersedes.** In `clerk.py gate` (with `--changed-since`
    and with no card named), a card whose id is the `supersedes:` value of another card in the same set gets no
    record and blocks nothing; the hold count for a person's approve still follows the whole chain. A held card with no
    superseding card in the set still blocks. — rejected: a separate plan, because `enforce` could never pass a pull
    request that revised a card.
12. **`setup_repo.py` never writes through a symlink.** Before any write (setup and `--update`), it refuses when the
    target or any folder between `--root` and the target is a symlink, or when the resolved path is outside `--root`,
    and writes nothing. Clerk and living-process versions go to 0.4.1; the Skills copy and the companion pull requests
    (LivingOS 7, livingprocess 1) are updated with `setup_repo.py --update`.

## Owner update 3 (2026-12-22): supersedes loops

13. **A supersedes loop skips nothing.** When cards in the set name each other in a loop through `supersedes:` (T-1 names
    T-2 and T-2 names T-1, or a longer loop), `clerk.py gate` keeps a record for every card of the loop, so each one is
    judged and can block. Cards outside a loop keep decision 11. — rejected: leaving it, because two cards written to
    name each other would make the gate pass with no record at all.

## Owner update 4 (2026-12-22): one fix round after the final change judging

The change judge held five cards at 1317099. The owner chose one fix round with two new cards, then a merge commit.

14. **The Clerk writes only to real files inside the root, and unusable input never stops it.** Records and locks are
    refused when the target or a folder between the root and it is a symlink, or when the resolved path is outside the
    root; otherwise the Clerk writes a temporary file and swaps it in. For a card outside `--root`, `card freeze`
    refuses only a `.lock` that is itself a symlink, because the caller chose that folder. A card or verdict it cannot use (a bad name, not
    UTF-8, a field of the wrong type, JSON nested too deep) becomes a blocking reason in the result, so shadow mode
    still exits 0 and the owner's approval still counts. — rejected: exit 2 on the first bad file, because a pull
    request could then turn the shadow check red and hide the owner's approval.
15. **The Clerk reads changed paths from Git as they are.** It uses `-z` and counts a rename as both paths. —
    rejected: `core.quotePath=false`, because Git still quotes some characters then.
16. **The planner may push once more after the approval push: the `judge-change` verdicts and nothing else,** after the
    review passes and before the pull request opens, only where `.livingprocess/config.json` exists. Dispatch leaves out
    a card that a newer card of the plan supersedes, and stops when the Clerk gives no record. A plan revised after its
    cards were frozen gets new cards. — rejected: leaving the verdicts out of the pull request, because CI could then
    never see them.
