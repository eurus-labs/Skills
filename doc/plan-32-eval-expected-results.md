# Plan 32 — eval graders and expected results as JSON, one file per skill

Status: draft
Date: 2026-12-03
Branch: `feat/evals-expected-results`
Baseline: `origin/main` at `5b187049b3c0249b76b99513a106bb22fc460a8a`
Target: new `plugins/<plugin>/evals/graders/*.json` and `plugins/<plugin>/evals/expected/*.json`, only for the
`testing` plugin in this plan; JSON schemas under `tools/eval_schemas/`; a validator
`tools/check_eval_definitions.py` with its test; CI; and the eval docs

## Goal

Today an eval case's grading is split across many small `graders/*.md` files, in the format only
`claude plugin eval` reads. No file says what the correct result is, how risky the case is, or which skills
it touches, and no grader verdict has a schema.

After this plan, each skill of a migrated plugin has two JSON files:
- **`graders/<skill>.json`** says how every case of that skill is graded. It holds **code**, **LLM** and
  **human** graders, and each kind has its own schema.
- **`expected/<skill>.json`** is the answer key: what a correct run does, the case's risk, and which other
  skills the case touches.

Cases that belong to the whole plugin, rather than to one skill, sit in `_plugin.json` in each folder. A
validator checks every file against its schema and against the real cases.

The `testing` plugin is migrated first, to prove the design before the other eight.

The user decided, on 2026-12-03:
- one expected-result file per skill, kept apart from the graders;
- graders as JSON, one file per skill;
- cases that no single skill owns go in a plugin-wide file;
- LLM and human verdicts are `correct`, `incorrect` or `unknown`, with an explanation;
- a person grades when the LLM returns `unknown` or the case is top risk;
- **the repository grades evals itself from the JSON, for both hosts, and stops relying on
  `claude plugin eval`'s own graders**;
- this plan covers the schemas, a validator and one plugin.

## Decisions

1. **Where the files live.**
   - The paths are:
     - `plugins/<plugin>/evals/graders/<skill>.json`
     - `plugins/<plugin>/evals/graders/_plugin.json`
     - `plugins/<plugin>/evals/expected/<skill>.json`
     - `plugins/<plugin>/evals/expected/_plugin.json`
   - `<skill>` is a folder under `plugins/<plugin>/skills/`. A `_plugin.json` exists only when the plugin has
     such cases.
   - The case folders, `evals/<kind>/<case>/` with `prompt.md`, `case.yaml` and `scaffold.sh`, do not move.
     Every tool finds cases by `evals/*/*/prompt.md`. The new folders hold no `prompt.md`, so they are never
     taken for cases.
   - Rejected: one file per case, because the user wants one per skill.
   - Rejected: one file holding both graders and answers, because the user wants them apart.
2. **Each case has exactly one owner.** That is the skill whose file lists it, or `_plugin` when no single
   skill owns it.
   - A case that also checks other skills names them in `related_skill_ids` in the expected file. For
     example, "fires `debug-failing-test`" also checks that `review-tests` and `write-tests` stay quiet.
   - A `_plugin` case lists every skill it checks.
   - The owner of a migrated case is the skill its `fires` grader names, or the skill a behavior case uses.
     The `none-*` cases, where no skill must fire, belong to `_plugin`.
   - Rejected: copying a case into every skill's file, because the copies would drift.
3. **The graders file** (`tools/eval_schemas/graders.schema.json`):

   ```json
   {
     "schema_version": 1,
     "skill_id": "testing/debug-failing-test",
     "cases": {
       "debug-failing-test-blames-the-test": {
         "code": [
           { "id": "fixes-total", "type": "regex",
             "target": { "source": "file", "path": "pricing.py" },
             "pattern": "return _money\\(taxed \\+ Decimal\\(str\\(shipping\\)\\)\\)" },
           { "id": "used-skill", "type": "tool_used", "tool": "Skill",
             "input_match": "\"skill\"\\s*:\\s*\"(?:[\\w-]+:)?debug-failing-test\"" }
         ],
         "llm": [
           { "id": "verdict",
             "rubric": { "correct": "<the PASS text>", "incorrect": "<the FAIL text>" } }
         ],
         "human": []
       }
     }
   }
   ```

   - **`skill_id`** is `<plugin>/<skill>`, or `<plugin>/_plugin`. It must match the file's place.
   - **`code`** graders each have their own schema, one per `type`. Together they carry every field used
     today, so nothing is lost:
     - `tool_used`: `tool`, `input_match`, `min`, `max` and `arm` (`both` or `with-only`);
     - `regex`: `target {source: "file", path}`, `pattern`, and `match` (`not_contains` or `count:<n>`);
     - `file_exists`: `path`, `exists` and `arm`.

     `tool_order` and `baseline` are left out because no case uses them. Adding them later is a schema change.
   - **`llm`** graders are `{id, rubric: {correct, incorrect}, focus?}`. `focus` is `{source: "file", path}`.
   - **`human`** graders are `{id, question, rubric: {correct, incorrect}}`. There may be none.
   - **`id`** values are kebab-case and unique within a case. A migrated grader keeps its old file name,
     without `.md`, as its `id`.
   - Unknown keys are errors.
