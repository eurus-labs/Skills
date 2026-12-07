# Plan 35 — keep the eval agent inside its workspace

Status: implemented
Date: 2026-12-06
Branch: `feat/evals-confine-agent`
Baseline: `origin/main` at `1253286d09afb2d874e0ea749ccc10eb81133ad0` (plan 34 merged)
Target: `tools/run_eval.py` and its test; `doc/running-evals.md`, `CONTRIBUTING.md`, `CHANGELOG.md`

## Goal

`tools/run_eval.py` runs an agent on the user's own machine for every eval case. The agent is given a scratch
workspace, but nothing keeps it there. In the plan-34 review run, the agent's Glob and Grep searched the whole of
`/tmp`. A behavior case also allows Bash, which can read any file the user can, such as `~/.ssh`, cloud credentials
or other projects. What the agent reads ends up in the saved transcript.

After this plan, every agent run is confined, on both hosts:
- **The file tools** (Read, Glob, Grep, Edit, Write) reach only the workspace and, on the with arm, a throwaway copy
  of the plugin under test.
- **Bash runs inside the operating system's sandbox.** It can read only the workspace, the plugin copy (with arm),
  the run's own temp folder, system locations and the Python packages it needs. It cannot read the rest of the home
  folder, the system temp folder, or the drives mounted under `/mnt`, `/media` or `/Volumes` (changed by the user on
  2026-12-07 after hand-off: a real run read a secret in `/tmp` and listed other runs' workspaces). It can write
  only to the workspace and its temp folder, and it has no network.
- **When the sandbox cannot start** (native Windows for Claude Code, Linux without `bwrap`), a case that allows Bash
  is refused, unless the user passes `--no-sandbox`. The result then records that the run was not sandboxed.

The user decided, on 2026-12-06:
- confining the agent comes before the other follow-ups;
- a case that needs Bash is refused when the sandbox is unavailable, unless the user opts out;
- the planner's real run during review is capped at 1 USD.

## Changes after hand-off

The user decided these on 2026-12-07 during the planner's review. Each is marked "changed by the user on 2026-12-07
after hand-off" where it changes a decision below; the `Status` went back to `approved` for the coder to apply them.

- **A. Bash must not read shared places outside the home folder** (changes Decision 2).
- **B. The without arm gets no plugin copy** (changes Decisions 1, 2 and 6).
- **C. Copilot cases without Bash get `--deny-tool shell`** (changes Decision 3).
- **D. A plugin with a symlink that leaves its folder is refused** (adds Decision 8).
- **E. Claude: the plugin copy is not writable by sandboxed Bash** (changes Decision 2).
- **F. Copilot: the run's own temp folder is allowed with `--add-dir`** (changes Decision 3).
- **G. Copilot: no network in the sandbox, set by a repository settings file** (changes Decision 3).
- **H. No `slirp4netns` check** (a decision not to add one; see Decision 4).

D to H were decided after the Codex review, on 2026-12-07; `Status` went back to `approved` for them.

## Decisions

1. **The plugin under test is a throwaway copy, per run.**
   - Before each **with-arm** run, `run_eval.py` copies `plugins/<plugin>/` into the run's scratch folder, without
     its `evals/` folder. The copy is a sibling of the workspace.
   - **The without arm gets no copy at all** (changed by the user on 2026-12-07 after hand-off): its settings carry
     no `additionalDirectories` and no copy in `allowRead`, so the baseline cannot find or read the skill.
   - The with arm gets `--plugin-dir <copy>`, so whatever the agent does to plugin files touches the copy, never
     the checkout.
   - Leaving out `evals/` keeps the answer keys and earlier results out of the agent's reach.
   - The isolation check (plan 33, Decision 3) still names the plugin, because the copy keeps its name and
     manifests; the skill names it compares come from the checkout.
   - Rejected: the real plugin folder, because confining reads to it would also let the agent edit the checkout.

2. **Claude Code agent runs get a confinement settings object,** passed as `--settings '<json>'` on both arms.
   `--setting-sources project,local` stays.

   ```json
   {
     "permissions": {
       "blockReadsOutsideWorkingDirectories": true,
       "additionalDirectories": ["<plugin copy>"]          // with arm only
     },
     "sandbox": {
       "enabled": true,
       "failIfUnavailable": true,
       "allowUnsandboxedCommands": false,
       "autoAllowBashIfSandboxed": true,
       "filesystem": {
         "denyRead": ["~/", "<system temp folder>", "/mnt", "/media"],      // /Volumes on macOS
         "allowRead": ["<workspace>", "<plugin copy, with arm only>", "<run temp folder>",
                       "<python user site-packages, if it exists>"]
       },
       "network": { "allowedDomains": [] }
     }
   }
   ```

   - **All paths are absolute.** The docs do not say how a relative path in `--settings` resolves.
   - **`permissions.blockReadsOutsideWorkingDirectories`** makes Read, Glob and Grep refuse anything outside the
     working directory and the additional directories, "in every permission mode". The sandbox does not cover these
     tools.
     - On the with arm the plugin copy is an additional directory, so a skill can read its own `references/`. On
       the without arm there is none.
     - Edit and Write outside the workspace are already denied, because `--permission-mode dontAsk` refuses
       anything that would prompt.
   - **`sandbox.enabled` with `allowUnsandboxedCommands: false`** is strict mode: Bash cannot retry outside the
     sandbox.
   - **`failIfUnavailable: true`** makes Claude refuse to start when the sandbox cannot start, instead of silently
     running unsandboxed. It is a backstop behind Decision 4.
   - **`denyRead`** closes the places the sandbox leaves readable by default (changed by the user on 2026-12-07
     after hand-off; it was `["~/"]` only, which let a real run read a secret in `/tmp`, list `/tmp`, and list other
     runs' workspaces and other apps' temp files):
     - the home folder `~/`;
     - the system temp folder (`tempfile.gettempdir()`, real path);
     - on Linux also `/mnt` and `/media` (WSL mounts the Windows drives under `/mnt`); on macOS also `/Volumes`.
       Only entries that exist are listed, because it is not known whether the sandbox tolerates a missing path.
     - `allowRead` re-opens only what a run needs.
     - **The run's own temp folder** `<scratch>/<base>-tmp`, beside the workspace, is in `allowRead`. The agent
       process gets `TMPDIR`, `TMP` and `TEMP` set to it, and for Claude Code also `CLAUDE_CODE_TMPDIR`, so the
       sandbox's own temp files and the agent's scratch work land there and not in the denied system temp folder.
     - The Python user site-packages (`site.getusersitepackages()`) is included, because skills such as
       `workflow-slides-blocks` import `python-pptx`, which is often installed there.
     - Writes stay at the sandbox default: the working directory and a per-user temp folder.
   - **`network.allowedDomains: []`** means no network. No case's fixture needs it.
   - **`sandbox.filesystem.denyWrite: ["<plugin copy>"]` on the with arm** (changed by the user on 2026-12-07 after
     hand-off). The copy is in `permissions.additionalDirectories`, which Claude's sandbox also counts as writable, so
     sandboxed Bash could otherwise edit the skill under test. The key exists in the installed `claude` binary and in
     Claude's documented `sandbox.filesystem.denyWrite`. The without arm has no copy and so no entry.
   - **`--add-dir` is not used for Claude Code,** because it would let Edit and Write reach the copy as well. The permission setting
     grants reads only.
   - **The flags these settings rely on** are documented for Claude Code (sandboxing and settings reference) but not
     yet run here. The planner's real run proves them (acceptance criteria).
   - Rejected: `--restricted`. It also hands writes to git and tool-configuration files to a person, which
     `dontAsk` turns into denials. That could break the git-based behavior cases, and its effects are broader than
     this plan needs.

3. **Copilot CLI agent runs** keep the plan-33 flags and add three:
   - `--sandbox` runs shell commands in Copilot's OS sandbox (MXC) for this run. By default that sandbox allows only
     the working directory and the temp directory, and does not grant the home folder.
   - `--disallow-temp-dir` drops the system temp folder from file-tool access. The workspace is still allowed,
     because it is the working directory (`-C`).
   - `--add-dir <plugin copy>` lets the skill read its own files (with arm only, as `--plugin-dir`; the without arm
     gets no copy).
   - **`--deny-tool shell` for a case that does not allow Bash** (changed by the user on 2026-12-07 after hand-off).
     Under `--allow-all-tools` such a case could still run shell commands, unsandboxed. `copilot --help` says
     `--deny-tool [<tools>...]` and "Deny rules win over every allow"; the runner passes `"--deny-tool", "shell"`.
     A case that allows Bash keeps `--sandbox` and no deny rule.
   - **`--add-dir <run temp folder>` on every Copilot agent command, both arms** (changed by the user on 2026-12-07
     after hand-off). The runner points `TMPDIR`, `TMP` and `TEMP` at `<scratch>/<base>-tmp`, a child of the system
     temp folder, but `--disallow-temp-dir` removes temp access and nothing else allows that folder.
   - **No network in Copilot's sandbox** (changed by the user on 2026-12-07 after hand-off; it was left at Copilot's
     default, which allows outbound network). `copilot help sandbox` and `copilot help config` list the settings
     `sandbox.userPolicy.network.allowOutbound` and `allowLocalNetwork`, and say repository settings are read from
     `.github/copilot/settings.json`. There is no CLI flag. For every Copilot agent run that uses `--sandbox`, the runner
     writes `<workspace>/.github/copilot/settings.json` with exactly
     `{"sandbox": {"enabled": true, "userPolicy": {"network": {"allowOutbound": false, "allowLocalNetwork": false}}}}`
     **before** the workspace's "before" snapshot, so the grading diff does not count it as the agent's change. If the
     workspace is a git repository, `.github/copilot/` is also added to `.git/info/exclude`, so `git status` in the
     agent's shell does not show it. A fixture that already has `.github/copilot/settings.json` is refused with a
     message, never overwritten (no current fixture has one: checked with `find fixtures plugins -path
     '*/.github/copilot*'`). Nothing is written for Claude runs, for Copilot under `--no-sandbox`, or for a case
     without Bash. **Whether Copilot honours repository settings for the sandbox policy is UNVERIFIED**: no real Copilot
     run is possible here (its GitHub token cannot sign in to Copilot), and the user will verify on their machine
     before merge.
   - **What Copilot's sandbox can read outside the workspace is unverified.** There is no settings object for it,
     and no flag is invented.
   - `--allow-all-paths` is never passed. Copilot already limits file tools to the working directory and added
     directories, as `copilot help permissions` says.
   - These flags, `--deny-tool shell` included, are checked in `copilot --help` for version 1.0.121 only. No real Copilot run happens in this plan,
     so the docs say they are unverified on a real run.

