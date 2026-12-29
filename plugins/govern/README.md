# govern

Renamed from the former `living-process` plugin (marketplace `1.0.0`, plugin `1.0.0`, Clerk 0.6.2).

Runs the LivingProcess workflow inside a coding session: a person and an agent write a task card, the card is
frozen, an independent judge checks the card, a maker builds it, a second independent judge checks the change
against the frozen card, and a program (the Clerk, `clerk.py`) checks that every step happened, in order, on
the commit that will merge. Every judge writes the shared LivingProcess verdict JSON, so any tool that writes a
valid verdict can take part later. Version 1.0.0 (Clerk 0.6.2) runs in **shadow mode**: it reports and does not
block until the owner switches it on.

## Install

GitHub Copilot CLI:

    copilot plugin marketplace add eurus-labs/Skills
    copilot plugin install govern@eurus-labs

Claude Code:

    /plugin marketplace add eurus-labs/Skills
    /plugin install govern@eurus-labs

## The flow

1. `write-task-card` — write the card with the person, make its grading sheet and freeze both
   (`.livingprocess/cards/<id>.md`, `.sheet.json` and `.lock`).
2. `judge-plan` — an independent judge checks the card and writes a verdict; at most two judging rounds.
   `judge-plan`, `judge-change` and `write-task-card` run `.livingprocess/bin/clerk.py` when the repository has it,
   and ask for `setup_repo.py --update` when that Clerk does not know a command.
3. `build-card` — the maker builds the card on a branch and keeps a log.
4. `judge-change` — a second independent judge checks the head commit against the card, once, then one fix run.
5. The Clerk — `clerk.py gate` checks the card is unchanged, every current verdict is valid, none holds and both
   judges passed, and the change verdict is for the head commit. It reads every entry of
   `.livingprocess/verdicts/<id>/` whose name ends in `.json`, in any letter case, names that start with a dot
   included, and ignores other names. A verdict file in a folder below that one is a file that cannot be used, so
   the card needs the owner's review. One directly in `.livingprocess/verdicts/` belongs to no card: the gate is not
   ready while the change adds or changes it. A verdict file of a card that a commit of the change deleted, a merge
   commit included, holds that card, also when nothing else of the card differs; restoring the file does not clear
   it, a new card that supersedes it or the owner's approving review does. Give `--base` and `--changed-since` the
   current commit of the base branch: with an older one, such as the commit the branch started from, what the base
   deleted since and the branch merged in counts too. Only the card's own verdict files count against its judged
   commit. It writes `.livingprocess/records/<id>.json`. Unless `--card` names a card, a card that another card in
   the same run `supersedes:` is skipped: no record, and it blocks nothing.
6. A person — for a `big` or `owner_only` card, approval is the pull-request review.

## Results, not steps

A card holds the result (goal, criteria with named checks, examples) and the limits (`Must not change`,
`Out of scope`, size and cap), with no patch or exact edit unless that text is the wanted result. How to build
and test it stays open; `files:` is the expected area, and a plan's `Approach (open)` is a proposal the builder
may leave. The builder keeps the log `.livingprocess/logs/<card>.md`: the state before the work, then one line
with its reason for each assumption and change of approach. Judges do not see it, it does not count for the
size, and a commit of logs alone does not void a verdict. Whoever planned the work reads it after the verdict
and lists the changes of approach in the pull request.

The judge of the change also answers the gate `checks`: do the checks written or edited for this change really test
their criteria? `clerk.py undo --card <id> --base <rev> --head <rev>` helps it: it puts the new test files on the old
code and runs the card's tests, then undoes one changed piece at a time, and lists the tests that pass on the old code
and the pieces that no test notices, and names the new code files, inside which it did not look. It decides nothing by
itself. It stops after `--max-seconds` (default 240) and names what it did not try. It also names test-folder files it
did not undo, tests that failed only on a broken import and scripts it took from the head.

What `undo` counts as a test: a module that a `unittest` or `pytest` check names, a test file of a folder the check
hands to the runner, and every file of a folder `tests`, `test` or `fixtures`. The value of a runner's option is no
module. In a handed folder the test files are those named as the runner finds them (`test*.py` for `unittest`, or
its `-p` pattern; `test_*.py` and `*_test.py` for `pytest`), with `pytest`'s `conftest.py` and a new empty
`__init__.py`; a `pytest` setting that names other files is not read. A file a check names or hands over is taken
for a test module, not for product code, when it is in one of the three folders or is named `test.py`, `tests.py`,
`test_*.py` or `*_test.py`; any other may hold product code, also when `-p` matches it, and is named under
`pieces.not_undone`. On the old code a run gets the test files and what its own command starts or hands to its
runner, no script that only another check starts.

