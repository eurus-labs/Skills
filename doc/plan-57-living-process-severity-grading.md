# Plan 57 — Grade living-process judge findings by severity

Status: draft
Date: 2026-12-22
Branch: `feat/living-process-severity-grading`
Baseline: `main` at `a0ec292ca8c6ab895b30b3cbfaac7ea779f0553c`. The plan builds on the living-process plugin as Skills
PR 139 (branch `feat/living-process-auto-gates`, head `c8cd8fa72fb32a80e9e1ed63c8413cb812bfcccb`, Clerk 0.4.1) will
release it. Building starts only after PR 139 is merged: the coder rebases this branch on the new `main` and re-checks
the Baseline table first.
Target: `shared/scripts/clerk.py`, `shared/references/livingprocess/verdict*`, `plugins/living-process/` (judge-plan,
judge-change, build-card, run-living-process, calibrate-judges, the three agents, evals), `tests/test_living_process.py`;
the LivingProcess repository's `spec/`; the installed Clerk copies in the companion repositories.
Coder: sonnet — new Clerk rules, schema and skill text across three repositories; some design is left to the coder

## Goal

Today an AI judge in living-process holds the work for any finding, however small (`verdict.md`: "An AI verdict is
`pass` only if every row is `passed` or `not applicable`"). Rounds do not settle: on Skills PR 139, 12 of 14 card
verdicts were holds; on LivingAgent plan 3 the change judge held 4 rounds in a row with 18 suspected bugs, most of them
reachable only by unusual input (year 9999, `NaN` in JSON, Ctrl+C inside a thread start). The owner asked that the judge
grade the way the Skills repository grades. When this plan is done, every finding carries a severity taken from the
`review-code` skill's ladder (Blocking, Should fix, Nit), an AI judge holds only on a Blocking finding or a check it
could not run, and the lighter findings travel with the work as notes for the owner to decide at merge.

## Decisions

1. **The scale is `review-code`'s severity ladder** (`shared/references/review-standard.md`, "Severity ladder"):
   Blocking, Should fix, Nit, with its two rules "a finding you cannot attach a concrete failure scenario to is a nit at
   most" and "report no blocking findings plainly; do not manufacture findings". This is the planner's reading of the
   owner's "follow the Skills repo's grading" (22 Dec 07:56Z); the owner confirms it by approving the plan.
   Rejected: `verify`'s verdicts (`verified` / `verification incomplete` / `failed`), because any failing criterion is
   `failed`, which is what living-process does today and changes no outcome; `tools/run_eval.py`'s scoring (weighted
   share of `correct` graders, `risk: top` sent to a person), because it turns a yes/no gate into a number, grades
   graders rather than findings, and the LivingProcess rule "scores are notes; they never decide anything" forbids it.
2. **Severity lives in the verdict file, in a new format `livingprocess.verdict/1`.** Each `failed` row and each
   `suspected_bugs[]` item gets `severity`: `blocking`, `should-fix` or `nit`. A `blocking` or `should-fix` item also
   needs `scenario`: the input or state that breaks it and the result, as `review-code` asks. `not run` rows carry no
   severity. Rejected: severity as words inside `reason`, because the Clerk could not count it; changing format `/0`
   in place, because an old Clerk would then misread a new verdict instead of refusing an unknown format.
