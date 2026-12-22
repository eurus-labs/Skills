# Plan 58 — Short decision pages for the owner (ask pages)

Status: approved
Date: 2026-12-22
Branch: `feat/living-process-ask-pages`
Baseline: `main` at `a0ec292ca8c6ab895b30b3cbfaac7ea779f0553c` — rebase on `main` after PR 139 (plan 55) and plan 57 merge (Decision 9)
Target: `plugins/living-process/` (new skill `ask-owner`, its script, and one rule in `run-living-process`)
Coder: sonnet — one new stdlib script with lint and two renderers, plus skill text; some layout work left to the coder

## Goal

The owner approves plans, cards, paid runs and merges by reading long cards and long chat posts, and finds
them too dense. After this plan, every question to the owner is first written as a short "ask" file with
three parts (Problem, Context, Your decision) and a script turns it into a chat message of a few lines and
a one-file HTML page whose first level fits one phone screen. Details stay one tap away. Sessions also
check, before each step, whether a script could do the step.

## Decisions

1. **One ask format for every kind of question** (plan, card, scope change, money, security, merge,
   other), written as Markdown with a short header, like a task card — rejected: a new section inside the
   task card, because plans and merges are not cards, and the card format is being changed by plan 57.
2. **Level 1 is three blocks with word limits.** `## Problem` (at most 40 words), `## Context` (at most 40
   words, plus up to three header tiles: `cost_usd`, `risk` with `risk_note`, `scope`), `## Options` (2 to 4
   options, each `label — consequence`, consequence at most 25 words), header `recommended:` (option
   number) and `## Why` (at most 25 words). Level 1 as a whole is at most 150 words. `## Details` holds
   links to level 2 and 3 (the plan, the card, the diff) and has no limit — rejected: free text with a
   reviewer's judgement of length, because the complaint is length and a limit can be checked by a program.
3. **A new skill `ask-owner` in the `living-process` plugin, with `scripts/ask_page.py`** and three
   commands: `lint <ask.md>` (exit 0, or 1 with one line per problem), `text <ask.md>` (the chat message:
   the three blocks as plain Markdown, at most 15 lines) and `html <ask.md> -o <page.html>` — rejected:
   a new `clerk.py` command, because the Clerk is a gate program copied into several places and changed by
   PR 139 and plan 57 at the same time; an ask page is not a gate.
4. **The HTML page is one self-contained file with no JavaScript.** Level 1 is always open; level 2 and 3
   are `<details>` blocks. Phone first (390 px wide), readable at 1280 px. No network, no fonts or images
   from outside — rejected: a JavaScript app, because the work-map page of plan 56 also chose one HTML file
   without JavaScript and pages are opened from disk.
5. **Ask files are not committed.** The session writes them to a working folder outside the repository
   (default: a temporary folder; `--out` sets another). The repository holds the format, the script and
   its tests — rejected: `.livingprocess/asks/` in each repository, because asks are messages to a person,
   not records the Clerk checks.
