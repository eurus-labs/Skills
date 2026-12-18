# Internal export

`tools/export_internal.py` writes an internal version of this repository from `HEAD`, and `tools/configure.py` applies one config file to that copy. The mapping that drives both is `tools/internal_export.json`; the guide the copy carries is `tools/internal/INTERNAL.md`.

## Sub-features
- export: `python3 tools/export_internal.py --out <empty folder outside the repository>` writes `HEAD` with no `.git` folder, no history and no outside organization, person or host name.
- mapping: `tools/internal_export.json` lists every removal, text replacement, rename, starter file, generated file, allowed outside host and forbidden term; an entry that matches nothing stops the export.
- self-check: unless `--no-self-check` is given, the export is checked in a scratch copy with the lowest supported Python found, running the structural gates, every test and the site tests; `--no-tests` skips the test files.
- scan: the whole export is scanned, case-insensitively, for the forbidden terms and for outside hosts outside the allowed paths; a hit deletes the export and exits 1.
- configure: `python3 tools/configure.py` (in the copy) applies `internal.config.json` to the files its state file lists, refuses a hand-edited or ambiguous value, rebuilds `catalog.json`, and can be run again; `--check` writes nothing.

## How to get to it (user POV)
- A maintainer of the public repository runs the export to hand an internal team a clean copy; the team edits one config file and runs `configure.py`. Reaching it is a command-line action in the public repository only.

## Driving it
- Never export into the repository or into a folder with content. Make a new empty folder outside the repository, then `$V capture export -- python3 tools/export_internal.py --out <that folder> --no-tests` → expect exit 0 and a self-check that names the interpreter it used. It exports `HEAD`, so commit first.
- Failure path: `--out` pointing inside the repository, at a file, or at a folder with files → expect exit 1 and nothing written there.
- `python3 tools/configure.py --check` in the public repository → expect exit 1 and `internal.config.json not found`; it is only meaningful in an export.

## Expected behavior
- The export of this repository succeeds and its self-check passes. [confirmed: test tests/test_export_internal.py::RealExport.test_the_export_succeeds_and_its_self_check_passes]
- The export holds no forbidden term anywhere, and an outside host appears only in the allowed paths. [confirmed: test tests/test_export_internal.py::RealExport.test_the_export_holds_no_forbidden_term_anywhere]
- The export has no `.git` folder, no plans, and a starter changelog. [confirmed: test tests/test_export_internal.py::RealExport.test_no_git_folder_no_plans_and_a_starter_changelog]
- Two exports of the same commit are byte identical. [confirmed: test tests/test_export_internal.py::Repeatable.test_two_exports_of_the_same_commit_are_byte_identical]
- The export reads `HEAD`, not the working tree, and an uncommitted edit to the mapping changes nothing. [confirmed: test tests/test_export_internal.py::DefaultMapping.test_an_uncommitted_edit_to_the_default_mapping_does_not_change_the_export]
- An `--out` that exists and is not empty is refused and left alone. [confirmed: test tests/test_export_internal.py::Mini.test_out_that_exists_and_is_not_empty_is_refused_and_left_alone]
- An `--out` inside the repository is refused and not created. [confirmed: test tests/test_export_internal.py::Mini.test_out_inside_the_repository_is_refused_and_not_created]
- A mapping entry that matches nothing is an error for every section. [confirmed: test tests/test_export_internal.py::Mini.test_an_entry_that_matches_nothing_is_an_error_for_every_section]
- A forbidden term left behind is reported with its path and line, and the export is deleted. [confirmed: test tests/test_export_internal.py::Mini.test_a_forbidden_term_left_behind_is_reported_with_path_and_line_and_deletes_the_export]
- `configure.py` applies every listed place and `--check` then passes; running it again changes nothing. [confirmed: test tests/test_configure.py::Apply.test_every_listed_place_changes_and_check_then_passes]
- A value edited away by hand, a missing listed file and a path that leaves the root are refused. [confirmed: test tests/test_configure.py::Refusals.test_a_value_edited_away_by_hand_is_refused_and_the_file_is_named]
- The self-check prefers `python3.12` on `PATH`, says which interpreter ran, and says so when it fell back. [confirmed: test tests/test_export_internal.py::SelfCheckInterpreter.test_python_3_12_on_path_is_preferred_even_when_a_newer_one_is_installed]

## Suspected bugs
- None found.

## Open questions
- None.

## Gotchas
- The exporter fails on any outside name in the tree. Every file added here, including this harness, must avoid the forbidden terms and outside hosts of `tools/internal_export.json`; a test file whose name holds a forbidden term is matched by a glob, not named.
- The full self-check runs every test and takes minutes; `--no-tests` keeps the other gates.
- It exports `HEAD`: commit before exporting, or the export will not contain the change.
- `doc/internal-export.md`, the exporter, its mapping and its test are removed from the export.
