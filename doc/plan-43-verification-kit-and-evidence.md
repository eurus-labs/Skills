# Plan 43 — One way to verify: a verification kit, evidence for reviewers, state charts and a model-checked hand-off

Status: implemented
Date: 2026-12-09
Branch: `feat/verification-kit-and-evidence`
Baseline: `main` at `dc989f3bb49d40e26f2e6617b6a68d76be0182b4`
Target: `plugins/verification/`, `plugins/development/skills/implement/`, `plugins/reasoning/skills/coder-handoff/`,
`plugins/docs/` with `shared/scripts/survey/read_feature_map.py`, `.github/skills/verify-skills/` (renamed),
`.github/workflows/validate.yml`, `AGENTS.md`, `CONTRIBUTING.md`, `.github/instructions/**`, `tools/internal/INTERNAL.md`

## Goal

Today there are two skills that answer "verify this":
- `verify-change`, in the `verification` plugin;
- the skill that `setup-verification` writes into a repository (`verify-<app>`; here `verify-skills`).

Their names and descriptions compete, and their rules and procedure are written twice. The user chose option A on
2026-12-09:
- `verify-change` is the one way to verify a change;
- the generated skill becomes a kit that `verify-change` and `implement` read. The kit holds the checks, the feature
  map and the CLI, and gives no verdict.

The user also asked, in the same decision, for three more things:
1. **Reviewers see evidence instead of reading the diff.** The verification report reaches the pull request, with
   state diagrams and screenshots.
2. **State charts.** A feature area can describe its states and transitions, and a seeded random walk (`explore`)
   checks them.
3. **Formal verification.**
   - Existing property-based and formal tools are recorded as checks.
   - This repository gets a TLA+ model of the plan hand-off protocol, checked by TLC in CI.

## Decisions

1. **The generated skill is named `<app>-verification-kit`; this repository's is `skills-verification-kit`.**
   - Who looks for the kit: `verify-change`, `implement`, `setup-verification` and the docs plugin's
     `read_feature_map.py`.
   - How they look: they first look for a `*-verification-kit` folder under `.github/skills/`, `.claude/skills/` or
     `.agents/skills/`, then for a legacy `verify-*` folder, so a repository set up before this plan keeps working.
   - In update mode, `setup-verification` offers to rename a legacy `verify-*` kit. It renames it only if the user
     agrees, per its hard rule 8.
   - Rejected:
     - keeping `verify-<app>` and changing only the description, because the name still matches "verify" requests;
     - `<app>-checks`, because the kit also holds the feature map and the CLI.
2. **The kit holds only what is specific to the repository.** In the generated `SKILL.md`:
   - **Description.** It says what the kit is and that `verify-change` and `implement` read it. It carries no
     "verify this…" trigger phrases.
   - **Rules.** It keeps only the kit's own operating rules:
     - always run `$V stop`;
     - `## Isolation`;
     - what the CLI runs and writes.

     It removes the rules that `verify-change` already states: no edits while verifying, base in a temporary
     worktree, the `not run` vocabulary, and when a known failure counts as pre-existing.
   - **Commands.** "Running the checks" becomes `## Commands`: a reference of what each `$V` command does. It has
     no verdict steps.
   - **Feature map.** Unchanged.

   Rejected:
   - B, merging both into one skill, because the verdict rules would be copied into every repository and an update
     of the plugin would no longer reach them;
   - C, plain documents instead of a skill, because hosts that load project skills would lose the kit's commands.
3. **`verify-change` writes its report to a file as well as to the chat.**
   - Where:
     - with a kit: `.verify/<run-id>/verification-report.md`, in the kit's evidence folder;
     - without a kit: a new directory in the system's temporary directory.

     It prints the path.
   - What: the same Markdown and JSON as today.
   - It still posts nothing to GitHub. Hard rule 1 and the Side effects line name this one file.
   - Rejected:
     - posting a pull request comment itself, because it would no longer be read-only;
     - chat only, because the reviewer never sees it.
4. **The report gains an `## Evidence` section for reviewers.**
   - **State diagrams.** For each affected area that has `## States` (Decision 7), it copies that area's Mermaid
     `stateDiagram-v2` and marks each transition exercised, with `classDef` classes for `passed`, `failed` and
     `not run`. GitHub renders Mermaid in a pull request body.
   - **Screenshots and videos.** It lists every one taken, with its label, path, and whether it is stale. It says
     these files are local under `.verify/` and are not uploaded, because the GitHub REST API has no image upload.
     The user can drag them into the pull request by hand.
