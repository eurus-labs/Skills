# Plan 42 — Internal copy kept in sync on GitHub Enterprise, and instruction files corrected

Status: implemented
Date: 2026-12-09
Branch: `docs/repo-internal-sync-and-instructions`
Baseline: `main` at `8095a0dd49b2f485f34dcc9cc7aee8cdfb5f01fe`
Target: `tools/internal/INTERNAL.md`, `doc/internal-export.md`, `tools/internal_export.json`, `tools/configure.py`,
`tests/test_export_internal.py`, `AGENTS.md`, `CONTRIBUTING.md`, `.github/copilot-instructions.md`,
`.github/instructions/**`

## Goal

This plan has two parts, merged into one plan by the user on 2026-12-09.

**The internal copy.** A team keeps an internal copy of this repository on GitHub Enterprise and takes new exports
regularly. Two things block that today:
- `INTERNAL.md` says to copy each new export over the checkout and merge by hand. That leaves files the public
  repository deleted, and overwrites the team's own changes.
- The install commands use the `owner/name` shorthand, which only reaches github.com.

After this plan, `INTERNAL.md` is a complete guide a team and its agents follow without asking anyone. It covers:
- first setup;
- each regular update, through an `upstream` branch that git merges;
- installing from GitHub Enterprise;
- CI on GitHub Enterprise;
- adding internal plugins;
- what an export does not carry.

**The instruction files.** They have fallen behind the code since plans 39 to 41, and in one place they contradict
each other. Their `priority` field is not enforced and, by the user's decision, is no longer needed. After this
plan, each instruction file says in plain words when it applies.

## Decisions

1. **Regular updates go through an `upstream` branch in the internal repository.**
   - `upstream` holds only exports, each configured with the internal repository's `internal.config.json`.
   - The team's own changes live on `main`. Each update is:
     1. take a fresh export;
     2. copy the internal `internal.config.json` into it;
     3. run `python3 tools/configure.py` there;
     4. replace the whole content of the `upstream` worktree with it, so that deleted files are deleted;
     5. commit on `upstream`;
     6. merge `upstream` into `main`.
   - Configuring before the commit makes `upstream` and `main` carry the same values, so a merge shows only what the
     public repository changed.
   - First setup is the same steps with an empty `upstream` branch, from which `main` is then created.
   - `INTERNAL.md` gives the exact commands, including `git worktree` for `upstream`, so the team's working tree is
     never overwritten.
   - Rejected: the current "copy over and merge by hand", because it keeps deleted files and loses internal changes.
     Also rejected: a fork of the public repository, which carries its history and its authors (`INTERNAL.md` already
     forbids it).
2. **A test proves the update flow.** `tests/test_export_internal.py` gains a test that runs the steps of Decision 1
   with git on temporary repositories:
   - export 1, configured with a non-default config, is committed to `upstream`, and `main` is created from it;
   - `main` adds an internal plugin folder and its `marketplace.json` entry, and changes one README line;
   - in a scratch copy of the source, a public file is deleted and another changed, then export 2 is taken and
     committed to `upstream`;
   - `upstream` is merged into `main`.

   After the merge:
   - the deleted file is gone;
   - the changed file has the public change and keeps the configured values;
   - the internal plugin and its marketplace entry remain;
   - `configure.py --check` and `validate.py` pass.

   The commands in the test are the commands in `INTERNAL.md`. A second test fails if they differ, by comparing the
   fenced command block with the test's list.
3. **Installing from GitHub Enterprise uses a full git URL.**
   - A new config key, `marketplace_source`, is the argument of `plugin marketplace add`. Its default is
     `https://git.example.internal/your-org/skills.git`, and its rule is an `https://` URL.
   - In the export it replaces the value that is now mapped to `repository` in exactly the places that build or show
     the `marketplace add` command:
     - the install commands in `README.md` and the plugin READMEs;
     - `GITHUB_SOURCE` in `tools/skill_manager.py` and `site/src/commands.js`;
     - their tests.
   - `repository` keeps its other uses (`owner/name` in the catalog and links). This repository's own files do not
     change for this. Only the mapping and the export do.
   - `claude plugin marketplace add --help` here says it accepts "a URL, path, or GitHub repo". The GitHub Copilot
     CLI is not installed here, so `INTERNAL.md` states that its URL form was not verified. It gives the command to
     try once, and the `owner/name#branch` form's URL equivalent if the CLI documents one. See Open questions.
   - Rejected: keeping `owner/name`, which resolves to github.com and cannot reach a GitHub Enterprise host.
