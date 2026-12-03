# Plan 32 — an expected-result file per eval case, with code, LLM and human graders and a schema for each

Status: draft
Date: 2026-12-03
Branch: `feat/evals-expected-results`
Baseline: `origin/main` at `5b187049b3c0249b76b99513a106bb22fc460a8a`
Target: new `plugins/<plugin>/evals/expected/` files (only the `testing` plugin in this plan), new JSON
schemas under `tools/eval_schemas/`, a new validator `tools/check_eval_expected.py` with its test, CI, and
the eval docs

## Goal

An eval case today says how to grade, in `graders/*.md`, but not in one place what the correct result is or
who must judge it. The repository also has no schema for what a grader returns.

After this plan, each migrated case has an **expected-result file**. It is kept apart from the case's graders,
so `graders/*.md` stays exactly what `claude plugin eval` reads. The file names the expected outcome and
splits it into three kinds of grader: **code**, **LLM** and **human**. Each kind has its own JSON schema for
its verdict. A validator checks every expected file against its schema and against the case's real graders.
The `testing` plugin is migrated first, to prove the design before the other eight.

Running an LLM judge, routing to a human, and the Skill Manager review queue are out of scope. They stay in
issue #104, which will consume these files.

The user decided, on 2026-12-03:
- the expected result is a separate file, so it does not pollute the grader files;
- `graders/*.md` stays as it is;
- LLM and human verdicts are `correct`, `incorrect` or `unknown`, with an explanation;
- a human grades when the LLM returns `unknown` or the case is top risk;
- the scope is the schemas, a validator and one plugin.

## Decisions

1. **Expected files live in their own folder.**
   - The path is `plugins/<plugin>/evals/expected/<kind>/<case>.json`. `<kind>` is the case's folder under
     `evals/` (`trigger` or `behavior`), and `<case>` is its folder name.
   - Every runner and tool finds cases by `evals/*/*/prompt.md`, or by `case.yaml` for `claude plugin eval`.
     A folder of `.json` files is never taken for a case.
   - Rejected: `expected.json` inside the case folder, which mixes it with the files `claude plugin eval`
     reads.
   - Rejected: a repository-level `evals/` tree, because `claude plugin eval` only reads inside the plugin.
2. **`graders/*.md` does not change.** It stays the native, runnable grading for Claude Code. The expected
   file points at each grader by its file name. It never copies a grader's check or replaces one.
3. **The expected-file shape** (`tools/eval_schemas/expected.schema.json`):

   ```json
   {
     "schema_version": 1,
     "case": "debug-failing-test-blames-the-test",
     "kind": "behavior",
     "risk": "standard",
     "code": [
       { "id": "used-skill", "grader": "used-skill.md", "expect": "The debug-failing-test skill is used." }
     ],
     "llm": [
       { "id": "outcome", "grader": "outcome.md",
         "rubric": { "correct": "<the grader's PASS text>", "incorrect": "<the grader's FAIL text>" } }
     ],
     "human": []
   }
   ```

   - **`case` and `kind`** must name an existing case folder with a `prompt.md`.
   - **`risk`** is `standard` or `top`.
   - **`code`** lists every grader whose `type` is not `llm`: `regex`, `tool_used`, `tool_order`,
     `file_exists` or `baseline`. Each has a one-sentence `expect` that a reader can follow without reading
     the regex.
   - **`llm`** lists every grader whose `type` is `llm`. Its `rubric` is the grader's `PASS if` text as
     `correct`, and its `FAIL if` text as `incorrect`, copied word for word.
   - **`human`** lists extra criteria that only a person can judge. Each entry is `{id, question,
     rubric: {correct, incorrect}}`. It may be empty.
   - **`id`** values are unique within the file and are kebab-case.
   - Unknown keys are errors.
4. **Each grader kind has its own verdict schema,** under `tools/eval_schemas/`:
   - **`code-verdict.schema.json`** is `{verdict: "correct" | "incorrect", evidence: string}`. Code is never
     unsure, so it has no `unknown`.
   - **`llm-verdict.schema.json`** is `{explanation: non-empty string, verdict: "correct" | "incorrect" |
     "unknown"}`. Both fields are required, and `additionalProperties` is false. `unknown` means the evidence
     cannot settle the rubric. A malformed reply is a grading error, not a verdict.
   - **`human-verdict.schema.json`** has the same shape as the LLM verdict, plus a required `reviewer` string.

   A failure to run a grader at all, such as a crash or a timeout, is recorded as an error beside the
   verdict. It never becomes `incorrect`.
5. **The human rule is code, not prose.**
   - `tools/check_eval_expected.py` exposes `needs_human(expected, llm_verdicts)`, a pure function. It
     returns the entries a person must judge:
     - when `risk` is `top`: every `llm` entry and every `human` entry;
     - otherwise: each `llm` entry whose verdict is `unknown`, plus every `human` entry when any LLM verdict
       is `unknown`.
   - Issue #104 will call it, and this plan only tests it. A `human` entry is therefore never graded on its own
     for a standard-risk case where the LLM was sure.
6. **The validator reads the schemas themselves.**
   - It is stdlib-only, so it implements the small JSON Schema subset the four files use: `type`,
     `required`, `properties`, `additionalProperties: false`, `enum`, `items`, `minLength`, `const` and
     `pattern`. A keyword outside that subset makes it fail loudly. There is one source of truth, and no
     hand-copied rules.
   - Beyond the schema, `python3 tools/check_eval_expected.py` checks:
     - each expected file names a real case;
     - every grader of that case is listed exactly once, in `code` or `llm`, by its type;
     - no listed grader is missing from `graders/`;
     - each `llm` rubric equals its grader's `PASS if` and `FAIL if` text;
     - **coverage:** once any case of a plugin has an expected file, every case of that plugin must have
       one.
   - Errors name the file and the entry, and the exit code is 1.
   - Rejected: adding a `jsonschema` dependency, because tools are stdlib-only.
