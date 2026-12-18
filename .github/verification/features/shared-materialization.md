# Shared materialization

Content authored once under `shared/` and copied, with a banner, into each skill that lists it in `shared/materialization.json`, so a plugin installs standalone.

## Sub-features
- map: `shared/materialization.json` lists, per skill ID, one `{source, destination}` entry per copied file; skills are sorted by ID and entries by `destination`.
- write: `python3 tools/materialize.py` writes the copies, with a `GENERATED FILE -- DO NOT EDIT` banner after any shebang.
- check: `python3 tools/materialize.py --check` reports drift, writes nothing and exits 1 when a copy is stale or missing.
- map-validation: the whole map is validated before anything is written.

## How to get to it (user POV)
- A contributor edits a file under `shared/`, runs `python3 tools/materialize.py`, and commits the source with the regenerated copies. CI runs `--check` for each Python version.

## Driving it
- `$V run shared-materialization` runs the materialization checks (`materialize-py312`, `materialize-py313`) and unit tests.
- `$V capture materialize -- python3.13 tools/materialize.py --check` → expect `materialize: all copies up to date` and exit 0.
- Failure path, in a throwaway copy made with `git archive HEAD`: append a line to a materialized `framework-detection.md`; expect `STALE testing/write-tests/references/framework-detection.md (out of date)`, `1 stale. Run: python3 tools/materialize.py` and exit 1.
- Never run the write form in the working tree while verifying; it changes files.

## Expected behavior
- On a clean tree `--check` prints `materialize: all copies up to date` and exits 0. [observed]
- A hand-edited copy is reported as out of date, and `--check` does not rewrite it. [confirmed: test tests/test_materialize.py::--check reports a hand-edited copy as out of date]
- A missing copy is reported as missing and `--check` does not recreate it. [confirmed: test tests/test_materialize.py::--check reports a missing copy as missing]
- A good map writes and exits 0; a second run writes nothing (`0 file(s) written`). [confirmed: test tests/test_materialize.py::a second run writes nothing]
- A `.py` copy keeps its shebang first, then the banner, and is mode 0755. [confirmed: test tests/test_materialize.py::the .py copy keeps the shebang first, then the banner]
- One source can go to several skills. [confirmed: test tests/test_materialize.py::one source goes to two skills]
- `--help` prints usage and exits 0; an unknown argument, such as the typo `--chek`, prints usage and exits 2 before anything is read or written, even on a drifted tree. [confirmed: test tests/test_materialize.py::--chek exits 2 with usage and writes nothing]
- A map with a missing or out-of-tree source, an unknown skill, a destination outside the skill folder, a repeated key or two entries for one file prints the entry, writes nothing and exits 1. [confirmed: spec tools/materialize.py (module docstring)]

## Suspected bugs
- None found.

## Open questions
None.

## Gotchas
- `shared/` is source only and is never installed. Every skill that uses a shared file gets its own copy; a file at the plugin root does not resolve from a skill.
- Never hand-edit a copy; `validate.py` also fails on drift, so a hand edit surfaces in two checks.
- The docs plugin bundles 49 shared files, so a change under `shared/scripts/` is also reached through `plugin-docs`.
- Decision, 2026-12-10: `materialize.py` accepts `--check` and `-h/--help` only, parsed with `argparse`; `run(check=...)` keeps its signature because `validate.py` and the tests call it. [confirmed: user, 2026-12-10]
