# Plan 45 — `coder-handoff` picks the coder by cost, with a verified feedback loop

Status: implemented
Date: 2026-12-11
Branch: `feat/reasoning-handoff-haiku-coder`
Baseline: `main` at `5ca21a7015392fef5808dd994fc70859bf5697b0` (after plan 44, merged into this branch)
Target: `plugins/reasoning/skills/coder-handoff/SKILL.md`, `plugins/reasoning/skills/write-plan/` (`SKILL.md` and
`references/plan-template.md`), `.github/skills/skills-verification-kit/specs/` (the hand-off model),
`plugins/reasoning/README.md`, `AGENTS.md`, `CHANGELOG.md`, the `reasoning` version in its manifests, `catalog.json`
Coder: sonnet — rule text across several files and a change to the TLA+ model; design wording left to the coder

## Revision

The first version of this plan (approved 2026-12-10, built at `2fea154`, PR 123) kept the rule "the coder is at
least one tier below the planner" and added Haiku for mechanical plans. Codex found two faults in it:
- a Sonnet planner's plan that fails the checklist got `Coder: sonnet`, which the tier rule then refused;
- rule 11 counted a run that returns unfinished as a failure, but rule 4 and step 4 stop and report it, so that
  case never reached the retry or the escalation.

The user then changed the direction (2026-12-11, two messages):
1. Drop the tier rule. The coder is the model that gets the output for the lowest **total** cost: tokens, plus
   retries, plus the time spent waiting. Sonnet is cheaper than Opus at building; Haiku is cheaper only on
   repetitive work, and on a real plan it can cost more than Sonnet once its retries and the wait are counted.
2. Fix the escalation: **Haiku may fail 3 times, Sonnet 2 times** (Haiku runs at most 3 times, the 4th run is
   Sonnet; confirmed by the user).
3. The feedback loop between reviewer and coder **follows the verification plugin** (`verify-change`: evidence per
   acceptance criterion, one verdict, a JSON block), and guarantees **standardization, determinism and
   verification**.
4. **No known failure goes to CI unreported.** A check that cannot run for a missing tool, or any other failure
   already known, is fed back to the user before anything is pushed or a pull request is opened; it is never
   left for CI to find.

This version replaces every Decision of the first one. The commits already on the branch stay; the coder changes
their result to match this version.

## Goal

When this is done:
- `coder-handoff` picks the coder by cost, not by the planner's tier: Sonnet by default, Haiku only for plans
  that are mechanical and large, Opus only on the user's word;
- the loop is the same every time:
  - **standard**: coder and reviewer write the same report, `verify-change`'s, and a fix run gets one fixed gap
    format;
  - **deterministic**: the next step is a fixed function of the verdict, the failure's cause, the coder model and
    the failure count, written as one table;
  - **verified**: the planner verifies every run itself with the plan's own commands; the coder's report is
    evidence, never the verdict;
- a check that could not run or any other known failure goes back to the user before a push or a pull request,
  never silently to CI;
- Haiku gets 3 failed runs before Sonnet takes over, and Sonnet 2 before the user is asked;
- the pull request records every run (model, verdict, cause, tokens, time), so the user can see what each choice
  really cost.

## Decisions

