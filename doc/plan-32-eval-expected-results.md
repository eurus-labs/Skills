# Plan 32 — eval cases, graders and expected results as JSON, one folder per skill

Status: implemented
Date: 2026-12-03
Branch: `feat/evals-expected-results`
Baseline: `origin/main` at `9f30ac74985cd65737f1dd270d6bb25eb93039ae` (plans 28 to 31 and the Python 3.13 floor
merged)
Target: new `plugins/<plugin>/evals/<skill>/{cases,graders,expected}.json`, only for the `testing` plugin in
this plan; JSON schemas under `tools/eval_schemas/`; a validator `tools/check_eval_definitions.py` with its test;
CI; and the eval docs

## Goal

Today an eval case is spread over a folder per case:
- `prompt.md` holds the question and its settings;
- `case.yaml` and `scaffold.sh` set up the situation;
- many small `graders/*.md` files hold the grading, in a format only `claude plugin eval` reads.

No file says what the correct result is, how risky the case is, or which skills it touches, and no grader
verdict has a schema.

After this plan, each skill of a migrated plugin has a folder `evals/<skill>/` with three JSON files:
- **`cases.json`** is the test itself. For each case it holds the question the agent is asked, its
  run settings, and the situation it starts in: nothing, a fixture folder, or a git repository built from
  fixtures.
- **`graders.json`** says how each case is graded, with **code**, **LLM** and **human** graders. Each
  kind has its own schema.
- **`expected.json`** is the answer key: what a correct run does, the case's risk, and which other
  skills the case touches.

Cases that no single skill owns sit in `evals/_plugin/`. A validator checks every file against
its schema and against the real cases. The `testing` plugin is migrated first, to prove the design.

The user decided, on 2026-12-03:
- the question and situation, the grading, and the answer are three files per skill;
- the grading and the answer are kept apart;
- graders are JSON;
- cases that no skill owns go in a plugin-wide file;
- LLM and human verdicts are `correct`, `incorrect` or `unknown`, with an explanation;
- a person grades when the LLM returns `unknown` or the case is top risk;
- **the repository will grade evals itself from the JSON, for both hosts, instead of relying on
  `claude plugin eval`'s own graders**;
- this plan covers the schemas, a validator and one plugin.

## Decisions

1. **Where the files live: one folder per skill.**
   - Each skill has `plugins/<plugin>/evals/<skill>/cases.json`, `graders.json` and `expected.json`.
     `<skill>` is a folder under `plugins/<plugin>/skills/`.
   - Cases that no single skill owns go in `plugins/<plugin>/evals/_plugin/` with the same three files.
     That folder exists only when the plugin has such cases.
   - The case's name is the key inside the files.
   - Folder names under `evals/` that tools already use are reserved. A skill named `trigger`, `behavior`,
     `results`, `archive` or `_plugin` is rejected.
   - The native case folders `evals/<kind>/<case>/` stay for now (Decision 9). Every tool finds cases by
     `evals/*/*/prompt.md`, and the new folders hold no `prompt.md`, so they are never taken for cases.
   - Rejected, per the user:
     - one folder per part (`evals/cases/<skill>.json` and so on), because one folder per skill shows a skill's
       whole eval in one place;
     - one file per case;
     - one file holding everything, because the grading and the answer stay apart.
2. **Each case has exactly one owner,** the skill whose files list it, or `_plugin`.
   - All three files of the owner list the case, and no other file does.
   - A case that also checks other skills names them in `related_skill_ids` in the expected file. For
     example, "fires `debug-failing-test`" also checks that `review-tests` and `write-tests` stay quiet.
   - **Owner of a migrated case:**
     - a trigger case belongs to the skill its `fires` grader names;
     - a behavior case belongs to the skill it uses;
     - the `none-*` cases, where no skill must fire, belong to `_plugin`, which lists every skill it checks.
   - Rejected: copying a case into every skill's file, because the copies would drift.