5. **`coder-handoff` puts the report in the pull request body.**
   - When `verify-change` is installed, step 7 puts its report, JSON block included, under a `## Verification`
     heading in the body.
   - If the body would pass GitHub's 65,536-character limit, it keeps the summary, the checks table, the criteria
     table and the JSON, and names the report file for the rest.
   - When `verify-change` is not installed, the body says so.
   - Rejected: a separate comment, because the body is what a reviewer reads first and what the repository's PR
     rules already require to state verification.
6. **Screenshots and video use only browser tools the repository or machine already has.**
   - The generic contract in `setup-verification`:
     - `capture --screenshot <url>` uses, in order:
       1. the repository's own browser tool (Playwright, Puppeteer or Cypress in its manifests);
       2. a Chrome or Chromium binary on `PATH`, run with `--headless --screenshot`;
       3. otherwise the capture is `not run` with the reason.
     - `capture --video` exists only when the repository's e2e tool records video. Otherwise the kit says
       `no video: <reason>`.
   - This repository:
     - keep the existing Playwright-if-present path in `scripts/verify`;
     - add the Chrome or Chromium binary fallback (`google-chrome`, `chromium`, `chromium-browser`);
     - no video;
     - no new dependency.
   - Rejected: adding Playwright to this repository, because it adds an npm toolchain the repository rules forbid
     without need.
7. **A feature file may add one optional section, `## States`, after `## Expected behavior`.** The entry contract
   becomes "the seven sections, plus `## States` where the area has user-visible state". It holds:
   - a Mermaid `stateDiagram-v2` block with one `[*] --> <state>` start;
   - optional `Setup:` and `Teardown:` lines, each one command;
   - a table `| From | Event | To | Drive | Check | Source |`:
     - `Drive` is a command;
     - `Check` is a command that exits 0 when the system is in `To`;
     - `Source` is a tag as in `## Expected behavior` (`[confirmed: …]` or `[observed]`).

   Rules:
   - The diagram and the table list exactly the same transitions. A command that reads `## States` refuses an area
     where they differ.
   - Only `[confirmed: …]` transitions are pass criteria.
   - `setup-verification` adds `## States` in step 5 only for an area with a lifecycle: a session, an order, a run, a
     wizard.

   Rejected: a separate statechart file per area, because the feature file is already the one place an agent reads
   for an area.
8. **The kit's CLI gains `explore <area> [--steps N] [--seed S] [--include-observed]`**, in the generic contract and
   in this repository. It is generated only when at least one area has `## States`. How it runs:
   1. It runs `Setup:` first.
   2. From the start state it repeatedly picks, with a seeded random choice, a transition whose `From` is the
      current state. It runs its `Drive`, then its `Check`, each through `capture`.
   3. It stops at the first failed `Check`, printing:
      - the seed;
      - the steps taken;
      - the exact command that replays the walk.
   4. It always runs `Teardown:` and stops what it started, also after a failure.

   Details:
   - The defaults are 20 steps and a seed taken from the clock. The seed is always printed.
   - By default it walks only `[confirmed: …]` transitions. With `--include-observed`, a failed `[observed]`
     transition is printed as `suspected` and does not change the exit code.
   - It exits non-zero when a confirmed transition fails.
   - It writes its evidence to `.verify/explore-<seed>/`, its own folder, and never changes the current run.

   Rejected: a property-based testing library, because bundled scripts are standard-library only.
9. **This repository's first `## States` area is the kit CLI's own run lifecycle**, in the renamed `verification-kit`
   area.
   - The states include no run, a current run after `doctor`, a site started, and stopped.
   - The events are `doctor`, `start site`, `url`, `stop`.
   - Setup and Teardown:
     - `Setup:` creates a temporary `git worktree` of `HEAD`, and the drives run the CLI there;
     - `Teardown:` stops anything started and removes the worktree.

     So `explore` never touches the user's checkout.
   - Every transition marked `[confirmed: test …]` cites a test that exists.

   Rejected: the Skill Manager's eval-run states, because driving them means real model calls.
