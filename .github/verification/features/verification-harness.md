# Verification harness

This repository's code-first verification harness: check and area definitions in `manifest.json`, the runnable CLI and probes under `.github/verification/`, the feature specs in this folder, and `README.md`, with the subcommands `doctor`, `checks`, `run`, `start`, `url`, `stop`, `probe`, `affected`, `check`, `capture`, `report`, `clean` and `explore`.

## Sub-features
- doctor: starts a run, records the tree fingerprint, lists missing tools, and says whether `manifest.json` still matches CI.
- checks: prints the checks declared in `manifest.json`.
- run: executes feature-area probes in `probes/registry.py`, captures evidence under `.verify/<run-id>/`, and prints one result line per area.
- start-url-stop: `start site` builds and serves the public page on a port the system picks, with its data under the run folder; `url` prints the recorded base URL; `stop` ends only what the run started.
- probe: `probe manager` starts the Skill Manager, reads its address and token from its stdout pipe into memory, makes the read-only GETs and the refused request, saves each as a capture with the token removed, and stops it, all in one process.
- affected: maps a diff, a branch or a commit range to feature areas (`owns`, or `via` shared code), `unmapped:` paths and the checks that apply.
- check: runs the checks in `manifest.json` and prints one line per check with required, result and detail.
- capture-report: saves a command's output, exit code, fingerprint and time under `.verify/<run-id>/<label>.*`; `report` lists the captures; `--screenshot` uses Playwright where it is present, else a Chrome or Chromium binary on `PATH`, else is `not run`.
- clean: lists old runs and deletes them only with `--yes`; an `explore-<area>-<seed>` folder is always listed and never counts toward `--keep`.
- tlc: the `tlc` check in `manifest.json` model-checks `specs/HandoffProtocol.tla`, a TLA+ model of the plan hand-off protocol, with a `tla2tools.jar` the user already has; its two mutant configs must violate `PullRequestOnlyAfterReviewPassed` and `PlannerNeverPushesAfterApproval`.
- explore: a seeded random walk over an area's `## States`: `Setup:`, then a `Drive` and a `Check` per step through `capture`, always `Teardown:`; it stops at the first failed `Check` and prints the seed, the steps taken and the command that replays the walk.

## How to get to it (user POV)
- An agent that is about to report a change done checks `.github/verification/README.md` (via the pointer in `AGENTS.md`) or runs `V=.github/verification/verify; $V doctor`, then `$V affected <base>`, `$V check`, and `$V run`.

## Driving it
- `$V checks` prints the check IDs, applicability, requirement source, and commands from `manifest.json`.
- `$V run verification-harness` runs the verification-harness probe and unit tests inside `.verify/<run-id>/`.
- `$V doctor && $V check; echo "exit $?"` → every check in `manifest.json` is printed; a required check that cannot run is `not run` with the reason; the exit code is non-zero on a machine without Sphinx.
- `$V start site`, then `$V capture index -- curl -sf '{url:site}/index.html'`; `$V stop`. For two overlapping runs, start the second from a temporary `git worktree` of the same commit and remove it afterwards.
- `$V explore verification-harness --seed 7 --steps 8` walks the lifecycle below in a temporary worktree and prints the seed, each step and the replay command (add `--replace` when `.verify/explore-verification-harness-7/` exists); `$V explore verification-harness --seed 7 --steps 8 --include-observed` also walks `[observed]` transitions (there are none here).
- `python3 tests/test_verification_kit.py` for the CLI's contract and the CI mirror.

