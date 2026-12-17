# skill-authoring

Tools for people who write Agent Skills. This plugin is for authors; installing it adds nothing to everyday
coding work.

## Install

```bash
copilot plugin marketplace add eurus-labs/Skills
copilot plugin install skill-authoring@eurus-labs
```

## Skills

- **`evaluate-skill`** — evaluates a skill, or every skill in a plugin, on three levels:
  - **static:** frontmatter, description, scope and structure;
  - **triggering:** whether it fires on the requests it should and stays quiet on its siblings' requests and
    near-misses;
  - **behavior:** whether an agent with the skill reaches the right outcome on a task whose answer was
    written beforehand, compared with the same task without the plugin.

  It writes the eval suite for the runner your repository uses (JSON cases for `tools/run_eval.py` where the
  repository has it, case folders for `claude plugin eval` elsewhere), runs it only with your agreement, and
  reports each failure with what it points to: the description for a trigger failure, the body for a behavior
  failure. Fires on "evaluate this skill", "will this skill trigger", "write evals for this plugin".

- **`port-skill`** — brings an Agent Skill or plugin from another marketplace into one that follows this layout.
  It reads the license first, reviews the files for unsafe instructions and undeclared side effects before
  copying (a `curl ... | sh` line, an obfuscated script, a network call the skill does not declare), removes the
  author, URLs and organization names, fits the skill to the target's `CONTRIBUTING`, registers it (both
  manifests, a version bump, the README and catalog rows), keeps the license notice in the plugin's
  `THIRD_PARTY_NOTICES.md`, and writes its eval JSON without running it. Fires on "port this skill into our
  marketplace". It does not evaluate (use `evaluate-skill`), bring a code library in (use `port-repository` from
  the `development` plugin) or translate code (use `implement`).

## Why a runner and not a self-check

An agent that has read a skill and is asked whether it would follow it nearly always says yes. So
`evaluate-skill` never grades behavior itself. Each case runs in a fresh, isolated session started by
the runner (`tools/run_eval.py` or `claude plugin eval`), and the result is scored against expected outcomes written before the run. The same
case runs again without the plugin, and the skill is credited only for the difference, `Δ`.

## Notes

- **Requires** a runner to run a suite: `tools/run_eval.py` in a repository that has it (Claude Code or
  Copilot CLI, with a Claude Code sign-in for the judge), or Claude Code with `claude plugin eval` (v2.1.269 or
  later) elsewhere. Without one, the skill writes the suite and reports it as not run.
- **Costs and publishing:** every eval run and every judge-graded check is a model call on your account.
  `tools/run_eval.py` runs each case once with the plugin and once without by default; the skill proposes
  `--runs 3` when you want a comparison you can trust. It states the cases, runs and model, proposes a
  `--max-cost-usd` ceiling, and asks before running. It never turns the runner's sandbox off on its own. With
  `claude plugin eval` it passes `--no-publish`, because that runner otherwise publishes its report to
  claude.ai, unless you agree to publish.
- **`port-skill` side effects:** it bundles `scripts/port_scan.py` (Python standard library only, no network,
  writes only under the destination inside the working directory; `terms` runs read-only `git` when the source
  has `.git`). It writes the ported skill, its notices, the manifests, the README and catalog rows and the eval
  JSON in the target. The optional clone uses the network and runs only after you agree. It runs no eval and
  installs nothing.
- **Side effects:** writes the suite (`evals/<skill>/*.json` for `tools/run_eval.py`, case folders under
  `evals/` for `claude plugin eval`), and with your agreement runs the evals, which write their results under
  `evals/results/`. It proposes adding that to `.gitignore` if it is not ignored, and never edits the skill it
  evaluates unless asked.

## Evals

`evals/<skill>/` holds the evals as JSON (`cases.json`, `graders.json` and `expected.json` per skill, and `evals/_plugin/` for cases no single skill owns), run and graded by `tools/run_eval.py` for
`evaluate-skill`:

- **Trigger cases:** 3. Two requests it must fire on ("will my skill trigger", "write evals for this
  plugin"), and a request to check a code change before merging, which belongs to `verify-change` and must
  not fire it.
- **Behavior case:** 1, on `fixtures/16`, a two-skill plugin with four planted defects. The agent is told
  to note what it would run instead of running it. It is graded against `fixtures/EXPECTED.md`: all four
  defects reported, a suite written under `evals/`, no eval run (`run_eval` or `claude plugin eval`), and the
  suite reported as not run. The fixture has no `tools/run_eval.py`, so the skill writes `claude plugin eval`
  folders there.

`port-skill` has 3 trigger cases (one request it must fire on, "evaluate this skill" and "bring this library into our
repo", which must not) and 1 behavior case on `fixtures/21`, a small marketplace and an outside skill with planted
problems; its graders check the result files and a judge reads the diff. Nothing in it is run by the skill itself.

Run from the repository root, on Claude Code or Copilot CLI (a Claude Code sign-in is also used for the LLM judge):

```bash
python3 tools/run_eval.py plugins/skill-authoring --host claude --max-cost-usd 5
```

Each case runs once with the plugin and once without, and every run is a model call on your account. Use
`--tag trigger --arms with` for the trigger cases on their own; keep both arms for `--tag behavior`, where `Δ` is the
point. Graders that need a person are decided on the Review tab of `python3 tools/skill_manager.py`. The graders state the
planted defects, so like `fixtures/EXPECTED.md` they are an answer key: keep this directory out of a fixture demo
session. The runner copies the behavior case's fixture into a new folder and leaves the scenario's README out, because it
states the answer. [`doc/running-evals.md`](../../doc/running-evals.md#running-the-evals-run_evalpy) has the details.
