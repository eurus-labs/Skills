# Plan 34 — move the other eight plugins' evals to JSON and remove the old eval tools

Status: implemented
Date: 2026-12-06
Branch: `feat/evals-migrate-all-plugins`
Baseline: `origin/main` at `3fdfeac192159fb99335fa4e7dde39de4c7c7e11` (plan 33 merged)
Target: `plugins/{development,docs,planning,presentation,reasoning,review,skill-authoring,verification}/evals/`;
`tools/run_eval.py`, `tools/skill_manager.py`, `tools/build_eval_board.py`, `tools/check_eval_definitions.py`;
the removed `tools/copilot_eval.py` and `tools/build_eval_scaffolds.py`; their tests; the eval docs and plugin READMEs

## Goal

Plan 32 wrote the `testing` plugin's evals as JSON. Plan 33 made `tools/run_eval.py` run and grade them on both hosts,
with a Review screen for people. The other eight plugins still keep their evals in the old per-case files
(`prompt.md`, `case.yaml`, `scaffold.sh`, `graders/*.md`), so two systems run side by side:

- `run_eval.py` serves `testing`;
- `claude plugin eval` and `tools/copilot_eval.py` serve the rest.

After this plan:
- **All nine plugins keep their evals only as JSON,** in `evals/<skill>/` or `evals/_plugin/`. That is 72 more cases
  and 153 more graders.
- **The old files are deleted.**
- **One runner is left.** `run_eval.py` runs every plugin, Skill Manager always uses it, and the old tools and
  their tests are removed.
- **Plan 35 can build on this.** It chooses the evals a change affects and runs a shared case once, and it needs
  every case to have an owner and `related_skill_ids`, which only the JSON has.

The user decided, on 2026-12-06:
- migrating the eight plugins comes before choosing affected evals;
- a case that only checks one skill stays quiet belongs to that skill;
- the old eval tools are removed in this plan;
- the planner makes a small real run during review, capped at 1 USD.

## Decisions

1. **Every native case moves into the JSON layout plan 32 defined, with no schema change.**
   - Each case gets one entry in its owner's `cases.json`, `graders.json` and `expected.json`.
   - The fields are those of plan 32, Decisions 3 to 5. The schemas in `tools/eval_schemas/` already cover every field
     the 153 graders use:
     - `tool_used`: `tool`, `input_match`, `min`, `max`, `arm`;
     - `regex`: `target`, `pattern`, `match`;
     - `file_exists`: `path`, `exists`, `arm`;
     - `llm`: rubric, plus `focus` on 7 graders.
   - The prompt front matter carries `description`, `tags`, `max_turns` and `allowed_tools` on all 72 cases, and
     `timeout_seconds` on 17.
   - Case names and grader `id`s stay exactly as they are, so archived results, `catalog.json` and the board keep
     matching.
   - Rejected: changing a schema during the move, because the move must be provably lossless (Decision 4).
   - *Changed by the user on 2026-12-06 after hand-off.* One schema does change, in step B of Decision 4 only, after
     the move is proved: an `llm` or `human` rubric becomes a list of conditions instead of two texts:

     ```json
     "rubric": {
       "context": "optional: the lines before the PASS line, joined by spaces",
       "pass_all": ["condition", "..."],
       "fail_any": ["condition", "..."]
     }
     ```

     - `context` is a non-empty string and may be left out. `pass_all` is an array of non-empty strings with at least
       one item. `fail_any` is an array of non-empty strings and may be empty. No other key is allowed, and no item
       may start with `PASS if`, `FAIL if` or `- `.
     - `tools/eval_schemas/graders.schema.json` and `tools/check_eval_definitions.py` enforce this, with tests.
     - The judge prompt in `tools/run_eval.py` has three parts: `## Context` (if any), `## Correct when ALL of these
       hold` as a bullet list, and `## Incorrect when ANY of these holds (or when any condition above fails)` as a
       bullet list, or "(nothing beyond the conditions above)" when `fail_any` is empty. The verdict stays
       `{explanation, verdict}`: one overall verdict, not one per condition.
     - The Copilot `tool_used` review items that `run_eval.py` builds use the same shape.
     - The Review screen and Skill Manager evidence show the context, the pass list and the fail list. A rubric in
       the old `correct`/`incorrect` shape in a local result still shows as two texts.
     - The board's catalog grader `rubric` string is the context, then `PASS if all of these hold:` with `- `
       bullets, then `FAIL if any of these holds:` with bullets. `catalog.json` must still not change.

