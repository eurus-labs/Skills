# Plugin: build

Consolidates the former `odd` and `development` plugins (`odd`, `implement`, `port-repository`).

## Sub-features
- odd: Explicitly requested Outcome-Driven Development — inspect current state, clarify intent, observable output, must-fail cases, constraints, and proof bar in one short round (max 5 questions), build freely, and prove every criterion with executable evidence.
- implement: the normal build skill (no script); inspects first, uses a single bounded five-question outcome interview when underspecified, fixes acceptance criteria before coding, builds from a supplied design or approved plan on its branch, and reports evidence for every check. The explicit `odd` route is alternative, never an additional step.
- port-repository: a skill that reads the license first, sorts every file of the source, copies the clean ones byte for byte and re-checks the result.
- port-scan: `scripts/port_scan.py` with the commands `terms`, `scan`, `copy` and `verify`, standard library only, no network.

## How to get to it (user POV)
- Install with `<host> plugin install build@<marketplace>`, then ask the agent to implement a change, or to port a library into an internal repository.

## Driving it
- Scripts: `$V capture terms -- python3 shared/scripts/port_scan.py terms fixtures/19-external-library-port` → expect JSON with `terms` listing the source's names; `... scan <source>` without `--term` → expect the error `give at least one --term` and exit 1.
- `$V capture tests -- python3 tests/test_port_scan.py` for the script's own behavior.
- The skills themselves are measured by `plugins/build/evals/`; running them is never done here (see `evals.md`).

## Expected behavior
- Normal `implement` and explicitly requested `odd` are alternative routes, never both for one task; the ordinary implementation interview has at most five questions in one round, skips settled requests/approved plans, and records assumptions in non-interactive runs. [confirmed: user, 2026-12-30]
  Static instruction contract: `tests/test_build_catalog.py::test_build_skill_routing_and_bounded_interview_contract`; live activation not run.
- `port_scan.py terms <source>` prints JSON with the source path, `git: false` for a folder that is not a repository, and the terms it found with their kind, for example `copyright-holder`. [observed]
- `port_scan.py scan <source>` with no `--term` exits 1 with `give at least one --term; `terms SOURCE` suggests them`. [confirmed: test tests/test_port_scan.py::test_scan_needs_a_term]
- A secret is masked everywhere in the output. [confirmed: test tests/test_port_scan.py::test_secret_is_masked_everywhere_in_the_output]
- Permissive licenses pass with exit 0; a GPL, a missing license, a custom one or a differing header ask with exit 2. [confirmed: test tests/test_port_scan.py::test_gpl_missing_custom_and_a_differing_header_ask_with_exit_two]
- A file over two megabytes is reported, not passed. [confirmed: test tests/test_port_scan.py::test_a_file_over_two_megabytes_is_reported_not_passed]
- The bundled copy equals `shared/scripts/port_scan.py`, behind a `GENERATED FILE` banner. [confirmed: spec CONTRIBUTING.md#sharing-content-between-plugins]

## Suspected bugs
- None found.

## Open questions
- None.

## Gotchas
- `plugins/build/skills/port-repository/scripts/port_scan.py` is generated; edit `shared/scripts/port_scan.py` and run `python3 tools/materialize.py`.
- `skill-authoring` bundles the same script, so a change there reaches both plugins.
- Fixtures 19 and 20 are inputs of the evals and are deliberately foreign: never repair them, and keep the answer key `fixtures/EXPECTED.md` out of a demo session.
