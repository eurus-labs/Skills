# Plan 40 — Internal export with config-driven identity

Status: implemented
Date: 2026-12-08
Branch: `feat/tools-internal-export`
Baseline: `main` at `57656c6`. Implementation starts after `eurus-labs/Skills#116` (port skills) and
`eurus-labs/Skills#117` (extension removal) are merged; the coder then rebases onto that `main` and re-checks this
Baseline section.
Target: `tools/export_internal.py`, `tools/internal_export.json`, `tools/configure.py`, `doc/internal-export.md`,
tests

## Goal

A team can take an internal version of this repository that carries no eurus-labs data and none of the user's
identity. Every place that names eurus-labs, the user, or another outside party or host gets a neutral placeholder,
and a bundled script sets those values from one config file. A guideline tells people and agents how to keep the
internal copy configured. The export can be run again whenever this repository changes.

## Decisions

1. **Keep this repository as it is, and add an export tool** (the user's choice).
   - `python3 tools/export_internal.py --out <empty folder>` writes the internal version:
     - the tracked files at `HEAD` (`git ls-files`, read from the index, never the working tree);
     - no `.git` folder and no git history;
     - the Decision 4 removals.
   - It refuses an `--out` that exists and is not empty, or that lies inside this repository.
   - Rejected: converting this repository itself to placeholders. Every file would change, and the public repository
     would need configuring too.
2. **Everything outside is a config value.**
   - Every place that names one of these becomes a key in `internal.config.json` in the export:
     - eurus-labs: the marketplace name, the `eurus-labs/Skills` repository, the GitHub owner, the plugin author,
       and the "Eurus Skills" display names;
     - the user: `Eurus`, `Eurus7895`, the no-reply address;
     - an outside host: `github.com` repository URLs, `raw.githubusercontent.com` catalog URLs, the GitHub Pages
       URL, and `code.claude.com` documentation links.
   - The keys are:
     - `marketplace`
     - `owner`
     - `repository`
     - `repository_url`
     - `catalog_url`
     - `pages_url`
     - `display_name`
     - `author_name`
     - `claude_docs_url`
   - The exporter's mapping file holds the exact list, and the coder adds a key for each further outside value it
     finds. The list in the guideline (Decision 6) must match the mapping.
   - Code identifiers that carry the name (`EurusTheme`, `EurusCatalog`, `EurusCommands`, `EurusSite`) get fixed
     neutral names in the export (`SkillsTheme` and so on), not config values, because a config value could break
     JavaScript.
   - Standards and test hosts are not outside information and stay as they are:
     - `json-schema.org`, `schemas.openxmlformats.org`;
     - `example.*`, `*.invalid`, `*.test`, `127.0.0.1`.
3. **The placeholders are working neutral values.** The user asked for "a script and a guideline for agents to
   update"; this fixes the form.
   - The export's defaults are valid values that are obviously placeholders:
     - marketplace `your-org-skills`;
     - owner `your-org`;
     - repository `your-org/skills`;
     - URLs under `https://git.example.internal/` and `https://docs.example.internal/`;
     - author `Your Name`.
   - The export then passes `tools/validate.py` and its tests before anyone configures it.
   - The exporter checks that each default occurs only where the mapping put it, so `configure.py` can replace it
     safely.
   - Rejected: `{{TOKEN}}` placeholders. Manifests, plugin names and tests would be invalid until configured.
4. **Removed from the export** (the user's choice):
   - every `doc/plan-*.md`, `doc/e2e-evaluation.md`, and any other doc that is a log of eurus-labs work rather than
     guidance. The coder lists each removed doc in the PR;
   - `CHANGELOG.md`, replaced by an empty starter: a heading and an "Unreleased" section;
   - mentions of outside review services (Codex, CodeQL, the Codex connector) in `AGENTS.md`, `.github/instructions/`
     and docs. The rule they carry stays in neutral words: the "no `codex` or `claude` in branch names" rule becomes
     "no tool or AI names in branch names". Any CodeQL workflow file is removed if one exists. `validate.yml` and
     `pages.yml` stay, with their URLs configured;
   - `.github/plugin/marketplace.json` and `.claude-plugin/marketplace.json` keep their structure, with the
     configured names.

   Kept as they are:
   - the evals' archived results, the fixtures, `site/` and the public page workflow, because the user did not ask to
     remove them. Each still goes through the trace check (Decision 5);
   - eval archive files whose text holds an outside host from a recorded run are kept byte for byte. They are listed
     in the mapping as allowed, so `archive_eval_results.py --check` still passes in the export.
5. **The export fails loudly when the mapping drifts.**
   - `tools/internal_export.json` lists:
     - each replacement (path glob, exact old text, config key or fixed new text);
     - each removal (path glob, or an exact block of text);
     - the paths allowed to keep an outside host.
   - An entry that matches nothing is an error. Then the source has changed and the mapping needs updating.
   - After writing, the exporter scans the whole export, case-insensitively, for `eurus`, `Eurus7895`, `56497078`,
     `codex`, `codeql`, `github.com/eurus-labs` and `raw.githubusercontent.com/eurus-labs`. It also scans for the
     outside hosts of Decision 2, outside the allowed paths. It exits 1 with each hit (path and line) and deletes
     the incomplete export.
   - It then runs `tools/validate.py` and `tools/build_catalog.py --check` inside the export and reports their result.
6. **`configure.py` and its guideline ship in the export.**
   - **The files.** The exporter writes into the export:
     - `internal.config.json`, holding the defaults;
     - `.internal-config.state.json`, the values currently applied and, for each key, the files that hold it;
     - `tools/configure.py`;
     - `INTERNAL.md`;
     - a short `AGENTS.md` section pointing to `INTERNAL.md`.
   - **`python3 tools/configure.py`:**
     - It checks each new value:
       - `marketplace` and `owner` are kebab-case;
       - `repository` is `owner/name`;
       - URLs are `https://`;
       - `author_name` is not empty.
     - It replaces each current value with the new one, only in the files the state file lists for that key.
     - It rebuilds `catalog.json` with `tools/build_catalog.py`, updates the state file and prints what changed.
     - It can be run again any number of times.
     - It refuses, with a message and no write, when:
       - a value is invalid;
       - a current value is missing from a listed file, because someone hand-edited it;
       - a new value already occurs elsewhere in the repository.
   - **`python3 tools/configure.py --check`** exits 1 when the tree does not match the config, or when a default
     placeholder remains while the config sets a real value.
   - **`INTERNAL.md`** is the guideline for people and agents:
     - what each key means and where it is used;
     - never hardcode an organization, person, repository or host name; add a key instead;
     - run `configure.py --check` before a pull request;
     - how to take a new export: run the exporter in this repository, copy over the internal checkout except
       `internal.config.json`, then run `configure.py` and merge the internal changes by hand.
   - **`doc/internal-export.md`** in this repository tells maintainers:
     - how to run the exporter;
     - how to update `internal_export.json` when it reports drift;
     - that a new outside value needs a mapping entry in the same pull request.
7. **Re-export is repeatable** (the user's choice). The same commit and mapping give the same files: sorted paths,
   no timestamps or machine paths in the output. The exporter records the source commit sha in
   `.internal-config.state.json` and in nothing else. The sha is not outside information about a person or host;
   it lets a team see which version it has.
8. **The scripts use the standard library only, on Python 3.13+.** No network. They write only under `--out`, or, for
   `configure.py`, inside the repository it runs in.
9. **The Python floor is 3.12 for the whole repository** (changed by the user on 2026-12-08 after hand-off). The
   internal version runs on Python 3.12. This replaces the "3.13+" floor in Decision 8 and everywhere else.
   - Every statement of the floor says "Python 3.12+": `AGENTS.md`, `CONTRIBUTING.md`,
     `.github/instructions/domain/scripts.instructions.md`, and any README, skill or doc that states it. Only floor
     statements change; history (`CHANGELOG.md` entries, other plans, recorded runs) is left as written.
   - The CI `validate` job in `.github/workflows/validate.yml` runs on the matrix `["3.12", "3.13"]`. The required
     `verify` job keeps its name and depends on every leg. `pages.yml` builds on 3.12.
   - The exporter's self-check (Decision 5) runs the export's `tools/validate.py` and tests with the lowest supported
     Python it can find. It prefers `python3.12` on `PATH`, prints which interpreter ran, and says so when 3.12 is
     not found.
   - A construct that exists only in Python 3.13 is replaced with a 3.12-compatible one.

## Scope

In:

- New `tools/export_internal.py`, `tools/internal_export.json` and `tools/configure.py`. `configure.py` lives in this
  repository too, so it is tested here, and the exporter copies it into the export.
- New `doc/internal-export.md`. The `INTERNAL.md` template text is stored in the mapping or as `tools/internal/INTERNAL.md`.
- New `tests/test_export_internal.py` and `tests/test_configure.py`.
- `README.md`, a short "Internal version" note linking `doc/internal-export.md`, and an `AGENTS.md` line naming the
  tools. `CHANGELOG.md` gets an entry.
- Decision 9: the floor statements in `AGENTS.md`, `CONTRIBUTING.md`, `.github/instructions/domain/scripts.instructions.md`,
  `.github/workflows/validate.yml` and `pages.yml`, and any README, skill or doc that states the floor (found with
  `git grep -n "3\.13"`).

Out:

- Pushing the export anywhere, or creating a repository. The user pushes it to the internal git host.
- Merging internal changes back into this repository.
- Renaming anything in this repository.
- Changing eval results, fixtures or skill behavior.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| About 450 lines mentioning `eurus`, mostly `eurus-labs`, `eurus-labs/Skills` and "Eurus Skills". `extensions/vscode/` holds many of them and is removed by #117 first. | Covered by the mapping in the export only. |
| `tools/build_catalog.py` `SOURCE = "eurus-labs/Skills"` (line 35) and raw catalog URLs | Mapped to `repository` and `catalog_url`. |
| `plugins/*/.claude-plugin/plugin.json` and `.github/plugin/plugin.json` `author.name` and `repository`, and both `marketplace.json` files | Mapped to `author_name`, `repository_url` and `marketplace`. |
| `site/index.html` and `site/*.js` display names and links | Mapped, with fixed neutral JS identifiers. |
| `AGENTS.md:98` and `.github/instructions/org/git-conventions.instructions.md:17` (codex rule) | Neutral wording in the export. |
| 180 `code.claude.com` links, in skills, docs and eval archives | `claude_docs_url` outside the archives. |
| `doc/plan-*.md`, `doc/e2e-evaluation.md`, `CHANGELOG.md` | Removed or replaced in the export. |
| `tools/archive_eval_results.py --check` | Must pass in the export. |

## Tech stack and constraints

Default: stdlib-only Python 3.12+ (Decision 9), no network, JSON config, writes only where Decision 8 says.

## Acceptance criteria

- [ ] **The export holds no eurus-labs data or user identity.** A temp export contains no match for `eurus`,
  `Eurus7895`, `56497078`, `codex` or `codeql` (case-insensitive), and no outside host outside the allowed archive
  paths. It has no `.git`, no `doc/plan-*.md` and no history `CHANGELOG.md`. Checked by
  `python3 tests/test_export_internal.py`, which runs the exporter on this repository.
- [ ] **The export works unconfigured.** `python3 tools/validate.py`, `python3 tools/build_catalog.py --check`,
  `python3 tools/archive_eval_results.py --check`, every `tests/test_*.py` and `node --test site/test/` pass inside it.
  Checked by `tests/test_export_internal.py` running them in the export, or by the coder doing so and reporting the
  output.
- [ ] **Drift fails loudly.** A mapping entry that matches nothing, a forbidden term left behind, and an `--out` that
  exists, is not empty or lies inside the repository each exit 1. A failed run leaves no partial export. Checked by
  `tests/test_export_internal.py`.
- [ ] **The export is repeatable.** Two exports of the same commit are byte-identical. Checked by
  `tests/test_export_internal.py`.
- [ ] **`configure.py` applies a config and can be rerun.**
  - Applying a config changes every listed place, and `--check` then passes.
  - Applying a second config replaces the first.
  - The catalog is rebuilt.
  - Checked by `python3 tests/test_configure.py` on a temp export.
- [ ] **`configure.py` refuses bad input and writes nothing.** This covers an invalid name or URL, a listed value
  hand-edited away, and a new value that already occurs elsewhere. `--check` exits 1 on a tree that does not match.
  Checked by `tests/test_configure.py`.
- [ ] **The guideline matches the mapping.** `INTERNAL.md` lists exactly the config keys in the mapping. Checked by a
  test.
- [ ] **The floor is Python 3.12** (Decision 9, changed by the user on 2026-12-08 after hand-off).
  - No floor statement says 3.13 (`git grep -n "3\.13"` shows only history and the CI matrix leg).
  - `validate.yml` runs `validate` on `["3.12", "3.13"]`, and `verify` depends on `validate` and `site`, so on every leg.
  - The exporter's self-check names the interpreter it used and prefers `python3.12`; a test covers the "3.12 not
    found" message.
  - Every required check below passes under `python3.12` and under `python3.13`.
- [ ] **The repository's required checks pass.** Checked by:
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - `python3 tools/build_catalog.py --check`
  - `python3 tools/check_eval_definitions.py`
  - every `tests/test_*.py`
  - `node --test site/test/`

## Risks

| Risk | How it is handled |
| --- | --- |
| A eurus-labs mention is added later and leaks into an export | The final scan fails the export, and the mapping must be updated (Decision 5). |
| A placeholder value also occurs in ordinary text, so `configure.py` replaces the wrong thing | Replacements happen only in recorded files. Defaults are checked to be unique, and new values are refused if they already occur. |
| Removing doc sections breaks links in other docs | `validate.py` checks links in the export, and the export must pass it. |
| Eval archives hold outside hosts from recorded runs | They are allowed by path and kept byte for byte, so the archive check still passes. The PR lists them. |
| Someone hand-edits a configured value | `configure.py` refuses and names the file, and `--check` catches it before a PR. |
| The user's identity is in git history | The export has no history. The guideline says to start the internal repository from the export, not from a fork. |
| Rebase conflicts with #116 and #117 | Implementation starts after both merge (Baseline). |

## Open questions

None.