10. **Property-based and formal tools that a repository already has are recorded under the existing four kinds.**
    `setup-verification` step 2 looks for:
    - property-based tests (Hypothesis, fast-check, proptest, QuickCheck, jqwik), recorded as `tests`;
    - model checkers and provers (TLC, Apalache, Alloy, Lean, Coq, Dafny), recorded as `static analysis`.

    It never adds one. `verify-change` keeps its four kinds and its JSON shape.

    Rejected: a fifth kind `formal`, because it changes the report vocabulary and every JSON consumer for a tool few
    repositories have.
11. **This repository gets a TLA+ model of the plan hand-off protocol**, at
    `.github/skills/skills-verification-kit/specs/`.
    - **Files:**
      - `HandoffProtocol.tla`;
      - `HandoffProtocol.cfg`;
      - `HandoffProtocolMutant.cfg`;
      - `README.md`, which lists each invariant beside the `coder-handoff` hard rule or `AGENTS.md` line it models.
    - **What it models:**
      - `Status` (`draft`, `approved`, `implemented`);
      - planner and coder pushes;
      - review, and the review-fix loop, where the coder sets `approved`, fixes, then makes a Status-only
        `implemented` commit;
      - opening the pull request;
      - the user's word to merge.
    - **Invariants, at least:**
      - `CoderStartsOnlyWhenApproved`;
      - `PlannerNeverPushesAfterApproval`;
      - `PullRequestOnlyAfterReviewPassed`: the pull request opens only at `implemented` with every criterion met;
      - `MergeOnlyOnUserWord`;
      - `ImplementedOnlyByStatusOnlyCommit`.
    - **A mutant.** A constant, `AllowEarlyPullRequest`, is `FALSE` in `HandoffProtocol.cfg` and `TRUE` in
      `HandoffProtocolMutant.cfg`. TLC must pass the first and report an invariant violation for the second.
    - **Conformance test.** `tests/test_handoff_spec.py` checks:
      - the `Status` values in the spec equal those in `coder-handoff`'s `SKILL.md`, the `write-plan` plan template and
        `AGENTS.md`;
      - every invariant in the spec has a row in `specs/README.md`.
    - **CI.** A new job runs TLC:
      - Java comes from `actions/setup-java@v4` (temurin, 17);
      - it downloads `tla2tools.jar` v1.7.4 from
        `https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar`;
      - it checks SHA-256 `936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88` and fails on a mismatch;
      - it runs both configs;
      - the job is added to the `verify` job's `needs`.
    - **The kit.**
      - Its checks table gets a `tlc` row: static analysis, required as a CI gate, applies when `specs/**` or
        `coder-handoff`'s `SKILL.md` changes.
      - Locally the row is `not run` unless `java` exists and `TLA2TOOLS_JAR` names a file with that hash.
      - The CLI never downloads.

    Rejected: Lean, and specs of other areas, because the hand-off protocol is the one place here where an ordering
    bug matters and the code cannot show it.
12. **The outer loop stays manual.** There is no scheduled fuzzing, no pull request opened by a bot, and no merge
    without the user. This keeps the earlier assessment: fix the inner loop first.
13. **This repository's kit is renamed in place.**
    - **Names:**
      - `.github/skills/verify-skills/` becomes `.github/skills/skills-verification-kit/`, with `name:` changed;
      - the area file `verify-skills.md` becomes `verification-kit.md`;
      - `tests/test_verify_skills.py` becomes `tests/test_verification_kit.py`.
    - **References updated:**
      - `AGENTS.md` line 83: the kit for the full checks list, `verify-change` for a verdict;
      - `CONTRIBUTING.md` lines 110 and 436;
      - the four `.github/instructions/` files and their README;
      - `tests/test_instructions.py`;
      - `tools/internal/INTERNAL.md`;
      - the `.gitignore` comment.
    - Older `doc/plan-*.md` and `CHANGELOG.md` entries stay as history; a new CHANGELOG entry records the rename.
14. **Versions.**
    - Each plugin gets a minor bump, which matches the other copies of `plugin.json` and `marketplace.json`:
      - `verification` 0.3.2 to 0.4.0;
      - `docs` 1.9.0 to 1.10.0;
      - `development` 0.6.0 to 0.7.0;
      - `reasoning` 0.5.1 to 0.6.0.
    - `catalog.json` is rebuilt with `tools/build_catalog.py`.
    - The `setup-verification` eval graders that match `.github/skills/verify-*/…` also accept
      `.github/skills/*-verification-kit/…`.
    - No real eval is run.

## Scope

In:

