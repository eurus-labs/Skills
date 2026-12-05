# Plan 31 — a public web page for the catalog, on GitHub Pages

Status: implemented
Date: 2026-12-03
Branch: `feat/site-public-catalog`
Baseline: `origin/main` at `0a7becaec27aa3a69937820c5810b5b0cc9e0d73` (plans 28, 29 and 30 and the Python 3.13
floor merged)
Target: a new `site/`, a new `tools/build_site.py`, a new `.github/workflows/pages.yml`, browser loading for
three extension modules (`theme.js`, `commands.js`, `catalog.js`); the extension's catalog when GitHub is
blocked (a bundled snapshot and a catalog source that may be a local file); `tools/build_catalog.py`; CI and
docs

## Goal

Someone without VS Code, or without this repository, can see what the marketplace offers. That means each
plugin, its skills, how well they score in evals, and the exact command that installs it in Copilot CLI or
Claude Code. They can also find the VS Code extension.

The page reads the same `catalog.json` as the extension and looks like it. It is published to GitHub Pages
on every change to `main`. Plan 27 deferred this page ("plan 28" there). The user chose, on 2026-12-03:
- GitHub Pages;
- all four contents: plugins, skills and install commands; eval scores; search and filter; and a link to
  the extension;
- the extension's design.

The same plan closes an edge case in the extension. Outside a checkout, it fetches the catalog from
`raw.githubusercontent.com`. On a network that blocks GitHub, a first run has no cached copy, so the store is
empty. After this plan the `.vsix` carries a snapshot of the catalog, and the catalog source can be a local
file or any `https://` URL, so the store always shows something. The user chose this, and chose to fold it
into this plan, on 2026-12-03.

## Decisions

1. **A static page in `site/`, with no dependencies and no build step.**
   - The files are `site/index.html`, `site/site.css`, `site/model.js` and `site/app.js`.
     - `model.js` is pure, with no DOM, so `node --test` loads it.
     - `app.js` draws the DOM.
   - There are no fonts, scripts or styles from other hosts.
   - Rejected: a framework or a bundler, because the repository's only other JavaScript, the extension, has
     neither, and the page is small.
2. **The page reads `./catalog.json` next to it.** The deployed site carries a copy of the root `catalog.json`
   from the same commit, so the page and its data always match. Rejected: fetching
   `raw.githubusercontent.com`, which is a second host for the CSP and can be newer or older than the page.
3. **Three extension modules also load in a browser, unchanged in behaviour.**
   - These are `extensions/vscode/src/theme.js`, `commands.js` and `catalog.js`. They give the palettes, the
     plugin marks, the score colours, the install commands, catalog validation, `summary`, `matches`,
     `KIND_LABEL` and `HELP_TEXT`.
   - Each keeps `module.exports` for Node. Where `module` is undefined, it sets one global instead:
     `EurusTheme`, `EurusCommands` or `EurusCatalog`.
   - `catalog.js` takes its two dependencies from `require` when it exists, and from those globals otherwise.
   - No other line changes. The extension's tests must still pass untouched.
   - Rejected: copying the logic into the site. Install commands and score rules would drift from the
     extension.
   - Rejected: reusing `html.js`. It builds webview markup tied to extension messages, and it uses Node's
     `crypto`.
4. **`tools/build_site.py` assembles the site.** It is stdlib-only Python.
   - `python3 tools/build_site.py --out <dir>` writes `index.html`, `site.css`, `model.js` and `app.js`.
     It also copies `catalog.json`, and the three modules under `vendor/`.
   - It refuses to write into an existing non-empty folder unless `--force` is given. It copies nothing else,
     so no test, no `.vsix` and no dotfile.
   - The Pages workflow and a local preview use the same command. Locally, after
     `python3 tools/build_site.py --out /tmp/site`, run `python3 -m http.server -d /tmp/site`.
5. **One page with hash routes.**
   - `#/` is the catalog, and `#/plugin/<name>` is a plugin.
   - The `<name>` must match the extension's `NAME` rule and be a plugin in the catalog; anything else shows
     the catalog.
   - Links are shareable, and no server routing is needed. Rejected: one HTML file per plugin, because that is
     a generator to maintain.
