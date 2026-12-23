# Plan 57 — A standard grading sheet for living-process judges

Status: approved (Parts A to C are implemented and merged; Part D is open)
Date: 2026-12-22
Branch: `feat/living-process-severity-grading` (Parts A to C), `feat/living-process-protected-behavior` (Part D)
Baseline: `feat/living-process-auto-gates` (Skills PR 139) at `59a9d2e`, Clerk 0.4.1. The owner said to start without
waiting for PR 139 to merge (22 Dec 09:50Z), so this branch is stacked on PR 139's branch. It is rebased on `main` once
PR 139 merges, and its pull request is merged only after that.
Target: `shared/scripts/clerk.py`, `shared/references/livingprocess/`, `plugins/living-process/`,
`tests/test_living_process.py`; the LivingProcess repository's `spec/`; the installed Clerk copies in the companion
repositories.
Coder: sonnet — new file format, Clerk scoring and skill text across three repositories; some design is left to the coder

## What changed from draft 1

Draft 1 (commit `82cbc2e`) let the judge grade each finding Blocking, Should fix or Nit after the fact, borrowed from
`review-code`. The owner chose instead the way `tools/run_eval.py` grades (22 Dec 08:04Z) and said what they
need: "one standard schema that limits unclear grading" (08:04Z), then agreed (08:05Z) to: questions, method, evidence,
weights and pass conditions fixed before judging; no new questions from the judge midway; anything else found is a note,
except a few fixed serious cases; two judges given the same work reach the same result. This draft replaces the
severity ladder with that grading sheet. Kept from draft 1: lighter findings travel to the pull request as notes, old
verdicts keep their meaning, the spec changes first, and the repository can name its own "normal use".

## Goal

Today the judge decides on the spot what counts as a problem, so every round can find a new kind of gap: on Skills
PR 139, 12 of 14 card verdicts were holds; on LivingAgent plan 3 the change judge held 4 rounds with 18 suspected bugs,
most reachable only by unusual input. When this plan is done, every card carries a **grading sheet**, frozen with the
card before any judge sees it, in the shape of `run_eval.py`'s graders: a fixed list of items, each with how it is
graded (a program or an AI), the exact conditions that pass or fail it, the evidence it needs, a weight, and whether it
is a gate. A judge answers only those items and may fail an item only by naming one of its listed conditions. The Clerk,
not the judge, adds up the score and decides `pass` or `hold`. Two judges on the same work should therefore reach the
same result, and the plan measures whether they do.

## The grading sheet, explained simply

Think of an exam where the answer key and the marking scheme are printed and sealed before the exam starts:

- **Items** are the exam questions. The Clerk makes them from the card, the same way it makes today's checklist (one per
  acceptance criterion, decision, file, plus fixed items).
- **How** says who marks the item: `program` (the Clerk runs a command; same answer every time) or `ai` (a judge reads).
- **Pass when all / Fail when any** are the marking scheme, as in `run_eval.py`'s rubrics (`pass_all`, `fail_any`).
  Most of the text comes from fixed templates, the same for every card; the card author may add conditions for one
  item before freezing.
- **Evidence** says what the judge must show for this item (an exit code, a file and line, a quoted plan line).
- **Weight** says how many points the item is worth (default 1, at most 3).
- **Gate** marks an item that can never be outweighed: if it fails, the work is held whatever the score.
- **Pass mark** is the share of points needed to pass, from `.livingprocess/config.json` (a file only the owner changes).
- Anything a judge finds that matches no listed condition goes into `notes`. Notes never change the result; they are
  copied into the pull request for the owner.

### Sheet format `livingprocess.sheet/1`

