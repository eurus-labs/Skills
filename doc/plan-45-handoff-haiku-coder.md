# Plan 45 — `coder-handoff` gives simple, mechanical plans to Haiku

Status: implemented
Date: 2026-12-10
Branch: `feat/reasoning-handoff-haiku-coder`
Baseline: `main` at `c88ce3d69c81dc8e9e407fe895ff53efb3b1ce17`
Target: `plugins/reasoning/skills/coder-handoff/SKILL.md`, `plugins/reasoning/skills/write-plan/` (`SKILL.md` and
`references/plan-template.md`), `plugins/reasoning/README.md`, `plugins/reasoning/evals/coder-handoff/`, the
`reasoning` version in its manifests, `AGENTS.md`, `CHANGELOG.md`

## Goal

Today an Opus or Fable planner always hands its plan to Sonnet. Haiku is used only when the user names it
(`coder-handoff` rule 11, from plan 11). Many plans do not need Sonnet: renaming, moving text, updating counts
and lists, applying the same edit across files, data clean-up with rules the plan spells out. Haiku builds
those well and costs much less.

When this is done:
- the planner proposes the coder in the plan itself, with a short reason, so the user sees and approves it
  together with the plan;
- it proposes Haiku only when the plan passes a fixed checklist of "simple and fully specified";
- `coder-handoff` dispatches to the coder the plan names, still inside the tier rule;
- a Haiku run that fails twice is escalated to the stronger lower coder (Sonnet), so a weak result costs at most
  one retry before the stronger model takes over.

The same applies to GPT on Copilot: luna in place of terra.

## Decisions

1. **The coder is chosen once per plan, not per step.** One plan goes to one coder model.
   - Rejected: routing each plan step to its own model, because the plan's branch is one contract with one
     coder whose last commit sets `Status: implemented` (`coder-handoff` rules 4 to 6 and the TLA+ model in
     `.github/skills/skills-verification-kit/specs/HandoffProtocol.tla`). Several coders in sequence would need
     a new done signal, more review rounds and a changed model. A plan whose steps differ that much should be
     split into two plans.
2. **The plan header gains a `Coder:` line, written by the planner in `write-plan`.**
   - Format: `Coder: <model> — <one-line reason>`, for example
     `Coder: haiku — mechanical: rename one key in 14 files, every edit listed in Decision 2`.
   - Place: right after `Target:` in the template header and in the `write-plan` Output format example.
   - The user approves it together with the plan. Changing it after approval is a plan change and goes through
     the user, like any other (`coder-handoff` rule 2).
   - A plan without the line (every plan before this one) keeps today's default: the stronger lower coder.
   - Rejected:
     - `coder-handoff` deciding silently at dispatch, because the user would not see the choice before it runs;
     - a separate question to the user at every hand-off, because it adds a step to every plan.
3. **Haiku (or luna) is proposed only when every item of this checklist holds.** Otherwise, or when unsure, the
   planner writes the default coder (Sonnet, or terra).
   1. Every change is spelled out in the Decisions or Scope: the files, and the exact edit or a rule that gives
      it. No design choice is left to the coder.
   2. The work is mechanical or repetitive: renames, moving or rewording given text, updating counts and lists,
      the same edit across many files, data processing with stated rules, look-ups.
   3. No new logic beyond what the plan spells out line by line.
   4. Nothing sensitive: no security or permission code, no CI gate or workflow, no concurrency, no migration of
      data, no change to a public interface other skills or users call.
   5. Every acceptance criterion is a command or a check with a clear pass or fail.

   The checklist is written in `coder-handoff` (rule 11) and, shortened, in the template's guidance for the
   `Coder:` line, because a `SKILL.md` states its own rules and `write-plan` fills the line.
   - Rejected: a size limit in files or lines, because a large mechanical edit suits Haiku and a small subtle
     one does not.
