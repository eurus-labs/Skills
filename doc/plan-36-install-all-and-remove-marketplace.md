# Plan 36 — Install all and Remove marketplace in both install UIs

Status: implemented
Date: 2026-12-07
Branch: `feat/install-marketplace-bulk-actions`
Baseline: `main` at `76286b7`
Target: the install screens of the VS Code extension (`extensions/vscode/`) and of the Skill Manager
(`tools/skill_manager.py`, page in `tools/build_eval_board.py`)

## Goal

A person can set up or clean up the whole `eurus-labs` marketplace in one step, on Copilot CLI and on Claude
Code, from either install screen:
- **Install all** puts every plugin of the marketplace on the host.
- **Remove marketplace** takes the marketplace and every plugin installed from it off the host.

Today the extension has only Update all. The Skill Manager's Install all runs `install` for all nine plugins,
including the ones already installed, and neither screen can remove the marketplace.

The user also asked whether Claude plugins get installed automatically. The planner checked and found nothing in
this repository that does that:
- no `.claude/settings.json` with `enabledPlugins` or `extraKnownMarketplaces`;
- no plugin declares `dependencies`;
- `marketplace add` only registers;
- both screens run an install only after a confirmation.

This plan changes none of that, and each new action is confirmed too.

## Decisions

1. **Both screens get both actions.** The user chose this on 2026-12-07, because the two screens share one command
   set (`extensions/vscode/test/commands.json` pins the arguments of both).
   - Rejected: one screen only, because the screens would then drift apart.
2. **A new command, `marketplace-remove`,** builds `<exe> plugin marketplace remove eurus-labs` on both hosts.
   - It is added to `extensions/vscode/src/commands.js` (`ACTIONS`, `build`, `validate`) and to
     `tools/skill_manager.py` (`plugin_command`), and pinned for both hosts in `extensions/vscode/test/commands.json`.
   - Claude Code gets no `--scope`: `claude plugin marketplace remove --help` says that omitting it removes the
     marketplace from every scope.
   - It takes no options from the page.
3. **Remove marketplace uninstalls first** (the user chose this on 2026-12-07). One confirmation runs these steps in
   order, and stops at the first failure:
   1. `uninstall <plugin>@eurus-labs` for every plugin the host lists from this marketplace, including a plugin
      the checkout no longer has (a renamed one);
   2. `marketplace-remove`.

   A failed uninstall therefore leaves the marketplace registered, and the person can retry. Both runners already
   stop at a failure: the extension's `runInTerminals` goes on only after exit 0, and the Skill Manager's
   `run_commands` returns `failed`.
   - The confirmation is a danger dialog. Like Uninstall it can never be skipped: `canSkip` is false, and
     `eurusSkills.confirmInstalls: false` does not apply to it.
   - With no plugin installed, the step list is just `marketplace-remove`.
   - Rejected: removing only the marketplace. What a CLI does with the plugins installed from a removed
     marketplace is unverified and could differ between hosts.