- **`plugins/verification/`.** `setup-verification`'s `SKILL.md` covers:
  - the kit name and discovery;
  - the trimmed generated template;
  - `## States`;
  - `explore`;
  - the screenshot and video contract;
  - property-based and formal tools;
  - the update-mode rename.

  `verify-change`'s `SKILL.md` covers:
  - discovery;
  - the report file;
  - `## Evidence`.

  Also the plugin README and the eval graders.
- **`plugins/development/skills/implement/SKILL.md`:** discovery of `*-verification-kit` and then `verify-*`, and
  `explore` when the affected area has `## States`.
- **`plugins/reasoning/skills/coder-handoff/SKILL.md`:** the report in the PR body.
- **`shared/scripts/survey/read_feature_map.py`** and its materialized copy, plus the `document-codebase` `SKILL.md`,
  `references/survey.md`, `references/schemas.md` and `plugins/docs/README.md`.
- **The kit:**
  - this repository's kit: renamed, trimmed, with `explore`, the Chrome fallback, the `verification-kit` `## States`
    and the `tlc` row;
  - `specs/` and `tests/test_handoff_spec.py`;
  - the renamed and extended kit test.
- **The repository:**
  - `.github/workflows/validate.yml`;
  - `AGENTS.md`, `CONTRIBUTING.md`, `.github/instructions/**`, `tools/internal/INTERNAL.md`, `.gitignore`;
  - the manifests, `catalog.json` and `CHANGELOG.md`.

Out:

- Uploading screenshots or videos to GitHub.
- Video in this repository.
- Adding Playwright or any npm dependency.
- `explore` for the Skill Manager or the public page.
- Lean, Apalache, or TLA+ specs of anything but the hand-off protocol.
- Outer-loop automation (Decision 12).
- Running real evals.
- Rewriting older plans or CHANGELOG entries.
- The bug list and open questions in the feature map. They are a separate plan.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `plugins/verification/skills/setup-verification/SKILL.md` (362 lines; template at lines 142–214, CLI table 129–140, feature file 221–262) | Change per Decisions 1, 2, 6–10 |
| `plugins/verification/skills/verify-change/SKILL.md` (161 lines; discovery at step 3, line 123) | Change per Decisions 1, 3, 4 |
| `plugins/development/skills/implement/SKILL.md` lines 167–189 and 281–283 | Change discovery; add `explore` |
| `plugins/reasoning/skills/coder-handoff/SKILL.md` lines 161–189 | Change step 7 per Decision 5 |
| `shared/scripts/survey/read_feature_map.py` line 109 (`skill.startswith("verify-")`) | Accept `*-verification-kit` first, then `verify-*`; materialize |
| `.github/skills/verify-skills/` (`SKILL.md`, `scripts/verify` with `capture_screenshot` at line 1147, 17 feature files) | Rename and change per Decisions 2, 6, 8, 9, 11, 13 |
| `tests/test_verify_skills.py` (`SECTIONS` at line 34; the seven-section test at line 847) | Rename; allow optional `## States`; add tests |
| `.github/workflows/validate.yml` (`verify` job at line 128) | Add the TLC job to `needs` |
| `plugins/verification/evals/setup-verification/graders.json` (paths at lines 92, 97, 146) | Accept the new name |
| `AGENTS.md:83`, `CONTRIBUTING.md:110,436`, `.github/instructions/{README.md,project/repo-layout,domain/skill-authoring,domain/scripts}.instructions.md`, `tests/test_instructions.py`, `tools/internal/INTERNAL.md:204`, `.gitignore:230` | Point to the new path |

## Tech stack and constraints

Default, with these deviations:
- The TLC job adds Java and a pinned, hash-checked `tla2tools.jar` to CI only. The user asked for formal verification
  on 2026-12-09.
- The kit CLI stays standard-library Python. It does not download and does not install.

## Acceptance criteria

- [ ] **No `verify-*` kit is left, and no live reference to the old path remains.**
  - `test ! -e .github/skills/verify-skills && test -f .github/skills/skills-verification-kit/SKILL.md`
  - `git grep -n "verify-skills" -- ':!doc/plan-*' ':!CHANGELOG.md' ':!plugins/*/evals/results' ':!plugins/*/evals/archive'`
    prints nothing.
- [ ] **The generated template keeps only kit rules and has no trigger phrases.** In `setup-verification`'s template:
  - the generated description has no `verify this`;
  - the template has no `## Running the checks` and no `## Verifying a change` heading;
  - it has `## Commands`.

  Checked by a new test in `tests/test_verification_kit.py` that reads the template block.
