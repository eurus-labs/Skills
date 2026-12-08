# Plugin: testing

The `testing` plugin: `write-tests`, `review-tests` and `debug-failing-test`. It detects the stack at run time with `detect_stack.py` (copied from `shared/`), and with the user's agreement may install the project's own test runner.

## Sub-features
- write-tests: writes tests for code that exists, in the framework the repository already uses.
- review-tests: audits a suite for systemic weakness.
- debug-failing-test: diagnoses one failing or flaky test before editing anything.
- detect-stack: `scripts/detect_stack.py [REPO_ROOT] [TARGET] [--check-env]` prints JSON naming the ecosystem, framework, runner, test glob, marker and confidence; `--check-env` reports whether the runner is available and what installing it would modify.

## How to get to it (user POV)
- Install with `<host> plugin install testing@<marketplace>`, then ask the agent to write tests, to judge a suite, or to find out why one test fails.

## Driving it
- `$V capture detect -- python3 shared/scripts/detect_stack.py fixtures/02-wrong-test` → expect `"test_framework": "pytest"`, `"confidence": "high"`, exit 0.
- `$V capture env -- python3 shared/scripts/detect_stack.py fixtures/02-wrong-test --check-env` is read-only; do not follow its install command during a verification.
- `python3 tests/test_check_env.py` covers the package-manager shapes (lockfile, empty `node_modules/.bin`, Go and Java toolchains).
- The skills are measured by `plugins/testing/evals/` against fixtures 01 to 03.

## Expected behavior
- Detection on `fixtures/02-wrong-test` gives pytest with confidence `high` and the marker `pyproject.toml`. [observed]
- With `--check-env`, a project that uses `uv` and does not declare the runner has an install command that names the manifest and the lockfile it would modify. [confirmed: test tests/test_check_env.py::uv-undeclared -> modifies names the manifest and the lockfile]
- A runner found only on `PATH` does not satisfy a `uv` project. [confirmed: test tests/test_check_env.py::a PATH-only runner does not satisfy a uv project]
- With no build tool, a Java project gets no install proposal. [confirmed: test tests/test_check_env.py::java -> no build tool means no install is proposed]
- Only `testing` may install anything, and only the project's own test runner, with the user's agreement. [confirmed: spec AGENTS.md#this-repository]

## Suspected bugs
- None found.

## Open questions
- None.

## Gotchas
- Fixtures 01 to 03 are deliberately broken (no tests, a wrong test, a weak suite). Never repair them; never restate what is planted.
- `plugins/testing/skills/*/references/framework-detection.md` and the `detect_stack.py` copies are generated from `shared/`.
- Nothing in a verification run may install a test runner; the `--check-env` output is read, not obeyed.
