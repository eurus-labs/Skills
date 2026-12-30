# Skills

[Agent Skills](https://docs.github.com/en/copilot/concepts/agents/about-agent-skills) for GitHub Copilot,
grouped into installable lifecycle **plugins**. They also work in Claude Code and any other skills-compatible agent.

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
copilot plugin install verify@eurus-labs
```

Then just ask — the matching skill loads on its own:

> *"Define metrics for this offer"* · *"Run ODD on this feature"* · *"Write tests for `src/parser.py`"* · *"Document this repo"*

Swap `verify` for any plugin below. `add` takes the repository; everything after it takes the marketplace
name, **`eurus-labs`** (case-sensitive), the same as the GitHub org. Inside an interactive session, use
`/plugin install verify@eurus-labs`.

In Claude Code:

```bash
claude plugin marketplace add eurus-labs/Skills
claude plugin install verify@eurus-labs
```

## Plugins

| Plugin | Skills | What it's for |
| ------ | ------ | ------------- |
| [`discovery`](plugins/discovery/) | `define-metrics`, `empirical-check`, `analyze-requirements`, `derive-software-requirements`, `group-epics`, `design-solution`, `write-plan`, `coder-handoff` | Frame work before building: define real-world success metrics and kill bars, run cheap pre-build probes against principles and goals, analyze requirements into `SYS-`/`SWR-`/`E-`, compare designs, write plans, and hand approved plans to a coder. The plan names the coder's tier, never a model. For planning sessions on a strong-tier model. Never changes product code directly |
| [`build`](plugins/build/) | `odd`, `implement`, `port-repository` | Build features, bug fixes, and refactors with clear outcomes and executable proof: implementation from a request or approved plan with one bounded interview when underspecified (`implement`), explicit Outcome-Driven Development on request (`odd`), or porting outside code without its traces while keeping required license notices (`port-repository`) |
| [`verify`](plugins/verify/) | `write-tests`, `review-tests`, `debug-failing-test`, `review-code`, `review-ui`, `setup-review-rules`, `setup-verification`, `verify`, `validate` | Test, review, and verify changes in whatever framework the repo already uses: write/audit/debug tests, review code and UI (WCAG 2.1 AA), generate review rules, set up `.github/verification/`, verify changes with evidence, and validate work maps. **Only the testing skills can install your project's test runner** — with your agreement, never unattended |
| [`govern`](plugins/govern/) | `write-task-card`, `judge-plan`, `build-card`, `judge-change`, `run-living-process`, `calibrate-judges`, `ask-owner`; agents `plan-judge`, `change-judge`, `card-coder` | Run the LivingProcess workflow: write and freeze a task card, judge the card independently, build it, judge the change independently, and let the Clerk confirm every step happened in order on the merging commit. Cards hold results and limits, a small low-risk change needs no card, and each step names a tier, never a model. Shadow mode by default. `ask-owner` puts a question to the owner as a short ask, sent as a short message or a one-screen page |
| [`docs`](plugins/docs/) | `document-codebase`, `plan-presentation`, `build-deck`, `verify-deck`, `validate-presentation`, `workflow-slides-blocks`; agents `presentation-orchestrator`, `presentation-planner`, `presentation-builder`, `presentation-reviewer` | Write architecture docs, product manuals, or template-driven docs checked against real code and dependency evidence; plan, build, check, and validate presentations and workflow slides on your company template. **Presentation skills require python-pptx, Pillow and defusedxml**, which they never install |
| [`skill-authoring`](plugins/skill-authoring/) | `evaluate-skill`, `port-skill` | Evaluate Agent Skills on static structure, triggering, and behavior via `tools/run_eval.py` (or `claude plugin eval` elsewhere), and port outside skills or plugins into a marketplace cleanly with license and safety checks |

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
Bundled scripts never install packages. The one exception is the testing skills inside `verify` (`write-tests`,
`review-tests`, `debug-failing-test`), which can install your project's existing test runner: they tell you first,
ask before anything that rewrites your files, and never run where no one can be asked (CI, coding agents, `-p` mode,
subagents). See [`plugins/verify/README.md`](plugins/verify/README.md#installing-packages).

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
