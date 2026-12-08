# Plan 37 — English-only skills, and a connected hand-off chain

Status: implemented
Date: 2026-12-08
Branch: `docs/skills-english-only-and-handoff-chain`
Baseline: `main` at `76286b7`
Target: the skills, plugin READMEs and eval definitions under `plugins/`

## Goal

Two outcomes, both asked for by the user on 2026-12-08.

1. **No Vietnamese under `plugins/`** except the archived eval results. Six skills carry Vietnamese trigger
   phrases (in their descriptions and bodies), three plugin READMEs repeat them, and six eval cases are written
   in Vietnamese. After this plan they are all in English.
2. **Each skill that ends where another one should start names that next step.** A planner review found four
   places where the work stops without saying where it goes next:
   - `coder-handoff` does not use `implement` for the coder, nor `verify-change` for its own review;
   - `group-epics` ends without naming a next step;
   - `review-tests` finds missing cases without naming `write-tests` to write them;
   - a next step in another plugin never says what to do when that plugin is not installed.

   The skills that already say "use X instead" when a request is not theirs are good and stay as they are.

## Decisions

1. **Translate, don't drop, the six Vietnamese eval cases** (the user chose this on 2026-12-08). Each keeps its
   intent: the same request in plain English, the same expected skill and the same graders. Each gets an English
   name, and its `cases.json`, `graders.json` and `expected.json` entries change together.

   | Plugin / skill | Old case | New case |
   | --- | --- | --- |
   | planning / analyze-requirements | `analyze-requirements-update-from-dou` | same name (only the prompt is Vietnamese) |
   | planning / derive-software-requirements | `derive-software-requirements-suy-ra-swr` | `derive-software-requirements-turn-analysis-into-swr` |
   | planning / group-epics | `group-epics-tach-epic` | `group-epics-split-into-epics` |
   | presentation / workflow-slides-blocks | `fires-vietnamese-template` | `fires-redraw-with-team-template` |
   | reasoning / coder-handoff | `coder-handoff-approved-giao-coder` | `coder-handoff-approved-hand-to-coder` |
   | reasoning / write-plan | `write-plan-hand-off` | same name (only the prompt is Vietnamese) |

   These six are every eval case with Vietnamese anywhere in it. The planner's review said seven; that was a
   miscount. Text such as "the request is in Vietnamese" in `expected.json` or grader descriptions is reworded.
   - Rejected: deleting them, because five planning and reasoning skills would lose their trigger checks.
   - Changed by the user on 2026-12-08 after hand-off: the new name for the derive-software-requirements case was
     `derive-software-requirements-from-final-analysis`, which an existing behavior case already uses. It is now
     `derive-software-requirements-turn-analysis-into-swr`; the existing behavior case keeps its name.
2. **Archived eval results stay as they are.** `plugins/*/evals/archive/` holds 64 files whose old prompts are
   in Vietnamese. They are records of past runs, and rewriting them would falsify those records.
   `tools/archive_eval_results.py --check` must still pass.
   - Rejected: scrubbing them, for the reason above.
3. **The Skill Manager's Vietnamese interface stays.** That is the string table and the language switch in
   `tools/build_eval_board.py`. It is not a skill (the user chose this on 2026-12-08).
4. **The descriptions keep their meaning; only the Vietnamese example phrases go.** Where an English phrase for
   the same request already exists, the Vietnamese one is simply removed. Where none exists, it is replaced by
   one English phrase with the same meaning:

   | Removed | Replacement |
   | --- | --- |
   | "phân tích requirement mới so với bản cũ" | "compare this requirement with the previous version" (already present) |
   | "cập nhật requirement analysis từ DoU (với PO)" | "update the analysis from the DoU" (already present) |
   | "suy ra software requirements (từ bản analysis)" | "derive software requirements from this analysis" (already present) |
   | "tách epic (từ software requirements)" | "split these software requirements into epics" (already present) |
   | "vẽ lại slide", "làm slide workflow", "theo template" | "redraw this slide", "make a workflow slide", "apply the template to this slide" (add any not present) |
   | "giao plan này cho coder" | "hand this plan to the coder" |
   | "lên plan để giao cho session khác" | "plan this for another session" (already present) |

   When a skill fires does not change. The root `README.md` catalog rows are checked, and changed only if one
   quotes a removed phrase.
