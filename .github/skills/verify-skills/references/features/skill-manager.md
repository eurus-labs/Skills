# Skill Manager

`tools/skill_manager.py`, the local web app that lists plugins and their eval state, installs and removes plugins on Copilot CLI and Claude Code, runs evals, and takes a person's verdict on reviews. Driven here read-only.

## Sub-features
- page: `GET /` serves the board page, which needs the token in its URL.
- read-api: `GET /api/state`, `/api/catalog`, `/api/results`, `/api/reviews`, `/api/installed` and `/api/job` return JSON and need the `X-Board-Token` header.
- install: `POST /api/install` runs host commands that change plugin installation. Never driven here.
- run: `POST /api/run` starts `tools/run_eval.py`, which spends money. Never driven here.
- review: `POST /api/review` and `POST /api/answer` save a person's verdict and answers. Never driven here.
- stop: `POST /api/stop` stops the running job. Never driven here.
- transcripts: `GET /transcript?file=...` serves a transcript under `plugins/*/evals/results/`.
- shutdown: SIGTERM stops the engine as Ctrl+C does.

## How to get to it (user POV)
- A contributor runs `python3 tools/skill_manager.py` from the repository root, then opens the URL it prints (`Skill manager: http://127.0.0.1:<port>/?token=...`). Only this machine can reach it.

## Driving it
- `$V start manager` runs the server with `--port 0 --no-open` and `HOME` plus the XDG folders under `.verify/<run-id>/home`, so the listing of installed plugins reads an empty configuration. The URL and token stay in the run folder.
- Page: `$V capture page -- sh -c "curl -s '{url:manager}/{query:manager}' | grep -o '<title>[^<]*</title>'"` → expect one `<title>` line. Do not save the whole page: it contains the text `token=`.
- Read API: `$V capture state -- curl -s -H 'X-Board-Token: {token:manager}' '{url:manager}/api/state'` → expect JSON with `plugins`, `results` and `hosts`. The same for `/api/catalog`, `/api/results` (`{"signature", "count"}`), `/api/reviews` (`{"reviews": []}` on a fresh run), `/api/installed`.
- Failure path: `$V capture notoken -- curl -s -o /dev/null -w '%{http_code}' '{url:manager}/api/state'` → expect `403`. A wrong token also gives 403.
- `$V stop` sends SIGTERM and prints `stopped: manager`.
- Never `POST`.

## Expected behavior
- A request to `/api/state` without the token header, or with a wrong one, is refused with 403 and `forbidden: open the URL printed by the server`. [confirmed: test tests/test_skill_manager.py::Access.test_the_api_needs_the_token_header]
- The page needs the token in its query. [confirmed: test tests/test_skill_manager.py::Access.test_the_page_needs_the_token_in_its_url]
- A request carrying another host name is refused. [confirmed: test tests/test_skill_manager.py::Access.test_another_host_name_is_refused]
- With the token, `/api/state` answers 200 with the plugin list of the checkout the server file belongs to; here 9 plugins. [observed]
- `/api/catalog` answers with the catalog schema (`schemaVersion`, `marketplace`, `plugins`, `hosts`, `featured`). [observed]
- `/api/installed` answers for both hosts. With `HOME` pointing at an empty folder it reports no marketplace and no plugins, and `available` is true only for a host whose command is on `PATH`. [observed]
- `/api/results` returns a signature and a count that change when a result file appears. [confirmed: test tests/test_skill_manager.py::LiveResults.test_the_signature_follows_the_result_files]
- SIGTERM prints `stopped` and exits 0, and stops a running job's child first. [confirmed: test tests/test_skill_manager.py::Sigterm.test_sigterm_prints_stopped_and_exits_zero]
- Only result transcripts are served: a `.md` or `.jsonl` under `plugins/*/evals/results/`. [confirmed: test tests/test_skill_manager.py::Transcripts.test_only_result_transcripts_are_served]
- Every API request needs this server's token and host, including the review endpoints. [confirmed: test tests/test_skill_manager.py::ReviewApi.test_both_endpoints_need_the_token_and_this_servers_host]

## Suspected bugs
- None found.

## Open questions
- `GET /` embeds the token in the page it returns and in the page's script (`token=${encodeURIComponent(SERVER.token)}` in the transcript links). The server is bound to 127.0.0.1 and checks the host, so only this machine sees it, but a saved page carries a working token for as long as the server runs. Is that accepted?
- `/api/installed` runs the host commands `claude plugin list --json` and `copilot plugin list --json` when they are on `PATH`. Under the empty `HOME` of a verify run this was read-only here, but whether either command may refresh a marketplace over the network on another machine is not written down.

## Gotchas
- The server's repository is the checkout its script file lives in, not the current directory. `$V start manager` runs `tools/skill_manager.py` of the checkout the CLI is run in.
- Run results and runs start in `plugins/<plugin>/evals/results/` of that checkout; the tests use a temporary checkout (`tests/results_guard.py`) so a test run never writes there.
- The token is printed once on startup. `$V start` keeps it in `manager.token` in the run folder (mode 0600), removes it from the log, and `capture` fills `{token:manager}` at the moment of the call and replaces any occurrence in saved output.
- `$V url manager --with-token` prints the full URL for a person's browser; never pass it to `capture`.