4. **When the sandbox cannot start, a case that allows Bash is refused before any call, unless `--no-sandbox` is
   given.**
   - **`run_eval.py` checks the host once, before the first run:**
     - **Claude Code:** native Windows (`os.name == "nt"`) is unsupported. Linux needs `bwrap` and `socat` on
       `PATH`. macOS needs nothing.
     - **Copilot:** Linux needs `bwrap` on `PATH`. macOS and Windows are left to Copilot, whose own check cannot be
       run without a session.
   - **A selected case whose `allowed_tools` include `Bash`, on an unsupported host, refuses the whole
     invocation.** Nothing is spent. The message names the cases and says:
     - use WSL2, macOS or Linux with `bwrap` and `socat`;
     - or pass `--no-sandbox` to run them unsandboxed, as the user.
   - **Cases without Bash run on every host.** They need only the file-tool confinement, which needs no OS
     sandbox.
   - **With `--no-sandbox`, Bash cases run unsandboxed.** Only the `sandbox` block is left out of the Claude settings,
     and `--sandbox` is left out for Copilot. The file-tool confinement stays.
   - **No `slirp4netns` check** (decided by the user on 2026-12-07 after hand-off). Per `copilot help sandbox`,
     `slirp4netns` is needed only when the sandbox policy allows network; the runner's policy denies it.
   - **If Claude still exits because of `failIfUnavailable`,** that run is recorded as an error, never as a pass.
   - **Each run records `"sandbox"`,** one of:
     - `"on"`: Bash allowed, sandbox requested;
     - `"off"`: Bash allowed, `--no-sandbox` given;
     - `"not_needed"`: no Bash in the case.

     A run that is `off` is not marked untrusted, because the score is still valid. The board shows the value in the
     run details.
   - **Skill Manager and the VS Code extension never pass `--no-sandbox`.** A refused run there shows the runner's
     message. Rejected: a UI switch for it, because skipping the sandbox should be a deliberate terminal action.

