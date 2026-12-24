<!-- GENERATED FILE -- DO NOT EDIT.
     Source: shared/references/livingprocess/task-card.md
     Regenerate: python3 tools/materialize.py -->

> Copied from `spec/task-card.md` of the LivingProcess repository at commit `ebdbb50b1ce3601bdddac166659d7d6d201abf2f`.
> The section "How this plugin applies it" at the end is added here, and links to the other spec files are plain text; nothing else differs from the source.

# Task card format

Principles 1, 2 and 8. A task card is one piece of work: one change, one review. It is written before work
starts, and frozen (see Freezing). It is plain Markdown with a short header, so any tool can read and write it.

## Fields

```markdown
---
card: T-12.1            # id; a story S-12 may hold several cards
size: small             # worked out by the implementation's size rules, never lowered by the author
estimate_usd: 2.00      # estimated cost
cap_usd: 5.00           # spending cap
status: waiting         # waiting | working | needs_you | watching | done
plan: doc/plan-12.md    # optional: the approved plan this card comes from
files: coupons/*.py     # optional: the files the work is expected to change
---

## Goal
One sentence: what will be true afterwards, and why.

## Acceptance criteria
- AC1 <observable behavior> — check: <the command, test or probe that proves it> [confirmed: owner, 2026-12-19]
- AC2 ...

## Examples
- Input → expected result.
- Must not happen: <one concrete case>.

## Must not change
- <behavior or file that stays as it is>

## Out of scope
- <what an eager agent might also "fix" but must leave alone>

## Open questions
(empty before work starts)
```

## Rules

- **Every criterion is observable and names its check.** "Works well" is not a criterion.
- **The card holds the result and the limits only.** Result: goal, criteria and examples. Limits: what must not change,
  what is out of scope, the size and the cap. How to build it and how to test it stay open. For a check that is not
  written yet, the criterion gives its name only; the maker writes it, and the judge of the change looks whether it is
  real. A card holds no program, patch or exact edit, unless the exact text is itself the wanted result.
- **`files:` is the expected area, not a to-do list.** The maker may change another file when the result needs it and
  no limit protects it, and logs it. The size is worked out from the real change, so a protected file still needs the
  owner.
- **Tags.** `[confirmed: owner, <date>]` or `[confirmed: spec <path>]` when the criterion matches what people want;
  `[observed]` when it only describes what the code does today. Only confirmed criteria can be pass criteria.
  `[keeps]` is added when the criterion protects something that works already, so its check passes before the work is
  built too. The criteria of a card from an approved plan carry `[confirmed: spec <plan path>]`, and the card then
  needs no approval of its own. A person approves every card without a plan, and every criterion that no decision of
  the plan supports, because that one changes the plan.
- **Open questions are empty before work starts.** They are answered by a person, never guessed.
- **The intent question.** Before work starts, a judge asks: *"Could someone meet every word of this card and still
  miss what was meant?"* If yes, the card goes back with the missing criterion.
- **Status names** are the same everywhere: `waiting`, `working`, `needs_you`, `watching`, `done` (with a result:
  `ok`, `blocked` or `rolled_back`). Where the card is inside the work may be a separate field (`stage`).

## The maker's log

The maker keeps `<card>.md` in the implementation's log folder: the state before the work, then one line with its reason
for each assumption, each change of approach and each changed file outside `files:`. No judge gets it, it does not count
for the size, and a commit that changes only logs does not void a verdict. Whoever planned the work reads it after the
verdict and lists the changes of approach where the person decides on the change.

## Rounds

A card is judged at most twice. What failed the second time becomes required work for the maker, with a test for each
gap, and goes to the judge of the change. An answer that a program works out is always fixed first.

## Freezing

A card is frozen before a judge reads it: its **fingerprint** is recorded, the SHA-256 of the card text together with
the acceptance checks it names, the list of "must not change" files and its grading sheet (`sheet.md`) when
it has one. A card without a plan is frozen when a person approves it. A card of a plan is frozen and judged while the
plan is a draft, and building starts only after the plan is approved.

A program check compares the fingerprint before every judgment; any difference is a veto. To change a card, write a new
version, which is frozen and approved like the first.

## How this plugin applies it

- The maker's log is `.livingprocess/logs/<card>.md`. Only `.md` files directly in that folder are logs: the Clerk
  leaves them out of the judge's packet and of the size, and a commit that changes only logs does not void a
  verdict.
- `files:` is the expected area. The size and `gate` use the files the change really touches, and the judge's packet
  shows in full a changed file that no card lists.
- A card lives at `.livingprocess/cards/<id>.md`; freezing writes `.livingprocess/cards/<id>.lock` with the fingerprint,
  and the grading sheet `.livingprocess/cards/<id>.sheet.json` when there is none yet.
- The fingerprint is the SHA-256 of the card text with the header `status:` line removed and line endings
  normalized. The status changes during the work, so it is the one thing outside the fingerprint. When the card has a
  sheet, the lock holds the SHA-256 of that fingerprint and the sheet's bytes together.
- `size` is `small`, `big` or `owner_only`. `clerk.py size` works it out from the changed paths and the repository's
  config, and it is never lower than the size on the card.
- A card is built in one coder run. `clerk.py card check` and `card freeze` refuse more than `one_run_max_criteria`
  (default 8) criteria, `clerk.py size` says `one_run: false` above `one_run_max_files` (default 20) files, and the
  plan judge holds such a card; a bigger goal becomes several cards of one story (`T-12.1`, `T-12.2`).
- Optional header keys for a card that comes from a plan document: `plan: <path>` (the plan), `decisions: <comma
  list>` (the plan's decision or requirement ids the card owns, for example `3, 4a, 6`), `files: <comma list of
  paths or globs>` (where the change is expected) and `supersedes: <card id>` (the held card this one replaces). A
  criterion may end with `[covers: <ids>]`. With `decisions:`, `card check` errors on an id no criterion covers and
  on a `[covers:]` id the header does not list. Without `plan:` none of these is required.
- On a card with `plan:`, a criterion's check that is a Python test runner (`python -m unittest`, `pytest`) must name a
  test (`mod.Class.test_x` or `path::test_x`), not a module or class, and a criterion that lists N cases with `;` names
  at least N tests. Config `check_granularity: "any"` turns this off.
- `clerk.py card lint <card>` runs each criterion's check on a clean copy of the base commit and reports small mistakes:
  a command that cannot run or needs a shell, a placeholder left in it, a check that passes before the work is built.
  Tag a criterion `[keeps]` when its check must pass before and after. `card freeze` on a card with `plan:` runs the
  same lint and writes no lock while there is an error.
- `clerk.py expect <helper>` gives short, tested checks (`absent`, `unchanged`, `no-match`, `blob`, `edits`, `ci`), so
  a card needs no inline program for them. An `## Exact edits` section holds one JSON list in a fenced block, each entry
  with `path`, `old` (text that occurs exactly once) and `new`; `expect edits` compares the result with it.
- The plan judge answers the plan step of the card's grading sheet (`sheet.md`). For a card without a sheet it answers
  a checklist the Clerk builds from the card (`clerk.py packet`): one item per criterion
  (`AC<n>`), owned decision (`D:<id>`), file in `files:` (`F:<path>`), and `failure-case`, `scope`, `size`, `one-run`,
  `intent`. `intent` is `failed` only when it quotes a plan or card line that no criterion checks.