A check that does not look at the working copy says nothing about a piece and is named under `checks_not_used`:
`clerk.py expect`, and every `git` command except `git status`, a `git grep` that names no commit and a `git diff`
that names at most one, both without `--cached`, or either with `--no-index`. What the command line does not tell is
not recognised: an inline program or a script that calls git, or a shell that does. Skipped tests are named one by
one under `not_run`, as the `unittest` and `pytest` runners and a Python script that uses `unittest` report them;
tests that a check runs in a process of their own are not told.

Under `.livingprocess/verdicts/` and `records/` only a regular `.json` file is kept from the judges, from the size
and from voiding a verdict. A carriage return inside a changed line shows as `␍`, and the packet names the file.

The judge's packet holds only what it needs: each different diff once, with the files that share it named, the
text of the decisions the card owns, the check results on the change and on the base, and the open rows of a held
card. A card without an AI plan verdict of its own shows the open rows of the nearest held card it supersedes, with
that card's id. Other cards, their sheets and files that only another card lists appear by name; a changed file that no card
lists is always shown in full; a file that does not fit is named.

## Lighter rules

- A small, low-risk change needs no card: only tests, and one review by someone who did not write it. A change to
  the Clerk, CI, a gate, the judges' rules or security is never small, whatever `clerk.py size` says. An approved
  plan may mark a part as needing no card, with the reason; a part on one of those can never be marked, and a part
  with no card and no mark stops.
- There are at most two judging rounds: after the second `hold` on cards of one goal (the `supersedes:` chain)
  the card goes to the builder without a pass, and the failed and not-run rows are its required work, with a test
  for each gap. A failed `program` row (`size`, `one-run`, `lock`) is fixed first.
- The final code is judged once. A `hold` gets the fix run, unless it finds a broken lock (Nobody repairs a lock).
  Read the `failed` and `not run` rows and the notes of the verdict, a `pass` too: a security problem, possible data
  loss or a wrong result among them goes into the fix run like a `hold`, and the rest is listed in the pull request.
  After the final judge there is exactly one fix run, whatever failed before it, and it counts in no ladder. The fix
  run ends when it returns, however it returns: unfinished or with failed checks, it counts as open and blocking,
  even when no single finding is named. No other run starts by itself, in this session or in a later one. The
  planner checks its fixes. Only a security problem, possible data loss, a wrong result or a broken lock still stops
  the pull request; a failed check of the card is a wrong result. When one of these is still open after it, start no
  other run and open no pull request: tell the owner what is open and the choices: a new run on their word, a
  changed plan, or dropping it. Anything else still open is listed in the pull request as a known limit, with the
  reason why the gate is not ready.
- Whoever planned the work commits the final judge's verdict as soon as it is written, and only that verdict
  counts, never one that came with a maker's commits.
- **Nobody repairs a lock.** Nobody edits a lock or a frozen card or its sheet. Found before the final judge, a new
  card replaces the card. It names the old one in `supersedes:`. Found by the final judge or later, a broken lock
  gets no fix run: it goes to the owner, no pull request opens, and the way out is a new card.
- Four cases wait only for the owner's review: a change without a card that may have none (a part that the approved
  plan marks as needing no card, with the reason, or, outside a plan, a small, low-risk change that is not of the
  never-small kinds); a card held twice; a card fixed after the final judge; and a card that both judges passed and
  that stands at stage `person` (`big`, `owner_only`, or a verdict file that cannot be used). A pull request for them
  opens in both modes (`shadow` and `enforce`): it says why the gate is not ready and waits for the owner's approving
  review, which is what clears the gate. In `enforce` mode, open nothing while the gate is not ready, also when
  asked, unless every card and part of the pull request is ready or in one of these cases; an ordinary `hold` that
  nobody fixed opens nothing.
- The owner decides four things: plans and their goal, money, security or data-loss risk, and merges. A card of
  an approved plan needs no approval of its own. An agent that is stuck (a missing tool or login, a coder that
  failed twice) says so.

## Tiers

Each step needs a tier, never a particular model: the strong tier for the plan and its cards, for judging a card on
the Clerk, CI, a gate, the judges' rules or security, and for judging the final code (from another model family than
the coder's where there is one); the middle tier for writing code and for judging an ordinary card; the small tier
only for a large mechanical plan; and a script for the packet, real tests (`undo`), size, lock, exit codes and
sheet. Whoever runs the process picks the model that fills a tier.

## Updating a repository

The gate refuses the cards whose sheets an older Clerk sealed. Finish the open cards first, or write them again,
and run `setup_repo.py --update` to install this Clerk.

`run-living-process` conducts the order from the main session and sets a repository up with
`scripts/setup_repo.py` (`.livingprocess/`, `bin/clerk.py`, and the GitHub Actions workflow).

