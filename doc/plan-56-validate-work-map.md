# Plan 56 — `validate` skill with a work-map feature

Status: approved
Date: 2026-12-20
Branch: `feat/verification-validate-work-map`
Baseline: `main` at `a0ec292ca8c6ab895b30b3cbfaac7ea779f0553c`
Target: `plugins/verification/` (new skill `validate`, script `work_map.py`), `fixtures/24-work-map/`, `tests/test_work_map.py`
Coder: Antigravity `gemini-helium-high` — the owner's standing choice while Claude quota is low; fallback sonnet (repository default) after 2 failed runs

## Goal

The owner asks agents to fix problems. Each problem should lead to a plan, each plan to a pull request, and each
merged pull request to proof that it works. Today nobody checks that chain: a problem can have no plan, a plan can
sit unbuilt, a pull request can change files the plan never named, and a pull request can merge with no evidence.
The `validate` skill checks the chain. Its first feature, the **work map**, reads a short list of problems and
follows every link (problem → plan → pull request → evidence), marks each link `passed`, `failed`, `not run` or
`waiting (person)`, and writes a text report, a JSON verdict and a detailed picture that shows, for every problem,
what it is, which plan answers it, which pull request carries it, what proves it, and what is still missing.

## Decisions

1. **New skill `validate` in the `verification` plugin**, beside `setup-verification` and `verify`; plugin version
   0.5.0 → 0.6.0. — rejected: a skill in `living-process`, because validation must work in a repository without
   `.livingprocess/` (it only reads living-process verdicts as optional evidence); rejected: a new plugin, because
   proving work is the `verification` plugin's theme.
2. **Name `validate`** (owner, 2026-12-20 10:32Z), with **work map** as its first feature (owner, 10:33Z). The
   difference from `verify`, written in both descriptions: `verify` proves one change or codebase by running its
   checks; `validate` checks that problems, plans, pull requests and evidence are linked and proven, and runs no
   project check. `validate-presentation` and the repository tool `tools/validate.py` are near-misses in the trigger
   evals. — rejected: the name `work-map` (owner chose `validate`).
3. **The skill is built for more features.** `SKILL.md` has a `## Features` table with one row (`work map`) and a
   `### Feature: work map` section; the script is named for the feature (`scripts/work_map.py`), so a later feature
   adds its own section and script. — rejected: one script `validate.py`, because it collides in reading with
   `tools/validate.py` and mixes features.
4. **Input: a work-map file written by hand**, Markdown with fixed key lines, parsed by the script. Format (the
   full grammar goes in `references/work-map-format.md`):

   ```markdown
   # Work map

   ## W-1 Judges grade badly
   Problem: "The plan-judge misses errors and gives a different answer each round." (owner, 2026-12-19)
   Done when: the judge lists all findings in one pass; after 2 holds the owner decides
   Plans: eurus-labs/Skills:doc/plan-52-living-process-one-run-check.md, eurus-labs/Skills:doc/plan-53-living-process-complete-consistent-judge.md
   Confirmed: owner, 2026-12-20

   ## W-6 Random branches in LivingAgent
   Problem: "Agents create branches everywhere in LivingAgent." (owner, 2026-12-20)
   No plan: small change, AGENTS.md only
   PRs: eurus-labs/LivingAgent#1
   ```

   Keys: `Problem:` (required, a quote plus its source), `Done when:` (optional), `Plans:` (refs
   `<owner>/<repo>:<path>[@<ref>]`; `@<ref>` defaults to the repository's default branch, then the plan's own
   `Branch:`), `No plan:` (a reason; allowed instead of `Plans:` only together with `PRs:`), `PRs:` (refs
   `<owner>/<repo>#<n>`, for work that has no plan or a PR on another branch), `Confirmed:` (who and when; only a
   person writes it). **Location** (owner, 2026-12-20 14:21Z): one file, `.github/verification/work-map.md`, in the
   repository where `validate` runs (for eurus-labs: Skills); it points at plans and PRs in any repository. The
   script takes the path as its argument; the skill uses that default. — rejected: GitHub issues as the problem
   list, because the owner does not use issues today and the file works offline; rejected: one file per repository,
   because one problem can span several repositories (owner chose).
5. **Code first, judgement second.** `work_map.py` (standard-library Python 3.12+) does every check in the rules
   table below and writes the report, JSON and picture; the agent only writes the work-map file with the person,
   runs the script, and explains the result. — rejected: the agent reading GitHub and filling the map by hand,
   because that is mechanical work that drifts between runs (lesson of plan 53).