5. **coder-handoff uses the skills that fit its own steps.** Text added to
   `plugins/reasoning/skills/coder-handoff/SKILL.md`:
   - **The subagent prompt** (Output format and step 3): "Build it with the `implement` skill (development
     plugin) when it is installed; it verifies its own work and uses the repository's verify skill if there is
     one."
   - **Step 5, review:** "When `verify-change` (verification plugin) is installed, use it to check the branch
     against the plan's acceptance criteria and keep its evidence for each criterion. Otherwise check each
     criterion yourself, as now. A criterion it reports as not met is a gap (step 6)."
   - **Step 7, after opening the pull request:** "When `review-code` (review plugin) is installed, offer it by
     name for a code-quality pass. Its findings go to the user and do not by themselves block the pull request."

   Rejected:
   - making `review-code` findings automatic gaps, because findings outside the plan's scope could loop the
     coder;
   - letting other skills call `coder-handoff` directly. A hand-off needs a written plan as its contract, so every
     road goes through `write-plan`, which already names `coder-handoff` as its next step.
6. **group-epics names the road from an epic to code.** At its Report step (step 6), add: for each epic, the
   next step is `design-solution` (reasoning plugin) when the epic's approach is not settled, then `write-plan`
   (reasoning plugin) to write its implementation plan, which goes to `coder-handoff` once the user approves it.
7. **review-tests names write-tests for missing cases.** At its Report step (step 6), add: when findings include
   missing cases and the user wants them written, name `write-tests` (same plugin) as the next step. Do not
   write them in this skill.
   - `debug-failing-test` needs nothing: it fixes the code or the test itself.
8. **A next step in another plugin says what to do when that plugin is absent.** Every next-step mention added by
   Decisions 5–7 that names a skill from another plugin ends with: "if that plugin is not installed, say which
   plugin provides it." Plugins install one by one, so the skill may not be there.
   - Existing "use X instead" routing lines are not changed.
9. **Versions.** Each plugin whose files change gets a patch bump (`CONTRIBUTING.md`: bump on every content
   change), in `.claude-plugin/plugin.json`, `.github/plugin/plugin.json` and both `marketplace.json` files. These
   are planning, presentation, reasoning and testing.
   - Generated files are rebuilt, never hand-edited: `catalog.json` and `extensions/vscode/media/catalog.json`
     with `tools/build_catalog.py`.
10. **The eval checker refuses a repeated JSON key** (added by the user on 2026-12-08 after hand-off). A
    repeated case key made `json.load` keep only the last case and drop the other without any error, which
    `tools/check_eval_definitions.py` did not see. It now loads `cases.json`, `expected.json` and `graders.json`
    with `object_pairs_hook` and refuses any JSON object that repeats a key, naming the file and the key, and
    exits non-zero. `tests/test_check_eval_definitions.py` gets a test for the refusal in each of the three files.

## Scope

In:

- **SKILL.md files:**
  - `analyze-requirements`, `derive-software-requirements`, `group-epics` (planning);
  - `workflow-slides-blocks` (presentation);
  - `coder-handoff`, `write-plan` (reasoning);
  - `review-tests` (testing).
- **Plugin READMEs:** `plugins/planning/README.md`, `plugins/presentation/README.md` and
  `plugins/reasoning/README.md`, including the presentation README's "one of them in Vietnamese".
- **Eval files:** `cases.json`, `graders.json` and `expected.json` of the affected skills.
- **Versions:** the files in Decision 9, the two generated catalogs, and the root `README.md` only if needed.
- `tools/check_eval_definitions.py` and `tests/test_check_eval_definitions.py` (Decision 10, added after hand-off).
- `CHANGELOG.md`.

Out:

- `plugins/*/evals/archive/` (Decision 2).
- `tools/build_eval_board.py` Vietnamese strings (Decision 3).
- Conversation language. Skills may still reply in the user's language where they already say so
  (`workflow-slides-blocks`); this plan removes Vietnamese text, not that behavior.