## Expected behavior
- `doctor` makes a new run the current one and prints the tool paths, the tools that are missing with the checks they affect, and `ci mirror: table matches CI`. [observed]
- `doctor` exits 0 when only optional tools are missing; it fails only without `git` or `python3`, outside a git repository, or when `.verify/` is not writable. [observed]
- `manifest.json` checks require valid schema fields, and `checks` prints every check definition without failing on environment tools. [confirmed: test tests/test_verification_kit.py::ManifestTests.test_checks_prints_every_manifest_entry]
- The manifest mirrors CI: a matrix version, a `run:` step or a changed command with no check fails, and so does a check whose CI step or written rule is gone. [confirmed: test tests/test_verification_kit.py::MirrorTests.test_a_python_version_added_to_the_matrix_fails_until_the_table_has_its_row]
- The real manifest matches the real workflows and rules, and removing one Python version's checks makes the mirror fail. [confirmed: test tests/test_verification_kit.py::RealMirrorTests.test_removing_one_python_versions_rows_makes_the_mirror_fail]
- `affected` reports an owning area, an area reached `via` shared code, and `unmapped:` paths, and counts untracked files and commit ranges. [confirmed: test tests/test_verification_kit.py::AffectedTests.test_it_reports_an_owner_a_via_area_and_an_unmapped_path]
- Every tracked path belongs to an area or is listed as intentionally unmapped. [confirmed: test tests/test_verification_kit.py::FeatureMapTests.test_every_tracked_path_belongs_to_an_area_or_is_listed_as_unmapped]
- `check --quick` leaves out the second leg of each pair (checks named `*-py313`, and `site-tests-node18`): they show `skipped (quick)`, count as neither passed nor failed, and the run ends with `quick run: <n> row(s) skipped; this is not the CI parity run`. It combines with `--affected` and exits 2 with check names. A verdict never uses it. [confirmed: test tests/test_verification_kit.py::CheckTests.test_quick_skips_the_second_legs_says_so_and_never_counts_them]
- `check` prints one line per check, exits non-zero when a selected required check is `not run` or `failed`, and leaves a `no` check out of the exit code. [confirmed: test tests/test_verification_kit.py::CheckTests.test_a_required_row_that_cannot_run_is_not_run_and_the_exit_is_non_zero]
- A `tests` row reports the number of skipped tests and their reasons beside `passed`. [confirmed: test tests/test_verification_kit.py::CheckTests.test_a_tests_row_reports_the_skipped_tests_beside_passed]
- A capture is marked stale when the tree changed after `doctor`; the evidence folder itself never makes a capture stale. [confirmed: test tests/test_verification_kit.py::CaptureTests.test_a_capture_is_fresh_until_the_tree_changes_and_stale_after]
- After `probe manager`, no file under the run folder and nothing printed contains the manager token; there is no token file, no `start manager` and no `--with-token`. [confirmed: test tests/test_verification_kit.py::ProbeTests.test_no_file_under_the_run_folder_and_nothing_printed_contains_the_token]
- A server that does not refuse the request with no token fails the probe, and one that never prints its address fails it and leaves no process. [confirmed: test tests/test_verification_kit.py::ProbeTests.test_a_server_that_does_not_refuse_the_missing_token_fails_the_probe]
- A `CURRENT` pointer that is an absolute path, `../x` or a symlink out of `.verify/` is refused. [confirmed: test tests/test_verification_kit.py::CaptureTests.test_a_current_pointer_that_leaves_the_evidence_folder_is_refused]
- `capture --screenshot` writes a PNG with a Chrome or Chromium binary on `PATH`, tries `google-chrome` before `chromium`, and with no browser tool is `not run` with the reason and exit 3, with no file; a browser that writes no image is not a screenshot; when Playwright loads but takes none, the Chrome or Chromium lookup still runs, and `not run` names both reasons. [confirmed: test tests/test_verification_kit.py::ScreenshotTests.test_with_no_browser_tool_it_is_not_run_with_the_reason_and_exit_3]
- `explore <area> --seed S` exits 0 on a healthy area, prints the seed and every step, and the same seed gives the same steps. [confirmed: test tests/test_verification_kit.py::ExploreTests.test_the_same_seed_replays_the_same_steps]
- A `## States` whose diagram and table list different transitions is refused by `explore` and by `doctor`, which runs nothing. [confirmed: test tests/test_verification_kit.py::ExploreTests.test_a_diagram_and_a_table_that_differ_are_refused]
- A failed `Check` of a `[confirmed: ...]` transition makes `explore` exit non-zero, print the seed, the steps taken and the replay command, and still run `Teardown:`. [confirmed: test tests/test_verification_kit.py::ExploreTests.test_a_failed_check_exits_non_zero_prints_the_replay_command_and_tears_down]
- `explore` prints and refuses (exit 2, nothing run) a command that is new or changed against the base unless `--trust` is given; a Check cannot see a secret variable of the parent shell; an existing `.verify/explore-<area>-<seed>/` is refused unless `--replace` is given. [confirmed: test tests/test_verification_kit.py::ExploreTests.test_a_changed_check_is_printed_and_refused_and_nothing_runs]
- By default `explore` walks only `[confirmed: ...]` transitions; with `--include-observed` a failed `[observed]` one is printed as `suspected` and the exit code stays 0. [confirmed: test tests/test_verification_kit.py::ExploreTests.test_an_observed_failure_is_suspected_and_exits_zero]
- `explore` writes only `.verify/explore-<area>-<seed>/`: the current-run pointer, the other runs, the checkout and its worktree list are unchanged afterwards. [confirmed: test tests/test_verification_kit.py::ExploreTests.test_the_current_run_and_the_checkout_are_unchanged]
- The real `verification-harness` lifecycle walks to the end in a temporary worktree and leaves no worktree behind. [confirmed: test tests/test_verification_kit.py::ExploreTests.test_the_kits_own_lifecycle_walks_in_a_temporary_worktree]
- Every `[confirmed: test ...]` in a `## States` table names a test that exists. [confirmed: test tests/test_verification_kit.py::FeatureMapTests.test_every_confirmed_state_transition_cites_a_test_that_exists]
- The `tlc` row is `not run`, with the reason, without `java` or without `TLA2TOOLS_JAR` naming a file with the pinned SHA-256 of tla2tools.jar v1.7.4; the CLI never downloads. [confirmed: test tests/test_handoff_spec.py::PinnedJarTests.test_a_file_with_another_hash_is_not_accepted]
- The `Status` values in the TLA+ model equal those in `coder-handoff`, the plan template and `AGENTS.md`, and every invariant has a row in `specs/README.md`. [confirmed: test tests/test_handoff_spec.py::StatusTests.test_the_spec_and_the_hand_off_text_use_the_same_status_values]
- The CI job `handoff_spec` runs the commands of the `tlc` row with the pinned jar, and the `verify` job needs it. [confirmed: test tests/test_handoff_spec.py::CiJobTests.test_the_ci_job_downloads_the_pinned_jar_and_runs_the_commands_of_the_tlc_row]
- A package CI installs needs a presence row that checks it, and a presence row for a package CI no longer installs fails the mirror; the `sphinx` row checks Sphinx, MyST and the PlantUML extension. [confirmed: test tests/test_verification_kit.py::RealMirrorTests.test_the_sphinx_row_checks_all_three_packages_ci_installs]
- `clean` deletes nothing without `--yes`, and refuses while a run it would delete has a recorded live process. [confirmed: test tests/test_verification_kit.py::CleanAndStopTests.test_clean_refuses_while_a_run_it_would_delete_has_a_live_process]
- `stop` ends only a process whose command line is the recorded one. [confirmed: test tests/test_verification_kit.py::CleanAndStopTests.test_a_pid_that_is_not_the_recorded_process_is_neither_live_nor_killed]
- Two `start site` runs from two checkouts at once get two ports and both serve `index.html`; `stop` in each leaves nothing listening. [confirmed: test tests/test_verification_kit.py::StartTests.test_two_runs_in_two_checkouts_overlap_on_two_ports_and_stop_cleanly]
- A second `start site` in one run after `stop` serves on its own port, and a site that is still running is not started twice. [confirmed: test tests/test_verification_kit.py::StartTests.test_a_second_start_in_one_run_after_stop_serves_on_its_own_port]

