# Plugin: verification

The `verification` plugin: `setup-verification`, which writes a repository's own code-first verification harness (this repository's is `.github/verification/`), and `verify`, which verifies an existing change against its goal or verifies the codebase / a feature area when there is no diff, and gives one verdict; both are text. `validate` checks that problems, plans, pull requests and evidence are linked and proven, with the script `skills/validate/scripts/work_map.py`.

## Sub-features
- setup-verification: creates or updates a project-local code-first harness at `.github/verification/`: `manifest.json`, `verify` and probes CLI, feature specs, optional states.
- verify: runs the project's harness checks and probes, handles change mode or no-diff codebase/area mode, attaches evidence to every criterion and gives one verdict without editing code.
- validate (work map): `work_map.py check <work-map.md>` follows every problem to its plan, pull request and evidence and writes `work-map.html`; format in `skills/validate/references/work-map-format.md`. Its `SKILL.md` is not written yet (plan 56, part B).
- contract: the two skills and the skill `implement` speak one vocabulary (`passed`, `failed`, `not applicable`, `not run`; the verdict words), checked by a test.

## How to get to it (user POV)
- Install with `<host> plugin install verification@<marketplace>`, then ask the agent to set up verification for a repository, or to verify a branch or pull request.

## Driving it
- `$V capture contract -- python3 tests/test_verification_contract.py` → expect every line `ok` and exit 0.
- The plugin's own evals (`plugins/verification/evals/`) use fixtures 07, 08 and 10 to 15; they are never run here without the user's agreement and a named ceiling.
- This repository's `.github/verification/` harness is the reference implementation produced by `setup-verification`; compare its structure with the output format in `plugins/verification/skills/setup-verification/SKILL.md`.

- `$V capture work-map -- python3 tests/test_work_map.py` → expect `OK` and exit 0; no network and no `gh` are needed.
- By hand: `python3 plugins/verification/skills/validate/scripts/work_map.py check fixtures/24-work-map/work-map.md --offline fixtures/24-work-map/responses.json --out "$VERIFY_RUN/work-map"` → expect exit 1 and a `work-map.html`.

## Expected behavior
- The generated harness has no verdict of its own and hands verdicts to `verify`. [confirmed: test tests/test_verification_contract.py::the generated harness hands verdicts to verify]
- Required never depends on whether a check can run here. [confirmed: test tests/test_verification_contract.py::required never depends on whether a check can run here]
- A known failure is a hint until confirmed on the base. [confirmed: test tests/test_verification_contract.py::a known failure is a hint until confirmed on the base]
- `check` must print every row and fail on an unreadable one. [confirmed: test tests/test_verification_contract.py::check must print every row and fail on an unreadable one]
- `affected` accepts a commit range `<a>..<b>`. [confirmed: test tests/test_verification_contract.py::affected accepts a commit range]
- The fingerprint never includes the evidence it guards. [confirmed: test tests/test_verification_contract.py::the fingerprint never includes the evidence it guards]

- A link that needs something GitHub did not give is never `passed`. [confirmed: test tests/test_work_map.py::test_unreadable_is_not_run]
- The work-map file is never written. [confirmed: test tests/test_work_map.py::test_map_file_unchanged]

## Suspected bugs
- None found.

## Open questions
- None.

## Gotchas
- `tests/test_verification_contract.py` checks the text of three skills; editing one of them without the others fails it.
- Fixtures 07, 08 and 10 to 15 are inputs of the evals; never repair them, and keep their answer key out of a demo session.
- `verify` uses this harness when it verifies a change or codebase here; changing a rule in either skill changes how that verdict is reached.
