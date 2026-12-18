# Plan 50 — Code-first repository verification harness and unified `verify` skill

Status: implemented
Date: 2026-12-17
Branch: `refactor/verification-code-first-harness`
Baseline: `main` at `a1fa803f4df4d68b2a810ba95beb51864d8785f2`
Target: `plugins/verification/`, `plugins/development/skills/implement/`, `plugins/docs/` with
`shared/scripts/survey/read_feature_map.py`, `plugins/reasoning/` (`coder-handoff`), `plugins/skill-authoring/`
(`evaluate-skill`), `.github/verification/` (migrated from `.github/skills/skills-verification-kit/`),
`.github/workflows/validate.yml`, `AGENTS.md`, `CONTRIBUTING.md`, `README.md`, `.github/instructions/**`,
`tools/internal/INTERNAL.md`, `tests/test_verification_kit.py`, `tests/test_verification_contract.py`,
`tests/test_handoff_spec.py`, `tests/test_instructions.py`, `tests/test_product_scope.py`, `tests/test_eval_board.py`,
`tests/test_run_eval.py`, plugin/marketplace manifests, `catalog.json`, `CHANGELOG.md`
Coder: sonnet — restructures the verification harness across five plugins, CI, docs, and test suites; requires design judgment on executable probes and backward-compatible discovery

## Goal

Every codebase should own a dedicated verification harness that keeps its features working, and most of that harness
should be executable code rather than Markdown prose. Today, `setup-verification` writes a Markdown-first project-local
Agent Skill under `.github/skills/<app>-verification-kit/SKILL.md` with a thin CLI that regex-parses Markdown tables
and leaves feature driving as shell examples for the LLM to retype. Because the kit lives under `.github/skills/`,
hosts expose it as a top-priority `Skill` in the tool menu; while coding, agents invoke the kit repeatedly as a skill
instead of running the CLI directly in the inner loop and going through `verify-change` for a verdict. This confirms
the unverified triggering risk noted in `doc/plan-43-verification-kit-and-evidence.md`. Furthermore, naming the sole
verification skill `verify-change` misleads users and routers when verifying a full codebase, a release branch, or an
unchanged feature area.

After this plan:
- `setup-verification` generates a **code-first verification harness** in `.github/verification/` (not under
  `.github/skills/`, `.claude/skills/`, or `.agents/skills/`, and with no `SKILL.md`), so hosts never register it as
  a competing skill.
- Checks metadata and area ownership live declaratively in `.github/verification/manifest.json`, executable checks and
  feature probes live in code (`.github/verification/verify` and `.github/verification/probes/`), and Markdown files
  hold only the thin human/spec oracle (`Expected behavior` provenance tags, `Suspected bugs`, `Open questions`,
  `Gotchas`, optional `## States`).
- `verify-change` is renamed to `verify` and supports two modes: **change mode** (verifying a diff, branch, PR, or
  commit range against its goal and base) and **no-diff mode** (verifying the current codebase, `main`, a release, or
  a named feature area against `[confirmed: …]` specs and full checks/probes). It is the sole verification skill in
  the agent's skill menu alongside `setup-verification`, and discovers `.github/verification/` first with backward
  compatibility for legacy `*-verification-kit` and `verify-*` skill folders.
- This repository's own `.github/skills/skills-verification-kit/` is migrated to `.github/verification/`.

## Decisions

