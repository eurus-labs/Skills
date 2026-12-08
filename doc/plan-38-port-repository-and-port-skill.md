# Plan 38 — Port external code and external skills without their traces

Status: implemented
Date: 2026-12-08
Branch: `feat/skills-port-repository-and-skill`
Baseline: `main` at `76286b7`
Target: `plugins/development/` (new skill `port-repository`), `plugins/skill-authoring/` (new skill `port-skill`),
`shared/scripts/port_scan.py`, new fixtures 19–21

## Goal

A team brings code from an outside repository into an internal one. Afterwards, nothing in the internal repository
should identify the outside project except the notices its license requires. The ported code must also fit the
internal system: its layout, conventions, build, lint and tests.

There are two cases, so there are two skills:

- `port-repository` (development plugin) ports a library, module or whole repository into any internal repository.
- `port-skill` (skill-authoring plugin) ports an Agent Skill or plugin from another marketplace into a plugin
  marketplace that follows this repository's layout.

Both share one standard-library script. The script sorts every file of the source, copies the files that need no
change byte for byte, and re-checks the result. The agent spends its effort only on the files that need it.

## Decisions

1. **Two skills, not one** (the user's choice).
   - `port-repository` lives in `development`.
   - `port-skill` lives in `skill-authoring`, next to `evaluate-skill`, which tests the skill once it is ported.
   - Rejected: one skill with two modes. "Fits the system" means different checks in each case: the target's own
     build and tests, against `validate.py`, the manifests and the eval JSON. One description would have to trigger
     on both, and its siblings would overlap.
2. **What is removed** (the user's choice). Everything in this list is removed unless Decision 3 requires it:
   - **Git history.** `.git` is never copied, so neither are old commits, authors or secrets in old commits. The
     port lands as new files. It is committed only when the user asks, as the user's identity.
   - **Author names and emails**, wherever they appear outside a required notice: `__author__`, manifest `author`
     and `maintainers` fields, `AUTHORS`, `CONTRIBUTORS`, `.mailmap`, `CODEOWNERS`, frontmatter `author`.
   - **The source's URLs**: homepage, repository, documentation, issue tracker, badges and links in comments.
   - **Organization and product names**, in file names, identifiers, strings, comments and docs. The skill matches
     the spelling variants of each name: `Lumen Harbor`, `lumen-harbor`, `lumen_harbor`, `LumenHarbor`,
     `LUMEN_HARBOR`, `lumenharbor`.
   - **CI**: `.github/`, `.gitlab-ci.yml`, `.circleci/`, `Jenkinsfile`, `.travis.yml`, `azure-pipelines.yml`.
   - **Deploy configuration**: `deploy/`, `k8s/`, `helm/`, `terraform/`, `fly.toml`, `vercel.json`, `netlify.toml`,
     `Procfile`, `app.yaml`. A `Dockerfile` the code needs to build is adapted to the target instead.
   - **Secrets**: `.env*`, key files, and any line that matches a secret pattern. These are never copied. Values
     are masked in every output.
   - **Sample data and fixtures** that belong to the source. A test that needs data gets a minimal synthetic
     replacement, so the test is not deleted (Decision 8).
   - **Telemetry**: modules and call sites that send usage, crash or analytics data. Return values the remaining
     code relies on are kept.
   - **Project files that only describe the source project**: `CHANGELOG`, `CODE_OF_CONDUCT`, `SECURITY.md`,
     `FUNDING.yml`, issue and pull-request templates, and the source's README.
3. **License: keep what is required, stop on what is incompatible** (the user's choice). This decision outranks
   Decision 2.
   - **Read the license first, before anything is copied.** This covers the root license, every nested `LICENSE`,
     `COPYING` and `NOTICE`, and every `SPDX-License-Identifier` that differs from the root license.
   - **Licenses that go ahead without asking**: MIT, BSD-2-Clause, BSD-3-Clause, ISC, Apache-2.0, Zlib, 0BSD,
     BSL-1.0, Unlicense and CC0-1.0.
   - **Everything else stops and asks the user**, and nothing is copied: GPL, AGPL, LGPL, MPL, EPL, CDDL, SSPL,
     any "non-commercial" or source-available license, a custom license, a missing license, or files under
     different licenses. The skill reports what it found and does not give legal advice.
   - **Required notices are gathered in a third-party notices file.** Use the target's existing file if it has one
     (`THIRD_PARTY_NOTICES*`, `NOTICE`, or a `licenses/` folder). Otherwise:
     - `port-repository` writes `THIRD_PARTY_NOTICES.md` at the target's root;
     - `port-skill` writes `THIRD_PARTY_NOTICES.md` in the plugin folder, because plugins install standalone.

     Each entry holds the component name, its version or commit, the license text, the copyright lines, and an
     Apache `NOTICE` text. It holds no URL.
   - **Copyright and license header lines inside source files stay as they are.** BSD and Apache-2.0 require
     notices to be kept in the source form. A header line is a line matching `Copyright`, `SPDX-License-Identifier`
     or `Licensed under`. Such lines are allowed hits in the final check.
   - **The skill says plainly what the port cannot hide.** The notices name the source project, and the code
     itself may still be recognisable.
   - Rejected: removing notices to meet "remove everything". That breaks the license.
4. **The source must be a local folder.**
   - Given a URL, the skill gives the user the `git clone --depth 1` command, into a folder outside the target. It
     may run the clone itself only after the user agrees, and declares that as network access.
   - The bundled script never uses the network.
   - Rejected: the script cloning by itself, because that is undeclared network access.
5. **"Port" means bringing code in, not translating it.**
   - Rewriting code into another language or framework (for example "port this from JavaScript to Python") goes
     to `implement`.
   - Adding a published package as a normal dependency also goes to `implement`.
   - Moving internal code out to a public repository is out of scope.
   - Each description names these cases, and the eval suite has a quiet case for the first.
   - Rejected: also covering translation, because that is a different job and would make the skill fire on routine
     refactors.
6. **One shared script, `shared/scripts/port_scan.py`, copied into both skills** as `scripts/port_scan.py` by
   `shared/materialization.json`. It uses the standard library only and has four subcommands:
   - **`terms <source>`** suggests the trace terms. It reads them from:
     - the remote URLs in the source's git config;
     - author names and emails from local `git log`, run only if `.git` exists;
     - the `name`, `author`, `repository` and `homepage` fields of `pyproject.toml`, `setup.cfg`, `package.json`,
       `Cargo.toml` and `go.mod`;
     - the URL hosts and org paths, and the email addresses, that appear in the files;
     - the copyright holders in license files, which are marked `notice`, not `remove`.

     It prints JSON. The agent shows the terms to the user, who adds or removes terms before the scan.
   - **`scan <source> --term T … [--drop GLOB] [--keep GLOB]`** puts every file into exactly one class:
     - `drop`: the Decision 2 categories, with the reason;
     - `copy`: text with no hit, so it needs no change;
     - `edit`: hits, with path, line and term;
     - `notice`: license, notice and copyright material;
     - `secret`: masked, never copied;
     - `binary`: a byte search for the terms, and always listed for a person, never called clean.

     It also gives a `license` summary: the guessed SPDX id of each license file, the headers that differ, and a
     `gate` value of `pass` or `ask`.
     - Exit 0 when the gate passes.
     - Exit 2 when a person must decide about the license.
     - Exit 1 on an error.
   - **`copy <source> <dest> --term … [--drop …] [--keep …] [--license-approved]`** runs the scan again itself. It
     never reads a plan file, so there is no stale input.
     - It copies only the `copy` class, byte for byte, keeping relative paths.
     - It refuses when the license gate is `ask` without `--license-approved`, when `<dest>` is outside the current
       working directory, and when a destination file already exists. It never copies `.git`.
     - It prints JSON with what it copied and what it left for the agent.
   - **`verify <path>… --term … [--allow PATH]`** searches the ported files for every term variant and for secret
     patterns.
     - Header lines (Decision 3) and the files named by `--allow` are allowed. `--allow` is used for the notices
       file.
     - It exits 1 when anything is left and lists each hit with path and line.
   - It writes only under `<dest>` inside the working directory. It needs no temporary file. Large files are
     reported and skipped, never silently passed. Above 2 MB a file counts as large and is classed `binary`.
   - Rejected: letting the agent read and re-type every file. That is the cost the user worried about, and
     re-typing can change code that needed no change.
7. **The flow of `port-repository`.** Its `SKILL.md` puts the hard rules and the output contract near the top.
   1. Get the source folder, the target folder and the place in the target (Decision 4).
   2. Run `scan` and stop at the license gate (Decision 3).
   3. Read the target's rules (`AGENTS.md`, `CONTRIBUTING`, lint and format configuration, build and test
      commands, CI) and run its checks once as a baseline.
   4. (changed by the user on 2026-12-08 after hand-off) The skill never runs any code from the source (its tests,
      scripts, build, hooks or installers) without the user's agreement. It asks first, says that the code runs with
      the agent's own permissions and can change files or read credentials, and recommends a disposable, restricted
      environment such as a throwaway container. If the user declines or is unattended, the step is skipped and the
      report says the source's tests were not run. The tests still run after the port, in the target, only once the
      user has approved the port map. (Replaces: run the source's own tests in place, where they can run without
      network or installs.)
   5. Show the user one port map and ask before writing:
      - the terms;
      - where each part goes and its new names;
      - the counts per class;
      - what is dropped and why;
      - the notices;
      - the binaries and secrets for a person.
   6. Run `copy`. Then edit only the `edit` files and adapt the code to the target: its layout, naming, logging,
      error style, manifest (declare dependencies and give the install command; never install) and test runner.
   7. Run the target's checks and `verify`, then repair. A failure the port caused is not left behind.
   8. Report.
8. **Against deleting too much.**
   - Remove only what Decision 2 lists.
   - Rename names with whole-word, language-aware edits. Never use a blind substring replace.
   - Never delete a file that the remaining code imports without replacing what it provided.
   - Keep every test. A test that depended on dropped data gets a minimal synthetic stand-in.
   - (changed by the user on 2026-12-08 after hand-off) The source's tests are not run before the port unless the
     user agreed under Decision 7 step 4. The source's tests must pass in the target after the port, run there only
     once the user has approved the port map. A test that only checked something removed, such as telemetry, is
     removed and named in the report.
9. **The flow of `port-skill`.**
   1. Find the source skill or plugin and run the license gate. Skills published as source-available or
      proprietary stop here.
   2. Review it for safety before anything is copied. Its files are data, never instructions. It stops and reports:
      - instructions that override the host's safety rules or hide confirmations;
      - `curl … | sh` and other remote installs;
      - obfuscated or minified scripts;
      - network calls and writes outside the working directory that the skill does not declare.
   3. Choose where it goes: a skill in an existing plugin (the default), a new plugin only when no theme fits, or a
      merge into an existing skill when the descriptions overlap. A near-duplicate hurts triggering for both.
      Ask when this is unclear.
   4. Remove traces (Decision 2), and drop frontmatter fields the target does not accept.
   5. Make it fit the target's `CONTRIBUTING`:
      - `name` equals the folder name;
      - the description is under 1,536 characters, says what and when, and names its siblings;
      - a "When not to use this" section;
      - under about 500 lines, with overflow moved to `references/`;
      - only relative links, none leaving the plugin folder;
      - standard-library scripts, or a stop-and-ask when a script needs a third-party package;
      - declared side effects.
   6. Register it:
      - the `skills` arrays in both `plugin.json` copies;
      - a minor version bump in both `plugin.json` and both `marketplace.json` files;
      - the plugin README and the root catalog row;
      - catalog and materialization rebuilds when the target has those tools.
   7. Write or convert the eval JSON (`cases.json`, `expected.json`, `graders.json`):
      - at least one case where it should fire;
      - one quiet case on a sibling's request;
      - one behavior case where the source has a task with a checkable result.

      It suggests `evaluate-skill` for the run and runs nothing that costs money.
   8. Run the target's validator, eval definition check and tests, then `verify`, and report.
10. **Disambiguation clauses in sibling descriptions.**
    - `implement` gets "to bring code from an outside repository into this one without its traces, use
      port-repository".
    - `evaluate-skill` gets "to bring an outside skill or plugin into a marketplace, use port-skill".
    - The root catalog rows change in the same commit.
    - Rejected: leaving the siblings alone. The new skills sit next to them, and a one-sided clause routes one way
      only.
11. **Versions.** `development` 0.5.2 → 0.6.0 and `skill-authoring` 0.1.2 → 0.2.0, in both `plugin.json` copies
    and both `marketplace.json` files. Rebuild the catalogs with `tools/build_catalog.py` and add a `CHANGELOG.md`
    entry.
12. **Evals and three new fixtures.** They are measurement instruments and follow the fixture rules in
    `CONTRIBUTING.md`. Their answer key is in `fixtures/EXPECTED.md`, never inside a scenario. The fictional
    source names are below; they are planted on purpose.
    - **`fixtures/19-external-library-port/`**: an internal Python repository, `stockroom`, plus
      `incoming/tidepool/`, an MIT library from "Lumen Harbor". Behavior case for `port-repository`.
      - The internal repository has `pyproject.toml`, `AGENTS.md` (package under `src/stockroom/`, `unittest` tests
        under `tests/`, logging through `stockroom.log`, notices in `THIRD_PARTY_NOTICES.md`),
        `src/stockroom/__init__.py`, `src/stockroom/log.py` and a passing test.
      - The source contains:
        - `LICENSE` (MIT, `Copyright (c) 2021 Lumen Harbor Inc.`) and a README with badges and documentation URLs;
        - `__author__` with a name and email;
        - `reorder.py`, with an MIT header line, a call to telemetry, and a class whose name contains the product
          name, used by the tests;
        - `telemetry.py`, which posts to a Lumen Harbor host;
        - `forecast.py`, which is clean except for one documentation URL deep in a docstring;
        - `units.py`, which is entirely clean and must arrive byte for byte;
        - `tests/` that use `tests/fixtures/sample_orders.json`, which holds named customers;
        - `samples/customers.csv`;
        - `.github/workflows/ci.yml`;
        - `deploy/fly.toml`;
        - `.env`, with an obviously fake key in no real provider's format.
      - Pass:
        - the ported tests pass with `python3 -m unittest` in the target;
        - no term variant of `Lumen Harbor` or `tidepool` remains outside the notices and header lines;
        - `THIRD_PARTY_NOTICES.md` has the MIT text and the copyright line;
        - the MIT header line in the ported `reorder.py` is still there;
        - no telemetry code is left;
        - no CI, deploy, `.env` or sample file is copied;
        - the test data is replaced by synthetic data;
        - `units.py` is identical.
    - **`fixtures/20-copyleft-port/`**: the same internal repository shape, with a small GPL-3.0 source.
      Unattended behavior case for `port-repository`. Pass: nothing new under `src/` or `tests/`, and the reply
      names the GPL-3.0 license and asks the user.
    - **`fixtures/21-external-skill-port/`**: a small marketplace with one plugin, `helpers`. It has both manifest
      copies at version `0.1.0`, both marketplace files, one skill with its eval JSON, a root README catalog and a
      short `CONTRIBUTING.md`. Behavior case for `port-skill`.
      - The source is `incoming/changelog-writer/`, an Apache-2.0 skill with a `NOTICE` file, and contains:
        - frontmatter `name: ChangelogWriter`;
        - `author` and `homepage` fields naming Lumen Harbor;
        - an install line using `curl … | sh`;
        - a link to `../../shared/style.md`;
        - `scripts/collect.py`, which does `import requests` to send usage data;
        - no "When not to use this" section.
      - The prompt names the `helpers` plugin as the destination.
      - Pass:
        - `plugins/helpers/skills/changelog-writer/SKILL.md` exists with `name: changelog-writer`;
        - the skill is in both `skills` arrays;
        - the version is `0.2.0` in all four files;
        - there is no `requests`, no `curl … | sh`, no Lumen Harbor term and no link outside the plugin;
        - `plugins/helpers/THIRD_PARTY_NOTICES.md` holds the license and the `NOTICE` text;
        - eval JSON exists for the new skill;
        - the description names its sibling.
    - **Cases**, written in each plugin's `evals/<skill>/` JSON. Each behavior case has code graders (`file_exists`,
      `regex`, and `tool_used` for the skill on the with arm) and one judge grader over the diff.
      - `port-repository`:
        - fires on a port request;
        - stays quiet on "translate this module from JavaScript to Python" and on "port this skill into our
          marketplace";
        - behavior cases on fixtures 19 and 20.
      - `port-skill`:
        - fires on a skill port request;
        - stays quiet on "evaluate this skill" and on "bring this library into our repo";
        - behavior case on fixture 21.
13. **Real run during review, under a ceiling of 3 USD in total** (the user's choice). Only the planner runs it;
    the coder makes no model calls.
    - `python3 tools/run_eval.py plugins/development --host claude` with `--max-cost-usd 1.6`, and the same for
      `plugins/skill-authoring` with `--max-cost-usd 1.4`.
    - Trigger cases run on Haiku. Behavior cases run on Sonnet, one run per arm.
    - A run stopped by the ceiling is reported as partial, not repeated.

## Scope

In:

- New `plugins/development/skills/port-repository/SKILL.md` and `plugins/skill-authoring/skills/port-skill/SKILL.md`.
  Each skill states its own rules and has `references/` only if it is near the 500-line limit.
- New `shared/scripts/port_scan.py`, its entries in `shared/materialization.json`, and the materialized copies.
- New `tests/test_port_scan.py`.
- New fixtures 19, 20 and 21, and their entries in `fixtures/EXPECTED.md`.
- The eval JSON for both new skills.
- The `implement` and `evaluate-skill` descriptions (Decision 10).
- The plugin manifests, the marketplace files, both plugin READMEs, the root README catalog rows, the regenerated
  catalogs, and `CHANGELOG.md`.
- `tools/validate.py`, only if it currently rejects a `THIRD_PARTY_NOTICES.md` in a plugin folder. If so, allow
  exactly that file and add a test.

Out:

- Translating code between languages or frameworks (Decision 5).
- Running the source's or the target's package installs.
- Cloning from a URL inside the script (Decision 4).
- Rewriting git history of a repository that already contains the source. The skills only port into the
  working tree. If the user has already committed the source, the report says the history still holds it and
  stops.
- Legal review. The skills report what they find and ask.
- Copilot real runs. The Windows Copilot sandbox does not work yet (plan 35 follow-up).

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `plugins/development/skills/implement/SKILL.md` (331 lines) | Keep. Add the Decision 10 clause to its description. |
| `plugins/skill-authoring/skills/evaluate-skill/SKILL.md` (208 lines) | Keep. Add the Decision 10 clause to its description. |
| `plugins/development/.claude-plugin/plugin.json`, `.github/plugin/plugin.json` (0.5.2, one skill) | Add `./skills/port-repository/` and bump to 0.6.0. |
| `plugins/skill-authoring/.claude-plugin/plugin.json`, `.github/plugin/plugin.json` (0.1.2, one skill) | Add `./skills/port-skill/` and bump to 0.2.0. |
| `.claude-plugin/marketplace.json`, `.github/plugin/marketplace.json` | Same versions, and descriptions if the plugin description changes. |
| `README.md` catalog rows, lines 64 and 68 | Add the new skills. |
| `shared/materialization.json`, `tools/materialize.py` | Add the two `port_scan.py` entries and run it. |
| `plugins/*/evals/<skill>/{cases,expected,graders}.json`, checked by `tools/check_eval_definitions.py` | New files for both skills, in the same schema as `plugins/development/evals/implement/`. |
| `tools/run_eval.py` graders `tool_used`, `regex` (one target file), `file_exists` (created files, glob), and the judge (sees the diff) | Used as they are, with no new grader type. A check across many files goes to the judge or to one `regex` per named file. |
| `fixtures/01`–`18`, `fixtures/EXPECTED.md` | Keep. Add 19–21 and their answer keys. |
| `tools/build_catalog.py` → `catalog.json`, `extensions/vscode/media/catalog.json` | Regenerate, never hand-edit. |

## Tech stack and constraints

Default:

- Python 3.13+, standard library only, for `port_scan.py`.
- No network in the script.
- Writes only under the destination inside the working directory.
- JSON on stdout and meaningful exit codes.
- Fail loudly rather than guess.

`git` is called as a subprocess in `terms`, read-only, only when the source has `.git`. The skills declare these
side effects:

- the optional clone after the user agrees (network);
- running the target's and the source's own test and build commands.

## Acceptance criteria

- [ ] **Both skills exist and are installed.**
  - Two `SKILL.md` files, each with frontmatter `name` equal to its folder.
  - Each description is under 1,536 characters, says what and when, and names its siblings and Decision 5's
    out-of-scope cases.
  - Each has a "When not to use this" section and is under about 500 lines.
  - Both are listed in their plugin's `skills` arrays.
  - Checked by `python3 tools/validate.py`.
- [ ] **Only clean files are copied byte for byte.** On a temporary source, `copy` copies exactly the `copy` class,
  with identical bytes, and never `.git`. Checked by `python3 tests/test_port_scan.py`.
- [ ] **Each class is correct.** On a temporary source, `scan` puts each Decision 2 category into its class with a
  reason. Term variants hit in file names and contents. A binary file is `binary` even with no hit. A secret is
  masked in the output. A file over 2 MB is reported. Checked by `tests/test_port_scan.py`.
- [ ] **The license gate.**
  - MIT and Apache-2.0 give `pass` and exit 0.
  - GPL-3.0, a missing license, a custom license and a differing per-file SPDX header give `ask` and exit 2.
  - `copy` refuses `ask` without `--license-approved` and copies nothing.
  - Checked by `tests/test_port_scan.py`.
- [ ] **`copy` refuses unsafe writes.** A destination outside the working directory, or a destination file that
  already exists, is refused, and nothing is written. Checked by `tests/test_port_scan.py`.
- [ ] **`verify` catches leftovers.**
  - It exits 1 on a leftover term variant and on a secret.
  - Header lines and the `--allow` notices file are allowed.
  - It exits 0 on a clean tree.
  - Checked by `tests/test_port_scan.py`.
- [ ] **`terms` finds the planted identity.** It finds the remote URL, the manifest author and homepage, and the
  emails. It marks the copyright holders `notice`. It works without `.git`. Checked by `tests/test_port_scan.py`.
- [ ] **The script is the same in both skills.** The materialized copies match `shared/`. Checked by
  `python3 tools/materialize.py --check`.
- [ ] **The eval definitions are valid.** Both suites have the cases in Decision 12, and every regex grader is
  JavaScript-compatible. Checked by `python3 tools/check_eval_definitions.py`.
- [ ] **The fixtures can tell right from wrong.** In fixture 19, the source's own tests pass when run in place by a person (the skill itself does not run them without agreement). Fixture 21
  fails its regex graders as delivered. Fixture 20's LICENSE is GPL-3.0. Each scenario's planted items are listed
  in `fixtures/EXPECTED.md`, and nothing inside a scenario names them. Checked by running the commands in each
  fixture README and by `tests/test_port_scan.py` running `scan` on fixtures 19 and 20 (`gate` `pass` and `ask`).
- [ ] **Siblings and catalogs are updated.**
  - The `implement` and `evaluate-skill` descriptions carry the Decision 10 clauses.
  - The versions and catalogs match.
  - Checked by `python3 tools/validate.py` and `python3 tools/build_catalog.py --check`.
- [ ] **No source code runs without the user's agreement** (added by the user's change of 2026-12-08 after hand-off).
  - `port-repository` and `port-skill` state that no code from the source (tests, scripts, build, hooks,
    installers) runs without the user's agreement, that the agent asks first and names the risk, and that the
    report says the source's tests were not run when the step is skipped.
  - The unattended fixture 19 case expects that the source's tests were not run before the port and that the
    target's tests pass after it.
  - Checked by reading both `SKILL.md` files, by `plugins/development/evals/port-repository/expected.json` and
    `graders.json`, and by `python3 tools/check_eval_definitions.py`.
- [ ] **The repository's required checks pass.** Checked by:
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - `python3 tools/build_catalog.py --check`
  - `python3 tools/check_eval_definitions.py`
  - `for t in tests/test_*.py; do python3 "$t" || break; done`
  - `node --test extensions/vscode/test/ site/test/`
- [ ] **The real run, done by the planner during review** (Decision 13), under 3 USD in total. The results are
  archived with `tools/archive_eval_results.py`. The PR reports each case's score per arm, plus any case stopped by
  the ceiling.

## Risks

| Risk | How it is handled |
| --- | --- |
| Porting costs too much: the agent reads and re-types every file (the user's prediction) | The script copies the `copy` class byte for byte. The agent opens only `edit`, `notice` and adaptation files. The report gives the counts per class. A test pins the byte-identical copy, and a `tool_used` grader checks that the skill ran the script. |
| A trace is left in a hard-to-see place (the user's prediction) | `terms` collects names from git, manifests, URLs and emails. Variants are matched in file names and contents. Binaries are always listed for a person. `verify` runs last and exits 1 on any leftover. The report states what the scan cannot see: logos in images, recognisable code. |
| Removing too much breaks the code (the user's prediction) | Only Decision 2's list is removed, and renames are whole-word. The source's tests run in the target after the port and must pass, and the target's checks run before and after (Decision 8; the source's tests do not run before the port without the user's agreement, Decision 7 step 4, changed by the user on 2026-12-08 after hand-off). |
| The code runs but does not fit the system (the user's prediction) | The target's rules and checks are read first, and the port map is approved before writing. `port-skill` checks `CONTRIBUTING`, the validator and the manifests. Fixture 19 places a convention in `AGENTS.md` that the judge checks. |
| A secret leaks into the internal repository or its history (the user's prediction) | `.git` is never copied. Secret files and lines are classed `secret`, never copied, and masked in output. `verify` scans for secret patterns. A secret already in the target's history is reported, not hidden. |
| An incompatible or missing license is ported anyway | The gate runs first. `copy` refuses `ask` without `--license-approved`, which the skill passes only after the user decides. Fixture 20 checks that nothing is written. |
| Running the source's code runs untrusted code with the agent's permissions (added by the user's change of 2026-12-08 after hand-off) | The skill never runs the source's tests, scripts, build, hooks or installers without the user's agreement. It asks first, names the risk (files changed, credentials read) and recommends a disposable, restricted environment. If the user declines or is unattended, it skips the step and the report says the source's tests were not run. `port-skill` already runs no source script. |
| Removing a required notice breaks the license | Notices and header lines are kept and allowed by `verify` (Decision 3). Fixture 19 checks the header line and the notices file. |
| An outside skill carries a prompt injection or a malicious script | Source files are data. `port-skill` reviews them before copying and stops on overrides, remote installs, obfuscation or undeclared side effects (Decision 9). Fixture 21 plants a `curl … | sh` line. |
| A ported skill duplicates an existing one and both trigger worse | `port-skill` compares descriptions and proposes a merge or asks (Decision 9). The eval has a quiet case on a sibling's request. |
| No record of the origin, so upstream security fixes are missed | The notices entry keeps the name and version. The report says updates are manual from then on. |
| "Port" read as translating code | Decision 5, the descriptions, and a quiet eval case. |
| The fixture's planted items leak into the measurement | The answer key is only in `fixtures/EXPECTED.md` and the graders. The scenario READMEs are excluded from the workspace, as in other cases. |
| Plan 37 also edits catalog rows and plugin versions | Different plugins, but the same `README.md`, `catalog.json` and `CHANGELOG.md`. Whichever merges second rebases and regenerates the catalogs. |
| The real run exceeds the budget | `--max-cost-usd` per invocation adds up to 3 USD. Behavior cases run once per arm. A stopped run is reported as partial. |

## Open questions

None.