1. **No tier rule.** Remove "the coder is at least one tier below the planner", the tier lists, the
   lowest-tier exception, and the need to learn the planner's model. The coder comes from the host's model
   family (one host runs one family's subagents); a host whose family has no ladder (Decision 3) asks the user.
   - Rejected: keeping the tier rule with exceptions, because the user's criterion is cost, and the tier rule
     both forbade the cheapest good choice (Sonnet under a Sonnet planner) and said nothing about cost.
2. **The coder is chosen once per plan, in the plan's `Coder:` line** (kept from the first version): written by
   the planner in `write-plan`, `Coder: <model> — <one-line reason>`, right after `Target:`, approved with the
   plan. A plan without the line gets the default.
   - Rejected: routing each plan step to its own model, because the branch is one contract with one coder at a
     time whose last commit sets `Status: implemented`.
3. **The ladder, cheapest first.** Claude: `haiku`, `sonnet`, `opus`. GPT on Copilot: `luna`, `terra`, `sol`.
   Fable and astra are not coders.
   - **Default: `sonnet` (GPT: `terra`)**, for every planner, Sonnet planners included, with no question.
   - **`haiku` (GPT: `luna`) only when every item holds;** otherwise, or when unsure, the default:
     1. every change is spelled out in the Decisions or Scope (files, and the exact edit or a rule that gives
        it); no design choice is left to the coder;
     2. the work is mechanical or repetitive: renames, moving or rewording given text, updating counts and
        lists, the same edit across many files, data processing with stated rules, look-ups;
     3. no new logic beyond what the plan spells out line by line;
     4. nothing sensitive: no security or permission code, no CI gate or workflow, no concurrency, no data
        migration, no change to a public interface other skills or users call;
     5. every acceptance criterion is a command or check with a clear pass or fail;
     6. **the work is large**: many files or many repeated edits, so the token saving is worth the risk of extra
        runs. A small edit goes to the default, because failed Haiku runs plus the wait cost more than Sonnet.
   - **`opus` (GPT: `sol`) only on the user's word:** the user names it, or picks it when the loop asks
     (Decision 7). A `Coder:` line naming it is shown to the user before dispatch and needs their yes.
   - A `Coder:` line or a user's choice outside the ladder (for example `fable`): say so and dispatch only after
     the user confirms.
4. **Standardization: one report format for coder and reviewer, `verify-change`'s.**
   - The dispatch prompt tells the coder to end every run, finished or not, with `verify-change` (verification
     plugin) on its branch against the plan's acceptance criteria, and to return its report (Markdown and JSON)
     as its final report. When the run stops early, the report adds one line, `Stopped: <cause> — <what was
     tried>`, with the cause from Decision 5.
   - The planner reviews every returned run with `verify-change` itself (step 5 today), whatever the coder
     reported, so the verdict is always the planner's (rule 10).
   - Without the verification plugin: the coder and the planner write the same tables by hand (checks, criteria
     with command, result and evidence, one verdict from `verified`, `verification incomplete`, `failed`, and the
     JSON block), and the planner names the plugin that provides `verify-change`.
   - Rejected: a report format of this skill's own, because two formats for the same facts drift, and the
     pull request already carries `verify-change`'s report (plan 43).
5. **Determinism: every failed run gets one cause, by fixed rules.** A run fails when it returns with `Status`
   still `approved` (unfinished), or when the planner's verdict is not `verified`. The planner sets the cause from
   its own report and the branch:

   | Evidence | Cause |
   | --- | --- |
   | A check or criterion `failed`, caused by this change | `capacity` |
   | Unfinished, and the coder could not make it work or ran out of turns or context | `capacity` |
   | Unfinished or stopped on a conflict between a Decision or the Scope and the code, or missing information, that the plan does not answer | `plan` |
   | A required check or criterion `not run` because a tool, credential, network or permission is missing (whether or not CI runs it) | `environment` |
   | A check `failed (pre-existing)`, shown failing on the base | none: not this run's failure; listed under Outside this change |

   When the coder says `plan` but the plan already answers the question, the cause is `capacity`, and the answer
   goes into the next run's gap list.
6. **No known failure is pushed or left to CI unreported.** The planner never opens or updates a pull request
   while its own report has a required check or criterion that is `not run` or `failed`, unless the user has
   seen that item and said what to do. A missing tool is an `environment` stop (Decision 5): the planner tells
   the user which check could not run, why, and the choices: they install the tool and the planner re-runs the
   check; or they accept, for that check by name, that CI runs it on the pull request. Only that answer lets the
   planner open the pull request with the check marked `not run locally — CI runs it, accepted by the user`.
   The same holds for the coder: its last push carries a report that names every `not run` or `failed` item; it
   does not push past a known failure silently. A red CI job on the pull request is a failed run with its cause
   from Decision 5, and is reported to the user too.
   - Rejected: opening the pull request and leaving locally unrunnable checks to CI without asking, as PR 122 and
     the first version of PR 123 did, because the user wants every known gap fed back before a push.
7. **The loop is one table, and the counters are per model.**

   | Verdict and cause | Model of the run | Failures on this model so far (this one included) | Next step |
   | --- | --- | --- | --- |
   | `verified` | any | — | open the pull request |
   | cause `plan` | any | — | stop; tell the user what in the plan is wrong or missing, with a proposed change; no retry |
   | cause `environment` | any | — | stop before any push or pull request; tell the user what could not run or failed and the choices of Decision 6; no retry |
   | cause `capacity` | haiku (luna) | 1 or 2 | retry on haiku (luna) with the gap list |
   | cause `capacity` | haiku (luna) | 3 | retry on sonnet (terra) with the gap list, no question |
   | cause `capacity` | sonnet (terra) | 1 | retry on sonnet (terra) with the gap list |
   | cause `capacity` | sonnet (terra) | 2 | stop; ask the user: one opus (sol) run, run the plan with `implement` themselves, or revise the plan |
   | cause `capacity` | opus (sol) | 1 | stop; tell the user, with the runs table |

   So a plan that starts on Haiku has at most five runs before the user is asked (3 Haiku, 2 Sonnet), and one on
   Sonnet at most two. An unfinished run is re-dispatched with `Status` still `approved`; a run on an
   `implemented` branch first sets `Status` back to `approved`, as today. A `plan` or `environment` stop resets
   nothing: after the user fixes it, the counters go on.
8. **The gap list is the JSON of the planner's report.** A retry's prompt carries:
   - the `criteria` and `checks` entries of the planner's `verify-change` JSON whose result is not `passed`,
     verbatim, with their evidence (a failing output excerpt of at most 20 lines);
   - for each, where the planner thinks the fix belongs (file and line when known) and the plan's answer when the
     coder raised a question the plan answers;
   - what earlier runs tried that did not work, taken from their reports, so it is not tried again.

   Nothing else changes between runs: same plan, same criteria, same commands.
9. **Verification is recorded.** The pull request body's `## Verification` carries the last `verify-change`
   report (as today) and a `Coder runs` table: run number, model, outcome (`implemented` or `unfinished`), the
   planner's verdict, cause, the subagent's tokens and duration when the host reports them (the Agent tool does),
   `not reported` otherwise. The report to the user carries the same table. This is the data for the next choice
   of coder.
   - Rejected: a separate lessons file in the repository, because it would be one more file to keep in sync; the
     pull requests already hold the history.
10. **The hand-off model follows Decisions 5–7.** In
    `.github/skills/skills-verification-kit/specs/HandoffProtocol.tla`:
    - an unfinished return can be re-dispatched (no longer only `PlannerReportsUnfinished`), counted with the
      review-fix rounds in one budget;
    - the budget constant is the most runs after the first, `4` (3 Haiku + 2 Sonnet = 5 runs); the model does
      not track which model runs, so the skill may stop earlier (a plan that starts on Sonnet stops after 2);
    - a stop for a `plan` or `environment` cause is a step to the same end state as the budget stop.
    The five invariants, the two mutants and the `Status` values do not change. Update the specs `README.md` and
    `tests/test_handoff_spec.py` only where they name what changed.
11. **The skill text.** In `coder-handoff/SKILL.md`: rule 11 is rewritten by Decisions 1–3; rule 4 and steps 4–7
    by Decisions 4–9, with the table of Decision 7 in the skill; the subagent prompt in the Output format asks for
    the report of Decision 4; the review result's `Coder:` line becomes the `Coder runs` table; the "host cannot
    run the coder" message names the coder from the plan. The frontmatter `description` drops "on a lower-tier
    model than the planner" (it becomes "on the coder model the plan names, Sonnet by default"). Remove what only
    the tier rule needed. `write-plan` step 5, its Output format example and the template's guidance for
    `Coder:` follow Decision 3.
12. **Docs, evals and version.** `AGENTS.md`'s hand-off paragraph and the `reasoning` README describe the cost
    rule and the loop, with no tier rule. The eval case `coder-handoff-hand-to-haiku` stays. `CHANGELOG.md`:
    rewrite this plan's entry. `reasoning` stays at 0.7.0 (not yet released). Rebuild `catalog.json`, since the
    description changes; the root catalog row does not mention tiers and stays.

## Scope

In:

- `plugins/reasoning/skills/coder-handoff/SKILL.md` (Decisions 1–11).
- `plugins/reasoning/skills/write-plan/SKILL.md` and `references/plan-template.md` (Decision 3).
- `.github/skills/skills-verification-kit/specs/` and `tests/test_handoff_spec.py` (Decision 10).
- `AGENTS.md`, `plugins/reasoning/README.md`, `CHANGELOG.md`, `catalog.json` (Decision 12).

Out:

- Changes to the `verification` plugin or to `implement`: the coder runs `verify-change` as it is.
- Haiku for the planner's own read-only side work: `AGENTS.md` already allows it.
- Measuring real costs by running plans on both models: the `Coder runs` table collects that data over time.
- Plan 44's branch, `catalog_url`, and the AgentInLoop pipeline.
- Running the eval suite.

## Baseline

| Existing (first version, with `main` at `5ca21a7` merged in) | Keep, change, or remove |
| --- | --- |
| `coder-handoff/SKILL.md` rule 11: tier rule, table, Haiku checklist, two-Haiku-failures escalation | Rewrite by Decisions 1–3 and 7; keep the checklist, add item 6 |
| `coder-handoff/SKILL.md` rule 4, steps 4–7: unfinished run reported and stopped; step 5 already runs `verify-change` | Change by Decisions 4–9 |
| `coder-handoff/SKILL.md` Output format: subagent prompt, `Coder:` line wordings | Change by Decisions 4 and 9 |
| `verify-change` report format and verdicts (`plugins/verification/skills/verify-change/SKILL.md`, Output format) | Reuse as is |
| `write-plan` `Coder:` line (template, example, step 5): "default sonnet (GPT: terra)" | Keep the line; add item 6 to the guidance |
| `HandoffProtocol.tla`: `PlannerReportsUnfinished`, `PlannerRedispatches`, `PlannerEscalates`, `MaxRounds = 2` | Change by Decision 10 |
| `tests/test_handoff_spec.py` `handoff_statuses()` reads backticked bullets of `coder-handoff` step 1 as `Status` values | Keep; add no such bullet to step 1 |
| `AGENTS.md` and `plugins/reasoning/README.md` text on "lower-tier model" | Change by Decision 12 |
| Eval case `coder-handoff-hand-to-haiku`, version 0.7.0; plan 44 made the tests derive case and grader counts from the files | Keep |

## Tech stack and constraints

Default. Markdown, JSON and TLA+. A `SKILL.md` never links outside its plugin, so `coder-handoff` names
`verify-change` in plain text and states the verdict names it relies on. TLC needs Java and the pinned
`tla2tools.jar`. They are missing on the planning machine today, so the `tlc` row will be `not run` there: by
Decision 6 the planner reports this to the user before opening or updating the pull request, and asks whether to
install them or to accept CI's `handoff_spec` job for that one check.

## Acceptance criteria

- [ ] No tier rule remains: `grep -n -i 'tier' plugins/reasoning/skills/coder-handoff/SKILL.md
      plugins/reasoning/skills/write-plan AGENTS.md plugins/reasoning/README.md` finds no rule about the coder's
      tier relative to the planner.
- [ ] A Sonnet planner's plan without a Haiku-shaped scope dispatches to Sonnet with no question — read rule 11.
- [ ] The dispatch prompt asks the coder to end every run with a `verify-change` report, and the planner runs
      `verify-change` itself on every returned run — read the Output format and steps 4–5.
- [ ] The cause table of Decision 5 and the loop table of Decision 7 are in the skill, and an unfinished run goes
      through them — read rule 4 and steps 4–6.
- [ ] Haiku retries on Haiku after failures 1 and 2 and moves to Sonnet after failure 3; Sonnet retries once and
      asks the user after failure 2; `plan` and `environment` stop with no retry — read the loop table.
- [ ] A retry's prompt carries the gap list of Decision 8 — read step 6.
- [ ] The pull request body and the report to the user carry the `Coder runs` table — read the Output format and
      step 7.
- [ ] A check `not run` for a missing tool stops the loop and goes to the user before any push or pull request;
      CI runs it only for a check the user accepted by name — read Decision 6's text in the skill.
- [ ] The model checks with the new budget — `python3 -m unittest tests/test_handoff_spec.py` passes, and TLC
      passes with both mutants still rejected (locally, or in CI's `handoff_spec` job if the user accepts that).
- [ ] The repository's required checks pass — the list in `.github/skills/skills-verification-kit/SKILL.md`, with
      `verify-change` for the verdict; `python3 tools/validate.py`; `python3 tools/build_catalog.py --check`.

## Risks

| Risk | How it is handled |
| --- | --- |
| The planner marks a subtle plan as Haiku-shaped, and Haiku burns 3 runs | Six-item checklist, "when unsure, the default"; the user sees the `Coder:` line before approving; the runs table shows the cost afterwards |
| A capacity failure is really a plan problem, and retries waste money | The cause table is applied by the planner from its own report, not the coder's word; a coder question the plan answers goes into the gap list |
| The coder skips `verify-change` or edits its report | The planner's own `verify-change` run is the verdict; the coder's report is only input to the gap list |
| The TLA+ change breaks the model or its mutants, and TLC cannot run locally | Reported to the user before any push of the review result (Decision 6); TLC runs where the user chooses |
| The loop stops more often on `environment` | Intended: each stop names the missing tool once; the user's per-check answer is recorded in the pull request |
| An edit to step 1 adds a bullet that `test_handoff_spec.py` reads as a `Status` value | Step 1 stays a `Status` routing list; the test catches it |
| `CHANGELOG.md` and the eval counts conflict with plan 44 | Rebase on `main` before merge; keep both entries |

## Open questions

None.