6. **The script is language-neutral.** It counts words split on whitespace and never translates. Tests,
   fixtures and skill text are English only (the owner's rule for repository content).
7. **The status board is reused, not rebuilt.** When the LivingAgent board exists, `ask-owner` tells the
   session to write one line with `board.py set --state needs_you --link <page.html>`; the board already
   has the `link` field and sorts `needs_you` first. No code change in LivingAgent — rejected: a new page
   that lists asks, because it would be a fourth page beside the board and the work map.
8. **"Could a script do this?" before each step.** `run-living-process` gets one rule: before each step,
   if the same action was done three or more times in this work, or is mechanical with a clear input and
   output, the session proposes a script (or a skill if it cannot be a script) to the owner as an ask of
   kind `other`, and does not create it until the owner agrees.
9. **Order of landing.** PR 139 (plan 55) and plan 57 both change `plugins/living-process/` (plugin
   version, README, `run-living-process/SKILL.md`). This plan is built only after both are merged, on a
   branch rebased on that `main`. The plugin's minor version goes up by one from whatever plan 57 leaves
   (expected 0.5.0 → 0.6.0).
10. **The format's words live in LivingProcess.** A short `spec/ask.md` in the LivingProcess repository
    states the three blocks, the limits and the kinds, in the same style as `spec/task-card.md`. It is
    design text, written by the planning session (not the coder) in its own small pull request before the
    build. The skill's own `references/ask-format.md` repeats the rules, because a skill may not link
    outside its plugin.
11. **The picture is optional and comes last.** Part B adds `--picture <steps.json>` to `html`: an
    isometric step-through picture (boxes, arrows, before/after steps) drawn from a small JSON file, shown
    in level 2, at most 7 nodes. It is for plans and new designs, never required for a card. Part B is
    built only if the owner keeps it (Open question 1) — rejected: a picture on every ask, because placing
    each picture is hand work and most asks are infrastructure where three blocks are enough.

## Scope

In:

- Part A: `plugins/living-process/skills/ask-owner/SKILL.md`, `references/ask-format.md`,
  `scripts/ask_page.py` (`lint`, `text`, `html`), `tests/test_living_process_ask.py`, one rule in
  `plugins/living-process/skills/run-living-process/SKILL.md` (Decision 8), the plugin's `skills` array,
  version, README, both `plugin.json` copies, `marketplace.json` entries, the root catalog row,
  `catalog.json` (rebuilt), and the new paths' mapping in `.github/verification/`.
- Part B (only if Open question 1 keeps it): `scripts/step_picture.py`, `--picture` on `html`, its tests.
- Before the build, in the LivingProcess repository: `spec/ask.md` (Decision 10).

Out:

- Which questions go to the owner and which the sessions decide alone (a proposed table is in Open
  question 2). The script does not enforce it.
- Any change to the task card, verdict, sheet, Clerk or gates.
- Any code in LivingAgent or LivingOS.
- Animated transitions between steps, automatic layout of pictures.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `plugins/living-process/skills/run-living-process/SKILL.md` | Change: add the rule of Decision 8 and a pointer to `ask-owner` where it asks the person |
| `plugins/living-process/.claude-plugin/plugin.json`, `.github/plugin/plugin.json` | Change: add `./skills/ask-owner/`, bump minor version |
| `shared/scripts/clerk.py` and its copies | Keep: not touched |
| LivingAgent `tools/board/board.py` (`set --link`, `needs_you` sorted first) | Keep: used as is |
| LivingProcess `spec/task-card.md` | Keep: style model for `spec/ask.md` |
| Mockup made in the project (T-57.2, three levels) and a 550-line picture prototype | Reference only: the coder writes new code from this plan; nothing is copied from outside sites |

## Tech stack and constraints

Default: stdlib-only Python 3.12+, `unittest`, English only, no network, no writes outside the working
folder and the `-o`/`--out` paths the user gives.

## Acceptance criteria

- [ ] `lint` accepts a valid ask and prints nothing — checked by `python3 -m unittest tests.test_living_process_ask.LintTests.test_valid_ask_passes`
- [ ] `lint` exits 1 and names the rule for: Problem over 40 words, Context over 40, a consequence over 25, one option, five options, `recommended` outside the options, an unknown `kind`, a missing block, level 1 over 150 words — checked by `python3 -m unittest tests.test_living_process_ask.LintTests.test_each_broken_rule_fails`
- [ ] `text` prints the three blocks and the recommendation in at most 15 lines, and refuses an ask that fails `lint` — checked by `python3 -m unittest tests.test_living_process_ask.TextTests`
- [ ] `html` writes one file with no `<script>`, no `http` source for images, fonts or styles, level 1 outside any `<details>`, levels 2 and 3 inside `<details>`, and HTML-escaped text (a `<b>` in the ask shows as text) — checked by `python3 -m unittest tests.test_living_process_ask.HtmlTests`
- [ ] Level 1 fits a 390 x 844 screen for the longest ask `lint` allows — checked by the verifier with a headless browser screenshot of `tests/fixtures/ask-longest.md` rendered by `html` (not part of CI)
- [ ] `run-living-process` states the rule of Decision 8, and `ask-owner` names the board command of Decision 7 — checked by `python3 -m unittest tests.test_living_process_ask.SkillTextTests`
- [ ] Part B only: a picture with 8 nodes or an edge to an unknown node exits 1; a valid picture adds level 2 without `<script>` — checked by `python3 -m unittest tests.test_living_process_ask.PictureTests`
- [ ] The repository's required checks pass — checked by `python3 tools/validate.py` and `python3 tests/test_living_process.py`, then the full list in `.github/verification/README.md`

## Risks

| Risk | How it is handled |
| --- | --- |
| Short blocks hide something the owner needed | `## Details` always links to the full plan or card; `lint` refuses an ask without a Problem or without options |
| Sessions keep posting long messages anyway | `ask-owner` says the chat message is the output of `text`, not free prose |
| Merge conflicts with PR 139 and plan 57 | Decision 9: build only after both merge, on a rebased branch |
| Word limits do not fit Vietnamese text well | Limits count whitespace-separated words in any language; Open question 3 if the owner finds them too tight |
| Picture work grows | Part B is optional, capped at 7 nodes, and built last |

## Open questions

1. Keep Part B (the picture)? Proposed: yes, only for plans and new designs, never for cards. Asked in the
   project thread; the build of Part B waits for the answer.
2. Which questions go to the owner? Proposed, not decided: ask the owner about plans and changes of
   direction, money, security or data-loss risk, and merges to `main`; sessions decide alone, and log, the
   cards inside an approved plan, fixes and new judging rounds after a hold, technical details and test
   design, and who does what in which order; after three holds on one card the session changes the
   approach instead of patching, and asks only if that changes the plan.
3. Are the word limits (40, 40, 25, 150) right? Proposed: start with them and adjust after a week of use.