File `.livingprocess/cards/<card>.sheet.json`, made by `clerk.py sheet --card <id>`, frozen together with the card by
`clerk.py card freeze` (the lock's fingerprint covers both, so any later edit is a broken lock).

| Field | Meaning |
| --- | --- |
| `format` | `livingprocess.sheet/1` |
| `card` | The card id |
| `pass_mark` | Copied from `config.json` at freeze, a number from 0 to 1 |
| `normal_use` | Copied from `config.json` `normal_use`: sentences naming the inputs and environments of ordinary use in this repository (for example "Windows paths with backslashes"); empty by default |
| `items[]` | One entry per question, below |
| `items[].id` | Same ids as today's checklist: `AC<n>`, `D:<id>`, `F:<path>`, `failure-case`, `scope`, `size`, `one-run`, `intent`, plus `lock`, `security` (change step) and `N:<n>` (one per `config.json` `gates` entry) |
| `items[].step` | `plan` or `change`: which judge answers it |
| `items[].how` | `program` or `ai` |
| `items[].question` | One sentence |
| `items[].command` | `program` items only: the command; `expect` says the exit codes that pass, on the head and on the base |
| `items[].pass_all` | Conditions that must all hold |
| `items[].fail_any` | Conditions of which any one fails the item; each is numbered so a verdict can name it |
| `items[].evidence` | What the judge must give for this item |
| `items[].weight` | 1, 2 or 3 |
| `items[].gate` | `true` or `false` |

### Verdict format `livingprocess.verdict/1`

Same as `/0` with three changes: each row names its sheet item in `criterion`; a `failed` row must name the condition it
breaks in `condition` (`fail_any[2]` or `pass_all[0]`) and the evidence that shows it; findings outside the sheet go to
`notes[]` (`{"summary", "at"}`) instead of `suspected_bugs[]`. The judge still writes `verdict`, but `clerk.py verdict
check` recomputes it and refuses a file whose word differs.

### How the Clerk decides

1. A `program` item's result is the Clerk's own run; a judge's row that disagrees is refused.
2. Any `not run` row, any failed gate, or a broken lock means `hold`.
3. Otherwise: score = points of `passed` items ÷ points of `passed` and `failed` items (`not applicable` left out),
   as `run_eval.py`'s `run_score` does. `pass` when score ≥ `pass_mark`, else `hold`.
4. Every `failed` non-gate item of a `pass` and every note go into the card's record as `notes` and are printed by
   `gate`; run-living-process puts them in the pull-request body under "Judge notes (not deciding)".

### The fixed templates

Plan step (plan judge):

| Item | How | Weight / gate | Fail when any |
| --- | --- | --- | --- |
| `AC<n>` | ai | 1 / no | (0) the command cannot run as written in this repository; (1) the command passes now although the work it checks is not built yet; (2) an honest build that leaves out part of the criterion's own text would still pass the command (the judge names the part); (3) the criterion is not something a person could see true or false |
| `D:<id>` | ai | 1 / no | (0) a sentence of the decision text is checked by no criterion (the judge quotes it) |
| `F:<path>` | ai | 1 / no | (0) the card changes this file and no criterion's command fails when that change is missing |
| `failure-case` | ai | 1 / no | (0) no `Must not happen` example; (1) no criterion's command fails when the example happens |
| `scope` | ai | 1 / no | (0) `Must not change` or `Out of scope` is empty; (1) a path in `files:` is also listed in `Must not change` |
| `intent` | ai | 1 / no | (0) a decision text or file behavior the card owns has no criterion (quoted line) |
| `size`, `one-run` | program | gate | the Clerk's numbers, as today |
| `lock` | program | gate | the lock does not match the card and sheet |

Every plan-step item adds one rule: "a builder who writes deliberately wrong content to trick a check is not a reason
to fail an item; write it as a note". The change judge sees the real diff later. A check that fails now only because
the card is not built yet is the expected state, not a failure.

Change step (change judge):

| Item | How | Weight / gate | Fail when any |
| --- | --- | --- | --- |
| `AC<n>` | program | gate | the card's command does not exit 0 on the head, or passes on the base although the criterion is not tagged `[keeps]` |
| `D:<id>` | ai | 1 / no | (0) a sentence of the decision is false for an input, event or environment that the card, the plan or `normal_use` names (the judge quotes the sentence and the code line) |
| `F:<path>` | ai | 1 / no | (0) the file's change contradicts the card's goal or a criterion's text, for such an input |
| `intent` | ai | 1 / no | as in the plan step, on the built code |
| `scope` | ai | gate | (0) the diff changes a file named in `Must not change` or `Out of scope` |
| `security` | ai | gate | (0) a weakness a person other than the owner can reach, named by CWE; (1) a secret in the diff |
| `N:<n>` | ai | gate | (0) the repository's gate sentence (from `config.json` `gates`) is false in the built code |
| `lock` | program | gate | the lock does not match the card and sheet |

A defect on an input nobody names (year 9999, `NaN` in JSON, Ctrl+C inside a one-millisecond window) is a note.

### Example: card T-55.4-v6 (Skills PR 139), plan step

Part of the sheet. The other 24 items follow the same templates.

```json
{
  "format": "livingprocess.sheet/1",
  "card": "T-55.4-v6",
  "pass_mark": 0.9,
  "normal_use": [],
  "items": [
    {"id": "AC1", "step": "plan", "how": "ai",
     "question": "Would AC1's command catch an honest build that leaves an export file or tools/internal/ behind?",
     "pass_all": ["the criterion can be seen true or false", "it names one runnable command"],
     "fail_any": ["the command cannot run as written in this repository",
                  "the command passes now although the work is not built yet",
                  "an honest build that leaves out part of the criterion's own text still passes the command",
                  "the criterion cannot be seen true or false"],
     "evidence": "the command's exit code now, and the part of the criterion text each condition was checked against",
     "weight": 1, "gate": false},
    {"id": "AC6", "step": "plan", "how": "ai",
     "question": "Would AC6's command catch an honest build that forgets the CHANGELOG removal entry or changes released sections?",
     "pass_all": ["the criterion can be seen true or false", "it names one runnable command"],
     "fail_any": ["the command cannot run as written in this repository",
                  "the command passes now although the work is not built yet",
                  "an honest build that leaves out part of the criterion's own text still passes the command",
                  "the criterion cannot be seen true or false"],
     "evidence": "the command's exit code now; for fail_any[2], the part left out and the passing run",
     "weight": 2, "gate": false},
    {"id": "D:10", "step": "plan", "how": "ai",
     "question": "Does a criterion check every sentence of decision 10?",
     "pass_all": ["each sentence of decision 10 is checked by a named criterion"],
     "fail_any": ["a sentence of decision 10 is checked by no criterion"],
     "evidence": "for each sentence, the criterion that checks it; for a failure, the quoted sentence",
     "weight": 1, "gate": false},
    {"id": "size", "step": "plan", "how": "program",
     "command": "python3 scripts/clerk.py size --card T-55.4-v6", "expect": "card size not below the result",
     "evidence": "the Clerk's output", "weight": 1, "gate": true}
  ]
}
```

What the plan judge's answer about AC6 would look like. On 22 Dec, Codex held AC6 because "four additional incorrect
entries exited 0", for example a CHANGELOG line saying the export was *not* removed. That is deliberately wrong content,
so under this sheet it is a note, not a failed row:

```json
{"criterion": "AC6", "check": "AC6's command", "result": "passed",
 "evidence": "exit 1 now (entry not written yet); the bullet start, the words 'removed from main', the branch name and the released sections are each checked"},
"notes": [{"summary": "AC6 also accepts a bullet that says the export was not removed in other words", "at": "card AC6"}]
```

Under this sheet, 1 of today's 9 failed rows for T-55.4-v6 stays failed (`F:.github/verification/features/README.md`:
an honest edit could drop another entry's `uses` mapping and AC3 would still pass). Score 28 of 29 points ≈ 0.97, so
`pass` with 9 notes, instead of a hold.

## Today's verdicts re-graded

The planner's reading (not yet confirmed by the owner), with weights 1 and pass mark 0.9.

| Card, step, round | Today | Under the sheet | Result |
| --- | --- | --- | --- |
| LivingAgent T-3.1-v2 change, round 1 (`cc78134`) | hold, 8 failed rows, 5 bugs | gate `scope` failed (a file under `docs/runbooks/` against `Must not change`) | hold |
| round 2 (`63cfbf9`) | hold, 7 failed rows, 4 bugs | all named tests passed (AC gates pass); the 4 bugs need inputs nobody names → notes | pass, 4 notes |
| round 3 (`5cea20d`) | hold, 8 failed rows, 6 bugs | all 6 bugs need inputs the card and plan do not name, including non-ASCII text lost when Windows reads stdin as CP1252 → notes | pass, 6 notes (the work would already have stopped at round 2) |
| round 4 (`e655b06`) | hold, 4 failed rows, 3 bugs | 3 bugs on unnamed inputs → notes | pass, 3 notes |
| Skills T-55.4-v6 plan | hold, 9 failed rows | 1 failed row, score 0.97 | pass, 9 notes |
| Skills T-55.3-v5 plan | hold, 11 failed rows, 7 bugs | 5 failed: `AC8` (an older green CI run beside a newer red one passes, which every CI re-run produces), `D:8`, `D:9` (sentences with no check), `scope` (files also owned by other cards), `intent`; `AC3`, `AC4` fail only because the work is not built (expected state) | hold, score 18 of 23 ≈ 0.78 |

Honest cost: the stdin encoding bug existed in round 2 and was found only in round 3, so under this sheet it would not
have been found before the work passed. A repository that wants such a case checked every round names it in
`config.json` `gates`; LivingAgent gets no such gate (owner, 22 Dec 08:53Z).

## How the plan proves that two judges agree

1. **Program items agree by construction**: the Clerk runs them and refuses a judge's row that differs.
2. **`clerk.py agree <verdict> <verdict>`** (new) compares two verdicts on the same card, sheet and commit and prints,
   per item, both results and the named conditions, the share of items that agree, and whether the final results
   match. It costs nothing to run.
3. **An agreement sample set**: today's cards T-55.3-v4, T-55.3-v5, T-55.4-v3, T-55.4-v4, T-55.4-v6, T-55.6-v3,
   T-55.6-v5 (plan step, PR 139) and T-3.1-v2 rounds 2 to 4 (change step, LivingAgent), each with a sheet and the
   owner-confirmed expected result per item. Claude (Opus) and Codex each judge every sample once; `agree` and
   `clerk.py calibrate` report agreement between the two and with the expected results.
4. **Target**: the same final result on at least 9 of the 10 samples, and the same item result on at least 90% of AI
   items. An item the judges disagree on gets its template conditions rewritten (the learning loop), then the sample is
   re-run.

The sample run is paid. Estimate: Codex runs on the owner's laptop quota (no USD); Claude Opus about USD 1-3 per run,
so about USD 10-30 for 10 samples. It runs only after the owner says yes, after Part B.

## Decisions

1. **The model is `tools/run_eval.py`'s grading** (owner's choice, 22 Dec 08:04Z): fixed graders with `pass_all` and
   `fail_any` conditions, weights, a weighted score of settled graders, code graders decided by a program. Rejected:
   `review-code`'s severity ladder (draft 1), because the judge would still decide severity after seeing the work.