6. **What the page shows. It reuses the extension's layout and wording.**
   - **Header:** the marketplace name, the catalog date, and a theme switch with Stone, Charcoal and Black.
   - **Sidebar, which becomes a top list on narrow screens:**
     - every plugin, with its monogram mark, its skill count and version, and its eval score for the chosen
       host;
     - a search box using `catalog.matches`, which searches plugin name, description and skill names;
     - a host switch between Copilot CLI and Claude Code.
   - **Plugin page tabs:**
     - **Overview** has the description and the stats block from the extension's design: score, cases run,
       skills and version.
     - **Skills** lists each skill with its description and its eval cases by kind.
     - **Runs** shows the case results per host. Only trusted runs count toward a score. An untrusted latest
       run shows `partial` or `error`, and a case with no run shows `Not run`, as in the extension.
     - **Install** shows, for each host, the commands in order: the marketplace add, then the plugin install.
       They are built by `commands.build` and `commands.display`, and each has a Copy button.
   - **Extension section:** one line on what the VS Code extension adds, with a link to this repository's
     Releases page and to `extensions/vscode/README.md` for install steps.
   - English only.
7. **Safe by construction.**
   - All catalog text reaches the DOM through `textContent` or attributes set with `setAttribute`, and never
     through `innerHTML`.
   - The catalog passes `catalog.validateCatalog` before any of it is used. A file that fails, is missing or
     is over `MAX_BYTES` shows the error state from the extension's design, with a retry button.
   - `index.html` carries a CSP meta tag:
     `default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'`.
   - There are no inline scripts or styles.
8. **Theme and layout.**
   - **Theme:** Stone by default, from `EurusTheme.PALETTES` as CSS variables. The chosen theme is remembered
     in `localStorage`, inside `try`/`catch`; when storage is unavailable, the page still works with Stone.
   - **Layout:** it works from 360 px wide with no horizontal scroll. Every control can be reached by keyboard
     and shows the focus colour.
   - Rejected: following `prefers-color-scheme`, because the user set Stone as the default.
9. **Deploy with GitHub Actions.**
   - `.github/workflows/pages.yml` runs on a push to `main` that touches `site/**`, `catalog.json`,
     `tools/build_site.py`, the three modules or the workflow itself. It also runs on `workflow_dispatch`,
     and on a pull request that touches the same paths. A pull request runs only the build job: the deploy
     job has `if: github.event_name != 'pull_request'`.
   - Its build job runs `python3 tools/build_site.py --out _site`, then `actions/upload-pages-artifact@v3`.
   - Its deploy job runs `actions/deploy-pages@v4` in the `github-pages` environment. It has
     `permissions: pages: write, id-token: write`, and `concurrency: pages`.
   - Actions are pinned by major version, as `validate.yml` does.
   - **The user enables Pages once:** Settings → Pages → Source: GitHub Actions. Until then the deploy job
     fails, and the build job still proves the site assembles.
10. **Tests and CI.**
    - `site/test/*.test.js`, run with `node --test site/test/`, covers:
      - the browser path of the three modules: each is loaded with `vm` in a context without `module` or
        `require`, and its global equals its Node export;
      - route parsing, including hostile names;
      - search;
      - the install commands per host;
      - the score text for trusted, untrusted and missing runs.
    - `tests/test_build_site.py` checks:
      - the exact file list `build_site.py` writes;
      - that `catalog.json` in the output is byte-identical to the root copy;
      - the refusal to write into a non-empty folder.
    - In `validate.yml`, the `extension` job also runs `node --test site/test/`.
11. **Docs.**
    - Root `README.md` gets a "Browse online" link to `https://eurus-labs.github.io/Skills/`.
    - `AGENTS.md` changes its JavaScript line to name `site/` beside `extensions/vscode/`. `AGENTS.md` stays
      under 120 lines.
    - `.github/instructions/project/repo-layout.instructions.md` gets the same change.
    - `CHANGELOG.md` `[Unreleased]` → `Added` gets one line.
    - `extensions/vscode/README.md` explains the bundled catalog and how to point the extension at a local
      file, and the CHANGELOG line mentions it.
12. **The `.vsix` carries a snapshot of the catalog.**
    - `tools/build_catalog.py` writes the same bytes to `catalog.json` at the root and to
      `extensions/vscode/media/catalog.json`. `--check` fails when either is missing or out of date, and names
      the file. Both are committed, so the snapshot in a packaged `.vsix` is the catalog of that commit.
    - Rejected: copying the file at packaging time, because it adds a build step and a `.vsix` built by hand
      could miss it.
    - **Which catalog the extension shows when it is not in a checkout:**
      - first, the configured source (Decision 13);
      - if that fails, the cached copy from the last successful fetch, or the bundled snapshot, whichever has
        the higher `marketplace.version`. On a tie it uses the cache, because it was fetched.
    - When the cached copy or the snapshot is shown, the existing offline notice names which one it is:
      "Showing the catalog from an earlier visit" or "Showing the catalog built into this extension". It also
      says that installing still needs access to GitHub, and has a Try again button.
    - Rejected: showing the snapshot only when there is no cache, because an old cache would then hide a
      newer snapshot after an extension update.
