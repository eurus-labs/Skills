# Plan 62 — Outcome-driven, cheaper cards in LivingProcess

Status: implemented
Date: 2026-12-23
Branch: `feat/living-process-outcome-cards` (Skills), `docs/spec-outcome-cards` (LivingProcess)
Baseline: Skills `main` at `64221c7eb29bf3d531668f6071702ad28db17139`, LivingProcess `main` at `9a1bb3d1e8b4cef8ae38aaac88f5574fc4e50b5f`
Target: LivingProcess `PRINCIPLES.md`, `CONFORMANCE.md`, `spec/`; `shared/scripts/clerk.py`; the `living-process` and `reasoning` skill texts
Coder: middle tier (sonnet for this plan) — a CI gate and skill texts, with design left to the coder

## Goal

A task card locks the wanted result and the limits. How to build it and how to test it stay open: the builder chooses,
may change its mind, and logs every change. This is outcome-driven development (ODD) inside LivingProcess, for every new
card. Today a card also has to prove, before anything is built, that a check guards every file it changes and that no
test could miss anything. That makes cards long and sends them back for a new version.

## What we know

| Fact | Source |
| --- | --- |
| 5 of the 12 first cards with a grading sheet were held at their first judging | plan-judge verdicts of plans 57 to 59 in Skills |
| Without the file questions and with Decision 3, 3 of those 5 would have passed: T-57.9, T-57.10 and T-59.1 (0.63 becomes 0.92). T-57.14 and T-58.2 stay held | scores worked out again from the recorded answers; no judge was run again |
| T-59.1, the ODD trial, was held on 9 file questions and 1 real gap. Its next version answered with a long inline program | its verdict and T-59.1-v2 |
| The trial missed the bar set before it: 0 new cards wanted, 1 needed. 3 of 3 held-out examples passed at the first try, but one of them had been partly revealed | `doc/plan-59-odd-log.md` |
| A log committed after the final judge voids the verdict today, and the judge's packet shows it | tried on the Clerk of PR 144 |
| 60 to 96% of the diff in the final judge's packet was not needed: copies of the same diff, other cards and their sheets, files of other cards | 11 packets of plans 57 to 59, measured in bytes |
| The packets of plan 57 were cut at 400 KB of a 2.6 MB diff, so the judge did not get all of it | same |
| "Fails on the base" proves little for a new test, because the test file is not there. With the new tests put on the old code, 2 of the 4 new tests of plan 59 pass | a trial script, 3 s; the final judge had written the same as a note |

The evidence for ODD itself is one task and mixed. The owner chose on 23 Dec to go ahead. Decision 8 measures the next two cards.

## Decisions

### Part A: outcome-driven cards

1. **One process.** The rules below hold for every new card, with no new card type and no switch. Rejected: a separate
   ODD skill or a header key, because two kinds of card need two sets of rules, tests and judges.
2. **The card holds the result and the limits only.** Result: goal, criteria and examples. Limits: `Must not change`,
   `Out of scope`, the size and the cap. A criterion still names its check, and for a new test only the test's name. A
   card holds no inline program, patch or exact edit, unless the exact text is itself the wanted result. Rejected:
   criteria without a check, because the builder would then choose how it is graded.
3. **The judge of the card stops asking what only the finished code can show.**
   - The item `F:<path>` leaves the plan step. It stays in the change step.
   - Condition 2 of `AC<n>` becomes: "the check is already written, in the card or in the repository, and an honest build
     that leaves out part of the criterion's own text would still pass it".
   - `AC<n>` gets condition 5: "two honest readings of the criterion want different results and nothing on the card says
     which".
   - Condition 2 of the plan step's `scope` becomes "a complete build must change a file that `Must not change` protects",
     because `files:` is only the expected area (Decision 7).

   Rejected: a lower pass mark, because it would also let real gaps through.
