# Plan 39 — Remove the VS Code extension

Status: implemented
Date: 2026-12-08
Branch: `chore/repo-remove-vscode-extension`
Baseline: `main` at `57656c6`
Target: `extensions/vscode/`, `site/`, `tools/build_catalog.py`, `tools/build_site.py`, CI workflows, docs

## Goal

The repository no longer contains or maintains the VS Code extension. The user decided this on 2026-12-08, after
a version bump in plan 37 broke one of the extension's tests. Plugins are installed with the CLIs or the Skill
Manager (`tools/skill_manager.py`), and both stay. So does the public catalog page `site/`. Nothing else may break.

## Decisions

1. **Delete `extensions/vscode/` entirely.** That covers the sources, tests, `package.json`, `.vscodeignore`,
   README, icon and `media/catalog.json`.
   - It was never published: it is not on the VS Code Marketplace, and no GitHub Release has a `.vsix` attached.
     So nobody installed it from us, and removing it needs no deprecation step.
   - The old plans in `doc/` that mention it stay as history, unedited.
   - Rejected: keeping it unmaintained. Its tests pin catalog details and break on unrelated changes, as plan 37
     showed.
2. **Move the three modules the public page uses into `site/`**, unchanged apart from the paths:
   - `theme.js`, `commands.js` and `catalog.js` move to `site/src/` with `git mv`;
   - their tests and data move to `site/test/` (`theme.test.js`, `commands.test.js`, `commands.json`,
     `catalog.test.js`, `fixture.js`).
   - `site/model.js`, `site/test/*.js`, `tools/build_site.py` (its vendor list) and `tests/test_build_site.py` read
     them from `site/src/`.
   - A test that only exercises the extension host is deleted with it. Any part of a moved test that needs
     `vscode` or `extension.js` is deleted too, and the PR names what was dropped.
   - Rejected: trimming catalog.js code that only the extension used, such as `file://` catalog sources. That is a
     separate clean-up; this plan only moves files.
3. **`tools/build_catalog.py` writes `catalog.json` only.** The `SNAPSHOT` copy and its `--check` branch go, and
   `tests/test_build_catalog.py` drops the snapshot tests. The other tests keep passing.
4. **The Skill Manager keeps its behavior.** Only text that names the extension changes: its docstring line about
   the extension running it headless. The two tests in `tests/test_skill_manager.py` that compare against
   `extensions/vscode/test/commands.json` read `site/test/commands.json` instead.
5. **CI.**
   - In `.github/workflows/validate.yml`, the `extension` job becomes a `site` job running
     `node --test site/test/` on Node 18 and 22, with its comment rewritten. The required `verify` job keeps its
     name and its dependencies on the renamed job.
   - `.github/workflows/pages.yml` watches `site/**` and no longer lists the three extension paths.
6. **Docs say the same thing everywhere.** Each of these drops the extension and names `node --test site/test/`
   as the JavaScript test command:
   - `AGENTS.md`: the "only JavaScript" line becomes `site/` only;
   - `CONTRIBUTING.md`;
   - `.github/instructions/project/repo-layout.instructions.md`;
   - `README.md`: the "VS Code extension" section is removed, and the Skill Manager is pointed to for installing;
   - `site/index.html`: the link to the extension's install steps is replaced by the root README's install
     section.

   `CHANGELOG.md` gets an entry.
7. **Merge order with the open work.**
   - Plan 38's branch is merged first if its review passes.
   - Then this plan's branch is rebased onto `main` and merged.
   - Plan 37's branch is rebased after this one, and its failing extension test goes away with the extension. A
     coder run then re-checks plan 37 against the new `main`.
   - This plan's coder does not touch the plan 37 or plan 38 branches.

## Scope

In:

- Delete `extensions/vscode/`, moving `site/src/` and the `site/test/` files as Decision 2 says.
- `tools/build_catalog.py`, `tools/build_site.py`, `tools/skill_manager.py` (docstring only), and
  `tests/test_build_catalog.py`, `tests/test_build_site.py`, `tests/test_skill_manager.py`.
- `.github/workflows/validate.yml` and `.github/workflows/pages.yml`.
- `AGENTS.md`, `CONTRIBUTING.md`, `README.md`, `.github/instructions/project/repo-layout.instructions.md`,
  `site/index.html` and `CHANGELOG.md`.
