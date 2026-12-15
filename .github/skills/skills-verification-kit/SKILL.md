---
name: skills-verification-kit
description: The verification kit of this repository, a marketplace of Agent Skills plugins plus its Python tools and public page. It lists every check CI requires with its command and pass criterion, holds a feature map of the repository's areas, and ships a CLI that maps a diff to the areas and checks it touches, runs the checks, starts the public page and the Skill Manager on free ports, and captures evidence. It gives no verdict; verify-change and implement read it when they verify a change.
---

# Skills verification kit

This kit holds the repository's checks, feature map and CLI. It gives no verdict: `verify-change` runs these
checks, fixes the criteria, compares with the base and gives the verdict.

What the CLI does, so nothing here surprises you: it runs the commands of the checks table, `git`, for `start`
`tools/build_site.py` and `python3 -m http.server`, for `probe` `tools/skill_manager.py`, for `explore` a temporary
`git worktree` of `HEAD` under `.verify/explore-<area>-<seed>/` and the commands of the area's `## States` (shown and refused first when they are new or changed against `origin/main`, unless you pass `--trust`; run with a scrubbed environment), for the `tlc` row `java`
with a `tla2tools.jar` you name in `TLA2TOOLS_JAR`, and for `capture --screenshot` Playwright or a Chrome or Chromium binary
already on `PATH`. It writes only
`.verify/<run-id>/` at the repository root (git-ignored) and the build output of the commands it runs. It starts
servers bound to 127.0.0.1 on a free port. It reaches no network and installs nothing. It never runs an eval and
never calls a Skill Manager POST endpoint. The Skill Manager's token is held in the CLI's memory only: it is never
written to a file and never printed. Run the CLI; you do not need to read it.

## When not to use this

- Judging a change against its goal or giving a verdict: use `verify-change`.
- Writing unit tests: use `write-tests` from the `testing` plugin.
- Rebuilding or updating this kit: use `setup-verification` from the `verification` plugin.
- Running a real eval: only with the user's agreement, see Rules.

## Rules

- Always run `$V stop`, also after a failed step, so no server outlives its run.
- Run no real eval, and never without the user's agreement for that run and a cost ceiling they named. Pass the
  ceiling to the runner explicitly; its default is never relied on. `check` has no eval row and starts none.
- Drive no Skill Manager POST endpoint (`/api/install`, `/api/run`, `/api/review`, `/api/answer`, `/api/stop`):
  they change host configuration, spend money or write results.
- Never write the manager's token to a file or to output, and never ask for it. Drive the manager only with
  `$V probe manager`, which keeps the token in memory and removes it from everything it saves.
- Do not fix a suspected bug while using the kit. Report it.

## Checks

CI is the gate: `.github/workflows/validate.yml` runs every `validate` step once per Python version of its matrix
and every `site` step once per Node version, and the `verify` job passes only when both jobs do. The table mirrors
those steps one row per version, then adds the checks `AGENTS.md` and `CONTRIBUTING.md` require that CI does not
run itself. `tests/test_verification_kit.py` fails when a CI command or matrix version has no row, and when a row's
command is gone from CI and no written rule names it, so update this table in the same change as CI.

A row is read as follows. The `Required` cell cites its source: `CI <job>: <step name>` or `rule <file>: <note>`.
A missing tool (a Python version, Node, PlantUML, Sphinx, `ssh-keygen`, a browser) makes a row `not run`, never
`passed`. A row whose command calls `python3.12` is `not run` where that interpreter is missing; a row named `...-node18`
needs Node 18. A `presence` row checks that a tool CI installs is there, and is `not run` without it, so a machine
without Sphinx never reports all green. `$VERIFY_RUN` is the current run's folder. The `tlc` row model-checks `specs/HandoffProtocol.tla` with a
`tla2tools.jar` you already have: set `TLA2TOOLS_JAR` to it. The CLI never downloads it, and the row is `not run`
without `java` or with a jar whose SHA-256 is not the pinned one (the one CI checks).

| Check | Kind | Command | Applies when | Required | Passes when |
| ----- | ---- | ------- | ------------ | -------- | ----------- |
| plantuml | presence | `plantuml -version` | always | yes (CI validate: PlantUML, so Diagram as Code rendering is exercised) | exit 0 |
| sphinx | presence | `sphinx-build --version && python3 -c "import myst_parser, sphinxcontrib.plantuml"` | always | yes (CI validate: Sphinx and MyST, so the build harness is actually exercised) | exit 0 |
| pptx-py312 | presence | `python3.12 -c "import pptx, PIL, defusedxml"` | always | yes (CI validate: python-pptx, Pillow and defusedxml, the named file-format requirement) | exit 0 |
| pptx-py313 | presence | `python3.13 -c "import pptx, PIL, defusedxml"` | always | yes (CI validate: python-pptx, Pillow and defusedxml, the named file-format requirement) | exit 0 |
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
| pages-site | build | `python3.12 tools/build_site.py --out "$VERIFY_RUN/pages-site-$$"` | always | yes (CI pages_site: Assemble the site) | exit 0 |
| tlc | static analysis | `cd .github/skills/skills-verification-kit/specs && java -cp "$TLA2TOOLS_JAR" tlc2.TLC -metadir "$VERIFY_RUN/tlc-states" -config HandoffProtocol.cfg HandoffProtocol && java -cp "$TLA2TOOLS_JAR" tlc2.TLC -metadir "$VERIFY_RUN/tlc-states" -config HandoffProtocolMutant.cfg HandoffProtocol 2>&1 \| grep "Invariant PullRequestOnlyAfterReviewPassed is violated" && java -cp "$TLA2TOOLS_JAR" tlc2.TLC -metadir "$VERIFY_RUN/tlc-states" -config HandoffProtocolLatePushMutant.cfg HandoffProtocol 2>&1 \| grep "Invariant PlannerNeverPushesAfterApproval is violated"` | `.github/skills/skills-verification-kit/specs/**`, `plugins/reasoning/skills/coder-handoff/SKILL.md` | yes (CI handoff_spec: Model check the hand-off protocol) | exit 0: the model has no error, one mutant violates `PullRequestOnlyAfterReviewPassed` and the other violates `PlannerNeverPushesAfterApproval`; `not run` without `java` or without `TLA2TOOLS_JAR` naming tla2tools.jar v1.7.4 (SHA-256 `936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88`) |
| catalog-fresh | static analysis | `python3 tools/build_catalog.py --check` | always | yes (rule CONTRIBUTING.md: the catalog and the public page) | exit 0; `catalog.json` is up to date |
| archive-check | static analysis | `python3 tools/archive_eval_results.py --check` | always | yes (rule CONTRIBUTING.md: keep a run in the repository) | exit 0 |