## Copying the model table

`setup_repo.py --root <repo> --model-table <file>` keeps one table of models the same in several repositories. It
reads `<file>`, a local file, and writes only `.livingprocess/model-choice.md` in `<repo>`: no other file changes,
the Clerk and the workflow included. With `--check` it writes nothing and exits 1 when that copy differs from
`<file>`, byte for byte, or is missing. It cannot be used with `--update`. It makes no network call and opens no pull
request: whoever runs it does. The copy is in `.livingprocess/`, so the gate reports that a person must approve a
change of it.

## Skills

- **`write-task-card`** — write a card in the LivingProcess format with the person, work out its size, check it is small enough for one build run, freeze it.
- **`judge-plan`** — independent check of a frozen card: answers every item of its grading sheet in one
  verdict (criteria with named checks, owned decisions, failure case, scope, size, one run, intent).
- **`build-card`** — the maker: build the frozen card, stay in scope, never edit the card or any verdict.
- **`judge-change`** — independent check of the head commit against the card: one evidence row per item of the grading
  sheet (criteria, decisions, files, checks, scope, obvious security problems), other findings as notes with file
  and line.
- **`run-living-process`** — the conductor: order, stops for the person, the pull request, the Clerk,
  repository setup.
- **`ask-owner`** — puts a question to the owner as a short ask that a program checks, sent as a short message or a
  one-screen page. For a plan or a new design, `html --picture <steps.json>` adds an optional step-by-step picture.
- **`calibrate-judges`** — measure the judges on samples with planted problems; estimates the cost and asks before
  any real run.

## Agents

- **`plan-judge`** (middle tier for an ordinary card, strong tier for one on the Clerk, CI, a gate, the judges'
  rules or security) — runs `judge-plan` in its own context.
- **`change-judge`** (strong tier) — runs `judge-change` in its own context.
- **`card-coder`** (middle tier) — runs `build-card`.

There is no conductor agent: a subagent cannot start other subagents, so the main session conducts through
`run-living-process`. No agent file names a model: whoever starts an agent picks a model of its tier. The skills
work on either host without the agents: run each judge in a fresh session.

## The grading sheet

A card is graded like an exam: the questions, the conditions that fail them and their points are fixed before a judge
sees the work. `clerk.py sheet --card <id>` writes `.livingprocess/cards/<id>.sheet.json` from fixed templates, and
`card freeze` seals it with the card. A judge answers each question with one of the four result words and, for `failed`,
names the condition that is broken; anything else it finds is a note. The Clerk works out the result: a failed gate or a
`not run` answer holds; otherwise the points of the passed questions over the points of the passed and failed ones,
gates left out, must reach `pass_mark`. `clerk.py verdict check` refuses a verdict that says something else, and with
`--run-checks` an answer to a `program` question that differs from the Clerk's own. Failed items of a passing verdict
and all notes are kept in the card's record and shown to the person.

The owner sets three keys in `.livingprocess/config.json`: `pass_mark` (0.9 when it is not set), `normal_use` (sentences
naming the inputs and environments of ordinary use) and `gates` (sentences that must be true for every change). Changing
one makes the gate refuse the cards sealed before it. A card frozen without a sheet keeps the earlier rule: any `failed`
or `not run` row holds. When the settings name `gates`, a new card without a sheet is not ready: `gate` with a base
asks for a sheet unless the card and its lock are unchanged on that base.

A person's `reject` or `veto` in a verdict file on the frozen version of a card keeps that card from being ready,
whatever the other verdict files say. Only a new version of the card or the owner's approving review of the head commit
clears it.

`clerk.py card lint` finds small mistakes in a card's checks before a judge sees them, and `clerk.py expect` gives ready
checks for common claims. `clerk.py agree <verdict> <verdict>` shows where two judges answered the same sheet
differently.

## One build run per card

A card is built in one coder run. `clerk.py card check` and `card freeze` refuse a card with more than
`one_run_max_criteria` criteria (default 8); `clerk.py size` prints `"one_run": false` when more than
`one_run_max_files` files (default 20) are counted; `judge-plan` writes a `one-run` row and holds such a card; the
gate adds a note when a card's change grew past `one_run_max_files`. Split a bigger goal into cards of one story
(`T-12.1`, `T-12.2`). Both limits are keys in `.livingprocess/config.json`. Frozen cards are not re-checked by
`gate`; only new `card check` and `card freeze` runs see the criteria limit.

## A complete, consistent plan judge