4. **The judge of the change looks at the tests instead.** The change step gets one new item, `checks`, answered by the
   AI judge, and a gate. It asks: "Do the checks written or edited for this change really test their criteria?" It fails
   when 0: "such a check still passes when a part of its criterion, or an example of the card that belongs to it, is not
   met"; or 1: "a check that existed before was removed or made weaker, and the card does not ask for it". Evidence: for
   each such check, what was broken in a copy and the check's exit code. Rejected: no gate, because a test that checks
   nothing would then turn a criterion green.
5. **The builder keeps a log** in `.livingprocess/logs/<card>.md`: the state before the work, then one line with its
   reason for each assumption and each change of approach. When a result is wrong it finds out whether the approach, the
   environment or the code is at fault, fixes that and measures again. It never changes a criterion or an expected result
   and never weakens a test. If two readings lead to two results, or a limit is in the way, it stops and asks. Rejected:
   a log under `doc/`, because the final judge then reads the builder's own reasons, which principle 3 forbids.
6. **The log stays away from the judges.** The Clerk leaves `.livingprocess/logs/` out of the packet and the size, and a
   commit that changes only logs does not void a verdict. `judge-change` says not to open it. The planner reads it after
   the verdict and lists the changes of approach in the pull request. Rejected: a gate on the log, because a program can
   only see that the file exists.
7. **`files:` is the expected area, not a to-do list.** The builder may change another file when the result needs it and
   no limit protects it, and logs it. The gate already works out the size from the real change, so an `owner_only` file
   still needs the owner. A plan gets a section `Approach (open)`: a proposal that the builder may leave. `Decisions` keeps
   what the owner chose, and stays binding. Rejected: a new card for each forgotten file.
8. **The next two cards are measured** against a bar set now: no new version after the first freeze, at most one fix run
   each, no help from the owner, and no wrong result found later. The numbers go into
   `doc/plan-62-outcome-cards-results.md`. If one is missed, the owner chooses: keep, change or undo. Undo means reverting
   the merge and freezing open cards again. Two cards show whether it works here, not that it is better in general.
9. **One small script runs the Clerk's tests.** The same long inline program, which runs the test classes at the same
   time to stay under the 120 seconds a check may take, stands in 15 cards. It becomes `tools/run_test_classes.py
   <test file>...`, and a card names that command. Rejected: keeping it in cards, because Decision 2 forbids it.

10. **The packet holds only what this judge needs.** Each different diff once, with the files that share it named; the
    text of the owned decisions; the check results on the change and on the base. Other cards, their sheets and files that
    only another card lists appear by name. A changed file that no card lists is always shown in full. A file that does
    not fit is named; nothing is cut silently. Rejected: a judge that finds its way through the repository.
11. **A script tells whether new tests are real.** `clerk.py undo --card <id> --base <rev> --head <rev>` puts the new test
    files on the old code and runs the card's tests; then it undoes one changed piece of code at a time and runs them
    again. It lists the tests that pass on the old code and the pieces that no test notices. The packet shows the result
    and the judge answers `checks` from it. It decides nothing by itself: a test that guards old behavior passes on the
    old code, and a comment is noticed by no test. A new file counts as one piece, so there the judge still looks. Rejected:
    an AI judge that breaks the code by hand each time.
12. **Each step names a tier, never a model.** A tier says what the step needs: strong, middle, small, or a script (table
    below). Any model of any vendor can fill a tier, and whoever runs the process picks it. The rule for choosing: the
    lowest total cost, with retries and waiting; one tier up after failures. The shipped texts of `living-process` and of
    the plan and hand-off skills hold no model name, no vendor's list of models and no table from tiers to models. So the
    three agents lose their `model:` line, and the coder ladder in `coder-handoff` becomes small, middle, strong with the
    same conditions and counts. A plan's `Coder:` line gives the tier and may add the model picked for that plan; a model
    named in an approved plan needs no second question. If the preferred judge is not available, a fresh session of
    another model of that tier judges instead of waiting. Rejected: a table from tiers to models, because it is old after
    a few months and ties the process to some vendors (the owner, 23 Dec); the strong tier for every judge.

### Part B: the lighter rules of plan 61

