---
name: odd
description: Run Outcome-Driven Development (ODD) end to end — inspect current state A, clarify intent, observable output B, must-fail cases, code-grounded constraints C, and proof bar in one short round (max 5 questions), build freely within C, and verify B' against B with executable evidence. Use when the user says "run ODD", "use outcome-driven development", "interview me on expected output and constraints before building", or "build this with ODD". For direct implementation of an approved plan or clear small edit without an ODD interview, use `implement` instead; for frozen cards, locks, grading sheets, and Clerk CI gates, use `run-living-process` instead.
---

# Outcome-Driven Development (ODD)

## Overview

Deliver a working, verified change by locking the **intent**, **observable outcome (`B`)**, **must-fail cases**,
**hard constraints (`C`)**, and **proof bar** up front — while keeping the implementation path (`S`) open. The
deliverable is the minimal code and test change plus the ODD handoff table proving `B'` against `B` with runnable
evidence.

## When to use this skill

- The user asks to *"run ODD"*, *"use outcome-driven development"*, or *"build this with ODD"*.
- The user wants to be interviewed on expected output, failure modes, and constraints before any file is edited.
- A feature, bug fix, or hardening task has real edge cases or invariants, and full card/lock/Clerk governance is
  heavier than needed.

## When not to use this skill

- **Supplied approved plan or clear mechanical edit with no interview needed** — use `implement` (in `development`).
- **Frozen card, grading sheet, dual independent judges, and Clerk CI gate required** (CI, security policy, or
  owner-only governance) — use `run-living-process` (in `living-process`).
- **Design advice or a written plan with no code changes** — use `design-solution` or `write-plan` (in `reasoning`).
- **Review only, no edits** — use `review-code` (in `review`).

## Hard rules

1. **Inspect current state (`A`) before asking anything.** Read the affected files, callers, interfaces, existing
   tests, and `git status` first. Never ask a question the repository already answers.
2. **At most one interview round, max 5 questions.** Never turn ODD into a multi-round questionnaire. Skip items
   already settled by `A` or the prompt. When running non-interactively (CI, headless benchmark, or subagent with no
   human available), proceed using the supplied brief and record every assumption under **Limitations**.
3. **Lock the ODD Contract before editing any file.** Keep the user's request verbatim. Include `Intent`, concrete
   `Observable output (B)`, at least one `Must-fail` case, `Hard constraints (C)`, and `Proof bar`.
4. **Keep the implementation path (`S`) open.** Do not dictate line-by-line edits up front. Adapt `S` when `A`
   reveals a simpler or safer approach, and log each material pivot under **Approach & deviations (`S`)**.
5. **Never weaken `B`, `C`, or existing tests to make checks pass.** Do not mock the unit under test to fake a
   pass. Any change to requested behavior or scope requires the user's agreement first.
6. **Every criterion needs evidence that can fail.** Include at least one adversarial or failure-path check (invalid
   input, boundary value, permission/security denial, or regression check). For bug fixes, reproduce the failure
   before editing when feasible.
7. **Stay strictly inside scope and `C`.** No unrelated refactors, formatting sweeps, new third-party dependencies
   without approval, or edits to protected files.
8. **Recommend one independent cross-vendor judge pass for high-risk work.** For security, CI, auth, or
   irreversible changes, flag that a fresh independent reviewer should check the final diff against `B` and `C` —
   never claim an independent review happened unless it actually ran.
9. **Report honestly.** Only mark `verified` when every check executed and passed with observed output. Mark
   unrun checks `not run` and existing failures `failed (existing)`.
10. **Explicit commit identity, zero AI attribution.** When committing, set `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`,
    `GIT_COMMITTER_NAME`, and `GIT_COMMITTER_EMAIL` inline per the repository's instructions (never persist via
    `git config`), check the log before pushing, and omit AI/tool trailers.

## Output format

### ODD Contract (before editing)

```markdown
## ODD Contract
Request (verbatim): "<user request>"
Intent: <concrete problem that stops happening; whether the requested mechanism is required or open>
Observable output (B):
  - B1: <input -> exact expected output>
  - B2: <input -> exact expected output>
Must-fail:
  - F1: <bad input, misuse, or edge case -> exact rejection/error with no unintended side effect>
Hard constraints (C):
  - <untouched files/APIs, backward compatibility, security/IP/cost/latency limits, no new deps>
Proof bar:
  - Deterministic checks: <exact commands/tests>
  - Human check (if any): <what the user verifies>
```

### ODD Handoff (after verifying)

```markdown
## ODD Handoff
Status: verified | verification incomplete | checks failing | blocked

### B' vs B evidence
| ID | Check / command | Result | Observed evidence |
| -- | --------------- | ------ | ----------------- |
| B1 | `<command or test>` | passed / failed / not run | <exact result> |
| F1 | `<command or test>` | passed / failed / not run | <fails before fix / rejects cleanly after> |
| C  | `<regression suite / diff check>` | passed / failed / not run | <existing tests unmodified; scope clean> |

### Approach & deviations (S)
- <key design choice or pivot and why>

### Limitations
- <assumptions made, unrun checks, or cross-vendor judge recommendation for high-risk changes>
```

## Steps

1. **Inspect current state (`A`).** Run `git status` to preserve existing work. Read repository instructions,
   affected source files, callers, configs, and existing test suites. Note the real test and lint commands.
2. **Run the 1-round ODD interview (max 5 questions).** Ground every question in `A` with concrete defaults the
   user can confirm or strike down:
   - **Intent (Why):** What concrete problem stops happening once this works — and is the proposed approach
     required, or open to a simpler way?
   - **Observable output (`B`):** Give 1–2 exact input → output scenarios proving the intent is met.
   - **Must-fail case:** What realistic bad input, misuse, or edge case must fail or reject cleanly?
   - **Hard constraints (`C`):** Propose concrete invariants found in `A` (untouched files/APIs, backward
     compatibility, security/IP boundaries, latency/cost caps, existing tests untouched) for confirmation.
   - **Proof bar:** Which deterministic command proves `B` and `C`, and what part will the user verify personally?
   Skip questions already answered. Do not run a second interview round unless a direct contradiction blocks work.
3. **Lock the ODD Contract.** Emit the `## ODD Contract` block in the conversation (persist to a file only if the
   user asks). Do not edit repository files before it is locked.
4. **Build and iterate (`S`) within `C`.** Choose the simplest solution matching repository conventions. Handle
   edge cases and failure paths named in `B`, `F`, and `C`. Add focused automated tests covering each `B` and `F`
   item; never alter existing tests unless the request explicitly changes that contract.
5. **Verify deterministically (`B'` vs `B`).** Run narrow tests first, then the full affected suite and project
   checks (lint/type/security if configured). Inspect `git diff` for scope drift, unintended side effects, and
   weakened assertions. Fix regressions caused by the change; stop after two failed repair attempts on the same
   issue with no new evidence and report `checks failing`.
6. **Hand off.** Emit the `## ODD Handoff` block with exact observed results. For high-risk changes (security, CI,
   auth, or irreversible state), explicitly recommend one independent cross-vendor judge pass on the final diff.

## Bundled resources

None. Everything this skill requires is in this file.

## Conventions

- No network calls and no package installations unless the user explicitly approves.
- Never run destructive Git commands (`reset --hard`, `checkout -- <file>`, `clean`, force-push) without explicit
  confirmation.
- Keep the ODD Contract and Handoff concise and grounded in observed command output.
- Do not write extra metadata files (`.lock`, grading sheets, or verdict JSON) unless the user asks for them.