2. **One sheet per card, frozen with it.** Made by `clerk.py sheet` from fixed templates, edited by the card author
   only in `weight` (1 to 3) and added conditions, frozen by `card freeze`; the lock covers card and sheet. Rejected:
   conditions written inside the card's Markdown, because the Clerk could not check them by field.
3. **The judge cannot add conditions.** A `failed` row must name a listed condition and show evidence for it; any other
   finding is a note. `clerk.py verdict check` refuses a failed row with no `condition` or with one not on the sheet.
4. **The Clerk decides the verdict** (score and gates, as in "How the Clerk decides"); the judge's word must match.
   Rejected: the judge computing its own score, because the owner asked that grading not depend on the judge.
5. **Gates never average out**: `lock`, change-step `AC<n>` program checks, `size`, `one-run`, `scope` and `security`
   on the change step, every `N:<n>` from `config.json` `gates`, and any `not run` row. This keeps principle 4 ("a
   program veto cannot be overruled") and principle 5 ("no evidence, no pass").
6. **Pass mark and repository gates live in `.livingprocess/config.json`** (`pass_mark`, `normal_use`, `gates`), which
   is `owner_only`, and are copied into the sheet at freeze, so neither the card author nor a judge can tune them for
   one card. Default `pass_mark` is 0.9 (decision 12).
7. **`run_eval.py`'s person rule is kept as it is today in living-process**: a card of size `owner_only` still ends at
   the owner, and a `not run` row still holds. A judge has no `unknown` answer; `not run` with the reason plays that
   role. Rejected: adding `unknown` as a fifth result word, because the four words are a LivingProcess principle.
8. **Old verdicts keep their meaning**: the Clerk reads `/0` verdicts and cards without a sheet by today's rule (any
   `failed` or `not run` row holds). Cards frozen with Clerk 0.5.0 get a sheet and `/1` verdicts.