4. **Rule 11's table becomes:**

   | Planner | Coder |
   | --- | --- |
   | Claude Fable or Opus | Sonnet by default; Haiku when the plan's `Coder:` line says haiku or the user names it |
   | Claude Sonnet | Haiku |
   | Claude Haiku | Haiku (lowest tier, same model) |
   | GPT astra or sol | terra by default; luna when the plan's `Coder:` line says luna or the user names it |
   | GPT terra | luna |
   | GPT luna | luna (lowest tier, same model) |

   Everything else in rule 11 stays: the allowed set, the tiers, learning the planner's model from the host,
   and asking before a coder that breaks the rule. A `Coder:` line that names a model the rule does not allow
   for this planner (for example `sonnet` under a Sonnet planner, or `opus`) is treated like a user naming
   it: say which part it breaks and dispatch only after the user confirms.
5. **Escalation after two failed runs of the weaker coder.** A run fails when it returns with `Status` still
   `approved`, or when its review finds a gap.
   - After the first failure, the fix run stays on the same coder, because the gaps are now specific and
     listed in its prompt.
   - After the second failure in a row on Haiku (or luna), the next run goes to the stronger lower coder
     (Sonnet, or terra), with the gaps. This needs no question: it is the default coder the rule already allows.
   - When no stronger lower coder exists (a Sonnet or terra planner, or the lowest tier), do not escalate on your
     own: tell the user the coder failed twice and ask whether to try once more or to run the plan with
     `implement` themselves.
   - The planner does not edit the plan's `Coder:` line when it escalates (rule 6: no pushes after approval).
     The report says what ran.
   - Rejected:
     - escalating after the first failure, because a specific gap list is the kind of work Haiku does well;
     - never escalating, because a plan could loop on a coder too weak for it.
6. **The report's `Coder:` line names how the coder was chosen.** New wordings beside the existing ones:
   `chosen in the plan` and `escalated from haiku after 2 failed runs`, for example
   `Coder: haiku (planner: opus; two tiers lower, chosen in the plan)` and
   `Coder: sonnet (planner: opus; one tier lower, escalated from haiku after 2 failed runs)`.
7. **`AGENTS.md` and the plugin README describe the new default.** `AGENTS.md`'s "here `model: sonnet`" becomes
   Sonnet by default and Haiku when the plan's `Coder:` line says so. The README's `coder-handoff` paragraph and
   "How the hand-off works" step 3 say the same, and the `write-plan` paragraph names the `Coder:` line.
8. **One new trigger eval case**, `coder-handoff-hand-to-haiku`: "Plan 9 is approved and it is a simple rename.
   Hand it to Haiku to implement." It should fire `coder-handoff`. Its `expected.json` entry follows the existing
   ones. The suite is not run by this plan (it spends money); the user runs it if they want.
9. **Version.** `reasoning` goes from 0.6.0 to 0.7.0 (behavior change) in both `plugin.json` copies and both
   `marketplace.json` copies, with a `CHANGELOG.md` entry under `[Unreleased]`. The skills' `description`
   frontmatter and the root catalog row stay, because when the skills fire does not change.

## Scope

In:

- `plugins/reasoning/skills/coder-handoff/SKILL.md`: rule 11 (table, checklist, `Coder:` line, escalation),
  step 3 (read the `Coder:` line), step 6 (escalation), the Output format's `Coder:` wordings.
- `plugins/reasoning/skills/write-plan/references/plan-template.md`: the `Coder:` header line with its guidance.
- `plugins/reasoning/skills/write-plan/SKILL.md`: the Output format example and step 5 (fill the `Coder:` line
  with the checklist).
- `plugins/reasoning/README.md`, `AGENTS.md`, `CHANGELOG.md`, the four manifest copies.
- `plugins/reasoning/evals/coder-handoff/cases.json` and `expected.json`: one case.

Out:

