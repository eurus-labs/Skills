---
name: empirical-check
description: Empirically check whether a proposed idea, ask, or assumption works in real work before investing in a full build, using the cheapest falsifiable probe (under 2 hours) scored against project principles and goals. For defining success metrics and kill bars before probing, use define-metrics instead; for post-build verification of code changes or pull requests, use verify instead; for checking whether finished problems have plans, PRs, and proof, use validate instead. Use when the user says "empirical check", "test this idea first", "prove this works before building", "run a cheap probe", or "check against our principles".
---

# Empirical Check

## Overview

Test whether a proposed idea, request, or assumption actually holds in real work **before** committing to full implementation. Design and execute the cheapest falsifiable probe (under 2 hours) checked against the project's principles and goals, grade evidence across Level 1, Level 2, and Level 3, and return a clear `Go | Pivot | Kill` verdict.

## When to use this skill

- Evaluating a new feature idea, workflow change, automation, or offer before writing production code or building infrastructure.
- The user asks *"does this idea actually work?"*, *"prove it before we build"*, *"run an empirical check"*, or *"is this worth building?"*.
- A plan relies on an unverified assumption about tool limits, user behavior, cost, latency, or demand.

## When not to use this skill

- **No success metric or kill bar exists yet** — run `define-metrics` first so the probe has a pass/fail threshold.
- **Verifying already-built code, tests, or a pull request** — use `verify`.
- **Auditing a work map of problems, plans, PRs, and proof** — use `validate`.
- **Evaluating an Agent Skill or plugin with an eval suite** — use `evaluate-skill`.
- **Comparing design alternatives in conversation with no live probe** — use `design-solution`.

## Hard rules

1. **Check principles and goals first.** If a `Measurement Contract` or project principles file exists, read it before designing the probe. If no measurable threshold or kill bar exists, stop and point to `define-metrics` (or agree on one inline threshold before running).
2. **Cheapest falsifiable probe first (< 2 hours).** Choose the smallest test that can disprove the idea — a script spike, dry-run on one real case, manual shadow run, or smoke call — never a full prototype or rewrite.
3. **Never substitute theory or opinion for observed evidence.** Label claims without executed output as `unverified`. Record exact commands, sample sizes, errors, and timings.
4. **Grade evidence honestly by level:**
   - **Level 1 (synthetic / local):** works on controlled fixtures or a toy example.
   - **Level 2 (real-workflow shadow / pilot):** works on at least one real task, repo, or workflow without breaking existing rules.
   - **Level 3 (real user / economic):** observed external response, adoption, payment, or measured time/cost saved.
   State the highest level actually reached. Never claim Level 2 or Level 3 from Level 1 evidence.
5. **Respect safety and side-effect limits.** Do not touch production data, send external messages, spend money, or push irreversible changes during a probe without explicit owner agreement.
6. **Return one verdict: `Go`, `Pivot`, or `Kill`.** Include the exact failing evidence for `Pivot` or `Kill`, and the smallest next step for `Go`.

## Output format

Return this structure directly:

```markdown
## Empirical Check Report

**Idea / Hypothesis:** <one testable sentence — what must be true>
**Principles & Goals Checked:** <principle/goal/kill bar referenced, or "agreed inline threshold">
**Probe (< 2h):** <exact cheapest test run, inputs, time/cost spent>
**Highest Evidence Level Reached:** L1 | L2 | L3 | none

### Evidence Table

| Level | Check | Observed Result | Status |
| --- | --- | --- | --- |
| L1 Synthetic | <command/fixture check> | <exact output, timing, or N/A> | pass \| fail \| not run |
| L2 Real Workflow | <real task/shadow check> | <exact result or not run> | pass \| fail \| not run |
| L3 Real User / Economic | <external signal or metric> | <exact result or not run> | pass \| fail \| not run |

### Risks & Unknowns
- <what the probe did NOT test and could still fail at scale>

### Verdict: Go | Pivot | Kill
- **Reason:** <1–2 sentences anchored to observed evidence and the kill bar>
- **Next step:** <concrete smallest action — e.g., proceed to write-plan/odd, change hypothesis, or drop>
```

## Steps

1. **Locate goals and constraints.** Read relevant project principles, `Measurement Contract`, or user brief. Identify the single riskiest assumption whose failure would invalidate the idea.
2. **State a falsifiable hypothesis.** Write one sentence that can clearly pass or fail (e.g., *"X handles 3 real inputs within budget Y and beats baseline Z"*). If no pass/fail bar exists, run `define-metrics` first or ask the owner for one threshold.
3. **Design the cheapest probe (< 2 hours).** Pick the fastest real test that could kill the idea early. Confirm scope before any side effect, cost, or external action.
4. **Run the probe and capture raw evidence.** Execute in an isolated scratch directory or read-only mode. Record commands, outputs, errors, wall-clock time, cost, and sample size.
5. **Grade by Level 1 / 2 / 3.** Separate synthetic checks from real-workflow and real-user evidence. List untested risks plainly.
6. **Issue the verdict (`Go | Pivot | Kill`).** Tie the verdict directly to the observed evidence and kill bar. Recommend the next step without overbuilding.

## Bundled resources

None. This skill is self-contained.

## Conventions

- Write "the owner" instead of personal names.
- Treat a fast `Kill` that saves weeks of building as a successful check.
- Keep probe artifacts disposable and out of production code paths.
