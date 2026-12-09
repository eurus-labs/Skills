# Verify skills

This verification skill: the checks table in `SKILL.md`, the feature map in this folder, and the `verify` CLI with the subcommands `doctor`, `start`, `url`, `stop`, `affected`, `check`, `capture`, `report` and `clean`.

## Sub-features
- doctor: starts a run, records the tree fingerprint, lists missing tools, and says whether the checks table still matches CI.
- start-url-stop: `start site` builds and serves the public page on a port the system picks, with its data under the run folder; `url` prints the recorded base URL; `stop` ends only what the run started.
- probe: `probe manager` starts the Skill Manager, reads its address and token from its stdout pipe into memory, makes the read-only GETs and the refused request, saves each as a capture with the token removed, and stops it, all in one process.
- affected: maps a diff, a branch or a commit range to feature areas (`owns`, or `via` shared code), `unmapped:` paths and the checks that apply.
- check: runs the rows of the checks table and prints one line per row with required, result and detail.
- capture-report: saves a command's output, exit code, fingerprint and time under `.verify/<run-id>/<label>.*`; `report` lists the captures; `--screenshot` uses Playwright where it is present, else a Chrome or Chromium binary on `PATH`, else is `not run`.
- clean: lists old runs and deletes them only with `--yes`.

## How to get to it (user POV)
- An agent that is about to report a change done reads `SKILL.md` (via the pointer in `AGENTS.md`) and runs `V=.github/skills/skills-verification-kit/scripts/verify; $V doctor`, then `$V affected <base>` and `$V check`.

## Driving it
- `$V doctor && $V check; echo "exit $?"` → every row of `## Checks` is printed; a required row that cannot run is `not run` with the reason; the exit code is non-zero on a machine without Sphinx.
- `$V start site`, then `$V capture index -- curl -sf '{url:site}/index.html'`; `$V stop`. For two overlapping runs, start the second from a temporary `git worktree` of the same commit and remove it afterwards.
- `python3 tests/test_verification_kit.py` for the CLI's contract and the CI mirror.

