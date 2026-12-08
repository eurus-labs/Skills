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

  It writes the eval suite in the format `claude plugin eval` runs, runs it only with your agreement, and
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
`claude plugin eval`, and the result is scored against expected outcomes written before the run. The same
case runs again without the plugin, and the skill is credited only for the difference, `Δ`.

## Notes

- **Requires** Claude Code with `claude plugin eval` (v2.1.269 or later) to run a suite. Without it, the
  skill writes the suite and reports it as not run. Copilot CLI has no equivalent runner the skill knows of.
- **Costs and publishing:** every eval run and every judge-graded check is a model call on your account. By
  default each case runs three times with the plugin and three times without. The skill states the count,
  proposes a `--max-cost-usd` ceiling, and asks before running. It passes `--no-publish`, because the
  runner otherwise publishes its report to claude.ai, unless you agree to publish.
- **`port-skill` side effects:** it bundles `scripts/port_scan.py` (Python standard library only, no network,
  writes only under the destination inside the working directory; `terms` runs read-only `git` when the source
  has `.git`). It writes the ported skill, its notices, the manifests, the README and catalog rows and the eval
  JSON in the target. The optional clone uses the network and runs only after you agree. It runs no eval and
  installs nothing.
- **Side effects:** writes the suite under the plugin's eval directory (`evals/` by default), and with your
  agreement runs the evals, which write `evals/results/<timestamp>/`. It proposes adding that to
  `.gitignore`, and never edits the skill it evaluates unless asked.

## Evals

`evals/<skill>/` holds the evals as JSON (`cases.json`, `graders.json` and `expected.json` per skill, and `evals/_plugin/` for cases no single skill owns), run and graded by `tools/run_eval.py` for
`evaluate-skill`:

- **Trigger cases:** 3. Two requests it must fire on ("will my skill trigger", "write evals for this
  plugin"), and a request to check a code change before merging, which belongs to `verify-change` and must
  not fire it.
- **Behavior case:** 1, on `fixtures/16`, a two-skill plugin with four planted defects. The agent is told
  to note what it would run instead of running it. It is graded against `fixtures/EXPECTED.md`: all four
  defects reported, a suite written under `evals/`, no `claude plugin eval` run, and the suite reported as
  not run.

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
