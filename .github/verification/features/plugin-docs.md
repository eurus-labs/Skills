# Plugin: docs

Consolidates the former `docs` and `presentation` plugins.

## Sub-features
- survey: `scan_repo.py` parses source into files, symbols and import edges; `annotate_import_usage.py`, `extract_config.py`, `build_scope.py`, `select_units.py`, `validate_index.py` and `validate_config.py` build on it.
- analyze and check: `query_graph.py`, `derive_claims.py`, `validate_analysis.py`, `verify_doc.py` and `assemble.py` turn the survey into verified claims.
- document: `build_document_model.py`, the diagram, flow, class-graph and operations builders and validators, the `manual` preset, `template.py` and `authored.py`.
- render and review: `prepare_stage.py`, the snapshot scripts, `seal_draft.py` and `validate_draft.py` stage and seal a draft.
- publish: `render_docs.py`, `promote_docs.py`, `quality_docs.py`, `check_prose.py`, `readability.py`, `release_hygiene.py`, `approvals.py` (signed approvals), `sphinx_support.py`, `wire_toctree.py`, `citations.py` and `editions.py`.
- pipeline: `pipeline.py <component>` runs one component and stops where reading is needed; `status`, `resume`, `migrate`, `template` and `approve` are components too.
- fill-deck: `build-deck/scripts/fill_deck.py <deck> <outline.json> --out <file>` writes an outline's text and notes into slides with `run.text`; an unknown slide number or layout exits 2 and lists what exists; an entry with missing, empty or blank notes is a `WARN slide <n>` line and exit 1, the deck still written.
- check-deck: `verify-deck/scripts/check_deck.py <deck> [--outline outline.json]` prints `WARN <CODE> slide <n>` for overflow, bullets, words, font size, leftovers, missing notes and outline mismatches; exit 1 on any warning.
- template-scripts: `build-deck/scripts/add_slide.py`, `clean.py` and `thumbnail.py`, adapted from Apache-2.0 work (see `THIRD_PARTY_NOTICES.md`), duplicate template slides, drop orphans and render a grid.
- agents: `plugins/docs/agents/*.agent.md`, checked by `tools/validate.py` and by `claude plugin validate plugins/presentation`.
- slide-text: `scripts/slide_text.py <deck.pptx>` prints every slide's text in deck order, with the notes, standard library only.
- check-pptx: `scripts/check_pptx.py` checks a package for dangling relationships and missing content types and lists the slides that changed, standard library only.
- wfslides: `scripts/wfslides.py` draws the blocks and checks the layout; it needs `python-pptx`, and `--check-deps` reports what is missing.

## How to get to it (user POV)
- Install with `<host> plugin install docs@<marketplace>`, then ask the agent to document a repository, write a product manual, or check docs against a template. The skill runs `pipeline.py` step by step and asks the user at its checkpoints.
- Install with `<host> plugin install presentation@<marketplace>`, install `python-pptx` and Pillow yourself, then hand the agent a `.pptx` with a text-heavy or process slide and ask it to redraw the slide.

## Driving it
- `$V capture scan -- python3 shared/scripts/survey/scan_repo.py --root tests/contracts/minimal-repo --summary` → expect `files 3  loc 23  symbols 4  import-edges 1` and exit 0.
- `$V capture status -- python3 shared/scripts/pipeline.py status --root tests/contracts/minimal-repo` → expect `no scan yet in ...` with the command to start.
- `$V check tests-py312 tests-py313` runs all of the area's tests among the others. A single file: `$V capture t -- python3.13 tests/test_pipeline_end_to_end.py`.
- Never run a documentation build into the working tree; the tests and the commands above write to a temp folder or read only.
- `$V capture deps -- python3.13 plugins/docs/skills/workflow-slides-blocks/scripts/wfslides.py --check-deps` → expect `ok` lines and exit 0 where the packages are installed; under an interpreter without them, `missing python-pptx`, the install command and exit 1.
- `$V capture nodeck -- python3 plugins/docs/skills/workflow-slides-blocks/scripts/slide_text.py nonexistent.pptx` → expect `is not a readable .pptx` and exit 1.
- `$V capture tests -- python3.13 tests/test_workflow_slides.py` runs the area's tests; its drawing cases run only where `python-pptx` is installed.
- `$V capture prep -- python3.13 tests/test_presentation_prep.py` runs the template flow, the flawed-deck check and the failure cases; it skips them where python-pptx, Pillow, lxml or defusedxml is missing.
- `$V capture flawed -- python3.13 plugins/docs/skills/verify-deck/scripts/check_deck.py fixtures/23-flawed-deck/deck.pptx --outline fixtures/23-flawed-deck/outline.json` → expect exit 1 and `OVERFLOW`, `LEFTOVER`, `MISSING_SLIDE`, `NO_NOTES` lines.

