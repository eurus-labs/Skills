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
- `$V probe manager`, one command. It runs the server with `--port 0 --no-open` and `HOME` plus the XDG folders under `.verify/<run-id>/home`, so the listing of installed plugins reads an empty configuration; takes the address and token from the server's stdout pipe into memory; makes the GETs; saves them; and stops the server with SIGTERM. Expect exit 0 and one line per request.
- Saved captures: `manager-page` (`GET /`, with the token as the page's query), `manager-state` (JSON with `plugins`, `results` and `hosts`), `manager-catalog`, `manager-results` (`{"signature", "count"}`), `manager-reviews` (`{"reviews": []}` on a fresh run), `manager-installed`, `manager-job`, each status 200, and `manager-no-token` (`GET /api/state` with no token), status 403. Read them with `$V report` and `.verify/<run-id>/<label>.stdout`.
- The probe never writes the token: the bodies, the log (`manager.log`) and the output are redacted before they are written, and no file under the run folder holds the token.
- Never `POST`, and never start the manager by another route in a verification run.

## Expected behavior
- A request to `/api/state` without the token header, or with a wrong one, is refused with 403 and `forbidden: open the URL printed by the server`. [confirmed: test tests/test_skill_manager.py::Access.test_the_api_needs_the_token_header]
- The page needs the token in its query. [confirmed: test tests/test_skill_manager.py::Access.test_the_page_needs_the_token_in_its_url]
- A request carrying another host name is refused. [confirmed: test tests/test_skill_manager.py::Access.test_another_host_name_is_refused]
- With the token, `/api/state` answers 200 with the plugin list of the checkout the server file belongs to; here 9 plugins. [observed]
- After `probe manager`, no file under the run folder contains the token and nothing the probe printed does. [confirmed: test tests/test_verification_kit.py::ProbeTests.test_no_file_under_the_run_folder_and_nothing_printed_contains_the_token]
- The probe saves the status and body of each read-only GET and of the refused request. [confirmed: test tests/test_verification_kit.py::ProbeTests.test_it_saves_the_status_and_body_of_every_read_only_get_and_the_refusal]
- `/api/catalog` answers with the catalog schema (`schemaVersion`, `marketplace`, `plugins`, `hosts`, `featured`). [observed]
- `/api/installed` answers for both hosts. With `HOME` pointing at an empty folder it reports no marketplace and no plugins, and `available` is true only for a host whose command is on `PATH`. [observed]
- `/api/results` returns a signature and a count that change when a result file appears. [confirmed: test tests/test_skill_manager.py::LiveResults.test_the_signature_follows_the_result_files]
- SIGTERM prints `stopped` and exits 0, and stops a running job's child first. [confirmed: test tests/test_skill_manager.py::Sigterm.test_sigterm_prints_stopped_and_exits_zero]
- Only result transcripts are served: a `.md` or `.jsonl` under `plugins/*/evals/results/`. [confirmed: test tests/test_skill_manager.py::Transcripts.test_only_result_transcripts_are_served]
- Every API request needs this server's token and host, including the review endpoints. [confirmed: test tests/test_skill_manager.py::ReviewApi.test_both_endpoints_need_the_token_and_this_servers_host]

## Suspected bugs
- None found.

## Open questions
- `GET /` embeds the token in the page it returns and in the page's script (`token=${encodeURIComponent(SERVER.token)}` in the transcript links). The server is bound to 127.0.0.1 and checks the host, so only this machine sees it, but a saved page carries a working token for as long as the server runs. Is that accepted? (The probe removes it before saving.)
- `/api/installed` runs the host commands `claude plugin list --json` and `copilot plugin list --json` when they are on `PATH`. Under the empty `HOME` of a verify run this was read-only here, but whether either command may refresh a marketplace over the network on another machine is not written down.

## Gotchas
- The server's repository is the checkout its script file lives in, not the current directory. `$V probe manager` runs `tools/skill_manager.py` of the checkout the CLI is run in.
- Run results and runs start in `plugins/<plugin>/evals/results/` of that checkout; the tests use a temporary checkout (`tests/results_guard.py`) so a test run never writes there.
- The token is printed once on startup, on the server's stdout. `$V probe manager` keeps it in memory only, redacts every line before it writes `manager.log`, and redacts every response body before it saves it. Repository rules forbid writing a token to any file, so there is no token file and no command that prints it.
- The saved page (`manager-page.stdout`) still contains the text `token=` from the page's own script, but never the value.
- A person who wants the page in a browser runs `python3 tools/skill_manager.py` themselves; a verification run does not.