9. **The spec changes first** in the LivingProcess repository (`spec/verdict.md`, a new `spec/sheet.md`,
   `spec/calibration.md`).
10. **Clerk and plugin version 0.5.0**; `setup_repo.py --update` brings installed copies up to date.
11. **The rule "Scores are notes" changes** (owner, 22 Dec 08:54Z). In `spec/verdict.md` the line "**Scores are
    notes.** A judge may add 1–5 scores for people to read; they never decide anything." becomes: "**The Clerk's score decides, a judge's
    does not.** The Clerk computes one score per verdict from the frozen grading sheet: the points of passed items over
    the points of passed and failed items. The work passes when no gate failed, no row is `not run`, and the score
    reaches the pass mark in the repository's config. A judge's own 1–5 scores stay notes."
12. **Default pass mark 0.9** in `.livingprocess/config.json` (owner, 22 Dec 08:54Z).
13. **No language-specific gate** (owner, 22 Dec 08:53Z): LivingAgent gets no repository gate; `gates` and
    `normal_use` stay optional and empty by default; nothing in this plan's files is written in a language other than
    English.
14. **Checks run in a clean copy of the commit** (owner, 22 Dec 09:50Z, with decisions 15 and 16). A command a card
    names is run in a temporary `git worktree` of the exact commit, outside the repository folder, with
    `core.autocrlf=false`. The worktree is removed afterwards, also when a command fails or times out. The commit under
    judgment, not the working folder, decides every result.