13. **The catalog source can be a local file or any `https://` URL.**
    - The setting `eurusSkills.catalogUrl` keeps its name and its `machine` scope, so a workspace cannot
      redirect it. It accepts:
      - an `https://` URL (default `https://raw.githubusercontent.com/eurus-labs/Skills/main/catalog.json`);
      - an absolute file path;
      - a `file://` URI.
    - A local file is read with `fs`, under the same rules as a download:
      - the same 1 MB `MAX_BYTES` limit, checked before the file is read;
      - `parseCatalog` validation;
      - a failure becomes the same `offline` notice (missing or unreadable) or `rejected` notice (too big or
        invalid).
    - The following are rejected with a `rejected` notice that names the setting: a relative path, a `~`
      path, `http://`, and any other scheme. The package.json `pattern` and description change to match.
    - Rejected: a second setting for the file. One setting that says where the catalog comes from is simpler,
      and an empty value still means the default.
    - Installing still runs `marketplace add eurus-labs/Skills`. A local catalog does not make installs work
      without GitHub (Out of scope).

## Scope

In:

- New: `site/` (`index.html`, `site.css`, `model.js`, `app.js`, `test/`), `tools/build_site.py`,
  `tests/test_build_site.py` (beside the other Python tests, importing the tool from `tools/` as they do) and
  `.github/workflows/pages.yml`.
- The browser-loading guard in `extensions/vscode/src/theme.js`, `commands.js` and `catalog.js` (Decision 3).
- The `validate.yml` step, and the docs in Decision 11.
- The extension's catalog fallback and source setting (Decisions 12 and 13):
  - `extensions/vscode/src/extension.js` (`loadFromGithub`), `catalog.js` (local-file reading and the
    notice wording) and `package.json` (setting pattern and description);
  - the new `extensions/vscode/media/catalog.json`;
  - `tools/build_catalog.py` and its test, `tests/test_build_catalog.py`;
  - the extension tests.

Out:

- Enabling Pages in the repository settings, which is the user's job.
- A custom domain.
- Publishing the `.vsix` to a Release or to the VS Code Marketplace.
- Any change to `catalog.json`'s schema. `tools/build_catalog.py` only gains the second output.
- Installing plugins without GitHub, for example registering the marketplace from a downloaded folder or a
  zip. A later plan can add that if needed.
- Mirrors of the catalog on other hosts, such as a CDN. A mirror URL can still be set by hand in the setting.
- The public page on a network that blocks `github.io`.
- Running evals or installing anything from the page. It only shows commands to copy.
- Eval transcripts. The archive holds none, and they stay local.
- Analytics, cookies and tracking.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `catalog.json` (schema 1: `featured`, `hosts`, `marketplace`, `plugins`, `schemaVersion`), built by `tools/build_catalog.py` | Keep; copied into the site |
| `extensions/vscode/src/theme.js` (palettes, `mark`, `percent`, `scoreRole`) | Change only the export guard |
| `extensions/vscode/src/commands.js` (`build`, `display`, `NAME`, `MARKETPLACE`, `GITHUB_SOURCE`) | Change only the export guard |
| `extensions/vscode/src/catalog.js` (`validateCatalog`, `summary`, `matches`, `caseCounts`, `KIND_LABEL`, `HELP_TEXT`) | Change only the `require` and export guard |
| `extensions/vscode/src/html.js` and its webview CSS | Keep; the site has its own CSS following the same tokens and layout |
| `.github/workflows/validate.yml` jobs `validate` and `extension` | Add `node --test site/test/` to `extension` |
| GitHub Pages | Not enabled; the repository is public |
| `extension.js` `loadFromGithub`: fetch the configured URL, else the `globalState` cache, else no catalog (an empty store on a first run behind a block) | Change: add the bundled snapshot and the newer-of rule |
| `catalog.js` `fetchCatalogText` (https only, 1 MB, 15 s timeout) and `notices` (`offline`, `rejected`) | Keep; add local-file reading beside it, and reword the offline notice |
| `package.json` setting `eurusSkills.catalogUrl` (`pattern: ^https://`, `machine` scope) | Change the pattern and description; keep the name and the scope |
| `tools/build_catalog.py` (one output, `catalog.json`) | Add the second, byte-identical output |
| The `.vsix` (12 files) | Becomes 13 files, with `media/catalog.json` |

## Tech stack and constraints

Two deviations from the default, both needed by the page:
- `site/` is a second place with JavaScript, under the same rules as the extension: no dependencies and no
  build step.
