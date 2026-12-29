# Skills

[Agent Skills](https://docs.github.com/en/copilot/concepts/agents/about-agent-skills) for GitHub Copilot,
grouped into installable **plugins**. They also work in Claude Code and any other skills-compatible agent.

## Browse online

No checkout needed: **[eurus-labs.github.io/Skills](https://eurus-labs.github.io/Skills/)** lists every plugin with
its skills, its eval scores on Copilot CLI and Claude Code, and the exact commands that install it. It is built from
[`catalog.json`](catalog.json).

## Quick start

### Skill Manager

Start with Skill Manager to browse the marketplace, manage plugins and run skill evals. Run these
commands to open it in your browser:

```bash
git clone https://github.com/eurus-labs/Skills.git
cd Skills
python3 tools/skill_manager.py
```

On Windows, use `python` in place of `python3`.

- **Skills** — choose Copilot CLI or Claude Code, register the marketplace, then install or update a plugin.
  Install and sign in to the host you want to use.
- **Evals** — choose a plugin in the sidebar to view its skills, cases and results. Open a case to run it on
  either host. See the [Skill Manager guide](doc/running-evals.md#the-skill-manager).
- **Review** — the grader questions a person must decide after a run, started with
  `python3 tools/run_eval.py plugins/<plugin> --host claude` (or `copilot`). See
  [Running the evals](doc/running-evals.md#running-the-evals-run_evalpy).

### Install from the CLI

```bash
copilot plugin marketplace add eurus-labs/Skills
copilot plugin install testing@eurus-labs
```

Then just ask — the matching skill loads on its own:

> *"Write tests for `src/parser.py`"* · *"Why is this test red?"* · *"Review my changes"* · *"Document this repo"*

Swap `testing` for any plugin below. `add` takes the repository; everything after it takes the marketplace
name, **`eurus-labs`** (case-sensitive), the same as the GitHub org. Inside an interactive session, use
`/plugin install testing@eurus-labs`.

In Claude Code:

```bash
claude plugin marketplace add eurus-labs/Skills
claude plugin install testing@eurus-labs
```

## Plugins

| Plugin | Skills | What it's for |
| ------ | ------ | ------------- |
| [`testing`](plugins/testing/) | `write-tests`, `review-tests`, `debug-failing-test` | Write, audit, and debug tests in the framework the repo already uses. **Can install your project's test runner** — with your agreement, never unattended |
| [`review`](plugins/review/) | `review-code`, `review-ui`, `setup-review-rules` | Review code against Google's Standard of Code Review, and the rendered interface against WCAG 2.1 AA; generate a repo's agent/review rules files |
| [`docs`](plugins/docs/) | `document-codebase` | Write architecture docs, a product manual, or your own template, every claim checked against the real dependency graph; check existing docs against a template |
| [`development`](plugins/development/) | `implement`, `port-repository` | Implement a feature, fix, or refactor, or build an approved plan, and verify it against the request with evidence for every check. Port an outside library or repository into an internal one without its traces, keeping the notices its license requires |
| [`planning`](plugins/planning/) | `analyze-requirements`, `derive-software-requirements`, `group-epics` | Turn a requirement into work: analyse it against the previous version, the DoD and the code, settling every unclear point with the PO through one DoU file; derive software requirements from the final analysis; group them into epics. No code is changed |
| [`reasoning`](plugins/reasoning/) | `design-solution`, `write-plan`, `coder-handoff` | Plan a change without coding: advice and design in the conversation, a plan written to a file on its own branch, and the hand-off of the approved plan to a coder subagent with a review and the pull request. The plan names the coder's tier, never a model. For planning sessions on a strong-tier model |
| [`verification`](plugins/verification/) | `setup-verification`, `verify`, `validate` | Give a repo its own code-first verification harness (declarative checks and ownership in `.github/verification/manifest.json`, executable probes and CLI, thin feature specs), verify any change, codebase release, or feature area against its goal with one verdict, and validate with a work map that every problem has a plan, a merged pull request and proof |
| [`skill-authoring`](plugins/skill-authoring/) | `evaluate-skill`, `port-skill` | Evaluate Agent Skills: static structure, whether they trigger on the right requests, and whether they beat no skill on tasks with known answers, via `tools/run_eval.py` (or `claude plugin eval` elsewhere). Port an outside skill or plugin into a marketplace: license check, safety review, no traces of the origin, registered with its evals |
| [`presentation`](plugins/presentation/) | `plan-presentation`, `build-deck`, `verify-deck`, `validate-presentation`, `workflow-slides-blocks`; agents `presentation-orchestrator`, `presentation-planner`, `presentation-builder`, `presentation-reviewer` | Prepare a whole presentation: plan the talk and its outline, build the slides on your company template without breaking its look, check the deck, validate it for the audience and prepare the Q&A; or draw one workflow slide as visual blocks. **Requires python-pptx, Pillow and defusedxml**, which it never installs |
| [`living-process`](plugins/living-process/) | `write-task-card`, `judge-plan`, `build-card`, `judge-change`, `run-living-process`, `calibrate-judges`, `ask-owner`; agents `plan-judge`, `change-judge`, `card-coder` | Run the LivingProcess workflow: write and freeze a task card with the person, have an independent judge check the card, build it, have a second independent judge check the change against the frozen card, and let the Clerk (a stdlib script) confirm every step happened in order on the merging commit. Cards hold results and limits, a small low-risk change needs no card, and each step names a tier, never a model. Shadow mode by default. `ask-owner` puts a question to the owner as a short ask, sent as a short message or a one-screen page |
| [`odd`](plugins/odd/) | `odd` | Run Outcome-Driven Development (ODD): inspect current state, clarify intent, observable output, must-fail cases, hard constraints, and proof bar in one short interview (max 5 questions), build freely within those limits, and prove every criterion with executable evidence. Standalone lightweight alternative to `living-process` |

<details>
<summary><b>Other ways to install, and troubleshooting</b></summary>

- **Unmerged branch:** `copilot plugin marketplace add eurus-labs/Skills#some-branch` — `#`, not `@`.
- **Local checkout:** `copilot plugin marketplace add .` — the directory, not the manifest file.
- **VS Code:** search `@agentPlugins` in Extensions, or run **Chat: Plugins**.
- **One skill, no CLI:** copy `plugins/<plugin>/skills/<skill>/` into `.github/skills/`, `.claude/skills/` or
  `.agents/skills/` (one repo), or `~/.copilot/skills/` / `~/.agents/skills/` (all projects).
- **Manage:** `copilot plugin marketplace list|browse|update|remove`, `copilot plugin list|update|uninstall`.

| Symptom | Fix |
| ------- | --- |
| `Available plugins: none` | `copilot plugin marketplace update eurus-labs`; for an unmerged branch, re-add with `#branch` |
| `Marketplace "eurus-labs" already registered` | `update`, or `remove` then `add` |
| `File not found: marketplace.json` with doubled paths | Pass the directory containing `.github/plugin/`, e.g. `.` |
| `Repository not found` on a ref | Use `owner/repo#ref`, not `@` |
| Plugins listed as `...@CopilotBox` or `...@eurus-skills` | Registrations from before the marketplace was renamed: `copilot plugin marketplace remove CopilotBox --force` (or `eurus-skills`), then `add` again |

</details>

## Safety

Skills are injected into an agent's context and are **not verified by GitHub** — review anything you install.
Bundled scripts never install packages. The one exception is `testing`, which can install your project's
existing test runner: it tells you first, asks before anything that rewrites your files, and never runs where no
one can be asked (CI, coding agents, `-p` mode, subagents). See
[`plugins/testing/README.md`](plugins/testing/README.md#installing-packages).

## Contributing

Read [`CONTRIBUTING.md`](CONTRIBUTING.md); AI agents read [`AGENTS.md`](AGENTS.md) first. A new plugin needs an
entry in [`.github/plugin/marketplace.json`](.github/plugin/marketplace.json) **and** a row in the table above.
Content shared between plugins lives in [`shared/`](shared/) and is copied in by `tools/materialize.py` — edit
the source, never the copies. [`fixtures/`](fixtures/) holds deliberately broken projects for evaluating the
plugins; [`doc/running-evals.md`](doc/running-evals.md) shows how to run the evals on Claude Code and on
Copilot CLI. Before committing:

```bash
python3 tools/validate.py && python3 tools/materialize.py
for t in tests/test_*.py; do python3 "$t" || break; done
```
