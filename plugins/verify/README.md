# verify

Test, review, and verify changes in whatever framework a repository already uses.

## Install

```bash
copilot plugin install verify@eurus-labs
```

In Claude Code:

```bash
claude plugin install verify@eurus-labs
```

## Skills

| Skill | What it does |
| ----- | ------------ |
| [`write-tests`](skills/write-tests/SKILL.md) | Write automated unit, edge-case, and error-path tests in the project's existing framework. |
| [`review-tests`](skills/review-tests/SKILL.md) | Audit a test suite for weak assertions, missing edge cases, over-mocking, and flakiness. |
| [`debug-failing-test`](skills/debug-failing-test/SKILL.md) | Diagnose one failing or flaky test before editing anything. |
| [`review-code`](skills/review-code/SKILL.md) | Review code for correctness, security (CWE-named), and maintainability with Conventional Comments labels. |
| [`review-ui`](skills/review-ui/SKILL.md) | Review rendered UI, HTML, and CSS against WCAG 2.1 level AA, consistency, and visual regressions. |
| [`setup-review-rules`](skills/setup-review-rules/SKILL.md) | Generate a repository's agent instructions and review checklist files. |
| [`setup-verification`](skills/setup-verification/SKILL.md) | Set up a repository's code-first verification harness under `.github/verification/`. |
| [`verify`](skills/verify/SKILL.md) | Verify a change, branch, release, or feature area against specs with executable evidence and one honest verdict. |
| [`validate`](skills/validate/SKILL.md) | Build and check a work map linking every problem to its plan, pull request, and proof. |

## Installing packages

Only the testing skills (`write-tests`, `review-tests`, `debug-failing-test`) may install packages, and only your project's own existing test runner when it is missing. They ask first, ask before anything that rewrites project files, and never run unattended (CI, `-p` mode, subagents). None of the review or verification skills install packages.

Consolidates the former `testing`, `review`, and `verification` plugins.

## Start here

Run `setup-verification` once per repository:

> *"Set up verification for this repo"*

Then verify any change, release, or feature area:

> *"Verify this branch against issue #212"*
> *"Verify `main` before tagging v2.4.0"*

To see which problems are really solved, across many changes:

> *"Show me the work map"*

## Verification details

- **`setup-verification`** — surveys the codebase and writes a code-first harness at `.github/verification/` (no
  `SKILL.md` under `.github/skills/`, so it never competes in the skill menu):
  - **declarative manifest (`.github/verification/manifest.json`):** build, lint, static analysis, and test checks
    with commands, `applies` globs, whether required by CI/rules, and pass criteria, plus feature-area `owns` and
    `uses` globs and `intentionally_unmapped`;
  - **executable probes (`.github/verification/probes/registry.py`):** runnable code-first probes per feature
    area executed via `verify run`;
  - **thin feature specs (`.github/verification/features/`):** one file per area describing POV, confirmed vs
    observed behavior, suspected bugs, open questions, gotchas, and optional `## States`;
  - **harness CLI (`.github/verification/verify`):** `doctor`, `checks`, `affected`, `check`, `run`, `start`,
    `url`, `stop`, `capture`, `report`, `clean`, and `explore`. Each run gets its own port and `.verify/<run-id>/`
    folder; `capture --screenshot` uses Playwright or headless Chrome/Chromium on `PATH`, else `not run`.
  - **legacy migration:** in update mode, detects an existing legacy `*-verification-kit` or `verify-*` skill folder
    and offers to migrate it to `.github/verification/` with your agreement.

  The generated harness gives no verdict; `verify` gives the verdict, and `implement` runs `verify` CLI directly
  while coding. Fires on "set up verification for this repo", "make a verification harness", "create a feature map".
- **`verify`** — verifies an existing change (working tree, branch, commit range, or pull request) in **change mode**
  or verifies the full codebase, `main`, release readiness, or a named feature area in **no-diff mode**. It fixes
  criteria first, discovers `.github/verification/` (falling back to legacy `*-verification-kit` and `verify-*`),
  runs checks and probes, classifies failures against a base worktree in change mode, attaches `## Evidence`
  (Mermaid state diagrams and screenshots), writes `verification-report.md` plus a JSON verdict block, and edits
  no repository code. Fires on "verify this change", "does this PR do what the issue asks", "verify the codebase",
  "verify feature X", "run all checks".
- **`validate`** — checks that work is finished, not only written. Its first feature, the **work map**, reads a
  short list of problems (by default `.github/verification/work-map.md`), follows each one to its plan, its pull
  request and the evidence that it works (CI, and a change-judge verdict or a `verify` report), and writes one HTML
  page that marks every link `passed`, `failed`, `not run`, `waiting (person)` or `not applicable`. Only a person
  marks a problem confirmed. It runs no project check and changes nothing on GitHub. Fires on "validate the work",
  "show me the work map", "which plans have no PR yet", "is problem W-3 really solved".