## Expected behavior
- `doctor` makes a new run the current one and prints the tool paths, the tools that are missing with the rows they affect, and `ci mirror: table matches CI`. [observed]
- `doctor` exits 0 when only optional tools are missing; it fails only without `git` or `python3`, outside a git repository, or when `.verify/` is not writable. [observed]
- A checks-table row whose command contains `\|` survives parsing, and an unreadable row is an error, never skipped. [confirmed: test tests/test_verification_kit.py::TableTests.test_a_command_with_escaped_pipes_survives_the_table]
- The table mirrors CI: a matrix version, a `run:` step or a changed command with no row fails, and so does a row whose CI step or written rule is gone. [confirmed: test tests/test_verification_kit.py::MirrorTests.test_a_python_version_added_to_the_matrix_fails_until_the_table_has_its_row]
- The real table matches the real workflows and rules, and removing one Python version's rows makes the mirror fail. [confirmed: test tests/test_verification_kit.py::RealMirrorTests.test_removing_one_python_versions_rows_makes_the_mirror_fail]
- `affected` reports an owning area, an area reached `via` shared code, and `unmapped:` paths, and counts untracked files and commit ranges. [confirmed: test tests/test_verification_kit.py::AffectedTests.test_it_reports_an_owner_a_via_area_and_an_unmapped_path]
- Every tracked path belongs to an area or is listed as intentionally unmapped. [confirmed: test tests/test_verification_kit.py::FeatureMapTests.test_every_tracked_path_belongs_to_an_area_or_is_listed_as_unmapped]
- `check` prints one line per row, exits non-zero when a selected required row is `not run` or `failed`, and leaves a `no` row out of the exit code. [confirmed: test tests/test_verification_kit.py::CheckTests.test_a_required_row_that_cannot_run_is_not_run_and_the_exit_is_non_zero]
- A `tests` row reports the number of skipped tests and their reasons beside `passed`. [confirmed: test tests/test_verification_kit.py::CheckTests.test_a_tests_row_reports_the_skipped_tests_beside_passed]
- A capture is marked stale when the tree changed after `doctor`; the evidence folder itself never makes a capture stale. [confirmed: test tests/test_verification_kit.py::CaptureTests.test_a_capture_is_fresh_until_the_tree_changes_and_stale_after]
- After `probe manager`, no file under the run folder and nothing printed contains the manager token; there is no token file, no `start manager` and no `--with-token`. [confirmed: test tests/test_verification_kit.py::ProbeTests.test_no_file_under_the_run_folder_and_nothing_printed_contains_the_token]
- A server that does not refuse the request with no token fails the probe, and one that never prints its address fails it and leaves no process. [confirmed: test tests/test_verification_kit.py::ProbeTests.test_a_server_that_does_not_refuse_the_missing_token_fails_the_probe]
- A `CURRENT` pointer that is an absolute path, `../x` or a symlink out of `.verify/` is refused. [confirmed: test tests/test_verification_kit.py::CaptureTests.test_a_current_pointer_that_leaves_the_evidence_folder_is_refused]
- `capture --screenshot` writes a PNG with a Chrome or Chromium binary on `PATH`, tries `google-chrome` before `chromium`, and with no browser tool is `not run` with the reason and exit 3, with no file; a browser that writes no image is not a screenshot. [confirmed: test tests/test_verification_kit.py::ScreenshotTests.test_with_no_browser_tool_it_is_not_run_with_the_reason_and_exit_3]
- A package CI installs needs a presence row that checks it, and a presence row for a package CI no longer installs fails the mirror; the `sphinx` row checks Sphinx, MyST and the PlantUML extension. [confirmed: test tests/test_verification_kit.py::RealMirrorTests.test_the_sphinx_row_checks_all_three_packages_ci_installs]
- `clean` deletes nothing without `--yes`, and refuses while a run it would delete has a recorded live process. [confirmed: test tests/test_verification_kit.py::CleanAndStopTests.test_clean_refuses_while_a_run_it_would_delete_has_a_live_process]
- `stop` ends only a process whose command line is the recorded one. [confirmed: test tests/test_verification_kit.py::CleanAndStopTests.test_a_pid_that_is_not_the_recorded_process_is_neither_live_nor_killed]
- Two `start site` runs from two checkouts at once get two ports and both serve `index.html`; `stop` in each leaves nothing listening. [confirmed: test tests/test_verification_kit.py::StartTests.test_two_runs_in_two_checkouts_overlap_on_two_ports_and_stop_cleanly]
- A second `start site` in one run after `stop` serves on its own port, and a site that is still running is not started twice. [confirmed: test tests/test_verification_kit.py::StartTests.test_a_second_start_in_one_run_after_stop_serves_on_its_own_port]

## Suspected bugs
- None found.

## Open questions
- Whether a `pages-site` failure should block: the row is `no` because the `pages` workflow is outside the `verify` gate. See `ci-and-rules.md`.
- `$V check` takes about 8 minutes on the machine of the first trial run because both `tests-*` rows run every test file (3.7 minutes each). Is a faster default wanted, for example `--affected` skipping tests whose area was not touched? CI does not do that, so the table does not.

## Gotchas
- Always run `$V` from the repository root of the checkout under test; it acts on the git repository of the current directory, and reads this skill's table and map from the copy next to the script it runs.
- `{url:site}` in a capture command is filled in by the CLI at run time. The saved command keeps the placeholder.
- A screenshot is `not run` (exit 3) with no Playwright and no Chrome or Chromium binary on `PATH`; otherwise the PNG lands in the run folder. A headless browser that hangs (seen here with a Chrome for Testing build) is `not run` after 120 s, never a pass.
- There is no video: this repository has no e2e tool that records it.
- The saved manager page still contains the text `token=` from its own script, never the token's value; a search for the value, not for `token=`, is the check.
- `.verify/` is git-ignored and excluded from the tree fingerprint, so writing evidence never makes evidence stale.
