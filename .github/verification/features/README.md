# Feature map

The areas of this repository, one file each. Machine-readable area `owns:` and `uses:` globs and check definitions
live in `../manifest.json`. `$V affected <base>` reads `manifest.json` and prints the files a change reaches; an area
reached only through `uses:` is marked `via <path>`. Read every file it prints before verifying, then report any
`unmapped:` path as a gap in this map.

Globs: `**` crosses folders, `*` and `?` stay inside one. A path may belong to several areas. A test file is owned
by the area whose code it runs, found from its imports and the paths it executes, not from its name.

## Index

- [marketplace-structure](marketplace-structure.md) — owns: `.claude-plugin/marketplace.json`, `.github/plugin/marketplace.json`, `plugins/_template/**`, `tools/validate.py`, `README.md`, `tests/test_validate_cli.py`, `tests/test_validate_merge_markers.py`, `tests/test_validate_rules.py`, `tests/test_validate_agents.py`, `tests/test_instructions.py`, `tests/test_claude_manifest.py`, `tests/test_claude_marketplace.py` — uses: `plugins/*/.github/plugin/plugin.json`, `plugins/*/.claude-plugin/plugin.json`, `plugins/*/README.md`, `plugins/*/skills/*/SKILL.md` — manifests, frontmatter, links, budgets and the structural validator.
- [shared-materialization](shared-materialization.md) — owns: `shared/**`, `tools/materialize.py`, `tests/test_materialize.py` — uses: `plugins/*/skills/*/scripts/**`, `plugins/*/skills/*/references/framework-detection.md`, `plugins/*/skills/*/references/review-standard.md` — shared sources copied into the skills that bundle them.
- [catalog-and-site](catalog-and-site.md) — owns: `catalog.json`, `tools/build_catalog.py`, `tools/featured.json`, `tools/build_site.py`, `site/**`, `tests/test_build_catalog.py`, `tests/test_build_site.py` — uses: `.github/plugin/marketplace.json`, `plugins/*/.github/plugin/plugin.json`, `plugins/*/evals/**` — the generated catalog and the public page.
- [evals](evals.md) — owns: `plugins/*/evals/**`, `tools/check_eval_definitions.py`, `tools/run_eval.py`, `tools/eval_hosts/**`, `tools/archive_eval_results.py`, `tools/build_eval_board.py`, `tools/eval_schemas/**`, `fixtures/README.md`, `fixtures/EXPECTED.md`, `doc/running-evals.md`, `doc/runbooks/agy-eval-probe.md`, `doc/eval-results.md`, `doc/e2e-evaluation.md`, `tests/test_check_eval_definitions.py`, `tests/test_run_eval.py`, `tests/test_archive_eval_results.py`, `tests/test_eval_board.py`, `tests/data/run_eval/**`, `tests/results_guard.py` — uses: `fixtures/**` — eval definitions, the runner, the archive and the board.
- [skill-manager](skill-manager.md) — owns: `tools/skill_manager.py`, `tests/test_skill_manager.py`, `doc/skill-manager-redesign.md` — uses: `tools/build_catalog.py`, `tools/build_eval_board.py`, `tools/run_eval.py`, `tools/archive_eval_results.py`, `tests/results_guard.py`, `plugins/*/evals/**` — the local web app for plugins, evals and reviews.
- [internal-export](internal-export.md) — owns: `tools/export_internal.py`, `tools/configure.py`, `tools/internal_export.json`, `tools/internal/**`, `doc/internal-export.md`, `tests/test_export_internal.py`, `tests/test_configure.py` — uses: `tools/validate.py`, `tools/materialize.py`, `tools/build_catalog.py`, `tools/archive_eval_results.py`, `tools/check_eval_definitions.py` — the internal copy of this repository.
- [ci-and-rules](ci-and-rules.md) — owns: `.github/workflows/**`, `.github/instructions/**`, `.github/copilot-instructions.md`, `AGENTS.md`, `CONTRIBUTING.md`, `.gitignore` — CI, the written rules and the ignore list.
- [verification-harness](verification-harness.md) — owns: `.github/verification/**`, `tests/test_verification_kit.py`, `tests/test_handoff_spec.py` — uses: `.github/workflows/**`, `AGENTS.md`, `CONTRIBUTING.md`, `tests/test_approvals.py`, `tools/build_site.py`, `tools/skill_manager.py` — this verification harness, its manifest, probes and CLI.
- [plugin-development](plugin-development.md) — owns: `plugins/development/**`, `fixtures/19-*/**`, `fixtures/20-*/**`, `tests/test_port_scan.py` — uses: `shared/scripts/port_scan.py` — implement and port-repository.
- [plugin-docs](plugin-docs.md) — owns: `plugins/docs/**`, `tests/contracts/**`, `tests/component_scripts.py`, `tests/scope_fixture.py`, `tests/test_analysis_depth.py`, `tests/test_analysis_validation.py`, `tests/test_annotate_import_usage.py`, `tests/test_approvals.py`, `tests/test_architecture.py`, `tests/test_assemble_list.py`, `tests/test_asserted_basis.py`, `tests/test_assets.py`, `tests/test_audit_edition.py`, `tests/test_authored_pages.py`, `tests/test_brevity_exception.py`, `tests/test_build_dir.py`, `tests/test_build_files.py`, `tests/test_checkpoint_decisions.py`, `tests/test_checkpoint_input_binding.py`, `tests/test_class_graph.py`, `tests/test_*_findings.py`, `tests/test_composition_health.py`, `tests/test_contracts.py`, `tests/test_derive_claims.py`, `tests/test_diagram_states.py`, `tests/test_diagrams.py`, `tests/test_document_analysis.py`, `tests/test_document_pipeline.py`, `tests/test_extract_config.py`, `tests/test_findings_registry.py`, `tests/test_flow_diagrams.py`, `tests/test_flow_document.py`, `tests/test_flows.py`, `tests/test_manual_preset.py`, `tests/test_manual_preset_case.py`, `tests/test_migrate_build.py`, `tests/test_navigation.py`, `tests/test_operations.py`, `tests/test_operations_homes.py`, `tests/test_orientation.py`, `tests/test_outside_in.py`, `tests/test_p4_checkpoint.py`, `tests/test_pipeline.py`, `tests/test_pipeline_end_to_end.py`, `tests/test_product_scope.py`, `tests/test_project_integration.py`, `tests/test_prose.py`, `tests/test_publish_workflow.py`, `tests/test_quality_gate.py`, `tests/test_query_graph.py`, `tests/test_readability.py`, `tests/test_release_hygiene.py`, `tests/test_render_formats.py`, `tests/test_review_scope_schema.py`, `tests/test_scan_repo.py`, `tests/test_scope_pipeline.py`, `tests/test_sphinx_support.py`, `tests/test_status.py`, `tests/test_templates.py`, `tests/test_validate_index.py`, `tests/test_verify_doc.py`, `tests/test_write_conf.py` — uses: `shared/scripts/analyze/**`, `shared/scripts/check/**`, `shared/scripts/document/**`, `shared/scripts/publish/**`, `shared/scripts/render/**`, `shared/scripts/review/**`, `shared/scripts/survey/**`, `shared/scripts/build_dir.py`, `shared/scripts/draft_artifact.py`, `shared/scripts/findings.py`, `shared/scripts/migrate_build.py`, `shared/scripts/pipeline.py` — document-codebase and its pipeline of scripts.
- [plugin-living-process](plugin-living-process.md) — owns: `plugins/living-process/**`, `fixtures/living-process/**`, `tests/test_living_process.py` — uses: `shared/scripts/clerk.py`, `shared/references/livingprocess/**` — write-task-card, judge-plan, build-card, judge-change, calibrate-judges and run-living-process.
- [plugin-planning](plugin-planning.md) — owns: `plugins/planning/**`, `fixtures/17-*/**`, `fixtures/18-*/**`, `tests/test_requirements_script.py` — uses: `shared/scripts/requirements/**` — requirements analysis, software requirements and epics.
- [plugin-presentation](plugin-presentation.md) — owns: `plugins/presentation/**`, `fixtures/09-*/**`, `fixtures/22-*/**`, `fixtures/23-*/**`, `tests/test_workflow_slides.py`, `tests/test_presentation_prep.py`, `tests/data/make_company_template.py`, `tests/data/make_flawed_deck.py` — uses: `shared/scripts/pptx/**` — preparing a talk and drawing workflow slides, built with python-pptx.
- [plugin-reasoning](plugin-reasoning.md) — owns: `plugins/reasoning/**` — design-solution, write-plan and coder-handoff.
- [plugin-review](plugin-review.md) — owns: `plugins/review/**`, `fixtures/04-*/**`, `fixtures/05-*/**` — uses: `shared/scripts/detect_stack.py`, `shared/references/review-standard.md` — review-code, review-ui and setup-review-rules.
- [plugin-skill-authoring](plugin-skill-authoring.md) — owns: `plugins/skill-authoring/**`, `fixtures/16-*/**`, `fixtures/21-*/**` — uses: `shared/scripts/port_scan.py` — evaluate-skill and port-skill.
- [plugin-testing](plugin-testing.md) — owns: `plugins/testing/**`, `fixtures/01-*/**`, `fixtures/02-*/**`, `fixtures/03-*/**`, `tests/test_check_env.py` — uses: `shared/scripts/detect_stack.py`, `shared/references/framework-detection.md` — write-tests, review-tests and debug-failing-test.
- [plugin-verification](plugin-verification.md) — owns: `plugins/verification/**`, `fixtures/07-*/**`, `fixtures/08-*/**`, `fixtures/10-*/**`, `fixtures/11-*/**`, `fixtures/12-*/**`, `fixtures/13-*/**`, `fixtures/14-*/**`, `fixtures/15-*/**`, `fixtures/24-*/**`, `tests/test_verification_contract.py`, `tests/test_work_map.py` — setup-verification, verify and validate.

