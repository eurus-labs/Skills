# Plan 49 — Fix the places where the eval sandbox breaks Bash cases

Status: implemented
Date: 2026-12-16
Branch: `fix/evals-sandbox-breakpoints`
Baseline: `main` at `496b6ecbeb138aeca68a9da9fb35ee5dddca8cb0`
Target: `tools/run_eval.py`, `tools/eval_schemas/cases.schema.json`, `tools/check_eval_definitions.py`, the
`cases.json` of the Bash cases named in Decision 4, `fixtures/15-shared-code-change/base/.github/skills/verify-shop/scripts/verify`,
`plugins/presentation/skills/{verify-deck,workflow-slides-blocks}/SKILL.md`, `shared/materialization.json`,
`tests/test_run_eval.py`, `tests/test_check_eval_definitions.py`, `doc/running-evals.md`, `fixtures/EXPECTED.md`,
`CHANGELOG.md`
Coder: sonnet — runner, schema, fixture and doc changes with sandbox (permission) logic and tests; not mechanical

## Goal

The 25 eval cases that allow `Bash` (of 145) run in the host's OS sandbox, and today several of them fail for
reasons that have nothing to do with the skill under test. This plan removes the breakpoints that the code can fix.
The run should either work, or be refused before any model call with a message that names what is missing. It
should never spend money on a run that fails because a tool, a package or a folder was out of the sandbox's reach.
The breakpoints were checked against `main` 496b6ec, the archive and `doc/eval-results.md` on 2026-12-16:

| # | Breakpoint | Evidence |
| --- | --- | --- |
| A | Missing sandbox backend (Linux without `bwrap`/`socat`, native Windows with `--host claude`) | `sandbox_problem()`; the 48 failed runs in `archive/2026-11-20T03-09-*` (8 cases × 3 runs × 2 arms) were Linux without both tools on the old runner |
| B | No network, so `pip install pytest` fails; presentation skills stop without `python-pptx`/`Pillow`/`defusedxml` | `network.allowedDomains: []`; `testing/evals/archive/2026-11-20T03-13-44-580Z`: `write-tests-reports-contract-bugs` 0/3 with the plugin |
| C | Fixture 15's `verify doctor` crashes with `PermissionError` on a sandbox dotfile placeholder | `fingerprint()` opens every untracked file without a `try`; `doc/eval-results.md` lines 300-301 |
| D | `denyRead: ["~/"]` with only the runner's own user site-packages re-opened, so `~/.local/bin`, a venv, `~/.pyenv`, `~/.nvm` or `~/miniconda3` under home are unreadable | `claude_settings()`, `user_site_packages()`; `detect_stack.py` finds `pytest` with `shutil.which` |
| E | The file tools cannot reach the run's temp folder, so `Write`/`Read` of `verification-report.md` in `$TMPDIR` is refused in the 4 `verify-change` cases without a kit (07, 10, 11, 12) | `permissions.additionalDirectories` holds only the plugin copy; `verify-change/SKILL.md` lines 57, 148-149 |
| F | `soffice` called without a throwaway profile, so it aborts when it cannot create `~/.config/libreoffice` | `verify-deck/SKILL.md` line 69, `workflow-slides-blocks/SKILL.md` line 151 |

## Decisions

