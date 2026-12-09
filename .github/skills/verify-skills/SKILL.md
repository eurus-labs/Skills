---
name: verify-skills
description: How to verify this repository, a marketplace of Agent Skills plugins plus its Python tools and public page. It lists every check CI requires with its command and pass criterion, a feature map of the repository's areas, and a CLI that maps a diff to the areas and checks it touches, runs the checks, starts the public page and the Skill Manager on free ports, and captures evidence. Read by verify-change and implement when they verify a change. Use it directly only to run the checks or a regression sweep; to verify a change against its goal, use verify-change.
---

# Verify skills

This skill holds the repository's checks, feature map and CLI. To verify a change against its goal, use
`verify-change`: it runs these checks, then fixes the criteria, compares with the base and gives the verdict.

What the CLI does, so nothing here surprises you: it runs the commands of the checks table, `git`, for `start`
`tools/build_site.py` and `python3 -m http.server`, and for `probe` `tools/skill_manager.py`. It writes only
`.verify/<run-id>/` at the repository root (git-ignored) and the build output of the commands it runs. It starts
servers bound to 127.0.0.1 on a free port. It reaches no network and installs nothing. It never runs an eval and
never calls a Skill Manager POST endpoint. The Skill Manager's token is held in the CLI's memory only: it is never
written to a file and never printed. Run the CLI; you do not need to read it.

## When not to use this

- Judging a change against its goal or giving a verdict: use `verify-change`.
- Writing unit tests: use `write-tests` from the `testing` plugin.
- Rebuilding or updating this skill itself: use `setup-verification` from the `verification` plugin.
- Running a real eval: only with the user's agreement, see Rules.

## Rules

- Change no code, tests or configuration while verifying. Never stash, reset or check out over the working tree;
  run the base in a temporary `git worktree` and remove it afterwards.
- A missing tool (a Python version, Node, PlantUML, Sphinx, `ssh-keygen`, a browser) makes a check `not run`, never
  `passed`. Required comes from CI or a written rule, not from what can run here.
- A known failure is not pre-existing for a change until the same check fails the same way on that change's base.
- Always run `$V stop`, also after a failed step, so no server outlives its run.
- Run no real eval, and never without the user's agreement for that run and a cost ceiling they named. Pass the
  ceiling to the runner explicitly; its default is never relied on. `check` has no eval row and starts none.
- Drive no Skill Manager POST endpoint (`/api/install`, `/api/run`, `/api/review`, `/api/answer`, `/api/stop`):
  they change host configuration, spend money or write results.
- Never write the manager's token to a file or to output, and never ask for it. Drive the manager only with
  `$V probe manager`, which keeps the token in memory and removes it from everything it saves.
- Do not fix a suspected bug while verifying. Report it.

## Checks

CI is the gate: `.github/workflows/validate.yml` runs every `validate` step once per Python version of its matrix
and every `site` step once per Node version, and the `verify` job passes only when both jobs do. The table mirrors
those steps one row per version, then adds the checks `AGENTS.md` and `CONTRIBUTING.md` require that CI does not
run itself. `tests/test_verify_skills.py` fails when a CI command or matrix version has no row, and when a row's
command is gone from CI and no written rule names it, so update this table in the same change as CI.

A row is read as follows. The `Required` cell cites its source: `CI <job>: <step name>` or `rule <file>: <note>`.
A row whose command calls `python3.12` is `not run` where that interpreter is missing; a row named `...-node18`
needs Node 18. A `presence` row checks that a tool CI installs is there, and is `not run` without it, so a machine
without Sphinx never reports all green. `$VERIFY_RUN` is the current run's folder.

