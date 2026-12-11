# Plan 45 — `coder-handoff` picks the coder by cost, with a feedback loop that ends

Status: draft
Date: 2026-12-11
Branch: `feat/reasoning-handoff-haiku-coder`
Baseline: `main` at `c88ce3d69c81dc8e9e407fe895ff53efb3b1ce17`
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

On 2026-12-11 the user changed the direction:
1. Drop the tier rule. The coder is the model that gets the output for the lowest **total** cost: tokens, plus
   retries, plus the time spent waiting. Sonnet is cheaper than Opus at building; Haiku is cheaper only on
   repetitive work, and on a real plan it can cost more than Sonnet once its retries and the wait are counted.
2. Fix the escalation and give the reviewer and the coder a better feedback loop.

This revision replaces Decisions 1–9 of the first version. The commits already on the branch stay; the coder
changes their result to match this version.

## Goal

When this is done:
- `coder-handoff` picks the coder by cost, not by the planner's tier: Sonnet by default, Haiku only for plans
  that are mechanical and large, a stronger model only on the user's word;
- every coder run ends in a fixed-shape report, and every failed run (unfinished, or with review gaps) gets a
  cause: the plan, the environment, or the coder's capacity;
- only a capacity failure is retried, with a structured gap list, on a short model ladder with a run budget;
  a plan or environment failure goes to the user at once, because a stronger model cannot fix it;
- the pull request records every run (model, outcome, cause, tokens, time), so the user can see what each
  choice really cost.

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
     6. **the work is large**: many files or many repeated edits, so the token saving is worth the risk of one
        extra run. A small edit goes to the default, because one failed Haiku run plus the wait costs more than
        Sonnet would.
   - **`opus` (GPT: `sol`) only on the user's word:** the user names it, or agrees when the loop asks
     (Decision 6). A `Coder:` line naming it is shown to the user before dispatch and needs their yes.
   - A `Coder:` line or a user's choice outside the ladder (for example `fable`): say so and dispatch only after
     the user confirms.
4. **The coder's report has a fixed shape**, asked for in the dispatch prompt:
   - head sha and `Status` at the head;
   - one line per acceptance criterion: `met`, `not met` or `not run`, the command, and the result (an excerpt
     of at most 20 lines when it failed);
   - if the run stopped early: the cause, one of `plan` (a Decision or the Scope conflicts with the code, or
     information is missing), `environment` (a tool, network, permission or push failed), or `capacity` (the
     coder could not make it work, or ran out of turns or context), with what it tried;
   - the files it changed.
5. **Every failed run gets a cause, and the cause decides the next step.** A run fails when it returns with
   `Status` still `approved` (unfinished), or when the review finds a gap. The planner reads the report and the
   branch and sets the cause; the coder's own word is evidence, not the verdict (rule 10).
   - `plan`: stop and tell the user what in the plan is wrong or missing, with a proposed change. The plan
     changes only through the user (rule 2); no retry, no model change.
   - `environment`: stop and tell the user what failed and what they need to do. No retry, no model change.
   - `capacity`: retry (Decision 6).

   This replaces rule 4's and step 4's "unfinished: report to the user and stop": an unfinished run is now a
   failed run like any other, routed by its cause.
6. **Retry and escalation for `capacity` failures, with a budget of three runs per plan.**
   - The next run gets a **gap list**, numbered, one entry per gap: the criterion, the failing command and its
     output excerpt, the expected result, where the planner thinks the fix belongs (file and line when known),
     and what the previous run tried that did not work, so it is not tried again.
   - **Haiku (or luna) fails once:** the next run goes to Sonnet (terra), with no question. One failure shows the
     plan was not Haiku-shaped, and a second Haiku try would add waiting time for little saving.
   - **Sonnet (or terra) fails once:** one more Sonnet run with the gap list, because the gaps are now specific.
   - **Sonnet fails twice, or the plan has used three runs:** stop and ask the user, with the run table
     (Decision 7): one Opus (sol) run, run the plan with `implement` themselves, or revise the plan.
   - An unfinished run is re-dispatched with `Status` still `approved`, so it needs no reopening commit; a run
     on an `implemented` branch first sets `Status` back to `approved`, as today.
   - Rejected:
     - two Haiku tries before Sonnet (the first version), because the user counts waiting time as cost;
     - escalating on `plan` or `environment` failures, because a stronger model cannot fix them and would only
       spend more.
7. **The pull request records every run** under `## Verification`, in a `Coder runs` table: run number, model,
   outcome (`implemented`, `gaps`, `unfinished`), cause, the subagent's tokens and duration when the host
   reports them (the Agent tool does), and `not reported` otherwise. The report to the user carries the same
   table. This is the data for the next choice of coder.
   - Rejected: a separate lessons file in the repository, because it would be one more file to keep in sync; the
     pull requests already hold the history.
8. **The hand-off model follows Decisions 5 and 6.** In
   `.github/skills/skills-verification-kit/specs/HandoffProtocol.tla`:
   - an unfinished return no longer goes only to `PlannerReportsUnfinished`; the planner may re-dispatch it,
     counted against the same budget as a review-fix round;
   - the budget constant counts all runs after the first (today `MaxRounds = 2` counts review-fix rounds), so
     the planner stops and tells the user after three runs in all;
   - a stop for a `plan` or `environment` cause is a step to the same end state as the budget stop.
   The five invariants, the two mutants and the `Status` values do not change. Update the specs `README.md`
   and `tests/test_handoff_spec.py` only where they name what changed.
