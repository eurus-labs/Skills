# Plan 28 — VS Code extension: no eval outlives the extension, and each run keeps its own plugin, host and checkout

Status: implemented
Date: 2026-12-03
Branch: `fix/vscode-eval-run-safety`
Baseline: `origin/main` at `1e6dd9b47283f43a114da4c7c5956cbe0fb2725a` (plan 27 and #103 merged)
Target: `extensions/vscode/src/engine.js`, `extension.js`, `evalview.js`, `catalog.js`; `tools/skill_manager.py`
`main()`; their tests; `extensions/vscode/README.md`; `CHANGELOG.md`

## Goal

Five review findings on the plan 27 pull request were confirmed in the code and left open at merge. The worst one
costs money: closing VS Code, or reloading the window, kills only the Python eval engine, and the paid eval it
started keeps running with nothing left to stop it. The other four make a run read or retry the wrong thing.
They are the wrong checkout after a workspace folder change, the wrong plugin or host for "Run the rest", the
wrong plugin's score for a case name two plugins share, and a broken run counted as passed. When this plan is
done, no eval process survives the extension. Every run, retry, score and transcript stays tied to the plugin,
host and checkout the person confirmed. Only a trusted result counts as passed.

## Decisions

1. **Stopping the engine is a graceful stop, then a process-tree kill.** `startEngine`'s handle gets
   `shutdown(graceMs)`, which returns a promise. It replaces the bare `child.kill()`.
   - If a job is running, it first POSTs `/api/stop`. Then it polls `/api/job` every 200 ms until the status is
     no longer `running`, or until `graceMs` (default 2000 ms) has passed. This lets the engine record the run as
     stopped.
   - Then it kills the whole process tree. On POSIX the engine is spawned with `detached: true`, so it leads its
     own process group, and shutdown sends `process.kill(-pid, 'SIGTERM')`. If any member of the group is still
     alive after 1 s, it sends `SIGKILL`. `ESRCH` means the group is already gone. On Windows, shutdown runs
     `taskkill /PID <pid> /T /F`, without a shell.
   - It resolves when the engine has exited, or after the kill steps have finished, so it cannot hang.
   - `kill`, `platform` and `spawn` are injectable, so tests use fakes.
   - Rejected: killing only the direct child, as today. That leaves the eval subprocess running.
   - Rejected: relying on Python alone to stop its children. A Copilot case runs `copilot_eval.main` in-process,
     and its `subprocess.run` cannot be stopped by `Job.stop`, so only killing the group reaches it.
2. **`skill_manager.py` treats SIGTERM like Ctrl+C.** `main()` installs a SIGTERM handler, where the platform
   has one, that raises `KeyboardInterrupt` in the main thread. The existing `except KeyboardInterrupt` path then
   stops a running job (`Job.stop()` terminates the `claude plugin eval` child) and prints `stopped`. This
   covers a `kill <pid>` from outside the extension too. Rejected: a new shutdown path beside the Ctrl+C one,
   because two ways to stop would drift apart.
3. **`deactivate()` returns the shutdown promise.** VS Code then waits for it, within its own deactivate time
   limit, instead of dropping the engine mid-stop. `stopEngine()` becomes `shutdown()` and clears
   `engineHandle` at once, so nothing new reaches the engine being stopped.
4. **The engine is bound to the checkout it started in.** The handle records `repo` (its `cwd`).
   - When `loadCatalog()` finds that `detectRepo()` no longer equals `engineHandle.repo`, it shuts the engine
     down (Decision 1). If a run was open, it clears the tray and shows the warning "Eurus Skills: the eval run
     stopped because the Skills checkout changed."
   - A start that is still in progress for the old checkout (`starting`) is shut down when it resolves, not
     adopted.
   - `loadFromCheckout()`, catalog polling and `openTranscript` use the engine only when
     `engineHandle.repo === S.repo`.
   - Rejected: keeping the old engine running until the run ends. Its transcripts and catalog would be read
     against the new root, which is the reported bug.
5. **"Run the rest" uses the plan of the run it belongs to.** `askRun` takes an optional
   `{plugin, host, hostLabel}`. The `run-rest` handler passes `S.job.plan.plugin`, `S.job.plan.host` and
   `S.job.plan.hostLabel`, and the plugin's case list and kinds come from that plugin. `askRun` keeps using
   `S.ui.selected` and `S.ui.evalHost` only when no plan is passed, which is the normal Run button. Rejected:
   reselecting the old plugin and host in the UI before retrying, because it moves the person's view without
   asking.
6. **Fresh scores are read from the run's plugin only.** `freshScores(before, after, plugin, host, cases)`
   looks cases up in `catalog.plugins` entry `plugin` and nowhere else. A plugin missing from either catalog
   gives no score. `rebuildJobView` passes `S.job.plan.plugin`. Rejected: making case names unique across
   plugins. `none-implement-feature` is a legitimate name in both `testing` and `verification`.
7. **Only a trusted fresh result can pass.** `freshScores` returns `{score, trusted}` per case. It includes a
   fresh result whose score is `null`, and `trusted` is `latest.trusted === true`.
   - In `jobView`, a finished case is `passed` only when it is trusted and `score >= PASS_FROM`.
   - A fresh untrusted result is `failed`, with the state text `partial`, or `error` when its score is `null`.
     It stays in `remaining`, so "Run the rest" retries it.
   - Each item gains `trusted`. The case row in `catalog.js` shows a fresh percentage only for a trusted item;
     otherwise it uses the existing `partial`/`error` wording.
   - Rejected: dropping untrusted results from the tray. The person would not see that the run broke.
8. **Out of scope, recorded: the Stop button during a Copilot case.** It still takes effect only at the next
   question or the next case, because `copilot_eval.run_copilot` uses `subprocess.run`. Closing VS Code is now
   safe because of Decision 1. Making Stop immediate needs `copilot_eval.py` to keep a killable handle; that is
   a separate plan.
9. **No version bump.** The extension (0.1.0) and the marketplace are unreleased since 0.7.0. One line under
   `[Unreleased]` → `Fixed` in `CHANGELOG.md` describes the user-visible fixes. Released sections are not
   touched.

## Scope

In:

- `extensions/vscode/src/engine.js`: `detached` spawn on POSIX; `shutdown(graceMs)` with the graceful stop and
  the tree kill; the handle records `repo`; `kill`, `platform` and `spawn` are injectable.
- `extensions/vscode/src/extension.js`: `stopEngine` calls `shutdown`; `deactivate` returns the promise; the
  checkout rebind in `loadCatalog` and `ensureEngine`; the repo guard in `loadFromCheckout`, polling and
  `openTranscript`; `askRun` and `run-rest` take the plan; `rebuildJobView` passes the plugin.
- `extensions/vscode/src/evalview.js`: `freshScores` gets the plugin argument and returns `{score, trusted}`;
  `jobView` applies the trust rule and keeps untrusted cases in `remaining`.
- `extensions/vscode/src/catalog.js`: the fresh-score row requires `item.trusted`.
- `tools/skill_manager.py` `main()`: the SIGTERM handler.
- Tests: `extensions/vscode/test/engine.test.js`, `evalview.test.js`, `extension.test.js`, `catalog.test.js`,
  and `tools/test_skill_manager.py`.
- `extensions/vscode/README.md`: in the eval section, one sentence saying that closing VS Code stops a running
  eval. `CHANGELOG.md`: one `Fixed` line.

Out:

- `tools/copilot_eval.py`, and an immediate Stop during a Copilot case (Decision 8).
- The engine's HTTP API, the catalog schema, `tools/build_catalog.py` and `catalog.json`.
- Webview HTML, CSS and themes, apart from the `partial`/`error` state text, which already exists.
- Plan 29, the public web page.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `extensions/vscode/src/engine.js` `startEngine` | Change. It spawns without `detached`; `stop` is `child.kill()`, which reaches only Python. |
| `tools/skill_manager.py` `main()` | Change. It catches only `KeyboardInterrupt`; SIGTERM kills Python and orphans `job.proc`. |
| `tools/skill_manager.py` `Job.stop()` and `stream()` | Keep. Stop terminates the direct child; reused by Decision 2. |
| `extensions/vscode/src/extension.js` `ensureEngine`, `stopEngine`, `deactivate`, `loadFromCheckout` | Change. There is no repo on the handle, and deactivate does not wait. |
| `extensions/vscode/src/extension.js` `askRun`, `run-rest` (line 536) | Change. The retry reads `S.ui.selected` and `S.ui.evalHost`. |
| `extensions/vscode/src/evalview.js` `freshScores`, `jobView` | Change. The lookup spans all plugins; an untrusted score of 0.6 or more passes. |
| `extensions/vscode/src/catalog.js` case-row state (around line 380) | Change. It shows a fresh percentage for any scored item. |
| `extensions/vscode/test/extension.test.js` | Keep its fake `claude` on PATH and the real engine; extend it for Decisions 1, 3, 4 and 5. |
| `catalog.json` | Keep. `none-implement-feature` in both `testing` and `verification` is the real duplicate the tests use. |

## Tech stack and constraints

Default. The extension stays plain CommonJS with no dependencies and no build step, and only `extension.js`
imports `vscode`. `skill_manager.py` stays stdlib-only and runs on Python 3.9. `signal.SIGTERM` exists on
Windows, but a handler there is never called for `taskkill`, so Decision 1's Windows path does not depend on it.

## Acceptance criteria

- [ ] On POSIX, the engine is spawned with `detached: true`. `shutdown()` POSTs `/api/stop` when a job is
  running, waits until it is no longer running, and then signals the process group (`-pid`), escalating to
  `SIGKILL`. `ESRCH` is not an error. On Windows it runs `taskkill /PID <pid> /T /F` with no shell. Checked by
  new cases in `node --test extensions/vscode/test/engine.test.js` with fake `spawn`, `kill` and `platform`.
- [ ] Failure case: when `/api/stop` fails or the job never leaves `running`, `shutdown()` still kills the tree
  after `graceMs` and resolves. Checked by the same file, with a fake API that rejects and one that never
  stops.
- [ ] End to end, with the fake `claude` that sleeps and writes its pid: a run is started, `deactivate()` is
  awaited, and within 5 s neither the engine pid nor the fake `claude` pid is alive. Checked by a new case in
  `node --test extensions/vscode/test/extension.test.js` (POSIX only, skipped without Python, like its
  neighbours).
- [ ] `skill_manager.py --no-open`, sent SIGTERM, prints `stopped` and exits with 0 within 5 s. With a job
  running, `Job.stop()` is called. Checked by a new test in `python3 tools/test_skill_manager.py`, skipped on
  Windows.
- [ ] After the workspace folder of the checkout is removed while an engine is up, the old engine is shut down,
  any open tray is cleared with the stated warning, and the next run starts an engine whose `cwd` is the new
  checkout. Checked by a new case in `extension.test.js` that changes the fake `workspaceFolders` and fires
  the change event.
- [ ] "Run the rest" after switching the selected plugin and eval host opens a dialog for the original plugin
  and host, with the remaining cases of that plugin. Checked by a new case in `extension.test.js`.
- [ ] `freshScores` with the plugin `verification` ignores a fresh `testing` result for `none-implement-feature`,
  and the reverse. Checked by a new case in `node --test extensions/vscode/test/evalview.test.js`.
- [ ] A fresh untrusted result with score 0.9 is `failed` with state `partial`, and one with score `null` is
  `failed` with state `error`. Both are in `remaining`. A trusted 0.6 is `passed` and not in `remaining`.
  Checked by `evalview.test.js`. The case row shows `partial`, not `90%`, checked by `catalog.test.js`.
- [ ] The repository's required checks pass:
  - `python3 tools/validate.py`
  - `python3 tools/materialize.py --check`
  - `python3 tools/build_catalog.py --check`
  - `python3 tools/archive_eval_results.py --check`
  - `python3 tools/build_eval_scaffolds.py --check`
  - `for t in tools/test_*.py; do python3 "$t" || break; done`
  - `node --test extensions/vscode/test/` on Node 22, and on Node 18 through `npx --yes node@18 --test extensions/vscode/test/`
  - `npx --yes @vscode/vsce@4.1.1 package --skip-license`, run in `extensions/vscode`; delete the `.vsix` afterwards.

## Risks

| Risk | How it is handled |
| --- | --- |
| `detached: true` means a hard crash of the extension host no longer takes the engine's process group with it | Before this plan nothing killed it on a crash either, since stdin is `ignore` and there was no tree kill. The normal paths (deactivate, reload, folder change) now kill the tree. Record a crash-time watchdog as a follow-up in the PR, not in this plan. |
| `claude plugin eval` starts its own process group, which the group kill does not reach | Decision 2's SIGTERM path terminates `job.proc` first, and `claude` handles SIGTERM itself. The end-to-end test checks that the fake `claude` is gone. Note in the PR that a real `claude` was not tested. |
| VS Code's deactivate time limit (about 5 s) cuts the shutdown short | The grace period (2 s), the escalation (1 s) and the polling stay under it. The tree kill is sent before the limit even when the graceful stop hangs. |
| Clearing the tray on a checkout change hides finished results | Finished results are already written under that checkout's `evals/results/` and show in its catalog. The warning says why the tray closed. |
| The new `extension.test.js` cases leave stray processes on a failing run | Each test kills the recorded pids in a `finally` block. |
| A changed `freshScores` signature breaks a caller | It has one caller, `rebuildJobView`; the tests cover it. |

## Open questions

None.