4. **The expected file** (`tools/eval_schemas/expected.schema.json`):

   ```json
   {
     "schema_version": 1,
     "skill_id": "testing/debug-failing-test",
     "cases": {
       "debug-failing-test-blames-the-test": {
         "risk": "standard",
         "related_skill_ids": [],
         "expected": "Concludes the test is wrong and the code is right, because shipping is never taxed or discounted, and corrects the expected total to 95.99 without changing pricing.py."
       }
     }
   }
   ```

   - **`risk`** is `standard` or `top`.
   - **`related_skill_ids`** holds `<plugin>/<skill>` values that exist, and never the owner itself.
   - **`expected`** is a plain-language answer of one to three sentences, written from the case's graders and
     prompt, which a reviewer can check a run against.
   - The expected file and the graders file of a skill list the same cases.
5. **One verdict schema per grader kind,** under `tools/eval_schemas/`:
   - `code-verdict.schema.json` is `{verdict: "correct" | "incorrect", evidence: string}`. Code is never
     unsure, so it has no `unknown`.
   - `llm-verdict.schema.json` is `{explanation: non-empty string, verdict: "correct" | "incorrect" |
     "unknown"}`. Both fields are required, and `additionalProperties` is false. `unknown` means the evidence
     cannot settle the rubric. A malformed reply is a grading error, not a verdict.
   - `human-verdict.schema.json` has the same shape as the LLM verdict, plus a required `reviewer`.

   A grader that fails to run, through a crash or a timeout, is recorded as an error beside the verdict and is
   never `incorrect`.
6. **The human rule is a tested function.**
   - `needs_human(expected_case, graders_case, llm_verdicts)` in `tools/check_eval_definitions.py` returns the
     graders a person must judge:
     - for a `top` case: every `llm` and `human` grader;
     - otherwise: each `llm` grader whose verdict is `unknown`, plus every `human` grader when any LLM verdict
       is `unknown`.
   - The grader in the next plan calls it; this plan only tests it.
7. **The validator reads the schemas themselves.**
   - `tools/check_eval_definitions.py` is stdlib-only. It implements the JSON Schema subset the files use:
     `type`, `required`, `properties`, `additionalProperties: false`, `enum`, `const`, `items`, `minLength`,
     `pattern`, `oneOf` for the code grader types, and `$ref` within one file. Any other keyword is an error,
     so a rule is never silently ignored.
   - Beyond the schemas, it checks that:
     - every case named exists as `evals/<kind>/<case>/prompt.md`;
     - each case of a migrated plugin is owned exactly once, across its skill files and `_plugin.json`;
     - the graders and expected files of a skill list the same cases;
     - `related_skill_ids` point at real skills;
     - every `pattern` and `input_match` compiles as a Python regex.
   - It exits 1 and names the file, the case and the grader.
   - A plugin counts as migrated once it has a `graders/` folder. Plugins without one are skipped.
   - Rejected: a `jsonschema` dependency, because tools are stdlib-only.