## Intentionally unmapped

These paths have no feature file on purpose; `$V affected` does not report them:
`doc/plan-*.md`, `doc/img/plan-*`, `CHANGELOG.md`, `LICENSE*`.

## Baseline preconditions

- Python 3.12 and 3.13 on `PATH` as `python3.12` and `python3.13`, Node 18 or 22 (a row needs its own major), PlantUML,
  Sphinx with MyST, python-pptx with Pillow under each Python, and `ssh-keygen`. A missing one makes its rows
  `not run`; `$V doctor` lists them.
- Run from the repository root. `curl` for capture examples.
- The eval results folders `plugins/*/evals/results/` are git-ignored and start empty in a fresh checkout; leave them so.

## Sweep order

1. `ci-and-rules`, then `verification-harness` (the manifest and CLI that gate everything).
2. `marketplace-structure`, `shared-materialization`, `catalog-and-site`.
3. `evals`, then `skill-manager`.
4. `internal-export`.
5. The plugin areas, in the order of the root catalog.

## Entry contract

Every feature file has exactly these seven sections, in this order: `Sub-features`, `How to get to it (user POV)`,
`Driving it`, `Expected behavior`, `Suspected bugs`, `Open questions`, `Gotchas`; an area with user-visible state
adds one more, `States`, right after `Expected behavior` (a Mermaid `stateDiagram-v2`, optional `Setup:` and
`Teardown:` lines, and a `| From | Event | To | Drive | Check | Source |` table of the same transitions). Behavior is tagged
`[confirmed: spec <path>]`, `[confirmed: user, <date>]`, `[confirmed: test <path>::<name>]` or `[observed]`. Only
`[confirmed: ...]` entries are pass criteria. `$V` is `.github/verification/verify`.
