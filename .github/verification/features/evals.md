# Evals

The eval definitions of every plugin (`plugins/<plugin>/evals/<skill>/{cases,graders,expected}.json`), their schemas and checker, the runner, the archive of kept runs, and the eval board.

## Sub-features
- definitions: `python3 tools/check_eval_definitions.py` validates every plugin's cases, graders and expected files against `tools/eval_schemas/`, checks that each case is owned once, and refuses a native case folder.
- runner: `python3 tools/run_eval.py plugins/<plugin> --host claude|copilot` builds each workspace from a case's JSON, runs the agent, and grades by script and by an LLM judge. Documented here, never run by the verify CLI.
- archive: `python3 tools/archive_eval_results.py <results>` copies `aggregate-result.json` and `report.html` to `plugins/<plugin>/evals/archive/<timestamp>/` with local paths replaced by `<local>`; `--check` verifies the archive.
- board: `python3 tools/build_eval_board.py` writes `eval-board.html` (git-ignored), one card per skill with its cases and their latest trusted scores.
- fixtures: `fixtures/` holds the deliberately broken projects the cases run against; `fixtures/EXPECTED.md` is the answer key.

## How to get to it (user POV)
- A contributor edits a case JSON, runs `check_eval_definitions.py`, then runs the case on a host and archives the result. The same data appears in the Skill Manager and on the public page.

## Driving it
- `$V run evals` runs the eval checks (`eval-defs-py312`, `eval-defs-py313`, `archive-check`), builds the eval board into the run folder, and runs the eval unit tests.
- `$V check eval-defs-py312 eval-defs-py313 archive-check` → expect `<plugin>: migrated, N cases each owned once across M files, K graders` for each of the 9 plugins, and `checked N archived file(s): clean`.
- `$V capture board -- sh -c 'python3 tools/build_eval_board.py --out "$VERIFY_RUN/board.html"'` → expect `wrote ...: N cases, ...`, N being the number of defined cases, and exit 0.
- Real run, which the CLI and a verifying agent never start. Only with the user's agreement for that run and a ceiling they named:

  ```sh
  python3 tools/run_eval.py plugins/<plugin> --host claude \
    --case <case> --model haiku --arms with --runs 1 --max-cost-usd <ceiling>
  ```

  `--max-cost-usd` is always given explicitly; the tool's default of 2.0 is never relied on.