6. **GitHub data through `gh api`, read-only.** The script calls only `gh api` GET requests (contents, pulls,
   pulls/files, commits/check-runs) for repositories named in the work map. `--offline <dir>` replays saved JSON
   responses (`<dir>/<method path with / as __>.json`) for tests and fixtures; `--save <dir>` records them. With `gh`
   missing, not signed in, or a request refused, every link that needed it is `not run` with the reason, never
   `passed`. `SKILL.md` states the network use (AGENTS.md rule for bundled scripts). — rejected: the script calling
   the REST API with its own token handling, because `gh` already holds the owner's sign-in and the cloud proxy
   allows it.
7. **Rules for each link** (all in code; result words of `verify` plus `waiting (person)`):

   | Id | Link | `passed` | `failed` | `not run` | `waiting (person)` |
   | --- | --- | --- | --- | --- | --- |
   | R1 | problem → plan | at least one plan ref, or `No plan:` with `PRs:` | neither | — | — |
   | R2 | plan ref resolves | file exists at the ref | file missing (`broken link`) | GitHub not reachable | — |
   | R3 | plan status | `approved` or `implemented` | no `Status:` line | — | `draft` (owner approval) |
   | R4 | plan → PR | a PR whose head branch is the plan's `Branch:`, or listed in `PRs:` | plan `implemented` but no PR | plan `approved`, no PR yet | — |
   | R5 | PR follows plan | PR files include the plan file, plan `Status` at the PR head is `implemented`, every changed file is under the plan's `Target:` paths | any of the three is false (each named) | PR files not readable | — |
   | R6 | PR state | merged | closed without merge | — | open (review or merge) |
   | R7 | evidence | merged PR has CI passed on its head **and** (a living-process change-judge `pass` for that head, or a `verify` JSON block with `"verdict": "verified"` in the PR body) | CI failed, change-judge `hold`, or `verify` `failed` | no check runs, no judge verdict and no `verify` block (`merged without evidence`) | CI still running |
   | R8 | problem solved | every link of the problem `passed` and a `Confirmed:` line | — | — | all links passed, no `Confirmed:` yet |

   CI passed = every check run on the head sha is `success`, `neutral` or `skipped` and there is at least one.
   R5 for a problem with `No plan:` checks only R6 and R7. — rejected: checking that a PR meets each acceptance
   criterion, because that needs judgement and running checks, which is `verify`'s job; `validate` reads its result.
8. **Problem status and map verdict.** Problem status: `solved` (R8 passed), `waiting (person)` (some link waits on
   a person, none failed), `in progress` (some link `not run` because work is not done yet, none failed), `not
   proven` (a merged PR has R7 `not run`), `broken` (any link `failed`). Map verdict, as in `verify`: `validated`
   (every problem `solved`), `failed` (any problem `broken`), else `validation incomplete`. Exit code 0 / 1 / 2 for
   these three, 3 for a work-map file that does not parse. `solved` needs the person's `Confirmed:` line (owner,
   2026-12-20 14:21Z): green links prove the planned work was done, not that the pain is gone; the skill and the
   script never write `Confirmed:`. — rejected: all links passed counts as solved.