3. **The cases file** (`tools/eval_schemas/cases.schema.json`):

   ```json
   {
     "schema_version": 1,
     "skill_id": "testing/write-tests",
     "cases": {
       "write-tests-reports-contract-bugs": {
         "kind": "behavior",
         "description": "fixtures/01 — the docstrings are the specification and the code breaks it in four places",
         "tags": ["behavior"],
         "max_turns": 40,
         "timeout_seconds": 900,
         "allowed_tools": ["Read", "Glob", "Grep", "Skill", "Write", "Edit", "Bash"],
         "prompt": "Write tests for inventory.py.",
         "situation": { "type": "fixture", "path": "fixtures/01-buggy-code-no-tests", "exclude": ["README.md"] }
       }
     }
   }
   ```

   - **`kind`** is `trigger` or `behavior`, the folder the case sits in today.
   - **`description`, `tags`, `max_turns`, `timeout_seconds` (optional) and `allowed_tools`** carry every
     front-matter field the 87 `prompt.md` files use today. `runs` (optional) is the one other case field
     Claude's format has; no case sets it today.
   - **`prompt`** is the exact question text, the body of `prompt.md` with its final newline removed.
   - **`situation`** is one of three types:
     - `{type: "none"}`: an empty workspace, as for trigger cases;
     - `{type: "fixture", path, exclude}`: a fixture folder copied in, minus `exclude`, as in
       `SCAFFOLDS`;
     - `{type: "git", base, change, branch, messages}`: a repository built from two snapshots, as in
       `GIT_SCAFFOLDS`.

     Paths are relative to the repository root and must exist.