## Expected behavior
- With the 9 plugins migrated, `check_eval_definitions.py` prints one `migrated` line per plugin and exits 0; the case and grader counts equal those in the files. [confirmed: test tests/test_check_eval_definitions.py::RealRepository.test_every_plugin_is_migrated_and_the_counts_match_the_files]
- A native case folder (`prompt.md`, `case.yaml`) in any plugin is refused and named, with exit 1. [confirmed: spec CONTRIBUTING.md#eval-definitions-as-json]
- A rubric item that starts with `PASS if`, `FAIL if` or `- ` is refused. [confirmed: test tests/test_check_eval_definitions.py::RubricShape.test_an_item_that_starts_with_a_label_or_a_bullet_is_refused]
- An empty `pass_all` is refused. [confirmed: test tests/test_check_eval_definitions.py::RubricShape.test_an_empty_pass_all_is_refused]
- A regex grader using a construct JavaScript lacks, such as `(?i)` or `\Z`, is refused with the file, case, field and construct. [confirmed: test tests/test_check_eval_definitions.py::JavaScriptRegExp.test_each_construct_is_rejected_with_file_case_field_and_construct]
- A duplicate grader id is refused. [confirmed: test tests/test_check_eval_definitions.py::SchemaFailures.test_duplicate_grader_id]
- `archive_eval_results.py` refuses a run still waiting for a person, a secret pattern (named, never printed), a file over 5 MB and an unknown plugin; one refusal writes nothing for the other runs. [confirmed: test tests/test_archive_eval_results.py::Refusals.test_one_refusal_writes_nothing_for_the_other_runs]
- The archive writes only the two files, and only under `archive/`. [confirmed: test tests/test_archive_eval_results.py::Scrubbing.test_only_the_two_files_are_written_and_only_under_archive]
- Archiving a run adds it to `catalog.json`, and a refused archive leaves the catalog alone. [confirmed: test tests/test_archive_eval_results.py::CatalogRebuild.test_a_refused_archive_does_not_touch_the_catalog]
- `archive_eval_results.py --check` on this repository prints `checked 96 archived file(s): clean`, exits 0 and writes nothing. [confirmed: test tests/test_archive_eval_results.py::Repository.test_the_archive_in_this_repository_is_clean]
- `run_eval.py` refuses a plugin with no eval JSON, a definition error, a ceiling of `0`, `-1` or `51`, and a glob that matches no case, all before any model call. [confirmed: test tests/test_run_eval.py::LimitsAndIsolation.test_a_cost_ceiling_outside_the_limits_and_no_matching_case_are_refused]
- The cost ceiling stops new calls and marks the result partial; judge calls count against the same ceiling. [confirmed: test tests/test_run_eval.py::LimitsAndIsolation.test_the_cost_ceiling_stops_new_calls_and_marks_the_result_partial]
- A run on the real checkout must not leave results there; the tests that start the runner use a temporary checkout. [confirmed: spec tests/results_guard.py (module docstring)]
- An archived run is read by the board and the Skill Manager together with the local `results/`, and a run in both counts once. [confirmed: test tests/test_eval_board.py::Results.test_result_files_lists_results_and_archive_and_counts_a_run_in_both_once]
- `build_eval_board.py` counts a result in `N case(s) with a trusted score` only when its key is a defined `<plugin>/<case>`, and prints `N result(s) for cases that no longer exist were ignored` when any were left out. [confirmed: test tests/test_eval_board.py::Summary.test_a_result_for_a_case_that_does_not_exist_is_ignored_and_counted]
- `run_eval.py --help` describes `--max-cost-usd` as "greater than 0 and at most 50", the wording of the refusal. [confirmed: test tests/test_run_eval.py::LimitsAndIsolation.test_the_help_of_the_cost_ceiling_says_what_the_refusal_says]
- The board is static and has no review tab; the served page has one. [confirmed: test tests/test_eval_board.py::ReviewTab.test_the_static_page_has_no_review_tab_to_open_and_the_served_page_does]

## Suspected bugs
- None found.

## Open questions
None.

## Gotchas
- Results land in `plugins/<plugin>/evals/results/`, which is git-ignored. Only `tools/archive_eval_results.py` writes `plugins/<plugin>/evals/archive/`; never write there by hand.
- The LLM judge sees tool calls truncated. A judge saying "the command was not run" is checked against the transcript JSONL before it is believed.
- Grade before opening `fixtures/EXPECTED.md`; never open it in a demo session, and never repair or restate a planted defect in a fixture.
- `type: regex` graders run as JavaScript `RegExp`, not Python.
- The runner confines the agent to its workspace and, on Bash cases, runs the host's OS sandbox with no network; a case that needs the network is redesigned, not given an open sandbox.
- Decision, 2026-12-10: a cost ceiling of 0 stays refused, because a run with a ceiling of 0 stops before its first call; the help text was wrong and now says "greater than 0 and at most 50". [confirmed: user, 2026-12-10]
- Decision, 2026-12-10: the board's summary counted result keys of renamed or removed cases (8 of them), which is why it printed 100 for 96 cases; it now counts defined cases only. The archive is tracked history and is not deleted. [confirmed: user, 2026-12-10]
- Decision, 2026-12-10: the gap at fixture 06 stays: `fixtures/` has scenarios 01 to 05 and 07 to 21, and nothing is renumbered or added to fill it. [confirmed: user, 2026-12-10]
