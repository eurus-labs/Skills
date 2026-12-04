# Plan 30 — Python tests live in `tests/`, and none is lost on the way

Status: implemented
Date: 2026-12-03
Branch: `test/python-tests-folder`
Baseline: `origin/main` at `dca103d8f9d6e5618207711202d68306efa29811`, after plans 28 and 29 and the move to a
Python 3.13 floor merged. The coder records the inventory there (Decision 1).
Target: every `tools/test_*.py`, the two test-only helpers in `tools/`, CI, `tools/validate.py`, and the docs
and source comments that name test paths

## Goal

`tools/` mixes the repository's eight tool programs with 74 test programs and two helpers that only tests use.
After this plan, every Python test program is `tests/test_*.py` beside the existing `tests/contracts/`.
`tools/` holds only tools. Every test still runs as `python3 tests/test_<name>.py` and exits non-zero on
failure, CI runs the same set, and a check stops a test from landing in `tools/` again, where CI would no
longer run it.

This plan replaces the test-layout part of the earlier plan 29 draft on `feat/tools-skill-eval-metadata`.

## Decisions

1. **The inventory is recorded first, at the start commit, and compared at the end.** Before moving anything,
   the coder saves `git ls-files 'tools/test_*.py'` at the start commit. That is 74 files at this baseline,
   including `tools/test_materialize.py` from plan 29. The coder also saves each program's exit
   code from one full run. At the end, the basenames under `tests/test_*.py` must equal that list, and each exit
   code must match. Rejected: comparing counts only, because a lost test and an added one cancel out.
2. **Move with `git mv`, one name for one name.** `tools/test_<x>.py` becomes `tests/test_<x>.py`, so
   `git log --follow` keeps each file's history. No test is renamed, merged, split or rewritten beyond its
   paths.
3. **Test-only helpers move with them.** `tools/component_scripts.py` and `tools/scope_fixture.py` move to
   `tests/`, after a grep confirms that no non-test file imports them. If one has a non-test importer, it stays
   and the coder reports it. Rejected: leaving them in `tools/`, which keeps test code there.
4. **Keep the script-style entry points.** Each file still runs directly under Python, whether it uses
   `unittest.main()` or plain checks. Rejected: switching to `python3 -m unittest discover`, because 41 of the
   programs do not use `unittest`, and discovery would skip their checks without failing.
5. **Paths are fixed explicitly, file by file.** A moved test finds the repository as
   `os.path.dirname(os.path.dirname(os.path.abspath(__file__)))`. This is the same depth as before, so
   `REPO`-based paths keep working.
   - The nine tests that put their own folder on `sys.path` to import a tool (`test_archive_eval_results`,
     `test_build_catalog`, `test_claude_manifest`, `test_claude_marketplace`, `test_copilot_eval`,
     `test_eval_board`, `test_materialize`, `test_operations_homes`, `test_skill_manager`) instead insert
     `os.path.join(REPO, "tools")`.
   - Any test that starts a tool by a path relative to its own file starts it as `os.path.join(REPO, "tools",
     ...)`.
   - Rejected: a shared `conftest`-style bootstrap, because there is no pytest here and each script must run
     alone.
6. **CI and the guard.**
   - The "Every behavioural test" step in `.github/workflows/validate.yml` loops over `tests/test_*.py`.
   - `tools/validate.py` fails, naming the file, when any `tools/test_*.py` exists. A test there would no longer
     be run by CI.
7. **Every live mention moves to the new path.**
   - **Docs:** `AGENTS.md` (Validate and Report), `CONTRIBUTING.md`, `README.md`, `doc/running-evals.md` and
     `doc/skill-manager-redesign.md`.
   - **Code comments:** the `tools/build_eval_scaffolds.py` docstring and
     `extensions/vscode/test/commands.json` `_comment`, plus the `extensions/vscode/test/commands.test.js` test
     title.
   - **The moved tests themselves:** their docstrings' usage lines (`python3 tools/test_<x>.py`) and
     cross-references to other tests (`see tools/test_check_env.py`) name the new `tests/` path.
   - **Shared sources:** `shared/scripts/findings.py` and `shared/scripts/document/build_document_model.py`.
     These are edited under `shared/` and regenerated with `python3 tools/materialize.py`, never edited in the
     copies.
   - **Left alone:** older `doc/plan-*.md` files and released `CHANGELOG.md` sections are history. One line
     goes under `[Unreleased]` → `Changed`.