4. **The graders file** (`tools/eval_schemas/graders.schema.json`):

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
           { "id": "verdict", "rubric": { "correct": "<the PASS text>", "incorrect": "<the FAIL text>" } }
         ],
         "human": []
       }
     }
   }
   ```

   - **`code`** graders have one schema per `type`. Together they carry every field the 200 native graders
     use:
     - `tool_used`: `tool`, `input_match`, `min`, `max` and `arm` (`both` or `with-only`);
     - `regex`: `target {source: "file", path}`, `pattern`, and `match` (`not_contains` or `count:<n>`);
     - `file_exists`: `path`, `exists` and `arm`.
   - **`llm`** graders are `{id, rubric: {correct, incorrect}, focus?}`. `focus` is `{source: "file", path}`.
   - **`human`** graders are `{id, question, rubric: {correct, incorrect}}`. There may be none.
   - **`id`** values are kebab-case and unique within a case. A migrated grader keeps its file name, without
     `.md`, as its `id`.
   - Every grader may carry `weight` (a positive number), as Claude's format allows. No grader sets it today.
   - Unknown keys are errors.
   - `tool_order` and `baseline` are left out, because no case uses them.
5. **The expected file** (`tools/eval_schemas/expected.schema.json`). It holds only what Claude's format has no
   place for, and the human rule or multi-skill grouping needs. For each case that is three things:
   - **`risk`** is `standard` or `top`.
   - **`related_skill_ids`** lists existing `<plugin>/<skill>` values, and never the owner.
   - **`expected`** is one to three plain sentences describing what a correct run does, written from the
     case's prompt and graders. For example: "Concludes the test is wrong and the code is right, because
     shipping is never taxed or discounted, and corrects the expected total to 95.99 without changing
     pricing.py."
   - There is no separate metadata file and no `category` or `schedule` field. Like Claude's format, grouping
     uses `tags` in the cases file, for example `"missing-risk"` or `"manual"`, which `--tag` can filter.
     The user asked how Claude handles metadata, and this follows it.
6. **One verdict schema per grader kind:**
   - `code-verdict.schema.json` is `{verdict: "correct" | "incorrect", evidence: string}`. Code is never unsure.
   - `llm-verdict.schema.json` is `{explanation: non-empty string, verdict: "correct" | "incorrect" |
     "unknown"}`. Both fields are required, and `additionalProperties` is false. `unknown` means the evidence
     cannot settle the rubric. A malformed reply is a grading error, not a verdict.
   - `human-verdict.schema.json` has the same shape as the LLM verdict, plus a required `reviewer`.

   A grader that fails to run, through a crash or a timeout, is recorded as an error beside the verdict. It is
   never counted as `incorrect`.
7. **The human rule is a tested function.**
   - `needs_human(expected_case, graders_case, llm_verdicts)` in `tools/check_eval_definitions.py` returns the
     graders a person must judge:
     - for a `top` case: every `llm` and `human` grader;
     - otherwise: each `llm` grader whose verdict is `unknown`, plus every `human` grader when any LLM verdict
       is `unknown`.
   - Plan 33 calls it.
8. **The validator reads the schemas themselves.**
   - `tools/check_eval_definitions.py` is stdlib-only. It implements the JSON Schema subset the files use:
     `type`, `required`, `properties`, `additionalProperties: false`, `enum`, `const`, `items`, `minLength`,
     `pattern`, `oneOf`, and `$ref` within one file. Any other keyword is an error.
   - Beyond the schemas, it checks:
     - `skill_id` matches the file's place;
     - each case of a migrated plugin is owned exactly once, and its three files list the same cases;
     - `related_skill_ids` point at real skills;
     - situation paths exist;
     - every `pattern` and `input_match` compiles as a Python regex.
   - It exits 1 and names the file, the case and the field.
   - A plugin is migrated once any `evals/<skill>/cases.json` or `evals/_plugin/cases.json` exists.
   - Rejected: a `jsonschema` dependency, because tools are stdlib-only.
9. **The native files stay until plan 33 replaces them, and are checked equal meanwhile.**
   - Runners still read the native layout: `claude plugin eval` and `tools/copilot_eval.py` read
     `prompt.md`, and Claude reads `case.yaml`, `scaffold.sh` and `graders/*.md`.
   - Plan 33 is the user's decision to grade from the JSON. It will:
     - build each case's run folder from `cases.json` at run time;
     - run the code graders and an LLM judge itself;
     - add the human step;
     - then delete the native files.
   - Until then, the validator proves the JSON and the native files say the same thing:
     - **prompt:** front-matter fields equal, and the body equals `prompt` after one final newline;
     - **situation:** equals the case's `SCAFFOLDS` or `GIT_SCAFFOLDS` entry in `tools/build_eval_scaffolds.py`,
       which the validator imports, or `none` when it has none;
     - **graders:** each `graders/*.md` and its JSON twin correspond one to one by `id`, with equal fields, and
       each `llm` rubric equals its grader's `PASS if` and `FAIL if` text word for word.
   - Rejected: deleting the native files now, because `testing` would have no runnable evals until plan 33.
10. **Only `testing` is migrated: 15 cases into 12 files.**
    - The 12 trigger cases: 9 go to the skill they fire, and the 3 `none-*` cases go to `_plugin`.
    - The 3 behavior cases go to the skill they use.
    - That gives the folders `evals/debug-failing-test/`, `evals/review-tests/`, `evals/write-tests/` and
      `evals/_plugin/`, each with three files.
    - All cases are `risk: "standard"`. Which cases are top risk is the user's call.
    - No human graders are added.
11. **CI and docs.**
    - `validate.yml` runs `python3 tools/check_eval_definitions.py`.
    - Its test is `tests/test_check_eval_definitions.py`, beside the other Python tests, importing the tool from
      `tools/` as they do.
    - **`doc/running-evals.md`** gets a section, "Cases, graders and expected results". It covers the three
      file shapes, the verdict schemas, ownership and the human rule, and notes that `testing` keeps its
      native files until plan 33.
    - **`CONTRIBUTING.md`:** when changing a migrated plugin's case, edit its JSON, and keep the native file
      equal until plan 33.
    - **`CHANGELOG.md`:** one line under `[Unreleased]` → `Added`.
    - No plugin version changes.

## Scope

In:

- `tools/eval_schemas/`: the `cases`, `graders`, `expected`, `code-verdict`, `llm-verdict` and
  `human-verdict` schemas.
- `tools/check_eval_definitions.py` (with `needs_human`) and its test.
- The 12 files in `plugins/testing/evals/{debug-failing-test,review-tests,write-tests,_plugin}/`.
- The `validate.yml` step, and the docs in Decision 11.

Out:

- Running anything from the JSON, which is plan 33:
  - building run folders at run time;
  - a code grader runner;
  - an LLM judge, model or network calls;
  - a human queue;
  - Skill Manager or extension UI.
- Deleting or changing any native file: `prompt.md`, `case.yaml`, `scaffold.sh`, `graders/*.md` and
  `tools/build_eval_scaffolds.py`.
- Changing how `tools/copilot_eval.py` grades today.
- The other eight plugins, the run-result format (`aggregate-result.json`), the eval board and `catalog.json`.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| 87 `prompt.md` files; front matter: `description`, `tags`, `max_turns` and `allowed_tools` on all 87, `timeout_seconds` on 20 | Keep until plan 33; the cases JSON carries every field |
| 20 `case.yaml` (`schema_version: "1.1"`, `context.scaffold_script: scaffold.sh`) and generated `scaffold.sh` from `SCAFFOLDS` / `GIT_SCAFFOLDS` in `tools/build_eval_scaffolds.py` | Keep; `situation` mirrors the map entry |
| 200 native graders: `tool_used` 140, `llm` 25, `regex` 19, `file_exists` 16; `testing` has 47 | Keep until plan 33; JSON twins checked equal |
| `catalog.json` case-to-skill map | Keep; the owner rule in Decision 2 matches it |
| `claude plugin eval` reads only per-case `prompt.md` / `case.yaml` + `graders/*.md`, with fixed grader types (verified 2026-12-03) | Why the native files stay until plan 33 |
| Issue #104 (backlog: selection, LLM judge, human queue) | Plan 33 takes its grading part |

## Tech stack and constraints

Default: stdlib-only Python 3.13+.

## Acceptance criteria

- [ ] `python3 tools/check_eval_definitions.py` exits 0. It reports `testing` as migrated, with 15 cases each
  owned once across 12 files, and the other eight plugins as not migrated.
- [ ] Every `testing` case's JSON equals its native files, as Decision 9 defines: the prompt fields and text,
  the situation, and all 47 graders including the `llm` rubrics. Checked by the validator.
- [ ] Failure cases each exit 1 and name the file, case and field. Checked by the test program in a temporary
  tree:
  - a missing required key;
  - an unknown key;
  - a code grader with an unknown `type`, or with another type's field;
  - a duplicate grader `id`;
  - a regex that does not compile;
  - a case owned twice, and a case owned nowhere;
  - a case listed in `cases.json` but not in `graders.json` or `expected.json`;
  - a skill folder with a reserved name;
  - a `related_skill_ids` entry that does not exist, and one that names the owner;
  - a `skill_id` that does not match its file;
  - a fixture `situation` path that does not exist;
  - a prompt that differs from `prompt.md` by one character;
  - a `situation` that differs from its scaffold map entry;
  - a JSON grader whose field differs from its `.md` twin;
  - a rubric that differs by one character;
  - a schema keyword outside the supported subset.
- [ ] Each verdict schema accepts a valid example. It rejects a missing or empty `explanation`, a verdict
  outside its enum (including `unknown` for code), a human verdict with no `reviewer`, and an extra key.
  Checked by the same test.
- [ ] `needs_human` returns:
  - nothing for a standard case with only sure verdicts;
  - the unknown `llm` grader plus the `human` graders when one LLM verdict is `unknown`;
  - every `llm` and `human` grader for a `top` case.

  Checked by the same test.
- [ ] No native eval file changes:
  `git diff --stat origin/main -- 'plugins/*/evals/trigger' 'plugins/*/evals/behavior' tools/build_eval_scaffolds.py`
  prints nothing.
- [ ] The repository's required checks pass:
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/build_eval_scaffolds.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - `python3 tools/build_catalog.py --check`
  - `for t in tests/test_*.py; do python3 "$t" || break; done`
  - `node --test extensions/vscode/test/ site/test/`

## Risks

| Risk | How it is handled |
| --- | --- |
| The JSON and the native files drift during the transition | The validator compares prompts, situations and graders exactly; CI fails |
| The schemas miss a native field, so plan 33 runs or grades differently | The schemas cover the full field inventory in the Baseline, and the equality check fails on any field the JSON lacks |
| Replacing Claude's grading costs money and needs an API key for the LLM judge | That belongs to plan 33. This plan adds no runtime and no network call |
| A `_plugin` file is mistaken for a skill's | The `_plugin` name is reserved; a skill folder named `_plugin` is rejected |
| Another branch merges first and touches CI, docs or `CHANGELOG.md` | Rebase on the latest `main` before pushing; the conflicts are small |

## Open questions

None. Which cases are top risk is left to the user as a later edit to the expected files.
