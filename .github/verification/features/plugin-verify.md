# Plugin: verify

Consolidates the former `testing`, `review`, and `verification` plugins.

## Sub-features
- write-tests: writes tests for code that exists, in the framework the repository already uses.
- review-tests: audits a suite for systemic weakness.
- debug-failing-test: diagnoses one failing or flaky test before editing anything.
- detect-stack: `scripts/detect_stack.py [REPO_ROOT] [TARGET] [--check-env]` prints JSON naming the ecosystem, framework, runner, test glob, marker and confidence; `--check-env` reports whether the runner is available and what installing it would modify.
- review-code: reviews a diff, branch, pull request or working tree.
- review-ui: reviews screenshots and HTML for WCAG 2.1 AA, consistency and unintended change.
- setup-review-rules: writes the rules files tuned to the detected stack.
- detect-stack: `scripts/detect_stack.py [REPO_ROOT] [TARGET] [--check-env]` prints one JSON object describing the ecosystem, test framework and confidence.
- setup-verification: creates or updates a project-local code-first harness at `.github/verification/`: `manifest.json`, `verify` and probes CLI, feature specs, optional states.
- verify: runs the project's harness checks and probes, handles change mode or no-diff codebase/area mode, attaches evidence to every criterion and gives one verdict without editing code.
- validate (work map): `work_map.py check <work-map.md>` follows every problem to its plan, pull request and evidence and writes `work-map.html`; format in `skills/validate/references/work-map-format.md`; steps in `skills/validate/SKILL.md`.
- contract: the three skills and the skill `implement` use the same result words (`passed`, `failed`, `not applicable`, `not run`); `validate` adds `waiting (person)`. A test checks the vocabulary and the verdict words of `setup-verification`, `verify` and `implement`; `tests/test_work_map.py` checks the results of `validate`.

## How to get to it (user POV)
- Install with `<host> plugin install testing@<marketplace>`, then ask the agent to write tests, to judge a suite, or to find out why one test fails.
- Install with `<host> plugin install review@<marketplace>`, then ask the agent to review a change, a screen, or to set up rules for a repository.
- Install with `<host> plugin install verification@<marketplace>`, then ask the agent to set up verification for a repository, or to verify a branch or pull request.

## Driving it
- `$V capture detect -- python3 shared/scripts/detect_stack.py fixtures/02-wrong-test` → expect `"test_framework": "pytest"`, `"confidence": "high"`, exit 0.
- `$V capture env -- python3 shared/scripts/detect_stack.py fixtures/02-wrong-test --check-env` is read-only; do not follow its install command during a verification.
- `python3 tests/test_check_env.py` covers the package-manager shapes (lockfile, empty `node_modules/.bin`, Go and Java toolchains).
- The skills are measured by `plugins/verify/evals/` against fixtures 01 to 03.
- `$V capture detect -- python3 shared/scripts/detect_stack.py fixtures/02-wrong-test` → expect JSON with `"test_framework": "pytest"`, `"confidence": "high"` and exit 0 (the same command CI runs).
- Failure path: `$V capture nodir -- python3 shared/scripts/detect_stack.py /nonexistent` → expect `{"error": "not a directory: ...", "confidence": "none"}`.
- The skills are measured by `plugins/verify/evals/` against fixtures 04 and 05; never run here.
- `$V capture contract -- python3 tests/test_verification_contract.py` → expect every line `ok` and exit 0.
- The plugin's own evals (`plugins/verify/evals/`) use fixtures 07, 08, 10 to 15 and, for `validate`, 24; they are never run here without the user's agreement and a named ceiling.
- This repository's `.github/verification/` harness is the reference implementation produced by `setup-verification`; compare its structure with the output format in `plugins/verify/skills/setup-verification/SKILL.md`.
- `$V capture work-map -- python3 tests/test_work_map.py` → expect `OK` and exit 0; no network and no `gh` are needed.
- By hand: `python3 plugins/verify/skills/validate/scripts/work_map.py check fixtures/24-work-map/work-map.md --offline fixtures/24-work-map/responses.json --out "$VERIFY_RUN/work-map"` → expect exit 1 and a `work-map.html`.

## Expected behavior
- Detection on `fixtures/02-wrong-test` gives pytest with confidence `high` and the marker `pyproject.toml`. [observed]
- With `--check-env`, a project that uses `uv` and does not declare the runner has an install command that names the manifest and the lockfile it would modify. [confirmed: test tests/test_check_env.py::uv-undeclared -> modifies names the manifest and the lockfile]
- A runner found only on `PATH` does not satisfy a `uv` project. [confirmed: test tests/test_check_env.py::a PATH-only runner does not satisfy a uv project]
- With no build tool, a Java project gets no install proposal. [confirmed: test tests/test_check_env.py::java -> no build tool means no install is proposed]
- Only `testing` may install anything, and only the project's own test runner, with the user's agreement. [confirmed: spec AGENTS.md#this-repository]
- On `fixtures/02-wrong-test` the detector reports ecosystem `python`, framework `pytest`, runner `pytest`, glob `tests/test_*.py` and confidence `high`, marked by `pyproject.toml`. [observed]
- A path that is not a directory gives an error object with confidence `none`. [observed]
- A folder with no recognized marker gives confidence `none` and a note, never a guess. [confirmed: spec .github/instructions/domain/scripts.instructions.md#behaviour]
- `--help` is an unknown option: the detector prints `unknown option: --help` with the usage and exits 2. [observed]
- With `--check-env`, a Go project's reported availability tracks whether the toolchain is on `PATH`. [confirmed: test tests/test_check_env.py::go -> availability tracks whether the toolchain is on PATH]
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
- None found.
- None found.

## Open questions
- None.
- None.
- None.

## Gotchas
- Fixtures 01 to 03 are deliberately broken (no tests, a wrong test, a weak suite). Never repair them; never restate what is planted.
- `plugins/verify/skills/*/references/framework-detection.md` and the `detect_stack.py` copies are generated from `shared/`.
- Nothing in a verification run may install a test runner; the `--check-env` output is read, not obeyed.
- `fixtures/04-security/app.py` is genuinely exploitable. Never copy from it, run it against real data, or remove its warning banner.
- Never name a planted defect of a fixture in a note, a comment or this map.
- `plugins/verify/skills/*/references/review-standard.md` and the two `detect_stack.py` copies are generated; edit `shared/` and run `python3 tools/materialize.py`.
- `tests/test_verification_contract.py` checks the text of three skills; editing one of them without the others fails it.
- Fixtures 07, 08, 10 to 15 and 24 are inputs of the evals; never repair them, and keep their answer key out of a demo session.
- `verify` uses this harness when it verifies a change or codebase here; changing a rule in either skill changes how that verdict is reached.
