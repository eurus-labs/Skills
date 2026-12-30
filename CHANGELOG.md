# Changelog

All notable changes to this marketplace. Each plugin also carries its own `version` in its
`plugin.json`; the release number below is the marketplace's `metadata.version`.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- **New `discovery` skills (`define-metrics`, `empirical-check`)**: `define-metrics` fixes Level 1/2/3 real-world success metrics, baselines, excluded vanity metrics, and an explicit kill or pivot bar before building; `empirical-check` runs the cheapest falsifiable pre-build probe (< 2 hours) against project principles and goals and returns `Go`, `Pivot`, or `Kill`.

- **Standalone `odd` plugin (`odd` 0.1.0)**: adds the `odd` skill for lightweight Outcome-Driven Development —
  inspect current state, clarify intent, observable output, must-fail cases, code-grounded constraints, and proof
  bar in at most one 5-question round, build freely within those limits, and verify every criterion with executable
  evidence. Kept separate from `development/implement` and `living-process` so each workflow triggers cleanly.

### Changed

- **Restore the canonical model-choice table and normal ODD intake** (`build` 1.1.0): sync the role-based model
  table from LivingProcess, keep compatibility with legacy vendor-column tables in the contract tests, and add
  one bounded five-question outcome interview to `implement` when the request is underspecified. Explicit `odd`
  requests use that skill instead; never run both. No model-tier policy is embedded in either build workflow.

