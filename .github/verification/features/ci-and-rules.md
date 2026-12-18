# CI and rules

The workflows that gate a pull request and the written rules that say how to work in this repository.

## Sub-features
- validate-workflow: `.github/workflows/validate.yml` runs the `validate` job once per Python version of its matrix (3.12 and 3.13), the `site` job once per Node version (18 and 22), the `pages_site` job that assembles the public page, the `handoff_spec` job that model-checks `specs/HandoffProtocol.tla` with TLC, and the `verify` job that needs all four.
- pages-workflow: `.github/workflows/pages.yml` builds the public page on a pull request that touches its paths and deploys it only from `main`.
- rules: `AGENTS.md` (how to operate, under 120 lines), `CONTRIBUTING.md` (the authoring standard), `.github/instructions/` (path-scoped rules) and `.github/copilot-instructions.md`.
- ignore: `.gitignore` keeps results, the board, `_site` and `.verify/` out of the repository.

## How to get to it (user POV)
- A contributor opens a pull request; the `validate`, `site`, `pages_site` and `handoff_spec` jobs run, and the `verify` job is the one check a branch ruleset requires. A contributor reads `AGENTS.md` and `CONTRIBUTING.md` before changing anything.

## Driving it
- The checks in `.github/verification/manifest.json` mirror these workflows; `$V doctor` prints `ci mirror: table matches CI` or the drift, and `python3 tests/test_verification_kit.py` fails on drift.
- `$V capture agents-lines -- wc -l AGENTS.md` → expect a count below 120.
- `$V capture ignored -- git check-ignore -v .verify/x plugins/testing/evals/results/x eval-board.html` → expect all three listed.

## Expected behavior
- The `verify` job passes only when the `validate`, `site`, `pages_site` and `handoff_spec` results are all `success`, and runs `if: always()` so a failed job cannot leave it skipped. [confirmed: spec .github/workflows/validate.yml (comments above the `verify` job)]
- `AGENTS.md` stays under 120 lines. [confirmed: spec AGENTS.md (first lines)]
- The `pages_site` job runs `python3 tools/build_site.py --out "$RUNNER_TEMP/site"` on every pull request, and `verify` needs it and fails unless its result is `success`. [confirmed: test tests/test_handoff_spec.py::PagesSiteJobTests.test_verify_needs_the_job_and_fails_unless_it_succeeded]
- The `handoff_spec` job downloads `tla2tools.jar` v1.7.4, fails unless its SHA-256 is `936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88`, and runs all three TLC configs; the mutants must violate `PullRequestOnlyAfterReviewPassed` and `PlannerNeverPushesAfterApproval`. [confirmed: test tests/test_handoff_spec.py::CiJobTests.test_the_ci_job_downloads_the_pinned_jar_and_runs_the_commands_of_the_tlc_row]
- The Python floor is 3.12 and the matrix is 3.12 and 3.13, in `validate.yml`, `AGENTS.md`, `CONTRIBUTING.md` and `scripts.instructions.md` alike. [observed]
- The pages workflow deploys only on a push to `main` or a manual run; a pull request runs its build job only. [confirmed: spec .github/workflows/pages.yml (comment at the top)]
- `.gitignore` ignores `plugins/*/evals/results/`, `eval-board.html`, `/_site` and `/.verify/`, and tracks `plugins/*/evals/archive/`. [observed]

## Suspected bugs
- None found.

## Open questions
None.

## Gotchas
- A change to a workflow changes the harness checks. Update `.github/verification/manifest.json` in the same change; the mirror test fails until it matches.
- The hooks, rulesets and branch protection are GitHub-side settings that no local command proves.
- The repository rules say never to put session links or tool attribution in commits, pull requests or documents.
- Decision, 2026-12-10: the page build is in the `verify` gate through the `pages_site` job of `validate.yml`, not by requiring `pages / build`: `pages.yml` has path filters, so on a pull request that leaves `site/**` alone it never reports, and a required check that never reports blocks the merge. `pages.yml` still deploys. [confirmed: user, 2026-12-10]
- Decision, 2026-12-10: the `AGENTS.md` test loop keeps `|| break`: it stops at the first failing file on a developer's machine, while CI runs every file and fails at the end. [confirmed: user, 2026-12-10]