4. **CI on GitHub Enterprise is documented, not rewritten.** The export keeps `.github/workflows/validate.yml` and
   `pages.yml` unchanged. `INTERNAL.md` gains a section that covers:
   - The workflows run as they are where GitHub-hosted runners exist (GitHub Enterprise Cloud).
   - On GitHub Enterprise Server, `runs-on` must name the organization's runner label.
   - The actions they use must be available (`actions/checkout`, `setup-python`, `setup-node`,
     `upload-pages-artifact`, `deploy-pages`), and runners need the network for `apt-get` (PlantUML) and `pip`
     (Sphinx, MyST, python-pptx).
   - `pages.yml` needs GitHub Pages enabled on the instance; without it the `deploy` job fails and `build` still
     proves the page assembles.
   - The full list of required checks is the checks table in `.github/skills/verify-skills/SKILL.md`, which a team
     can run locally with its CLI.
   - Rejected: a config key for `runs-on`. A one-line edit on `main` merges cleanly on later updates unless the public
     workflow changes that line, and a key would add a value most teams never set.
5. **Internal plugins.** `INTERNAL.md` gains rules for adding the team's own plugins:
   - a plugin folder name the public repository does not use;
   - the entry appended at the end of both `marketplace.json` files;
   - a root README catalog row;
   - `python3 tools/build_catalog.py`.

   It says that a later update may conflict in `marketplace.json`, and that the resolution keeps both entries, then
   reruns `validate.py` and `build_catalog.py`.
6. **What an export does not carry.** `INTERNAL.md` gains a short section listing it:
   - the public plans and work logs;
   - the public changelog history;
   - the outside review configuration (the team chooses its own code review and scanning);
   - credentials of any kind.

   Running evals needs the team's own model key or Copilot plan (`doc/running-evals.md`).
7. **Instruction fixes**, each grounded in a file on `main` at the Baseline:
   1. `.github/copilot-instructions.md` says path-scoped rules include ones "specific to … fixtures". Remove
      "fixtures". `.github/instructions/README.md` explains why no fixtures instruction exists.
   2. The layout tree in `project/repo-layout.instructions.md` gains:
      - `.claude-plugin/`, `.github/skills/verify-skills/` and `.github/workflows/`;
      - `site/`, `tests/`, `doc/` and `catalog.json`;
      - the tools that exist (`build_catalog.py`, `build_site.py`, `build_eval_board.py`, `check_eval_definitions.py`,
        `archive_eval_results.py`, `run_eval.py`, `skill_manager.py`, `export_internal.py`, `configure.py`), one line
        each.
   3. Its "Before committing" says `validate.py` "is the gate, and it subsumes the manual checks". Replace it with:
      `validate.py` is one of the checks, and the full list is the checks table of `verify-skills`. This matches
      `AGENTS.md`.
   4. `CONTRIBUTING.md` "Checks before committing" and the Checklist:
      - add that CI also runs every test file, `materialize.py --check`, `check_eval_definitions.py` and the site
        tests;
      - point to `verify-skills` for the full list;
      - add a checklist line: "Every check in `.github/skills/verify-skills/SKILL.md` passes or is reported as not
        run."
   5. `domain/scripts.instructions.md` `applyTo` gains `.github/skills/**/scripts/**`, so the verify CLI (Python
      without a `.py` suffix) gets the script rules, path containment included. Its scope sentence says so. Tests
      under `tests/` stay outside its scope.
   6. Its "Side effects" section says a side effect is declared in the `SKILL.md` that points at the script. Add that a
      script under `tools/` has no `SKILL.md` and declares its side effects in its module docstring, as
      `run_eval.py` and `skill_manager.py` already do.
   7. `AGENTS.md` line 82 and line 83 both state what to run. Keep line 82's quick local loop and call it the quick
      local run, and keep line 83 as the full list. `AGENTS.md` stays under 120 lines.
