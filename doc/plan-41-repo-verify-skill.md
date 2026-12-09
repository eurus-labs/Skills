# Plan 41 — A verification skill for this repository

Status: implemented
Date: 2026-12-08
Branch: `feat/verification-repo-verify-skill`
Baseline: `main` at `49cb391db785406979622aff170d287290ec8350`
Target: `.github/skills/verify-skills/` (new), `tests/test_verify_skills.py` (new), `.gitignore`, `AGENTS.md`

## Goal

Before this plan, an agent verified a change here by remembering a list of commands. That list was never written
in one place: CI runs some checks, `AGENTS.md` and `CONTRIBUTING.md` name others. Nothing reported a skipped test or
a missing tool as anything but green.

After this plan, the repository has a project-local verification skill, `verify-skills`, built to the contract of
the `setup-verification` skill (verification plugin). It contains:
- every check CI requires, with its command and pass criterion;
- a feature map of the repository's areas;
- a CLI that maps a diff to the areas and checks it touches, runs those checks, and saves evidence.

`verify-change` and `implement` pick the skill up when they verify a change. The user chose this on 2026-12-08, after
asking whether the planning session runs verification before opening a PR.

## Decisions

1. **Build the skill by following `setup-verification`.** Follow its hard rules, output format, CLI contract and
   steps, except where a Decision below overrides one.
   - The skill folder is `.github/skills/verify-skills/`. No folder from that skill's list (`.github/skills/`,
     `.claude/skills/`, `.agents/skills/`) is tracked on `main`, so its default applies.
   - The CLI is `.github/skills/verify-skills/scripts/verify`. It is a standard-library Python script with a
     `#!/usr/bin/env python3` line and the executable bit set. The repository's scripts are stdlib Python, so this
     follows them (`.github/instructions/domain/scripts.instructions.md`).
   - Rejected: POSIX `sh`. Parsing the Markdown checks table and the CI YAML is safer in Python, and the tests below
     need to import the script.
2. **Scope: four surfaces, chosen by the user on 2026-12-08.**
   1. The CI checks and the tools in `tools/`.
   2. The public page `site/`.
   3. The Skill Manager (`tools/skill_manager.py`), read-only.
   4. Real eval runs, documented but never run without the user's agreement.

   Decisions 5 to 7 set how each surface is driven.
3. **The checks table mirrors CI exactly, and a test enforces it.**
   - Every `run:` step of the `validate` and `site` jobs in `.github/workflows/validate.yml` gets a row, as does the
     `build` job of `.github/workflows/pages.yml`. The commands are the ones CI uses. Every row is required (the
     `verify` job gates on them), except where CI itself does not gate a row.
   - There is one row per Python version in the `validate` matrix and one per Node version in the `site` matrix.
     Each row calls that interpreter by name (`python3.13`, `python3.12`; for Node, `node` when its major version
     matches, otherwise the row is `not run`). A missing interpreter makes its row `not run`.
   - The three tools CI installs for the tests get their own required rows: PlantUML, Sphinx with MyST, and
     python-pptx with Pillow. Each row checks that the tool is present (`plantuml -version`, `sphinx-build --version`,
     `python3 -c "import pptx, PIL"`). Without the tool, that row is `not run`, so a machine without Sphinx can never
     report all-green. Changed after review (requested on 2026-12-09): the Sphinx row also runs
     `python3 -c "import myst_parser, sphinxcontrib.plantuml"`, and the mirror test holds every package a CI `pip install`
     line names to a presence row that checks it, and every package a presence row checks to a CI install.
   - The `tests` rows report the number of skipped tests and their reasons beside `passed`. On `main` at the
     Baseline, on this machine, 17 tests skip:
     - 9 for no `ssh-keygen`;
     - 5 for no `sphinx-build`;
     - 3 for no Sphinx or docutils.
   - `ssh-keygen` gets a required presence row too, because `tests/test_approvals.py` needs it to sign approvals.
   - The rows also include the checks `AGENTS.md` and `CONTRIBUTING.md` require that CI does not run itself:
     - `python3 tools/build_catalog.py --check`;
     - `python3 tools/archive_eval_results.py --check`.

     Their `Required` column cites the rule that makes them required.
   - Enforcing the mirror:
     - `tests/test_verify_skills.py` reads both workflow files and fails when a `run:` command or a matrix version
       has no row.
     - It also fails when a row's command is gone from CI and no written rule names it.
     - So when plan 40 adds Python 3.12 to CI, this test fails until the table gains the row. That is the defence
       against the skill going stale.
   - Rejected: a hand-kept table with no test. The user predicted the skill would go stale fast. Plan 40 is about to
     change the matrix and add tools, so it would go stale on day one.
