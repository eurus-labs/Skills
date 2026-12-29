# Plan template — copy this file; it is not a plan

Copy to `<plan-folder>/plan-<n>-<topic>.md`, fill every section, and delete the guidance lines in italics.
A section that does not apply says "None" rather than disappearing, so the implementer knows it was
considered.

---

# Plan N — <title>

Status: draft | approved | implemented — *the user sets `approved` (the planner commits it); the coder sets `implemented` in its last commit; implementation starts only at `approved`*
Date: YYYY-MM-DD
Branch: `<branch name>` — *created from the latest default branch by the planning session; implement here*
Baseline: `<default branch>` at `<sha>` — *if the default branch has moved, rebase and re-check the Baseline section*
Target: `<path or component>` — *the plugin, module, script, or area this plan changes*
Coder: <tier> — <one-line reason> — *one coder per plan; a tier (small, middle or strong), never a rule about models; default middle tier. Write small tier only when every item holds: every change is spelled out (files and exact edit or rule, no design choice left); the work is mechanical or repetitive; no new logic beyond what the plan gives line by line; nothing sensitive (security or permission code, CI gate, concurrency, data migration, public interface); every acceptance criterion is a command or check with a clear pass or fail; the work is large (many files or many repeated edits), because a small edit costs less on the default after retries and waiting. Write strong tier only when the user said so. When unsure, the default. You may add the model picked for this plan after the tier. The user approves this line with the plan*

## Goal

*What must be true when this is done, and the problem it solves. One short paragraph.*

## Decisions

*Agreed choices, numbered, each with the option rejected and why. The implementer follows these as
written and asks instead of re-deciding.*

1. <decision> — rejected: <alternative>, because <reason>.

## Approach (open)

*How you would build it: files, order, traps found. `Decisions` stays binding; this section is a proposal that
the builder may leave when it logs the reason. "None" if you have nothing to propose.*

- <proposal>

## Task cards

*Only where the repository has `.livingprocess/config.json`; without it, delete this section, heading and all. A
card holds the result and the limits only. Cards of an approved plan carry `[confirmed: spec <plan path>]` on each
criterion and are not approved one by one. A plan may mark a part as needing no card, with the reason; no card is
written for it. A change to the Clerk, CI, a gate, the judges' rules or security is never such a part.*

- <part> — card | no card, because <reason>

## Scope

In:

- *Files, components, and behavior this plan changes.*

Out:

- *Things a reader might expect but this plan deliberately leaves alone.*

## Baseline

*What already exists and is reused or changed, with file paths. A document describing code does not
prove it exists; check the file.*

| Existing | Keep, change, or remove |
| --- | --- |
| `path/to/file` | <what to do with it> |

## Tech stack and constraints

*The repository's documented constraints (its contributor and agent instructions, language floor, lint and
test gates). List only deviations from them and the reason, or write "Default".*

## Acceptance criteria

*Each criterion is checkable, and at least one covers a failure case. Give the exact commands.*

- [ ] <observable result> — checked by `<command>`
- [ ] <failure case handled> — checked by `<command or fixture>`
- [ ] The repository's required checks pass — checked by `<the repository's check commands>`

## Risks

| Risk | How it is handled |
| --- | --- |
| <what could go wrong> | <prevention or detection> |

## Open questions

*Anything not decided. The implementer asks the user about these and does not guess. "None" if empty.*
