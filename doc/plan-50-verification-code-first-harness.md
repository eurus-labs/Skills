# Plan 50 — Code-first repository verification harness (no local skill)

Status: draft
Date: 2026-12-17
Branch: `refactor/verification-code-first-harness`
Baseline: `main` at `a1fa803f4df4d68b2a810ba95beb51864d8785f2`
Target: `plugins/verification/`, `plugins/development/skills/implement/`, `plugins/docs/` with
`shared/scripts/survey/read_feature_map.py`, this repository's verification harness (migrated from
`.github/skills/skills-verification-kit/`), `.github/workflows/validate.yml`, `AGENTS.md`, `CONTRIBUTING.md`,
`README.md`, `.github/instructions/**`, `tools/internal/INTERNAL.md`, `tests/test_verification_kit.py`,
`tests/test_verification_contract.py`, `tests/test_handoff_spec.py`, `tests/test_instructions.py`,
`tests/test_product_scope.py`, plugin/marketplace manifests, `catalog.json`, `CHANGELOG.md`
Coder: sonnet — restructures the verification harness across four plugins, CI, docs, and test suites; requires design judgment on executable probes and backward-compatible discovery

## Goal

Every codebase should own a dedicated verification harness that keeps its features working, and most of that harness
should be executable code rather than Markdown prose. Today, `setup-verification` writes a Markdown-first project-local
Agent Skill under `.github/skills/<app>-verification-kit/SKILL.md` with a thin CLI that regex-parses Markdown tables
and leaves feature driving as shell examples for the LLM to retype. Because the kit lives under `.github/skills/`,
hosts expose it as a top-priority `Skill` in the tool menu; while coding, agents invoke the kit repeatedly as a skill
instead of running the CLI directly in the inner loop and going through `verify-change` for a verdict. This confirms
the unverified triggering risk noted in `doc/plan-43-verification-kit-and-evidence.md`.

After this plan:
- `setup-verification` generates a **code-first verification harness** in a regular repository folder (not under
  `.github/skills/`, `.claude/skills/`, or `.agents/skills/`, and with no `SKILL.md`), so hosts never register it as
  a competing skill.
- Checks and executable feature probes live in code (`verify check`, `verify run [<area>...] [--affected <base>]`,
  `verify explore`), while Markdown files hold only the thin human/spec oracle (`Expected behavior` provenance tags,
  `Suspected bugs`, `Open questions`, `Gotchas`, optional `## States`).
- `verify-change` is the sole verification skill in the agent's skill menu, and discovers the new harness first with
  full backward compatibility for legacy `*-verification-kit` and `verify-*` skill folders.
- This repository's own `.github/skills/skills-verification-kit/` is migrated to the new code-first harness.

## Decisions