4. **Feature areas.** The coder groups areas from the survey, under `setup-verification` step 4. Each area
   lists the paths it `owns:`, plus the shared code it `uses:`. At least these areas exist:
   - **marketplace structure:** manifests, `validate.py`, and the plugin layout rules.
   - **shared materialization:** `shared/`, `materialize.py`, `shared/materialization.json`.
   - **catalog and site:** `build_catalog.py`, `catalog.json`, `site/`, `build_site.py`.
   - **evals:**
     - every plugin's `evals/`;
     - `check_eval_definitions.py`, `run_eval.py`, `archive_eval_results.py` and `build_eval_board.py`;
     - `tools/eval_schemas/`.
   - **Skill Manager:** `skill_manager.py`.
   - **One area per installable plugin:** its `plugins/<plugin>/**`, the `tests/test_*.py` that exercise its scripts,
     and the fixtures it uses.

   Coverage rules:
   - Every tracked path belongs to at least one area through `owns:` or `uses:`.
   - The exceptions are listed by name in `references/features/README.md` as intentionally unmapped: `doc/plan-*.md`,
     `CHANGELOG.md` and the licence. `verify affected` reports anything else as `unmapped:`.
   - Each test file is mapped to the area whose code it exercises. The coder finds that from the test's imports and
     the paths it runs, not from its name.
5. **`site/` is driven through its own builder and a local static server.**
   - `verify start site` runs `python3 tools/build_site.py --out .verify/<run-id>/site`.
   - It then serves that folder with `python3 -m http.server --bind 127.0.0.1 0 --directory …` and records the PID,
     the port the server printed, and the URL in the run folder.
   - `verify capture --screenshot <url>` uses Playwright only when `node -e "require('playwright')"` succeeds on the
     machine. Otherwise the screenshot is `not run`, with that reason.
   - The repository adds no browser dependency and installs nothing.
   - Rejected: requiring a browser. CI has none for `site/`, and `node --test site/test/` already loads the page's
     scripts without one.
6. **The Skill Manager is driven read-only, against an empty host configuration.** Changed by the user on 2026-12-09
   after hand-off: the token never reaches a file or stdout, because `safety.instructions.md` forbids writing tokens
   to any file. This replaces the earlier `start manager`, `url manager`, `manager.token` and `{token:manager}`.
   - One command, `verify probe manager`, does everything in one process. It starts
     `python3 tools/skill_manager.py --port 0 --no-open` with `HOME` set to `.verify/<run-id>/home`, so any plugin
     listing it runs reads an empty configuration, never the user's own.
   - It reads the URL and token the server prints (`Skill manager: http://127.0.0.1:<port>/?token=...`) from the
     child's stdout through a pipe. The token stays in memory. The raw stdout is never written to a file: each line is
     redacted before it is written to `manager.log`.
   - It makes only these read-only GETs, and saves each response's status and body as a capture in the run folder,
     with the token replaced before anything is written:
     - `GET /`;
     - `GET /api/state`, `/api/catalog`, `/api/results`, `/api/reviews`, `/api/installed` and `/api/job`, with the
       `X-Board-Token` header;
     - one failure path: a request without the token, which must be refused with 403.
   - It stops the manager with SIGTERM, which the manager handles like Ctrl+C.
   - There is no `manager.token` file, no `start manager`, no `url manager` and no `--with-token`. `start site`,
     `url site` and `stop` remain for the site.
   - `POST /api/install`, `/api/run`, `/api/review`, `/api/answer` and `/api/stop` are documented as never driven by
     the verify skill, because they change host configuration, spend money or write results.
7. **Real evals are documented, never run by the CLI or the coder.**
   - The evals feature file gives the command:

     ```sh
     python3 tools/run_eval.py plugins/<plugin> --host claude \
       --case <case> --model haiku --arms with --runs 1 --max-cost-usd <ceiling>
     ```
   - `--max-cost-usd` is always given explicitly. The tool's default is 2.0, and that default is never relied on.
   - The skill's rules forbid running it without the user's agreement for that run and a ceiling they named.
   - `verify check` has no eval row and never starts an eval.
   - Gotchas the file records:
     - results land in `plugins/<plugin>/evals/results/`, which is git-ignored;
     - only `tools/archive_eval_results.py` writes `evals/archive/`;
     - the LLM judge sees tool calls truncated, so a judge saying "the command was not run" is checked against the
       transcript JSONL before it is believed.
