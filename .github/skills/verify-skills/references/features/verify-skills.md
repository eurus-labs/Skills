# Verify skills

This verification skill: the checks table in `SKILL.md`, the feature map in this folder, and the `verify` CLI with the subcommands `doctor`, `start`, `url`, `stop`, `affected`, `check`, `capture`, `report` and `clean`.

## Sub-features
- doctor: starts a run, records the tree fingerprint, lists missing tools, and says whether the checks table still matches CI.
- start-url-stop: `start [site|manager]` builds and serves the public page and runs the Skill Manager, each on a port the system picks, with its data under the run folder; `url` prints the recorded base URL; `stop` ends only what the run started.
- affected: maps a diff, a branch or a commit range to feature areas (`owns`, or `via` shared code), `unmapped:` paths and the checks that apply.
- check: runs the rows of the checks table and prints one line per row with required, result and detail.
- capture-report: saves a command's output, exit code, fingerprint and time under `.verify/<run-id>/<label>.*`; `report` lists the captures; `--screenshot` uses Playwright where it is present.
- clean: lists old runs and deletes them only with `--yes`.

## How to get to it (user POV)
- An agent that is about to report a change done reads `SKILL.md` (via the pointer in `AGENTS.md`) and runs `V=.github/skills/verify-skills/scripts/verify; $V doctor`, then `$V affected <base>` and `$V check`.

## Driving it
- `$V doctor && $V check; echo "exit $?"` → every row of `## Checks` is printed; a required row that cannot run is `not run` with the reason; the exit code is non-zero on a machine without Sphinx.
- `$V start site`, then `$V capture index -- curl -sf '{url:site}/index.html'`; `$V stop`. For two overlapping runs, start the second from a temporary `git worktree` of the same commit and remove it afterwards.
- `python3 tests/test_verify_skills.py` for the CLI's contract and the CI mirror.

## Expected behavior
- `doctor` makes a new run the current one and prints the tool paths, the tools that are missing with the rows they affect, and `ci mirror: table matches CI`. [observed]
- `doctor` exits 0 when only optional tools are missing; it fails only without `git` or `python3`, outside a git repository, or when `.verify/` is not writable. [observed]
- A checks-table row whose command contains `\|` survives parsing, and an unreadable row is an error, never skipped. [confirmed: test tests/test_verify_skills.py::TableTests.test_a_command_with_escaped_pipes_survives_the_table]
- The table mirrors CI: a matrix version, a `run:` step or a changed command with no row fails, and so does a row whose CI step or written rule is gone. [confirmed: test tests/test_verify_skills.py::MirrorTests.test_a_python_version_added_to_the_matrix_fails_until_the_table_has_its_row]
- The real table matches the real workflows and rules, and removing one Python version's rows makes the mirror fail. [confirmed: test tests/test_verify_skills.py::RealMirrorTests.test_removing_one_python_versions_rows_makes_the_mirror_fail]
- `affected` reports an owning area, an area reached `via` shared code, and `unmapped:` paths, and counts untracked files and commit ranges. [confirmed: test tests/test_verify_skills.py::AffectedTests.test_it_reports_an_owner_a_via_area_and_an_unmapped_path]
- Every tracked path belongs to an area or is listed as intentionally unmapped. [confirmed: test tests/test_verify_skills.py::FeatureMapTests.test_every_tracked_path_belongs_to_an_area_or_is_listed_as_unmapped]
- `check` prints one line per row, exits non-zero when a selected required row is `not run` or `failed`, and leaves a `no` row out of the exit code. [confirmed: test tests/test_verify_skills.py::CheckTests.test_a_required_row_that_cannot_run_is_not_run_and_the_exit_is_non_zero]
- A `tests` row reports the number of skipped tests and their reasons beside `passed`. [confirmed: test tests/test_verify_skills.py::CheckTests.test_a_tests_row_reports_the_skipped_tests_beside_passed]
- A capture is marked stale when the tree changed after `doctor`; the evidence folder itself never makes a capture stale. [confirmed: test tests/test_verify_skills.py::CaptureTests.test_a_capture_is_fresh_until_the_tree_changes_and_stale_after]
- The manager token is refused in a command line and removed from saved output. [confirmed: test tests/test_verify_skills.py::CaptureTests.test_the_manager_token_never_reaches_a_saved_command_or_output]
- `clean` deletes nothing without `--yes`, and refuses while a run it would delete has a recorded live process. [confirmed: test tests/test_verify_skills.py::CleanAndStopTests.test_clean_refuses_while_a_run_it_would_delete_has_a_live_process]
- `stop` ends only a process whose command line is the recorded one. [confirmed: test tests/test_verify_skills.py::CleanAndStopTests.test_a_pid_that_is_not_the_recorded_process_is_neither_live_nor_killed]
- Two `start site` runs from two checkouts at once get two ports and both serve `index.html`; `stop` in each leaves nothing listening. [confirmed: test tests/test_verify_skills.py::StartTests.test_two_runs_in_two_checkouts_overlap_on_two_ports_and_stop_cleanly]
- A second `start site` in one run after `stop` serves on its own port, and a site that is still running is not started twice. [confirmed: test tests/test_verify_skills.py::StartTests.test_a_second_start_in_one_run_after_stop_serves_on_its_own_port]

## Suspected bugs
- None found.

## Open questions
- Whether a `pages-site` failure should block: the row is `no` because the `pages` workflow is outside the `verify` gate. See `ci-and-rules.md`.
- `$V check` takes about 8 minutes on the machine of the first trial run because both `tests-*` rows run every test file (3.7 minutes each). Is a faster default wanted, for example `--affected` skipping tests whose area was not touched? CI does not do that, so the table does not.

## Gotchas
- Always run `$V` from the repository root of the checkout under test; it acts on the git repository of the current directory, and reads this skill's table and map from the copy next to the script it runs.
- `{url:site}`, `{url:manager}`, `{token:manager}` and `{query:manager}` in a capture command are filled in by the CLI at run time and never saved.
- A screenshot is `not run` (exit 3) without Playwright; with it, the PNG lands in the run folder.
- `capture` of the manager page `GET /` must not save the body: it contains the text `token=` and `grep -r token= .verify/` must print nothing.
- `.verify/` is git-ignored and excluded from the tree fingerprint, so writing evidence never makes evidence stale.