| Check | Kind | Command | Applies when | Required | Passes when |
| ----- | ---- | ------- | ------------ | -------- | ----------- |
| plantuml | presence | `plantuml -version` | always | yes (CI validate: PlantUML, so Diagram as Code rendering is exercised) | exit 0 |
| sphinx | presence | `sphinx-build --version && python3 -c "import myst_parser, sphinxcontrib.plantuml"` | always | yes (CI validate: Sphinx and MyST, so the build harness is actually exercised) | exit 0 |
| pptx-py312 | presence | `python3.12 -c "import pptx, PIL"` | always | yes (CI validate: python-pptx and Pillow, the named file-format requirement) | exit 0 |
| pptx-py313 | presence | `python3.13 -c "import pptx, PIL"` | always | yes (CI validate: python-pptx and Pillow, the named file-format requirement) | exit 0 |
| ssh-keygen | presence | `command -v ssh-keygen` | always | yes (rule tests/test_approvals.py: it signs approvals with ssh-keygen) | exit 0 |
| compile-py312 | build | `python3.12 -m compileall -q tools shared plugins` | always | yes (CI validate: Every script compiles) | exit 0 |
| compile-py313 | build | `python3.13 -m compileall -q tools shared plugins` | always | yes (CI validate: Every script compiles) | exit 0 |
| validate-py312 | static analysis | `python3.12 tools/validate.py` | always | yes (CI validate: Structural validation) | exit 0, prints `OK` |
| validate-py313 | static analysis | `python3.13 tools/validate.py` | always | yes (CI validate: Structural validation) | exit 0, prints `OK` |
| materialize-py312 | static analysis | `python3.12 tools/materialize.py --check` | always | yes (CI validate: No drift between shared/ and its materialized copies) | exit 0 |
| materialize-py313 | static analysis | `python3.13 tools/materialize.py --check` | always | yes (CI validate: No drift between shared/ and its materialized copies) | exit 0 |
| eval-defs-py312 | static analysis | `python3.12 tools/check_eval_definitions.py` | always | yes (CI validate: Eval definitions are valid and equal their native files) | exit 0 |
| eval-defs-py313 | static analysis | `python3.13 tools/check_eval_definitions.py` | always | yes (CI validate: Eval definitions are valid and equal their native files) | exit 0 |
| detect-stack-py312 | smoke | `python3.12 shared/scripts/detect_stack.py fixtures/02-wrong-test` | always | yes (CI validate: Detection script runs and is scoped) | exit 0 |
| detect-stack-py313 | smoke | `python3.13 shared/scripts/detect_stack.py fixtures/02-wrong-test` | always | yes (CI validate: Detection script runs and is scoped) | exit 0 |
| tests-py312 | tests | `status=0; for test in tests/test_*.py; do echo "== $test"; python3.12 "$test" \|\| status=1; done; exit $status` | always | yes (CI validate: Every behavioural test) | exit 0, every file ran; skipped tests listed |
| tests-py313 | tests | `status=0; for test in tests/test_*.py; do echo "== $test"; python3.13 "$test" \|\| status=1; done; exit $status` | always | yes (CI validate: Every behavioural test) | exit 0, every file ran; skipped tests listed |
| site-tests-node18 | tests | `node --test site/test/` | always | yes (CI site: Site tests) | exit 0, at least one test ran |
| site-tests-node22 | tests | `node --test site/test/` | always | yes (CI site: Site tests) | exit 0, at least one test ran |
| pages-site | build | `python3.12 tools/build_site.py --out "$VERIFY_RUN/pages-site-$$"` | `site/**`, `catalog.json`, `tools/build_site.py`, `.github/workflows/pages.yml` | no (CI build: Assemble the site) | exit 0; a separate workflow, not part of the `verify` gate |
| catalog-fresh | static analysis | `python3 tools/build_catalog.py --check` | always | yes (rule CONTRIBUTING.md: the catalog and the public page) | exit 0; `catalog.json` is up to date |
| archive-check | static analysis | `python3 tools/archive_eval_results.py --check` | always | yes (rule CONTRIBUTING.md: keep a run in the repository) | exit 0 |

Kinds with no tool: there is no lint or type-check step in CI or in the written rules, so none is listed. The
quality gates are the structural validator, the drift checks and the tests above.

Time: each `tests-*` row takes 2 to 4 minutes (3.7 on the machine of the first trial run, which also took 8 minutes
for a full `check`). CI runs every test on every pull request, so `check --affected` still selects them; use
`check <row>...` for a quick loop. The skipped tests and their reasons are written to `.verify/<run-id>/<row>.skips`.

## Known failures

| Check | On | Finding |
| ----- | -- | ------- |
| — | `main` at `155f934` | No row failed under Python 3.12 or 3.13 on the machine of the first trial run. Rows that could not run (`sphinx`, `ssh-keygen`, `pptx-py312`, `site-tests-node18` there) are `not run`, which is not a failure and is not recorded here. |