1. **The repository verification harness lives at `.github/verification/` and is no longer an Agent Skill.**
   - `setup-verification` writes a plain folder `.github/verification/` (with `README.md`, `manifest.json`, executable
     `verify` CLI, executable `probes/`, and thin `features/` spec files). It writes no `SKILL.md` and no YAML
     frontmatter, so neither Copilot nor Claude Code lists it as a skill.
   - `setup-verification` drops the `.github/skills/` vs `.claude/skills/` vs `.agents/skills/` detection procedure
     (Plan 18), because the output no longer lives in a skills directory. If `.github/verification/` refuses writes, it
     reports the failure and stops without writing.
   - Rejected: top-level `verification/` (keeps repo root noisier than `.github/verification/` beside `.github/workflows/`
     and `.github/instructions/`); keeping `<app>-verification-kit` as a skill with no trigger phrases (Plan 43 —
     observed in practice to still get invoked repeatedly while coding); splitting into two verification skills
     (codebase verification vs change verification — keeps trigger ambiguity); merging verdict rules into every repo's
     local skill (freezes verdict/worktree/JSON rules per repo); adding `disable-model-invocation: true` to `SKILL.md`
     (non-portable and hit Copilot CLI bug #4438).

2. **Code-first harness: `.github/verification/manifest.json` + executable CLI & `probes/`; Markdown as thin spec oracle.**
   - A small declarative `.github/verification/manifest.json` (`schema_version: 1`) holds check metadata (`checks[]`),
     area `owns`/`uses` globs (`areas[]`), and `intentionally_unmapped` globs. Both `verify` (without brittle Markdown
     table/pipe-escape regexes) and `read_feature_map.py` (read-only static JSON inspection) read it cleanly.
   - A new subcommand `verify checks` prints the checks table on demand for humans and agents.
   - Add a `verify run [<area>...] [--affected <base>]` subcommand to the CLI contract. For selected areas (or all areas
     when neither area names nor `--affected` is passed), it executes code-based verification probes under
     `.github/verification/probes/registry.py` in isolation, saving evidence under `.verify/<run-id>/` via `capture`,
     stopping any started server even on failure, and reporting results in the existing four-state vocabulary (`passed`,
     `failed`, `not applicable`, `not run`).
   - Feature files under `.github/verification/features/<area>.md` drop prose shell recipes where a probe exists:
     `Driving it` names `$V run <area>` plus only surfaces that cannot be automated. `Sub-features`, `How to get to it
     (user POV)`, `Expected behavior` (`[confirmed: …]` / `[observed]`), `Suspected bugs`, `Open questions`, `Gotchas`,
     and optional `## States` stay as the spec oracle and human checklist.
   - `.github/verification/README.md` stays short: what the CLI runs and writes, `## Rules` (always `$V stop`, never
     write secrets), `## Known failures`, `## Isolation`, `## Commands`, and `## Feature map`. It gives no verdict.
   - Rejected: putting checks in Python code while keeping `owns`/`uses` in `features/README.md` (requires Markdown glob
     parsing across tools); keeping feature driving as Markdown prose for the LLM to retype each run (burns tokens and
     cannot run deterministically without an LLM).

3. **Keep the four core invariants of `setup-verification` and `verify` intact.**
   - **Observed is not correct:** every behavior is checked against its target; only `[confirmed: …]` entries are pass
     criteria; contradictions become `Suspected bugs` (never fixed during setup); unclear points go to `Open questions`.
   - **One honest vocabulary, no false greens:** `passed`, `failed`, `not applicable`, `not run`; `required` comes from
     CI or a written repository rule, never from local availability; skipped tests are printed beside `passed`.
   - **Wrap before build, zero added dependencies:** wrap the repository's existing commands and browser/formal tools;
     write the CLI and probes in the standard library of the project's main language or POSIX `sh`; install nothing;
     never write secrets.
   - **Per-run isolation and mandatory trial-run:** every run gets its own `.verify/<run-id>/` and free port; every
     generated CLI subcommand and probe is trial-run before reporting done.

4. **Rename `verify-change` → `verify` with change mode and no-diff mode.**
   - Rename `plugins/verification/skills/verify-change/` to `plugins/verification/skills/verify/` (`name: verify`).
   - Support two modes under one skill and one JSON/Markdown report contract:
     - **Change mode** (working tree, branch, PR, or commit range): fix goal and AC verbatim, run `$V affected` /
       `$V check --affected` / `$V run --affected` / `$V explore`, and classify failures against the base worktree.
     - **No-diff mode** (current codebase, `main`, release, or a named feature area): skip `git diff` and base worktree
       comparison; derive AC from the user's goal plus `[confirmed: …]` entries in the targeted areas (or all areas);
       run `$V doctor`, `$V check`, `$V run` (or `$V run <area>`), and `$V explore`; emit the same `verification-report.md`
       and JSON block (`mode`: `"change"` | `"codebase"` | `"area"`).
   - Keep existing case names inside `plugins/verification/evals/verify/` (renamed folder from `evals/verify-change/`)
     so archived eval scores stay linked in `catalog.json`, updating `skill_id`, `related_skill_ids`, and `input_match`
     to `verify`, and adding 2 new trigger cases for no-diff mode (`verify-codebase-release`, `verify-feature-area`).
   - Update all sibling skill/plugin references to `verify-change` (`implement`, `coder-handoff`, `evaluate-skill`,
     `setup-verification`, READMEs, eval graders, and tests).
   - Rejected: keeping the name `verify-change` when supporting full-codebase/area verification (misleading name).

5. **Three-tier backward-compatible discovery across all consumers.**
   - `verify`, `implement`, `setup-verification` (update mode), and `shared/scripts/survey/read_feature_map.py` search
     in order:
     1. `.github/verification/` (new code-first harness — wins when present);
     2. legacy `*-verification-kit` under `.github/skills/`, `.claude/skills/`, `.agents/skills/`;
     3. legacy `verify-*` under those same skill directories.
   - Existing fixtures (`fixtures/14-local-verify-skill`, `fixtures/15-shared-code-change`) and repositories set up
     before this plan continue working unchanged.
   - In update mode, `setup-verification` detects an existing legacy `*-verification-kit` or `verify-*` folder and
     offers to migrate it to `.github/verification/`, migrating only with the user's agreement (hard rule 8).
   - Rejected: dropping legacy discovery immediately, because existing repositories and eval fixtures rely on it.

6. **Migrate this repository's `.github/skills/skills-verification-kit/` to `.github/verification/`.**
   - Remove `.github/skills/skills-verification-kit/` completely (no `SKILL.md` remains under `.github/skills/`).
   - Move check definitions into `.github/verification/manifest.json` while keeping the CI mirror test in
     `tests/test_verification_kit.py` enforcing parity with `.github/workflows/validate.yml` (`validate`, `site`,
     `pages_site`, `handoff_spec` jobs and every CI `pip install` package). `doctor` still reports
     `ci mirror: table matches CI`.
   - Implement `verify run [<area>...] [--affected <base>]` with executable probes in
     `.github/verification/probes/registry.py` covering all 18 areas:
     - `catalog-and-site`: `tools/build_catalog.py --check`, build site into `.verify/<run-id>/probe-site`, serve on
       127.0.0.1 port 0, verify HTTP 200 on `/index.html` and `/catalog.json`, stop server in `finally:`;
     - `skill-manager`: calls shared `probe_manager(root, run_path)` (7 read-only GETs + 403 without token + redacted
       captures + SIGTERM stop);
     - `marketplace-structure`: `tools/validate.py`;
     - `shared-materialization`: `tools/materialize.py --check`;
     - `evals`: `tools/check_eval_definitions.py` and `tools/archive_eval_results.py --check`;
     - `ci-and-rules`: `tests/test_instructions.py`;
     - `internal-export`: `tools/export_internal.py --out <run_path>/probe-internal-export`;
     - `verification-harness` (renamed from `verification-kit`): CI mirror check, `states_report()`, and
       `tests/test_handoff_spec.py`;
     - `plugin-verification`: `tests/test_verification_contract.py`;
     - remaining plugin areas: their mapped tests/checks cleanly wrapped via `save_capture` (with `plugin-presentation`
       reporting `not run` when `pptx`/`PIL`/`defusedxml` are absent).
   - Keep `check --quick` for the fast inner loop and keep `specs/` (`HandoffProtocol.tla`, configs, `README.md`) at
     `.github/verification/specs/`, updating `.github/workflows/validate.yml` (`handoff_spec` job) and
     `tests/test_handoff_spec.py`.
   - Update `AGENTS.md` (must remain strictly under 120 lines — currently 119 lines), `CONTRIBUTING.md`, `README.md`,
     `.gitignore`, `.github/instructions/**`, `tools/internal/INTERNAL.md`, and `tests/test_instructions.py`.

7. **Inner loop vs independent verdict gate in `AGENTS.md`, `implement`, and `verify`.**
   - In `AGENTS.md` and `implement` Step 6: while coding, `implement` runs `.github/verification/verify` directly via
     shell (`check --quick`, `check --affected`, `run --affected`, `explore <area>`) for author self-verification,
     while `verify` remains the independent verdict gate (fresh session, `coder-handoff`, pre-PR review, or explicit
     user verification of a change/codebase/area).
   - Rejected: forcing `implement` to invoke `verify` at the end of every coding turn (weakens independent review and
     adds skill overhead to author self-checks).

8. **Fix `setup-verification`'s YAML frontmatter `: ` bug, update eval graders, and bump plugin versions.**
   - Remove the unquoted `: ` from `plugins/verification/skills/setup-verification/SKILL.md` line 3, which breaks strict
     YAML 1.2 parsing and causes Copilot CLI to drop the skill (`github/copilot-cli#3546`). Fixing the 4 other affected
     skills (`document-codebase`, `group-epics`, `validate-presentation`, `verify-deck`) and adding a `tools/validate.py`
     YAML guard is deferred to a separate quick bugfix PR.
   - Update `plugins/verification/evals/setup-verification/{cases,graders,expected}.json` and
     `plugins/verification/evals/_plugin/{graders,expected}.json` for `.github/verification/` and `verify`.
   - Bump versions in both `.github/plugin/plugin.json` and `.claude-plugin/plugin.json` plus both
     `marketplace.json` copies:
     - `verification`: `0.4.0` → `0.5.0`
     - `development`: `0.7.0` → `0.8.0`
     - `docs`: `1.10.0` → `1.11.0`
     - `reasoning`: `0.7.0` → `0.7.1`
     - `skill-authoring`: `0.2.0` → `0.2.1`
   - Materialize `shared/scripts/survey/read_feature_map.py` with `python3 tools/materialize.py`, rebuild
     `catalog.json` with `python3 tools/build_catalog.py`, and add a `CHANGELOG.md` entry under `[Unreleased]`.

## Scope

In:

- `plugins/verification/`: rename `skills/verify-change/` → `skills/verify/` and `evals/verify-change/` → `evals/verify/`;
  update `skills/setup-verification/SKILL.md`, `skills/verify/SKILL.md`, `README.md`,
  `evals/{setup-verification,verify,_plugin}/{cases,graders,expected}.json`, `.github/plugin/plugin.json`,
  `.claude-plugin/plugin.json`.
- `plugins/development/`: `skills/implement/SKILL.md`, `README.md`, `.github/plugin/plugin.json`,
  `.claude-plugin/plugin.json`.
- `plugins/docs/` and `shared/`: `shared/scripts/survey/read_feature_map.py` (and materialized copy),
  `skills/document-codebase/SKILL.md`, `references/survey.md`, `references/schemas.md`, `README.md`,
  `.github/plugin/plugin.json`, `.claude-plugin/plugin.json`.
- `plugins/reasoning/`: `skills/coder-handoff/SKILL.md`, `README.md`, `.github/plugin/plugin.json`,
  `.claude-plugin/plugin.json`.
- `plugins/skill-authoring/`: `skills/evaluate-skill/SKILL.md`, `README.md`, `.github/plugin/plugin.json`,
  `.claude-plugin/plugin.json`.
- `.github/verification/`: migrate `.github/skills/skills-verification-kit/` to `.github/verification/` (`README.md`,
  `manifest.json`, `verify`, `probes/__init__.py`, `probes/registry.py`, `features/`, `specs/`) and remove
  `.github/skills/skills-verification-kit/`.
- Repository wiring and docs: `.github/workflows/validate.yml` (`handoff_spec` path), `AGENTS.md`, `CONTRIBUTING.md`,
  `README.md`, `.gitignore`, `.github/instructions/README.md`,
  `.github/instructions/domain/{skill-authoring,scripts}.instructions.md`,
  `.github/instructions/project/repo-layout.instructions.md`, `tools/internal/INTERNAL.md`, both `marketplace.json`
  files, `catalog.json`, `CHANGELOG.md`.
- Tests: `tests/test_verification_kit.py`, `tests/test_verification_contract.py`, `tests/test_handoff_spec.py`,
  `tests/test_instructions.py`, `tests/test_product_scope.py`, `tests/test_eval_board.py`, `tests/test_run_eval.py`.

Out:

- Running real paid LLM evals (`tools/run_eval.py`) during implementation.
- Fixing the unquoted `: ` YAML frontmatter bug on the 4 other skills (`document-codebase`, `group-epics`,
  `validate-presentation`, `verify-deck`) or adding a YAML plain-scalar guard to `tools/validate.py` (handled in a
  separate small bugfix PR).
- Modifying `fixtures/14-local-verify-skill/` or `fixtures/15-shared-code-change/` (they intentionally test legacy
  `verify-*` discovery).
- Rewriting historical `doc/plan-*.md` files or past `CHANGELOG.md` entries.
- Fixing suspected bugs or open questions recorded in feature files (separate work).
- Adding any third-party runtime dependency or toolchain to bundled scripts or the harness CLI.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `plugins/verification/skills/setup-verification/SKILL.md` (410 lines; outputs `.github/skills/<app>-verification-kit/SKILL.md`; unquoted `: ` on line 3) | Change per Decisions 1–3, 5, 8; keep under 500 lines |
| `plugins/verification/skills/verify-change/SKILL.md` (214 lines) | Rename folder to `plugins/verification/skills/verify/` and update per Decisions 4–5 |
| `plugins/verification/README.md` and `evals/{verify-change,setup-verification,_plugin}/` | Rename `evals/verify-change/` → `evals/verify/`, update cases/graders/expected per Decisions 4, 8 |
| `plugins/development/skills/implement/SKILL.md` (335 lines) and `plugins/development/README.md` | Change per Decisions 4, 5, 7 |
| `shared/scripts/survey/read_feature_map.py` and materialized copy under `plugins/docs/` | Change per Decisions 2, 5; run `tools/materialize.py` |
| `plugins/docs/skills/document-codebase/{SKILL.md,references/survey.md,references/schemas.md}` and `plugins/docs/README.md` | Change references from `<skills-dir>/<app>-verification-kit/` to `.github/verification/` + legacy fallback |
| `plugins/reasoning/skills/coder-handoff/SKILL.md` and `plugins/reasoning/README.md` | Update `verify-change` → `verify` |
| `plugins/skill-authoring/skills/evaluate-skill/SKILL.md` and `plugins/skill-authoring/README.md` | Update `verify-change` → `verify` |
| `.github/skills/skills-verification-kit/` (`SKILL.md`, `scripts/verify` 1628 lines, `references/features/` 18 files, `specs/` 5 files) | Remove from `.github/skills/`; migrate to `.github/verification/` with `manifest.json` and `probes/` per Decision 6 |
| `.github/workflows/validate.yml` (`handoff_spec` job at line 168 `cd .github/skills/skills-verification-kit/specs`) | Change `cd` path to `.github/verification/specs` |
| `AGENTS.md` (119 lines), `CONTRIBUTING.md` (lines 116, 479), `README.md` (line 67), `.gitignore` (line 230) | Change paths and guidance; keep `AGENTS.md` strictly `< 120` lines |
| `.github/instructions/{README.md,domain/skill-authoring.instructions.md,domain/scripts.instructions.md,project/repo-layout.instructions.md}` | Update paths; remove project-local skill exemption in `skill-authoring.instructions.md`; update `scripts.instructions.md` `applyTo` and `repo-layout.instructions.md` tree |
| `tools/internal/INTERNAL.md` (lines 207–208) | Update harness path and command |
| `tests/test_verification_kit.py` (1521 lines) | Update to `.github/verification/`; replace `TableTests` with `ManifestTests`; add `RunTests`; update `TemplateTests` and `ScriptShapeTests` |
| `tests/test_verification_contract.py` (109 lines) | Update `verify-change` → `verify`, generated `README.md` / `manifest.json` contract, and 2-mode assertions |
| `tests/test_handoff_spec.py` (428 lines) | Update `KIT` path to `.github/verification/`, `load_manifest`, and `tlc` applies glob |
| `tests/test_instructions.py` (217 lines) | Update assertions to `.github/verification/` and instruction rules |
| `tests/test_product_scope.py` (lines 885–975) | Add tests for `.github/verification/manifest.json` & `.github/verification/features/` precedence over legacy folders |
| `tests/test_eval_board.py` (lines 54, 60) and `tests/test_run_eval.py` (lines 1870–1871) | Update `verify-change` → `verify` |
| `fixtures/14-local-verify-skill/` and `fixtures/15-shared-code-change/` | Keep unchanged (test legacy discovery) |
| `.github/plugin/marketplace.json`, `.claude-plugin/marketplace.json`, `plugins/{verification,development,docs,reasoning,skill-authoring}/.{github,claude}-plugin/plugin.json`, `catalog.json`, `CHANGELOG.md` | Bump plugin versions, rebuild `catalog.json`, add Unreleased changelog entry |

## Tech stack and constraints

Default: stdlib-only Python 3.12+ (tested on 3.12 and 3.13 in CI), no added dependencies, no network calls in CLI or
tests, no outside organization/person/host names in committed harness files (internal export safety), `AGENTS.md` under
120 lines, `SKILL.md` under 500 lines. The CI `handoff_spec` TLC job keeps its existing Java 17 + pinned SHA-256
`tla2tools.jar` setup (CI only).

## Acceptance criteria

Run from the repository root, with `V=.github/verification/verify`.

- [ ] **No project-local verification skill remains in `.github/skills/`, and `verify` replaces `verify-change`.**
  - `test ! -e .github/skills/skills-verification-kit && test -x "$V" && test ! -f .github/verification/SKILL.md && test -f plugins/verification/skills/verify/SKILL.md && test ! -e plugins/verification/skills/verify-change`
  - `git grep -n "skills-verification-kit" -- ':!doc/plan-*' ':!CHANGELOG.md' ':!plugins/*/evals/archive'` prints nothing.
- [ ] **Checks and feature probes are code-first and fail honestly.**
  - `$V checks` prints every CI-mirrored check and written-rule check with kind, applies-when, required, and pass criteria.
  - `$V doctor` prints `ci mirror: table matches CI`, and removing a Python matrix leg from a synthetic workflow makes
    `python3 tests/test_verification_kit.py` fail (failure case).
  - `$V run catalog-and-site skill-manager marketplace-structure` runs executable probes, captures evidence under
    `.verify/<run-id>/`, leaves no server running, and writes no manager token to disk or stdout.
  - `$V run nonexistent-area` exits non-zero with a clear one-line error (failure case).
  - `$V run --affected HEAD~3` selects and runs probes for affected areas only.
- [ ] **Three-tier discovery works and prioritizes `.github/verification/`.**
  - `python3 tests/test_product_scope.py` passes, including tests that `.github/verification/` beats legacy
    `*-verification-kit` and `verify-*`, both legacy layouts still load when `.github/verification/` is absent, and an
    unrelated folder is ignored (failure case).
- [ ] **Contract, handoff spec, instruction, and eval board tests pass.**
  - `python3 tests/test_verification_contract.py`
  - `python3 tests/test_verification_kit.py`
  - `python3 tests/test_handoff_spec.py`
  - `python3 tests/test_instructions.py` (including `len(AGENTS.md) < 120` and `repo-layout.instructions.md` coverage)
  - `python3 tests/test_eval_board.py`
- [ ] **`setup-verification` and `verify` frontmatter are valid YAML 1.2.**
  - Neither `setup-verification/SKILL.md` nor `verify/SKILL.md` frontmatter `description:` contains unquoted `: `.
- [ ] **The repository's required checks pass:**
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/check_eval_definitions.py`
  - `python3 tools/build_catalog.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - Every `tests/test_*.py` under Python 3.12 and Python 3.13 (reporting any missing interpreter or tool as `not run`,
    never `passed`)
  - `node --test site/test/`
  - `python3 tools/export_internal.py --out <new empty dir>` with its self-check, plus no forbidden terms in
    `.github/verification/`

## Risks

| Risk | How it is handled |
| --- | --- |
| Agents without the `verification` plugin installed cannot auto-discover the harness via `.github/skills/` | `AGENTS.md` and `CONTRIBUTING.md` point directly to `.github/verification/README.md` and `.github/verification/verify`; `verify` and `implement` auto-discover `.github/verification/` |
| Moving checks out of `SKILL.md` into `manifest.json` weakens readability or breaks the CI mirror | `$V checks` prints the human-readable table on demand, and `tests/test_verification_kit.py` still holds every check definition in `manifest.json` to `.github/workflows/validate.yml` |
| `read_feature_map.py` (in `docs` plugin) cannot safely execute repo code to read `owns`/`uses` | `.github/verification/manifest.json` stores `owns`/`uses` declaratively so `read_feature_map.py` stays pure read-only static inspection |
| Code-based probes codify existing bugs as passing assertions | Hard rule 2 still applies: probes assert only `[confirmed: …]` behaviors; `[observed]` behaviors stay in feature files and `Suspected bugs` are never turned into passing assertions |
| `AGENTS.md` exceeds its 120-line budget (currently 119 lines) | Replace lines 69 and 83–84 in place rather than adding lines; `tests/test_instructions.py` enforces `< 120` lines |
| Existing repos or eval fixtures (`fixtures/14`, `fixtures/15`) break after removing skill-based kit | Three-tier discovery keeps legacy `*-verification-kit` and `verify-*` working, verified by `tests/test_product_scope.py` |
| `setup-verification/SKILL.md` exceeds the 500-line validator budget (currently 410 lines) | Dropping the `SKILL.md` template and skills-dir detection rules offsets the added `manifest.json`, `run`, and `probes/` specification; `tools/validate.py` enforces the 500-line cap |
| Changing `.github/workflows/validate.yml` breaks the `handoff_spec` CI gate | `tests/test_handoff_spec.py` verifies the workflow path and commands match the `tlc` check row |
| Renaming `verify-change` → `verify` orphans archived eval run score mapping if case names change | Keep existing case names inside `plugins/verification/evals/verify/` while changing `skill_id`, `related_skill_ids`, and `input_match` to `verify` |

## Open questions

None.
