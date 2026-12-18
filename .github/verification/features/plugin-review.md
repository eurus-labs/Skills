# Plugin: review

The `review` plugin: `review-code` (severity-ordered findings with Conventional Comments labels and CWE names, checked against the repository's own rules), `review-ui` (accessibility and consistency of a rendered interface) and `setup-review-rules` (generates `AGENTS.md`, Copilot instructions and a review checklist). It bundles `detect_stack.py` and `review-standard.md`, copied from `shared/`.

## Sub-features
- review-code: reviews a diff, branch, pull request or working tree.
- review-ui: reviews screenshots and HTML for WCAG 2.1 AA, consistency and unintended change.
- setup-review-rules: writes the rules files tuned to the detected stack.
- detect-stack: `scripts/detect_stack.py [REPO_ROOT] [TARGET] [--check-env]` prints one JSON object describing the ecosystem, test framework and confidence.

## How to get to it (user POV)
- Install with `<host> plugin install review@<marketplace>`, then ask the agent to review a change, a screen, or to set up rules for a repository.

## Driving it
- `$V capture detect -- python3 shared/scripts/detect_stack.py fixtures/02-wrong-test` → expect JSON with `"test_framework": "pytest"`, `"confidence": "high"` and exit 0 (the same command CI runs).
- Failure path: `$V capture nodir -- python3 shared/scripts/detect_stack.py /nonexistent` → expect `{"error": "not a directory: ...", "confidence": "none"}`.
- The skills are measured by `plugins/review/evals/` against fixtures 04 and 05; never run here.

## Expected behavior
- On `fixtures/02-wrong-test` the detector reports ecosystem `python`, framework `pytest`, runner `pytest`, glob `tests/test_*.py` and confidence `high`, marked by `pyproject.toml`. [observed]
- A path that is not a directory gives an error object with confidence `none`. [observed]
- A folder with no recognized marker gives confidence `none` and a note, never a guess. [confirmed: spec .github/instructions/domain/scripts.instructions.md#behaviour]
- `--help` is an unknown option: the detector prints `unknown option: --help` with the usage and exits 2. [observed]
- With `--check-env`, a Go project's reported availability tracks whether the toolchain is on `PATH`. [confirmed: test tests/test_check_env.py::go -> availability tracks whether the toolchain is on PATH]

## Suspected bugs
- None found.

## Open questions
- None.

## Gotchas
- `fixtures/04-security/app.py` is genuinely exploitable. Never copy from it, run it against real data, or remove its warning banner.
- Never name a planted defect of a fixture in a note, a comment or this map.
- `plugins/review/skills/*/references/review-standard.md` and the two `detect_stack.py` copies are generated; edit `shared/` and run `python3 tools/materialize.py`.