- A second workflow file, for Pages.

`tools/build_site.py` and its test are stdlib-only Python 3.13+.

## Acceptance criteria

- [ ] `python3 tools/build_site.py --out /tmp/site` writes exactly the files in Decision 4, and its
  `catalog.json` equals the root one byte for byte. Running it again into the same folder without `--force`
  exits 1 and writes nothing. Checked by `python3 tests/test_build_site.py`.
- [ ] The three modules load in a `vm` context with no `module` or `require`, and expose the same functions
  as in Node. A browser-only change to a module would show up here. Checked by `node --test site/test/`.
- [ ] Route, search, install-command and score-text cases pass. They include a hostile route
  (`#/plugin/../x`, `#/plugin/<img src=x>`) that shows the catalog and no injected element, and an untrusted
  run that shows `partial`. Checked by `node --test site/test/`.
- [ ] In Chromium, served by `python3 -m http.server -d /tmp/site`, check each case below at 1280×800 and
  390×844, and each theme. Every case loads with no console error and no horizontal scroll at either width.
  Checked by a Playwright script the coder runs; screenshots and their console output go in the PR, not in
  the repository.
  - the catalog;
  - a plugin's four tabs;
  - a search that matches nothing;
  - a `catalog.json` that is missing or invalid, which shows the error state.
- [ ] Copying an install command puts exactly the text shown on the clipboard. For example,
  `claude plugin install planning@eurus-labs`, after
  `claude plugin marketplace add eurus-labs/Skills`. Checked in the same Playwright run.
- [ ] The `build` job of `pages.yml` succeeds on the pull request, and its `deploy` job is skipped there.
  Checked on the PR's check runs. The deploy job is not expected to pass on `main` before Pages is
  enabled.
- [ ] GitHub blocked, first run: with no cache and a fetch that fails, the store shows the bundled catalog
  and the notice "Showing the catalog built into this extension". With a cache whose `marketplace.version`
  is older than the snapshot's, it shows the snapshot; with an equal or newer one, it shows the cache.
  Checked by new cases in `node --test extensions/vscode/test/`.
- [ ] The catalog source:
  - an absolute path and a `file://` URI to a valid file load that catalog;
  - a missing file gives the offline notice;
  - a file over 1 MB or with invalid content gives the rejected notice, without reading past the limit;
  - a relative path, a `~` path, `http://` and `ftp://` are each rejected with a notice that names the
    setting.

  Checked by new cases in `node --test extensions/vscode/test/`.
- [ ] `python3 tools/build_catalog.py --check` fails, naming the file, when
  `extensions/vscode/media/catalog.json` differs from the root `catalog.json` by one byte, and passes after
  `python3 tools/build_catalog.py`. Checked by its test program.
- [ ] Apart from the guard (Decision 3) and the catalog fallback (Decisions 12 and 13), the extension's
  behaviour is unchanged. The repository's required checks pass:
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/build_eval_scaffolds.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - `python3 tools/build_catalog.py --check`
  - `for t in tests/test_*.py; do python3 "$t" || break; done`
  - `node --test extensions/vscode/test/ site/test/` on Node 22, and on Node 18 through `npx --yes node@18`
  - `npx --yes @vscode/vsce@4.1.1 package --skip-license` in `extensions/vscode`, confirming the `.vsix` has
    the previous 12 files plus `media/catalog.json`; delete it afterwards.

## Risks

| Risk | How it is handled |
| --- | --- |
| The export guard changes how the extension loads a module | The guard only adds a branch when `module` is undefined; the extension's tests and the `.vsix` file list are re-checked |
| A plugin description carries markup | `textContent` only, a strict CSP, and the hostile-route test |
| The deploy fails until Pages is enabled | Stated in the PR; the build job alone is the CI signal; the user enables Pages, then re-runs the workflow |
| The page and the extension drift in look | Both read `EurusTheme.PALETTES`; the screenshots are compared with the extension's design in review |
| Another branch merges first and touches CI, `AGENTS.md` or `CHANGELOG.md` | Rebase on the latest `main` before pushing; the conflicts are one-line edits |
| The bundled snapshot is old and shows plugins that changed | The notice says the catalog is built in and may be behind; the extension prefers a newer cache; each release carries the catalog of its commit |
| A local catalog path lets a user load a hostile file | The setting is `machine` scoped, so only the user can set it; the file goes through the same size limit and validation as a download, and the webviews render text only |
| A user expects installs to work offline after choosing a local file | The notice says installing still needs GitHub; offline install is listed as Out |

## Open questions

None.