9. **Output: exactly one file, `work-map.html`** (owner, 2026-12-20 14:25Z: "the skill's output is one HTML
   file"). Without a verification harness the script writes it into a new temporary directory; with one, into
   `.verify/validate-<run-id>/`. No other file is written: no `.md`, no `.json`, no `.svg`. The machine-readable
   result lives inside the page as a visible `<pre id="verdict-json">` block at the end (not a `<script>` element):
   `{"verdict", "generated_at", "source", "problems": [{"id", "title", "status", "links": [{"rule", "from", "to",
   "result", "evidence", "gap"}], "next_step"}]}`. The script also prints that JSON to stdout and the page's path
   last, so CI and the agent read the result without parsing HTML. It changes no repository file and posts nothing.
   — rejected: separate `work-map.md` and `work-map.json` files (owner wants one file).
10. **The HTML page** (owner, 2026-12-20 14:23Z and 14:25Z): `work-map.html`, self-contained (inline CSS, no
    JavaScript, no external font, image or stylesheet), opens in any browser on Windows. It holds, top to bottom:
    (a) the picture as inline SVG, (b) the summary table (one row per problem: id, title, status, next step), (c) one
    section per problem with a table per link (result, evidence, gap), (d) the verdict JSON block of decision 9. Every plan, PR and check run is a clickable link to its `https://github.com/...` page;
    only `https://github.com/` URLs built by the script from repository names, paths and numbers, never a URL taken
    from PR text. The picture's lane titles link to the problem's section. The picture (visual target
    `doc/img/plan-56-validate-work-map-mockup.svg`): one
    lane per problem, five columns: **Problem** (id, title, the quote wrapped, repo(s), `Done when:`, and a status
    badge), **Plan** (one card per plan: number and title, `Status`, branch, number of acceptance criteria and
    decisions, link result), **Pull request** (one card per PR: number, state and merge date, carries plan file,
    plan `Status` at head, files changed and files outside `Target:` by name, link result), **Evidence** (one line
    per item with its mark: CI with passed/total and short sha, change-judge, `verify`), **Gaps and next step** (each
    gap with its mark, then one `Next:` line naming who acts). A header shows the verdict with counts per status,
    the source file, the time, and a legend of the four marks and colours (passed green `#1e8e3e`, failed red
    `#d93025`, not run grey `#5f6368`, waiting amber `#e37400`); the lane's left bar has the problem status
    colour. Text is wrapped by character count (no font measuring), every text value is HTML/XML-escaped (problem
    quotes and PR titles are untrusted), no script, no external font or image, fixed width 1800 px, height grows with
    content. — rejected: a Mermaid diagram, because Mermaid boxes cannot hold this much text per item (owner
    feedback 10:31Z: the first picture had too little content); rejected: a separate `work-map.svg` file (the owner
    first chose SVG at 14:21Z, then asked for one HTML file at 14:23Z; the SVG now lives inside the HTML).
11. **Two parts, two cards** (living-process one-run rule):
    - **Part A — the engine** (script, format reference, fixture, tests): `work_map.py check <work-map.md>
      [--offline DIR] [--save DIR] [--out DIR]` with rules R1–R8, statuses, verdict, exit codes, the one output
      file `work-map.html` and the JSON on stdout; `references/work-map-format.md`; `fixtures/24-work-map/` with a work map and saved responses that
      exercise every row of the rules table; `tests/test_work_map.py`.
    - **Part B — the skill** (`SKILL.md`, registration, docs, evals): `plugins/verification/skills/validate/SKILL.md`
      (when to use / not use, hard rules, the work-map steps: write or update the work-map file with the person,
      run the script, show the report and the picture path, explain each gap and who acts; it never writes
      `Confirmed:` itself), both `plugin.json` copies (skill listed, version 0.6.0), both `marketplace.json` entries
      (version, description), plugin `README.md`, root `README.md` catalog row, `catalog.json` via
      `tools/build_catalog.py`, `CHANGELOG.md`, evals (decision 12).
12. **Evals defined, not run.** Trigger cases in `plugins/verification/evals/validate/`: fires on "validate the
    work", "is problem W-3 really solved", "which plans have no PR yet", "show me the work map", "check every problem
    has a plan, a PR and proof"; `verify` and `setup-verification` stay quiet. Near-misses that must not fire
    `validate`: "verify this branch", "validate my presentation for the audience", "run tools/validate.py",
    "review this PR". One behavior case on `fixtures/24-work-map/` with code graders first (the JSON verdict and the
    status of each problem must match `fixtures/EXPECTED.md`). A real run costs money: the owner gets the estimate
    and decides (project rule). — rejected: running evals in this plan.

## Scope

In:

- `plugins/verification/skills/validate/SKILL.md`
- `plugins/verification/skills/validate/scripts/work_map.py`
- `plugins/verification/skills/validate/references/work-map-format.md`
- `plugins/verification/.github/plugin/plugin.json`, `plugins/verification/.claude-plugin/plugin.json`
- `.github/plugin/marketplace.json`, `.claude-plugin/marketplace.json` (verification entry only)
- `plugins/verification/README.md`, `README.md` (verification row), `catalog.json` (regenerated), `CHANGELOG.md`
- `plugins/verification/evals/validate/cases.json`, `graders.json`, `expected.json`; `plugins/verification/evals/_plugin/cases.json` (near-miss rows only)
- `fixtures/24-work-map/` (new), `fixtures/EXPECTED.md` (new section 24), `fixtures/README.md` (one row)
- `tests/test_work_map.py` (new)
- `doc/img/plan-56-validate-work-map-mockup.svg` (already in the plan commit; the coder does not change it)

Out:

- `verify` and `setup-verification` behaviour and files (except the plugin README table row for `validate`).
- Writing the owner's real work map; the first real map is made with the owner after the merge.
- Any write to GitHub (comments, labels, issues). Running real evals.
- `living-process` files; the Clerk; CI workflows.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `plugins/verification/skills/verify/SKILL.md` | Keep. Its result words and verdict style are reused; `validate` reads a `verify` JSON block from PR bodies. |
| `plugins/verification/skills/setup-verification/SKILL.md` | Keep. Its feature map (`owns` / `uses` in `manifest.json`) is the model for "map then check each link". |
| `plugins/verification/.github/plugin/plugin.json` (0.5.0, 2 skills) | Change: add `./skills/validate/`, version 0.6.0; same in `.claude-plugin/plugin.json`. |
| `plugins/verification/evals/` (`verify`, `setup-verification`, `_plugin`) | Change: add `validate/`, add near-miss rows to `_plugin`. |
| `plugins/living-process/skills/judge-plan/references/livingprocess/verdict.md` | Read only: the verdict JSON shape (`judge.role`, `outcome`, `commit`) that R7 reads from `.livingprocess/verdicts/`. |
| `tools/validate.py`, `tools/build_catalog.py`, `tools/run_eval.py` | Keep; run as checks. |
| `fixtures/23-flawed-deck` is the highest fixture | New fixture is `24-work-map`. |

## Tech stack and constraints

Default (AGENTS.md, CONTRIBUTING.md): standard-library Python 3.12+, tests with `unittest` run as
`PYTHONPATH=tests python3 -m unittest`, `SKILL.md` under ~500 lines, no link outside the plugin folder. One deviation:
`work_map.py` calls `gh` (network, read-only), stated in `SKILL.md` per AGENTS.md.

## Acceptance criteria

Part A (card T-56.1):

- [ ] AC1 Every row of the rules table gives its result on the fixture: one test per rule R1–R8 — checked by
  `PYTHONPATH=tests python3 -m unittest tests.test_work_map.TestRules`
- [ ] AC2 Problem statuses and the map verdict follow decision 8, exit codes 0/1/2/3 — checked by
  `PYTHONPATH=tests python3 -m unittest tests.test_work_map.TestVerdict`
- [ ] AC3 Failure cases: `gh` missing or a refused request gives `not run` with the reason, never `passed`; a
  malformed work-map file exits 3 naming the line — checked by
  `PYTHONPATH=tests python3 -m unittest tests.test_work_map.TestFailures`
- [ ] AC4 Only `work-map.html` is written to the output directory (no other file there) and no repository file
  changes; the JSON in its `verdict-json` block and on stdout are equal and match decision 9 — checked by
  `PYTHONPATH=tests python3 -m unittest tests.test_work_map.TestOutputs`
- [ ] AC5 `work-map.html` holds the inline SVG picture with every field of decision 10 for each problem, the summary
  and per-problem tables, GitHub links only of the form decision 10 allows, no `<script>` element and no external
  resource; a `<script>` in a problem quote comes out escaped; the inline SVG is valid XML — checked by `PYTHONPATH=tests python3 -m unittest tests.test_work_map.TestPicture`
- [ ] AC6 Offline replay: `python3 plugins/verification/skills/validate/scripts/work_map.py check fixtures/24-work-map/work-map.md --offline fixtures/24-work-map/responses --out <tmp>` exits 1 (fixture has a broken problem), prints the verdict JSON and then the path of `work-map.html`

Part B (card T-56.2):

- [ ] AC7 The skill is registered and documented: `python3 tools/validate.py` passes, `python3 tools/build_catalog.py --check` passes, and `PYTHONPATH=tests python3 -m unittest tests.test_claude_manifest tests.test_claude_marketplace` passes
- [ ] AC8 Eval definitions are valid and include the trigger, near-miss and behavior cases of decision 12 — checked by
  `PYTHONPATH=tests python3 -m unittest tests.test_check_eval_definitions`
- [ ] AC9 The repository's required checks pass — checked by `.github/verification/verify check` (full, not
  `--quick`), with any pre-existing failure shown on `main`