- **Deferred, not implemented:** [Plan 66 check-budget proposal](https://github.com/eurus-labs/Skills/blob/f115a9a39a9420cd9744e47a4dd6330770f9cf9e/doc/plan-66-living-process-check-budgets.md)
  is retained as historical design evidence at its immutable source revision; its sealed cards remain there.
  No Clerk budget, retry behavior, configuration, gate, or historical record changes are included.

- **BREAKING: Consolidated 11 plugins into 6 lifecycle plugins (marketplace `1.0.0`)**: replaced fragmented install names with lifecycle groups (`discovery` `1.0.0`, `build` `1.0.0`, `verify` `1.0.0`, `govern` `1.0.0`, `docs` `2.0.0`, `skill-authoring` `0.2.3`). Reinstall using the new plugin names below.

  | Former plugin(s) | New plugin |
  | --- | --- |
  | `planning`, `reasoning` | `discovery` (plus new `define-metrics`, `empirical-check`) |
  | `odd`, `development` | `build` |
  | `testing`, `review`, `verification` | `verify` |
  | `living-process` | `govern` |
  | `docs`, `presentation` | `docs` |
  | `skill-authoring` | `skill-authoring` (unchanged) |

- **A dropped verdict cannot hide, a person's no counts, and the judges use the gate's Clerk** (plan 60;
  `living-process` 0.8.0, Clerk 0.6.2): a person's `reject` or `veto` in a verdict file on the frozen version of a card
  now holds that card, whatever the other verdict files say, until a new version of the card or the owner's approving
  review of the head commit. When the settings name `gates`, a new card without a grading sheet is not ready. The gate
  holds a card whose verdict file was deleted inside a merge commit, or on a side that Git's history simplification left
  out. Only a card's own verdict files count against its judged commit, so merging the base branch in does not void a
  ready card for the base's deletions of other cards' verdicts. With `--changed-since`, such a card is gated also
  when nothing else of it differs, and every dropped file is named. A verdict file in a folder below a card's folder
  cannot be used and needs the owner's review; one directly in `.livingprocess/verdicts/` belongs to no card and the
  gate is not ready while a change adds or changes it. Give `--base` and `--changed-since` the current commit of the
  base branch. `judge-plan`, `judge-change` and `write-task-card` run
  the repository's `.livingprocess/bin/clerk.py` when it has one, and ask for `setup_repo.py --update` when that Clerk
  does not know a command. This repository's tests accept every setting the Clerk accepts, so the owner can turn on
  `enforce`, and still require the four `owner_only` paths. Sheets sealed by Clerk 0.6.0 and 0.6.1 stay valid.

- **One command copies the model table** (plan 63; `living-process` 0.7.2, Clerk 0.6.1):
  `setup_repo.py --root <repo> --model-table <file>` copies a local file to `.livingprocess/model-choice.md` and
  changes nothing else in the repository. With `--check` it writes nothing and exits 1 when that copy differs or is
  missing. It cannot be used with `--update`, makes no network call and opens no pull request.

- **Repairs after the review of the lighter rules** (`living-process` 0.7.1, Clerk 0.6.1, `reasoning` 0.9.1): a
  verdict of the final judge counts only when the planning session committed it, and a coder run that changes a
  card, a sheet, a lock, the config, a verdict or a record fails the review. The one fix run has one end. A note
  about a security problem, data loss or a wrong result goes into it, nobody repairs a lock and a broken one goes to
  the owner, and a small change without a card and a card with an unusable verdict file wait for the owner's review
  like the other two cases. `write-task-card` and `write-plan` agree on when a card is frozen and what follows a
  first `hold`. The specification texts and the gate's reason for a held change follow. The packet shows a carriage
  return inside a line, only regular `.json` files under `verdicts/` and `records/` are hidden from the judges,
  `undo` counts no `git` check that is not known to read the working copy and no `clerk.py expect`, takes no runner
  option for a test module, names changed product code that unittest's `-p` matches and names skipped tests, and the
  test script runs every loaded test. Run `setup_repo.py --update` to get the new Clerk; sheets sealed by Clerk
  0.6.0 stay valid.

- **Cards lock results, not steps; lighter rules; tiers instead of models** (plan 62; `living-process` 0.7.0,
  Clerk 0.6.0, `reasoning` 0.9.0): a card holds the result and the limits only, `files:` is the expected area, and a
  plan's `Approach (open)` may be left by the builder, who logs why in `.livingprocess/logs/<card>.md`. The judge of
  the change answers a new gate, `checks`, helped by `clerk.py undo`, and gets a smaller packet. Lighter rules: a
  small, low-risk change needs no card, at most two judging rounds, one fix run after the final judge, and the owner
  decides plans, money, security or data-loss risk and merges. The skills, agents and plan template name tiers and no
  model. The gate refuses the cards whose sheets an older Clerk sealed: finish open cards first, or write them again,
  and run `setup_repo.py --update` to get the new Clerk.

- **Code-first verification harness (`.github/verification/`) and `verify` skill** (plan 50; `verification` 0.5.0, `development` 0.8.0, `docs` 1.11.0, `reasoning` 0.7.1, `skill-authoring` 0.2.1):
  - BREAKING CHANGE: `setup-verification` now generates a code-first harness under `.github/verification/` (`manifest.json` with `schema_version: 1`, `verify` CLI with `checks` and `run`, `probes/registry.py`, thin `features/` specs, and `README.md` with no `SKILL.md` under `.github/skills/`) instead of a local `<app>-verification-kit` skill, and offers migration from legacy `*-verification-kit` / `verify-*` folders on update. Removed the unquoted `: ` in `setup-verification/SKILL.md` frontmatter `description:` that broke Copilot CLI YAML loading.
  - BREAKING CHANGE: `verify-change` is renamed to `verify` and supports both **change mode** and **no-diff mode** (full codebase / release / named feature area), discovering `.github/verification/` first with fallback to legacy `*-verification-kit` and `verify-*` skills. `implement` runs `.github/verification/verify` directly while coding while `verify` remains the independent verdict gate.
  - Migrated this repository's kit to `.github/verification/` (`manifest.json` for 23 checks and 17 areas, `probes/registry.py`, `.github/verification/specs/`, `.github/verification/verify` with `checks` and `run`, updated `read_feature_map.py`, CI/instructions pointers, and eval definitions with two new no-diff trigger cases).

### Added

- **`ask-owner`: short questions to the owner** (plan 58; `living-process` 0.6.0, the Clerk stays 0.5.1): the new
  `ask-owner` skill puts a question to the owner as one ask file with a problem, a context and the decision, within
  word limits. Its script has three commands: `lint` refuses an ask that is too long or incomplete, `text` makes a chat
  message of at most 15 lines and `html` writes one page without JavaScript. For a plan or a new design,
  `html --picture <steps.json>` adds an optional picture of boxes and arrows that is read step by step. Ask files and pages stay outside the
  repository, and where the status board is installed the question shows there. `run-living-process` asks through
  `ask-owner` and asks "Could a script do this?" before each step, proposing a script or skill that is created only
  after the owner agrees.
- **`living-process` grades cards and changes by a sheet fixed beforehand** (plan 57; `living-process` 0.5.0, Clerk 0.5.0):
  `clerk.py sheet --card <id>` writes the grading sheet (questions, the conditions that fail them and their points) and
  `card freeze` seals it with the card; on such a card a judge writes verdict format `/1` and the Clerk works out the
  result. The owner may set `pass_mark`, `normal_use` and `gates` in `.livingprocess/config.json`; changing one of them
  makes the gate refuse the cards sealed before. A card without a sheet keeps `/0`. New: `card lint` finds mistakes in a
  card's checks, `expect` gives ready checks and `agree` compares two judges' verdicts. Versions 0.4.0 and 0.4.1
  (plan 55: the CI gate and the safe writes) are part of this release. In a repository that is already set up, the owner
  runs `setup_repo.py --update` to get the new Clerk and workflow.
- **`validate` skill with a work map** (plan 56; `verification` 0.6.0): `validate` follows each problem of a hand-written work map to its plan, pull request and evidence (CI, and a change-judge verdict or `verify` report) and writes one HTML page that marks every link `passed`, `failed`, `not run`, `waiting (person)` or `not applicable`. The bundled `work_map.py` reads GitHub with `gh api`, GET only. New fixture `24-work-map`, six trigger cases, three near-misses and one behavior case (not run), and tests.
- **`living-process` plan judge: complete, consistent, with bounded holds** (plan 53; `living-process` 0.3.0, Clerk 0.3.0): the card gains optional header keys `plan:`, `decisions:`, `files:`, `supersedes:` and `[covers:]` on criteria; `card check` errors on an uncovered decision and, on a card with `plan:`, on a Python test check that names a module or class instead of a test (`check_granularity`). `clerk size --card` reads `files:`, `clerk packet` adds a `## Checklist` (`AC<n>`, `D:<id>`, `F:<path>` and five card-level items) and `clerk verdict check --card` refuses a verdict that skips or adds an item; `one-run` copies the Clerk's numbers. After two plan-judge holds the person may approve the plan step (`outcome: person`). `judge-plan` answers the whole checklist in one verdict with a fixed `intent` method, `run-living-process` stops after the second hold, `write-task-card` fills the new keys for a card from a plan, and `calibrate-judges` asks for `--runs 3`; `clerk calibrate` reports `consistency`. New samples `plan-8` and `plan-9` with eval cases `plan-planted-8` and `plan-clean-9` (code graders first; not run), shared `task-card.md` and `verdict.md` updated, and tests.
- **`living-process` holds task cards that are too big for one build run** (plan 52; `living-process` 0.2.0): two config keys, `one_run_max_files` (20) and `one_run_max_criteria` (8). `clerk.py card check` and `card freeze` refuse a card with more criteria than the second; `clerk.py size` prints `one_run` and says when more files are counted than the first; `clerk.py gate` adds a note (never blocking) when a card's change grew past it; `judge-plan` writes a `one-run` row and asks to split the card into cards of one story, and `write-task-card` splits before freezing. New calibration sample `plan-7` with eval case `plan-planted-7` (not run), and tests.
- **`living-process` plugin: the LivingProcess workflow in a session** (plan 51; `living-process` 0.1.0): six skills (`write-task-card`, `judge-plan`, `build-card`, `judge-change`, `run-living-process`, `calibrate-judges`) and three agents (`plan-judge`, `change-judge`, `card-coder`). A person and an agent write a task card, it is frozen with a fingerprint, an independent judge checks the card, a maker builds it, a second independent judge checks the head commit against the frozen card, and the Clerk (`shared/scripts/clerk.py`, standard library, materialized into five skills) checks that every step happened in order on the merging commit. Judges write the shared LivingProcess verdict JSON (`shared/references/livingprocess/`, copied from `b47a1e1`, with a JSON Schema). Shadow mode by default: the Clerk reports and does not block until the owner switches it on. The CI template runs the Clerk and config from the pull request's base commit on its head (`--config`), and the gate treats a change to any `.livingprocess/` file other than cards, verdicts and records as needing a person, counts only AI plan and change judges, checks the plan verdict's commit, and treats a deleted verdict as a hold. Twelve calibration samples in `fixtures/living-process/` with eval cases for `judge-plan` and `judge-change` (no real run yet) and `tests/test_living_process.py`.
- **`presentation` prepares a whole talk, with four skills and four agents** (plan 48; `presentation` 0.2.0): `plan-presentation` (brief, storylines, outline with full-sentence titles, minutes, notes and `[DATA NEEDED]`; writes `talk-plan.md` and `outline.json`), `build-deck` (duplicates the company template's own designed slides, drops the samples and fills text and notes with `fill_deck.py`, never changing the theme, masters or layouts; writes `<name>-deck.pptx`), `verify-deck` (`check_deck.py` reports `OVERFLOW`, `TOO_MANY_BULLETS`, `TOO_MANY_WORDS`, `TOO_SMALL`, `LEFTOVER`, `NO_NOTES`, `MISSING_SLIDE` and `TITLE_MISMATCH`; renders when LibreOffice is present; writes `verify-report.md`) and `validate-presentation` (judges the talk for its audience and prepares 8-12 likely questions; writes `validation-report.md` and `qa-prep.md`). The agents `presentation-orchestrator`, `presentation-planner` (Opus), `presentation-builder` (Sonnet) and `presentation-reviewer` (Opus) run the steps, with the user's OK on the outline before any slide is built. `check_pptx.py` and `slide_text.py` moved to `shared/scripts/pptx/` and are materialized into every skill that uses them; `check_pptx.py --original` gains a `changed parts:` line for theme, master and layout parts. The template scripts `add_slide.py`, `clean.py`, `thumbnail.py` and their `office/` helpers are adapted from Apache-2.0 work (`THIRD_PARTY_NOTICES.md`; the LibreOffice socket shim was left out). `defusedxml` joins python-pptx and Pillow as the named file-format requirement. New fixtures `22-company-template` and `23-flawed-deck` (fictional), 40 trigger cases, four behavior cases and `tests/test_presentation_prep.py`.
- **Agents become a plugin component** (plan 48, repository change): a plugin may ship `agents/<name>.agent.md` next to `skills/`. The format is the common subset of Claude Code and Copilot CLI (`name`, `description`, optional `model` and `skills`; no `tools`, `permissionMode`, `hooks` or `mcpServers`), `plugin.json` carries no `agents` key, and `CONTRIBUTING.md` gains "Anatomy of an agent" with the thin-agent rule (the logic stays in skills) and a 150-line budget. `plugins/_template/agents/example-agent.agent.md` is the template, and `tools/validate.py` checks every agent file and the template (`tests/test_validate_agents.py`). `catalog.json`, the public page and `tools/run_eval.py` do not show or grade agents yet.
- **`coder-handoff` picks the coder by total cost, with a verified feedback loop** (plan 45; `reasoning` 0.7.0): the plan header gains a `Coder:` line, written by `write-plan` and approved with the plan. The tier rule is gone: Sonnet (terra on GPT) is the default for every planner, Haiku (luna) only for large, mechanical, fully specified plans (six-item checklist), Opus (sol) only on the user's word. A fixed table sets each failed run's cause (`capacity`, `plan`, `environment`) and its next step: Haiku may fail 3 times before Sonnet, Sonnet 2 before the user is asked, and `plan` or `environment` stops at once. Coder and planner write the same `verify-change` report, the planner verifies every run itself, a retry carries the failing entries of that report, and no known failure (such as a check that cannot run for a missing tool) is pushed or left to CI without telling the user first. The pull request records every run in a `Coder runs` table. The hand-off TLA+ model now re-dispatches unfinished runs within one budget of 4 and stops on a `plan` or `environment` cause. One new trigger eval case.
- **One way to verify, evidence for reviewers, state charts and a model-checked hand-off** (plan 43; `verification` 0.4.0, `development` 0.7.0, `reasoning` 0.6.0, `docs` 1.10.0):
  - `verify-change` is the one way to verify a change. `setup-verification` now writes a kit named `<app>-verification-kit` that holds only what is specific to the repository (checks, feature map, CLI, no verdict, no trigger phrases); `verify-change`, `implement` and the `docs` feature-map reader look for a `*-verification-kit` folder first and a legacy `verify-*` folder second, and an update offers to rename a legacy one.
  - `verify-change` writes its report to `verification-report.md` (in the kit's `.verify/<run-id>/` folder, or a temporary directory) and gains an `## Evidence` section with state diagrams marked per transition and the screenshots taken; `coder-handoff` puts that report under `## Verification` in the pull request body, keeping the summary, tables and JSON in the body when it would pass GitHub's size limit and, right after opening the pull request, posting the left-out sections (the diagrams, the screenshot list) as a comment, or several only if one comment would also be too long. A review-fix run now sets `Status` back to `approved` in a `Status`-only commit, fixes the gaps, then makes the `Status`-only `implemented` commit.
  - State charts: a feature file may add `## States` (a Mermaid `stateDiagram-v2`, optional `Setup:` and `Teardown:`, and a transitions table with a `Drive` and a `Check` each). The kit CLI gains `explore <area> [--steps N] [--seed S] [--include-observed] [--base REF] [--trust] [--replace]`, a seeded random walk that stops at the first failed confirmed check or at the end state `[*]`, prints the command that replays it, always tears down, and writes only `.verify/explore-<area>-<seed>/` (an existing folder is refused unless `--replace` is given). Before running anything it compares the area's commands with the same file on `origin/main` (or `--base`), prints each new or changed one and refuses unless `--trust` is given; every command runs with a scrubbed environment that drops tokens and keys. `doctor` and `explore` refuse an area whose diagram and table differ, an edge to `[*]` included. This repository's first `## States` area is the CLI's own run lifecycle, driven in a temporary worktree.
  - `capture --screenshot` falls back from Playwright to a Chrome or Chromium binary on `PATH` (also when Playwright loads but takes no screenshot) and is otherwise `not run` with exit 3 and every reason; there is no video and no new dependency.
  - `setup-verification` records property-based tools (Hypothesis, fast-check, proptest, QuickCheck, jqwik) as `tests` and model checkers and provers (TLC, Apalache, Alloy, Lean, Coq, Dafny) as `static analysis`, never adding one.
  - A TLA+ model of the plan hand-off protocol (`.github/skills/skills-verification-kit/specs/`) with five invariants and two mutants that TLC must reject (an early pull request and a planner push after approval), checked in CI by a new `handoff_spec` job that the `verify` job needs (Java and `tla2tools.jar` v1.7.4, pinned by SHA-256, in CI only), a `tlc` row in the kit that is `not run` without `java` and a pinned jar, and `tests/test_handoff_spec.py` holding the model's `Status` values to `coder-handoff`, the plan template and `AGENTS.md`.
- **Internal copy kept in sync, and instruction files corrected** (plan 42): `INTERNAL.md` now guides first setup and each update through an `upstream` branch that git merges (a deleted file is deleted, the team's changes stay), installing from GitHub Enterprise with the new `marketplace_source` key, CI there, internal plugins and what an export does not carry. The instruction files lose `priority`, each says when it applies, and their layout, checks and script scope match the code.
- **`verify-skills`** (`.github/skills/verify-skills/`): this repository's own verification skill, with a checks table that mirrors CI (a test fails on drift), a feature map and the `verify` CLI.
- **Internal export** (`tools/export_internal.py`, `tools/configure.py`, `doc/internal-export.md`): writes an internal
  version of this repository from `HEAD`, with no `.git` folder, no history and no outside organization, person or
  host name. Each outside value becomes a working neutral default (`your-org-skills`, `your-org/skills`,
  `https://git.example.internal/...`, `Your Name`) set by one config key; `tools/internal_export.json` lists every
  replacement, removal and allowed outside host, and an entry that matches nothing stops the export. A scan of the
  whole export for the forbidden terms and outside hosts deletes it on any hit. The export carries `configure.py`,
  which applies `internal.config.json` only to the files its state file lists, refuses a hand-edited or ambiguous
  value, rebuilds `catalog.json` and can be run again, and `INTERNAL.md`, the guideline for the people and agents who
  keep the copy. The export is repeatable: the same commit gives the same bytes.
- **`port-repository`** (`development` 0.6.0) brings code from an outside repository into an internal one so that it
  fits the internal system and nothing in it points back at the outside project except the notices its license
  requires. It reads the license first (MIT, BSD, ISC, Apache-2.0, Zlib, 0BSD, BSL-1.0, Unlicense and CC0-1.0 go
  ahead; anything else stops and asks), removes history, authors, URLs, names, CI, deploy files, secrets, sample data
  and telemetry, and keeps copyright header lines and a `THIRD_PARTY_NOTICES.md`. **`port-skill`** (`skill-authoring`
  0.2.0) does the same for an Agent Skill or plugin brought into a marketplace, with a safety review before copying,
  the target's `CONTRIBUTING` rules, registration in the manifests, README and catalog, and eval JSON. Both bundle
  `scripts/port_scan.py` (standard library only, no network), which sorts every file into `drop`, `copy`, `edit`,
  `notice`, `secret` or `binary`, copies the clean files byte for byte, and re-checks the result; `implement` and
  `evaluate-skill` name them in their descriptions. New fixtures 19, 20 and 21 and their answer keys, and eval cases
  for both skills.
- `tools/run_eval.py`: one runner for a plugin whose evals are JSON, on Claude Code or Copilot CLI. It builds each
  workspace from the case's `situation`, runs every case with and without the plugin, saves the transcript, and grades
  the same way on both hosts: code graders by script, `llm` graders by a Haiku judge through your own Claude Code sign-in,
  and the graders `needs_human` picks queued for a person. One cost ceiling covers the agent and the judge. No plugin
  version changes.
- A Review tab in the browser Skill Manager (`GET /api/reviews`, `POST /api/review`): the evidence for each pending
  grader, a form for the person's verdict, explanation and name, and a recomputed score. A run with a pending review
  is untrusted and shows "awaiting review" on the board, and `tools/archive_eval_results.py` refuses to archive it.
- Eval cases, graders and expected results as JSON, one folder per skill (`plugins/testing/evals/<skill>/`, and `_plugin/`
  for cases no skill owns), with schemas in `tools/eval_schemas/`, the validator `tools/check_eval_definitions.py` (which
  holds `load_plugin_evals` and the `needs_human` rule), and a CI step. Only `testing` is migrated. No plugin version
  changes.
- A VS Code extension in `extensions/vscode/`: a store for every plugin (install, update, enable and uninstall for
  Copilot CLI and Claude Code, each through a terminal you confirm first), a page per plugin with its eval score,
  and, when this repository is open, the eval cases of each skill with Run, grading questions, Stop and
  transcripts. Plain JavaScript with no dependency and no build step; packaged as a `.vsix`, not published to the
  VS Code Marketplace. A new `extension` CI job runs its tests on Node 18 and 22, and `verify` needs it.
- `catalog.json`, built by `python3 tools/build_catalog.py` from the marketplace, the plugins, their eval cases
  and the archived runs, with `tools/featured.json` for the store's featured card. `--check` fails when it is out
  of date, `tests/test_build_catalog.py` runs that check, and `tools/archive_eval_results.py` rebuilds it after a
  successful archive.
- `GET /api/catalog` in `tools/skill_manager.py`: the same schema, built from `results/` and `archive/`. No plugin
  version changes.
- A public catalog page in `site/`, published to GitHub Pages by `.github/workflows/pages.yml` and assembled by
  `tools/build_site.py`: plugins, skills, eval scores per host, search, and the install commands, in the extension's
  Stone, Charcoal and Black themes. It runs the extension's own `theme.js`, `commands.js` and `catalog.js`, which now
  also load in a browser. Pages must be enabled once under Settings, Pages, Source: GitHub Actions.
- The VS Code extension shows a catalog when GitHub is blocked: `build_catalog.py` also writes
  `extensions/vscode/media/catalog.json` into the `.vsix`, and the extension shows the cached copy or that snapshot,
  whichever has the higher `marketplace.version`. `eurusSkills.catalogUrl` also takes an absolute file path or a
  `file://` URI, read under the same 1 MB limit and validation as a download.
- Install all and Remove marketplace in the VS Code sidebar and the Skill Manager's Skills tab, on both hosts. Install
  all installs the plugins the host lacks and enables the disabled ones, and skips the rest. Remove marketplace
  uninstalls every plugin the host lists from `eurus-labs`, then removes the marketplace, and stops at the first
  failure so the marketplace stays. Each asks first; Remove marketplace always does. The new command is
  `marketplace-remove`. No plugin version changes. Both are refused when the host's plugin listing could not be read.
  On Claude Code, Remove marketplace is refused, with the command to run in each project folder, while a
  `eurus-labs` plugin is installed at project or local scope: `uninstall` fails for it and the runner does not edit
  a project's settings. In the Skill Manager the page re-reads what is installed before it confirms and sends the
  steps it showed; the server runs them only if they equal the steps it computes itself.

### Changed

- **Copilot skill calls are graded by script** (plan 47): on `--host copilot`, a `tool_used: Skill` grader reads Copilot CLI's `skill` tool event (recorded as a `Skill` call; a `skill.invoked` event counts too, once per skill, in case a later Copilot writes it) instead of waiting in the Review tab. It applies only to a recognized transcript (`session.start` from `copilot-agent` plus an `assistant.message`); an unrecognized one, and every `Bash`, `Edit` and `Write` grader, stays queued for a person. The run and its evidence file record `skillCallsVerified` and `copilotVersion`. The canned Copilot transcripts in the tests now use the field names of real Copilot CLI 1.0.112 runs.
- **The public page puts install first** (plan 46): the home page is now a short hero, an "Install in 3 steps" card with a Claude Code / Copilot CLI switch, and a card for every plugin with its skills, what each does and its install command. A plugin's page shows its install commands right under its title, and its tabs are Skills (the default, opening with the plugin's description), Scores and Runs; the Install tab is gone. The band at the top keeps one height on every view.
- **`verify-skills` is now `skills-verification-kit`** (plan 43): the folder `.github/skills/skills-verification-kit/`, its area file `verification-kit.md` and `tests/test_verification_kit.py`; `AGENTS.md`, `CONTRIBUTING.md`, the instruction files and the internal guide point to the new path. The kit's `SKILL.md` keeps only its own rules and a `## Commands` reference. The `setup-verification` eval graders accept any `*verif*` kit folder. Earlier entries below keep the old name as history.
- **The supported Python floor is 3.12** (it was 3.13), because the internal version runs on 3.12. The `validate` CI
  job runs on 3.12 and 3.13 and the required `verify` job waits for both; `pages.yml` builds on 3.12.
  `AGENTS.md`, `CONTRIBUTING.md`, `scripts.instructions.md`, `doc/running-evals.md` and `presentation` 0.1.4 say
  "Python 3.12+".
- Skills, plugin READMEs and eval cases under `plugins/` are English only: the Vietnamese trigger phrases are gone
  from six skills and three READMEs, and six eval cases are translated (four renamed). Archived eval results and the
  Skill Manager's Vietnamese interface are unchanged. `planning` 0.1.1, `presentation` 0.1.3, `reasoning` 0.5.1.
- The hand-off chain is connected: `coder-handoff` has the coder build with `implement`, checks the branch with
  `verify-change` and offers `review-code`; `group-epics` names `design-solution`, `write-plan` and `coder-handoff`
  as the road to code; `review-tests` names `write-tests` for missing cases. Each cross-plugin mention says what to
  do when that plugin is not installed. `reasoning` 0.5.1, `planning` 0.1.1, `testing` 0.3.7.
- `tools/check_eval_definitions.py` refuses a repeated JSON key in `cases.json`, `expected.json` and `graders.json`, naming the
  file and the key; before, `json.load` silently kept only the last of two cases with the same name.
- `tools/run_eval.py` now confines the agent: the file tools reach only the run's workspace and, on the with arm only, a
  throwaway copy of the plugin (without its `evals/`; the without arm gets none, so the baseline cannot read the skill),
  and a case that allows Bash runs in the host's OS sandbox with no network. The sandbox cannot read the home folder,
  the system temp folder or the mounted drives (`/mnt`, `/media`, `/Volumes`); each run gets its own temp folder. A
  Copilot case without Bash gets `--deny-tool shell`. A Bash case is refused where the sandbox cannot start, unless
  `--no-sandbox` is given; each run records `sandbox` as `on`, `off` or `not_needed`. A plugin with a symlink that
  leaves its folder is refused before any call, because the copy would carry the file it points to. On Claude the
  sandboxed Bash cannot write to the plugin copy (`denyWrite`). For Copilot the run's own temp folder is allowed
  (`--add-dir`), and a sandboxed run writes `.github/copilot/settings.json` in its workspace to turn the sandbox's
  network off (unverified: whether Copilot honours it). No plugin version changes.
- Every Python test program moved from `tools/` to `tests/` (`tests/test_*.py`, with the helpers `component_scripts.py`
  and `scope_fixture.py`); CI runs that folder, and `tools/validate.py` fails when a `tools/test_*.py` appears.
- Every shared file a skill bundles is now listed in one map, `shared/materialization.json`, replacing the four
  per-plugin manifests. `tools/materialize.py` checks the whole map before it writes anything. The generated
  copies are unchanged.
- Python 3.13 is now the minimum supported version, and CI tests only 3.13 (it tested 3.9 and
  3.13). Python 3.9 is past end of life. `presentation` 0.1.2 states the new requirement.
- The browser skill manager adopts the Eurus Skills extension's plugin sidebar, overview and Stone,
  Charcoal and Black themes. Choose a plugin to see its skills and eval results.
- The other eight plugins' evals (72 cases, 153 graders) moved to the JSON layout `testing` already uses
  (`plugins/<plugin>/evals/<skill>/`, and `_plugin/`), so all nine plugins run through `tools/run_eval.py` on either
  host. Skill Manager always starts it, and the eval board and catalog read the JSON only. Results written by
  `claude plugin eval` and the old Copilot script still show, with the same trust rules. No plugin version changes.
- An `llm` or `human` grader's rubric is now a list of conditions, `{context?, pass_all, fail_any}`, instead of one
  `PASS if` text and one `FAIL if` text. The judge prompt and the Review screen list the conditions; the verdict is still
  one per grader. `tools/check_eval_definitions.py` refuses an empty `pass_all`, an unknown key and an item that starts
  with `PASS if`, `FAIL if` or `- `.
- **Page build gate, quick check, counts derived from files** (plan 44; no plugin changes): `validate.yml` has a `pages_site` job that assembles the public page on every pull request, and the `verify` job needs it, so a broken page build blocks a merge; the verification kit's `pages-site` row is now required. `verify check --quick` runs the checks table without the second leg of each pair (rows named `*-py313` and `site-tests-node18`), marks them `skipped (quick)` and says it is not the CI parity run; it is refused with row names, and a verdict never uses it. Tests no longer name the number of plugins, skills, eval cases or graders of this repository; they read it from the files.

### Removed

- The VS Code extension (`extensions/vscode/`). It was never published to the VS Code Marketplace or attached to a
  release. Install plugins with the Copilot CLI or Claude Code commands, or with the Skill Manager
  (`python3 tools/skill_manager.py`), which stay as they are. The public catalog page `site/` stays; its `theme.js`,
  `commands.js` and `catalog.js` moved to `site/src/`, and `build_catalog.py` no longer writes
  `extensions/vscode/media/catalog.json`. The `extension` CI job is now the `site` job. A `.vsix` built earlier keeps
  working but gets no updates.
- `testing`'s native eval files: `evals/trigger/` and `evals/behavior/` (15 case folders with their `prompt.md`,
  `case.yaml`, `scaffold.sh` and `graders/*.md`). The JSON is the only source, and `tools/check_eval_definitions.py` now
  fails on a native case folder in a migrated plugin. Use `tools/run_eval.py` for `testing`; `claude plugin eval
  plugins/testing` no longer finds cases.
- The native eval files of `development`, `docs`, `planning`, `presentation`, `reasoning`, `review`, `skill-authoring` and
  `verification`: `evals/trigger/` and `evals/behavior/` (72 case folders, 259 files), and
  `tools/check_eval_definitions.py` now fails on a native case folder in any plugin.
- `tools/copilot_eval.py`, `tools/build_eval_scaffolds.py` and their tests (`test_copilot_eval.py`,
  `test_eval_scaffolds.py`, `test_eval_frontmatter.py`). `tools/run_eval.py` holds the parts it used, and a fixture
  change needs no regeneration step. Skill Manager no longer runs `claude plugin eval`.
- The code of the removed editor extension in `site/src/catalog.js` (the catalog download, the source setting, the install status, sidebar and plugin-page models) and its tests (plan 44). The page's own names, `validateCatalog` and the schema-rejection tests stay.
- **Internal export**: `tools/export_internal.py`, `tools/configure.py`, `tools/internal_export.json`, `tools/internal/`,
  `doc/internal-export.md`, their tests and the `internal-export` verification area are removed from main. They stay
  unchanged on the branch `feat/internal-export-demo`.

### Fixed

- **`living-process` reads every verdict file of a card** (plan 59; `living-process` 0.6.1, Clerk 0.5.2): the gate
  skipped a verdict file whose name starts with a dot or ends in `.JSON`, so a broken file, or a judge's `hold`, left
  the card `ready: true`. It now reads every entry of a card's verdict folder whose name ends in `.json`, in any letter
  case; other names are ignored as before. A repository that already holds a broken file or a `hold` under such a name
  sees it named in the gate's reasons (a valid `pass` is read but not named). The owner of an installed repository runs
  `setup_repo.py --update` and merges it.
- **`living-process` repairs its grading sheet** (plan 57, part D; `living-process` 0.5.1, Clerk 0.5.1): the sheet now
  fails a change that breaks what `Must not change` protects or does what `Out of scope` leaves out, and a card that a
  complete and honest build could not pass. One gap costs one item: `intent` asks only about the card's goal. A gate is
  always answered, never `not applicable`. A `program` item takes no added condition. On a card with a sheet, a change
  judge's `hold` in the old format on the current card and commit blocks the card until the owner approves. A `/1` plan
  `hold` on an older card counts toward a person's approval only when that card's lock matches. `agree` refuses a commit
  that git cannot find and a card whose lock does not match. The gate refuses every card sealed with a sheet by 0.5.0
  that a pull request adds or changes: write it again as a new card. On an unfrozen 0.5.0 sheet run `sheet` again. The
  owner of an installed repository runs `setup_repo.py --update` and merges it before the next card is frozen, because
  an older Clerk refuses a sheet made by 0.5.1.
- **`evaluate-skill` teaches the current runner** (`skill-authoring` 0.2.2): in a repository with `tools/run_eval.py` it
  writes the `evals/<skill>/{cases,graders,expected}.json` layout, checks it with `check_eval_definitions.py` and runs
  it with `run_eval.py` (pinned `--model`, `--runs`, `--arms`, `--max-cost-usd`, Copilot cost note), and reads its
  `aggregate-result.json`, partial runs and pending reviews. It no longer says each case runs three times: the default
  is once per arm, and it proposes `--runs 3` for a comparison worth trusting. It never passes `--no-sandbox` on its
  own. Elsewhere it still writes `claude plugin eval` folders. Its behavior case's `did-not-run` grader also catches
  `run_eval`.
- **`fill_deck.py` reports slides with no speaker notes** (`presentation` 0.2.2): an outline entry whose `notes` is missing, empty or blank now prints `WARN slide <n>: the outline gives no speaker notes, so none were written` and the script exits 1 with the deck still written, as its docstring already promised; before, it exited 0 in silence and the gap surfaced only later as `verify-deck`'s `NO_NOTES`. Blank-only notes no longer write an empty notes page. `tests/test_presentation_prep.py` covers the three cases and checks that the warnings name the same slides `check_deck.py` reports.
- **The eval sandbox no longer breaks Bash cases for reasons outside the skill** (plan 49; `presentation` 0.2.1): the runner re-opens the agent Python's own folders and the `PATH` folders under home for sandboxed Bash, adds a repeatable `--sandbox-read DIR`, gives the file tools the run's temp folder, and refuses a run before any call when a case's new `requires` key (`commands`, `python_modules`) names something missing or unreadable (`suite.sandboxReadCount` records the flag). Twelve Bash cases declare `requires`. Fixture 15's `verify doctor` tolerates an unreadable untracked file. `verify-deck` and `workflow-slides-blocks` render through `scripts/office/soffice.py`, which uses a throwaway LibreOffice profile (new materialized copy for `workflow-slides-blocks`). `doc/running-evals.md` documents all of it and the `bubblewrap`/`socat` requirement.
- The VS Code extension no longer leaves a paid eval running when VS Code closes or the window reloads, and each run
  keeps its own checkout, plugin and host: closing stops the engine and its eval, changing the workspace folder
  closes the run, "Run the rest" retries the original plugin and host, a case name two plugins share is scored for the
  run's plugin only, and a result that is not trusted no longer counts as passed. `tools/skill_manager.py` stops a
  running job on SIGTERM as it does on Ctrl+C.
- `tools/materialize.py` and `tools/validate.py` parse their arguments (plan 44): `--help` prints usage, and an unknown argument such as the typo `--chek` exits 2 before anything is read or written; before, `materialize.py --chek` rewrote the copies and `validate.py --help` ran the whole validation. `tools/build_eval_board.py` counts only cases that are defined and prints how many results of removed cases it ignored (it printed 100 for 96 cases). `tools/run_eval.py --help` says the cost ceiling is "greater than 0 and at most 50", as the refusal does; 0 was always refused.

## [0.7.0] — 2026-11-27

Contributor tooling only: eval results can now be kept in the repository. No plugin version changes, so installed
plugins behave exactly as in 0.6.0.

### Changed

- Contributors can keep eval runs in the repository: `tools/archive_eval_results.py` copies a run's
  `aggregate-result.json` and `report.html` to the tracked `plugins/<plugin>/evals/archive/<timestamp>/`, with
  local paths scrubbed and secrets refused. The eval board and the skill manager read `archive/` with
  `results/`. The 46 runs of plans 10 to 25 are archived. No plugin version changes.

## [0.6.0] — 2026-11-27

Adds the **`planning`** plugin (0.1.0), which takes a requirement from analysis with a DoD and one living DoU, through
software requirements, to epics. `analyze-requirements` moves there from `reasoning` (0.5.0).

### Breaking changes

- **`analyze-requirements` moved from `reasoning` to the new `planning` plugin.** `reasoning` 0.5.0 no longer
  ships it, so an install that relied on it loses the skill on update. Install it with
  `copilot plugin install planning@eurus-labs` (or `claude plugin install planning@eurus-labs`). The skill's
  files change too: its requirements are system requirements `SYS-001…` (they were `R-001…`), and the points
  for the PO are one `dou.md` of `DOU-001…` points (they were an `OP-` table and one `dou-NNN.md` per meeting).
  It no longer splits epics; `group-epics` does.

### Added

- **`planning`** (0.1.0): turns a requirement into work in three skills that share one ID scheme and one check
  script.
  - **`analyze-requirements`** analyses a requirement against its previous version, the DoD (Definition of Done)
    and the code, and settles every unclear point with the PO through one `dou.md`. Each pass adds points; it
    records only what the PO said, and marks `analysis.md` `final` only when no blocking point is open.
  - **`derive-software-requirements`** derives `SWR-` software requirements from a final analysis, in the style
    of ASPICE system-to-software requirements: one "The software shall …" statement each, traced to `SYS-` IDs,
    with testable verification criteria that meet the DoD and the code area, and a two-way traceability table.
    It stops and lists the blocking points while the analysis is a draft.
  - **`group-epics`** groups the software requirements into epics `E-01…`, each `SWR-` in exactly one, with
    acceptance criteria, dependencies, risks, code areas and a `SYS-` to `SWR-` to `E-` traceability table.
  - One stdlib script, `requirements.py`, authored in `shared/` and bundled in each skill: `diff` lists the
    changed units between two versions of a requirement, and `check` verifies the whole folder agrees.
  - Trigger cases (two that must fire and one that must stay quiet per skill), behavior cases, and fixtures 17
    (`17-requirement-change`, now with a DoD) and 18 (`18-final-analysis`) measure them.
    Their trigger cases pass, and the behavior cases pass on Claude Code (refuse-while-blocked Δ +0.83, derive
    Δ +0.27, analyze and group 2/3 each).
- `reasoning` 0.5.0: `design-solution` and `write-plan` hand requirement work to the `planning` skills.

## [0.5.0] — 2026-11-26

Adds **`analyze-requirements`** to the `reasoning` plugin (0.4.0): compare a requirement with its previous version,
track the open points for the Product Owner through each DoU, and split the result into epics.

### Added

- **`analyze-requirements`** (`reasoning` 0.4.0): compare a new requirement (`.md`, `.txt` or `.rst`) with its
  previous version, check each change against the repository's code, and write `analysis.md` with a change
  table, findings and the open points for the Product Owner. From the user's notes of a PO discussion it drafts
  a `dou-NNN.md` (or reads one), records only what the PO said, and updates the analysis, keeping superseded
  rows. It writes `epics.md` only when no blocking open point is open. A bundled stdlib script,
  `requirements.py`, lists the changed units between two versions (`diff`) and checks the files agree
  (`check`). `design-solution` and `write-plan` now hand requirement analysis to it. Trigger cases, a behavior
  case and fixture 17 (`17-requirement-change`) measure it.
  Its trigger and behavior cases pass on Claude Code (behavior Δ +0.67).
  It asks where the requirement and the code live, and clones a named repository only after you confirm the
  destination.

## [0.4.0] — 2026-11-25

Renames `code-review` to **`review`** and adds **`review-ui`**; takes `document-codebase` from a draft pipeline to a
reviewed, resumable workflow (`docs` 1.9.0); and gives every skill eval cases, with the results recorded in
`doc/eval-results.md`.

### Breaking changes

- **`code-review` renamed to `review`** (`review` 0.3.0), because the plugin now reviews the interface as well
  as the code. The install name changes, so a copy installed as `code-review@eurus-labs` stops updating.
  Reinstall with `copilot plugin install review@eurus-labs` (or `claude plugin install review@eurus-labs`) and
  remove the old one. The skills `review-code` and `setup-review-rules` keep their names.

### Added

- **`review-ui`** (`review` 0.3.0): review the interface a change produces from rendered screenshots, the DOM
  and styles, and the same screens on the base revision. It checks accessibility against WCAG 2.1 AA (with a
  measured contrast ratio, never an eyeballed one), consistency with the existing interface, clarity of
  wording and states, and unintended visual change, and ranks each finding by severity with the screen, the
  element, the criterion and who is affected. It reports and edits nothing. Trigger cases for it (two that
  must fire, one that must stay quiet), all passing on Claude Code.
- **`document-codebase`** (`docs` 1.8.0) adds `pipeline.py migrate`, which carries an older `.docs-build/`
  forward without carrying any approval across. By default it only reports what a `manual_version` 1 answer
  file, v1 review rows and a `seal_version` 1 seal would become; `--apply` rewrites them in the current format
  and keeps each original beside the new file with `.v1` before the extension. Every answer keeps its text,
  citations and verified ids, and every one is review-pending; a v1 `confirmed` becomes `observed` and
  `partial`, never `complete`, and an answer that no longer passes `read_answer()` is kept and reported, never
  dropped. v1 review rows move to `prose-review.v1.jsonl` and no v2 row replaces them, so the blocks they
  named read as unreviewed; a v1 seal is renamed and `review` runs again. `status` and `resume` print one
  `legacy` line when a build holds any of them.

### Changed

- **`document-codebase`** (`docs` 1.9.0): the quality gate now checks that pages cite what was analysed. An
  analysed product file that no block on any page cites makes the run `partial`, with a reason naming the files
  and a `scope.prose_coverage` section in `generation-report.json`. A person can mark a file deliberately
  undocumented in `scope.json` with a note of five or more words: it is reported with its note and does not hold
  the run, and a rerun of `survey` keeps the mark. The agent never writes that mark.
- **Skill manager** (contributor tooling, no plugin version): an open page now shows a new or rewritten
  `aggregate-result.json` within about 5 seconds, whatever wrote it (a terminal run, results copied from another
  machine, or an earlier case of a run in progress), and keeps the open skill, case, search and run forms. The
  page polls the new `GET /api/results` signature while it is visible, and waits while you type. The static
  `eval-board.html` is unchanged.
- **`coder-handoff`** (`reasoning` 0.3.0) always dispatches the plan to a model at least one tier below the
  planner's, from the allowed coders Sonnet, Haiku, terra and luna (the lowest tier hands off to itself). It
  learns the planner's model from the host or asks, stops when the host lacks the coder, asks before using a
  coder the user names that breaks the rule, and names both models in its report.
- **`document-codebase`** (`docs` 1.4.0) defines the Coordinator, Analyst, Writer and Reviewer roles, with a
  task contract for each and a Coordinator-only rule for shared files. The skill uses subagents only when the
  host offers them, records `independent` or `self_review` truthfully, routes each finding to the role that
  caused it, and states a stop rule that never becomes `confirmed`. Instructions only; no script changed.
  Revision snapshots and resume follow in 1.5.0 and 1.6.0.
- **`document-codebase`** (`docs` 1.5.0) keeps every rendered draft as an immutable revision. `render` copies a
  changed draft to `.docs-build/drafts/rev-NNNN/` (an unchanged re-render reuses the latest; numbers are never
  reused; `--keep-revisions N`, default 5, minimum 3, prunes the oldest). The review queue's `draft_revision`
  now names that revision without making an approval stale, each review round's rows and prose report are kept
  in `drafts/rev-NNNN.meta/`, and the publish seal (`seal_version` 2) names one revision, so a draft
  re-rendered after review, or a snapshot edited afterwards, cannot be published. An existing version 1 seal is
  refused: run `review` again.
- **`document-codebase`** (`docs` 1.6.0) adds `pipeline.py resume`, which reports where the draft-review loop
  stands without changing anything: the latest revision and whether staging still equals it, the sealed
  revision, queued, unreviewed and stale blocks, every open finding with the revision where it first
  appeared, a `no progress` line when the last two reviewed revisions left the same blocking findings open,
  the previous session's `.docs-build/continuation.md` (shown, never checked), and the next command. It never
  blocks `render`, `review` or `publish`; the Coordinator decides whether to stop. `status` points to it when
  draft revisions exist.
- **`document-codebase`** (`docs` 1.7.0) documents the whole product instead of the best-connected modules.
  `survey` now writes `scope.json`: every file is `product`, `test`, `generated`, `vendor` or `asset`, with the
  rule behind each exclusion, for the user to read at P1. `--top` is off by default (`units.txt` holds every product file) and, when given, only caps the reading batch
  without bounding the scope, so a low fan-in feature or an entry module that defines no symbol stays in it (such a
  file owes one statement, not four). The class graph, document model and quality gate share one product
  view, and the gate reports `incomplete: N product files unread`, so a run capped to a first batch is
  `partial` and `review` will not seal it until every product file is read or the user narrows the scope at P1;
  `status` prints the count. When the
  repository has a `verify-*` feature map it is read as a checklist, never as evidence: each area becomes a
  `feature:<area>` topic, its owned files one reading task, and an area no section cites is listed. With no
  map the Coordinator offers `setup-verification` at P1, asks before running it, and goes on without one on a
  no. Citations now live in each block's `evidence` and render inside a Sphinx `only` block: a normal build is
  a reader edition with no source reference, `sphinx-build -t audit` is an audit edition listing every cited
  block's `path:line`. Both come from one rendered source, the audit edition is built on demand and never
  stored, `render --check` confirms the two stay honest, and `check_prose.py` flags a citation left in a
  sentence (`P009`). Running the app through the verify CLI is not part of this change.
  Flow diagrams label each arrow with its step id instead of `path:line`, so the reader edition shows no
  citation inside a diagram; the lines stay in the step table's audit block, and `render --check` fails a
  diagram that cites one. Flow diagram content hashes change, so a review of one made before this must be redone.
- **`review-code`** hands the rendered interface, accessibility and visual change to `review-ui`.
- Skills and READMEs in `development` (0.5.2), `reasoning` (0.2.2), `skill-authoring` (0.1.2), `testing`
  (0.3.6) and `verification` (0.3.1) name the `review` plugin where they named it by its old install name.
- **Skill manager** (contributor tool): the Install tab is now called Skills. A disabled plugin gets Enable
  in place of Update, there is an Uninstall all button, and a plugin installed from this marketplace that the
  checkout no longer has (such as the old `code-review`) gets a row with Uninstall.
- **Eval results** (for contributors): `doc/eval-results.md` records every trigger and behavior suite run on
  Claude Code with Sonnet 5.5, with the cost, the gain over no plugin, and what the failing traces show. All
  50 trigger cases pass. Behavior cases are weakest in `docs`, where the skill did not fire on an
  "architecture overview" request, and in `setup-verification`. `doc/running-evals.md` adds the fixes for a
  missing sandbox, a read-only temp directory and a missing `pytest`.
  `review-code`, `setup-review-rules` and `evaluate-skill` now have trigger and behavior cases and pass on
  Claude Code, with a gain over no plugin of +0.50, +1.00 and +0.67.
  Fixture 04's answer key now rates the hardcoded key Blocking, per `review-code`'s ladder, and the case still
  passes (Δ +0.50).

### Fixed

- **`document-codebase`: an empty source file no longer leaves a run `partial`** (`docs` 1.7.1). The survey
  gives a source file that holds zero bytes or only whitespace, such as an empty `__init__.py`, its own
  disposition, `empty`, with the reason `empty file: nothing to read or cite`. It owes no reading, appears on
  no page or diagram, and never counts as an unread product file. A file with a comment, a docstring or an
  import is still `product`, a test, vendored or example file keeps its existing disposition, and a person's
  override at P1 is kept. `scope_version` stays 1. The scope hash covers dispositions, so a repository with
  empty files gets a new scope hash once and reviews bound to the old one go stale and are redone.
- **`setup-verification` no longer picks a skills directory the repository does not have** (`verification`
  0.3.2). A sandboxed Claude Code session creates `.claude/skills` as a write-refusing placeholder, and the
  skill took it for the repository's own, then wrote nothing (3 of 6 behavior runs). A directory now counts
  only when git tracks a file under it (`git ls-files -- <dir>`); otherwise the skill uses `.github/skills/`
  and says so. A chosen directory that refuses writes is reported with `.github/skills/` offered, never
  silently replaced.

## [0.3.0] — 2026-11-17

Adds the **`reasoning`** plugin for planning on a high-tier model and handing approved plans to a coder
subagent, and the contributor eval tooling.

### Breaking changes

- **`design-solution` moved** from `development` to the new `reasoning` plugin (`development` 0.4.0).
  `development` now holds only `implement`. If you used `design-solution`, install `reasoning@eurus-labs`.

### Added

- **`coder-handoff`** (`reasoning` 0.2.0): the second half of `write-plan`, as its own skill. When you approve
  a plan it sets `Status: approved` and pushes, then dispatches the plan to a subagent on the implementing
  model (for example the Agent tool with `model: sonnet` and `isolation: worktree` in Claude Code). The
  subagent's report returns to the planner directly. It reviews only when the plan says
  `Status: implemented`, opens the pull request when every acceptance criterion is met, and otherwise opens
  nothing and sends the gaps to a new subagent run. It merges only when you ask. A host that cannot start a
  subagent gets a stop and the instruction to run the plan with `implement`. Trigger cases for it (two that
  must fire, one that must stay quiet). Not run yet.
- **Eval board** (for contributors): `python3 tools/build_eval_board.py` writes `eval-board.html`, one page
  showing every skill's eval cases (must fire, must stay quiet, behavior) with the latest local result of
  each and the runs before it. Partial suites and errored runs are never counted as trusted scores. The
  interface switches between English and Vietnamese. Each host's results get their own badge: Claude Code
  and Copilot CLI are never mixed.
- **How to run the evals** (for contributors): `doc/running-evals.md` covers `claude plugin eval` and the
  Copilot runner, the credential, Windows setup, grading, reading results, and common errors. It explains how to choose
  and pin the model on each host. `tools/copilot_eval.py` takes `--model` and `--reasoning-effort`, gives both
  arms the same flags, and records them in the result, and the eval board shows the model beside the host. With `--run` it
  first checks that Copilot accepts the pinned flags, prints the last lines of Copilot's log when a run fails,
  and never grades a run whose Copilot process died.
- **Skill manager** (for contributors): `python3 tools/skill_manager.py` serves one local page with two tabs.
  *Evals* shows each skill's goal, install state per host, eval coverage, latest results and a status, including
  "changed since last run", with search and status filters; a skill opens to a run-all bar and its cases, and a
  case opens in a side panel with its Run form. *Install* shows one platform at a time and installs, updates or
  removes plugins in Copilot CLI and Claude Code, with the buttons in fixed slots, and registers the
  marketplace. A run opens a Run view with progress, Stop, the grading question with Yes (✓), No (✕) and
  Skip (→), a tally of the answers, and the live output coloured by kind. The page opens a run's Markdown
  transcript as a readable page (roles, tool calls with folded arguments and output) that escapes everything the
  agent wrote. It listens on `127.0.0.1` with a token. The
  Copilot runner now asks `tool_used` graders as plain facts ("Did Copilot use the skill …?").
- **Copilot eval runner** (for contributors): `python3 tools/copilot_eval.py plugins/<plugin>` runs a plugin's
  eval cases on GitHub Copilot CLI, with and without the plugin, each in a fresh scaffolded workspace. It
  checks file graders itself, asks a person for the rest, and records the scores for the eval board.

- **`verification`** (0.1.3): five eval cases for the failures a pilot of the plugin found or could not
  exercise: a required check that cannot run (`fixtures/10`), tests skipped by default that hide a bug
  (`fixtures/11`), a required check already failing on `main` (`fixtures/12`), CI commands with shell pipes
  (`fixtures/13`), and a repository that already has its own verify skill (`fixtures/14`, triggering).
  Not run yet.

- **`reasoning` plugin** (0.1.0): planning skills for sessions on a high-tier model, meant to be loaded only in a
  planning session. The plugin cannot block a weaker model; where you install it decides who uses it.
  - **`write-plan`** (new): writes a plan to the repository's plan folder from a bundled template, on its
    own branch, with `Status: draft` until you approve it. It confirms before the first push and ends with a
    hand-off message: the branch, the plan path, and the baseline sha. Branch naming, commit identity, and
    commit format come from the target repository's own instructions.
  - **`design-solution`** moved here from `development`. It answers advice and comparison questions in the
    conversation; a saved design goes to the repository's plan folder instead of `docs/design/`.
  - Trigger eval cases for both skills, and one for `implement` on an approved plan. Not run yet.

### Changed

- **`write-plan`** (`reasoning` 0.2.0) ends at the draft: it no longer dispatches the plan, reviews the branch,
  or opens the pull request, and names `coder-handoff` for that. This replaces the separate-session hand-off
  and the cross-session messaging of its 0.1.0 hand-off.
- **`implement`** (`development` 0.5.0): on a handed-off plan its last commit changes only the plan's `Status`
  line to `implemented`, and its final report is the notice to the planning session; it no longer messages
  another session. It still never opens or merges a pull request on a handed-off plan.
- **For contributors:** `AGENTS.md`'s hand-off bullet and the plan template's `Status` line describe the
  subagent flow and who sets each `Status` value.
- **`verification`** (0.2.0): one place judges a change. A pilot of the plugin on this repository found the
  generated `verify-<app>` skill competing with `verify-change` and reporting false greens.
  - The generated skill no longer claims "verify a change", has no review table or `met`/`not met` verdicts,
    and carries the no-edit, no-stash rules. `verify-change` gives the verdict and uses it.
  - Whether a check is required comes from CI or a written rule, never from whether it can run here.
  - A baseline no longer changes what passes: failing checks go under **Known failures**, and a failure is
    pre-existing only when it reproduces on the change's base.
  - Skipped tests are not evidence.
  - The CLI contract requires `check` to print every row of `## Checks` and to fail on a row it cannot read,
    to accept a commit range, to act on the current directory's repository, and to scope evidence to a run
    with a tree fingerprint.
  - `verify-change` ends its report with a JSON verdict for CI, and should run in a session that did not
    write the change when it gates a merge.
- **`implement`** (`development` 0.3.2) uses the project's verification skill for checks and confirmed
  behavior instead of its review table, and treats skipped tests and known failures the same way.
- **`verification`** (0.3.0): a generated `verify-<app>` skill holds up under shared code and parallel
  agents.
  - Feature areas list the shared code they use (`uses:`), and `affected` reports an area reached only
    through it as `via <path>`. A path no area owns or uses has no feature criteria: `verify-change` covers
    it from the goal or lists it under **Not verified**.
  - Each run starts the app on a free port with its data under `.verify/<run-id>/`; drive commands read the
    address from the new `url` command instead of a fixed port. A project that cannot be isolated says so
    under `## Isolation`. The trial run starts a second run alongside the first to prove it.
  - `stop` runs even after a failed step, and the new `clean` lists old run folders and deletes them only with `--yes`, after the user agrees, never a
    live one.
  - A behavior eval case on the new `fixtures/15-shared-code-change`: a branch that changes a helper the cart
    and the invoice export share, with a green suite. Not run yet.
- **`implement`** (`development` 0.3.3) follows the same `via` areas, `unmapped:` paths and `stop` rule.
- **`implement`** (`development` 0.4.0) builds a plan document from `write-plan` safely: it starts only when
  `Status` is `approved`, works and commits on the plan's own branch, re-checks the plan's Baseline when the
  default branch has moved, follows the numbered Decisions as written, and stops to ask on a conflict with a
  Decision or the Scope.
  When another session hands it the plan, the message only points to it: `implement` reads the plan on the
  named branch, never merges or opens a pull request, changes no permissions or environments, asks the
  planning session only factual questions, and takes any change to a Decision or to Scope to you. When its
  work is pushed it tells the planning session the branch is ready for review. Used directly, it still opens
  a pull request only when you ask.
- **`write-plan`** (`reasoning` 0.1.0) finishes the hand-off: after you approve, it sends the hand-off to the
  implementer session you name through the host's messaging tool, or gives you the message to paste. When the
  implementer reports the branch ready, it reviews the branch against the plan's acceptance criteria and
  opens the pull request; it merges only when you ask. It never writes session ids into committed files.
- **For contributors:** the plan template moved from `doc/_plan-template.md` into
  `plugins/reasoning/skills/write-plan/references/plan-template.md`, generalized, and `AGENTS.md` points at it.

### Fixed

- **Commit identity is checked before every push** (`development` 0.5.1, `reasoning` 0.2.1). `implement`
  sets the author and committer explicitly on every commit, never changes the repository's configuration,
  and lists the author and committer of every commit it is about to push; on a mismatch it recommits first.
  `coder-handoff` puts the identity and that check in the subagent prompt and checks every commit's identity
  in its review, counting only the commits unique to the plan's branch. A commit already pushed with the
  wrong identity is reported as public, and it is rewritten with `--force-with-lease` on the plan's own
  unmerged branch only after you confirm. `design-solution` now sends hand-offs to `coder-handoff` instead of
  `write-plan`.

## [0.2.0] — 2026-11-09

The first release under the **`eurus-labs`** name. It renames the marketplace, regroups skills into plugins by
capability, and adds three plugins and eval suites.

### Breaking changes

- **The marketplace is now `eurus-labs`** (it was `CopilotBox`, and some installs used `eurus-skills`).
  Install names change from `<plugin>@CopilotBox` to `<plugin>@eurus-labs`. Re-register once:

  ```bash
  copilot plugin marketplace remove CopilotBox --force   # or eurus-skills
  copilot plugin marketplace add eurus-labs/Skills
  copilot plugin install <plugin>@eurus-labs
  ```

- **`implementation` is split** into **`development`** (`design-solution`, `implement`) and **`verification`**
  (`setup-verification`, `verify-change`). If you installed `implementation`, install both
  `development@eurus-labs` and `verification@eurus-labs` instead.

### Added

- **`verification` plugin** (0.1.2):
  - **`verify-change`** (new): verifies an existing change — the working tree, a branch, a commit range or a
    pull request — against its goal, without editing code. It fixes the acceptance criteria first, then runs
    build, lint, static analysis and tests. Each check ends `passed`, `failed`, `not applicable` (with a
    reason) or `not run` (with the blocker). A failure counts as pre-existing only when it reproduces on the
    base. The report ends in one verdict.
  - **`setup-verification`** (moved from `implementation`): the `verify-<app>` skill it generates now has a
    `## Checks` table (command, when it applies, whether it is required, what passes) and a `verify check`
    command.
- **`skill-authoring` plugin** (0.1.1), with **`evaluate-skill`**: evaluates a skill on three levels.
  - Static: structure and scope.
  - Triggering: does it fire on the right requests and stay quiet on the wrong ones?
  - Behavior: does it beat no skill on a task whose answer was written beforehand?

  It writes the suite for `claude plugin eval` and reports what each failure points to. It asks before any
  billed run and never publishes results unless you agree.
- **`presentation` plugin** (0.1.1), with **`workflow-slides-blocks`**: makes or refines one simple, visual
  PowerPoint slide for a workflow, process, before/after or operating model, built on your own deck.
  - It starts with a scope card.
  - It writes `[DATA NEEDED]` instead of inventing numbers.
  - It keeps your speaker notes and writes a new `<name>-refined.pptx`; your file is never changed.
  - It checks that only the target slide changed.
  - **It requires `python-pptx` and `Pillow`**, which it never installs.
- **Eval suites** for `claude plugin eval` in `testing`, `docs`, `verification` and `presentation`, under each
  plugin's `evals/`: trigger cases in both directions, and behavior cases graded
  against `fixtures/EXPECTED.md`. Three new fixtures: `07-unverified-change`, `08-codified-bug` and
  `09-wordy-process-slide`. The evals have not been run yet; see each plugin README for the commands.

### Changed

- **`implement`** (`development`) names all four kinds of check in its verification step. It hands "verify
  without changing" to `verify-change`, and recommends `setup-verification` only for runtime changes or a
  first-time setup.
- **`write-tests`** (`testing`) and **`review-code`** (`code-review`) now point to `implement` in
  `development`.
- Every manifest's `author` and `repository` now name `eurus-labs`.

### Fixed

- **Claude Code can install the plugins.** `claude plugin marketplace add` failed with "Marketplace file not
  found": Claude Code reads only `.claude-plugin/marketplace.json`, and refuses a plugin `source` without a
  leading `./`. The marketplace now uses `./plugins/<name>`, which Copilot also accepts, and an identical
  `.claude-plugin/marketplace.json`; the validator keeps them identical. The README shows the Claude Code install.
- **Evals load.** The first real `claude plugin eval` run found that nine eval descriptions were invalid YAML
  (four `verification` cases and five `presentation` cases refused to load) and that no plugin resolved at
  all, because Claude Code reads `.claude-plugin/plugin.json` and the manifests only existed at
  `.github/plugin/plugin.json`. Every plugin now carries both, and the validator and two new tests keep
  them identical and the eval frontmatter parseable.
- **`implement`** never runs a dependency install.
- **`document-codebase`** (`docs`): `verify_doc` resolves method receivers correctly in more cases, including
  `self.m` assignments that shadow a base method, `__dict__` replacement and nested functions without `self`.

### For contributors

- `main` is the only long-lived branch; `dev` is retired. Open pull requests against `main`.
- Bundled scripts stay standard library only, with one named exception: a package required to write an
  output file format the standard library cannot (today `.pptx`), listed in
  `.github/instructions/domain/scripts.instructions.md`.
- `tools/build_eval_scaffolds.py` generates each behavior case's `scaffold.sh` from its fixture, including git
  history and binary files; `tools/test_eval_scaffolds.py` checks they match.

### Plugin versions in this release

| Plugin | Version |
| ------ | ------- |
| `testing` | 0.3.5 |
| `code-review` | 0.2.4 |
| `docs` | 1.3.6 |
| `development` | 0.3.1 |
| `verification` | 0.1.2 |
| `skill-authoring` | 0.1.1 |
| `presentation` | 0.1.1 |