1. **The repository verification harness is no longer an Agent Skill.**
   - `setup-verification` writes a plain folder (path settled by Open Question 1; referred to below as `<harness-dir>`)
     with a `README.md` entrypoint, an executable `verify` CLI, executable feature probes, and thin feature spec files.
     It writes no `SKILL.md` and no YAML frontmatter, so neither Copilot nor Claude Code lists it as a skill.
   - `setup-verification` drops the `.github/skills/` vs `.claude/skills/` vs `.agents/skills/` detection procedure
     (Plan 18), because the output no longer lives in a skills directory. If `<harness-dir>` refuses writes, it reports
     the failure and stops without writing.
   - Rejected: keeping `<app>-verification-kit` as a skill with no trigger phrases (Plan 43 — observed in practice to
     still get invoked repeatedly while coding); splitting into two skills (codebase verification vs change
     verification — keeps trigger ambiguity between two verification skills); merging `verify-change` rules into every
     repository's local skill (freezes verdict/worktree/JSON rules per repo and breaks centralized plugin updates);
     adding `disable-model-invocation: true` to `SKILL.md` (non-portable and hit Copilot CLI bug #4438).

2. **Code-first harness: executable checks and feature probes in code; Markdown kept as a thin spec oracle.**
   - Checks are no longer scraped from a Markdown `## Checks` table with `\|` escapes (exact storage between code
     module vs declarative JSON manifest is settled by Open Question 3). A new subcommand `verify checks` prints the
     checks table on demand.
   - Add a `verify run [<area>...] [--affected <base>]` subcommand to the CLI contract. For every selected area, it
     executes that area's code-based verification probes (under `<harness-dir>/probes/`) in isolation, saving evidence
     under `.verify/<run-id>/` via `capture`, stopping any started server even on failure, and reporting results in
     the existing four-state vocabulary (`passed`, `failed`, `not applicable`, `not run`).
   - Feature files under `<harness-dir>/features/<area>.md` drop prose shell recipes where a probe exists: `Driving it`
     names `$V run <area>` plus only surfaces that cannot be automated. `Sub-features`, `How to get to it (user POV)`,
     `Expected behavior` (`[confirmed: …]` / `[observed]`), `Suspected bugs`, `Open questions`, `Gotchas`, and optional
     `## States` stay as the spec oracle and human checklist.
   - `README.md` inside `<harness-dir>` stays short: what the CLI runs and writes, `## Rules` (always `$V stop`, never
     write secrets), `## Known failures`, `## Isolation`, `## Commands`, and `## Feature map`. It gives no verdict.
   - Rejected: keeping feature driving as Markdown prose for the LLM to retype each run (burns tokens, non-deterministic,
     and unusable directly by humans or CI without an LLM).

3. **Keep the four core invariants of `setup-verification` and `verify-change` intact.**
   - **Observed is not correct:** every behavior is checked against its target; only `[confirmed: …]` entries are pass
     criteria; contradictions become `Suspected bugs` (never fixed during setup); unclear points go to `Open questions`.
   - **One honest vocabulary, no false greens:** `passed`, `failed`, `not applicable`, `not run`; `required` comes from
     CI or a written repository rule, never from local availability; skipped tests are printed beside `passed`.
   - **Wrap before build, zero added dependencies:** wrap the repository's existing commands and browser/formal tools;
     write the CLI and probes in the standard library of the project's main language or POSIX `sh`; install nothing;
     never write secrets.
   - **Per-run isolation and mandatory trial-run:** every run gets its own `.verify/<run-id>/` and free port; every
     generated CLI subcommand and probe is trial-run before reporting done.

4. **Three-tier backward-compatible discovery across all consumers.**
   - `verify-change`, `implement`, `setup-verification` (update mode), and `shared/scripts/survey/read_feature_map.py`
     search in order:
     1. `<harness-dir>` (new code-first harness — wins when present);
     2. legacy `*-verification-kit` under `.github/skills/`, `.claude/skills/`, `.agents/skills/`;
     3. legacy `verify-*` under those same skill directories.
   - Existing fixtures (`fixtures/14-local-verify-skill`, `fixtures/15-shared-code-change`) and repositories set up
     before this plan continue working unchanged.
   - In update mode, `setup-verification` detects an existing legacy `*-verification-kit` or `verify-*` folder and
     offers to migrate it to `<harness-dir>`, migrating only with the user's agreement (hard rule 8).
   - Rejected: dropping legacy discovery immediately, because existing repositories and eval fixtures rely on it.

5. **Migrate this repository's `.github/skills/skills-verification-kit/` to the new code-first harness.**
   - Remove `.github/skills/skills-verification-kit/` completely (no `SKILL.md` remains under `.github/skills/`).
   - Move `checks` definitions out of Markdown into code/manifest (per Open Question 3) while keeping the CI mirror test
     in `tests/test_verification_kit.py` enforcing parity with `.github/workflows/validate.yml` (`validate`, `site`,
     `pages_site`, `handoff_spec` jobs and every CI `pip install` package). `doctor` still reports
     `ci mirror: table matches CI`.
   - Implement `verify run [<area>...] [--affected <base>]` with executable probes in `<harness-dir>/probes/` covering
     this repository's runnable surfaces:
     - `catalog-and-site`: builds the public site into `.verify/<run-id>/site`, serves on port 0, verifies HTTP 200 on
       `/index.html` and `/catalog.json`, stops cleanly (and takes a screenshot when Playwright/Chrome exists);
     - `skill-manager`: executes the existing read-only, token-redacted `probe manager` checks (7 GETs + 403 without
       token + no token written or printed);
     - `marketplace-structure`: runs `tools/validate.py` and manifest parity checks;
     - `shared-materialization`: runs `tools/materialize.py --check`;
     - `evals`: runs `tools/check_eval_definitions.py` and `tools/archive_eval_results.py --check`;
     - `plugin-verification`: runs `tests/test_verification_contract.py`;
     - `verification-harness` (renamed from `verification-kit`): runs the CI mirror check and `explore` lifecycle walk;
     - remaining plugin/tool areas: run their mapped test files or checks cleanly via `capture`.
   - Keep `check --quick` for the fast inner loop and keep `specs/` (`HandoffProtocol.tla`, configs, `README.md`) at
     `<harness-dir>/specs/`, updating `.github/workflows/validate.yml` (`handoff_spec` job) and
     `tests/test_handoff_spec.py`.
   - Update `AGENTS.md` (must remain strictly under 120 lines — currently 119 lines), `CONTRIBUTING.md`, `README.md`,
     `.gitignore`, `.github/instructions/**`, `tools/internal/INTERNAL.md`, and `tests/test_instructions.py`.

6. **Inner loop vs verdict wording in `AGENTS.md`, `implement`, and `verify-change`.**
   - In `AGENTS.md`, instruct agents to use `<harness-dir>/verify` directly via shell during the coding inner loop
     (`check --quick`, `run <area>`), and to use `verify-change` before a PR / when proving a change is done.
   - In `verify-change`, run `$V run --affected <base>` alongside `$V check --affected <base>` and `$V explore <area>`
     when a code-first harness is present.
   - Exact hand-off between `implement` Step 6 and `verify-change` is settled by Open Question 2.

7. **Fix `setup-verification`'s YAML frontmatter `: ` bug, update eval graders, and bump plugin versions.**
   - Remove the unquoted `: ` from `plugins/verification/skills/setup-verification/SKILL.md` line 3 (`verifying a
     change: which checks`), which breaks strict YAML 1.2 parsing and causes Copilot CLI to drop the skill
     (`github/copilot-cli#3546`). (Whether to also fix the 4 other affected skills and add a `tools/validate.py` guard
     here or in a separate quick PR is Open Question 4.)
   - Update `plugins/verification/evals/setup-verification/graders.json` (`wrote-cli`, `wrote-harness`, and checks
     rubric) for the new non-skill harness path.
   - Bump minor versions in both `.github/plugin/plugin.json` and `.claude-plugin/plugin.json` plus both
     `marketplace.json` copies:
     - `verification`: `0.4.0` → `0.5.0`
     - `development`: `0.7.0` → `0.8.0`
     - `docs`: `1.10.0` → `1.11.0`
   - Materialize `shared/scripts/survey/read_feature_map.py` with `python3 tools/materialize.py`, rebuild
     `catalog.json` with `python3 tools/build_catalog.py`, and add a `CHANGELOG.md` entry under `[Unreleased]`.

## Scope

In:

- `plugins/verification/`: `skills/setup-verification/SKILL.md`, `skills/verify-change/SKILL.md`, `README.md`,
  `evals/setup-verification/{graders,cases,expected}.json`, `.github/plugin/plugin.json`, `.claude-plugin/plugin.json`.
- `plugins/development/`: `skills/implement/SKILL.md`, `.github/plugin/plugin.json`, `.claude-plugin/plugin.json`.
- `plugins/docs/` and `shared/`: `shared/scripts/survey/read_feature_map.py` (and materialized copy),
  `skills/document-codebase/SKILL.md`, `references/survey.md`, `references/schemas.md`, `README.md`,
  `.github/plugin/plugin.json`, `.claude-plugin/plugin.json`.
- This repository's verification harness: migrate `.github/skills/skills-verification-kit/` to `<harness-dir>/` with
  code-defined checks, executable `probes/`, `verify run`, `verify checks`, thin `README.md` and `features/`, and
  `specs/`.
- Repository wiring and docs: `.github/workflows/validate.yml` (`handoff_spec` path and `compileall` coverage if
  appropriate), `AGENTS.md`, `CONTRIBUTING.md`, `README.md`, `.gitignore`, `.github/instructions/README.md`,
  `.github/instructions/domain/{skill-authoring,scripts}.instructions.md`,
  `.github/instructions/project/repo-layout.instructions.md`, `tools/internal/INTERNAL.md`, both `marketplace.json`
  files, `catalog.json`, `CHANGELOG.md`.
- Tests: `tests/test_verification_kit.py`, `tests/test_verification_contract.py`, `tests/test_handoff_spec.py`,
  `tests/test_instructions.py`, `tests/test_product_scope.py`.

Out:

- Running real paid LLM evals (`tools/run_eval.py`) during implementation.
- Modifying `fixtures/14-local-verify-skill/` or `fixtures/15-shared-code-change/` (they intentionally test legacy
  `verify-*` discovery).
- Changing `plugins/reasoning/skills/coder-handoff/SKILL.md` (it already delegates solely to `verify-change` and does
  not name the kit path).
- Rewriting historical `doc/plan-*.md` files or past `CHANGELOG.md` entries.
- Fixing suspected bugs or open questions recorded in feature files (separate work).
- Adding any third-party runtime dependency or toolchain to bundled scripts or the harness CLI.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `plugins/verification/skills/setup-verification/SKILL.md` (410 lines; outputs `.github/skills/<app>-verification-kit/SKILL.md`; unquoted `: ` on line 3) | Change per Decisions 1–4, 7; keep under 500 lines |
| `plugins/verification/skills/verify-change/SKILL.md` (214 lines; discovery at step 3, lines 170–178) | Change per Decisions 4, 6 |
| `plugins/verification/README.md` and `evals/setup-verification/graders.json` (lines 90–98, 113–122, 144–148) | Change to match new non-skill harness layout |
| `plugins/development/skills/implement/SKILL.md` (335 lines; kit discovery at lines 167–191, verify step at lines 282–292) | Change per Decisions 4, 6 and Open Question 2 |
| `shared/scripts/survey/read_feature_map.py` (lines 6–17, 100–136) and materialized copy under `plugins/docs/` | Change per Decision 4 and Open Question 3; run `tools/materialize.py` |
| `plugins/docs/skills/document-codebase/{SKILL.md,references/survey.md,references/schemas.md}` and `plugins/docs/README.md` | Change references from `<skills-dir>/<app>-verification-kit/` to `<harness-dir>/` + legacy fallback |
| `.github/skills/skills-verification-kit/` (`SKILL.md`, `scripts/verify` 1628 lines, `references/features/` 18 files, `specs/` 5 files) | Remove from `.github/skills/`; migrate to `<harness-dir>/` with code-defined checks and `probes/` per Decision 5 |
| `.github/workflows/validate.yml` (`handoff_spec` job at line 168 `cd .github/skills/skills-verification-kit/specs`) | Change `cd` path to `<harness-dir>/specs` |
| `AGENTS.md` (119 lines; line 84 names `.github/skills/skills-verification-kit/SKILL.md`), `CONTRIBUTING.md` (lines 116, 479), `README.md` (line 67), `.gitignore` (line 230) | Change paths and guidance; keep `AGENTS.md` strictly `< 120` lines |
| `.github/instructions/{README.md,domain/skill-authoring.instructions.md,domain/scripts.instructions.md,project/repo-layout.instructions.md}` | Update paths; remove project-local skill exemption in `skill-authoring.instructions.md`; update `scripts.instructions.md` `applyTo` and `repo-layout.instructions.md` tree |
| `tools/internal/INTERNAL.md` (lines 207–208) | Update harness path and command |
| `tests/test_verification_kit.py` (1521 lines; `SKILL` at line 30, `TemplateTests` at lines 1460–1498) | Change paths and assertions; add tests for `verify run`, `verify checks`, probes, and no `SKILL.md` under `.github/skills/` |
| `tests/test_verification_contract.py` (109 lines; reads `### The generated SKILL.md` at line 45) | Change to validate the new generated `README.md` and CLI contract (`run`, `checks`, no verdicts) |
| `tests/test_handoff_spec.py` (428 lines; `KIT` at line 25, `applies` at line 278) | Change `KIT` path and `tlc` applies glob |
| `tests/test_instructions.py` (217 lines; lines 140–148, 194, 202, 206, 211) | Update assertions to the new harness path and instruction rules |
| `tests/test_product_scope.py` (lines 885–975) | Add tests for `<harness-dir>` precedence over legacy `*-verification-kit` and `verify-*` |
| `fixtures/14-local-verify-skill/` and `fixtures/15-shared-code-change/` | Keep unchanged (test legacy discovery) |
| `.github/plugin/marketplace.json`, `.claude-plugin/marketplace.json`, `plugins/{verification,development,docs}/.{github,claude}-plugin/plugin.json`, `catalog.json`, `CHANGELOG.md` | Bump plugin versions, rebuild `catalog.json`, add Unreleased changelog entry |

## Tech stack and constraints

Default: stdlib-only Python 3.12+ (tested on 3.12 and 3.13 in CI), no added dependencies, no network calls in CLI or
tests, no outside organization/person/host names in committed harness files (internal export safety), `AGENTS.md` under
120 lines, `SKILL.md` under 500 lines. The CI `handoff_spec` TLC job keeps its existing Java 17 + pinned SHA-256
`tla2tools.jar` setup (CI only).

## Acceptance criteria

Run from the repository root, with `V=<harness-dir>/verify` once Open Question 1 settles `<harness-dir>`.

- [ ] **No project-local verification skill remains in `.github/skills/`.**
  - `test ! -e .github/skills/skills-verification-kit && test -x "$V" && test ! -f <harness-dir>/SKILL.md`
  - `git grep -n "skills-verification-kit" -- ':!doc/plan-*' ':!CHANGELOG.md' ':!plugins/*/evals/archive'` prints nothing.
- [ ] **Checks and feature probes are code-first and fail honestly.**
  - `$V checks` prints every CI-mirrored check and written-rule check with kind, applies-when, required, and pass criteria.
  - `$V doctor` prints `ci mirror: table matches CI`, and removing a Python matrix leg from a synthetic workflow makes
    `python3 tests/test_verification_kit.py` fail (failure case).
  - `$V run catalog-and-site skill-manager marketplace-structure` runs executable probes, captures evidence under
    `.verify/<run-id>/`, leaves no server running, and writes no manager token to disk or stdout.
  - `$V run nonexistent-area` exits non-zero with a clear one-line error (failure case).
  - `$V run --affected HEAD~3` selects and runs probes for affected areas only.
- [ ] **Three-tier discovery works and prioritizes the new harness.**
  - `python3 tests/test_product_scope.py` passes, including tests that `<harness-dir>` beats legacy
    `*-verification-kit` and `verify-*`, both legacy layouts still load when `<harness-dir>` is absent, and an
    unrelated folder is ignored (failure case).
- [ ] **Contract, handoff spec, and instruction tests pass.**
  - `python3 tests/test_verification_contract.py`
  - `python3 tests/test_verification_kit.py`
  - `python3 tests/test_handoff_spec.py`
  - `python3 tests/test_instructions.py` (including `len(AGENTS.md) < 120` and `repo-layout.instructions.md` coverage)
- [ ] **`setup-verification` frontmatter is valid YAML 1.2.**
  - `setup-verification/SKILL.md` frontmatter `description:` contains no unquoted `: ` (verified by inspection and test).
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
    `<harness-dir>`

## Risks

| Risk | How it is handled |
| --- | --- |
| Agents without the `verification` plugin installed cannot auto-discover the harness via `.github/skills/` | `AGENTS.md` and `CONTRIBUTING.md` point directly to `<harness-dir>/README.md` and `<harness-dir>/verify`; `verify-change` and `implement` auto-discover `<harness-dir>/` |
| Moving checks out of `SKILL.md` into code/JSON weakens readability or breaks the CI mirror | `$V checks` prints the human-readable table on demand, and `tests/test_verification_kit.py` still holds every check definition to `.github/workflows/validate.yml` |
| `read_feature_map.py` (in `docs` plugin) cannot safely execute repo code to read `owns`/`uses` | Keep `owns`/`uses` declarative (either `features/README.md` or `<harness-dir>/manifest.json` per Open Question 3) so `read_feature_map.py` stays pure read-only static inspection |
| Code-based probes codify existing bugs as passing assertions | Hard rule 2 still applies: probes assert only `[confirmed: …]` behaviors; `[observed]` behaviors stay in feature files and `Suspected bugs` are never turned into passing assertions |
| `AGENTS.md` exceeds its 120-line budget (currently 119 lines) | Replace existing line 84 in place rather than adding lines; `tests/test_instructions.py` enforces `< 120` lines |
| Existing repos or eval fixtures (`fixtures/14`, `fixtures/15`) break after removing skill-based kit | Three-tier discovery keeps legacy `*-verification-kit` and `verify-*` working, verified by `tests/test_product_scope.py` |
| `setup-verification/SKILL.md` exceeds the 500-line validator budget (currently 410 lines) | Dropping the `SKILL.md` template and skills-dir detection rules offsets the added `run` / `probes/` specification; `tools/validate.py` enforces the 500-line cap |
| Changing `.github/workflows/validate.yml` breaks the `handoff_spec` CI gate | `tests/test_handoff_spec.py` verifies the workflow path and commands match the `tlc` check row |

## Open questions

Settle these before moving `Status` to `approved`:

1. **Harness directory path (`<harness-dir>`):**
   - **Option A (recommended):** `.github/verification/` — sits beside `.github/workflows/` and `.github/instructions/`,
     keeps repository root clean, and is never scanned as a skill.
   - **Option B:** top-level `verification/` — host-agnostic for repositories not hosted on GitHub (such as internal
     GitLab/Bitbucket exports).
2. **Boundary between `implement` and `verify-change` when an agent finishes coding:**
   - **Option A (recommended):** During coding, `implement` runs `<harness-dir>/verify` directly (`check --quick`,
     `run --affected`) in Step 6 for author self-verification, while `verify-change` remains the independent verdict
     gate (fresh session, `coder-handoff`, pre-PR review — preserving `verify-change`'s bias guard).
   - **Option B:** Require `implement` (and `AGENTS.md` after any code change) to invoke `verify-change` as the final
     step instead of producing its own Step 6 verification table.
3. **Storage format for checks and area ownership (`owns`/`uses`):**
   - **Option A:** Checks defined in code (`<harness-dir>/checks.py` or inside `verify`), while area ownership stays in
     `<harness-dir>/features/README.md` (so `read_feature_map.py` keeps reading Markdown with minimal change).
   - **Option B (recommended):** A small declarative `<harness-dir>/manifest.json` storing check metadata and area
     `owns`/`uses` globs, read by both `verify` (in any language) and `read_feature_map.py` (read-only, no Markdown
     table/glob regex parsing), while `verify` and `<harness-dir>/probes/` hold all executable verification code.
4. **Scope of the YAML frontmatter `: ` bugfix (4 other skills + `tools/validate.py` guard):**
   - `document-codebase`, `group-epics`, `validate-presentation`, and `verify-deck` have the same unquoted `: ` YAML
     frontmatter bug that hides `setup-verification` in Copilot CLI.
   - **Option A (recommended):** Fix all 5 skills and add a YAML plain-scalar guard to `tools/validate.py` in a small
     standalone bugfix PR first so Copilot immediately sees `setup-verification` without waiting for Plan 50.
   - **Option B:** Fold the validator guard and all 5 skill fixes into Plan 50 (widening scope to `planning` and
     `presentation`).