9. **The skill text.** In `coder-handoff/SKILL.md`: rule 11 is rewritten by Decisions 1–3; rule 4 and steps 4
   and 6 by Decisions 5 and 6; the subagent prompt in the Output format asks for the report of Decision 4; the
   review result's `Coder:` line becomes the `Coder runs` table of Decision 7; the "host cannot run the coder"
   message names the coder from the plan. The frontmatter `description` drops "on a lower-tier model than the
   planner" (it becomes "on the coder model the plan names, Sonnet by default"). Remove the cases the tier rule
   needed (asking for the planner's model, the tier lists). `write-plan` step 5, its Output format example and
   the template's guidance for `Coder:` follow Decision 3.
10. **Docs, evals and version.** `AGENTS.md`'s hand-off paragraph and the `reasoning` README describe the cost
    rule and the loop, with no tier rule. The eval case `coder-handoff-hand-to-haiku` stays. `CHANGELOG.md`:
    rewrite this plan's entry. `reasoning` stays at 0.7.0 (not yet released). Rebuild `catalog.json`, since the
    description changes; the root catalog row does not mention tiers and stays.

## Scope

In:

- `plugins/reasoning/skills/coder-handoff/SKILL.md` (Decisions 1–9).
- `plugins/reasoning/skills/write-plan/SKILL.md` and `references/plan-template.md` (Decision 3).
- `.github/skills/skills-verification-kit/specs/` and `tests/test_handoff_spec.py` (Decision 8).
- `AGENTS.md`, `plugins/reasoning/README.md`, `CHANGELOG.md`, `catalog.json` (Decision 10).

Out:

- Haiku for the planner's own read-only side work: `AGENTS.md` already allows it.
- Measuring real costs by running plans on both models: the `Coder runs` table collects that data over time.
- Plan 44's branch, `catalog_url`, and the AgentInLoop pipeline.
- Running the eval suite.

## Baseline

| Existing (at `2fea154`) | Keep, change, or remove |
| --- | --- |
| `coder-handoff/SKILL.md` rule 11: tier rule, table, Haiku checklist, two-Haiku-failures escalation | Rewrite by Decisions 1–3 and 6; keep the checklist, add item 6 |
| `coder-handoff/SKILL.md` rule 4, steps 4 and 6: unfinished run reported and stopped | Change by Decisions 5 and 6 |
| `coder-handoff/SKILL.md` Output format: subagent prompt, `Coder:` line wordings | Change by Decisions 4 and 7 |
| `write-plan` `Coder:` line (template, example, step 5): "default sonnet (GPT: terra)" | Keep the line; add item 6 to the guidance |
| `HandoffProtocol.tla`: `PlannerReportsUnfinished`, `PlannerRedispatches`, `PlannerEscalates`, `MaxRounds = 2` | Change by Decision 8 |
| `tests/test_handoff_spec.py` `handoff_statuses()` reads backticked bullets of `coder-handoff` step 1 as `Status` values | Keep; add no such bullet to step 1 |
| `AGENTS.md` and `plugins/reasoning/README.md` text on "lower-tier model" | Change by Decision 10 |
| Test count updates (97 cases, 243 graders), eval case, version 0.7.0 | Keep |

## Tech stack and constraints

Default. Markdown, JSON and TLA+. TLC needs Java and the pinned `tla2tools.jar`; where they are missing locally
the `tlc` row is `not run` and CI's `handoff_spec` job is the check.

## Acceptance criteria

- [ ] No tier rule remains: `grep -n -i 'tier' plugins/reasoning/skills/coder-handoff/SKILL.md
      plugins/reasoning/skills/write-plan AGENTS.md plugins/reasoning/README.md` finds no rule about the coder's
      tier relative to the planner.
- [ ] A Sonnet planner's plan without a Haiku-shaped scope dispatches to Sonnet with no question — read rule 11.
- [ ] A run that returns with `Status: approved` is routed by its cause (Decision 5), not only reported — read
      rule 4 and step 4.
- [ ] A `plan` or `environment` cause stops and goes to the user with no retry — read step 4 or 6.
- [ ] Haiku → Sonnet after one capacity failure; Sonnet → one more Sonnet; then the user is asked; at most three
      runs — read rule 11 or step 6.
- [ ] The dispatch prompt asks for the report of Decision 4, and the fix-run prompt carries the gap list of
      Decision 6 — read the Output format and step 6.
- [ ] The review result and the pull request body carry the `Coder runs` table — read the Output format and
      step 7.
- [ ] The model checks with the new budget — `python3 -m unittest tests/test_handoff_spec.py` passes, and CI's
      `handoff_spec` job passes (TLC, with both mutants still rejected).
- [ ] The repository's required checks pass — the list in `.github/skills/skills-verification-kit/SKILL.md`;
      `python3 tools/validate.py`; `python3 tools/build_catalog.py --check`.

## Risks

| Risk | How it is handled |
| --- | --- |
| The planner marks a subtle plan as Haiku-shaped | Six-item checklist, "when unsure, the default"; the user sees the `Coder:` line before approving; one failure moves to Sonnet |
| A capacity failure is really a plan problem, and retries waste money | The planner sets the cause from the report and the branch, not the coder's word; the three-run budget caps the loss |
| The TLA+ change breaks the model or its mutants, and TLC cannot run locally | CI's `handoff_spec` job runs TLC on the pull request; the review waits for it |
| An edit to step 1 adds a bullet that `test_handoff_spec.py` reads as a `Status` value | Step 1 stays a `Status` routing list; the test catches it |
| `CHANGELOG.md` and the eval counts conflict with plan 44 | Rebase on `main` before merge; keep both entries |

## Open questions

None.