4. **Install all covers the plugins that are not ready yet** (the user chose this on 2026-12-07):
   - a plugin in the catalog that the host does not list gets `install`;
   - a plugin the host lists but has disabled gets `enable`;
   - an installed, enabled plugin is skipped, whatever its version (Update all handles versions).

   It needs a registered marketplace. With nothing to do, the button is not shown in the extension and is
   disabled in the Skill Manager.
   - It goes through one confirmation that lists every command. Like Install, it can be skipped with
     `confirmInstalls: false` in the extension.
   - Rejected: running `install` for all nine plugins (today's Skill Manager behavior). Installing an installed
     plugin again does nothing useful, and leaves a disabled plugin still disabled.
5. **The step list is computed by the program that runs the commands, never by the page.**
   - The extension host builds it from `S.catalog` and `S.installed`. Each step still goes through
     `commands.validate`, so uninstall and enable are checked against the host's own listing, as now.
   - The Skill Manager adds two `/api/install` actions, `install-all` and `marketplace-remove`. The page sends
     only `{host, action}`, and the server builds the list from `installed()` and the catalog.
   - The existing per-plugin `install` / `update` / `uninstall` / `enable` requests do not change.
   - Rejected: the page sending a plugin list for these actions. The server would have to re-check a list it can
     compute itself.
6. **Mixed batches get their own wording.** `describeRequests` (extension) and the Skill Manager's confirm line
   title these batches by intent, not by the first request's action:
   - Install all: "Install all: N plugins in <host>?". The command list shows each `install` and `enable`.
   - Remove marketplace: "Remove the eurus-labs marketplace from <host>?". The body says the installed plugins are
     uninstalled first, and the command list shows every step.
7. **Placement.**
   - **Extension sidebar:** when the selected host has the marketplace registered, a row under the host switch
     holds Install all, with the count of plugins it would act on, and a quiet danger Remove marketplace button.
     It follows the styles of the existing Update all row (`html.js` `.updateall`).
   - **Skill Manager Skills tab:** the existing Install all header button takes Decision 4's meaning. The
     marketplace card gets a Remove marketplace button next to Update marketplace, shown only when the marketplace
     is registered.
   - The English and Vietnamese strings are added to `build_eval_board.py`'s two string tables.
   - Rejected: putting them on the extension's plugin page. That page is about one plugin.
8. **After a batch, both screens re-read what is installed**, as they already do after an install. A screen whose
   marketplace is gone shows the existing "not registered" state.

Changes below were made by the user on 2026-12-08 after hand-off, from review of the first implementation
(be9e78a). They amend Decisions 3 and 5 where they conflict.

9. **Claude plugins at project or local scope: refuse and show the commands** (changed by the user on 2026-12-08
   after hand-off).
   - Verified by the planner with Claude Code 2.1.337: `claude plugin list --json` gives each plugin a `scope`
     (`user`, `project` or `local`) and, for project and local, a `projectPath`. `claude plugin uninstall <id>`
     defaults to `--scope user` and fails for a project-scope plugin; `claude plugin uninstall <id> --scope project`,
     run in that project folder, succeeds.
   - Both programs keep each Claude plugin's `scope` and `projectPath` when reading the listing, without changing
     what existing callers see otherwise.
   - Remove marketplace on Claude Code: if any `eurus-labs` plugin is listed at `project` or `local` scope, nothing
     runs. The refusal names each such plugin, its scope and its project folder, gives the exact command to run
     there (`cd "<projectPath>" && claude plugin uninstall <name>@eurus-labs --scope project`), and says the runner
     does not edit a project's settings, which may be shared with a team. User-scope plugins are handled as before.
   - Install all is unchanged: a plugin listed at any scope counts as listed. Copilot is unchanged.
   - Rejected: running `--scope project` ourselves, because that edits a project's settings file the team may share.
10. **A listing error refuses both bulk actions** (changed by the user on 2026-12-08 after hand-off). When
    `plugin list --json` fails while the marketplace listing succeeds, the Skill Manager's `installed()` returns the
    marketplace with no plugins and an `error`; Remove marketplace would then schedule only the unregister step and
    Install all would install everything. The Skill Manager refuses both actions when the host entry has `error`,
    saying the install state could not be read and to refresh. In the extension a failed listing already gives
    `state: 'error'`, which is not `ready`; a test pins it.
11. **The Skill Manager's confirmation shows exactly what will run** (changed by the user on 2026-12-08 after
    hand-off; amends Decision 5 for the Skill Manager).
    - When the person clicks Install all or Remove marketplace, the page re-reads `/api/installed` before showing the
      confirmation, and shows the steps it computed from that fresh read.
    - The page sends those steps as `expect`, a list of `[action, plugin]` pairs, the last remove step as
      `["marketplace-remove", null]`. The server still computes the steps itself from `installed()` and runs them
      only if they equal `expect`; otherwise it refuses with "the installed plugins changed since this page showed
      them; review the new list and confirm again" and runs nothing, and the page refreshes and shows the new list.
      A request without `expect` for these two actions is refused. The server never runs a step list taken from
      the page.
    - The extension builds, shows and runs one list in the extension host, so it is unchanged; a test asserts that
      the dialog's commands equal the commands run.
12. **Wording** (changed by the user on 2026-12-08 after hand-off). The Skill Manager job title uses the singular
    for one step ("install all: 1 plugin").

## Scope

In:

- `extensions/vscode/src/commands.js`: `marketplace-remove`.
- `extensions/vscode/src/extension.js`:
  - the `install-all` and `remove-marketplace` sidebar messages;
  - building the step lists;
  - the `describeRequests` wording;
  - `canSkip` and `danger`.
