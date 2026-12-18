# Plugin: skill-authoring

The `skill-authoring` plugin: `evaluate-skill` (static, triggering and behavior evaluation of an Agent Skill, by writing an eval suite) and `port-skill` (bring a skill or plugin from another marketplace into this one, safely and without the origin's traces). It bundles `port_scan.py`, copied from `shared/`.

## Sub-features
- evaluate-skill: writes an eval suite in `claude plugin eval`'s format and runs it only with the user's agreement.
- port-skill: checks the license, reviews files for unsafe instructions, removes names and links, fits the skill to `CONTRIBUTING.md`, registers it in the manifests, the README and the catalog, and writes its eval JSON.
- port-scan: `scripts/port_scan.py` with `terms`, `scan`, `copy` and `verify`.

## How to get to it (user POV)
- Install with `<host> plugin install skill-authoring@<marketplace>`, then ask the agent to evaluate a skill or to port one in.

## Driving it
- `$V capture scan-usage -- python3 shared/scripts/port_scan.py --help` → expect the four commands and exit 0.
- `$V capture tests -- python3 tests/test_port_scan.py`; the area has no test of its own beyond it.
- Evals of the plugin cover fixtures 16 and 21; never run here without the user's agreement and a named ceiling.

## Expected behavior
- `port_scan.py --help` lists `terms`, `scan`, `copy` and `verify`. [observed]
- A permissive license passes with exit 0. [confirmed: test tests/test_port_scan.py::test_permissive_licenses_pass_with_exit_zero]
- A GPL, missing or custom license, or a differing header, asks with exit 2. [confirmed: test tests/test_port_scan.py::test_gpl_missing_custom_and_a_differing_header_ask_with_exit_two]
- `evaluate-skill` writes `claude plugin eval` format; this repository keeps evals as JSON under `evals/<skill>/`, so a suite is converted before commit. [confirmed: spec CONTRIBUTING.md#eval-definitions-as-json]

## Suspected bugs
- None found.

## Open questions
- None.

## Gotchas
- The same script ships in `development`; a change to `shared/scripts/port_scan.py` reaches both plugins.
- Fixtures 16 and 21 are inputs of the evals: never repair them.
