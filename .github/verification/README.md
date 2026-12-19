# Skills verification harness

This harness holds the repository's verification manifest, executable feature probes, spec oracle, and CLI. It is not
an Agent Skill and gives no verdict: `verify` (in the `verification` plugin) runs these checks and probes, fixes
criteria, compares with the base when verifying a change, and gives the verdict.

What the CLI does: `check` runs the commands declared in `manifest.json`, `run` executes the area probes in
`probes/registry.py`, `affected` maps a diff to areas and checks, `start` builds and serves `site/` on `127.0.0.1` on
an ephemeral port, `probe` drives `tools/skill_manager.py` read-only with its token kept in memory only, `capture`
records command output or screenshots (via Playwright or headless Chrome/Chromium on `PATH`), and `explore` walks an
area's `## States` in a temporary `git worktree` of `HEAD` under `.verify/explore-<area>-<seed>/` with a scrubbed
environment (refusing new or changed commands against `origin/main` unless `--trust` is passed). It writes captures to
`.verify/` at the repository root (git-ignored) and build outputs of the commands it runs (`run internal-export`
creates and deletes a temporary export folder in the system temp directory outside the repository, as
`tools/export_internal.py` requires). It reaches no network, installs nothing, never runs an eval, and never calls a
Skill Manager POST endpoint.

## Rules

- Always run `$V stop`, also after a failed step, so no server outlives its run.
- Run no real eval, and never without the user's agreement for that run and a named cost ceiling passed explicitly via
  `--max-cost-usd`; `check` and `run` start none.
- Drive no Skill Manager POST endpoint (`/api/install`, `/api/run`, `/api/review`, `/api/answer`, `/api/stop`): they
  change host configuration, spend money, or write results.
- Never write the Skill Manager's token to a file or output, and never ask for it. Drive it only via `$V probe manager`
  or `$V run skill-manager`.
- Do not fix a suspected bug while using the harness. Report it.

## Checks

Declared in `manifest.json` (`checks[]`), mirroring `.github/workflows/validate.yml` (`validate`, `site`, `pages_site`,
`handoff_spec`) plus rules in `AGENTS.md`, `CONTRIBUTING.md`, and `tests/test_approvals.py`. Run `$V checks` to print
the full table, `$V doctor` to verify the CI mirror and local tool availability, and `$V check` (or `$V check --quick`
during the inner loop, never for a verdict) to execute them.

`tests/test_verification_kit.py` fails on any drift between `manifest.json` and `.github/workflows/validate.yml` or the
written rules, so update `manifest.json` in the same change as CI. Kinds with no tool: there is no lint or type-check
step in CI or in the written rules, so none is listed.

## Known failures

| Check | On | Finding |
| ----- | -- | ------- |
| — | `main` at `a1fa803` | No check failed under Python 3.12 or 3.13 on CI. Rows whose tool is absent locally (`python3.13`, `plantuml`, `sphinx`, `pptx-*`, `site-tests-node18`, `tlc`) report `not run` with the missing tool, which is not a failure. |

Recorded, not accepted: a check that fails still fails. Only a written repository policy accepts a failure; cite it here.

## Isolation

Each run gets its own folder under `.verify/<run-id>/`, every started server binds `127.0.0.1` port `0`, and `start site`
builds into the run folder, so runs of different changes in separate checkouts or worktrees may overlap.

Runs must not overlap inside one checkout: `tests/test_skill_manager.py` and `tests/test_run_eval.py` snapshot
`plugins/*/evals/results/` at import (`tests/results_guard.py`) and fail if another process writes there mid-run.
`tools/build_eval_board.py` without `--out` writes `eval-board.html` at the repository root, and `tools/run_eval.py`
and `tools/archive_eval_results.py` write under `plugins/*/evals/`. Never start two `check` or `run` invocations at once
in the same checkout.

## Commands

Run everything from the repository root, with `V=.github/verification/verify`. Every command acts on the git repository
of the current directory, so the same CLI runs inside a temporary worktree.

| Command | Does |
| ------- | ---- |
| `$V doctor` | Starts a run, writes `.verify/<run-id>/fingerprint`, checks tools and `manifest.json` CI mirror. |
| `$V checks` | Prints every check defined in `manifest.json` with kind, applies-when, required source, and pass criterion. |
| `$V affected [<base> \| <a>..<b>]` | Maps changed paths (including untracked files) to areas (`owns` and `via`), `unmapped:` paths, and matching checks. |
| `$V check [<row>...] [--affected [<base>]] [--quick]` | Runs selected or all checks via `capture`, printing every row (`passed`, `failed`, `not applicable`, `not run`, `not requested`, `skipped (quick)`). `--quick` drops `*-py313` and `site-tests-node18` and never counts for a verdict. |
| `$V run [<area>...] [--affected [<base>]]` | Runs executable probes in `probes/registry.py` for the named areas, `--affected` areas, or all areas; prints one line per area and cleans up any started server. |
| `$V start site`, `$V url site`, `$V stop` | Builds and serves `site/` on a free port, prints its URL, stops only what this run started. |
| `$V probe manager` | Starts `tools/skill_manager.py`, runs read-only GETs + missing-token 403, redacts the token, and stops it. |
| `$V capture <label> -- <command>` | Saves stdout, stderr, exit code, and tree fingerprint under `.verify/<run-id>/<label>.*`; supports `--screenshot <url>`. |
| `$V explore <area> [--steps N] [--seed S] [--include-observed] [--base REF] [--trust] [--replace]` | Seeded random walk over an area's `## States` in a scrubbed environment (`--trust` required for new/changed commands vs base). |
| `$V report` | Lists the current run's captures and whether each is stale. |
| `$V clean [--keep <n>] [--yes]` | Lists old runs and walks; deletes them only with `--yes`, which an agent passes only after the user agrees to the list. |

## Driving it

- Prefer `$V run [<area>...] [--affected <base>]` for automated feature checks (`catalog-and-site`, `skill-manager`,
  `marketplace-structure`, `shared-materialization`, `evals`, `ci-and-rules`, `internal-export`,
  `verification-harness`, and all `plugin-*` areas).
- Screenshots: `$V capture <label> --screenshot '{url:site}/index.html'` uses Playwright when available, else headless
  `google-chrome`/`chromium`/`chromium-browser` on `PATH`, else reports `not run` (exit 3). No video:
  `no video: this repository has no e2e tool that records it`.

## Feature map

`manifest.json` holds the machine-readable check definitions and `owns`/`uses` globs for all 18 areas;
`features/README.md` holds baseline preconditions, full-sweep order, and the spec-oracle entry contract; `features/<area>.md`
holds `[confirmed: …]` / `[observed]` expected behaviors, suspected bugs, open questions, gotchas, and optional
`## States`.