- `extensions/vscode/src/catalog.js` and `extensions/vscode/src/html.js`: the sidebar model and the new row.
- `extensions/vscode/test/` (`commands.json`, `commands.test.js`, `extension.test.js`, `html.test.js`,
  `catalog.test.js` as needed) and `extensions/vscode/README.md` if it lists the actions.
- `tools/skill_manager.py`:
  - `plugin_command`;
  - the `/api/install` actions `install-all` and `marketplace-remove`;
  - the module docstring.
- `tools/build_eval_board.py`: the Skills tab buttons, the confirm line, and the strings.
- `tests/test_skill_manager.py` and `tests/test_build_eval_board.py` if it covers the Skills tab.
- `CHANGELOG.md`.

Out:

- The public page (`site/`). It shows copyable commands and runs nothing.
- `marketplace add` / `update` and the per-plugin buttons, which keep their behavior.
- Uninstall all in the Skill Manager stays as it is.
- Any setting that installs plugins on its own, such as `enabledPlugins` or `extraKnownMarketplaces`. None is added.
- Plan 35's eval runner (`tools/run_eval.py`).

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `extensions/vscode/src/commands.js` `ACTIONS`, `build`, `validate`, `display`, `VERB` | Add `marketplace-remove` |
| `extensions/vscode/src/extension.js:546` `onSidebarMessage` (`update-all` builds a batch from `catalogs.listRows`) | Add `install-all` and `remove-marketplace` the same way |
| `extensions/vscode/src/extension.js:374` `describeRequests` (wording from the first request), `:398` `askInstall`, `:427` `runInTerminals` (stops after a non-zero exit) | Change the wording and skip rule for the two batches; keep the stop-at-failure behavior |
| `extensions/vscode/src/html.js:344` the Update all row, `:290` dialog `canSkip` / `danger` | Add the new row; reuse the dialog |
| `extensions/vscode/test/commands.json` pins both hosts' arguments | Add `marketplace-remove` for both hosts |
| `tools/skill_manager.py:233` `plugin_command`, `:771`–`:782` `/api/install` actions, `:246` `run_commands` (stops at a failure), `:274` `installed()` | Add `marketplace-remove`; add `install-all` and `marketplace-remove` actions computed server-side |
| `tools/build_eval_board.py:1182` marketplace card, `:1207` header Install all (`data-all` = all nine), `:1405` click handler, `:706` / `:756` strings | Install all sends `{action: "install-all"}`; add Remove marketplace; add strings |
| `tests/test_skill_manager.py:450` `class Install` with a fake host executable | Extend for the new actions |
| CLI help: `claude plugin marketplace remove [--scope]` (2.1.337), `copilot plugin marketplace remove` (1.0.121) | Used as in Decision 2 |

## Tech stack and constraints

Default:
- the extension and the site JavaScript have no dependencies and no build step, and only `extension.js` imports
  `vscode`;
- the Skill Manager is stdlib-only Python 3.13+.

Coders make no real model calls; nothing here calls a model.

## Acceptance criteria

- [ ] **Command.** `marketplace-remove` builds `["plugin", "marketplace", "remove", "eurus-labs"]` on both hosts, in
  both programs.
  - Checked by `node --test extensions/vscode/test/` (`commands.json` pins it), and by a `tests/test_skill_manager.py`
    test that compares `plugin_command` with `commands.json`.
- [ ] **Install all lists only what is not ready.** For a host with one plugin missing, one disabled, and the rest
  installed and enabled, the step list is exactly one `install` and one `enable`, and the confirmation lists those
  two commands.
  - Checked by a test in each program: `extension.test.js`, and `test_skill_manager.py` through `/api/install` with
    the fake host.
- [ ] **Install all does nothing with nothing to do.** With everything installed and enabled, the extension shows no
  Install all button, and the Skill Manager's button is disabled. A direct `install-all` request is refused with a
  message and runs nothing.
  - Checked by `html.test.js` / `extension.test.js` and `test_skill_manager.py`.
- [ ] **Remove marketplace order.** With two plugins listed (one of them stale), the steps are two `uninstall` and
  then `marketplace remove`. The dialog is a danger dialog with no "Don't ask again", and it is shown even when
  `confirmInstalls` is false.
  - Checked by `extension.test.js` and `test_skill_manager.py`.
- [ ] **Failure keeps the marketplace.** When the fake host fails the first `uninstall`, no later step runs and the
  job ends `failed`.
  - Checked by `test_skill_manager.py` (fake host exits non-zero) and `extension.test.js` (a terminal closing with
    exit 1 starts no next step).