3. **The verdict rule.** An AI verdict is `hold` exactly when it has at least one `blocking` item or one `not run` row
   ("no evidence, no pass" is unchanged). Otherwise it is `pass`, even with `should-fix` and `nit` items.
   `clerk.py verdict check` refuses a `/1` `pass` that holds a `blocking` item or a `not run` row, and a `/1` `hold`
   that holds neither (a hold must name a blocking reason, so a judge cannot hold on nits). Rejected: a third verdict
   word such as `pass-with-notes` (review-code's "approve with fixes"), because every count in the spec, the Clerk and
   the records would change, while `pass` plus a notes list gives the same result.
4. **Fixed blocking cases the judge cannot grade down**, enforced by `clerk.py verdict check` for `/1`:
   - change judge: every `failed` row is `blocking` (its rows are the card's own named checks, `scope` and `security`).
     A problem the judge finds with its own probes beyond the card's checks goes to `suspected_bugs[]` with a severity.
   - plan judge: a `failed` `size`, `one-run` or lock row is `blocking`.
   The skill text adds, for the plan judge, that these are always Blocking: an acceptance criterion with no runnable
   check, a check that passes on the base (cannot fail), a decision text or file behavior with no check at all, no
   `Must not happen` example.
5. **The ladder for everything else**, written into judge-plan and judge-change with examples from today's verdicts:
   - **Blocking**: the failure happens in normal use: on an input, event or environment that the card, the plan, the
     repository's review checklist (decision 7) or ordinary use produces without anyone trying to break it; or a
     security hole an outside party can reach (named by CWE, as `review-code` does).
   - **Should fix**: a real defect that needs unusual input or timing (year 9999, `NaN` in JSON, an unpaired surrogate,
     Ctrl+C inside a one-millisecond window), or, for a card's check, a loophole that only a builder writing
     deliberately wrong content would pass (for example a CHANGELOG line that says the export was *not* removed). The
     change judge sees the real diff later, so the plan judge does not need adversary-proof checks.
   - **Nit**: no concrete failure scenario, or wording.
   The plan judge also learns that a check which fails on the current tree only because the card is not built yet is
   the expected state, not a finding (PR 139 had such rows marked `failed`, for example T-55.4 `AC1` "Exit 1 on the
   base, with all eight paths present").
6. **Lighter findings travel as notes.** `clerk.py gate` copies every `should-fix` and `nit` item of the verdicts it
   counts into the card's record as `notes` (`severity`, `summary`, verdict file), and prints them; run-living-process
   puts them in the pull-request body under "Judge notes (not blocking)"; build-card and card-coder fix only Blocking
   items and `not run` rows in the fix loop. What the owner does with the notes is open question 1.
7. **A repository can name its own "normal use"** in an optional `.livingprocess/review-checklist.md`, the way
   `review-code` reads a repository's review checklist. `clerk.py packet` copies it into the packet under
   `## Review checklist`; a finding that matches an item there is Blocking. A missing file changes nothing. Rejected:
   a list inside `config.json`, because judges read prose and the file is easier for the owner to edit.
8. **Old verdicts keep their meaning.** The Clerk still reads `/0` verdicts with the old rule (every `failed` row and
   every suspected bug counts as blocking), so verdicts already committed in the four repositories stay valid. Judges
   write `/1` from Clerk 0.5.0 on.
9. **The spec changes first.** The verdict format is owned by the LivingProcess repository (`spec/verdict.md`); the
   Skills copy in `shared/references/livingprocess/` names the source commit in its header. Part A changes the spec,
   Part B updates the copy to that commit. `PRINCIPLES.md` principle 4 ("an AI judge may only pass or hold") stays
   as it is.
10. **Clerk and plugin version 0.5.0** (new format and rules); `setup_repo.py --update` (from PR 139) brings the
    installed Clerk copies up to date.

## Scope

In:

- Part A, LivingProcess repository: `spec/verdict.md` (format `/1`, `severity`, `scenario`, the new rule, the fixed
  cases, the `/0` reading), `spec/calibration.md` (a sample may plant a should-fix-only problem; a judge that holds it
  counts as a false hold), `CONFORMANCE.md` if it quotes the old rule, `CHANGELOG.md`.
- Part B, Skills: `shared/scripts/clerk.py` (constants, `check_verdict`, packet review checklist, record `notes`,
  `gate` output, `calibrate` counting should-fix-only samples), `shared/references/livingprocess/verdict.md`,
  `verdict.schema.json` and `calibration.md` (copied from Part A's commit), the materialized copies
  (`python3 tools/materialize.py`), `plugins/living-process/skills/{judge-plan,judge-change,build-card,run-living-process,calibrate-judges}/SKILL.md`,
  `plugins/living-process/agents/*.agent.md`, `plugins/living-process/evals/{judge-plan,judge-change}/` (new cases,
  not run), `plugins/living-process/README.md`, plugin and marketplace manifests (0.5.0), `catalog.json`,
  `CHANGELOG.md`, `tests/test_living_process.py`, `.livingprocess/bin/clerk.py` via `setup_repo.py --update`.
- Part C, after Part B merges: `setup_repo.py --update` in LivingOS, livingprocess and (if already set up) LivingAgent,
  one pull request each; LivingAgent also gets `.livingprocess/review-checklist.md` if the owner says yes to open
  question 3.

Out:

- A cap on the number of judge rounds or a "stop after N holds" rule for the change step. The severity rule should
  settle most rounds; a cap is a separate decision if it does not.
- Re-judging today's verdicts or PR 139's cards. PR 139 finishes under Clerk 0.4.1 and its rules.
- Running the paid judge evals or a paid calibration run (open question 2).
- Any change to `review-code`, `verify` or `tools/run_eval.py`.
- The person-approve rule for the plan step (stays as PR 139 releases it).

## Baseline

Checked on PR 139's head `c8cd8fa`. The coder re-checks each line after PR 139 merges.

| Existing | Keep, change, or remove |
| --- | --- |
| `shared/scripts/clerk.py` `VERSION = "0.4.1"`, `FORMAT = "livingprocess.verdict/0"` (lines 33-34) | change: 0.5.0, accept `/0` and `/1` |
| `shared/scripts/clerk.py` `check_verdict` (line 632): refuses a `pass` beside a `failed` or `not run` row (line 694) | change: the `/1` rule of decisions 3 and 4; keep the `/0` rule |
| `shared/scripts/clerk.py` `cmd_packet` (line 575), `evaluate_card` (line 819), `cmd_gate` (line 1005), `cmd_calibrate` (line 1082) | change: review checklist, record `notes`, gate output, should-fix-only samples |
| `shared/references/livingprocess/verdict.md` "Rules": "An AI verdict is `pass` only if every row is `passed` or `not applicable`" | change, copied from Part A |
| `shared/references/livingprocess/verdict.schema.json` (`format` const `/0`) | change: `/0` or `/1`; `severity`, `scenario` |
| `plugins/living-process/skills/judge-plan/SKILL.md` and `judge-change/SKILL.md`: "Any `failed` or `not run` row means `hold`" | change: the ladder of decision 5, the fixed cases of decision 4, the no-manufacture rule |
| `shared/references/review-standard.md` severity ladder | keep; the judge skills quote it, they do not change it |
| `.livingprocess/records/<card>.json` (`card`, `status`, `stage`, `outcome`, `ready`, `reasons`, ...) | change: add `notes` |
| `tests/test_living_process.py` | change: add the tests of the acceptance criteria |

## Evidence from today's verdicts

The planner's own first reading (not yet confirmed by the owner) of the real verdicts, to show what the scale changes.

LivingAgent `feat/board-agent-status`, card T-3.1-v2, change judge (Codex), 18 suspected bugs over 4 rounds:

| Round (commit) | Today | Blocking under this plan | Should fix / Nit | Outcome under this plan |
| --- | --- | --- | --- | --- |
| 1 (`cc78134`) | hold | `scope`: a file under `docs/runbooks/` added against the card's `Must not change` | 5 (slow-rebuild budget, missing-field entries, nested message, Ctrl+C in join, U+2028) | hold |
| 2 (`63cfbf9`) | hold | none | 4 (append delay 1.6 s, missing event fields, Ctrl+C in thread start, ESC sequence in a local note) | **pass** with 4 notes |
| 3 (`5cea20d`) | hold | Vietnamese text ("Đ") lost when Windows Python reads stdin as CP1252: the owner's normal use | 5 (`NaN` twice, Ctrl+C in child creation, year 9999, unpaired surrogate) | hold |
| 4 (`e655b06`) | hold | none | 3 (Ctrl+C in final emit, heartbeat spacing, invalid UTF-8 repaired) | **pass** with 3 notes |

Honest cost: round 2 would have passed, and the "Đ" bug was first found in round 3. Decision 7 is the guard: with
"non-ASCII text through Windows stdin and console" in LivingAgent's review checklist, a judge is pointed at it in every
round.

Skills PR 139, plan judge, late rounds:

| Card | Today | Blocking under this plan | Outcome under this plan |
| --- | --- | --- | --- |
| T-55.4-v6 | hold (9 rows) | none: every row is an adversarial loophole (a CHANGELOG entry denying the removal, a deleted import no check preserves) | **pass** with notes |
| T-55.3-v5 | hold (11 rows, 7 bugs) | `AC8`: the success check also accepts an older green run beside a newer red one, which happens with every CI re-run | hold, on 1 row instead of 11 |
| T-55.3-v5 `AC3`, `AC4` | failed | none: they fail only because the companion update is not built yet (decision 5) | no finding |

## Tech stack and constraints

Default (stdlib Python, `AGENTS.md`, `tools/validate.py`, `.github/verification/verify check`). Living-process is
followed for the build: the conductor writes the cards with write-task-card after approval, Codex runs plan-judge and
change-judge, Sonnet builds, the Clerk runs in shadow mode.

Model per part: Opus plans, writes the cards and reviews; Sonnet writes Parts A, B and C (doc and code changes); Codex
judges. Haiku is not used: no part is large and mechanical.

## Acceptance criteria

Part A (LivingProcess):

- [ ] `spec/verdict.md` defines format `livingprocess.verdict/1`, `severity` (`blocking`, `should-fix`, `nit`),
  `scenario`, the rule of decision 3, the fixed cases of decision 4 and the `/0` reading of decision 8 — checked by
  `grep -n -e 'livingprocess.verdict/1' -e 'should-fix' -e 'scenario' -e 'verdict/0' spec/verdict.md` printing each,
  and by the owner reading the diff.
- [ ] `grep -n 'pass` only if every row' spec/verdict.md` prints nothing (the old rule is gone for `/1`).

Part B (Skills), each a test in `tests/test_living_process.py` run by
`PYTHONPATH=tests python3 -m unittest tests.test_living_process -v`:

- [ ] A `/1` AI `pass` with one `should-fix` suspected bug and one `nit` row is accepted by `clerk.py verdict check`.
- [ ] A `/1` AI `pass` with one `blocking` item is refused; so is a `/1` `pass` with a `not run` row.
- [ ] Failure case: a `/1` AI `hold` whose items are all `should-fix` or `nit` is refused ("a hold needs a blocking
  item or a not run row").
- [ ] A `/1` `blocking` or `should-fix` item without `scenario` is refused; a `nit` without it is accepted.
- [ ] A `/1` change-judge `failed` row graded `should-fix` is refused; a `/1` plan-judge `failed` `size` row graded
  `nit` is refused.
- [ ] A `/0` verdict keeps the old rule: a `/0` `pass` beside a `failed` row is still refused, and a `/0` `hold` is
  still accepted.
- [ ] `clerk.py gate` on a card whose current change-judge verdict is a `/1` `pass` with two notes writes a record with
  `ready` as before and a `notes` list of two entries, and prints them.
- [ ] `clerk.py packet` includes `## Review checklist` with the file's text when `.livingprocess/review-checklist.md`
  exists, and no such section when it does not.
- [ ] `clerk.py calibrate` counts a held should-fix-only sample as a false hold.
- [ ] `python3 tools/materialize.py --check` and `python3 tools/validate.py` pass; `setup_repo.py --check --root .`
  passes after `--update`.
- [ ] `grep -n "Any \`failed\` or \`not run\` row means \`hold\`" plugins/living-process/skills/*/SKILL.md` prints
  nothing, and both judge skills name the three severities and the no-manufacture rule (`grep -n -e Blocking -e
  'Should fix' -e Nit -e manufacture` on each).
- [ ] The repository's required checks pass — `.github/verification/verify check` and the pull request's CI
  (validate 3.12, 3.13, verify, Clerk).

Part C:

- [ ] In each companion repository, `python3 .livingprocess/bin/clerk.py --version` prints `clerk.py 0.5.0`, and its
  pull request's Clerk check succeeds.

## Risks

| Risk | How it is handled |
| --- | --- |
| A judge grades a real problem down to Should fix and it ships | Decision 4 fixes the cases a program can see; the notes reach the owner in the PR body; calibration samples with planted Blocking problems measure false passes (open question 2) |
| A Blocking bug that no round finds (the "Đ" case) | Decision 7's review checklist names the repository's normal-use traps for every round |
| "Normal use" is judged differently by Codex and Claude | Examples from today's verdicts in both skills; the owner-confirmed table above becomes calibration samples |
| PR 139 changes the Clerk again before it merges | Building waits for the merge; the coder rebases and re-checks the Baseline table |
| An old Clerk in a companion repository meets a `/1` verdict | It refuses the unknown format (decision 2); Part C updates the copies right after Part B |

## Open questions

1. **What happens to Should-fix notes?** (a) They are listed in the PR body and the record; the owner decides at merge
   whether to fix now, make a new card, or drop them (planner's recommendation). (b) The conductor opens a follow-up
   card for every Should-fix note before merge. (c) The coder fixes them before merge without another judge round.
2. **Paid calibration run.** The new eval cases (one should-fix-only change that must pass, one normal-use bug that
   must hold, for each judge) cost money to run. Estimate: about USD 1-3 per judge run on Opus, so 4 cases x 2 runs is
   roughly USD 8-24. Run it after Part B, or skip?
3. **LivingAgent's first review checklist item**: "Text with non-ASCII letters (Vietnamese) read from stdin or written
   to the console on Windows" (planner's recommendation: yes, in Part C).
4. **The evidence table above**: does the owner agree with the planner's Blocking / Should fix reading? Once confirmed,
   those findings become calibration samples tagged `[confirmed: owner, <date>]`.