8. **Behaviour the code cannot settle is not asked mid-implementation.** The coder has no channel to the user.
   - Under `setup-verification` hard rule 2, it tags behaviour `[observed]` or `[confirmed: test …]`, and lists
     suspected bugs and open questions in the feature files.
   - It lists them again in its final report. It never fixes a suspected bug in this plan.
   - The planning session takes that list to the user at review.
   - Rejected: the coder guessing an answer and tagging it confirmed. That is exactly the "a bug recorded as correct"
     failure the user predicted.
9. **Runs are isolated.**
   - Every server binds port 0, and all data lives under `.verify/<run-id>/`.
   - `## Isolation` says runs of different changes may overlap.
   - The trial run proves it: a second `start site` from a temporary worktree while the first one is up.
   - If the survey finds a test or tool that writes a fixed path outside a temp folder, `## Isolation` names it, and
     runs must not overlap for that check.
10. **Outside the skill folder, exactly four changes.**
    - `.gitignore` gains `/.verify/`.
    - `AGENTS.md` gains one bullet under "Validate and Report": "Before reporting a change done, follow
      `.github/skills/verify-skills/SKILL.md`; it lists every required check." The file stays under 120 lines.
    - `tests/test_verify_skills.py` is added (Decision 11).
    - `CHANGELOG.md` gets one line under its unreleased section.

    The user agreed to the first two on 2026-12-08. The test is required by `AGENTS.md` ("cover failure cases").
    The changelog line follows the repository's practice for every plan.
11. **`tests/test_verify_skills.py` covers the CLI's contract**, with stdlib `unittest`, temporary git repositories
    and no network:
    - a checks-table row whose command contains `\|` survives parsing;
    - the CI mirror (Decision 3), including a synthetic workflow with an extra matrix version that must fail;
    - `affected` reports an owning area, an area reached `via` shared code, and an `unmapped:` path;
    - `capture` marks a capture stale after the tree changes;
    - `clean` deletes nothing without `--yes`, and refuses while a run it would delete has a recorded live PID;
    - `check` exits non-zero when a selected required row is `not run`;
    - every feature file has exactly the seven sections, and the index lists every feature file.
12. **Nothing in the skill names this repository's owner, its people, or outside reviewers.** Plan 40 exports an
    internal copy and fails on those terms. Paths and commands are written so that the export needs no new mapping.
    For example, a test file whose name holds a forbidden term is matched by a glob, not named.
13. **Sequencing with plan 40.**
    - Hand-off waits until plan 40 is merged.
    - The coder then rebases this branch onto the latest `main` before starting. The checks table therefore reflects
      plan 40's Python 3.12 row and any check it adds.
    - If plan 40 is not merged when the user approves this plan, the coder builds against `main` as it stands. The CI
      mirror test then forces the update when plan 40 lands.

## Scope

In:

- `.github/skills/verify-skills/` holds:
  - `SKILL.md`;
  - `scripts/verify`, with the subcommands `doctor`, `start [site]`, `url [site]`, `probe manager`, `stop`,
    `affected`, `check`, `capture`, `report` and `clean`;
  - `references/features/README.md` and one file per area.
- `tests/test_verify_skills.py`.
- One line in `.gitignore`, one bullet in `AGENTS.md`, one line in `CHANGELOG.md`.

Out:

- Any change to `tools/`, `site/`, `plugins/`, `shared/` or the CI workflows. Suspected bugs are reported, not
  fixed.
- Running a real eval, or driving any Skill Manager POST endpoint.
- The verification plugin's own skills.
- Making the GitHub-side review checks on a pull request run locally.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `.github/workflows/validate.yml` (jobs `validate`, `site`, `verify`) | Keep; source of the checks table |
| `.github/workflows/pages.yml` (job `build`) | Keep; source of the site build row |
| `tools/build_site.py --out <dir>` | Keep; wrapped by `verify start site` |
| `tools/skill_manager.py --port 0 --no-open`; prints `Skill manager: <url with token>`; handles SIGTERM | Keep; wrapped by `verify probe manager` |
| `tools/run_eval.py … --max-cost-usd` | Keep; documented only |
| `tests/test_*.py` (78 files, 117 s on this machine; 17 skips at the Baseline as listed in Decision 3) | Keep; run by the `tests` rows |
| `.gitignore` (already ignores `plugins/*/evals/results/`) | Add `/.verify/` |
| `AGENTS.md` (116 lines) | Add one bullet |

