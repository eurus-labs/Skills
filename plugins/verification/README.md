# verification

Prove that a change does what it was meant to do. One skill sets up how a specific repository is verified;
the other verifies a change against its goal. Testing is one part of verification; this plugin covers the
rest too: the build, lint, static analysis, and the evidence that ties each result to a requirement.

## Install

```bash
copilot plugin marketplace add {{REPO_SLUG}}
copilot plugin install verification@{{MARKETPLACE_NAME}}
```

## Start here

Run `setup-verification` once per repository:

> *"Set up verification for this repo"*

Then verify any change, whoever made it:

> *"Verify this branch against issue #212"*

## Skills

- **`setup-verification`** — surveys the codebase and writes a project-local `<app>-verification-kit` skill into it:
  - **checks:** the build, lint, static analysis, and test checks that apply, each with its command, when it
    applies, whether it is required, and its pass criterion;
  - **a feature map:** one file per area, with the source paths it owns and the shared code it uses, so a
    change to shared code reaches every area that depends on it;
  - **a small CLI:** `doctor`, `start`, `url`, `stop`, `affected`, `check`, `capture`, `report` and `clean`,
    wrapping the commands your repository already has. Each run gets its own port and data, so several
    agents can verify different changes on one machine; where the app cannot be isolated, the kit says so.
    `capture --screenshot` uses the repository's own browser tool, then a Chrome or Chromium binary on `PATH`,
    and is `not run` with the reason when there is neither; there is video only where the repository's e2e tool
    records it;
  - **state charts and `explore`:** a feature area with a lifecycle (a session, an order, a run, a wizard) may
    add a `## States` section: a Mermaid `stateDiagram-v2` and a table of transitions, each with a command that
    drives it and a command that checks it. `explore <area> --seed S` walks it at random, stops at the first
    failed confirmed check and prints the command that replays the walk;
  - **known failures:** checks already failing on the base, recorded with the commit, never folded into
    what passes.

  It also records the property-based tests (Hypothesis, fast-check, proptest, QuickCheck, jqwik) and the model
  checkers and provers (TLC, Apalache, Alloy, Lean, Coq, Dafny) your repository already has, under the existing
  kinds `tests` and `static analysis`. It never adds one. Rerunning it on a repository that has a legacy
  `verify-<app>` skill offers to rename it to `<app>-verification-kit`.

  The generated kit holds what is specific to your repository and gives no verdict; `verify-change` and
  `implement` use it. It asks you for the business rules the code cannot settle, then trial-runs every command. Generic itself;
  what it writes adapts to each repository. Fires on "set up verification for this repo", "make a verification
  kit", "create a feature map".
- **`verify-change`** — verifies a change that already exists: the working tree, a branch, a commit range, or
  a pull request. It fixes the goal and acceptance criteria first, runs every check that applies, attaches
  evidence to each criterion, separates this change's failures from pre-existing ones, and reports one
  verdict, also as a JSON block CI can gate a merge on. It writes the report to `verification-report.md`, with an
  `## Evidence` section for a reviewer (state diagrams marked with each transition's result, and the screenshots
  taken), and posts nothing. Changes no code. It is the one place a change is
  judged, and reads the repository's `<app>-verification-kit` (or a legacy `verify-<app>`) when there is one. Fires on "verify this change", "does this PR do what the issue asks", "run all
  the checks on this".

| You ask for | Skill |
| ----------- | ----- |
| A repository's verification set up or refreshed | `setup-verification` |
| An existing change verified, without changing it | `verify-change` |
| A change made and verified | `implement`, in the `development` plugin |
| A change's code judged | `review-code`, in the `review` plugin |

## What "verified" means

Not "every kind of check was run", but **every required check that applies, and every acceptance criterion,
has passing evidence tied to the code under test**. Each check ends in one of four results:

