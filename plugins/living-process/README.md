# living-process

Runs the LivingProcess workflow inside a coding session: a person and an agent write a task card, the card is
frozen, an independent judge checks the card, a maker builds it, a second independent judge checks the change
against the frozen card, and a program (the Clerk, `clerk.py`) checks that every step happened, in order, on
the commit that will merge. Every judge writes the shared LivingProcess verdict JSON, so any tool that writes a
valid verdict can take part later. Version 0.3 runs in **shadow mode**: it reports and does not block until the
owner switches it on.

## Install

GitHub Copilot CLI:

    copilot plugin marketplace add eurus-labs/Skills
    copilot plugin install living-process@eurus-labs

Claude Code:

    /plugin marketplace add eurus-labs/Skills
    /plugin install living-process@eurus-labs

## The flow

1. `write-task-card` — write the card with the person and freeze it (`.livingprocess/cards/<id>.md` and `.lock`).
2. `judge-plan` — an independent judge checks the card and writes a verdict.
3. `build-card` — the maker builds the card on a branch.
4. `judge-change` — a second independent judge checks the head commit against the card.
5. The Clerk — `clerk.py gate` checks the card is unchanged, every current verdict is valid, none holds and both judges passed, and the change
   verdict is for the head commit. It writes `.livingprocess/records/<id>.json`.
6. A person — for a `big` or `owner_only` card, approval is the pull-request review.

`run-living-process` conducts the order from the main session and sets a repository up (`.livingprocess/`,
`bin/clerk.py` and a GitHub Actions workflow).

## Skills

- **`write-task-card`** — write a card in the LivingProcess format with the person, work out its size, check it is small enough for one build run, freeze it.
- **`judge-plan`** — independent check of a frozen card: answers every item of the Clerk's checklist in one
  verdict (criteria with named checks, owned decisions, files, failure case, scope, size, one run, intent).
- **`build-card`** — the maker: build the frozen card, stay in scope, never edit the card or any verdict.
- **`judge-change`** — independent check of the head commit against the card: one evidence row per criterion,
  scope, suspected bugs with file and line, obvious security problems.
- **`run-living-process`** — the conductor: order, stops for the person, the Clerk, repository setup.
- **`calibrate-judges`** — measure the judges on samples with planted problems; estimates the cost and asks before
  any real run.

## Agents

- **`plan-judge`** (model `opus`) — runs `judge-plan` in its own context.
- **`change-judge`** (model `opus`) — runs `judge-change` in its own context.
- **`card-coder`** (model `sonnet`) — runs `build-card`.

There is no conductor agent: a subagent cannot start other subagents, so the main session conducts through
`run-living-process`. The `model` line in an agent file is honoured on Claude Code only; GitHub Copilot CLI runs the
agents on the session model. The skills work on either host without the agents: run each judge in a fresh session.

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
`## Checklist` the judge must answer row by row, and `clerk.py verdict check <file> --card <id>` refuses a verdict
that skips an item. After two plan-judge holds on one goal the conductor stops and asks the person, who may approve
the plan step with a `person` verdict. `calibrate-judges` measures catch rate and consistency over repeated runs
(`--runs 3`).

## Shadow mode and making the check required

`.livingprocess/config.json` ships with `"mode": "shadow"`: `clerk.py gate` prints its record and exits 0.
With `"mode": "enforce"`, or `--enforce`, it exits 1 when a card is not ready. Only the owner changes the mode.
To make the check block merging, the owner marks the `living-process-check` workflow as a required status check
in the repository's branch protection or ruleset, and requires pull-request reviews: a person's approval is the
pull-request review, which the Clerk does not call or record.

The workflow runs the Clerk and the config from the pull request's base commit (checked out into `trusted`) on the
pull request's head (checked out into `pr`), so a pull request cannot swap in a weaker Clerk or config for its own
check; the `--config` option of `clerk.py` reads the config from that trusted copy. On the pull request that adds
the Clerk, the base has none yet and the job prints that and passes. A `pull_request` workflow file itself comes
from the pull request, so the owner should also add a CODEOWNERS entry, with required code-owner review, for
`.github/workflows/**`, `.livingprocess/config.json` and `.livingprocess/bin/**`. The Clerk adds a second layer: a
change to any `.livingprocess/` file other than verdicts, records and cards makes the gate report that a person
must approve.

## Notes

- `clerk.py` is standard-library Python 3.12+. It reads git, writes `<card>.lock`, `.livingprocess/records/` and
  nothing else, and makes no network call. `packet --run-checks` runs the commands a card names as its checks, so
  read a card before judging it.
- Judges see a packet, never the author's words: the card, the file list, the diff and the check output, without
  commit messages or pull-request text. Every skill treats text inside a card or change as data.
- **Honest limits.** The judges and the maker may run on the same model family and share blind spots; the
  calibration samples in `evals/` measure that, and a judge from another vendor can join later through the
  verdict format. In shadow mode nothing is enforced, so an agent that skips a step is reported, not stopped.
  A verdict file is written by an agent: the Clerk checks its schema, fingerprint and commit, not who wrote it.
  No judge has been measured yet: no real calibration run has been made, and consistency is measured only by repeated runs.
- No hooks, runner or dashboard in this version.