2. **Owners.** Plan 32's rule, plus one rule the user added for quiet cases.
   - **A trigger case with a "must fire" grader** belongs to the skill that grader names. Example:
     `verify-change-working-tree` belongs to `verify-change`.
   - **A trigger case whose only Skill grader says one skill must stay quiet** belongs to that skill. Example:
     `review-code-quiet-test-suite` belongs to `review-code`. The case name already starts with the skill. There
     are 10 such cases, in `planning`, `reasoning`, `review` and `skill-authoring`.
     - Rejected: `_plugin`, because these cases test one skill's boundary, not the whole plugin.
   - **A `none-*` case,** where no skill must fire, belongs to `_plugin`. Its `related_skill_ids` list every skill it
     checks. There are 12 such cases, in `docs`, `presentation` and `verification`.
   - **A behavior case** belongs to the skill it uses.
   - **`related_skill_ids`** list every other skill of the plugin that the case's graders check. Example:
     `verify-change-working-tree` lists `verification/setup-verification`, because its grader says that skill must
     stay quiet. The owner is never listed.
   - The planner's survey of the 72 cases found every other case clear under these rules. A case that is still unclear
     stops the coder, who reports it.

3. **Expected file content.**
   - `risk` is `standard` for every case. Choosing `top` cases stays the user's later call.
   - `expected` is one to three plain sentences on what a correct run does, written from the case's prompt and
     graders, as in plan 32.
   - The coder may read a fixture's `README.md` to understand it. It never copies `fixtures/EXPECTED.md` text in,
     and never puts a fixture's answer into `cases.json`, which the agent under test sees.

