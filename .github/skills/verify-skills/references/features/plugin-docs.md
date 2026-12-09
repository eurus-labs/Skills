# Plugin: docs

The `docs` plugin: `document-codebase`, which writes multi-page documentation from a parsed dependency graph and the source, through a pipeline of standard-library scripts copied from `shared/scripts/`. It is the largest plugin: 49 materialized files.

## Sub-features
- survey: `scan_repo.py` parses source into files, symbols and import edges; `annotate_import_usage.py`, `extract_config.py`, `build_scope.py`, `select_units.py`, `validate_index.py` and `validate_config.py` build on it.
- analyze and check: `query_graph.py`, `derive_claims.py`, `validate_analysis.py`, `verify_doc.py` and `assemble.py` turn the survey into verified claims.
- document: `build_document_model.py`, the diagram, flow, class-graph and operations builders and validators, the `manual` preset, `template.py` and `authored.py`.
- render and review: `prepare_stage.py`, the snapshot scripts, `seal_draft.py` and `validate_draft.py` stage and seal a draft.
- publish: `render_docs.py`, `promote_docs.py`, `quality_docs.py`, `check_prose.py`, `readability.py`, `release_hygiene.py`, `approvals.py` (signed approvals), `sphinx_support.py`, `wire_toctree.py`, `citations.py` and `editions.py`.
- pipeline: `pipeline.py <component>` runs one component and stops where reading is needed; `status`, `resume`, `migrate`, `template` and `approve` are components too.

## How to get to it (user POV)
- Install with `<host> plugin install docs@<marketplace>`, then ask the agent to document a repository, write a product manual, or check docs against a template. The skill runs `pipeline.py` step by step and asks the user at its checkpoints.

## Driving it
- `$V capture scan -- python3 shared/scripts/survey/scan_repo.py --root tests/contracts/minimal-repo --summary` → expect `files 3  loc 23  symbols 4  import-edges 1` and exit 0.
- `$V capture status -- python3 shared/scripts/pipeline.py status --root tests/contracts/minimal-repo` → expect `no scan yet in ...` with the command to start.
- `$V check tests-py312 tests-py313` runs all of the area's tests among the others. A single file: `$V capture t -- python3.13 tests/test_pipeline_end_to_end.py`.
- Never run a documentation build into the working tree; the tests and the commands above write to a temp folder or read only.

## Expected behavior
- `scan_repo.py --summary` on the three-file sample repository prints the totals, the fan-in list, the files nothing imports and the isolated files, and says how many files were parsed exactly (`exact (ast-parsed): 3 of 3 files`). [observed]
- `scan_repo.py` takes `--root`, not a positional path; a positional path is rejected with `unrecognized arguments`. [observed]
- `pipeline.py status` writes nothing at all, answers while a checkpoint is open, and names the next step. [confirmed: test tests/test_status.py::StatusTests.test_status_writes_nothing_at_all]
- With no build directory `status` says so and creates nothing. [confirmed: test tests/test_status.py::StatusTests.test_no_build_directory_is_reported_and_nothing_is_created]
- Approvals the model cannot write are signed with `ssh-keygen`; without a signers file nothing is verified and it says so; an uncommitted signers file is not trusted. [confirmed: test tests/test_approvals.py::SignedApprovalTests.test_an_uncommitted_signers_file_is_not_trusted]
- Unsigned approvals hold publication. [confirmed: test tests/test_approvals.py::SignedApprovalTests.test_unsigned_approvals_hold_publication]
- An ignored build directory is not reported as leaked. [confirmed: test tests/test_release_hygiene.py::test_an_ignored_build_directory_is_fine]

## Suspected bugs
- None found.

## Open questions
- None. The prose a run produces is judged by the plugin's evals and reviews, which this skill does not run.

## Gotchas
- The plugin's `scripts/` are generated copies of `shared/scripts/`. Edit the source and run `python3 tools/materialize.py`; a change to a shared script reaches this area `via` its path.
- On a machine without `ssh-keygen`, Sphinx, docutils and MyST, 25 tests skip under Python 3.13 (26 under 3.12, where `python-pptx` is also missing here): 9 in `test_approvals.py`, 5 in `test_audit_edition.py`, 3 in `test_diagram_states.py`, and 2 each in `test_document_pipeline.py`, `test_project_integration.py`, `test_render_formats.py` and `test_sphinx_support.py`. The `tests-*` rows report the skips and reasons beside `passed`, and `<row>.skips` lists every reason. [observed]
- `tests/contracts/` holds checked-in contract fixtures and small repositories the pipeline tests read; `tests/component_scripts.py` finds a script by name wherever its component keeps it.
- One test file for the review-service findings has a name that holds a forbidden term, so the index names it by the glob `tests/test_*_findings.py`.
- Sphinx and PlantUML are not needed by the scripts to run; CI installs them so the integration is exercised, and the rows `sphinx` and `plantuml` report whether this machine has them.