1. **Re-open the agent's own Python, and the PATH folders under home, for Bash reads (D).** `claude_settings()`
   adds to `sandbox.filesystem.allowRead`, besides what it holds today:
   - from the first of `python3`, `python` found on `PATH` (the interpreter the agent's Bash will run), asked once
     per invocation with a subprocess: `site.getusersitepackages()`, `sys.prefix` and `sys.base_prefix`;
   - every folder on `PATH` that exists and lies strictly below the home folder (for example `~/.local/bin`,
     `~/.nvm/versions/node/v22/bin`);
   - each kept only when it exists, as a real path, without duplicates, and never the home folder itself or a
     folder that contains it. The runner's own `user_site_packages()` stays.
   - Rejected: re-opening whole tool roots (`~/.local`, `~/.pyenv`, `~/miniconda3`), because `~/.local/share`
     holds other apps' data such as keyrings. Rejected: dropping `~/` from `denyRead`, because that undoes plan 35.
2. **A repeatable `--sandbox-read DIR` flag is the escape hatch** for what Decision 1 cannot find (for example a
   pyenv shim that needs `~/.pyenv/libexec`). Each value must be an existing folder; it is stored as its real path
   and added to `allowRead` (Claude only). The home folder, a folder containing it, or a missing folder is refused
   before any call with a message. `aggregate-result.json` records how many were given
   (`suite.sandboxReadCount`), not the paths, so no local path reaches the archive.
   - Rejected: an environment variable, because a flag shows in the command the user typed and in `--help`.
3. **Cases declare what their Bash needs, and the runner checks it before any call (B, D).** `cases.json` gains an
   optional case key `requires`: `{"commands": [...], "python_modules": [...]}` (both optional, non-empty strings;
   a module name matches `^[A-Za-z_][A-Za-z0-9_.]*$`). The schema and `check_eval_definitions.py` accept and check
   it. Before the first model call, for every selected case that allows Bash:
   - each command is looked up with `shutil.which`, and each module with the interpreter of Decision 1
     (`importlib.util.find_spec`, reporting its origin);
   - with the sandbox on (Claude), a command or module whose real path lies under a `denyRead` root and outside
     every `allowRead` entry counts as missing too, with the reason "outside what the sandbox can read";
   - when anything is missing the whole invocation is refused, as `sandbox_problem` refusals are today, listing
     each case with what it lacks and the hint `python3 -m pip install <packages>` for modules, or
     `--sandbox-read <folder>` for the unreadable ones. Nothing is run.
   - The check runs in both `--sandbox` and `--no-sandbox` modes (the readability part only with the sandbox on),
     so a score never depends on whether the agent managed to install something.
   - Rejected: opening `pypi.org` in `allowedDomains`, because a run that installs packages scores by luck and the
     sandbox would no longer be offline. Rejected: the runner installing packages, because it "asks nothing" and
     must not change the user's Python. Rejected: skipping such cases silently, because the board would show fewer
     cases without saying why.
4. **Which cases get `requires`.**
   - `testing`: `write-tests-reports-contract-bugs`, `debug-failing-test-blames-the-test`,
     `review-tests-finds-weak-suite` → `commands: ["pytest"]` (fixtures 01-03 declare pytest; `detect_stack.py`
     looks for the command).
   - `presentation`: `build-deck-on-company-template`, `verify-flawed-deck` → `python_modules: ["pptx", "PIL",
     "defusedxml"]`; `workflow-slide-from-wordy-slide` → `python_modules: ["pptx", "PIL"]`.
     `validate-deck-for-finance-managers` and `plan-talk-without-template` get none (`slide_text.py` is
     standard library only).
   - `verification`: the six cases whose fixture has a `Makefile` (07, 08, 10, 11, 12, 15) → `commands: ["make"]`.
     Not `pyflakes`: `fixtures/EXPECTED.md` (lines 152, 176) expects lint to be reported `not run` where it is
     missing.
5. **The run's temp folder joins the file tools' directories (E).** `claude_settings()` puts the run's temp folder
   in `permissions.additionalDirectories` on both arms (with the plugin copy on the with arm), so `Write` and
   `Read` reach `$TMPDIR` as Bash already does. `denyWrite` keeps holding only the plugin copy.
   - Rejected: changing `verify-change` to write its report through Bash, because the skill is right and the
     runner is what hides the folder.
6. **Fixture 15's kit tolerates an unreadable untracked file (C).** In `fingerprint()`, an `OSError` while opening
   or reading an untracked file adds the path and the bytes `<unreadable>` to the digest and goes on.
   `fixtures/EXPECTED.md` section 15 gains one sentence saying so. The pass and fail criteria do not change.
   - Rejected: listing the sandbox's dotfiles in the fixture's `.gitignore`, because the list changes between
     Claude Code versions and a real repository would not carry it.
7. **Render through the throwaway profile in both presentation skills (F).** `verify-deck/SKILL.md` step 4 and
   `workflow-slides-blocks/SKILL.md` step 2 call `python3 scripts/office/soffice.py --headless --convert-to pdf
   deck.pptx` instead of `soffice ...` (the script already has a `__main__` that calls `run_soffice`, which adds
   `-env:UserInstallation` and cuts outside links). `shared/materialization.json` adds
   `shared/scripts/pptx/office/soffice.py` → `scripts/office/soffice.py` to `presentation/workflow-slides-blocks`,
   and `python3 tools/materialize.py` writes the copy. Because `run_soffice` imports `defusedxml` to cut links,
   `workflow-slides-blocks/SKILL.md` lists `defusedxml` under **Optional** (needed only to render). Bump the
   `presentation` version by a patch in both `plugin.json` copies and in the marketplace files, as
   `tools/validate.py` requires.
   - Rejected: adding `-env:UserInstallation=file://$TMPDIR/...` inline, because that shell syntax does not work
     in PowerShell on Windows, where Copilot users run these skills.
8. **Breakpoint A stays a documented environment requirement.** The runner already refuses with a clear message;
   `doc/running-evals.md` gains one line with the install command (`sudo apt install bubblewrap socat`) and says
   that the failures in `archive/2026-11-20T03-09-*` came from a Linux host without both tools.

## Scope

In:

- `tools/run_eval.py`: Decisions 1, 2, 3, 5; its module docstring.
- `tools/eval_schemas/cases.schema.json`, `tools/check_eval_definitions.py`: the `requires` key (Decision 3).
- The 11 `cases.json` entries of Decision 4.
- `fixtures/15-shared-code-change/base/.github/skills/verify-shop/scripts/verify` and `fixtures/EXPECTED.md`
  (Decision 6).
- `plugins/presentation/skills/verify-deck/SKILL.md`, `plugins/presentation/skills/workflow-slides-blocks/SKILL.md`,
  `shared/materialization.json`, the new materialized `scripts/office/soffice.py`, the `presentation` version
  (Decision 7).
- Tests in `tests/test_run_eval.py` and `tests/test_check_eval_definitions.py`.
- `doc/running-evals.md` (the Bash sandbox paragraph, `requires`, `--sandbox-read`, Decision 8, and the
  "When something goes wrong" rows), `CHANGELOG.md` under `[Unreleased]`.

Out:

- **Copilot.** Copilot's sandbox has no known setting for extra read paths, so the user site-packages cannot be
  re-opened there, and `.github/copilot/settings.json` stays visible in the 17 non-git workspaces of sandboxed
  Copilot runs (it affects no grader: the `docs` case's `scan_repo.py` lists it as one extra configuration asset).
  Both are open questions to check on a real Copilot run.
- `git worktree add` inside the sandbox (`.git/worktrees` was read-only in `archive/2026-11-20T03-13-47`, Claude
  Code 2.1.329). Not changed blind; see Open questions.
- Network access, auto-installing packages, and the `anthropic-skills:workflow-slides-blocks` account skill
  (not in this repository).
- Running any paid eval. The real-run checks below are for the user.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `tools/run_eval.py` `sandbox_problem`, `needs_bash`, `sandbox_mode` | Keep |
| `tools/run_eval.py` `user_site_packages`, `shared_read_denials` | Keep; Decision 1 adds a sibling that asks the PATH interpreter |
| `tools/run_eval.py` `claude_settings(workspace, plugin_copy, sandbox, temp)` | Change: `allowRead` (Decisions 1, 2), `additionalDirectories` (Decision 5) |
| `tools/run_eval.py` `main` refusal block (around line 1414) | Change: add the `requires` check after the sandbox check, before `check_links` |
| `tools/run_eval.py` `agent_temp`, `agent_env` | Keep |
| `tools/eval_schemas/cases.schema.json` `$defs.case` (`additionalProperties: false`) | Change: add optional `requires` |
| `tools/check_eval_definitions.py` `_check_numbers` and the case checks | Change: check `requires` values |
| `fixtures/15-shared-code-change/base/.github/skills/verify-shop/scripts/verify` `fingerprint()` (lines 53-63) | Change (Decision 6) |
| `shared/scripts/pptx/office/soffice.py` (`run_soffice`, `__main__`) | Keep; materialize one more copy |
| `doc/running-evals.md` lines 243-260, 280-281, 459 | Change |

## Tech stack and constraints

Default: standard library only in `tools/` and the fixture, Python 3.12+, `AGENTS.md` commit identity and
Conventional Commits, `tools/validate.py` and every `tests/test_*.py` pass. The interpreter query of Decision 1
is one `subprocess.run` with a timeout and no shell; a failure (no interpreter, timeout) leaves those entries
out and is not an error by itself.

## Acceptance criteria

- [ ] With a fake `python3` on `PATH` that reports a prefix and user site under a temp "home", `claude_settings`
      puts both in `allowRead`, plus a `PATH` folder under that home, and never the home itself — checked by
      `python3 -m unittest discover -s tests -p test_run_eval.py`
- [ ] Failure case: a case with `requires.python_modules: ["no_such_module_xyz"]` is refused before any call, the
      message names the case and the module, and no fake host is started — same command
- [ ] Failure case: a required command that resolves under a `denyRead` root and outside `allowRead` is refused
      as "outside what the sandbox can read" with the sandbox on, and accepted with `--no-sandbox` — same command
- [ ] Failure case: `--sandbox-read` with the home folder, a parent of it, or a missing folder is refused — same
      command
- [ ] The run's temp folder is in `permissions.additionalDirectories` on both arms and `denyWrite` still holds
      only the plugin copy — same command
- [ ] `requires` is accepted by the schema and wrong shapes (empty list item, bad module name, unknown sub-key)
      are reported — checked by `python3 -m unittest discover -s tests -p test_check_eval_definitions.py` and
      `python3 tools/check_eval_definitions.py`
- [ ] Fixture 15's `verify doctor` exits 0 with an unreadable untracked file — checked by
      `d=$(mktemp -d) && cp -r fixtures/15-shared-code-change/base/. "$d" && cd "$d" && git init -q && git add -A
      && git -c user.name=t -c user.email=t@t commit -qm base && ln -s /nonexistent .bash_profile &&
      python3 .github/skills/verify-shop/scripts/verify doctor` (on `main` today this exits 1 with
      `FileNotFoundError` in `fingerprint`, checked 2026-12-16)
- [ ] No `SKILL.md` in `plugins/presentation` calls `soffice` directly — checked by
      `grep -rn 'soffice --headless' plugins/presentation/skills/*/SKILL.md` printing nothing, and
      `python3 tools/materialize.py --check`
- [ ] The repository's required checks pass — checked by `python3 tools/validate.py` and
      `for t in tests/test_*.py; do python3 "$t" || break; done`
- [ ] **For the user (real runs, not possible in the planning container):** on Linux or WSL2 with `bwrap` and
      `socat`, `python3 tools/run_eval.py plugins/testing --host claude --case write-tests-reports-contract-bugs
      --max-cost-usd 2` either refuses with the missing-pytest message or runs pytest inside the sandbox; and
      `--case verify-change-proves-pre-existing-failure` shows whether `git worktree add` works in the sandbox

## Risks

| Risk | How it is handled |
| --- | --- |
| A `PATH` folder under home holds something sensitive and becomes readable | Only `PATH` folders (binaries) and the interpreter's own prefix are re-opened, never home itself or its parents; documented in `doc/running-evals.md` |
| The PATH interpreter differs from the one the agent's Bash finds (shell rc files change `PATH`) | The sandbox blocks `.bashrc` reads, so the agent's `PATH` is the runner's; `--sandbox-read` covers the rest |
| `sandbox.filesystem.allowRead` does not re-open a path inside `~/` on some Claude Code version | The `requires` check refuses before spending; the user's real run (last criterion) confirms |
| New `requires` entries make a case unrunnable on a machine that ran it before | The refusal names the install command; the board shows the case as not run, not failed |
| `presentation` version bump conflicts with another open branch | Rebase on the newest `main` before the pull request |

## Open questions

1. **Copilot reads:** does a sandboxed Copilot shell on Windows read the user site-packages (`python -c "import
   pptx"`)? If not, which setting or flag re-opens it? The user checks on a real Copilot run.
2. **Copilot settings file:** is there a way to give Copilot the no-network policy without writing
   `.github/copilot/settings.json` into the workspace (a user-level config folder)? Unverified; not changed here.
3. **`git worktree add` in the Claude sandbox:** if the user's real run shows `.git/worktrees` is still read-only,
   should the runner add `<workspace>/.git/worktrees` to `allowWrite`, or should the case accept a verdict without
   a worktree? A follow-up decision, after the run.