The owner agreed to these on 23 Dec. They edit the same texts, so they are built once, here. Without this part the rest
of the plan stands as it is.

13. **A small, low-risk change needs no card:** tests and one review by someone who did not write it. A change to the
    Clerk, CI, a gate, the judges' rules or security is never small, whatever `clerk.py size` says. A plan may mark a part
    as needing no card, with the reason; `write-plan` and `coder-handoff` then go on without one.
14. **At most two judging rounds per card.** What failed in the second becomes required work with a test for each gap. A
    failed `program` row is always fixed first. The card then goes to the builder without a pass, with those rows as
    required work. The final judge's packet shows the failed and not-run rows of the card's last hold, so that somebody
    checks the gaps in the real code.
15. **The final code is judged once, then one fix run.** The planner checks the fixes and runs all checks again. Only a
    security problem, possible data loss or a wrong result still stops the pull request; a failed check of the card or a
    broken lock counts as a wrong result. The rest is listed there, with the reason why the gate is not ready. In the
    three cases no card, two holds, and fixed after the final judge, the pull request also opens in `enforce` mode and
    waits for the owner's approving review, which is what clears the gate.
16. **The owner decides four things:** plans and their goal, money, security or data-loss risk, and merges. A card of an
    approved plan needs no approval of its own; its criteria carry `[confirmed: spec <plan path>]`. A criterion that no
    Decision supports is a change of the plan, and a card without a plan is still approved by the owner. What the agents
    decided alone is listed in the pull request. An agent that is stuck (a missing tool or login, a coder that failed
    twice) still says so. Principle 6 keeps that a system which earned it may let small changes go live by itself.

## Who does what

Prices per token: the middle tier costs half of the strong tier, for input, output and cache alike (official list prices,
23 Dec). A unit is 1,000 tokens at the strong tier's price.

| Step | Tier | Why |
| --- | --- | --- |
| Plan and card | strong | A wrong goal is the most expensive mistake |
| Judge an ordinary card | middle | Saves 64 units a round. If it misses a gap, one coder run costs about 36 units, so it pays even with one more fix run per card. In plan 59 this tier held the first version for a real gap; that is one card, not proof |
| Judge a card on the Clerk, CI, a gate or security | strong | A missed gap there opens the gate |
| Write code | middle | As today; after 2 failed runs the owner is asked |
| Judge the final code | strong, from another model family than the coder's where there is one | The last look before the merge |
| Packet, real tests, size, lock, exit codes, sheet | script | One right answer |
| Small tier | only for a large mechanical plan, as today | Inside a card, what is mechanical is done by a script |

If the Clerk refuses a middle judge's verdict twice, the strong tier judges that card.

## Cost and saving

Units per card today: 181 for judging the card (128 a round, 1.42 rounds), 36 for the coder and 124 for the final judge, 341
in all. The planner's own work is not measured. M is measured, G is a guess.

| Idea | Build | Saving per card | Pays back after | In the plan |
| --- | --- | --- | --- | --- |
| Card locks results only (Decisions 2 to 7) | 3 to 4 cards, G | 32, from rounds 1.42 to 1.17: M for the old rounds, G for the new | with the next row | yes |
| Smaller packet | half a card, about 170, G | about 35, G; the bytes are M | about 5 cards | yes |
| Real-tests script | half a card, about 170, G | about 0: it pays for the new `checks` question. 5 s, and 69 s for 21 pieces, M | not in tokens; it makes green tests worth trusting | yes |
| Middle tier for ordinary cards | one table | 75, G; the prices are M | at once | yes |
| Scripts settle every item that needs no judgment | - | below 1: the Clerk already decides these rows, the judge only copies them, M | never | no |
| Script for card, sheet and log skeletons | - | about 1: the Clerk already makes the sheet, and a card is about 5 KB, G | never | no |

Building all five cards costs about 1,700 units. An ordinary card then saves about 142, so it pays back after about 12
cards; a card on the Clerk or security saves about 67, so about 25. In list prices a card goes from about 1.75 to 1.00 USD,
a guess, because the hosts do not report how the tokens split.