- New eval cases for the hand-off chain, and any other skill's wording.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| Vietnamese in descriptions: analyze-requirements, derive-software-requirements, group-epics, workflow-slides-blocks, coder-handoff, write-plan; in bodies: analyze-requirements:31, derive-software-requirements:29, group-epics:29, coder-handoff:21, write-plan:21 | Replace per Decision 4 |
| Vietnamese in `plugins/planning/README.md:25,34`, `plugins/presentation/README.md:25,44`, `plugins/reasoning/README.md:44` | Replace |
| Vietnamese eval cases, listed in Decision 1 | Translate and rename |
| `plugins/reasoning/skills/coder-handoff/SKILL.md` Output format, steps 3, 5 and 7 | Add per Decision 5 |
| `plugins/planning/skills/group-epics/SKILL.md` step 6 | Add per Decision 6 |
| `plugins/testing/skills/review-tests/SKILL.md` step 6 | Add per Decision 7 |
| `catalog.json`, `extensions/vscode/media/catalog.json` (each holds Vietnamese text, generated) | Rebuild |

## Tech stack and constraints

Default. Coders make no real model calls.

## Acceptance criteria

- [ ] **No Vietnamese outside the archive.** Nothing outside `evals/archive/` contains a Vietnamese letter or one
  of the removed phrases.
  - Checked by:
    `grep -rlP '[ạảãầấậẩẫằắặẳẵẹẻẽềếệểễịỉĩọỏõồốộổỗờớợởỡụủũừứựửữỳýỵỷỹđĐăâêôơư]' plugins catalog.json extensions/vscode/media/catalog.json | grep -v '/evals/archive/'`
    prints nothing, and
    `grep -rniE 'theo template|giao plan|tach.epic|suy.ra|giao.coder|ve lai slide|len plan' plugins | grep -v '/evals/archive/'`
    prints nothing.
- [ ] **The translated cases are intact.** Each translated case exists under its new name, with the same
  expected skill and the same graders. No old name is left in `cases.json`, `graders.json` or `expected.json`.
  - Checked by `python3 tools/check_eval_definitions.py` and `grep` for the old names.
- [ ] **Hand-off text is present.** The text of Decisions 5–8 is present in the three skills, and every next step
  that names another plugin's skill carries the "not installed" clause.
  - Checked by reading the diff. The planner checks each line.
- [ ] **Versions agree.** Versions are bumped and agree across `plugin.json` copies and `marketplace.json`, and
  the catalogs are rebuilt.
  - Checked by `python3 tools/validate.py` and `python3 tools/build_catalog.py --check`.
- [ ] **Failure case: a renamed case left half done.** If one of its three files keeps the old name, or a grader
  points at a missing case, `tools/check_eval_definitions.py` must fail.
  - The coder shows this once, on a scratch copy, before fixing it.
- [ ] **A repeated key is refused.** A repeated key in `cases.json`, `expected.json` or `graders.json` makes the
  checker fail, naming the file and the key; the existing tests still pass.
  - Checked by `python3 tests/test_check_eval_definitions.py` and `python3 tools/check_eval_definitions.py`.
- [ ] **Real run (planner, during review).** The six translated trigger cases are run with Haiku on
  Claude Code, under a ceiling the user sets at approval (proposed: 0.50 USD). Each must fire its skill on the
  with arm.
- [ ] **Required checks.**
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - `python3 tools/build_catalog.py --check`
  - `python3 tools/check_eval_definitions.py`
  - `for t in tests/test_*.py; do python3 "$t" || break; done`
  - `node --test extensions/vscode/test/ site/test/`
  - The results-folder listing is the same before and after the tests.

## Risks

| Risk | How it is handled |
| --- | --- |
| A skill stops firing on requests that the Vietnamese phrase used to catch | The meaning stays in the English phrases (Decision 4), and the real run checks the translated cases. Vietnamese requests are still understood by the model; they are just no longer tested. |
| An old case name lingers in one of the three eval files | `check_eval_definitions.py`, the old-name grep, and the failure-case criterion. |
| New next-step text makes a skill fire on its neighbours' requests | The text goes in step bodies, not in descriptions, so triggering is unchanged. |
| The "not installed" clause is forgotten on one mention | An acceptance criterion; the planner checks each line. |
| A version is bumped in one copy only | `validate.py` compares the copies. |

## Open questions

The real-run ceiling. The proposal is 0.50 USD, and the user confirms or changes it at approval.
