# Plan 56 — `validate` skill with a work-map feature

Status: implemented
Date: 2026-12-20
Branch: `feat/verification-validate-work-map`
Baseline: `main` at `a0ec292ca8c6ab895b30b3cbfaac7ea779f0553c`
Target: `plugins/verification/` (new skill `validate`, script `work_map.py`), `fixtures/24-work-map/`, `tests/test_work_map.py`
Coder: sonnet — the repository default; new parsing, rules and page code with some design left

## Goal

The owner asks agents to fix problems. Each problem should lead to a plan, each plan to a pull request, and each
merged pull request to proof that it works. Today nobody checks that chain: a problem can have no plan, a plan can
sit unbuilt, a pull request can change files the plan never named, and a pull request can merge with no evidence.
The `validate` skill checks the chain. Its first feature, the **work map**, reads a short list of problems and
follows every link (problem → plan → pull request → evidence), marks each link `passed`, `failed`, `not run` or
`waiting (person)`, and writes one HTML page with a detailed picture that shows, for every problem, what it is,
which plan answers it, which pull request carries it, what proves it, and what is still missing.

## Update 2026-12-22

The owner restarted the plan. Roles are now: Claude Opus plans, writes the cards and, in a fresh session, judges them;
Claude Sonnet codes; Codex judges the final code. The planner also made decisions 4 and 6 to 10 exact where two
readings were possible, tried the rules on the real PRs 136 to 138, and added the truth table. What the owner chose is
unchanged, except the scope rule in decision 7 (see there).

Codex judged the final code twice and held both cards both times. The faults of the first round are fixed. The second
round found rarer ones; those that could give a wrong `passed` are fixed, each with a test. The owner then chose to open
the pull request without a third round, so no judge has seen the code after `1e05105`. What is left is under
[Known limits](#known-limits).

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
   adds its own section and script. `SKILL.md` states the default work-map path (decision 4), the network use
   (decision 6), that `Confirmed:` is written only by a person (decision 8), and that a missing answer is never
   reported as passed. — rejected: one script `validate.py`, because it collides in reading with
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
   `<owner>/<repo>:<path>[@<ref>]`; `@<ref>` defaults to the repository's default branch, so a plan that is not
   merged yet needs `@<its branch>`), `No plan:` (a reason; allowed instead of `Plans:` only together with `PRs:`), `PRs:` (refs
   `<owner>/<repo>#<n>`, for work that has no plan or a PR on another branch), `Confirmed:` (who and when; only a
   person writes it). A key with nothing after it does not parse. `No plan:` without `PRs:` parses and fails R1. **Location** (owner, 2026-12-20 14:21Z): one file, `.github/verification/work-map.md`, in the
   repository where `validate` runs (for eurus-labs: Skills); it points at plans and PRs in any repository. The
   script takes the path as its argument. — rejected: GitHub issues as the problem
   list, because the owner does not use issues today and the file works offline; rejected: one file per repository,
   because one problem can span several repositories (owner chose).
5. **Code first, judgement second.** `work_map.py` (standard-library Python 3.12+) does every check in the rules
   table below and writes the page; the agent only writes the work-map file with the person,
   runs the script, and explains the result. — rejected: the agent reading GitHub and filling the map by hand,
   because that is mechanical work that drifts between runs (lesson of plan 53).
6. **GitHub data through `gh api`, read-only.** The script calls only `gh api --method GET`, only for repositories
   named in the work map, in these seven shapes under `repos/<owner>/<repo>`: the repository itself,
   `contents/<path>?ref=<ref>`, `pulls?state=all&head=<owner>:<branch>` (without `state=all` GitHub lists open PRs
   only), `pulls/<n>`, `pulls/<n>/files`, `commits/<sha>/check-runs` and `compare/<sha>...<sha>`. Lists are read
   100 at a time to the last page. Every value that goes
   into a request is checked against a fixed pattern first: no `..`, no leading `-`, no space, `&`, `?`, `#` or `://`.
   A ref in the work map that fails does not parse (decision 8). A plan's `Branch:` that fails counts as no `Branch:`,
   and a verdict whose `commit` is not 7 to 40 hex characters is not current; neither is requested, the rules of
   decision 7 then apply as they stand, and the link names the reason. A card or verdict file whose path in the PR fails
   is not requested either; it counts as a file that could not be read, and so does a verdict file that is not a JSON
   object. No shell is used. `--save FILE`
   records the time and every response in one JSON file, and `--offline FILE` replays it without `gh`, so both runs
   give the same JSON, `generated_at` included. With `gh` missing, not
   signed in, slow (60 s limit per call) or a request refused or not in the saved file, the link that needed it is
   `not run` with the reason, never `passed`. A 404 means "does not exist" only when the repository itself could be
   read; otherwise it is "not readable", because GitHub answers 404 for a private repository too.
   — rejected: the script calling the REST API with its own token handling, because `gh` already holds the owner's
   sign-in and the cloud proxy allows it; rejected: one saved file per request, because request paths hold characters
   Windows does not allow in file names.