8. **No `priority` in the instruction files** (decided by the user on 2026-12-09).
   - Remove the `priority:` frontmatter field from every `*.instructions.md`.
   - Remove the `(P1)`…`(P4)` labels from their titles.
   - Reword "Cannot be overridden by any lower-priority instruction" and "No P2, P3, or P4 instruction overrides
     anything here" to say no other instruction file overrides these rules, and that a contradiction between files
     is a bug to fix.
   - Remove the Priority column and the "On `priority`" section of `.github/instructions/README.md`.
   - The folders `universal/`, `org/`, `domain/` and `project/` stay, so no path changes.
   - Rejected: keeping `priority` as documentation of intent. The user judged it unnecessary, and the README already
     says nothing enforces it.
9. **Each instruction file says when it applies.**
   - `.github/instructions/README.md` replaces the tier table with one row per file:
     - its `applyTo` glob;
     - "Applies when", in plain words, naming the kind of work and two concrete examples, such as "editing any
       `SKILL.md`, in a plugin or in `.github/skills/`";
     - "Does not apply to", naming the nearest case people get wrong.
   - Each file's first paragraph after the title repeats its own "Applies when" in one sentence.
   - The README keeps two sections: "Why there is no `fixtures/**` instruction" and "These do not ship".
   - It states how a conflict is settled without priorities: `CONTRIBUTING.md` wins over an instruction file (as
     `.github/copilot-instructions.md` already says), and a contradiction between instruction files is fixed, not
     ranked.
   - For `skill-authoring.instructions.md`, the "Does not apply to" cell says the plugin-only rules (manifests,
     links that must stay inside a plugin folder) do not bind the project-local `.github/skills/verify-skills/`.
10. **The export follows.** Every edit above must keep `python3 tools/export_internal.py --out <empty dir>` passing,
    with its self-check and tests.
    - Update `tools/internal_export.json` in this branch where an edited text was a `replace` or `remove_text` entry.
    - Add the `marketplace_source` key (Decision 3) to `keys`, `INTERNAL.md`'s key table and `configure.py`'s rules.
    - `doc/internal-export.md` gains one paragraph on the `upstream` flow, for the maintainers who produce exports.

## Scope

In:

- `tools/internal/INTERNAL.md`, with these sections:
  - "Set it up", rewritten as the first-setup flow;
  - "Take a new export", rewritten as the `upstream` flow;
  - "Install from GitHub Enterprise";
  - "CI on GitHub Enterprise";
  - "Internal plugins";
  - "What an export does not carry".
- `tools/internal_export.json`, `tools/configure.py` (the `marketplace_source` rule), `doc/internal-export.md`.
- `tests/test_export_internal.py` and, if `configure.py` changes, `tests/test_configure.py`.
- `AGENTS.md`, `CONTRIBUTING.md`, `.github/copilot-instructions.md`, `.github/instructions/README.md` and the seven
  `*.instructions.md` files.
- `CHANGELOG.md`, one line.

Out:

- The bug list from the verify-skills feature map: `run_eval.py` help, the eval-board count, and unknown flags in
  `materialize.py` and `validate.py`. These go into a later plan.
- The open questions from that list, such as removing editor-extension code from `site/src/catalog.js`, or adding
  `pages` to the `verify` gate.
- Any change to CI workflows, `site/`, or the behaviour of `tools/skill_manager.py` in this repository.
- Moving or renaming the instruction folders.
- Running anything against a real GitHub Enterprise instance.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `tools/internal/INTERNAL.md` "Take a new export": copy over, merge by hand | Replace (Decision 1) |
| `README.md:38,53`, `site/src/commands.js:10`, `tools/skill_manager.py:86`: `marketplace add` with an `owner/name` source | Mapped to `marketplace_source` in the export only (Decision 3) |
| `tools/internal_export.json`: 8 keys, `replace`, `remove_text` and the rest | Add a key; update entries hit by edits |
| `.github/copilot-instructions.md` mentions fixture rules | Fix (7.1) |
| `project/repo-layout.instructions.md` layout tree and "Before committing" | Fix (7.2, 7.3) |
| `CONTRIBUTING.md:91-107` and Checklist | Fix (7.4) |
| `domain/scripts.instructions.md` `applyTo: "tools/**/*.py,shared/**/*.py,plugins/**/*.py"` and Side effects | Fix (7.5, 7.6) |
| `AGENTS.md:82-83` (118 lines) | Fix (7.7) |
| `priority:` in 7 files, P-labels in titles, README tier table and "On `priority`" | Remove (Decision 8) |