4. **The move is proved lossless before the old files go.** The plan-32 validator, which compared the JSON with the
   native files, was removed in plan 33. It still exists at the baseline's parent commit `4508792`.
   - *Changed by the user on 2026-12-06 after hand-off: the proof has two steps.* **Step A** is the commit below, with
     the two-text rubric form `{correct, incorrect}`. **Step B** is a later commit that converts every `llm` and
     `human` rubric of all nine plugins, including `testing`'s 3 `llm` graders, to the list form of Decision 1.
   - **Step A: the first commit adds all the JSON and keeps every native file.**
   - At that commit the coder runs the plan-32 validator unchanged. It is taken with
     `git show 4508792:tools/check_eval_definitions.py` into a temporary, uncommitted file under `tools/`, and run from
     the repository root.
   - It checks:
     - prompts and their front matter, word for word;
     - situations, against `SCAFFOLDS` and `GIT_SCAFFOLDS`;
     - every grader field;
     - each `llm` rubric's `PASS if` and `FAIL if` text, word for word.
   - *Changed by the user on 2026-12-06 after hand-off.* Nine native `llm` graders have a body of more than the one
     `PASS if` line and one `FAIL if` line (a context paragraph before `PASS if`, or a bullet list after it), which
     the plan-32 validator's rubric parser rejects whatever the JSON holds. The user chose to keep all their text:
     - for every `llm` grader, `rubric.correct` is the body from its first non-blank line up to, but not including,
       the line that starts with `FAIL if`, with internal newlines and bullet lines kept and only trailing blank
       lines stripped; `rubric.incorrect` is the body from the `FAIL if` line to the end, trailing whitespace
       stripped;
     - at the JSON commit the validator, run unchanged, must report **exactly** the rubric errors of these nine
       graders and no other error for the eight plugins: `docs` `draft-architecture` and `draft-flows`; `planning`
       `analysis-findings`, `dou-points`, `software-requirements`, `names-blocking-point` and `epics`;
       `presentation` `outcome`; `review` `scoped-commands`;
     - at the same commit, an uncommitted check script must show, for every `llm` grader of the eight plugins, that
       the native body's non-blank lines equal the non-blank lines of `rubric.correct` followed by those of
       `rubric.incorrect`, word for word.
   - It may report errors for `testing` only, whose native files plan 33 already deleted.
   - The coder records both outputs and the commit's sha in the final report.
   - **A later commit deletes the native files.**
   - **Step B conversion rules** (a script outside the repository may apply them):
     - `context` is the non-blank lines before the `PASS if` line, joined by spaces, and the key is left out when
       there are none.
     - `pass_all`: a single-line `PASS if X.` becomes `["X."]`. A `PASS if all of these hold...:` line followed by
       `- ` bullets becomes one item per bullet with the `- ` removed. The lead-in is dropped, because `pass_all`
       already means all of these; a lead-in with real meaning (for example "judging by the reply and the files it
       says it wrote") goes into `context` instead.
     - `fail_any`: `FAIL if Y.` becomes `["Y."]`; a sentence is never split on "or". A line that begins "FAIL if any
       of these fails", or wording that only points back at the PASS list, has that clause dropped, and the
       remainder, with a leading "or if" or "if" removed, becomes one item; if nothing remains, `fail_any` is `[]`.
     - Every other word is kept exactly. The coder lists each item where words were dropped or moved, before and
       after, in the final report, for the planner to review one by one.
     - A rubric these rules cannot convert cleanly stops the coder, who reports it.
   - Rejected: committing a converter script, because it has no use after this plan; the coder may write one and keep
     it out of the repository.

5. **Native files are deleted, and no plugin may have them again.**
   - Delete every `plugins/*/evals/trigger/` and `plugins/*/evals/behavior/` folder: 72 cases with their `prompt.md`,
     17 `case.yaml`, 17 `scaffold.sh` and 153 `graders/*.md`.
   - `check_eval_definitions.py` already rejects a native case folder in a migrated plugin. It now rejects one in any
     plugin, because no tool reads that format any more.
   - `results/` and `archive/` stay untouched.

6. **The old eval tools are removed, and `run_eval.py` keeps what it borrowed.**
   - **Delete `tools/copilot_eval.py`.** Move into `run_eval.py`, unchanged in behavior, the parts it uses:
     - `copilot_command`, `model_flags`, `preflight`, `PREFLIGHT_HINT`;
     - `regex_holds`, `files_in`, `fact_question`, `hints`, `describe`;
     - `read`, `unique_dir`.

     `run_copilot` is already replaced by plan 33's `run_copilot_polled`.
   - **Delete `tools/build_eval_scaffolds.py`.** Move into `run_eval.py` the fixture copying (`fixture_files`, its
     `SKIP_DIRS`) and the fixture git identity.
   - **`tools/skill_manager.py`** always runs `run_eval.py`. Remove:
     - `run_copilot`, `run_claude` and `claude_command`;
     - the `copilot_eval` import;
     - the not-migrated branch.
   - **The question-and-answer path stays** in Skill Manager and the extension, unused: `Job.ask`, `/api/answer`, the
     job snapshot's `question` (always null). Removing it would change the extension's API, which is out of scope.
   - **`run_eval.py`** no longer refuses an unmigrated plugin by pointing at the old tools. A plugin with no eval
     JSON gets "no eval cases".
   - **`build_eval_board.catalog()`** reads every plugin from `load_plugin_evals` and drops its native-file
     branch. Its `frontmatter` parsing stays for `SKILL.md`.
   - **Tests:**
     - delete `tests/test_copilot_eval.py`, `tests/test_eval_scaffolds.py` and `tests/test_eval_frontmatter.py`;
     - move their still-meaningful cases into `tests/test_run_eval.py`: regex modes, the Copilot command, preflight,
       fixture copying, and a git situation rebuilt byte for byte from its fixture snapshots;
     - update `tests/test_skill_manager.py`, `tests/test_eval_board.py` and `tests/test_build_catalog.py` where they
       build native case folders or patch `copilot_eval`.
   - **Old results stay readable.** `aggregate-result.json` files written by `claude plugin eval` (no `host`) or
     `copilot_eval.py` (`"host": "copilot"`) still load on the board and in the catalog, with today's trust rules.
   - Rejected: keeping the old tools a while longer, per the user.

7. **Documentation.**
   - **`doc/running-evals.md`:**
     - remove the `claude plugin eval` and `copilot_eval.py` running sections, and any `scaffold.sh` text;
     - `run_eval.py` is the one way to run and grade;
     - say that archived results from the old runners still show.
   - **`CONTRIBUTING.md`:**
     - every plugin's evals are JSON;
     - a new plugin's evals start in `evals/<skill>/`;
     - remove the `build_eval_scaffolds.py` and `copilot_eval.py` lines;
     - a fixture change needs no regeneration step any more.
   - **The plugin READMEs that show `claude plugin eval` commands or `scaffold.sh`:** `docs`, `presentation`,
     `review`, `skill-authoring`, `verification`. Their eval sections show `run_eval.py` commands instead.
   - **`evaluate-skill` (`plugins/skill-authoring/skills/evaluate-skill/SKILL.md`) does not change.** It writes
     suites in `claude plugin eval`'s format for other people's repositories, where that format is still right.
     - `CONTRIBUTING.md` says that in this repository the result must be converted to the JSON layout before it is
       committed.
     - Rejected: teaching the skill this repository's JSON format, because the skill installs standalone and the
       format exists only here.
   - **`CHANGELOG.md`:** under `[Unreleased]`, `Changed` for the move and `Removed` for the two tools and the native
     files.
   - No plugin version changes. No skill's behavior changes, and plan 33 set the same precedent for README edits.

## Scope

In:

- New `cases.json`, `graders.json` and `expected.json` under `evals/<skill>/` and `evals/_plugin/` of the eight
  plugins.
- Deleting their `evals/trigger/` and `evals/behavior/` folders.
- Deleting `tools/copilot_eval.py`, `tools/build_eval_scaffolds.py`, `tests/test_copilot_eval.py`,
  `tests/test_eval_scaffolds.py` and `tests/test_eval_frontmatter.py`.
- **`tools/run_eval.py`:** the moved helpers and the new "no eval cases" message.
- **`tools/skill_manager.py`:** one runner.
- **`tools/build_eval_board.py`:** JSON-only discovery.
- **`tools/check_eval_definitions.py`:** native folders rejected in every plugin, and the list-form rubric rules.
- *Changed by the user on 2026-12-06 after hand-off:* the rubric schema (`tools/eval_schemas/graders.schema.json`),
  the judge prompt, the Review screen and Skill Manager evidence, and `testing`'s 3 `llm` rubrics are now in scope
  (Decision 1, step B).
- Their tests.
- The docs in Decision 7.

Out:

- Plan 35: choosing affected evals and running a shared case once.
- Any change to a case's question, situation, graders or meaning. The move is one to one; step B changes only the
  shape of a rubric's text, not its words.
- Judging each condition on its own: the verdict stays one per grader.
- Choosing `top` risk cases.
- The VS Code extension and its unused question path (Decision 6).
- `evaluate-skill`'s output format.
- `results/` and `archive/` contents. `catalog.json` must not change.
- Any real model call by the coder.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| 72 native cases in 8 plugins: `development` 1, `docs` 7, `planning` 13, `presentation` 10, `reasoning` 8, `review` 11, `skill-authoring` 4, `verification` 18 | Convert to JSON, then delete |
| 153 native graders: `tool_used` 101 (`Skill` 83, `Bash` 11, `Edit` 5, `Write` 2), `llm` 22 (7 with `focus`), `file_exists` 16, `regex` 14 | Convert; all fields fit the plan-32 schemas |
| `tools/build_eval_scaffolds.py`: `SCAFFOLDS` (9 entries) and `GIT_SCAFFOLDS` (8 entries) = 17 situations; `fixture_files`, `GIT` | Situations go into `cases.json`; the copying code moves into `run_eval.py`; the file is deleted |
| `tools/check_eval_definitions.py` at `4508792` (plan 32): native-equality checks | Used once, uncommitted, to prove the move (Decision 4) |
| `tools/copilot_eval.py`; `run_eval.py` uses 12 of its names | Move those names into `run_eval.py`; delete the file |
| `tools/skill_manager.py`: `run_copilot`, `run_claude`, `claude_command`, the not-migrated branch, `Job.ask`, `/api/answer` | Remove the runners and the branch; keep the question path unused |
| `tools/build_eval_board.py` `catalog()`: native branch plus `load_plugin_evals` | JSON only |
| `plugins/skill-authoring/skills/evaluate-skill/SKILL.md` writes `claude plugin eval` format | Unchanged; documented in `CONTRIBUTING.md` |
| Plugin READMEs with `claude plugin eval` / `scaffold.sh` text: `docs`, `presentation`, `review`, `skill-authoring`, `verification` | Update the eval sections |

## Tech stack and constraints

Default: stdlib-only Python 3.13+.

## Acceptance criteria

- [ ] **Lossless move (step A).** *Changed by the user on 2026-12-06 after hand-off.* At the commit that adds the
  JSON, the plan-32 validator from `4508792`, run unchanged, reports exactly the rubric errors of the nine multi-line
  `llm` graders listed in Decision 4 and no other error for the eight plugins. An uncommitted check script shows, for
  every `llm` grader, that the native body's non-blank lines equal those of `rubric.correct` followed by
  `rubric.incorrect`. The coder's report includes both outputs. The planner reruns them on that commit during review.
- [ ] **Rubrics as lists (step B).** *Changed by the user on 2026-12-06 after hand-off.*
  - Every `llm` and `human` rubric of the nine plugins is `{context?, pass_all, fail_any}`, and the coder's list of
    dropped or moved words is reviewed item by item.
  - The schema refuses an item that starts with `PASS if`, `FAIL if` or `- `, an empty `pass_all`, and an unknown
    key; tests show each refusal.
  - The judge prompt has the three parts of Decision 1, and the Review screen shows the context, the pass list and
    the fail list.
  - `python3 tools/build_catalog.py --check` still passes with `catalog.json` unchanged.
- [ ] **All migrated.** `python3 tools/check_eval_definitions.py` exits 0, and reports all nine plugins migrated:
  87 cases and 200 graders in total.
- [ ] **Owners.**
  - Each of the 10 quiet cases sits in the folder of the skill it names.
  - Each of the 12 `none-*` cases sits in its plugin's `_plugin`, listing every skill it checks.
  - Checked by the validator and by a review of the file list.
- [ ] **Native files gone and guarded.**
  - `git ls-files 'plugins/*/evals/trigger' 'plugins/*/evals/behavior'` prints nothing.
  - A test adds a `prompt.md` case folder to an unmigrated plugin in a temporary tree and gets exit 1 naming it.
- [ ] **Old tools gone.**
  - `tools/copilot_eval.py`, `tools/build_eval_scaffolds.py` and their three test files do not exist.
  - `git grep -n "copilot_eval\|build_eval_scaffolds" -- tools tests .github` prints nothing.
- [ ] **One runner.** `python3 tests/test_skill_manager.py` shows a run of any plugin on either host starts
  `run_eval.py`.
- [ ] **Old results still readable.** `python3 tests/test_eval_board.py` shows old-format results (no `host`, and
  `"host": "copilot"`) still load with today's trust rules.
- [ ] **Moved behavior kept.** `python3 tests/test_run_eval.py` covers:
  - regex modes;
  - the Copilot command and preflight;
  - fixture copying without `README.md`;
  - a git situation rebuilt from `base` and `change`, with its branch and both commits.
- [ ] **Catalog unchanged.** `python3 tools/build_catalog.py --check` passes, and
  `git diff origin/main -- catalog.json extensions/vscode/media/catalog.json` prints nothing.
- [ ] **One small real run, by the planner during review, within 1 USD total.**
  - One trigger case per plugin, both arms, `--model haiku`, on the user's Claude Code sign-in.
  - Each with arm's Skill call is found, isolation is `checked`, and no definition or setup error occurs.
- [ ] **The repository's required checks pass:**
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - `python3 tools/build_catalog.py --check`
  - `python3 tools/check_eval_definitions.py`
  - `for t in tests/test_*.py; do python3 "$t" || break; done`
  - `node --test extensions/vscode/test/ site/test/`

  `tools/build_eval_scaffolds.py --check` leaves the list with the tool.

## Risks

| Risk | How it is handled |
| --- | --- |
| A conversion drops or changes a field, a rubric word, or a situation | The plan-32 validator compares every case word for word before deletion (Decision 4) |
| A case is filed under the wrong owner | Decision 2's rules; the validator checks single ownership; the coder stops on any unclear case |
| Removing `copilot_eval.py` breaks `run_eval.py` or Skill Manager | The moved functions keep their behavior and their tests move with them; the whole suite runs |
| A git situation is rebuilt differently without `scaffold.sh` | A test rebuilds one from its fixture snapshots and checks the branch, the commits and the files |
| Old results stop showing | A board test loads both old formats |
| CI still calls a removed tool | `git grep` acceptance check over `tools`, `tests` and `.github` |
| An `expected` sentence leaks the answer to the agent | `expected.json` is never shown to the agent under test; only the judge and the reviewer see it |
| Another branch merges first | Rebase on the latest `main` before pushing |

## Open questions

None.