Kinds with no tool: there is no lint or type-check step in CI or in the written rules, so none is listed. The
quality gates are the structural validator, the drift checks and the tests above.

Time: each `tests-*` row takes 2 to 4 minutes (3.7 on the machine of the first trial run, which also took 8 minutes
for a full `check`). CI runs every test on every pull request, so `check --affected` still selects them; use
`check <row>...` for a quick loop. The skipped tests and their reasons are written to `.verify/<run-id>/<row>.skips`.
`check --quick` runs the table without the second leg of each pair, every row named `*-py313` and `site-tests-node18`,
which drops about half of a full run; those rows show `skipped (quick)`, never count as passed or failed, and the
run ends with `quick run: <n> row(s) skipped; this is not the CI parity run`. `--quick` combines with `--affected`
and is refused (exit 2) with row names. It is for the inner loop only: a verdict uses `check` or `check --affected`,
never `--quick`.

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

## Commands

Run everything from the repository root, with `V=.github/skills/skills-verification-kit/scripts/verify`. Each
command acts on the git repository of the current directory, so the same CLI runs in a temporary worktree.

| Command | Does |
| ------- | ---- |
| `$V doctor` | Starts a run, records the tree fingerprint, prints the missing tools and whether this table still matches CI. |
| `$V affected <base>` | Lists the feature files of the areas the change touches, including areas reached `via` shared code, then `unmapped:` paths, then the checks that apply. |
| `$V check [<row>...] [--affected <base>] [--quick]` | Runs the selected rows, or every row, each ending `passed`, `failed`, `not applicable` or `not run`. `--quick` leaves out the `*-py313` rows and `site-tests-node18` (`skipped (quick)`), ends with `quick run: <n> row(s) skipped; this is not the CI parity run`, and is refused with row names. Never the basis of a verdict. |
| `$V start site`, `$V url site`, `$V stop` | Builds and serves the public page on a free port, prints its URL, ends only what this run started. |
| `$V probe manager` | Starts the Skill Manager, makes the read-only requests, saves them without the token and stops it. |
| `$V capture <label> -- <command>` | Saves a command's output, exit code, fingerprint and time under `.verify/<run-id>/<label>.*`. |
| `$V explore <area> [--steps N] [--seed S] [--include-observed] [--base REF] [--trust] [--replace]` | Before running anything, compares the area's `Setup:`, `Teardown:` and every `Drive` and `Check` with the same feature file on the base (`origin/main`, or `--base`; a base without that file or area makes every command new); prints each new or changed command and exits 2 without running anything unless `--trust` is given. Runs the commands with a scrubbed environment: only `PATH`, `HOME`, `LANG`, `LC_*`, `TERM`, `TMPDIR`, `V`, `EXPLORE_DIR` and the kit's own variables (`VERIFY_*`, `TLA2TOOLS_JAR`), never tokens or keys. A `[*]` end state stops the walk. Walks the area's `## States` at random in a temporary worktree of `HEAD`: `Setup:`, then `Drive` and `Check` per step, always `Teardown:`. Stops at the first failed `Check`; prints the seed, the steps taken and the command that replays the walk. Exits non-zero when a `[confirmed: ...]` transition fails. Writes only `.verify/explore-<area>-<seed>/`; if that folder exists it refuses and names it, unless `--replace` is given (the printed replay line carries `--replace`, never `--trust`). |
| `$V report` | Prints the current run's captures. |
| `$V clean [--keep <n>] [--yes]` | Lists old runs; deletes them only with `--yes`, after the user agrees to the list. |

## Driving it

- The site: `$V start site` runs `python3 tools/build_site.py --out .verify/<run-id>/site` and serves that folder
  with `python3 -m http.server --bind 127.0.0.1 0`. `$V url site` prints the URL. Drive it with
  `$V capture <label> -- curl -sf '{url:site}/index.html'`; the CLI fills `{url:site}` in. A screenshot,
  `$V capture <label> --screenshot '{url:site}/index.html'`, uses Playwright where `node -e "require('playwright')"`
  succeeds, otherwise a `google-chrome`, `chromium` or `chromium-browser` binary on `PATH` run headless; with
  neither it is `not run` with that reason (exit 3). No video: `no video: this repository has no e2e tool that
  records it`.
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

## Feature map

`references/features/README.md` is the index, the owned paths, and the full-sweep order. Read it first, then the
files `$V affected` lists.
