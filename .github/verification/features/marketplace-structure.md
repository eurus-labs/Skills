# Marketplace structure

The manifests, the plugin and skill layout, and `tools/validate.py`, the structural gate that checks them.

## Sub-features
- plugin-manifest: each `plugins/<plugin>/` has `.github/plugin/plugin.json` and an identical `.claude-plugin/plugin.json`; `name` equals the folder.
- marketplace-manifest: `.github/plugin/marketplace.json` lists every plugin; `.claude-plugin/marketplace.json` is a byte-identical copy, and each `source` starts with `./`.
- skill-frontmatter: `name` equals the folder, `description` is present and under the 1,536-character limit, only allowed keys are used.
- skill-budget: a `SKILL.md` is at most 500 lines and has a "When not to use" section; a reference over 300 lines opens with `## Contents`.
- links: no dead link, no link that leaves the plugin folder, no in-file anchor that no heading produces.
- readme-catalog: every plugin has a row in the root `README.md`.
- merge-markers: an unresolved conflict marker in a tracked text file fails.
- template: `plugins/_template/` is the scaffold and is not installable.

## How to get to it (user POV)
- A contributor edits a plugin and runs `python3 tools/validate.py` from the repository root; CI runs the same command once per Python version.
- A user installs a plugin from the marketplace file; a manifest or source path that is wrong makes the install fail.

## Driving it
- `$V run marketplace-structure` runs the marketplace structure probe and gate checks (`validate-py312`, `validate-py313`, `materialize-py312`, `materialize-py313`, and unit tests).
- `$V capture validate -- python3 tools/validate.py` → expect exit 0 and `OK 9 plugin(s), 20 skill(s) -- all checks passed`.
- Failure path, in a throwaway copy made with `git archive HEAD` (never in the working tree): change a skill's frontmatter `name` so it differs from its folder; expect exit 1 and a `FAIL` line naming the file and both names.
- `$V check validate-py312 validate-py313 materialize-py312 materialize-py313` for the gate itself.

## Expected behavior
- A clean tree prints `OK <n> plugin(s), <m> skill(s) -- all checks passed` and exits 0. [observed]
- A skill whose frontmatter `name` differs from its folder fails with `frontmatter name is 'x' but the folder is 'y'` and exit 1, and a summary line `1 problem(s).` [confirmed: spec CONTRIBUTING.md#checks-before-committing]
- A skill with no "When not to use" section fails; one with the section passes. [confirmed: test tests/test_validate_rules.py::WhenNotToUse.test_a_skill_without_the_section_fails]
- A reference over 300 lines with no `## Contents`, or whose contents anchor is broken, fails; a short one needs none. [confirmed: test tests/test_validate_rules.py::ReferenceContents.test_a_long_reference_without_contents_fails]
- A missing or drifted `.claude-plugin/plugin.json` copy fails; an identical copy passes; every real plugin has one. [confirmed: test tests/test_claude_manifest.py::ClaudeManifest.test_a_copy_that_drifted_fails]
- The two marketplace files must be identical and every `source` must start with `./`; a missing or drifted copy fails. [confirmed: test tests/test_claude_marketplace.py::ClaudeMarketplace.test_a_drifted_copy_fails]
- An unresolved merge conflict in a reference fails; a setext heading, a lone separator and a fenced example do not. [confirmed: test tests/test_validate_merge_markers.py::MergeMarkerTests.test_diff3_conflict_is_rejected]
- A skill that hands nothing off to a sibling in its plugin produces a warning, not a failure. [confirmed: test tests/test_validate_rules.py::HandOff.test_a_sibling_with_no_hand_off_warns]
- `validate.py --help` prints usage, runs no check and exits 0; any other argument exits 2 before a check runs; no argument runs the whole validation. [confirmed: test tests/test_validate_cli.py::Arguments.test_an_unknown_argument_exits_2_before_any_check]
- Drift between `shared/` and a materialized copy makes `validate.py` fail and print the fix, `python3 tools/materialize.py`. [observed]

## Suspected bugs
- None found.

## Open questions
None.

## Gotchas
- The README catalog check, the manifest `version` and `description` agreement and the skill list in `plugin.json` all fail only in `validate.py`; a skill folder missing from `skills[]` silently does not install.
- `plugins/_template/` is validated like a plugin folder but is not in the marketplace.
- Run `validate.py` under both `python3.12` and `python3.13`; the rows `validate-py312` and `validate-py313` do.
- Decision, 2026-12-10: `validate.py` takes no target path: it validates the whole marketplace, so a path has no meaning there. It parses its arguments with `argparse`, so an unknown flag is an error. [confirmed: user, 2026-12-10]
- Decision, 2026-12-10: tests derive the counts of plugins, skills, eval cases and graders from the files on disk with `json` and `glob`, never from a literal, so adding a skill or a case breaks none of them. A new test that needs a count reads it the same way. [confirmed: user, 2026-12-10]
