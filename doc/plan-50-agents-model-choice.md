# Plan 50 — Add model-neutral rules for choosing a model to AGENTS.md

Status: implemented
Date: 2026-12-18
Branch: `docs/agents-model-choice`
Baseline: `main` at `b66d82cb92b1411ad27bd9bd1d1b35b5dfe65eb6`
Target: `AGENTS.md`
Coder: sonnet — one docs file, exact text given, but a hard line budget to fit; small, so the default

## Goal

Every agent that works here (Claude Code, Copilot, Codex, others) chooses a model for each part of its work the
same way: by total cost, with three roles and a fixed fallback. The rules name no vendor model, because other
hosts have other models. `AGENTS.md` stays under 120 lines.

## Decisions

1. Add a new section `## Choosing a Model` between `## Plan and Implement` and `## Validate and Report`, with
   exactly this text (a blank line before the next heading) — rejected: putting the rules in
   `.github/instructions/universal/conduct.instructions.md` with a pointer, because the user asked for
   `AGENTS.md`, which every host reads.

   ```markdown
   ## Choosing a Model

   - Choose by total cost (tokens, retries, and waiting), not by the model's tier. Split the work into parts first, then choose a model for each part.
   - Use three roles. The strongest reasoning model is the default for anything that needs judgment: design, planning, review, choosing between options, licenses, and synthesis. An engineer model, cheaper and good at code, writes code and builds what the plan says. A cheap worker model takes a part only when it is all of: mechanical (follows a template, no judgment), fully specified (clear input, an output template, a way to check it), and large (many repetitions).
   - Fall back on failure: after 3 failed worker runs, give the part to the engineer model; after 2 failed engineer runs, stop and ask the user. The reasoning model writes code only when the user says so.
   - When proposing work, name the model chosen for each part and why.
   ```

2. Make the two existing model-choice phrases in `## Plan and Implement` model-neutral, so the file names no
   vendor model — rejected: keeping `sonnet`/`haiku`/`opus` there, because the user wants the model-choice text
   general. The concrete values stay in the `coder-handoff` and `write-plan` skills, which are unchanged.
   - In the `write-plan`/`coder-handoff` bullet, replace
     `, chosen by total cost, not by the planner's tier (`sonnet` by default, `haiku` only for large mechanical plans, `opus` only on the user's word); a fixed table retries failed runs (Haiku 3 failures, Sonnet 2);`
     with
     `, chosen as in Choosing a Model (below); a fixed table retries failed runs;`
   - Replace `may go to a subagent on `model: haiku`;` with `may go to a subagent on a cheap worker model;`
3. Free the lines the new section needs by re-wrapping the `write-plan`/`coder-handoff` bullet in
   `## Plan and Implement` into fewer, longer lines. Its words do not change except as Decision 2 says —
   rejected: deleting or shortening other rules, because only the model-choice part may change.
4. Nothing else in `AGENTS.md` changes.

## Scope

In:

- `AGENTS.md`: the new section (Decision 1), the two phrases (Decision 2), the re-wrap (Decision 3).
- This plan file.

Out:

- Every other line of `AGENTS.md`, `CONTRIBUTING.md`, `.github/instructions/`, and all skills (the
  `coder-handoff` retry table and the `write-plan` `Coder:` line keep their model names).
- `CHANGELOG.md` (no plugin or skill changes).
- Open PR #132, which also edits `AGENTS.md`: whichever PR merges second is rebased on `main`.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `AGENTS.md` (119 lines) | Change as in Decisions 1–3 |
| `tests/test_instructions.py` (`AGENTS.md` under 120 lines) | Keep; must pass |
| `tests/test_export_internal.py` (exported `AGENTS.md` under 120 lines) | Keep; must pass |
| `tests/test_handoff_spec.py` (`Status` values named in `AGENTS.md`) | Keep; must pass |

## Tech stack and constraints

Default.

## Acceptance criteria

- [ ] The section is present once with the text of Decision 1 — checked by `grep -c '^## Choosing a Model$' AGENTS.md` (prints 1) and reading it
- [ ] No vendor model is named — checked by `grep -niE 'sonnet|haiku|opus|gpt|gemini' AGENTS.md` (prints nothing)
- [ ] Under the line budget (failure case: 120 or more lines fails) — checked by `test $(wc -l < AGENTS.md) -lt 120`
- [ ] Only the model-choice part changed — checked by `git diff --word-diff origin/main -- AGENTS.md` (only Decisions 1–2 words differ)
- [ ] The repository's required checks pass — checked by `python3 tools/validate.py`, `python3 -m unittest tests/test_instructions.py tests/test_export_internal.py tests/test_handoff_spec.py`, and the kit in `.github/skills/skills-verification-kit/SKILL.md`

## Risks

| Risk | How it is handled |
| --- | --- |
| The re-wrap pushes the file to 120 lines or more | The line-budget check above fails; re-wrap further, never cut a rule |
| PR #132 edits nearby lines and conflicts | Rebase the later PR on `main`; keep both changes |
| A test reads the `sonnet`/`haiku` words from `AGENTS.md` | None found by `grep`; the unit tests above catch it |

## Open questions

None.
