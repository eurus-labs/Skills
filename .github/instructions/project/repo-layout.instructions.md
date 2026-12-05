---
applyTo: "**"
priority: P4
description: What this repository is and how it is laid out — a plugin marketplace with no application, the source-versus-generated split, which files are authored and which are produced by tooling, and the checks that gate a commit.
---

# Repository Layout — Project (P4)

## What this repository is

A **plugin marketplace**. It ships plugins; each plugin bundles one or more Agent Skills.

There is no application here — no build, no runtime, no dependencies to install. The exceptions are
`extensions/vscode/`, a plain-JavaScript VS Code extension, and `site/`, the static public catalog page that
`tools/build_site.py` assembles for GitHub Pages. Neither has dependencies or a build step; both are tested with
`node --test extensions/vscode/test/ site/test/`. Everywhere else, do not look for a `package.json` to run, and do not add a
toolchain unless explicitly asked. The deliverable is Markdown and JSON, plus Python that is standard library by
default. A third-party import is possible but
narrow: optional, with a working stdlib fallback, and named in the allowlist in
[`scripts.instructions.md`](../domain/scripts.instructions.md). No bundled script may *require* a package to
be installed before it runs.

That is a rule about the scripts this repository ships, not about what a skill may do in the user's project.
A skill can run the project's own package manager where its `SKILL.md` says so — `testing` installs the test
runner a repository already needs, under the consent rules in
[`universal/safety.instructions.md`](../universal/safety.instructions.md). The line being drawn is that our
scripts run on a clean machine with no install step.

Agent Skills are an open standard. Nothing here may use syntax specific to one vendor.

## Layout

```
AGENTS.md                     entry point for agents working in this repo
CONTRIBUTING.md               the normative authoring standard
.github/
  copilot-instructions.md     repository-wide instructions
  instructions/               these files — path-scoped instructions
  plugin/marketplace.json     the marketplace manifest
shared/                       SOURCE for content used by more than one plugin — never installed
  materialization.json        which shared/ files each skill bundles, and where
tools/
  materialize.py              copies shared/ into the plugins that declare it
  validate.py                 structural checks — run before every commit
plugins/
  _template/                  scaffolding; not a real plugin
  <plugin>/
    .github/plugin/plugin.json
    skills/<skill>/SKILL.md
fixtures/                     deliberately broken projects for evaluating the plugins
```

## Source versus generated

`shared/` is **source only** and is never installed. `tools/materialize.py` copies its contents into each
skill that lists them in `shared/materialization.json`, and **those copies are committed** — a plugin installs standalone
and cannot reach back into the repository.

- Files carrying a `GENERATED` banner are produced by tooling. Never hand-edit one.
- To change generated content: edit the file under `shared/`, run `python3 tools/materialize.py`, and commit
  both the source and the regenerated copies.
- `tools/validate.py` fails on drift between a source and its copies.

## Where a rule belongs

| Kind of rule | Home |
| ------------ | ---- |
| Applies to agents working **in this repository** | `.github/instructions/` and `AGENTS.md` |
| Explains *why* an authoring rule exists | `CONTRIBUTING.md` |
| Must ship **inside an installed plugin** | The `SKILL.md` body, via `shared/` + materialize |

The third row is the one that catches people. Nothing in this repository's root reaches a user's machine, so a
rule that must hold at runtime cannot live in `AGENTS.md`, `CONTRIBUTING.md`, or these instruction files.

## Before committing

```bash
python3 tools/validate.py        # manifests, frontmatter, links, catalog, drift
python3 tools/materialize.py     # regenerate copies after editing shared/
```

`validate.py` must exit 0. It is the gate, and it subsumes the manual checks.