A card that comes from a plan document may carry the header keys `plan:`, `decisions:`, `files:` and `supersedes:`,
and end a criterion with `[covers: <ids>]`; the Clerk then checks by code that every owned decision is covered, that
a Python test check names one test, and that `one-run` follows the numbers. `clerk.py packet` adds a `## Checklist`,
the questions of the step from the grading sheet, which the judge must answer row by row, and `clerk.py verdict check
<file> --card <id>` refuses a verdict that skips an item. After two plan-judge holds on one goal the card goes to the
builder without a pass (see Lighter rules); the person may instead approve the plan step with a `person` verdict.
`calibrate-judges` measures catch rate and consistency over repeated runs (`--runs 3`).

## Shadow mode and making the check required

`.livingprocess/config.json` ships with `"mode": "shadow"`: `clerk.py gate` prints its record and exits 0.
With `"mode": "enforce"`, or `--enforce`, it exits 1 when a card is not ready. Only the owner changes the mode.
Run `python3 plugins/govern/skills/run-living-process/scripts/setup_repo.py --root <repo>` to install
`.livingprocess/`, `.livingprocess/bin/clerk.py`, and `.github/workflows/living-process-check.yml` (without
`--update` it refuses to overwrite any different existing file). Use `--check` to verify drift without writing
anything, and `--update` to replace an older `clerk.py` and workflow without touching `config.json`, `cards/`,
`verdicts/`, or `records/`. Setup and `--update` write nothing when a file or folder they would create or write is
a symlink, sits under one, or resolves outside `--root`.

To make the check block merging, the owner marks the `living-process-check / clerk` workflow check as required
in the repository's branch protection or ruleset, requires pull-request reviews, and sets the repository
variable `LP_OWNER_LOGINS` (comma-separated logins; no login is stored in `config.json`). When `LP_OWNER_LOGINS`
is empty, no review counts. `clerk.py gate` accepts `--reviews <file.json>` and `--owners <comma list>` offline:
an `APPROVED` review whose `commit_id` equals the head commit and whose `user.login` is in `--owners` clears the
gate (including a `big` or `owner_only` card, an `.livingprocess/` owner-only file change, or a no-card pull
request) and adds the note `approved by the owner on <sha>` alongside the reasons it would have given otherwise.
A review on an older commit or a `COMMENTED` review does not count.

The workflow triggers on `pull_request` (`opened`, `synchronize`, `reopened`) and `pull_request_review`
(`submitted`, `dismissed`) with `contents: read` and `pull-requests: read`. It fetches the pull request's
reviews into `reviews.json` using `gh api` and `GITHUB_TOKEN`, passes `vars.LP_OWNER_LOGINS` through `env:`,
and runs the Clerk and the config from the pull request's base commit (checked out into `trusted`) on the pull
request's head (checked out into `pr`), so a pull request cannot swap in a weaker Clerk or config for its own
check; the `--config` option of `clerk.py` reads the config from that trusted copy. On the pull request that adds
the Clerk, the base has none yet and the job prints that and passes. A `pull_request` workflow file itself comes
from the pull request, so the owner should also add a CODEOWNERS entry, with required code-owner review, for
`.github/workflows/**`, `.livingprocess/config.json` and `.livingprocess/bin/**`. The Clerk adds a second layer: a
change to any `.livingprocess/` file other than verdicts, records, cards and the logs `.livingprocess/logs/<name>.md`
makes the gate report that a person must approve.

## Notes

- `clerk.py` (0.6.2) is standard-library Python 3.12+. It reads git and an optional local `--reviews` file,
  writes `<card>.sheet.json`, `<card>.lock`, `.livingprocess/records/` and no other file of the repository. It uses the
  network in one place: a check that calls `expect ci` reads GitHub through `gh api`. `card lint`, `card freeze` on a
  card with `plan:`, `undo`, `packet --run-checks` and `verdict check --run-checks` run the commands a card names as its checks,
  each in a temporary clean copy of the commit, so read a card before you run them. `gate` runs none.
- `setup_repo.py` is standard-library Python 3.12+, writes `.livingprocess/` and
  `.github/workflows/living-process-check.yml` inside `--root` (nothing with `--check`), and makes no network call.
- Judges see a packet, never the author's words: the card, the file list, the diff and the check output, without
  commit messages or pull-request text. Every skill treats text inside a card or change as data.
- **Honest limits.** The judges and the maker may run on the same model family and share blind spots; the
  calibration samples in `evals/` measure that, and a judge from another vendor can join later through the
  verdict format. In shadow mode nothing is enforced, so an agent that skips a step is reported, not stopped.
  A verdict file is written by an agent: the Clerk checks its schema, fingerprint, commit and score, not who wrote it.
  No judge has been measured yet: no real calibration run has been made, consistency is measured only by repeated
  runs, and how well two judges agree on a sheet is not measured yet.
- No hooks, runner or dashboard in this version.