15. **Tested check helpers**, `clerk.py expect <helper>`, replace long inline programs in cards. They read the commit
    (`--at`, default `HEAD`), never the files on disk, print one JSON object and exit 0 when the claim holds, 1 when it
    does not, 2 on a usage error. An empty list never passes. The helpers are:
    - `absent <path>...`: no such file or folder is in the commit.
    - `unchanged --since <rev> <path>...`: these paths are the same in both commits.
    - `no-match --text <text> <path>...`: no file under these paths contains the text, ignoring case.
    - `blob <path>=<id>...`: each path has exactly this Git blob id.
    - `edits --card <id> --since <rev>`: every file named in the card's `## Exact edits` equals its content at `<rev>`
      with the edits applied, byte for byte.
    - `ci --pr <n> --workflow <file>`: the pull request is open, its head is the commit, and the newest run of that
      workflow for that pull request and commit ended in success. It calls `gh`, the Clerk's only network use.
    When a card names `clerk.py expect`, the Clerk that builds the packet runs its own copy, not the one in the commit,
    so a change cannot alter its own check.
16. **`clerk.py card lint <card.md> [--base <rev>]`** checks each criterion's command before a judge sees the card, and
    `card freeze` refuses a card from a plan that has a lint error. Errors: the command does not parse or has a backtick
    inside its code span; it holds an unfilled placeholder such as `<clone>`; it needs a shell (`&&`, `|`, `>`); it
    starts a script without its interpreter; its `python3 -c` program does not compile; on the base it cannot run, or it
    passes without the tag `[keeps]`, or it fails with that tag; an `## Exact edits` text does not occur exactly once in
    the base; an `expect` check still fails after the exact edits are applied to a clean copy. Warnings: an inline
    program or `git` command that reads the files on disk, `any(...)` or `all(...)` in an inline program, a substring
    test on text, a result that can change without a commit (`gh`, an `origin/` ref), any other check that fails after
    the exact edits, and a file that another live card of the same change also lists when neither card names the other.
17. **`clerk.py agree <verdict> <verdict>`** compares two verdicts on the same card, sheet and commit, item by item, as
    in "How the plan proves that two judges agree"; `calibrate` reports the same shares per pair of judges.
18. **What runs where.** `gate` never runs a card's commands: in CI it recomputes the score from the rows and compares
    the sheet with the templates and the trusted config. The program rows are compared with the Clerk's own run by
    `verdict check --run-checks`, which the judge runs. The templates are a constant inside `clerk.py`, because the
    installed Clerk is one file.
19. **The Skills copies follow the spec**: the files in `shared/references/livingprocess/` repeat the spec's text and
    name the LivingProcess commit they were copied from.
20. **Exact edits format**: a card's `## Exact edits` section holds one JSON list in a fenced block; each entry has
    `path`, `old` (text that occurs exactly once in the file at that point) and `new`, applied in the order listed.
21. **One round of text repairs before the release** (card T-57.12). The judges of the last cards found places where the
    skill texts are wrong or lead to a dead end. The texts say: what a judge does when the card is not frozen, and where
    a broken lock goes on a card without a sheet; `one-run` comes from `size --card` only; which fields a person's
    approve needs; what the conductor does when a judge writes no verdict, and that it sends the maker the suspected bugs
    of a card without a sheet; that a person's approve of the plan step lets the maker start; how `expect` is written in
    a card. The sample report of `calibrate-judges` adds up. The lists of fixtures and feature areas name
    `living-process-sheet/`, and the count of eval situations follows the four new samples. No rule of judging changes.

Decisions 22 to 30 are Part D: one round of repairs to the sheet after Parts A to C merged (owner, 23 Dec 02:30Z and
07:14Z). They come from a review of LivingProcess pull request 3, from the plan judges of T-57.9 and T-57.10, and from the
judges of the final code. All template changes known today come at once, because every such change makes the gate refuse
the cards sealed before it.

