# Plugin: planning

The `planning` plugin: `analyze-requirements`, `derive-software-requirements` and `group-epics`, three steps that share one ID scheme (SYS-, SWR-, E-) and one check script, `requirements.py`, copied from `shared/`.

## Sub-features
- analyze-requirements: compares a requirement with its previous version and the code, checks each against the DoD, settles unclear points with the product owner in one DoU file; writes `analysis.md` and `dou.md`.
- derive-software-requirements: derives `SWR-` statements from a final analysis; writes `software-requirements.md`.
- group-epics: groups settled requirements into epics; writes `epics.md`.
- requirements-script: `requirements.py diff <previous> <current> [--changes-only]` and `requirements.py check <topic-folder> [--upto analysis|software|epics]`.

## How to get to it (user POV)
- Install with `<host> plugin install planning@<marketplace>`, then give the agent a requirement document and ask it to analyze it, or point it at a final analysis.

## Driving it
- `$V capture usage -- python3 shared/scripts/requirements/requirements.py` → expect the usage line and exit 2.
- `$V capture nofile -- python3 shared/scripts/requirements/requirements.py check fixtures/18-final-analysis` → expect `analysis.md not found` and exit 2.
- `$V capture tests -- python3 tests/test_requirements_script.py` for the script's own cases.
- The skills are measured by `plugins/planning/evals/`; they are not run here.

## Expected behavior
- With no arguments the script prints `usage: requirements.py diff <previous> <current> [--changes-only] | check <topic-folder> [--upto analysis|software|epics]` and exits 2. [observed]
- `check` on a folder with no `analysis.md` says `analysis.md not found` and exits 2. [observed]
- `diff` reads `.md`, `.rst` and `.txt`, counts added, removed and changed units, and treats the same text across `.md` and `.rst` as unchanged. [confirmed: test tests/test_requirements_script.py::the same text across md and rst, with markers and underlines, is unchanged]
- A changed number inside an otherwise identical item is `changed`. [confirmed: test tests/test_requirements_script.py::a changed number inside an otherwise identical item is changed]
- `--changes-only` drops unchanged units but keeps the count. [confirmed: test tests/test_requirements_script.py::--changes-only drops unchanged units but keeps the count]

## Suspected bugs
- None found.

## Open questions
- None.

## Gotchas
- The three skills each bundle their own copy of `requirements.py`; the source is `shared/scripts/requirements/requirements.py`.
- `fixtures/17-*` and `fixtures/18-*` are inputs of the evals; never repair them.