## Expected behavior
- `scan_repo.py --summary` on the three-file sample repository prints the totals, the fan-in list, the files nothing imports and the isolated files, and says how many files were parsed exactly (`exact (ast-parsed): 3 of 3 files`). [observed]
- `scan_repo.py` takes `--root`, not a positional path; a positional path is rejected with `unrecognized arguments`. [observed]
- `pipeline.py status` writes nothing at all, answers while a checkpoint is open, and names the next step. [confirmed: test tests/test_status.py::StatusTests.test_status_writes_nothing_at_all]
- With no build directory `status` says so and creates nothing. [confirmed: test tests/test_status.py::StatusTests.test_no_build_directory_is_reported_and_nothing_is_created]
- Approvals the model cannot write are signed with `ssh-keygen`; without a signers file nothing is verified and it says so; an uncommitted signers file is not trusted. [confirmed: test tests/test_approvals.py::SignedApprovalTests.test_an_uncommitted_signers_file_is_not_trusted]
- Unsigned approvals hold publication. [confirmed: test tests/test_approvals.py::SignedApprovalTests.test_unsigned_approvals_hold_publication]
- An ignored build directory is not reported as leaked. [confirmed: test tests/test_release_hygiene.py::test_an_ignored_build_directory_is_fine]
- `slide_text.py` on a file that is not a readable `.pptx` exits 1 with `slide_text: <file> is not a readable .pptx` and no traceback. [confirmed: test tests/test_workflow_slides.py::slide_text fails loudly on a file that is not a .pptx]
- `wfslides.py --check-deps` reports each package as `ok` or `missing`, prints the install command, and exits 1 when one is missing. [confirmed: test tests/test_workflow_slides.py::wfslides --check-deps reports the missing package and exits 1]
- Importing `wfslides` without `python-pptx` stops with the install command. [confirmed: test tests/test_workflow_slides.py::wfslides stops at import with the install command when python-pptx is missing]
- `check_pptx.py` fails a relationship to a part that does not exist and a part with no content type. [confirmed: test tests/test_workflow_slides.py::check_pptx fails a relationship to a part that does not exist]
- A deck saved through `wfslides` passes `check_pptx`. [confirmed: test tests/test_workflow_slides.py::a deck saved through wfslides passes check_pptx]
- `fill_deck.py` and `check_deck.py` `--check-deps` report each missing package, print the install command and exit 1. [confirmed: test tests/test_presentation_prep.py::fill_deck.py --check-deps reports python-pptx missing, prints the install command and exits 1]
- `check_deck.py` on the flawed deck exits 1 with the four planted faults on their slides and leaves the file byte-identical. [confirmed: test tests/test_presentation_prep.py::check_deck.py leaves the deck byte-identical]
- A deck built on the template by duplicating samples passes `check_pptx.py --original` with `changed parts: none`. [confirmed: test tests/test_presentation_prep.py::no theme, master or layout part changed]

## Suspected bugs
- None found.
- None found.

## Open questions
- None. The prose a run produces is judged by the plugin's evals and reviews, which this skill does not run.

## Gotchas
- The plugin's `scripts/` are generated copies of `shared/scripts/`. Edit the source and run `python3 tools/materialize.py`; a change to a shared script reaches this area `via` its path.
- On a machine without `ssh-keygen`, Sphinx, docutils and MyST, 25 tests skip under Python 3.13 (26 under 3.12, where `python-pptx` is also missing here): 9 in `test_approvals.py`, 5 in `test_audit_edition.py`, 3 in `test_diagram_states.py`, and 2 each in `test_document_pipeline.py`, `test_project_integration.py`, `test_render_formats.py` and `test_sphinx_support.py`. The `tests-*` rows report the skips and reasons beside `passed`, and `<row>.skips` lists every reason. [observed]
- `tests/contracts/` holds checked-in contract fixtures and small repositories the pipeline tests read; `tests/component_scripts.py` finds a script by name wherever its component keeps it.
- The index names one test file for the review-service findings by the glob `tests/test_*_findings.py`.
- Sphinx and PlantUML are not needed by the scripts to run; CI installs them so the integration is exercised, and the rows `sphinx` and `plantuml` report whether this machine has them.
- `python-pptx` and Pillow were installed under `python3.13` and absent under `python3.12` on the machine of the first trial run. Under 3.12 the drawing tests print `skip: python-pptx or Pillow not installed; CI installs them`, so a green `tests-py312` on this machine does not prove the drawing code on 3.12. The `pptx-py312` row says so.
- Never `pip install` them from a verification run.