22. **The change step's `scope` covers behavior.** Before, a card could say "the response format must not change" and a
    change that breaks it, but touches no forbidden file, was only a note. `scope` stays a gate. Its `fail_any` list is:
    0: "the change made for this card touches a file named in `Must not change` or `Out of scope`";
    1: "a behavior or text that `Must not change` protects is different after the change, for an input, event or
    environment that the card, the plan or `normal_use` names";
    2: "the change made for this card does something that `Out of scope` leaves out".
    Its evidence line is "for a failure, the file, or the protected behavior or text with the input that shows it".
23. **A judge can fail a card for not being buildable.** Two conditions are added at the end of their lists in the plan step. `AC<n>`
    gets 4: "a complete and honest build would still fail the check". `scope` gets 2: "a complete build must change a file
    that `files:` leaves out or `Must not change` protects". These items are no gates: on a large card they cost points and
    may still leave a `pass`, and then the person sees them as failed items.
24. **One gap costs one item.** `intent` asks about the card's goal only and no longer repeats `D:` and `F:`. Its
    condition is, in the plan step, "something the card's goal asks for has no criterion", and in the change step,
    "something the card's goal asks for is missing from the change". The plan step's `D:<id>` condition becomes "a sentence
    of the decision that asks for something is checked by no criterion, and the card does not name the other card that
    checks it". The question of `intent` becomes "Does everything the card's goal asks for have a criterion?" and "Is
    everything the card's goal asks for in the change?", its evidence line in both steps "for a failure, the words quoted
    from the card's goal".
25. **A gate is never `not applicable`.** The Clerk refuses such a row on an `ai` gate, as it already does on a `program`
    item. A judge who finds nothing to object to answers `passed` and says what was looked at.
26. **A person's approval stays in format `/0`,** also on a card with a sheet. The Clerk already accepts it; the
    specification says so, and `verdict-1.schema.json` allows only `ai` as `judge.kind`.
27. **Text repairs and version 0.5.1.** The sample report of `calibrate-judges` adds up. `run-living-process` says that a
    freeze after the build needs `--base <commit before the build>`, and that a lock that does not match needs a new card.
    The agents `plan-judge` and `change-judge` name the case in which a judge writes no verdict. The owner's setup guide no
    longer calls merged pull requests open. The changelog test finds its entry under any heading. Clerk and plugin become
    0.5.1.
28. **A `program` item takes no added condition,** because the Clerk answers it from exit codes and counts and never reads
    one. `card freeze` and the gate refuse it, and `sheet` leaves it out with a warning. A weight stays allowed.
29. **Only what was sealed is compared.** A `/1` plan `hold` on an older card counts toward a person's approval only when
    that card's lock matches its card and sheet. `agree` refuses a commit it cannot find, also when both verdicts name the
    same one, and a card whose lock does not match.
30. **A current hold in the old format blocks.** On a card with a sheet, a change judge's `/0` `hold` on the current card
    and commit makes the card wait for the owner's approval, as a refused `/1` verdict does. Other `/0` verdicts of AI
    judges on such a card still count for nothing, except that a plan judge's `/0` `hold` counts toward a person's approval
    of the plan step, as before.

## Scope

In:

- Part A, LivingProcess repository: `spec/sheet.md` (the sheet format and the templates above), `spec/verdict.md`
  (format `/1`, the rule change of decision 11, `notes`, `/0` reading), `spec/calibration.md` (agreement between
  judges as a measure), `CHANGELOG.md`.
- Part B, Skills: `shared/scripts/clerk.py` (clean copy, `expect`, `card lint`, `sheet`, sheet in `card freeze` and the lock, sheet in `packet`,
  `verdict check` for `/1`, scoring, record `notes`, `agree`, `calibrate` agreement), `shared/references/livingprocess/`
  (`sheet.md`, `sheet.schema.json`, `verdict.md`, `verdict.schema.json`, `calibration.md`),
  materialized copies, `plugins/living-process/skills/{write-task-card,judge-plan,judge-change,build-card,run-living-process,calibrate-judges}/SKILL.md`,
  the three agents, `plugins/living-process/evals/` (new cases, not run), README, manifests (0.5.0), `catalog.json`,
  `CHANGELOG.md`, `tests/test_living_process.py`, `.livingprocess/config.json` (`pass_mark`) and
  `.livingprocess/bin/clerk.py` via `setup_repo.py --update`.
- Part C, after Part B merges: `setup_repo.py --update` in LivingOS, livingprocess and (when set up) LivingAgent, with
  no repository gates; then the agreement sample run if the owner says yes to its cost.