7. **Rules for each link** (all in code; result words of `verify` plus `waiting (person)`):

   | Id | Link | `passed` | `failed` | `not run` | `waiting (person)` |
   | --- | --- | --- | --- | --- | --- |
   | R1 | problem → plan | at least one plan ref, or `No plan:` with `PRs:` | neither | — | — |
   | R2 | plan ref resolves | file exists at the ref | file missing (`broken link`) | GitHub not readable | — |
   | R3 | plan status | `approved` or `implemented` | no `Status:` line with a known word | — | `draft` (owner approval) |
   | R4 | plan → PR | a PR whose head branch is the plan's `Branch:`, or one listed in `PRs:` | plan `implemented` with a `Branch:`, but no PR; a listed PR does not exist | any other plan with no PR (without `Branch:` nobody can search, whatever the status); GitHub not readable | — |
   | R5 | PR follows plan | PR files include the plan file, and plan `Status` at the PR head is `implemented` | either is false (each named); while the PR is open, `Status: approved` does not count as false, a missing plan file does | PR files not readable; plan has no scope paths; the PR is open, carries the plan file, and its plan is still `approved` (being built) | — |
   | R6 | PR state | merged | closed without merge | — | open (review or merge) |
   | R7 | evidence | CI passed **and** (change-judge passed **or** `verify` passed), nothing failed | any of CI, change-judge, `verify` failed | otherwise, naming what is missing (`merged without evidence` when all three are missing) | CI running, nothing failed |
   | R8 | problem solved | every other link `passed` or `not applicable`, and a `Confirmed:` line | — | an earlier link is not passed | all other links passed, no `Confirmed:` yet |

   - **Something needed could not be read** (R4 needs the branch search and the listed PRs, not their file lists; R5 the
     PR's files and the plan at its head; R7 those files, the check runs, the cards and the verdicts): the link cannot be
     `passed`, however good the rest is, because the unread part may be a failure. `not run` fits it, with the name of
     what was not read, and the next rule decides when another column fits too.
   - **When two columns fit**, `failed` wins, then `waiting (person)`, then `not run`. A `failed` or `not run` link names
     every reason it has.
   - **`not applicable`** (with its reason): a link that has nothing to follow because an earlier link found no plan or
     no PR; R2, R3 and R5 for a problem with `No plan:`; R4 for a `draft` plan with no PR; R7 for a PR closed without
     merge.
   - **Which PR belongs to a plan (R4):** candidates are the PRs in the plan's repository on its `Branch:` (the first
     backticked word on that line, or the first word when none is) plus the listed ones in that repository. When some candidates carry the plan file, only those count (one branch may have
     served several plans, as with PR 136 and PR 137). A candidate closed without merge, with
     or without the plan file, is dropped for that plan when a candidate that counts is open or merged; a PR that is
     dropped and that no other plan takes is not checked at all, listed or not. Any other listed PR
     that no plan takes is checked on its own with R6 and R7.
   - **Files outside the plan (part of R5)**: scope paths are the backticked words holding a `/` or a `.` on
     the plan's `Target:` line and in its `## Scope` before the first line that starts with `Out`. A path covers
     itself and everything under it, `*` matches inside one folder and `**` across folders; the plan file and `.livingprocess/` always belong. Each changed file outside
     them is named as a `warning` gap on R5 and in the picture; it does not change the result. Measured on
     2026-12-22: PR 136, 137 and 138 all touch files outside both lists (`marketplace.json` each time), so failing
     them would paint every real problem red. Owner, 2026-12-22 09:56Z: a warning only. — rejected: `failed` for a file outside `Target:` (the first version of this rule).
   - **CI (R7):** failed when a completed check run on the PR head ended in anything but `success`, `neutral` or
     `skipped`; else running when one is not completed; else passed when there is at least one; else missing.
   - **Change-judge (R7):** the cards are the `.livingprocess/cards/<card>.md` files among the PR's files, without a card
     that another of them names in `supersedes:`. A card's verdicts are the
     `.livingprocess/verdicts/<card>/change-judge-*.json` files among the PR's files, read at the PR head. A verdict is
     current when, between its `commit` and the PR head, only `.livingprocess/` files and the plan file changed
     and `compare` says `ahead` or `identical`; with 300 files or more in the answer (GitHub's limit) it is not current.
     Failed when a current verdict is `hold`; passed when there is a card and every card has a current `pass`; else
     missing (a card without any verdict included).
   - **`verify` (R7):** the last JSON block in the PR body with a `verdict` word of `verify`, whose `change.head` is a
     prefix (7 or more characters) of the PR head: `verified` passed, `failed` failed, anything else missing.
   - Rejected: checking that a PR meets each acceptance criterion, because that needs judgement and running checks,
     which is `verify`'s job; `validate` reads its result.
8. **Problem status and map verdict.** Problem status is the first that fits: `broken` (any link `failed`), `not
   proven` (a link is `not run` because GitHub was not readable, or a merged PR has R5 or R7 `not run`), `waiting
   (person)` (a link waits), `in progress` (any other link before R8 is `not run`), `solved` (R8 passed). Map verdict,
   as in `verify`: `failed` (any problem `broken`), `validated` (every problem `solved`), else `validation
   incomplete`. Exit code 1 / 0 / 2 for these three, and 3 when nothing could be checked: a wrong argument, an
   `--offline` file that cannot be read, an output folder or `--save` file that cannot be written, or a work-map file that does not parse (the message names the line,
   line 1 for a map with no problem). A map with no problem, a ref that fails the pattern of decision 6, a repeated id or key, an unknown key, a missing `Problem:`, or `Plans:` together with `No plan:` does not
   parse. `solved` needs the person's `Confirmed:` line (owner, 2026-12-20 14:21Z): green links prove the planned
   work was done, not that the pain is gone; the script never writes the map file. — rejected: all links passed counts
   as solved.
9. **Output: exactly one file, `work-map.html`** (owner, 2026-12-20 14:25Z: "the skill's output is one HTML
   file"). `--out DIR` says where. Without it, when the Git root of the current folder holds
   `.github/verification/manifest.json`, it goes into `.verify/validate-<run-id>/` there, else into a new temporary
   folder. The script refuses (exit 3) to write through a symlink: the page, its folder or the `--save` file. No other file is written: no `.md`, no `.json`, no `.svg`. The machine-readable
   result lives inside the page as a visible `<pre id="verdict-json">` block at the end (not a `<script>` element):
   `{"verdict", "generated_at", "source", "problems": [{"id", "title", "status", "links": [{"rule", "from", "to",
   "result", "evidence", "gap"}], "next_step"}]}`. The script also prints that JSON to stdout and the page's path
   last (stdout is two lines: the JSON on one line, then the path), so CI and the agent read the result without
   parsing HTML. With `--save` the response file is written too, where the person says. It changes no repository
   file and posts nothing.
   — rejected: separate `work-map.md` and `work-map.json` files (owner wants one file).
10. **The HTML page** (owner, 2026-12-20 14:23Z and 14:25Z): `work-map.html`, self-contained (inline CSS, no
    JavaScript, no external font, image or stylesheet), opens in any browser on Windows. It holds, top to bottom:
    (a) the picture as inline SVG, (b) the summary table (one row per problem: id, title, status, next step), (c) one
    section per problem with a table per link (result, evidence, gap), (d) the verdict JSON block of decision 9.
    Every plan, PR and CI result is a clickable link to its `https://github.com/...` page (CI links to the PR's
    `/checks` page); only `https://github.com/` URLs built by the script from repository names, paths and numbers,
    never a URL taken from PR text. The picture's lane titles link to the problem's section. The picture (visual target
    `doc/img/plan-56-validate-work-map-mockup.svg`; where it differs from decisions 7 and 8, they win): one lane per
    problem, five columns: **Problem** (id, title, the quote wrapped, repo(s), `Done when:`, and a status
    badge), **Plan** (one card per plan: number and title, `Status`, branch, number of acceptance criteria and
    decisions, link result), **Pull request** (one card per PR: number, state and merge date, carries plan file,
    plan `Status` at head, files changed and files outside the plan by name, link result), **Evidence** (one line
    per item with its mark: CI with passed/total and short sha, change-judge, `verify`), **Gaps and next step** (each
    gap with its mark, then one `Next:` line naming who acts). A header shows the verdict with counts per status,
    the source file, the time, and a legend of the four marks and colours (passed green `#1e8e3e`, failed red
    `#d93025`, not run grey `#5f6368`, waiting amber `#e37400`); the lane's left bar and badge have the problem status
    colour: `solved` green, `broken` red, `waiting (person)` amber, `in progress` and `not proven` grey (the badge
    names the status). Text is wrapped by character count (no font measuring), every text value is HTML/XML-escaped (problem
    quotes and PR titles are untrusted), no script, no external font or image, fixed width 1800 px, height grows with
    content. — rejected: a Mermaid diagram, because Mermaid boxes cannot hold this much text per item (owner
    feedback 10:31Z: the first picture had too little content); rejected: a separate `work-map.svg` file (the owner
    first chose SVG at 14:21Z, then asked for one HTML file at 14:23Z; the SVG now lives inside the HTML).
11. **Two parts, two cards** (living-process one-run rule), built in order on this branch: 11a, then 11b. Both cards
    get their change judge on the final head, because part B's commits would void an earlier verdict on part A.
    - **11a, the engine:** `work_map.py check <work-map.md> [--offline FILE] [--save FILE] [--out DIR]`, the format
      reference, `fixtures/24-work-map/` with a work map and `responses.json` (the saved answers) that give the truth table below, tests,
      the fixture's rows in `fixtures/README.md` and `fixtures/EXPECTED.md`, and the new files' owner in the
      verification manifest and feature files. `tools/validate.py` fails until part B adds `SKILL.md`, and with
      it `tests/test_validate_cli.py`.
    - **11b, the skill:** `plugins/verification/skills/validate/SKILL.md` (when to use / not use, hard rules, the
      work-map steps: write or update the work-map file with the person, run the script, give the page's path,
      explain each gap and who acts), one clause in the `verify` description that sends work-map requests to
      `validate`, both `plugin.json` copies (skill listed, version 0.6.0, description names the work map), both
      `marketplace.json` entries (same description and version), plugin `README.md`, root `README.md` catalog row,
      `catalog.json` via `tools/build_catalog.py`, `CHANGELOG.md`, evals (decision 12).
    - **This pull request merges after PR 139.** Three existing tests are red on this branch until then, and PR 139
      settles them, not this plan: `tests/test_export_internal.py` (its scan refuses GitHub addresses; PR 139 takes the
      export off `main`, owner's decision), `tests/test_instructions.py` (it wants `.livingprocess/` in the layout
      file, which PR 139 adds) and `tests/test_verification_kit.py` (it wants an owner for the `.livingprocess/` files,
      which PR 139 adds; the mockup under `doc/img/` gets its entry here, in part A). After PR 139 merges, this branch is rebased and AC9 is run. — rejected: writing the
      new files around a scan that is being removed, or editing the same files as PR 139 a second time.
12. **Evals defined, not run.** Trigger cases in `plugins/verification/evals/validate/`: fires on "validate the
    work", "is problem W-3 really solved", "which plans have no PR yet", "show me the work map", "check every problem
    has a plan, a PR and proof"; `verify` and `setup-verification` stay quiet. Near-misses that must not fire
    `validate`: "verify this branch", "validate my presentation for the audience", "run tools/validate.py",
    "review this PR" (rows in `evals/_plugin/`, except "verify this branch", which must fire `verify`). One behavior
    case on `fixtures/24-work-map/` with code graders first (the JSON verdict and the
    status of each problem must match `fixtures/EXPECTED.md`). A real run costs money: the owner gets the estimate
    and decides (project rule). — rejected: running evals in this plan.

## Truth table

The fixture's work map holds these 24 problems, and the script must give exactly this result for each. P `passed`,
F `failed`, N `not run`, W `waiting (person)`, – `not applicable`. "Good PR" means merged, carrying the plan with
`Status: implemented`, CI passed, a current change-judge `pass`. A cell with two plans holds for both.

| Problem | Setup | R1 | R2 | R3 | R4 | R5 | R6 | R7 | R8 | Status |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W-1 | good PR; `Confirmed:` | P | P | P | P | P | P | P | P | solved |
| W-2 | good PR, but proof is a `verify` block, no judge | P | P | P | P | P | P | P | W | waiting (person) |
| W-3 | plan `draft`, no PR | P | P | W | – | – | – | – | N | waiting (person) |
| W-4 | plan `approved`, no PR | P | P | P | N | – | – | – | N | in progress |
| W-5 | plan `implemented`, no PR | P | P | P | F | – | – | – | N | broken |
| W-6 | `No plan:`; listed PR merged, no evidence | P | – | – | P | – | P | N | N | not proven |
| W-7 | no `Plans:` and no `No plan:`; quote holds `<script>` | F | – | – | – | – | – | – | N | broken |
| W-8 | plan file missing | P | F | – | – | – | – | – | N | broken |
| W-9 | plan's repository not readable | P | N | – | – | – | – | – | N | not proven |
| W-10 | plan without `Status:`, no PR | P | P | F | N | – | – | – | N | broken |
| W-11 | good PR, but it does not carry the plan | P | P | P | P | F | P | P | N | broken |
| W-12 | good PR, but `Status: approved` at its head | P | P | P | P | F | P | P | N | broken |
| W-13 | good PR with one file outside the plan (`warning`) | P | P | P | P | P | P | P | W | waiting (person) |
| W-14 | PR closed without merge | P | P | P | P | P | F | – | N | broken |
| W-15 | PR open, CI running | P | P | P | P | P | W | W | N | waiting (person) |
| W-16 | good PR, but one check run failed | P | P | P | P | P | P | F | N | broken |
| W-17 | good PR, but the current change-judge is `hold` | P | P | P | P | P | P | F | N | broken |
| W-18 | good PR, but no judge and `verify` says `failed` | P | P | P | P | P | P | F | N | broken |
| W-19 | good PR, but code changed after the change-judge `pass` | P | P | P | P | P | P | N | N | not proven |
| W-20 | two plans on one branch, one good PR each; `Confirmed:` | P | P | P | P | P | P | P | P | solved |
| W-21 | good PR, but the plan names no scope path | P | P | P | P | N | P | P | N | not proven |
| W-22 | plan `approved` without `Branch:`, no `PRs:` | P | P | P | N | – | – | – | N | in progress |
| W-23 | `No plan:`; listed PR does not exist | P | – | – | F | – | – | – | N | broken |
| W-24 | good PR, but its file list is not readable | P | P | P | P | N | P | N | N | not proven |

Map verdict: `failed`, exit code 1.

## Scope

In, part A:

- `plugins/verification/skills/validate/scripts/work_map.py`
- `plugins/verification/skills/validate/references/work-map-format.md`
- `fixtures/24-work-map/` (new), `fixtures/EXPECTED.md` (new section), `fixtures/README.md` (one row)
- `tests/test_work_map.py` (new)
- `.github/verification/manifest.json`, `.github/verification/features/README.md`,
  `.github/verification/features/plugin-verification.md` (the new files belong to `plugin-verification`, and
  `doc/img/plan-*` is listed as intentionally unmapped)

In, part B:

- `plugins/verification/skills/validate/SKILL.md`
- `plugins/verification/skills/verify/SKILL.md` (the frontmatter `description` only)
- `plugins/verification/.github/plugin/plugin.json`, `plugins/verification/.claude-plugin/plugin.json`
- `.github/plugin/marketplace.json`, `.claude-plugin/marketplace.json` (verification entry only)
- `plugins/verification/README.md`, `README.md` (verification row), `catalog.json` (regenerated), `CHANGELOG.md`
- `plugins/verification/evals/validate/`, `plugins/verification/evals/_plugin/` (`cases.json`, `graders.json`,
  `expected.json` in each; near-miss rows only in `_plugin`)
- `tests/test_check_eval_definitions.py`, `tests/test_run_eval.py` (only the case counts they pin)

Out:

- `verify` and `setup-verification` behaviour; the mockup `doc/img/plan-56-validate-work-map-mockup.svg`.
- Writing the owner's real work map; the first real map is made with the owner after the merge.
- Any write to GitHub (comments, labels, issues). Running real evals.
- The `living-process` plugin, the Clerk and CI workflows (PR 139 and plan 57 change them at the same time).

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `plugins/verification/skills/verify/SKILL.md` | Keep. Its result words and verdict style are reused; `validate` reads a `verify` JSON block from PR bodies. |
| `plugins/verification/skills/setup-verification/SKILL.md` | Keep. Its feature map (`owns` / `uses` in `manifest.json`) is the model for "map then check each link". |
| `plugins/verification/.github/plugin/plugin.json` (0.5.0, 2 skills) | Change: add `./skills/validate/`, version 0.6.0; same in `.claude-plugin/plugin.json`. |
| `plugins/verification/evals/` (`verify`, `setup-verification`, `_plugin`) | Change: add `validate/`, add near-miss rows to `_plugin`. |
| `plugins/living-process/skills/judge-plan/references/livingprocess/verdict.md` | Read only: the verdict JSON shape (`judge.role`, `verdict`, `commit`) that R7 reads from `.livingprocess/verdicts/`. |
| `tools/validate.py`, `tools/build_catalog.py`, `tools/run_eval.py` | Keep; run as checks. |
| `fixtures/23-flawed-deck` is the highest fixture | New fixture is `24-work-map`. |

## Tech stack and constraints

Default (AGENTS.md, CONTRIBUTING.md): standard-library Python 3.12+, tests with `unittest` run as
`PYTHONPATH=tests python3 -m unittest`, `SKILL.md` under ~500 lines, no link outside the plugin folder. One deviation:
`work_map.py` calls `gh` (network, read-only), stated in `SKILL.md` per AGENTS.md.

## Acceptance criteria

The cards name one test per claim. Part A (card T-56.1), all in `tests/test_work_map.py`:

- [ ] AC1 The fixture gives the truth table, cell by cell, and the PR, change-judge and scope rules of decision 7 hold
- [ ] AC2 Problem status, map verdict and exit codes follow decision 8
- [ ] AC3 Failure cases: `gh` missing, slow or refused gives `not run`, never `passed`; a bad work-map file exits 3
  naming the line
- [ ] AC4 Only GET requests, only to repositories in the map, all pages read; `--save` then `--offline` gives the same
  result
- [ ] AC5 One file written, two lines on stdout, the JSON in the page equal to stdout
- [ ] AC6 The page holds every field of decision 10, escapes all outside text, has no script or external resource, links
  only to `https://github.com/`, and its SVG is valid XML

Part B (card T-56.2):

- [ ] AC7 Registered and documented: `python3 tools/validate.py` and `python3 tools/build_catalog.py --check` pass, the
  descriptions of `validate` and `verify` name each other, and `SKILL.md` states the network use
- [ ] AC8 Eval definitions are valid and hold the trigger, near-miss and behavior cases of decision 12

Whole branch, run by the planning session before the pull request and again by CI:

- [ ] AC9 `.github/verification/verify check` (full, not `--quick`) passes after the rebase on PR 139, with any pre-existing failure
  shown on `main`

## Risks

| Risk | How it is handled |
| --- | --- |
| `validate` fires when the user means `verify` (or the reverse) | Both descriptions name each other; near-miss trigger cases (decision 12). |
| GitHub rate limit or a large PR list | Script requests only the refs in the map and one `pulls?head=` query per plan; `--save` / `--offline` for repeat runs. |
| A plan's scope is written in prose | R5 reads only backticked paths; with none it is `not run`, not `passed`. |
| Problem text or PR titles carry markup or links | Every value is escaped in the HTML and inline SVG; links are built only from repository names and numbers; test AC6. |
| The picture becomes unreadable with many problems | Height grows per lane; text wraps; the 24-problem fixture is part of AC6's test. |
| Old plans have no `Branch:` line or PRs on other branches | `PRs:` in the work map links them explicitly; without either R4 is `not run` with the reason. |
| The coder misreads a rule | The truth table fixes the result of every rule; the change judge checks one row per criterion. |

## Known limits

Found by the second change judging and left as they are, with the owner's agreement:

- The eval graders match text with regular expressions, because `tools/run_eval.py` has no JSON grader. A page forged on
  purpose (escaped or nested JSON keys, broken JSON, a changed result of one link, or a no-break space in a heading that
  hides a moved `Confirmed:` line) can pass them. This concerns only the evals, never the page the script writes.
- The script refuses to write through a symbolic link or junction inside the repository, and one that is the output
  folder itself. It follows one that is higher up in a path outside the repository, because system folders such as
  `/tmp` on macOS are links.
- The picture draws a gap once when two pull requests of a problem have the same gap text. The table under the picture
  shows both.
- The script pairs backticks line by line. When a code span starts on one line and ends on the next, a comment opener
  between two backticks of that next line can be read as literal text, so a `verify` block hidden after it would count.
- The behavior evals have not been run with a model: that costs money and needs the owner's yes.

## Open questions

None. Q1 (file location), Q2 (picture format; changed to one HTML file at 14:23Z) and Q3 (`Confirmed:` for solved)
were answered by the owner on 2026-12-20; the answers are in decisions 4, 10 and 8.
