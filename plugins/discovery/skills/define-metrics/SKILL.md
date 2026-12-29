---
name: define-metrics
description: Define real-world success metrics, baselines, measurement cadence, and an explicit kill or pivot bar before building a product, feature, or workflow, separating real outcomes from vanity metrics. For running a cheap pre-build probe to test whether an idea works in practice, use empirical-check instead; for system or software functional requirements, use derive-software-requirements instead; for post-build code verification, use verify instead. Use when the user says "define metrics", "how do we measure success", "set the kill bar", "project goals", "what counts as working", or "avoid vanity metrics".
---

# Define Metrics

## Overview

Fix how real-world success will be measured before any implementation starts. Produce a short, falsifiable `Measurement Contract` covering Level 1 (technical), Level 2 (workflow/adoption), and Level 3 (economic/business) metrics, explicitly excluding vanity metrics and setting a deadline-bound kill or pivot bar.

## When to use this skill

- Before starting a new product, feature, automation, or experiment where "success" is vague.
- The user asks *"how should we measure this?"*, *"define success metrics"*, *"set a kill bar"*, or *"what counts as working?"*.
- Before running `empirical-check` when no measurable target or kill condition exists yet.

## When not to use this skill

- **Testing whether an idea actually works in real work before building** — use `empirical-check` (after defining targets here).
- **Turning an analysis into testable functional `SWR-` statements** — use `derive-software-requirements`.
- **Verifying built code, tests, or CI checks against acceptance criteria** — use `verify`.
- **Comparing technical designs or trade-offs without defining outcome metrics** — use `design-solution`.

## Hard rules

1. **No vanity metrics as primary targets.** Do not accept raw views, lines of code, commit count, number of files generated, star count, or "feels faster" as success criteria unless paired with a real outcome.
2. **Require three levels when applicable.** Separate Level 1 (technical correctness), Level 2 (workflow adoption or time saved in real use), and Level 3 (economic or user value: revenue, retained usage, defect cost avoided). If a level does not apply, mark it `N/A` and state why.
3. **Every target needs a baseline, source, and cadence.** Record how the number is measured today (or `unknown — measure first`) and the exact command, query, log, or record that will produce it. Never invent baseline numbers.
4. **Always include an explicit kill or pivot bar.** Specify the failing threshold, the deadline (date or trial count), and the concrete action (`pivot`, `shrink scope`, or `stop`). A plan without a stop condition fails this skill.
5. **Distinguish verified data from assumptions.** Mark estimated baselines and unvalidated targets clearly as `assumed`.
6. **Do not modify application code.** This skill outputs a Markdown `Measurement Contract` in the conversation (or to a file only when requested).

## Output format

Return this structure directly:

```markdown
## Measurement Contract

**Goal:** <one-sentence outcome tied to the user or project principle>
**Horizon / Deadline:** <date or sample size, e.g., Day 49 / 40 trials>
**Status:** draft | agreed

### Target Metrics

| Level | Metric | Baseline | Target | Measurement Source | Cadence |
| --- | --- | --- | --- | --- | --- |
| L1 Technical | <correctness, latency, error rate> | <measured or unknown> | <threshold> | <command/log/test> | <per run/weekly> |
| L2 Workflow | <time saved, adoption, cycle time> | <measured or unknown> | <threshold> | <record/tracker> | <weekly> |
| L3 Economic | <revenue, paid pilots, cost saved> | <measured or unknown> | <threshold> | <invoice/tracker/N/A> | <biweekly/monthly> |

### Vanity Metrics Excluded
- <metric> — <why it misleads>

### Kill / Pivot Bar
- **Kill if:** <exact condition> by <deadline> -> <action, e.g., stop track>
- **Pivot if:** <exact condition> by <deadline> -> <what changes>
- **Continue / Scale if:** <exact condition>

### Open Measurement Gaps
- <baseline or instrumentation missing before the clock starts>
```

## Steps

1. **Restate the outcome.** Read any existing project principles, goals, plan, or user brief. Write the single real-world outcome the work must move (not the deliverable it produces).
2. **Collect or flag baselines.** Ask the user only for baselines and constraints you cannot inspect directly (budget cap, time cap, deadline, target number). Mark missing baselines as `unknown — measure first`.
3. **Draft Level 1, 2, and 3 metrics.** Pick 1–2 falsifiable metrics per level. Reject proxies that can improve while the real goal worsens (Goodhart's Law).
4. **List excluded vanity metrics.** Name at least two tempting metrics that will not count as progress and explain briefly why.
5. **Write the kill / pivot bar.** Set a hard condition, deadline or sample size, and concrete next action. Check that someone reading it later can evaluate `Kill`, `Pivot`, or `Continue` without arguing.
6. **Point to the next step.** If the idea itself has not been tested in real work yet, recommend `empirical-check` to run the cheapest probe against these metrics.

## Bundled resources

None. This skill is self-contained.

## Conventions

- Write "the owner" instead of personal names.
- Keep metrics concrete, falsifiable, and tied to observable sources.
- Never fabricate precision; use explicit ranges or `unknown` when unmeasured.