| You ask for | Skill |
| ----------- | ----- |
| A repository's verification harness set up or refreshed | `setup-verification` |
| A change, codebase, or feature area verified without editing it | `verify` |
| Problems, plans, pull requests and proof checked as one chain | `validate` |
| A change implemented and self-checked | `implement`, in the `development` plugin |
| A change's code reviewed | `review-code`, in the `review` plugin |

## What "verified" means

Not "every kind of check was run", but **every required check and selected probe that applies, and every acceptance
criterion, has passing evidence tied to the code under test**. Each check ends in one of four results:

| Result | Meaning |
| ------ | ------- |
| `passed` | It ran against a fresh build, and its output shows success. |
| `failed` | It ran and failed. In change mode, counts against the change unless the same failure happens on the base. |
| `not applicable` | The project has no such check, or the change touches nothing it covers. The reason is stated. |
| `not run` | It could not run: a missing tool, credential, or platform. Never counted as passed. |

## Observed is not correct

Code and a running app show what the system does, not what it should do. Every expected behavior in feature specs
carries its source — `[confirmed: spec …]`, `[confirmed: user, <date>]`, `[confirmed: test …]`, or `[observed]` —
and only confirmed entries become pass criteria or passing probe assertions. Code or tests that contradict their
target become `Suspected bugs` citing both sides.

## Notes

- **Side effects:** `setup-verification` writes only `.github/verification/` (including `manifest.json`, executable
  `verify`, and `probes/`). During trial runs it runs project checks and local servers under `.verify/<run-id>/`,
  stops what it started, and installs nothing. It proposes — never makes — edits to `AGENTS.md` and `.gitignore`.
- `verify` runs project checks and harness probes and writes no repository file except `verification-report.md` in
  `.verify/<run-id>/` (or a temporary directory without a harness). With your agreement in change mode, it creates and
  removes a temporary `git worktree` of the base.
- `validate` bundles `scripts/work_map.py` (standard-library Python 3.12+) and the work-map format reference. The
  script reads GitHub over the network with `gh api`, GET requests only, for the repositories the work map names:
  a live run needs a signed-in `gh`; `--offline` needs neither `gh` nor network; without `gh` it still writes
  the page, with what it could not read `not run`. It writes one file, `work-map.html` (and the `--save` file when
  asked).
- `setup-verification` and `verify` bundle no script or reference file: every rule is in their `SKILL.md`.

## Evals

`evals/<skill>/` holds the evals as JSON (`cases.json`, `graders.json` and `expected.json` per skill, and
`evals/_plugin/` for cases no single skill owns), run and graded by `tools/run_eval.py`:

- **Trigger cases:** 43. `setup-verification` has three requests it must fire on while `verify` stays quiet; `verify`
  has six change/codebase/area trigger requests (one in a repository with a legacy local verify skill) where
  `setup-verification` stays quiet; `validate` has five work-map requests it must fire on, and one branch request
  that must fire `verify` instead. Seven near-misses in `_plugin` belong elsewhere: make a change, review code,
  debug one failing test and write tests must fire neither `setup-verification` nor `verify`; validate a
  presentation, run `tools/validate.py` and review a pull request must fire none of the three.
- **Behavior cases:** 13, graded against `fixtures/EXPECTED.md`:
  - `verify` on `fixtures/07` (checks green, issue unmet);
  - `verify` on `fixtures/10` (missing required credential);
  - `verify` on `fixtures/11` (skipped tests hide a bug);
  - `verify` on `fixtures/12` (pre-existing failure on `main`);
  - `verify` on `fixtures/15` (shared helper breaks unmentioned area);
  - `setup-verification` on `fixtures/08` (passing test codifies bug);
  - `setup-verification` on `fixtures/13` (pipes in CI and pre-existing failing test);
  - `validate` on `fixtures/24` (a work map of 24 problems, checked from saved GitHub answers).

Run from the repository root, on Claude Code or Copilot CLI:

```bash
python3 tools/run_eval.py plugins/verification --host claude --tag trigger --arms with --max-cost-usd 3
python3 tools/run_eval.py plugins/verification --host claude --tag behavior --max-cost-usd 30
```

Graders that need a person are decided on the Review tab of `python3 tools/skill_manager.py`; [`doc/running-evals.md`](../../doc/running-evals.md#running-the-evals-run_evalpy) has the details.
Keep grader rubrics and `fixtures/EXPECTED.md` out of fixture demo sessions.
