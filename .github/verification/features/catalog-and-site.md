# Catalog and site

`catalog.json`, the generated summary of every plugin, skill, eval case and archived score, and the static public page in `site/` that reads it.

## Sub-features
- catalog-build: `python3 tools/build_catalog.py` writes `catalog.json` from the marketplace file, each plugin manifest, the eval cases and `plugins/*/evals/archive/`; `--check` writes nothing and exits 1 when the file is stale.
- featured: `tools/featured.json` (`plugin`, `note`, `text`) names the plugin the featured card shows; a plugin that is not in the marketplace fails the build.
- site-build: `python3 tools/build_site.py --out <dir>` assembles the page: the files of `site/`, `catalog.json` and three modules from `site/src/`.
- page: `site/index.html` with `app.js`, `model.js` and `site.css`: a plugin list with search, a host switch, a theme switch and a detail area.
- site-tests: `node --test site/test/` loads the page's scripts without a browser.

## How to get to it (user POV)
- A visitor opens the published page, which is the output of `build_site.py`; the page fetches `catalog.json` from its own folder.
- A contributor rebuilds `catalog.json` after changing a skill description, a plugin version, an eval case or the archive.

## Driving it
- `$V run catalog-and-site` builds the site into `.verify/<run-id>/probe-site`, serves it on `127.0.0.1:0`, verifies HTTP 200 on `/index.html` and `/catalog.json`, stops the server, and runs `catalog-fresh`, `pages-site`, and `site-tests-node22`.
- Manual flow: `$V start site`, then `$V capture index -- curl -sf '{url:site}/index.html'` → expect exit 0 and an HTML document; `$V capture catalog -- curl -sf '{url:site}/catalog.json'` → expect the same bytes as the root `catalog.json`.
- `$V capture shot --screenshot '{url:site}/index.html'` for a picture, where Playwright is installed; otherwise it is `not run`.
- `$V check catalog-fresh pages-site site-tests-node22`.
- Failure path: `python3 tools/build_site.py --out <a folder that already holds files>` → expect exit 1 and `is not empty; nothing was written. Use --force to replace the site files in it.`

## Expected behavior
- `python3 tools/build_catalog.py --check` on a fresh tree prints `catalog.json is up to date` and exits 0. [observed]
- After a skill description changes, `--check` prints `catalog.json is out of date. Run: python3 tools/build_catalog.py` and exits 1. [confirmed: test tests/test_build_catalog.py::Output.test_check_fails_after_a_skill_description_changes_and_names_the_fix]
- Writing twice changes no byte and holds no timestamp; `--check` writes nothing. [confirmed: test tests/test_build_catalog.py::Output.test_writing_twice_changes_no_byte_and_holds_no_time]
- A featured plugin that is not in the marketplace fails the build and says why. [confirmed: test tests/test_build_catalog.py::Featured.test_an_unknown_plugin_fails_the_build_and_says_why]
- A skill's score is the mean of each case's newest trusted run. [confirmed: test tests/test_build_catalog.py::Scores.test_a_skill_takes_each_cases_newest_trusted_run_and_averages_them]
- An errored run or a run with skipped judges is untrusted: it is in the case but not in the skill's score. [confirmed: test tests/test_build_catalog.py::Scores.test_an_untrusted_run_is_in_the_case_but_not_in_the_skill]
- `build_site.py` writes exactly the page files, the root `catalog.json` byte for byte and the vendor modules; nothing else in `site/` is copied. [confirmed: test tests/test_build_site.py::Files.test_writes_exactly_the_files_of_the_decision]
- A second build into the same folder exits 1 and writes nothing; `--force` replaces the site files and keeps other files; an empty existing folder is fine. [confirmed: test tests/test_build_site.py::Refusal.test_a_second_run_into_the_same_folder_exits_1_and_writes_nothing]
- The built page has no inline script or style and names a content security policy. [confirmed: test tests/test_build_site.py::Files.test_the_page_has_no_inline_script_or_style_and_names_a_csp]
- A site started from the built folder answers `GET /index.html` with 200. [observed]
- The rendered page (a Playwright screenshot at 1280 px) shows a sidebar listing the 9 plugins, each with its skill count, version and score, a search box, a host switch (two hosts) and a theme switch (three themes), and a main area with a heading, the line "9 plugins with 20 skills", a featured card, three numbered steps and the two commands that add the marketplace, each with a Copy button. [observed]
- `node --test site/test/` passes under Node 22 with no failing test. [observed]

## Suspected bugs
- None found.

## Open questions
None.

## Gotchas
- `catalog.json` is generated: rebuild it, never edit it. `tests/test_build_catalog.py` runs `--check`, so a forgotten rebuild fails CI.
- Node 18 is the oldest release the page's tests support. A machine with one Node reports the other major as `not run`.
- `build_site.py --out` wants a missing or empty folder; `$V start site` and the `pages-site` row each use a fresh one under `.verify/<run-id>/`.
- The page's visible name and addresses come from `site/index.html` and `catalog.json`; do not assert them literally, an internal copy replaces them.
- Decision, 2026-12-10: `site/src/catalog.js` holds only what the page calls (`MAX_BYTES`, `LOW_CONFIDENCE`, `KIND_LABEL`, `HELP_TEXT`, `validateCatalog`, `day`, `matches`, `rowFor`, `summary`, `caseResult`, `plural`, `hostLabel`) and the helpers they need. The code written for the removed editor extension and its tests were deleted; do not bring them back. The file still loads through `require` and as a plain browser script that sets one global. [confirmed: user, 2026-12-10]
- Decision, 2026-12-10: the eval board counts only results whose key is a defined `<plugin>/<case>`, as its page does, and prints how many results it ignored. The archive keeps the old results; the board still reads them. See `evals.md`. [confirmed: user, 2026-12-10]