## Scope

In:

- `git mv` of every `tools/test_*.py` and the two helpers to `tests/`, with path fixes only.
- `.github/workflows/validate.yml` and the guard in `tools/validate.py`.
- The docs, comments and shared sources in Decision 7, and the regenerated copies.

Out:

- Test content and coverage. No test is added, removed, or converted to another runner. The guard in
  Decision 6 is a `validate.py` check, not a new test program.
- `tests/contracts/`, the Node tests in `extensions/vscode/test/`, and `fixtures/`.
- The shared map (plan 29), and evals, which stay in `plugins/<plugin>/evals/`.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| 74 `tools/test_*.py` at `dca103d` (41 without `unittest`), including `tools/test_materialize.py` | Move to `tests/` |
| `tools/component_scripts.py`, `tools/scope_fixture.py`: test helpers | Move to `tests/` (Decision 3) |
| `tests/contracts/` (38 fixture files) | Keep |
| `.github/workflows/validate.yml` "Every behavioural test" loop over `tools/test_*.py` | Change the glob |
| `AGENTS.md` line 82 and the other mentions in Decision 7 | Change the path |
| `tools/validate.py` | Add the guard |

## Tech stack and constraints

Default. Python 3.13+, stdlib only. CI runs on Python 3.13. `AGENTS.md` is kept under 120 lines.

## Acceptance criteria

- [ ] `git ls-files 'tools/test_*.py'` prints nothing, and the sorted basenames of `git ls-files
  'tests/test_*.py'` equal the inventory saved at the start commit. Checked with `diff` of the two lists; the
  output is pasted in the PR.
- [ ] Every moved program exits as it did before the move. Checked by
  `for t in tests/test_*.py; do python3 "$t"; echo "$t $?"; done` compared with the exit codes saved at the
  start. All must be 0, as on `main`.
- [ ] Each moved test also passes when started from another directory: `cd /tmp && python3
  <repo>/tests/test_skill_manager.py` and the same for `test_eval_board.py` and `test_materialize.py`.
- [ ] `git log --follow --oneline tests/test_skill_manager.py | tail -1` shows the file's first commit from
  its `tools/` life.
- [ ] Failure case: with a dummy `tools/test_dummy.py` created, `python3 tools/validate.py` fails and names it.
  The dummy is then deleted. Checked by running the command and pasting its output in the PR.
- [ ] `grep -rn "tools/test_" --include=*.md --include=*.py --include=*.yml --include=*.js --include=*.json .
  | grep -v "doc/plan-\|CHANGELOG.md"` prints nothing, and `python3 tools/materialize.py --check` passes.
- [ ] The repository's required checks pass, with the new loop:
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/build_eval_scaffolds.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - `python3 tools/build_catalog.py --check`
  - `for t in tests/test_*.py; do python3 "$t" || break; done`
  - `node --test extensions/vscode/test/`

## Risks

| Risk | How it is handled |
| --- | --- |
| A test silently stops running | The name-by-name inventory diff, per-test exit codes, the CI glob, and the `validate.py` guard against a `tools/test_*.py` |
| A test imports the wrong module after the move, for example a stale copy found on `sys.path` | `tools/` is inserted explicitly; each test is also run from another directory |
| A branch merged after this plan's baseline adds or edits a `tools/test_*.py` | The inventory is taken at the start commit; rebase before pushing and move any new test too |
| An open branch elsewhere still adds `tools/test_*.py` | After this merges, the guard fails that branch's CI until the file moves; the message names the fix |
| `AGENTS.md` and harness instructions in other sessions still say `tools/test_*.py` | Updated in the same PR; the guard catches a session that follows an old copy |

## Open questions

None.
