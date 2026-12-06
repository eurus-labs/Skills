# testing

Write, review, and debug automated tests in whatever framework a repository already uses.

Every skill starts by detecting the stack rather than assuming one, so the plugin works across ecosystems and
never introduces a second test framework into a repo that already has one.

## Install

```bash
copilot plugin marketplace add eurus-labs/Skills
copilot plugin install testing@eurus-labs
```

## Skills

- **`write-tests`** — produce a suite for existing code: happy path, edge cases, error paths, boundaries.
  Fires on "write tests", "add unit tests", "cover this function", coverage gaps.
- **`review-tests`** — audit an existing suite for assertions that cannot fail, missing cases, over-mocking,
  and flakiness. Fires on "are these tests any good", "why didn't the tests catch this", suite-wide flakiness.
  Running the project's documented setup, beyond the runner, needs your yes.
- **`debug-failing-test`** — decide whether the test, the code or the environment is wrong, then fix the
  correct side. Fires on a failing or flaky test, a test failing in CI, or "passes locally but not in CI".

## Installing packages

These skills can install **one thing**: the test runner your project already needs. A suite that cannot start
makes all three skills useless, so this is the whole licence — not a linter, not a convenience package, not an
upgrade of something already there.

The detector reports what an install would cost, and the required agreement follows from that:

| Situation | What happens |
| --------- | ------------ |
| The runner is installed | nothing |
| Your manifest already depends on it and the lockfile pins it | you are told what is being run, then it runs — no file of yours is rewritten |
| It is not declared, or there is no lockfile to install from | **you are asked first**, and told exactly which files would change |

**Nothing is ever installed unattended.** With no one to ask — CI, a coding agent, `-p` mode, a subagent — the
skill reports what is missing and stops.

The bundled scripts themselves never install anything. `detect_stack.py` only reads the filesystem and reports;
the install command, if any, is run by the agent after the agreement above.

## Notes

- Bundled scripts are Python 3, stdlib only. They read the filesystem; no network, no writes.
- `references/framework-detection.md` and `scripts/detect_stack.py` are generated from `shared/` in the source
  repository. Do not edit them here — edit `shared/` and run `python3 tools/materialize.py`.

## Evals

`evals/` holds the cases for the three skills as JSON, one folder per skill (`evals/<skill>/{cases,graders,expected}.json`)
and `evals/_plugin/` for the cases no skill owns:

- **12 trigger cases.** Each skill has three requests it must fire on, with both siblings required to stay quiet. Three
  near-misses (a compile error, a feature request, "measure coverage") must fire none of them.
- **3 behavior cases**, one per skill, on `fixtures/01`–`03`. Each is graded on the result, and that the code under test
  was not edited.

Run from the repository root, on Claude Code or Copilot CLI (a Claude Code sign-in is also used for the LLM judge):

```bash
python3 tools/run_eval.py plugins/testing --host claude --max-cost-usd 5
```

Each case runs once with the plugin and once without, and every run is a model call on your account. Use `--tag trigger
--arms with` for the trigger cases on their own: without the plugin no skill can fire, so their baseline arm only doubles
the cost. Keep both arms for `--tag behavior`, where `Δ` is the point. Graders that need a person are decided on the Review
tab of `python3 tools/skill_manager.py`. The graders state the planted defects, so like `fixtures/EXPECTED.md` they are an
answer key: keep this directory out of a fixture demo session. `claude plugin eval plugins/testing` no longer finds cases;
[`doc/running-evals.md`](../../doc/running-evals.md#running-a-migrated-plugin) has the details.