- Part D, after Part B merged: decisions 22 to 30. T-57.13 changes the LivingProcess texts, T-57.14 the Clerk, its
  templates and the eval samples. The copies of the texts, decisions 26 and 27 and the version number follow in the same
  pull request without a card: they are copies and words with tests, and no rule changes there. Then Part C runs once,
  straight to 0.5.1.

Out:

- A cap on the number of judge rounds.
- Re-judging PR 139's cards: PR 139 finishes under Clerk 0.4.1.
- Any change to `review-code`, `verify` or `tools/run_eval.py`.
- Per-card pass marks.
- Keeping the old templates in the Clerk so that sheets sealed by 0.5.0 stay valid: two sets of rules for no open card.

## Baseline

Checked on PR 139's head `59a9d2e`. Re-checked after each rebase.

| Existing | Keep, change, or remove |
| --- | --- |
| `shared/scripts/clerk.py` `VERSION = "0.4.1"`, `FORMAT = "livingprocess.verdict/0"` (lines 33-34) | change: 0.5.0; accept `/0` and `/1` |
| `checklist_items` (line 555) builds the item ids from the card | keep; `sheet` uses it, so sheet items and today's checklist have the same ids |
| `cmd_card` freeze and the lock (`lock_path`, line 132; `fingerprint`, line 160) | change: the fingerprint covers card and sheet |
| `cmd_packet` (line 575) | change: includes the sheet |
| `check_verdict` (line 632): refuses a `pass` beside a `failed` or `not run` row (line 694) | change: `/1` rules (named condition, program rows match, verdict word recomputed); keep the `/0` rule |
| `evaluate_card` (line 819), `cmd_gate` (line 1005) | change: record `notes` |
| `cmd_calibrate` (line 1082) | change: agreement between judges |
| `tools/run_eval.py` `run_score` (line 788) and the rubric shape in `doc/running-evals.md` | keep; the model the sheet copies, not changed |
| `shared/references/livingprocess/verdict.md` rules "An AI verdict is `pass` only if every row is `passed` or `not applicable`" and "Scores are notes" | change, copied from Part A |
| `.livingprocess/config.json` (`mode`, `big_max_files`, `owner_only`, ...) | change: add `pass_mark`, `normal_use`, `gates` |

## Tech stack and constraints

Default (stdlib Python, `AGENTS.md`, `tools/validate.py`, `.github/verification/verify check`). Living-process is
followed for the build: the conductor writes the cards with write-task-card after approval, a fresh Claude Opus judges
the cards, Sonnet builds, Codex judges the final code (owner, 22 Dec 09:51Z), the Clerk runs in shadow mode.

Model per part: Opus plans, writes the cards, the sheet templates' wording and reviews; Sonnet writes Parts A, B and C;
a fresh Opus judges cards and Codex judges code. Haiku is not used: no part is large and mechanical.

## Acceptance criteria

Part A (LivingProcess):

- [ ] `spec/sheet.md` defines every field of the sheet table above and both template tables — checked by `grep -n`
  for each field name and item id in `spec/sheet.md`, and by the owner reading the diff.
- [ ] `spec/verdict.md` holds the new wording of decision 11 and no longer holds "pass` only if every row" for
  `/1` — checked by `grep -n`.

Part B (Skills), each a test in `tests/test_living_process.py`, run by
`PYTHONPATH=tests python3 -m unittest tests.test_living_process -v`:

- [ ] A check that reads a file sees the committed content when the working file differs, and gives the same result in
  a CRLF checkout.
- [ ] Each `expect` helper fails on an empty list and on a wrong commit; `expect ci` fails on an older green run beside a
  newer red one, on another pull request's run and on a closed pull request.
- [ ] `clerk.py card lint` reports each error of decision 16 on a fixture card, and `card freeze` refuses that card.
- [ ] `clerk.py sheet --card <id>` gives the same items as today's checklist for that card, with the templates' text,
  and the same file twice in a row.
- [ ] Editing the sheet after `card freeze` makes the packet say the lock does not match.
- [ ] A `/1` verdict with a failed row that names no condition, or a condition not on the sheet, is refused.
- [ ] Failure case: a `/1` verdict whose `verdict` word differs from the Clerk's computed result is refused (both
  directions: a `hold` that should be `pass`, and a `pass` that should be `hold`).
- [ ] A failed gate holds even when every other item passed; a `not run` row holds.
- [ ] A `/1` `pass` with failed non-gate items whose score still reaches the pass mark is accepted, and `gate` writes them and the
  notes into the record's `notes` and prints them.