- [ ] **Discovery prefers the kit and still reads a legacy folder.**
  - `read_feature_map.py` finds a `*-verification-kit` map and a legacy `verify-*` map.
  - It ignores a folder that is neither (failure case).
  - Checked by new tests in `tests/test_product_scope.py`, then `python3 tools/materialize.py --check`.
- [ ] **`explore` replays and catches a broken transition.** Each item is checked by a test in
  `tests/test_verification_kit.py`, on a temporary repository:
  - `$V explore verification-kit --seed 7` exits 0 and prints the seed and steps, and the same seed gives the same
    steps.
  - A `## States` whose diagram and table differ is refused.
  - A transition whose `Check` fails makes `explore` exit non-zero and print the replay command.
  - An `[observed]` failure under `--include-observed` prints `suspected` and exits 0.
  - The current run pointer and the user's checkout are unchanged afterwards.
- [ ] **The screenshot fallback is honest.**
  - `$V capture shot --screenshot "<url>"` writes a PNG when a Chrome or Chromium binary is on `PATH`.
  - With no browser tool it prints `not run` with the reason and exits 3 (failure case).
  - Checked by tests that put a fake binary on `PATH`, and one with an empty `PATH` for browsers.
- [ ] **The TLA+ model passes and its mutant fails.** Run from `.github/skills/skills-verification-kit/specs/`:
  - `java -cp "$TLA2TOOLS_JAR" tlc2.TLC -config HandoffProtocol.cfg HandoffProtocol` prints
    `No error has been found`;
  - `-config HandoffProtocolMutant.cfg` prints `Invariant … is violated` and exits non-zero.

  The planner ran TLC v1.7.4 with this hash on this machine on 2026-12-09, so the coder can run both.
- [ ] **The spec matches the hand-off text.** `python3 tests/test_handoff_spec.py` passes. Changing a `Status` value in
  a copy of `coder-handoff`'s `SKILL.md` makes it fail (failure case, in the test).
- [ ] **The kit mirrors CI, including the TLC job.**
  - `.github/skills/skills-verification-kit/scripts/verify doctor` prints `ci mirror: table matches CI`.
  - `check tlc` is `passed` with `TLA2TOOLS_JAR` set, and `not run` without it.
- [ ] **verify-change's and coder-handoff's text match Decisions 3–5.** `grep -n "verification-report.md"` and
  `grep -n "## Evidence"` in `plugins/verification/skills/verify-change/SKILL.md`, and `grep -n "## Verification"`
  in `plugins/reasoning/skills/coder-handoff/SKILL.md`, each print a line.
- [ ] **The repository's required checks pass:**
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/check_eval_definitions.py`
  - `python3 tools/build_catalog.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - every `tests/test_*.py` under python3.12, then under python3.13, one at a time
  - `node --test site/test/`
  - `.github/skills/skills-verification-kit/scripts/verify doctor` and `check`, where every row is `passed` or
    `not run` for a tool missing here
  - `python3 tools/export_internal.py --out <new empty dir>` with its self-check

## Risks

| Risk | How it is handled |
| --- | --- |
| A repository set up before this plan stops being found | Discovery also reads legacy `verify-*` (Decision 1), and tests cover both |
| The kit still fires on "verify" requests | The description drops trigger phrases (Decision 2). Triggering is not measured, because real evals are out of scope; reported as unverified |
| `explore` disturbs the user's checkout or current run | Its own `.verify/explore-<seed>/` folder, plus `Setup:`/`Teardown:` in a temporary worktree; a test checks nothing else changed |
| The TLA+ model drifts from the `coder-handoff` text | `tests/test_handoff_spec.py`, and `specs/README.md` mapping each invariant to a rule; the model checks the protocol's design, not the code |
| The TLC download changes or fails in CI | The SHA-256 check fails the job loudly; locally the row is `not run` |
| The Mermaid diagram and the table disagree | `explore` and `doctor` refuse such an area, and a test covers it |
| The PR body passes GitHub's size limit | Decision 5 keeps the summary, the tables and the JSON, and names the file |
| The scope is large for one coder run | Do it in this order: 13 and 1–2, then 3–5, then 6, then 7–9, then 10–11, then 14. Commit after each; stop and report any concern instead of guessing |

## Open questions

None.
