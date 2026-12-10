# Instructions

Path-scoped instructions for agents working **in this repository**. Copilot applies a file automatically when
the file being worked on matches its `applyTo` glob — no agent decision, no loading step.

[`CONTRIBUTING.md`](../../CONTRIBUTING.md) is the normative standard and explains *why* each rule exists, but it only
helps if the agent reads it first. These files carry the operative rules and are applied **mechanically, by path**.

## When each file applies

One row per file. "Applies when" is the kind of work that should bring the file to mind; each file repeats it in its
first paragraph. `tests/test_instructions.py` fails when a file is missing here, a row has no file, or an `applyTo`
differs from this table.

| File | `applyTo` | Applies when | Does not apply to |
| ---- | --------- | ------------ | ----------------- |
| `universal/safety.instructions.md` | `**` | You write, edit or run anything here, for example a script, a skill or a test input. | Nothing is exempt; `fixtures/` is the one place its secret rule does not report a planted value. |
| `universal/conduct.instructions.md` | `**` | You report on work or take an action here, for example saying a check passed or deleting a file. | Nothing is exempt. |
| `org/git-conventions.instructions.md` | `**` | You run a git command or write a commit message, a branch name or a pull request, for example `git commit` or `git rebase`. | Work that touches no git state; it does not say how to write code. |
| `domain/skill-authoring.instructions.md` | `**/SKILL.md` | You create or edit any `SKILL.md`, in a plugin or in `.github/skills/`, for example `write-tests` or `skills-verification-kit`. | The plugin-only rules (manifests, links that must stay inside a plugin folder) do not bind the project-local `.github/skills/skills-verification-kit/`, which is never installed. |
| `domain/manifests.instructions.md` | `**/plugin.json`, `**/marketplace.json`, `shared/materialization.json` | You edit a manifest, for example bumping a plugin's version or adding a plugin to the marketplace. | A skill's frontmatter (that is `skill-authoring`), and the root `README.md` catalog row. |
| `domain/scripts.instructions.md` | `tools/**/*.py`, `shared/**/*.py`, `plugins/**/*.py`, `.github/skills/**/scripts/**` | You write or edit Python that this repository ships or runs, for example `tools/validate.py` or the `skills-verification-kit` CLI. | Tests under `tests/`, and anything under `fixtures/`. |
| `project/repo-layout.instructions.md` | `**` | You add, move or generate a file, or decide where a rule or a check belongs, for example a new folder or a run of `materialize.py`. | The content of a skill or a script; it says where things live, not how to write them. |

## Which rule wins

No file here outranks another. `CONTRIBUTING.md` is the normative standard: where an instruction file disagrees with
it, `CONTRIBUTING.md` wins and the instruction file is the bug. A contradiction between two instruction files is also
a bug. Fix it by editing one of them; do not rank them, and do not rely on one file to cancel a contradictory one.

## Why there is no `fixtures/**` instruction

Deliberately absent. An instruction scoped to `fixtures/**` is injected automatically whenever anything under
that path is touched — and that includes a session where an agent is **being evaluated** on a scenario. The
glob cannot distinguish an author from a subject.

Two concrete failures follow, and both are self-defeating:

- Any rule that names what is planted in a scenario becomes a **partial answer key**, handed to the agent
  before it starts looking.
- "Never repair a fixture" is correct for a contributor and **wrong for the agent under test** — scenario 02
  is passed by correcting the wrong test's expected value.

Fixture rules therefore live in [`CONTRIBUTING.md`](../../CONTRIBUTING.md), which is read by authors and does
not auto-inject.

## These do not ship

Instruction files are repository configuration. They are **not** copied into an installed plugin and have no
effect on anyone who installs from this marketplace.

A rule that must hold when a skill runs on someone else's machine belongs in the `SKILL.md` body — see
[`project/repo-layout.instructions.md`](project/repo-layout.instructions.md).