## Risks

| Risk | How it is handled |
| --- | --- |
| `validate` fires when the user means `verify` (or the reverse) | Both descriptions name each other; near-miss trigger cases (decision 12). |
| GitHub rate limit or a large PR list | Script requests only the refs in the map and one `pulls?head=` query per plan; `--save` / `--offline` for repeat runs. |
| A plan's `Target:` is too loose or written in prose | R5 reads only backticked paths on the `Target:` line; with none it reports `not run: plan has no Target paths`, not `passed`. |
| Problem text or PR titles carry markup or links | Every value is escaped in the HTML and inline SVG; links are built only from repository names and numbers; test AC5. |
| The picture becomes unreadable with many problems | Height grows per lane; text wraps; a 20-problem fixture lane count is part of AC5's test. |
| Old plans have no `Branch:` line or PRs on other branches | `PRs:` in the work map links them explicitly; without either R4 is `not run` with the reason. |
| Antigravity misreads a rule | Rules are a table with one test each; the change judge checks one row per criterion. |

## Open questions

None. Q1 (file location), Q2 (picture format; changed to one HTML file at 14:23Z) and Q3 (`Confirmed:` for solved) were answered by the owner on
2026-12-20 14:21Z with the recommended options; they are now in decisions 4, 10 and 8.
