# Plan 44 — Fix four tool bugs, gate the page build, derive test counts, drop dead extension code, add a quick check

Status: implemented
Date: 2026-12-10
Branch: `fix/tools-arguments-counts-and-ci-gate`
Baseline: `main` at `c88ce3d69c81dc8e9e407fe895ff53efb3b1ce17`
Target: `tools/run_eval.py`, `tools/build_eval_board.py`, `tools/materialize.py`, `tools/validate.py`,
`site/src/catalog.js` and `site/test/`, `.github/workflows/validate.yml`, `tests/`,
`.github/skills/skills-verification-kit/`, `CONTRIBUTING.md`, `CHANGELOG.md`

## Goal

Clear the backlog that plan 43's verification run recorded as suspected bugs and open questions. When this is done:
- four tools behave as their help and docstrings say;
- a broken page build blocks a merge;
- tests no longer fail when a skill, plugin or eval case is added;
- the public page no longer carries code for the removed editor extension;
- the verification kit has a quicker `check` for the inner loop.

The user answered every open question on 2026-12-10 ("fix hết đi", accepting the planner's lean on each). Those
answers are Decisions 4 to 8 below.

## Decisions

1. **`tools/run_eval.py` keeps refusing a cost ceiling of 0; its help text is what changes.**
   - The code (`run`, `if not 0 < args.max_cost_usd <= MAX_COST_LIMIT`) refuses 0 with "greater than 0 and at most
     50". The help (`--max-cost-usd`) says "0 to 50".
   - New help wording: "greater than 0 and at most 50". Same wording as the refusal.
   - Rejected: accepting 0, because a ceiling of 0 stops the run before its first call, so the run could do nothing.
2. **`tools/build_eval_board.py` counts only cases that are defined.**
   - Today `scored` counts every result key with a trusted run. 8 keys belong to cases that were renamed or removed
     (`reasoning/analyze-requirements-*`, `planning/group-epics-tach-epic` and similar), so it prints 100 for 96
     cases. The page itself (`stats()` in the board's script) already counts only defined cases and shows 92.
   - The summary counts a result only if its key is a defined `<plugin>/<case>`. It also prints how many result keys
     were ignored because no such case exists ("8 result(s) for cases that no longer exist were ignored").
   - Rejected: deleting the old results, because the archive is tracked history and the board should still read it.
3. **`tools/materialize.py` and `tools/validate.py` parse their arguments with `argparse`.**
   - `materialize.py` accepts `--check` and `-h/--help`. Any other argument prints usage and exits 2 before it reads
     or writes anything. Today `if __name__` passes `"--check" in sys.argv[1:]`, so `--chek` or `--help` runs the
     write form.
   - `validate.py` accepts `-h/--help` only. `--help` prints usage and exits 0 without running a check; any other
     argument exits 2. Today `main()` ignores `sys.argv`.
   - `run(check=...)` in `materialize.py` and `main()` in `validate.py` keep their signatures: `validate.py` calls
     `materialize.py --check` as a subprocess and `tests/test_materialize.py` calls `run`.
   - Rejected: giving `validate.py` a target path, which `scripts.instructions.md` mentions for gates. Validation
     covers the whole marketplace, so a path has no meaning there, and a new option is not what the user asked for.
4. **Remove the extension code from `site/src/catalog.js`, with its tests.**
   - The editor extension was removed. The page calls only these names: `MAX_BYTES`, `LOW_CONFIDENCE`, `KIND_LABEL`,
     `HELP_TEXT`, `validateCatalog`, `day`, `matches`, `rowFor`, `summary`, `caseResult`, `plural`, `hostLabel`
     (`site/app.js`, `site/model.js`).
   - Keep those and the helpers they need. Delete a name only after `grep -rn <name> site tools` shows no caller
     other than `site/test/`. Names the plan expects to go: `parseCatalog` (only tests and `fetchCatalogText` use
     it), `fetchCatalogText`, `SETTING`, `parseSource`, `readCatalogFile`, `pickFallback`, `compareVersions`,
     `hostInfo`, `pluginStatus`, `listRows`, `splitAction`, `sourceLine`, `notices`, `bulkModel`, `sidebarModel`,
     `pluginModel`, `caseCounts`, and the texts "built into this extension".
   - Remove the tests of deleted names. Keep every test of a kept name, including the schema-rejection cases.
   - The file stays loadable both through `require` and as a plain browser script (`EurusCatalog`), and
     `tools/build_site.py` still copies it to `vendor/catalog.js`.
   - Rejected: keeping the vendored file whole, which the user declined on 2026-12-10.
5. **The page build joins the `verify` gate through a new job in `.github/workflows/validate.yml`.**
   - New job `pages_site`: `actions/checkout`, `actions/setup-python` (3.12), then the step "Assemble the site" that
     runs `python3 tools/build_site.py --out "$RUNNER_TEMP/site"`. It runs on every pull request. `verify` lists it in
     `needs` and checks its result like the other jobs.
   - `.github/workflows/pages.yml` stays as it is: it still deploys, and its `build` job still uploads the page.
   - Rejected: requiring `pages / build`. That workflow has path filters, so on a pull request that does not touch
     `site/**` it never reports, and a required check that never reports blocks the merge.
   - Kit row `pages-site`: `Required` becomes `yes (CI pages_site: Assemble the site)`, `Applies when` becomes
     `always`, and the note "a separate workflow, not part of the `verify` gate" goes. The kit's CI mirror
     (`mirror_problems`, `MIRRORED_JOBS`) and the tests that enumerate jobs change to match.
6. **Tests derive counts from the files, never a literal.**
   - Replace each count of the real repository with a count read directly from disk, with plain `json` and `glob`,
     not through the function under test:
     - plugins: `len(plugins)` of `.github/plugin/marketplace.json`;
     - skills: the sum of `len(skills)` over `plugins/*/.github/plugin/plugin.json`, skipping `_template`;
     - eval cases and graders: the keys under `cases` in each `plugins/*/evals/*/cases.json`, and the graders in the
       matching `graders.json`.
   - Places (all read; each literal matches today's repository): `tests/test_check_eval_definitions.py`
     (`15`/`47` for the testing plugin, `(96, 242)` and the 9 report lines), `tests/test_build_catalog.py`
     (`(9, 20)`), `tests/test_eval_board.py` (`15` testing cases), `site/test/catalog.test.js` (`9` plugins, `20`
     skills). Test names stop carrying numbers.
   - Keep assertions about content, such as the order of kinds, names and fixture data in `site/test/fixture.js`.
   - Rejected: leaving them, because adding a skill, which `AGENTS.md` tells contributors to do, breaks four tests.
7. **Three questions are answered with no code change.** Record each as a decision in its feature-map file, moving it
   out of `## Open questions` (which becomes "None.") into `## Gotchas`, dated 2026-12-10:
   - keep `|| break` in the `AGENTS.md` test loop (`ci-and-rules.md`): it stops at the first failing file on a
     developer's machine, while CI runs every file;
   - leave the gap at fixture 06 (`marketplace-structure.md` or the file that mentions fixtures; find it with
     `grep -rn "fixture" .github/skills/skills-verification-kit/references/features/`);
   - accept the token in the Skill Manager page (`skill-manager.md`): the server binds 127.0.0.1, checks the host,
     and the kit's probe removes the token before it saves anything.
8. **`check` gets a `--quick` option.**
   - `verify check --quick` runs the checks table without the second leg of each pair: every row named `*-py313`
     and `site-tests-node18`. The tests rows take 2 to 4 minutes each, so this drops about half of a full run.
   - A skipped row shows `skipped (quick)`. It never counts as passed or failed. The run ends with the line
     `quick run: <n> row(s) skipped; this is not the CI parity run`.
   - `--quick` combines with `--affected`. With row names it is refused with exit 2, because the two ask for
     different sets.
   - The kit's `SKILL.md` documents it in `## Checks` (the `Time:` paragraph) and in `## Commands`, and states that a
     verdict uses `check` or `check --affected`, never `--quick`.
   - Rejected: choosing test files from the diff, because no map from code to test file exists; `--affected` already
     narrows by feature area.
9. **No plugin changes, so no plugin version bump.** Add one `CHANGELOG.md` entry under `[Unreleased]`
   (`Fixed`, `Changed`, `Removed`).

## Scope

In:
- the changes in Decisions 1 to 9, their tests, and the kit's `SKILL.md` and feature files they touch;
- `CONTRIBUTING.md` where it lists the CI jobs, so it names `pages_site`;
- one `CHANGELOG.md` entry.

Out:
- `site/src/commands.js` and `site/src/theme.js`: the page uses what they export, and nobody asked for them;
- any file under `plugins/` outside `evals/` data, `AGENTS.md`, and `.github/workflows/pages.yml`;
- the open item about `INTERNAL.md` and Copilot's `marketplace add <git URL>` form;
- real eval runs: the coder makes no model call.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `tools/run_eval.py` (help near line 1353; refusal near line 1373) | Change the help text only. |
| `tools/build_eval_board.py` (`main`, near line 313) | Change the `scored` count and the summary line. |
| `tools/materialize.py` (`if __name__`, near line 222) | Change: `argparse`; `run(check=...)` unchanged. |
| `tools/validate.py` (`main`, `if __name__`) | Change: `argparse`. |
| `site/src/catalog.js` (569 lines), `site/test/catalog.test.js` (561 lines) | Remove the unused names and their tests. |
| `.github/workflows/validate.yml` (`verify.needs`) | Add the `pages_site` job and gate it. |
| `.github/workflows/pages.yml` | Keep. |
| `.github/skills/skills-verification-kit/scripts/verify` (`cmd_check`, parser near line 1563) | Add `--quick`. |
| `.github/skills/skills-verification-kit/SKILL.md` (checks table, `pages-site` row, `Time:` paragraph) | Change. |
| `.github/skills/skills-verification-kit/references/features/*.md` | Answer the open questions of Decisions 5, 7 and 3 (validate, materialize, eval board) in place. |
| `tests/test_handoff_spec.py`, `tests/test_verification_kit.py` | Change the job lists and add the `--quick` tests. |

## Tech stack and constraints

Default: Python 3.12+ standard library for scripts (`scripts.instructions.md`), no dependency in `site/`, Node 18 and
22 for `node --test site/test/`. Run test files one at a time, never in parallel (`test_skill_manager.py` races).

## Acceptance criteria

- [ ] The help of `--max-cost-usd` says "greater than 0 and at most 50", and 0 is still refused — checked by
  `python3 tools/run_eval.py --help | grep -c "0 to 50"` printing `0`, and a test in `tests/test_run_eval.py` that
  `--max-cost-usd 0` raises `Refused`.
- [ ] The board summary counts only defined cases and reports ignored results — checked by a new test in
  `tests/test_eval_board.py` that adds a result for a case that does not exist and asserts the printed trusted
  count is unchanged and the ignored count is 1.
- [ ] `materialize.py` rejects unknown arguments and writes nothing — checked by `python3 tools/materialize.py --chek;
  echo $?` printing usage and `2`, with `git status --porcelain` unchanged, and by a test that makes a copy drift
  first and then runs `--help` and `--chek`.
- [ ] `materialize.py --check` and no argument behave as before — checked by `python3 tests/test_materialize.py`.
- [ ] `validate.py --help` prints usage, runs no check and exits 0; an unknown argument exits 2 — checked by
  `python3 tools/validate.py --help | grep -c "^OK"` printing `0`, `python3 tools/validate.py --nope; echo $?`
  printing `2`, and a test for both.
- [ ] `catalog.js` holds none of the removed names — checked by `grep -nE
  "fetchCatalogText|readCatalogFile|pickFallback|parseSource|sidebarModel|pluginModel|built into this extension"
  site/src/catalog.js` printing nothing.
- [ ] The page still assembles and its tests pass — checked by `node --test site/test/` (Node 18 and 22) and
  `python3 tools/build_site.py --out <new empty dir>`. A catalog that breaks the schema is still rejected (the
  existing `validateCatalog` tests stay).
- [ ] `validate.yml` has a `pages_site` job that runs `python3 tools/build_site.py`, and `verify` fails when it does
  not succeed — checked by a test in `tests/test_handoff_spec.py` (or the file that already reads the workflow) that
  parses `verify.needs` and its `test "$PAGES_SITE" = success` line; a copy of the workflow with the line removed
  makes the test fail.
- [ ] The kit's CI mirror shows no drift — checked by `.github/skills/skills-verification-kit/scripts/verify doctor`.
- [ ] No test names a literal count of the real repository — checked by `git grep -nE "\(9, 20\)|\(96, 242\)|
  plugins\.length, 9|, 20\)" -- tests site/test` printing nothing, and by the derived values equal to today's
  (`9`, `20`, `96`, `242`, `15`, `47`) when run once on this branch.
- [ ] `check --quick` skips the second legs and says so — checked by tests in `tests/test_verification_kit.py` that a
  quick run does not execute `*-py313` or `site-tests-node18`, prints the closing line, still exits non-zero when
  a required row fails, and exits 2 with row names. A full `check` still runs every row.
- [ ] The PR body records the elapsed time of `check` and of `check --quick` on one machine (no threshold).
- [ ] Each moved open question is in `## Gotchas` and `## Open questions` of that file reads "None." — checked by
  `python3 tests/test_verify_doc.py` and `verify doctor`.
- [ ] The repository's required checks pass — checked by `python3 tools/validate.py`,
  `python3 tools/materialize.py --check`, `python3 tools/check_eval_definitions.py`,
  `python3 tools/build_catalog.py --check`, `python3 tools/archive_eval_results.py --check`, every
  `tests/test_*.py` under python3.12 and then python3.13, `node --test site/test/`, the kit's `verify doctor` and
  `check`, and `python3 tools/export_internal.py --out <new empty dir>` with its self-check.

## Risks

| Risk | How it is handled |
| --- | --- |
| A deleted `catalog.js` name is used by the page or a tool | Decision 4's grep rule over `site` and `tools`, `node --test site/test/` and `build_site.py` before the last commit. |
| A caller passes an argument that `materialize.py` or `validate.py` now rejects | The callers are `--check` or none (`tools/validate.py`, CI, the kit, 55 doc lines); the grep is repeated before the commit. |
| `pages_site` slows every pull request | It is one short job that runs in parallel with `validate`, `site` and `handoff_spec`. |
| `--quick` is mistaken for the CI run | The closing line, the `SKILL.md` rule, and the refusal with row names. |
| The export self-check rejects the new job or the edited kit | Run `export_internal.py` and its self-check; plan 43 had to teach the export about its new job. |

## Open questions

None.