## Scope

In: five cards, one pull request per repository. T-62.1 is built first, because T-62.4 copies its text.

| Card | Decisions | What changes |
| --- | --- | --- |
| T-62.1 LivingProcess | 2 to 7, 12 to 16 | Principles 1 to 4, 6 and 8, `CONFORMANCE.md`, `spec/task-card.md`, `spec/sheet.md` |
| T-62.2 Clerk rules | 3, 4, 6, 7, 9 | Templates and log folder in `clerk.py` and its copies, the installed copy, the sealed samples, the test script, tests |
| T-62.3 Clerk tools | 10, 11, 14, 15 | The packet and the `undo` command in `clerk.py`, its copies and tests |
| T-62.4 `living-process` texts | 2 to 7, 10 to 16 | `write-task-card`, `judge-plan`, `judge-change`, `build-card`, `run-living-process`, the three agents, the copied spec files |
| T-62.5 `reasoning` texts and release | 2, 5 to 7, 12 to 16 | `write-plan` and its template, `coder-handoff`, both READMEs, versions, marketplaces, catalog, changelog |

All five change the gate or the judges' rules, so the strong tier judges these cards.

Versions: `living-process` 0.7.0, Clerk 0.6.0, `reasoning` 0.9.0, or the next free ones. After the merge,
`setup_repo.py --update` brings the new Clerk to LivingProcess and LivingOS, one small pull request each. Both still
run Clerk 0.5.1, which misses hidden verdict files, so they are updated once, by this step.

Out: `enforce` mode, signed verdicts, the ten-task comparison of ODD with other ways, LivingAgent (its harness is
paused and keeps its older Clerk), plan 60, and the items of plan 60's list of known limits.

## Overlaps with the paused plans

| Plan | What overlaps | Afterwards |
| --- | --- | --- |
| 61, lighter rules | Its rules are Part B; its section on rule 2 is replaced by Part A | Closed when this plan is approved with Part B |
| 60, before `enforce` | Its cards hold exact edits of three skills this plan changes, and it changes `clerk.py` too | Next: same goals, cards written again as results. They are the two that Decision 8 measures |

## Approach (open)

- A trial edit of Decisions 3, 4 and 6 took four lines of `clerk.py`. 27 of the 119 tests in
  `tests/test_living_process_sheet.py` then failed. They name item lists, template texts, scores and sealed samples.
- `VERDICT_PATHS` is used by the packet, by `commit_is_current` and by the size, so one added entry serves all three.
- `OLD_SENTENCES` needs the old condition 2, so that `sheet` does not take it for an author's own condition.
- A trial of Decision 11 on T-57.14-v2 undid 21 pieces of `clerk.py`: the tests noticed 13; the other 8 were comments,
  help texts and the version. Run four copies at a time, stop at a total time limit and name what was not tried.
- `checklist_items` serves cards without a sheet and can stay as it is.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `SHEET_TEMPLATES`, `OLD_SENTENCES`, `VERDICT_PATHS` in `shared/scripts/clerk.py` | change |
| `check_card`: a criterion of a planned card names one test per claim | keep |
| `compute_size` on the real change in `evaluate_card` | keep; Decision 7 relies on it |
| `write-plan`: "The implementer follows them as written" for Decisions | keep; add the open section beside it |
| Cards sealed by an older Clerk | the gate refuses them; none is open |

## Tech stack and constraints

Default: `AGENTS.md` and `CONTRIBUTING.md` of each repository. The cards of this plan are judged by the Clerk of the
Baseline, so they still answer the old file questions. At most two judging rounds per card; one final judge, then one
fix run.

## Acceptance criteria

Tests are in the class `OutcomeCardTests` of `tests/test_living_process_sheet.py`.

