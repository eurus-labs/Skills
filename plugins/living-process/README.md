# living-process

Runs the LivingProcess workflow inside a coding session: a person and an agent write a task card, the card is
frozen, an independent judge checks the card, a maker builds it, a second independent judge checks the change
against the frozen card, and a program (the Clerk, `clerk.py`) checks that every step happened, in order, on
the commit that will merge. Every judge writes the shared LivingProcess verdict JSON, so any tool that writes a
valid verdict can take part later. Version 0.6.1 (Clerk 0.6.0) runs in **shadow mode**: it reports and does not
block until the owner switches it on.

## Install

GitHub Copilot CLI:

    copilot plugin marketplace add eurus-labs/Skills
    copilot plugin install living-process@eurus-labs

Claude Code:

    /plugin marketplace add eurus-labs/Skills
    /plugin install living-process@eurus-labs

## The flow

1. `write-task-card` — write the card with the person, make its grading sheet and freeze both
   (`.livingprocess/cards/<id>.md`, `.sheet.json` and `.lock`).
2. `judge-plan` — an independent judge checks the card and writes a verdict.
3. `build-card` — the maker builds the card on a branch.
4. `judge-change` — a second independent judge checks the head commit against the card.
5. The Clerk — `clerk.py gate` checks the card is unchanged, every current verdict is valid, none holds and both judges passed, and the change
   verdict is for the head commit. It reads every entry of `.livingprocess/verdicts/<id>/` whose name ends in `.json`,
   in any letter case, names that start with a dot included, and ignores other names. It writes `.livingprocess/records/<id>.json`. Unless `--card` names a card, a card
   that another card in the same run `supersedes:` is skipped: no record, and it blocks nothing.
6. A person — for a `big` or `owner_only` card, approval is the pull-request review.

`run-living-process` conducts the order from the main session and sets a repository up with
`scripts/setup_repo.py` (`.livingprocess/`, `bin/clerk.py`, and the GitHub Actions workflow).

## Skills

- **`write-task-card`** — write a card in the LivingProcess format with the person, work out its size, check it is small enough for one build run, freeze it.
- **`judge-plan`** — independent check of a frozen card: answers every item of its grading sheet in one
  verdict (criteria with named checks, owned decisions, files, failure case, scope, size, one run, intent).
- **`build-card`** — the maker: build the frozen card, stay in scope, never edit the card or any verdict.
- **`judge-change`** — independent check of the head commit against the card: one evidence row per item of the grading
  sheet (criteria, decisions, files, scope, obvious security problems), other findings as notes with file and line.
- **`run-living-process`** — the conductor: order, stops for the person, the Clerk, repository setup.
- **`ask-owner`** — puts a question to the owner as a short ask that a program checks, sent as a short message or a
  one-screen page. For a plan or a new design, `html --picture <steps.json>` adds an optional step-by-step picture.
- **`calibrate-judges`** — measure the judges on samples with planted problems; estimates the cost and asks before
  any real run.

## Agents

- **`plan-judge`** (model `opus`) — runs `judge-plan` in its own context.
- **`change-judge`** (model `opus`) — runs `judge-change` in its own context.
- **`card-coder`** (model `sonnet`) — runs `build-card`.

There is no conductor agent: a subagent cannot start other subagents, so the main session conducts through
`run-living-process`. The `model` line in an agent file is honoured on Claude Code only; GitHub Copilot CLI runs the
agents on the session model. The skills work on either host without the agents: run each judge in a fresh session.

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
or `not run` row holds.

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

A card that comes from a plan document may carry the header keys `plan:`, `decisions:`, `files:` and
`supersedes:`, and end a criterion with `[covers: <ids>]`; the Clerk then checks by code that every owned decision is
covered, that a Python test check names one test, and that `one-run` follows the numbers. `clerk.py packet` adds a
`## Checklist`, the questions of the step from the grading sheet, which the judge must answer row by row, and
`clerk.py verdict check <file> --card <id>` refuses a verdict that skips an item. After two plan-judge holds on one goal the conductor stops and asks the person, who may approve
the plan step with a `person` verdict. `calibrate-judges` measures catch rate and consistency over repeated runs
(`--runs 3`).

## Shadow mode and making the check required

`.livingprocess/config.json` ships with `"mode": "shadow"`: `clerk.py gate` prints its record and exits 0.
With `"mode": "enforce"`, or `--enforce`, it exits 1 when a card is not ready. Only the owner changes the mode.
Run `python3 plugins/living-process/skills/run-living-process/scripts/setup_repo.py --root <repo>` to install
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

- `clerk.py` (0.6.0) is standard-library Python 3.12+. It reads git and an optional local `--reviews` file,
  writes `<card>.sheet.json`, `<card>.lock`, `.livingprocess/records/` and no other file of the repository. It uses the
  network in one place: a check that calls `expect ci` reads GitHub through `gh api`. `card lint`, `card freeze` on a
  card with `plan:`, `packet --run-checks` and `verdict check --run-checks` run the commands a card names as its checks,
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