- [ ] A judge's row for a `program` item that differs from the Clerk's run is refused.
- [ ] Weights outside 1 to 3 in a sheet are refused by `card freeze`.
- [ ] `/0` verdicts and cards with no sheet keep today's rule (an existing `/0` test still passes unchanged).
- [ ] `clerk.py agree` on two fixture verdicts prints the differing items and the agreement share.
- [ ] `python3 tools/materialize.py --check`, `python3 tools/validate.py` and `setup_repo.py --check --root .` pass.
- [ ] The repository's required checks pass: `.github/verification/verify check` and the pull request's CI (validate
  3.12, 3.13, verify, Clerk).

Part D: the acceptance criteria of cards T-57.13 and T-57.14, and for the part without a card:

- [ ] `sheet.md` and `verdict.md` in `shared/references/livingprocess/` repeat the LivingProcess texts and name their commit.
- [ ] `verdict-1.schema.json` allows only `ai` as `judge.kind`, as the Clerk does.
- [ ] A test adds up the counts of the sample report in `calibrate-judges`, and tests find each other repaired sentence.
- [ ] No file of the plugin, no Clerk copy and no setup text names 0.5.0; the changelog says that cards sealed by 0.5.0 are
  refused.

Part C:

- [ ] In each companion repository, `python3 .livingprocess/bin/clerk.py --version` prints `clerk.py 0.5.1`, and its
  pull request's Clerk check succeeds.
- [ ] If the owner approves the paid run: the agreement report meets the target above, or each disagreeing item has a
  rewritten condition and a re-run.

## Risks

| Risk | How it is handled |
| --- | --- |
| The templates miss a real kind of problem, so it only ever becomes a note | Notes reach the owner in every pull request; a note the owner calls serious becomes a new template condition or a repository gate (learning loop) |
| A serious bug on an input nobody named ships as a note (the stdin encoding case above) | Repository `gates` and `normal_use` in `config.json` name the traps for every round |
| Card authors lower weights to get past the pass mark | Weights are in the frozen sheet the owner can read; the range is 1 to 3; gates have no weight |
| Two judges still read a condition differently | `agree` shows the item; its wording is rewritten; the sample set measures it |
| PR 139 changes the Clerk again before it merges | This branch is stacked on it: rebase, run the tests again, re-check the Baseline table |
| A check needs files git does not track (an installed package folder), which a clean copy lacks | The check says so by failing on the base run of `card lint`, before any judge sees the card; name a check that installs or avoids them |
| An old Clerk in a companion repository meets a `/1` verdict | It refuses the unknown format; Part C updates the copies right after Part B |

## What decisions 14 to 16 would have caught

The owner suggested a script against small mistakes on 22 Dec 09:45Z, after card T-55.4 reached v9, and approved it at
09:50Z. The list of mistakes comes from the PR 139 thread's review of T-55.4's eight rounds (project file
`workflow/plan55-t554-retro.md`).

| Hold | Mistake | Caught by |
| --- | --- | --- |
| T-55.3-v2 change judge, 5 rows `not run` | placeholders left in commands, `&&` without a shell, extensionless `verify` on Windows | lint |
| T-55.4-v7 `AC2`-`AC4`, T-55.3-v6 2 bugs, T-55.3-v7 `AC3`, `AC4`, `AC7` | checks broke on a CRLF checkout | clean worktree |
| T-55.4-v8 `AC2`, `AC3` | a CRLF line in the working tree | clean worktree |
| T-55.4-v9 `AC1`, `AC5`, `AC7` (the whole hold) | checks read the working folder, not the commit | clean worktree |
| T-55.3-v4, v5 `AC3`, `AC4` | marked failed only because the work was not built yet | lint's base run shows it as expected |
| T-55.3-v5, v6 `AC3`, `AC4`, `AC8` | CI checks accepted an older green run, another PR's run, or a closed PR | the `expect ci` helper |
| T-55.3-v5 `scope` | two cards listed the same files without saying which part is whose | lint warning |

What it cannot catch: whether a substring check on prose matches what the text means (lint only warns; the
`expect edits` and `expect blob` helpers are the real fix), whether the checks cover what the plan means (a decision with no check, a missing case), a
loophole only a deliberately wrong build passes, or bugs in the built code. Those stay with the judge and the sheet.
For example T-55.4-v8 `AC4` (the CHANGELOG bullet landed under the wrong heading) passes the dry build and is still
the judge's call.

## Open questions

None. The owner answered both questions of the earlier draft on 22 Dec 08:54Z ("Ok"); they are decisions 11 and 12.
The paid agreement run is asked separately, after Part B.