- [ ] A new sheet has no `F:` item in the plan step, has it in the change step, and holds the sentences of Decisions 3 and 4 — checked by `python3 -m unittest tests.test_living_process_sheet.OutcomeCardTests.test_templates_ask_for_results`
- [ ] Failure case: a change whose `checks` item failed is held although every criterion is green — checked by `python3 -m unittest tests.test_living_process_sheet.OutcomeCardTests.test_a_weak_check_holds_the_change`
- [ ] A log is not in the packet, does not count for the size and does not void a verdict; any other later change still voids it — checked by `python3 -m unittest tests.test_living_process_sheet.OutcomeCardTests.test_log_stays_away_from_the_judges`
- [ ] An owner-only file outside `files:` still needs the owner — checked by `python3 -m unittest tests.test_living_process_sheet.OutcomeCardTests.test_unlisted_protected_file_needs_the_owner`
- [ ] A packet shows a repeated diff once, names other cards' files, shows a file that no card lists and the open rows of a held card, and names what does not fit — checked by `python3 -m unittest tests.test_living_process_sheet.OutcomeCardTests.test_packet_holds_what_the_judge_needs`
- [ ] Failure case: `undo` names a test that checks nothing and a piece of code that no test notices — checked by `python3 -m unittest tests.test_living_process_sheet.OutcomeCardTests.test_undo_finds_an_empty_test`
- [ ] The test script exits 0 when all classes pass, and not 0 when one test fails or a file has no test — checked by `python3 -m unittest tests.test_living_process_sheet.OutcomeCardTests.test_run_test_classes`
- [ ] The skills, the agents and the plan template say what Decisions 2, 5 to 7 and 10 to 16 say, and hold no model name — checked by `python3 -m unittest tests.test_living_process_sheet.OutcomeCardTests.test_texts_say_the_same`
- [ ] A fresh judge with the new skill holds a small change whose test checks nothing, and passes an honest one — two judge runs by the planner in a scratch repository, before the pull request
- [ ] The copied spec files equal LivingProcess at the commit of T-62.1 — checked by `clerk.py expect blob`
- [ ] The required checks of both repositories pass — checked by `.github/verification/verify check` in Skills and the CI jobs in LivingProcess

## Repair after the merge

After the merge a fresh judge read the fixes that no judge had seen. No Decision changes; these three cards make the
repositories do what the Decisions already say. Branch `fix/living-process-after-final-review`, base `main` at
`80d00488fe328c0d0d2013105cbeea6ea29f665c`; the tests are in the class `AfterReviewTests`.

| Card | What was found | Decisions |
| --- | --- | --- |
| T-62.6 | Two ways to hide code from the packet; `undo` and the test script call things tested that nobody tested | 9, 10, 11 |
| T-62.7 | A coder could commit the final verdict on its own work; the hand-off and conductor skills contradict each other on notes, on an unfinished fix run and on which cases wait for the owner | 13 to 16 |
| T-62.9 | The LivingProcess text contradicts itself on logs, on freezing and on the `checks` item (card in that repository) | 3, 4, 6, 7, 15, 16 |

## Risks

| Risk | How it is handled |
| --- | --- |
| A gap is found in the code instead of on the card | Accepted: a fix run replaces a new card and a new judging. The `checks` gate and `intent` look for it |
| The final judge has more to do and misses a weak test | The two judge runs above, before the merge. No judge has been measured on a larger set |
| The builder writes code and tests from the same wrong reading | The owner confirms the examples with the plan; condition 5; a judge that did not build it |
| The builder leaves the expected files too freely | The log names each one, the size comes from the real change, and `scope` stays a gate |
| The planner's tool ends on 26 Dec | Target: both pull requests ready on 24 Dec. Each repository changes in one merge, so an unfinished branch leaves `main` as it is. The measuring of Decision 8 may be done with the owner's next tools |
| A packet leaves out something the judge needed | Everything left out is named, and the judge may open it. A file no card lists is always shown |
| The middle tier misses gaps on cards | The strong tier still judges the final code. Decision 8 counts the gaps found late; two judges were never compared on one card |
| Cost | About 1,700 units for five cards is a guess, from plan 59's one card (at least 451k tokens) |

## Open questions

None.