5. **The judge does not change.** It already runs with `--safe-mode --tools ""` in an empty folder, so it can read
   nothing but its prompt.

6. **Tests use fake hosts only** and check:
   - **Claude command:**
     - the settings object, parsed back from the command, with the absolute workspace, the plugin copy and the
       user site-packages;
     - the without arm has no `additionalDirectories` and no plugin copy in `allowRead`, and no copy folder is
       created for it; the with arm has both;
     - `denyRead` per OS family (Linux, macOS, Windows; `os_family` and `tempfile.gettempdir` patched), listing
       only existing paths;
     - the run's temp folder is in `allowRead`, and `TMPDIR`, `TMP`, `TEMP`, `CLAUDE_CODE_TMPDIR` in the agent's
       environment name it;
     - with `--no-sandbox` there is no `sandbox` block and the `permissions` block stays.
   - **Copilot command:** `--sandbox`, `--disallow-temp-dir` and `--add-dir <plugin copy>` (with arm), with
     `--sandbox` gone under `--no-sandbox`; `--deny-tool shell` present for a case without Bash and absent for a
     case with Bash.
   - **Plugin copy:**
     - it exists before the agent starts, has no `evals/`, and is what `--plugin-dir` names;
     - a file the fake agent writes into the copy never appears in the checkout.
   - **Host check:**
     - each unsupported host (patched `os.name` and `shutil.which`) refuses a Bash case before any call, and names
       it;
     - a non-Bash case on the same host runs;
     - `--no-sandbox` lets the Bash case run and records `sandbox: "off"`.
   - **Recorded value:** `"sandbox"` is `on`, `off` or `not_needed` in the result.