- `catalog.json`, only if `build_catalog.py` output changes (it should not).

Out:

- The Skill Manager's behavior and API.
- The public page's behavior and look.
- Old plans in `doc/`.
- Plans 37 and 38 and their branches.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `extensions/vscode/` (src: `catalog.js`, `commands.js`, `engine.js`, `evalview.js`, `extension.js`, `html.js`, `theme.js`; 10 test files; `media/catalog.json`) | Remove, after moving the three modules and their tests (Decision 2). |
| `site/model.js` lines 7–9, `site/test/browser.test.js` line 13, `site/test/model.test.js` lines 10, 11 and 119 | Change the paths to `site/src/` and `site/test/`. |
| `tools/build_site.py` lines 36–38 (vendor list) | Change the paths. |
| `tools/build_catalog.py` `SNAPSHOT` (line 37) and docstring lines 4 and 18 | Remove the snapshot. |
| `tests/test_build_catalog.py` lines 276–309, `tests/test_build_site.py` lines 67 and 80–81, `tests/test_skill_manager.py` lines 451–454 and 601–607 | Change or remove. |
| `.github/workflows/validate.yml` lines 100–121, `.github/workflows/pages.yml` lines 16–27 | Change (Decision 5). |
| `AGENTS.md` line 116, `CONTRIBUTING.md` lines 121–124, `README.md` lines 90–99, `repo-layout.instructions.md` lines 14–16, `site/index.html` line 38 | Change (Decision 6). |

## Tech stack and constraints

Default. The public page stays plain JavaScript, with no dependency and no build step beyond `tools/build_site.py`.

## Acceptance criteria

- [ ] **The extension is gone.** `extensions/` does not exist, and `git grep -n "extensions/vscode"` matches only
  `doc/plan-*.md` and `CHANGELOG.md`'s history. Checked by `git grep`.
- [ ] **The public page still builds and passes its tests from the new place.** Checked by:
  - `node --test site/test/`, which passes with the moved theme, commands and catalog tests;
  - `python3 tools/build_site.py`, which builds;
  - `python3 tests/test_build_site.py`.
- [ ] **The build fails loudly on a missing module.** If `site/src/catalog.js` is missing, `tools/build_site.py`
  fails with its existing error rather than building a broken page. Checked by `tests/test_build_site.py`.
- [ ] **`build_catalog.py` writes only `catalog.json`.** `--check` passes, and `catalog.json` is unchanged.
  Checked by `python3 tools/build_catalog.py --check` and `python3 tests/test_build_catalog.py`.
- [ ] **The Skill Manager is unchanged.** Its command-table tests read `site/test/commands.json`. Checked by
  `python3 tests/test_skill_manager.py`.
- [ ] **CI runs the site tests on Node 18 and 22.** The required check `verify` still depends on every job. Checked
  by reading `validate.yml`, and by the CI run on the PR.
- [ ] **No doc tells a reader to use or test the extension.** Checked by `git grep -n -i "vscode\|VS Code"`
  outside `doc/plan-*.md` and `CHANGELOG.md`; each hit left is explained in the PR.
- [ ] **The repository's required checks pass.** Checked by:
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - `python3 tools/build_catalog.py --check`
  - `python3 tools/check_eval_definitions.py`
  - `for t in tests/test_*.py; do python3 "$t" || break; done`
  - `node --test site/test/`

## Risks

| Risk | How it is handled |
| --- | --- |
| The public page breaks because it shared code with the extension | The modules move first, unchanged. The site tests, the build test and the Pages build on the PR must pass. |
| A test is lost that covered code the page still uses | `theme`, `commands` and `catalog` tests move with their modules. The PR lists every deleted test file and why it is extension-only. |
| CI's required check breaks when the job is renamed | `verify` keeps its name; only its `needs` list changes. |
| Someone had built a `.vsix` locally | It keeps working as it is but gets no updates. The CHANGELOG says the extension was removed and points to the Skill Manager. |
| Conflicts with plans 37 and 38, which touch the snapshot and the extension tests' counts | Merge order of Decision 7. The later branch rebases and drops its extension edits. |

## Open questions

None.