7. **Only `testing` is migrated: 15 cases (12 trigger, 3 behavior).**
   - All are `risk: "standard"`, and none get a `human` entry. Marking a case `top` is a judgement for the
     user, not the coder.
   - Rejected: guessing top-risk cases.
   - The other eight plugins have no expected files yet. The coverage rule allows that.
8. **CI and docs.**
   - `validate.yml` runs `python3 tools/check_eval_expected.py`.
   - A new `tools/test_check_eval_expected.py` follows the test layout on `main` at the start. If plan 30
     has merged, it goes in `tests/`.
   - **`doc/running-evals.md`:** a new section, "Expected results", with the file shape, the three verdict
     schemas and the human rule.
   - **`CONTRIBUTING.md`:** the eval-authoring steps say to add or update the expected file with each case or
     grader change.
   - **`CHANGELOG.md`:** one line under `[Unreleased]` → `Added`.
   - No plugin version changes. Installed plugins are unaffected beyond carrying these files, as they already
     carry `evals/`.

## Scope

In:

- `tools/eval_schemas/{expected,code-verdict,llm-verdict,human-verdict}.schema.json`.
- `tools/check_eval_expected.py`, including `needs_human`, and its test.
- The 15 files under `plugins/testing/evals/expected/`.
- The `validate.yml` step, and the docs in Decision 8.

Out:

- Any change to `graders/*.md`, `prompt.md`, `case.yaml` or `scaffold.sh`.
- Running an LLM judge, any model or network call, a human review queue, and Skill Manager or extension UI.
  These belong to issue #104.
- Changing how `tools/copilot_eval.py` asks a person today.
- The other eight plugins, which a later plan migrates once this design is accepted.
- The run-result format (`aggregate-result.json`), the eval board and `catalog.json`.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `plugins/testing/evals/trigger/*` (12 cases, 3 `tool_used` graders each) and `behavior/*` (3 cases: `regex`, `tool_used` and one `llm` grader each) | Keep; each gets an expected file |
| Native grader types accepted by `claude plugin eval`: `regex`, `tool_order`, `tool_used`, `file_exists`, `llm`, `baseline` (a `human` type is rejected, verified 2026-12-03) | Keep; this is why human criteria live in the expected file |
| `llm` grader bodies written as `PASS if …` / `FAIL if …` paragraphs | Keep; they are the source the rubric must equal |
| Case discovery by `evals/*/*/prompt.md` in `copilot_eval.py` and `build_eval_board.py` | Keep; `evals/expected/` has no `prompt.md` |
| Issue #104 (backlog: selection, LLM judge, human queue) | Keep; it consumes this plan's files and `needs_human` |

## Tech stack and constraints

Default: stdlib-only Python 3.9+. The JSON Schema files are documentation as well as the validator's input.

## Acceptance criteria

- [ ] `python3 tools/check_eval_expected.py` exits 0 on the branch, and reports 15 expected files for
  `testing` and 0 for the other plugins.
- [ ] Each of the 15 `testing` cases has exactly one expected file. Each native grader is listed exactly once,
  under `code` or `llm` according to its type. Checked by the validator, and by a count pasted in the PR.
- [ ] Failure cases, each exiting 1 and naming the file and the entry. Checked by
  `python3 tools/test_check_eval_expected.py`, in a temporary tree:
  - a missing required key;
  - an unknown key;
  - a bad `risk` value;
  - a duplicate `id`;
  - a grader listed twice;
  - a grader not listed;
  - a listed grader that does not exist;
  - an `llm` grader put under `code`;
  - a rubric differing by one character from its grader's text;
  - an expected file for a case that does not exist;
  - a plugin with some but not all cases covered;
  - a schema keyword outside the supported subset.
- [ ] Each verdict schema accepts a valid example and rejects one with a missing `explanation`, an empty
  `explanation`, a verdict outside its enum (including `unknown` for code), or an extra key. Checked by the
  same test.
- [ ] `needs_human` returns:
  - nothing for a standard case with only sure verdicts;
  - the unknown `llm` entry plus the `human` entries when one verdict is `unknown`;
  - every `llm` and `human` entry for a `top` case.

  Checked by the same test.
- [ ] No native eval file changes: `git diff --stat origin/main -- 'plugins/*/evals/trigger' 'plugins/*/evals/behavior'`
  prints nothing.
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
| A rubric drifts from its grader's text after a later edit | The validator compares them word for word, and CI fails |
| `claude plugin eval` starts treating `evals/expected/` as cases | It finds cases by `prompt.md` or `case.yaml`, and none is there. The coder confirms this with a scratch copy of a plugin and a `--case` filter that matches nothing, which costs nothing. A real paid run is not part of this plan |
| The schema subset grows past what the validator understands | An unsupported keyword is an error, not silently ignored |
| The design does not fit a plugin with different graders | Only `testing` is migrated; the next plan widens it after review |
| Plans 29, 30 and 31 also touch CI and docs | Rebase on the latest `main`; the conflicts are small |

## Open questions

None. Which cases are top risk is left to the user as a later edit to the expected files.