## States
The CLI's own run lifecycle, driven in a temporary `git worktree` of `HEAD` so `explore` never touches this checkout.

```mermaid
stateDiagram-v2
    [*] --> NoRun
    NoRun --> Current: doctor
    Current --> SiteStarted: start site
    SiteStarted --> SiteStarted: url
    SiteStarted --> Stopped: stop
    Stopped --> SiteStarted: start site
    Stopped --> Current: doctor
```

Setup: `git worktree add --detach "$EXPLORE_DIR/wt" HEAD`
Teardown: `cd "$EXPLORE_DIR/wt" && $V stop; git worktree remove --force "$EXPLORE_DIR/wt"`

| From | Event | To | Drive | Check | Source |
| ---- | ----- | -- | ----- | ----- | ------ |
| NoRun | doctor | Current | `cd "$EXPLORE_DIR/wt" && $V doctor` | `cd "$EXPLORE_DIR/wt" && test -s ".verify/$(cat .verify/CURRENT)/fingerprint" && ! $V url site` | [confirmed: test tests/test_verification_kit.py::RunLifecycleTests.test_doctor_starts_a_run_and_makes_it_the_current_one] |
| Current | start site | SiteStarted | `cd "$EXPLORE_DIR/wt" && $V start site` | `cd "$EXPLORE_DIR/wt" && $V url site` | [confirmed: test tests/test_verification_kit.py::RunLifecycleTests.test_url_prints_the_started_site_and_fails_once_it_is_stopped] |
| SiteStarted | url | SiteStarted | `cd "$EXPLORE_DIR/wt" && $V url site` | `cd "$EXPLORE_DIR/wt" && $V url site` | [confirmed: test tests/test_verification_kit.py::RunLifecycleTests.test_url_prints_the_started_site_and_fails_once_it_is_stopped] |
| SiteStarted | stop | Stopped | `cd "$EXPLORE_DIR/wt" && $V stop` | `cd "$EXPLORE_DIR/wt" && ! $V url site` | [confirmed: test tests/test_verification_kit.py::StartTests.test_a_second_start_in_one_run_after_stop_serves_on_its_own_port] |
| Stopped | start site | SiteStarted | `cd "$EXPLORE_DIR/wt" && $V start site` | `cd "$EXPLORE_DIR/wt" && $V url site` | [confirmed: test tests/test_verification_kit.py::StartTests.test_a_second_start_in_one_run_after_stop_serves_on_its_own_port] |
| Stopped | doctor | Current | `cd "$EXPLORE_DIR/wt" && $V doctor` | `cd "$EXPLORE_DIR/wt" && test -s ".verify/$(cat .verify/CURRENT)/fingerprint" && ! $V url site` | [confirmed: test tests/test_verification_kit.py::RunLifecycleTests.test_doctor_starts_a_run_and_makes_it_the_current_one] |