On the Baseline, every CI command passed on this machine under Python 3.13, apart from the skips. There are no
known failures to record yet; the coder records whatever its own run finds.

## Tech stack and constraints

Default: stdlib Python, no new dependency, no install, no network. The one exception is the optional Playwright
screenshot (Decision 5), which is used only if it is already present.

## Acceptance criteria

Run from the repository root, with `V=.github/skills/verify-skills/scripts/verify`.

- [ ] The CLI's own tests pass, including their failure cases — `python3 tests/test_verify_skills.py`.
- [ ] Every row of `## Checks` is printed, required rows that cannot run here are `not run` with the reason, and the
  exit code is non-zero on a machine without Sphinx — `$V doctor && $V check; echo "exit $?"`.
- [ ] The CI mirror fails on drift:
  - Remove one Python version's row in a scratch copy of the table; `python3 tests/test_verify_skills.py` must fail.
  - Restore the row and run it again; it must pass.
- [ ] `affected` lists the owning areas, the `via` areas and `unmapped:` paths — `$V affected HEAD~5`.
- [ ] Two site runs overlap without clashing:
  - `$V start site` here, plus `$V start site` from a temporary worktree.
  - `$V url site` prints two different ports, and both serve `index.html` (`curl -sf`).
  - `$V stop` in each, then nothing is listening on either port.
- [ ] The manager refuses a request with no token, and answers with the token — `$V probe manager`; the captures
  `manager-no-token` (403) and `manager-state` (200) are in `$V report`.
- [ ] After the probe, no file under the run folder contains the token and the probe printed nothing containing it
  (a test asserts it).
- [ ] `$V report` lists every capture of the run, and `$V clean` without `--yes` deletes nothing.
- [ ] No outside names in the skill:
  `grep -rniE 'eurus|Eurus7895|56497078|codex|codeql' .github/skills/verify-skills` prints nothing.
- [ ] The repository's required checks pass under every Python version in the CI matrix that is installed here:
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/check_eval_definitions.py`
  - `python3 tools/build_catalog.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - `for t in tests/test_*.py; do python3 "$t" || break; done`
  - `node --test site/test/`
- [ ] The coder's final report uses the "Report to the user" format of `setup-verification`. It lists every
  suspected bug and open question in the feature files (Decision 8), and marks each command trial-run or not.

## Risks

| Risk | How it is handled |
| --- | --- |
| The skill goes stale as CI changes (user's prediction) | The CI mirror test (Decisions 3 and 11) fails on any added or removed CI command or matrix version |
| Bugs are recorded as correct behaviour (user's prediction) | Only `[confirmed: …]` entries are pass criteria. A test is confirmation only if it agrees with the target. Doubts go to Suspected bugs or Open questions for the user (Decision 8) |
| False green from missing Sphinx, PlantUML, ssh-keygen or a browser (user's prediction) | Presence rows are required and `not run` when the tool is missing. Skips are printed beside `passed`. `check` exits non-zero (Decision 3) |
| Overlapping runs clash (user's prediction) | Port 0 and per-run folders, proven by the two-run trial. Fixed-path writers are named under `## Isolation` (Decision 9) |
| The manager touches the user's real plugin configuration | `HOME` points at the run folder, and POST endpoints are never driven (Decision 6) |
| The manager token leaks into evidence | It is held in memory only, redacted before any write, and a test searches the run folder for it (Decision 6) |
| An eval run spends money unasked | No eval row in `check`. The command needs an explicit ceiling, and the skill's rules require the user's agreement (Decision 7) |
| A conflict with plan 40 on `AGENTS.md` or `.gitignore` | Hand-off after plan 40 merges, with a rebase first (Decision 13) |
| The full test suite takes about 2 minutes per Python version | `check --affected` still runs the `tests` rows, because CI runs all of them. The time is stated in `SKILL.md` |

## Open questions

None for the coder before starting. Behaviour questions found during the survey are collected, not asked
(Decision 8).