Recorded, not accepted: a check that fails still fails. Only a written repository policy accepts a failure; cite it here.

## Isolation

Each run has its own folder `.verify/<run-id>/`, every server binds port 0, and `start site` builds into the run
folder, so runs of different changes, each in its own checkout or worktree, may overlap.

Runs must not overlap inside one checkout. `tests/test_skill_manager.py` and `tests/test_run_eval.py` take a
snapshot of the checkout's `plugins/*/evals/results/` at import and fail in `tearDownModule` when a folder is new
(`tests/results_guard.py`); a folder created there by another process while `test_skill_manager.py` runs makes it fail
(confirmed with a probe folder written mid-run). Run the 3.12 and 3.13 test rows one after the other, which `check`
does, and never start a second `check` in the same checkout.

Fixed paths outside `.verify/`: `python3 tools/build_eval_board.py` without `--out` writes `eval-board.html` at the
checkout root, and `tools/run_eval.py` and `tools/archive_eval_results.py` write under `plugins/*/evals/`. The CLI
uses none of them; a check that runs one of them must not overlap another run in that checkout.

## Running the checks

Run everything from the repository root, with `V=.github/skills/verify-skills/scripts/verify`.
1. `$V doctor`; stop on any failure. It starts the run, records the tree fingerprint and prints the missing tools
   and whether this table still matches CI.
2. `$V affected <base>`; read every listed feature file, including areas marked `via` shared code. Report
   `unmapped:` paths as a map gap: no feature file supplies criteria for them.
3. `$V check --affected <base>`; every applicable check, each ending `passed`, `failed`, `not applicable` (with the
   reason) or `not run` (with the blocker). Without arguments, `$V check` runs every row.
4. `$V start site` for the public page; `$V probe manager` for the Skill Manager (it starts, probes and stops it).
5. For each affected area, drive the entry points its feature file lists, wrapping each in
   `$V capture <label> -- <command>`.
6. `$V stop`, then `$V report`. To remove old runs, show the user what `$V clean` lists and run `$V clean --yes`
   only after they agree.

## Driving it

- The site: `$V start site` runs `python3 tools/build_site.py --out .verify/<run-id>/site` and serves that folder
  with `python3 -m http.server --bind 127.0.0.1 0`. `$V url site` prints the URL. Drive it with
  `$V capture <label> -- curl -sf '{url:site}/index.html'`; the CLI fills `{url:site}` in. A screenshot,
  `$V capture <label> --screenshot '{url:site}/index.html'`, works only where `node -e "require('playwright')"`
  succeeds; otherwise it is `not run` with that reason (exit 3).
- The Skill Manager: `$V probe manager` does everything in one process. It runs
  `python3 tools/skill_manager.py --port 0 --no-open` with `HOME` and the XDG folders under `.verify/<run-id>/home`,
  so it reads an empty host configuration; reads the address and token from the server's stdout pipe and keeps the
  token in memory; makes the read-only GETs `/`, `/api/state`, `/api/catalog`, `/api/results`, `/api/reviews`,
  `/api/installed` and `/api/job` plus a request with no token that must be refused with 403; saves each response's
  status and body as the captures `manager-page`, `manager-state`, `manager-catalog`, `manager-results`,
  `manager-reviews`, `manager-installed`, `manager-job` and `manager-no-token`, with the token replaced before
  anything is written; writes the server's output to `manager.log` the same way; and stops the server with SIGTERM.
  It exits non-zero when a status is not the expected one. No file under the run folder holds the token, and nothing
  it prints does. A person who wants the page in a browser starts `python3 tools/skill_manager.py` themselves.
- Wait with a loop on the readiness of the server, never a fixed sleep; `start` and `probe` already wait and exit
  non-zero when a server is not ready.

## Verifying a change

Use `verify-change`. It runs the steps above for the change's base, then adds the goal and its criteria, the
`[confirmed: ...]` entries of the affected feature files, the comparison with the base and one verdict.

## Feature map

`references/features/README.md` is the index, the owned paths, and the full-sweep order. Read it first, then the
files `$V affected` lists.