## Tech stack and constraints

Default: stdlib Python 3.12+, no network, no install. The new test uses the `git` command on temporary repositories,
as `tests/test_export_internal.py` already does.

## Acceptance criteria

- [ ] **The update flow works and matches its documentation.** Checked by:
  - `python3 tests/test_export_internal.py`, with the Decision 2 test;
  - its failure check: delete the `git rm` step from the test's command list, run it, and see it fail because the
    deleted file survives. Then restore.
  - the commands-match test failing when one `INTERNAL.md` command is edited in a scratch copy.
- [ ] **The export installs from a URL.**
  - In a fresh export, `grep -rn "marketplace add" README.md plugins/*/README.md` shows only the
    `marketplace_source` default.
  - `site/src/commands.js` and `tools/skill_manager.py` hold it as the source.
  - After `configure.py` with `marketplace_source` set to `https://ghe.example.com/acme/skills.git`, those places
    show that URL, and `configure.py --check` passes.
  - An `http://` value or a value with a space is refused, and nothing is written.
- [ ] **No `priority` remains.** `grep -rn -E "^priority:|\(P[1-4]|lower-priority|P2, P3" .github/instructions
  .github/copilot-instructions.md` prints nothing.
- [ ] **Every instruction file states when it applies.** The README table has one row per `*.instructions.md`. Every
  file's first paragraph says when it applies. Checked by a test in `tests/test_validate_rules.py`, or a new
  `tests/test_instructions.py`, that:
  - lists the files;
  - compares each `applyTo` with the README row;
  - fails on a file missing from the table or a table row with no file.
- [ ] **The instruction fixes are in place.**
  - `grep -n "fixtures" .github/copilot-instructions.md` prints nothing.
  - The layout tree names every top-level tracked folder. The test above checks this against `git ls-files`, allowing
    a short documented list of exceptions.
  - `grep -n "subsumes" .github/instructions/project/repo-layout.instructions.md` prints nothing.
- [ ] **The export still passes.** `python3 tools/export_internal.py --out <new empty dir outside the repo>` exits 0
  with its self-check and tests.
- [ ] **The repository's required checks pass under Python 3.12 and 3.13**, run one after the other:
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/check_eval_definitions.py`
  - `python3 tools/build_catalog.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - every `tests/test_*.py`
  - `node --test site/test/`
  - `.github/skills/verify-skills/scripts/verify check`, where every row is `passed`, or `not run` only for a tool
    missing on the machine

## Risks

| Risk | How it is handled |
| --- | --- |
| The `upstream` flow works in prose but not in git (deletions kept, internal changes lost) | The Decision 2 test runs the exact documented commands on real git repositories |
| `INTERNAL.md` and the test drift apart later | A test compares the documented commands with the test's command list |
| The Copilot CLI may not accept a full git URL | Stated as unverified in `INTERNAL.md`, with the command to try; listed under Open questions for the user |
| A `replace` entry no longer matches after the instruction edits, so the export stops | The exporter fails loudly on an unmatched entry; the coder updates the mapping in this branch (Decision 10) |
| Removing `priority` loses the "safety wins" intent | The safety and conduct texts still say no other instruction file overrides them, and the README says contradictions are fixed (Decisions 8 and 9) |
| GitHub Enterprise Server runners or Pages differ per instance | Documented as conditions to check, not changed in the workflows (Decision 4) |

## Open questions

- **Not for the coder: the Copilot CLI and full git URLs.** Does `copilot plugin marketplace add` accept a full git
  URL for a GitHub Enterprise host? The CLI is not installed in this environment. The user, or a team on GitHub
  Enterprise, tries it once; `INTERNAL.md` records the result in a later change.