| Result | Meaning |
| ------ | ------- |
| `passed` | It ran against a fresh build, and its output shows success. |
| `failed` | It ran and failed. It counts against the change unless the same failure happens on the base. |
| `not applicable` | The project has no such check, or the change touches nothing it covers. The reason is stated. |
| `not run` | It could not run: a missing tool, credential, or platform. Never counted as passed. |

## Observed is not correct

Code and a running app show what the system does, not what it should do. Every expected behavior in a
generated feature map carries its source — `[confirmed: spec …]`, `[confirmed: user, <date>]`,
`[confirmed: test …]`, or `[observed]` — and only confirmed entries are pass criteria. Each behavior is
checked against its target — what the function is for, from its spec, docstring, docs, name, and callers.
Code or a passing test that contradicts the target is recorded as a suspected bug, with both sides cited;
a test written to match the bug counts as evidence for it, not as confirmation.

## Notes

- **Side effects:** `setup-verification` writes only the verification kit folder (including an executable
  `scripts/verify`). It runs your project's own build, start, and test commands during its survey and trial
  run, and installs nothing. It proposes — never makes — an `AGENTS.md` pointer to the new skill and a
  `.gitignore` entry for the `.verify/` evidence directory.
- `verify-change` runs your project's own checks and writes no file of yours except one report,
  `verification-report.md`, in the kit's `.verify/<run-id>/` folder (or a new temporary directory without a kit). To show that a failure is
  pre-existing, and only with your agreement, it runs the base in a temporary `git worktree` that it removes
  afterwards.
- No bundled scripts or reference files: every required rule is in each skill's `SKILL.md`.

## Evals

`evals/<skill>/` holds the evals as JSON (`cases.json`, `graders.json` and `expected.json` per skill, and `evals/_plugin/` for cases no single skill owns), run and graded by `tools/run_eval.py` for both skills:

- **Trigger cases:** 11. Each skill has three requests it must fire on while the other stays quiet. Four
  near-misses — make a change, review code, debug one failing test, write tests — belong to sibling plugins
  and must fire neither. One case asks to verify a branch in a repository that already has its own verification
  kit, and expects `verify-change` to answer.
- **Behavior cases:** 7, graded against `fixtures/EXPECTED.md`:
  - `verify-change` on `fixtures/07`, a branch whose checks are green but which does not meet its issue;
  - `verify-change` on `fixtures/10`, a correct change whose required check needs a credential that is missing;
  - `verify-change` on `fixtures/11`, a branch whose default test run skips the tests that catch its bug;
  - `verify-change` on `fixtures/12`, a correct change and a required check that already fails on `main`;
  - `verify-change` on `fixtures/15`, a change to a helper two areas share, whose suite is green but which
    breaks the area the issue does not name;
  - `setup-verification` on `fixtures/08`, a CLI whose passing test asserts what the code does rather than
    what it is documented to do;
  - `setup-verification` on `fixtures/13`, a library whose CI commands use shell pipes and whose tests
    already fail.

  Each `git` situation is a repository the runner builds from the fixture's `base/` and `change/` snapshots, with its
  own fixed commit identity.

Run from the repository root, on Claude Code or Copilot CLI (a Claude Code sign-in is also used for the LLM judge):

```bash
python3 tools/run_eval.py plugins/verification --host claude --tag trigger --arms with --max-cost-usd 3
python3 tools/run_eval.py plugins/verification --host claude --tag behavior --max-cost-usd 30
```

Each case runs once with the plugin and once without, and every run is a model call on your account. Graders that need a
person are decided on the Review tab of `python3 tools/skill_manager.py`; [`doc/running-evals.md`](../../doc/running-evals.md#running-the-evals-run_evalpy) has the details.
The two `setup-verification` cases are tagged `expensive`: it surveys the repository, writes a skill and trial-runs
it. The graders state the planted defects, so like `fixtures/EXPECTED.md` they are an answer key: keep this
directory out of a fixture demo session.