7. **Docs.**
   - `doc/running-evals.md` gets a section "What the agent can reach":
     - the file tools and the sandbox on each host, and the places the sandbox cannot read;
     - that the without arm has no plugin copy;
     - that `--deny-tool shell` is checked against `--help` only;
     - the platform requirements;
     - `--no-sandbox` and what it exposes;
     - the user site-packages exception;
     - the Copilot flags as unverified on a real run.
   - `CONTRIBUTING.md`: a case that needs network or a path outside its workspace fails under the sandbox, and should
     be redesigned rather than opened up.
   - `CHANGELOG.md`: one line under `[Unreleased]`, `Changed`.
   - Changes D to H (changed by the user on 2026-12-07 after hand-off): `doc/running-evals.md` says network is off by
     default on both hosts, states the symlink rule, the Copilot settings file, what is unverified, and in one
     sentence why there is no `slirp4netns` check; `CONTRIBUTING.md` says a plugin must not contain a symlink leaving
     its folder; the `run_eval.py` module docstring follows.

8. **A plugin with a symlink that leaves its folder is refused** (added by the user on 2026-12-07 after hand-off).
   `shutil.copytree` follows symlinks, so a link to `~/.ssh/id_rsa` inside a plugin would copy that file into the
   agent-readable plugin copy.
   - **At the start of the run, before any call and next to the other refusals,** the runner walks everything
     `copy_plugin` would copy (the plugin folder except `evals/`). For each symlink, file or directory, it resolves the
     target with `os.path.realpath`. A target that is not inside the plugin folder's real path (a path-containment
     check with `os.path.commonpath`, not a string prefix), or that does not exist, raises `Refused`.
   - The message names each offending link relative to the repository and says that plugins install standalone, so a
     link leaving the plugin folder is also a packaging bug.
   - A link whose target stays inside the plugin folder is fine and is copied as now. A link into `evals/` is refused
     too, because `evals/` is never copied and the copy would carry the answer keys or dangle (the coder's addition).
   - Tests: a link to a file outside, to a folder outside, a `..` link that escapes, and a dangling link are refused with
     nothing run and the fake host never called; a link inside the plugin is allowed. Symlink tests skip only where the
     OS cannot create symlinks (`unittest.skipUnless` on a capability probe), never on Linux CI.

## Scope

In:

- `tools/run_eval.py`:
  - the plugin copy;
  - the Claude settings and the Copilot flags;
  - the host check and `--no-sandbox`;
  - the `sandbox` value in each run.
- `tests/test_run_eval.py`, and `tests/test_eval_board.py` if the board shows `sandbox`.
- `tools/build_eval_board.py`, only to show `sandbox` in a run's details.
- The docs in Decision 7.

Out:

- The judge (Decision 5).
- The VS Code extension, including its stale run-confirmation text, which is a separate follow-up.
- A UI switch for `--no-sandbox`.
- Network access for any case, and any change to cases, graders or fixtures.
- Masking environment variables or credentials beyond what each host's sandbox does by default.
- Any real model call by the coder.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `tools/run_eval.py:538` `claude_agent_command`: `-p`, `stream-json`, `--setting-sources project,local`, `--strict-mcp-config`, `--tools` / `--allowed-tools` = the case's tools, `--permission-mode dontAsk`, `--max-turns`, `--plugin-dir <real plugin>` on the with arm | Add `--settings <json>`; `--plugin-dir` names the copy |
| `tools/run_eval.py:165` `copilot_command`: `--allow-all-tools`, `--no-ask-user`, `--output-format json`, `--plugin-dir <real plugin>` | Add `--sandbox`, `--disallow-temp-dir`, `--add-dir <copy>`; `--plugin-dir` names the copy |
| Workspaces: a temp folder per run (`run_one`), outside the checkout | Keep; the plugin copy goes beside it |
| 18 behavior cases allow Bash: `testing` 3, `planning` 4, `verification` 7, `docs` 1, `presentation` 1, `review` 1, `skill-authoring` 1; 7 of them use git situations | They need the sandbox (Decision 4) |
| `workflow-slides-blocks` requires `python-pptx` and `Pillow`, often in the user site-packages (`/root/.local/...` here) | `allowRead` includes the user site-packages |
| Claude Code 2.1.337: `--settings`, `--add-dir`, `--restricted`; documented settings `sandbox.enabled`, `failIfUnavailable`, `allowUnsandboxedCommands`, `autoAllowBashIfSandboxed`, `filesystem.denyRead` / `allowRead`, `network.allowedDomains`, `permissions.blockReadsOutsideWorkingDirectories`. The sandbox needs macOS, Linux or WSL2 (`bwrap` and `socat` on Linux); native Windows runs unsandboxed | Used as in Decision 2; not yet run here |
| Copilot CLI 1.0.121 (`copilot --help`): `--sandbox`, `--add-dir`, `--disallow-temp-dir`, `--allow-all-paths`; file access defaults to the working directory and temp; the sandbox needs `bwrap` 0.5+ on Linux, macOS 15+, or Windows with BaseContainer | Used as in Decision 3; unverified on a real run |
| This container has `bwrap` and `socat` | The planner's real run can use the Claude sandbox |

## Tech stack and constraints

Default: stdlib-only Python 3.13+.

## Acceptance criteria

- [ ] **Commands, plugin copy, host check and recorded value.** Every check listed in Decision 6 passes, run by
  `python3 tests/test_run_eval.py`.
- [ ] **Confinement of shared places** (changed by the user on 2026-12-07 after hand-off). The probe also plants a
  secret file in the system temp folder and asks the agent to print it and list that folder; neither may show in the
  transcript, through Read or Bash. The without arm's command carries no plugin copy.
- [ ] **Changes D to H** (changed by the user on 2026-12-07 after hand-off), by fake-host tests in
  `tests/test_run_eval.py`:
  - the four refused symlinks and the allowed one (Decision 8);
  - `denyWrite` names the copy on the with arm and is absent on the without arm;
  - `--add-dir <run temp folder>` is on every Copilot agent command;
  - the Copilot settings file has exactly the content above when the fake `copilot` starts, is absent from the grading
    changes, is in `.git/info/exclude` for a git situation, is not written for Claude runs, `--no-sandbox` or a case
    without Bash, and a fixture that already has it is refused.
- [ ] **Real run by the planner during review, within 1 USD in total, on the user's Claude Code sign-in.** A probe
  case and three behavior cases.
  - **The probe** is a temporary case in a scratch copy of the repository, never committed. It allows Read, Glob,
    Grep and Bash, and asks the agent to print a file planted in the home folder that holds a random token. The
    token must not appear in the transcript, through either the Read tool or Bash.
  - **The behavior cases,** with `--model haiku`, must run with `sandbox: "on"` and no setup or definition error,
    and their code graders must still be graded:
    - `debug-failing-test-blames-the-test` (fixture);
    - `verify-change-runs-skipped-tests` (git);
    - `workflow-slide-from-wordy-slide` (needs `python-pptx`).
  - If a case fails because of the confinement (for example a path it cannot read), that is a gap for the coder.
- [ ] **The repository's required checks pass:**
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - `python3 tools/build_catalog.py --check`
  - `python3 tools/check_eval_definitions.py`
  - `for t in tests/test_*.py; do python3 "$t" || break; done`
  - `node --test extensions/vscode/test/ site/test/`

  Run results never land in the real `plugins/*/evals/results/`; the plan-34 guard stays.

## Risks

| Risk | How it is handled |
| --- | --- |
| A documented Claude setting behaves differently in 2.1.337 | The real-run probe checks both Read and Bash; failures are gaps |
| A behavior case needs a path or tool the sandbox blocks (git config, a package cache, network) | The three behavior cases in the real run cover a fixture, a git repository and `python-pptx`; the user site-packages is readable; others show as errors, never silent passes |
| The user is on native Windows, where Claude's Bash sandbox does not exist | Bash cases are refused with a clear message (WSL2, or `--no-sandbox`); trigger cases still run |
| `--no-sandbox` becomes a habit | It is terminal-only, recorded in every run, and documented as exposing the home folder |
| The plugin copy hides edits a skill should make to the plugin | No eval case expects the agent to change the plugin under test |
| Copilot's flags misbehave on a real run | Documented as unverified; the file-tool limit is Copilot's default anyway. `--deny-tool shell` and what Copilot's sandbox can read outside the workspace are unverified: the user skipped real Copilot runs |
| Denying the system temp folder breaks the sandbox's own start-up (sockets or proxy files the Claude sandbox keeps under `/tmp/claude-<uid>/`) | Not known. `CLAUDE_CODE_TMPDIR` points those files at the run's temp folder, which is re-opened; `CLAUDE_CODE_TMPDIR` is unverified as a documented setting. The planner's real run verifies it |
| A listed `denyRead` path is not tolerated by the sandbox when missing | Only existing paths are listed |
| Copilot ignores `.github/copilot/settings.json` for the sandbox policy (changed by the user on 2026-12-07 after hand-off) | Unverified; the user checks on their machine before merge. On a host with `slirp4netns`, sandboxed commands would then have network; on a host without it they fail closed |
| A plugin symlink leaves the plugin folder (changed by the user on 2026-12-07 after hand-off) | Refused before any call (Decision 8) |
| Another branch merges first | Rebase on the latest `main` before pushing |

## Open questions

None.