- [ ] **Guards.**
  - Both actions are refused without a registered marketplace, and refused when the host's executable is not on
    PATH.
  - The Skill Manager ignores any `plugins` field sent with `install-all` or `marketplace-remove`.
  - Checked by `test_skill_manager.py` and `extension.test.js`.
- [ ] **Project and local scope (Decision 9).** In both programs, with a `eurus-labs` plugin listed at project or
  local scope on Claude Code, Remove marketplace runs nothing and the message names the plugin, its scope and its
  project folder and contains `cd "<projectPath>" && claude plugin uninstall <name>@eurus-labs --scope project`.
  With only user-scope plugins it still works; Install all and Copilot are unchanged. (Changed by the user on
  2026-12-08 after hand-off.)
  - Checked by `extension.test.js`, `commands.test.js` and `test_skill_manager.py`.
- [ ] **Listing error (Decision 10).** With `plugin list --json` failing while the marketplace listing succeeds,
  both actions are refused and nothing runs, in both programs. (Changed by the user on 2026-12-08 after hand-off.)
  - Checked by `extension.test.js` (state `error`) and `test_skill_manager.py`.
- [ ] **Confirmation equals execution (Decision 11).** The Skill Manager runs the steps only when `expect` equals
  its own computation: a matching `expect` runs; a host state that changed between page and server, a missing
  `expect` and a forged `expect` are refused and run nothing; the page re-reads `/api/installed` before it confirms
  and sends the steps it showed. In the extension the dialog's commands equal the commands run. (Changed by the
  user on 2026-12-08 after hand-off.)
  - Checked by `test_skill_manager.py`, `test_eval_board.py` and `extension.test.js`.
- [ ] **Real run** by the planner during review, against the real CLIs with throwaway config folders, so nothing
  touches the person's setup:
  - Claude Code with `CLAUDE_CONFIG_DIR=<tmp>`; Copilot with `COPILOT_HOME=<tmp>`, if it can work without signing in.
  - Steps through the Skill Manager API: register the marketplace from the checkout, run Install all, check that
    `plugin list` shows all nine, then Remove marketplace, and check that `plugin list` and
    `plugin marketplace list` show no `eurus-labs`.
  - A host that cannot do this here is reported as unverified, with the reason.
- [ ] **Required checks.**
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - `python3 tools/build_catalog.py --check`
  - `python3 tools/check_eval_definitions.py`
  - `for t in tests/test_*.py; do python3 "$t" || break; done`
  - `node --test extensions/vscode/test/ site/test/`
  - The listing of `find plugins -path '*evals/results/*' -maxdepth 4 -type d` is the same before and after the
    tests.

## Risks

| Risk | How it is handled |
| --- | --- |
| A batch half-runs and leaves plugins without their marketplace | Uninstalls go first and the run stops at the first failure, so the marketplace stays until every uninstall succeeds (Decision 3). |
| The installed list is stale when the person clicks | The step list is computed when the request arrives, from the current `installed()` / `S.installed`. A plugin already gone makes `uninstall` fail, which stops the run and leaves the marketplace for a retry. |
| A page forges a destructive batch | The page sends only `{host, action}`. The server or extension host builds and validates every step, and the actions cannot skip confirmation. |
| `confirmInstalls: false` silently removes everything | Remove marketplace is never skippable, as with Uninstall (Decision 3). |
| Copilot's `marketplace remove` behaves differently from Claude's | Plugins are uninstalled first on both hosts, so the result does not depend on it. The real run checks both, where possible. |
| A Claude plugin is installed at project or local scope | Remove marketplace refuses and shows the per-project command, because `uninstall` defaults to user scope and fails there, and the runner does not edit a team's project settings (Decision 9; changed by the user on 2026-12-08 after hand-off). |
| The plugin listing fails, so the host looks empty | Both actions are refused when the listing has an error (Decision 10; changed by the user on 2026-12-08 after hand-off). |
| The confirmation list is stale when the person confirms | The page re-reads before it confirms and sends `expect`; the server runs only an equal list (Decision 11; changed by the user on 2026-12-08 after hand-off). |
| The real run changes the planner's own Claude Code setup | It uses `CLAUDE_CONFIG_DIR` and `COPILOT_HOME` pointing at temporary folders. |

## Open questions

None.