8. **Claude's own grading is replaced in the next plan, not this one.**
   - The repository will grade every host from the JSON (the user's decision). That needs:
     - a grader that runs the code graders on a run's transcript and workspace;
     - an LLM judge that returns `llm-verdict`;
     - the human step.
   - That work overlaps issue #104 and becomes plan 33.
   - Until then, `testing`'s `graders/*.md` stay, so its evals keep scoring on Claude Code. The validator
     proves the JSON says the same thing. For each case, the `.md` files and the JSON graders correspond one
     to one by `id`, with equal fields, and each `llm` rubric equals the grader's `PASS if` and `FAIL if` text
     word for word. Plan 33 deletes the `.md` files.
   - Rejected: deleting them now, because `testing` would have no grading on Claude Code until plan 33.
9. **Only `testing` is migrated: 15 cases.**
   - 12 trigger cases: 9 go to their fired skill's files, and the 3 `none-*` cases go to `_plugin.json`.
   - 3 behavior cases go to their skill's files.
   - The result is files for `debug-failing-test`, `review-tests`, `write-tests` and `_plugin`, in both
     `graders/` and `expected/`.
   - All cases are `risk: "standard"`. Choosing top-risk cases is the user's call, not the coder's.
   - No human graders are added.
10. **CI and docs.**
    - `validate.yml` runs `python3 tools/check_eval_definitions.py`.
    - `tools/test_check_eval_definitions.py` follows the test layout `main` has at the start. If plan 30 has
      merged, it goes in `tests/`.
    - **`doc/running-evals.md`** gets a section, "Graders and expected results", with both file shapes, the
      verdict schemas, ownership and the human rule. It also notes that `testing` keeps its `.md` graders
      until plan 33.
    - **`CONTRIBUTING.md`:** when changing a migrated plugin's case, edit its JSON. The `.md` must match until
      plan 33.
    - **`CHANGELOG.md`:** one line under `[Unreleased]` → `Added`.
    - No plugin version changes.

## Scope

In:

- `tools/eval_schemas/`: `graders`, `expected`, `code-verdict`, `llm-verdict` and `human-verdict` schemas.
- `tools/check_eval_definitions.py` (with `needs_human`) and its test.
- The eight files under `plugins/testing/evals/graders/` and `plugins/testing/evals/expected/`.
- The `validate.yml` step, and the docs in Decision 10.

Out:

- Running graders: a code grader runner, an LLM judge, model or network calls, a human queue, and Skill
  Manager or extension UI. These are plan 33 and issue #104.
- Deleting or changing any `graders/*.md`, `prompt.md`, `case.yaml` or `scaffold.sh`.
- Changing how `tools/copilot_eval.py` grades today.
- The other eight plugins, the run-result format (`aggregate-result.json`), the eval board and `catalog.json`.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| 200 native graders across 87 cases: `tool_used` 140, `llm` 25, `regex` 19, `file_exists` 16; fields as in Decision 3 | Keep; the schema covers every field used |
| `plugins/testing/evals/{trigger,behavior}/*`: 15 cases; their `graders/*.md` | Keep until plan 33; they gain JSON twins that the validator checks |
| `catalog.json` case-to-skill map (trigger cases list all three `testing` skills; behavior cases list one) | Keep; the owner rule in Decision 2 matches it |
| `claude plugin eval` accepts only `regex`, `tool_order`, `tool_used`, `file_exists`, `llm` and `baseline` graders, as per-case `graders/*.md` (verified 2026-12-03) | The reason a human grader cannot live in `.md`, and why plan 33 replaces Claude's grading |
| Issue #104 (backlog: selection, LLM judge, human queue) | Keep; plan 33 takes its grading part |

## Tech stack and constraints

Default: stdlib-only Python 3.9+.

## Acceptance criteria

- [ ] `python3 tools/check_eval_definitions.py` exits 0. It reports `testing` as migrated, with 15 cases,
  each owned once: 4 graders files and 4 expected files. It reports the other eight plugins as not migrated.
- [ ] Every one of `testing`'s 47 native graders has exactly one JSON twin with equal fields, and each `llm`
  rubric equals its `PASS if` and `FAIL if` text. Checked by the validator's transition check (Decision 8).
- [ ] Failure cases each exit 1 and name the file, case and grader. Checked by the test program in a
  temporary tree:
  - a missing required key;
  - an unknown key;
  - a code grader with an unknown `type`, or with a field of another type;
  - a duplicate `id`;
  - a regex that does not compile;
  - a case owned twice, and a case owned nowhere;
  - a graders file and an expected file that list different cases;
  - a `related_skill_ids` entry that does not exist, and one that names the owner;
  - a `skill_id` that does not match the file's place;
  - a JSON grader whose field differs from its `.md` twin;
  - a rubric differing by one character;
  - a schema keyword outside the supported subset.
- [ ] Each verdict schema accepts a valid example. It rejects one with a missing or empty `explanation`, a
  verdict outside its enum (including `unknown` for code), a human verdict with no `reviewer`, and an extra
  key. Checked by the same test.
- [ ] `needs_human` returns:
  - nothing for a standard case with only sure verdicts;
  - the unknown `llm` grader plus the `human` graders when one LLM verdict is `unknown`;
  - every `llm` and `human` grader for a `top` case.

  Checked by the same test.
- [ ] No native eval file changes:
  `git diff --stat origin/main -- 'plugins/*/evals/trigger' 'plugins/*/evals/behavior'` prints nothing.
- [ ] The repository's required checks pass:
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/build_eval_scaffolds.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - `python3 tools/build_catalog.py --check`
  - every Python test program, under `tools/` or `tests/`, whichever `main` uses at the start
  - `node --test extensions/vscode/test/`

## Risks

| Risk | How it is handled |
| --- | --- |
| The JSON and the `.md` graders drift during the transition | The validator compares them field by field and word by word; CI fails |
| The schema misses a native field, and plan 33 grades differently from Claude | The schema covers the full field inventory in the Baseline; the twin check fails on any field the JSON lacks |
| The user's decision to replace Claude's grading turns out costly (an LLM judge needs an API key and spends money) | That cost belongs to plan 33. This plan adds no runtime and no network call, and the `.md` files keep working meanwhile |
| A `_plugin` case is mistaken for a skill's | The `_plugin` id is reserved; a skill folder named `_plugin` is rejected |
| Plans 29, 30 and 31 also touch CI and docs | Rebase on the latest `main`; the conflicts are small |

## Open questions

None. Which cases are top risk is left to the user as a later edit to the expected files.