## Suspected bugs
- None found.

## Open questions
None.

## Gotchas
- `check tlc` and `tests/test_handoff_spec.py`'s TLC tests need `java` and `TLA2TOOLS_JAR=/path/to/tla2tools.jar` (v1.7.4); without them the row is `not run`, which a required row turns into a non-zero `check` exit, as for `sphinx` and `ssh-keygen`.
- `explore` drives the `HEAD` copy of the CLI in its worktree, so commit a change to the CLI before exploring it. In `Setup:`, `Drive`, `Check` and `Teardown:`, `$V` is this script's path from the repository root and `$EXPLORE_DIR` is `.verify/explore-<area>-<seed>/`. `explore` refuses commands that are new or changed against `origin/main` (or `--base`) unless `--trust` is given, and runs them with a scrubbed environment, so a Check cannot read a token set in your shell; it refuses an existing evidence folder for the same area and seed unless `--replace` is given.
- Always run `$V` from the repository root of the checkout under test; it acts on the git repository of the current directory, and reads this harness's manifest and feature map from the folder next to the script it runs.
- `{url:site}` in a capture command is filled in by the CLI at run time. The saved command keeps the placeholder.
- A screenshot is `not run` (exit 3) with no Playwright and no Chrome or Chromium binary on `PATH`; otherwise the PNG lands in the run folder. A headless browser that hangs (seen here with a Chrome for Testing build) is `not run` after 120 s, never a pass.
- There is no video: this repository has no e2e tool that records it.
- The saved manager page still contains the text `token=` from its own script, never the token's value; a search for the value, not for `token=`, is the check.
- `.verify/` is git-ignored and excluded from the tree fingerprint, so writing evidence never makes evidence stale.
- Decision, 2026-12-10: the `pages-site` row is required and applies always, because the `pages_site` job of `validate.yml` puts the page build in the `verify` gate. See `ci-and-rules.md`. [confirmed: user, 2026-12-10]
- Decision, 2026-12-10: a full `check` stays the CI parity run, and the answer to its length is `check --quick`, not a table that skips tests by diff (no map from code to test file exists; `--affected` already narrows by feature area). The elapsed time of both is recorded in the pull request. [confirmed: user, 2026-12-10]