- Per-step routing (Decision 1) and any change to the TLA+ model: the protocol's states do not change.
- Haiku for the planner's own side work (searching, reading logs): `AGENTS.md` already allows it.
- The pipeline in the AgentInLoop project (`pipeline.toml` role-by-tier): separate work.
- Plan 44 (`fix/tools-arguments-counts-and-ci-gate`), which is open on another branch and touches tools, CI and
  tests, not these files. Only `CHANGELOG.md` may conflict; rebase on `main` if plan 44 merges first.
- Running the eval suite.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `coder-handoff/SKILL.md` rule 11 (lines 67–96): tiers, allowed set, table, override rules | Change the table and add the checklist and escalation (Decisions 3–5) |
| `coder-handoff/SKILL.md` step 3 (dispatch) and step 6 (gaps) | Change: read `Coder:`; escalate per Decision 5 |
| `coder-handoff/SKILL.md` Output format, `Coder:` line wordings | Add the two wordings (Decision 6) |
| `write-plan/references/plan-template.md` header (`Status` … `Target`) | Add `Coder:` after `Target:` |
| `write-plan/SKILL.md` Output format example and step 5 | Add the `Coder:` line |
| `tests/test_handoff_spec.py` `handoff_statuses()` reads the bullets of `coder-handoff` step 1 as `Status` values | Keep; add no backticked bullet to step 1 |
| `AGENTS.md` "Plan and Implement", "here `model: sonnet`" | Change (Decision 7) |
| `plugins/reasoning/README.md` lines 33–45 and 62–63 | Change (Decision 7) |
| `plugins/reasoning/evals/coder-handoff/` (3 trigger cases) | Add one (Decision 8) |
| `reasoning` 0.6.0 in two `plugin.json` and two `marketplace.json` | 0.7.0 |

## Tech stack and constraints

Default. Markdown and JSON only; no script changes.

## Acceptance criteria

- [ ] Rule 11's table matches Decision 4, and rule 11 holds the checklist of Decision 3 and the escalation of
      Decision 5 — checked by reading `plugins/reasoning/skills/coder-handoff/SKILL.md`.
- [ ] A plan without a `Coder:` line still dispatches to Sonnet under an Opus planner — checked by reading rule 11
      and step 3.
- [ ] A `Coder:` line that breaks rule 11 (for example `sonnet` under a Sonnet planner) leads to a question, not a
      dispatch — checked by reading rule 11.
- [ ] Under a Sonnet planner, two failed Haiku runs lead to a question to the user, not to Sonnet — checked by
      reading step 6.
- [ ] The template and the `write-plan` example carry `Coder:` right after `Target:` — checked by
      `grep -n '^Coder:' plugins/reasoning/skills/write-plan/references/plan-template.md` and reading the example.
- [ ] `Status` values still agree across the model, the skill, the template and `AGENTS.md` — checked by
      `python3 -m unittest tests/test_handoff_spec.py`.
- [ ] `reasoning` is 0.7.0 in all four manifest copies — checked by `python3 tools/validate.py`.
- [ ] The new eval case is valid — checked by `python3 tools/validate.py` and `python3 -m unittest discover tests`.
- [ ] The repository's required checks pass — checked by the list in
      `.github/skills/skills-verification-kit/SKILL.md`, with `verify-change` for the verdict.

## Risks

| Risk | How it is handled |
| --- | --- |
| The planner marks a subtle plan as simple and Haiku gets it wrong | The checklist is strict and says "when unsure, the default"; the user sees the `Coder:` line before approving; the review still checks every criterion; two failures escalate |
| Escalation loops | At most two runs on the weaker coder; then the stronger one, or the user decides |
| An edit to step 1 adds a bullet that `test_handoff_spec.py` reads as a `Status` value | Step 1 is not changed; the test catches it if it is |
| `CHANGELOG.md` conflicts with plan 44's entry | Rebase on `main` before the pull request; keep both entries |
| Haiku model names change on a host | The rule names model families (`haiku`), as the Agent tool takes them; no version ids |

## Open questions

None.
