# Plan 48 — A presentation agent that plans and builds a whole deck

Status: draft
Date: 2026-12-14
Branch: `feat/presentation-deck-agent`
Baseline: `main` at `6fef18b093c98f1e3568263b2d483640222ebddd`
Target: `plugins/presentation/`, `shared/`, `fixtures/22-company-template/`, `tests/`
Coder: sonnet — new skill, new python-pptx script and a first plugin agent; design details are left to the coder

## Goal

The `presentation` plugin can only rebuild one process slide (`workflow-slides-blocks`). Users also need help
with a whole deck: agree what the talk must say, turn it into a story, and build it on the company template
without breaking the theme. When this plan is done, the plugin ships a new skill, `build-presentation`, that
does this end to end and calls `workflow-slides-blocks` for process slides, plus a plugin agent,
`presentation`, that runs the same skill in its own clean context. Both work on Claude Code and Copilot CLI.

## Decisions

1. **Home: a new skill and an agent in the existing `presentation` plugin** (user decision 2026-12-14) —
   rejected: a new repository or a new plugin, because the theme already exists here (CONTRIBUTING "Sizing a
   plugin") and `workflow-slides-blocks`, the eval runner and CI are reused as they are.
2. **The storytelling logic lives in the skill `build-presentation`; the agent file is a thin wrapper** that
   says "you are a presentation agent; use the build-presentation skill for every request" — rejected: the
   logic in the agent file, because `tools/run_eval.py` grades skills, a user without agent support still
   needs the workflow, and one source of truth cannot drift.
3. **The skill's workflow, in order** (the deliverable of the skill):
   1. **Deck brief, asked once**: one-sentence message, audience, number of slides, talk length, template
      `.pptx`/`.potx` (or none), language. Shown as a `DECK BRIEF` card like the scope card of
      `workflow-slides-blocks`; ask only for what the request does not give.
   2. **Story outline**: one idea per slide, each title a full-sentence takeaway (an "action title"), each slide
      tagged `title`, `text`, `two-column`, `workflow`, `chart-placeholder` or `closing`. Show the outline and
      **wait for the user's OK before building**, unless the user already gave or approved an outline or said
      to build without asking.
   3. **Build** with `scripts/deck.py` (decision 5) on the template's own layouts. Every slide tagged `workflow`
      is built by following the `workflow-slides-blocks` skill on the built deck.
   4. **Speaker notes** on every slide: the sentences that do not fit on the slide go there.
   5. **Checks**: `deck.py check` clean, `check_pptx.py` prints `package OK`, theme unchanged (decision 6), no
      invented number (`[DATA NEEDED]`), then render with LibreOffice when present and look at every page.
   6. **Report** in the user's language: output path, the outline as built, assumptions, whether it was
      rendered, and one question that challenges the story.
4. **Hard rules of the skill**: never write to the user's file (work on a copy, write `<name>-deck.pptx`); never
   invent numbers; keep the user's terms and acronyms; one message per slide, split instead of shrinking; body
   text never below 14 pt (titles 20 pt); max 6 bullets and about 40 words of on-slide text per slide; a
   template is local and confidential — the skill never uploads it or sends it to a web service.
5. **A new script `scripts/deck.py` (python-pptx) builds text slides from a JSON spec** — rejected: porting the
   Anthropic `pptx` skill (Apache-2.0), because it creates decks with Node.js `pptxgenjs` and this repository
   allows only Python scripts (python-pptx is the named exception); rejected: drawing text slides with
   `wfslides.py`'s `Canvas`, because a text slide must use the template's placeholders to keep its look.
   - `deck.py --check-deps`: same contract as `wfslides.py --check-deps` (exit 1 and the install command).
   - `deck.py layouts <template>`: prints each layout's index, name and placeholders (idx, type), so the agent
     maps `title`/`text`/… to real layouts instead of guessing.
   - `deck.py build <spec.json> --out <file>`: spec = `{"template": path|null, "keep_existing": bool,
     "slides": [{"layout": name|index, "title": str, "body": [str|{"text": str, "level": int}],
     "right": [...] (two-column only), "notes": str}]}`. From a `.potx` or with `keep_existing: false` the
     template's sample slides are dropped; with an existing deck and `keep_existing: true` new slides are
     appended and old ones stay byte-identical. No template: `Presentation()` at 16:9. Text is written with
     `run.text` into placeholders, never `text_frame.text`, so the template's formatting stays. An unknown
     layout exits 2 and lists the layouts.
   - `deck.py check <file>`: per slide, warns `OVERFLOW` (estimated text height exceeds the placeholder, using
     the same Pillow font measuring approach as `wfslides.fit()`), `TOO_MANY_BULLETS` (> 6), `TOO_SMALL`
     (< 14 pt body), `EMPTY_PLACEHOLDER`, `NO_NOTES`; exit 1 on any warning, 0 when clean.
6. **The template's theme always wins.** The skill never changes `ppt/theme/*.xml`, slide masters or layouts;
   `check_pptx.py --original <template>` is used to show those parts are unchanged. Without a template the
   skill uses Office's default 16:9 deck and the palette defaults of `workflow-slides-blocks` — rejected:
   depending on the Anthropic `theme-factory` skill, because a plugin installs standalone and may not reference
   a skill outside this marketplace; porting it is a separate decision.
7. **Shared scripts**: `check_pptx.py` and `slide_text.py` move to `shared/scripts/pptx/` and are materialized
   into both skills with `tools/materialize.py` — rejected: a hand copy, because the two would drift.
   `workflow-slides-blocks` keeps the same paths and behavior. If `check_pptx.py` lacks a way to compare
   theme/master/layout parts, add it there (e.g. `changed parts:` beside `changed slides:`).
8. **The agent file is `plugins/presentation/agents/presentation.agent.md`, and neither `plugin.json` gets an
   `agents` key** — rejected: an `agents` key, because Claude Code wants a list of `.md` files and Copilot CLI
   wants directories, while this repository keeps both manifests identical. Both hosts scan `agents/` by
   default (Claude Code: `*.md`; Copilot CLI: `*.agent.md`). Frontmatter: `name: presentation` and
   `description` only — no `tools` list (Copilot has no alias for the `Skill` tool, so a list could block skills)
   and no `model` (model names differ between hosts; both inherit the session's).
9. **Descriptions hand off both ways**: `build-presentation` fires on a whole deck, talk, pitch or "make slides
   for my presentation about X", and hands one process slide to `workflow-slides-blocks`;
   `workflow-slides-blocks`' "Not for a whole deck…" clause names `build-presentation` instead.
10. **Evals and fixture**: `evals/build-presentation/` with trigger cases (at least 4 fire, at least 4
    near-misses: one process slide, a typo fix in one slide, a data chart, Google Slides/Keynote, a Word
    report) and one behavior case on a new `fixtures/22-company-template/` — a fake company template
    (`template.pptx`, made with python-pptx: custom theme colours and fonts, 4 layouts, 1 sample slide; no real
    company content) and a `brief.md` with a given outline and one number missing. The prompt asks to build
    from the given outline, so no approval wait is needed. Graded in `fixtures/EXPECTED.md` and graders:
    theme/master/layout parts unchanged; the template's sample slide dropped; every slide has an action title,
    ≤ 6 bullets and notes; `deck.py check` clean; the missing number written `[DATA NEEDED]`; the original
    template untouched.
11. **Version**: `presentation` 0.1.4 → 0.2.0 (new skill and agent); README, root catalog row,
    marketplace entries, `catalog.json` and `CHANGELOG.md` updated in the same change.

## Scope

In:

- `plugins/presentation/skills/build-presentation/` (`SKILL.md`, `scripts/deck.py`, materialized
  `scripts/check_pptx.py`, `scripts/slide_text.py`, optional `references/` for layout mapping and story patterns)
- `plugins/presentation/agents/presentation.agent.md`
- `shared/scripts/pptx/check_pptx.py`, `shared/scripts/pptx/slide_text.py`, `shared/materialization.json`; the
  generated copies in `workflow-slides-blocks/scripts/`
- `plugins/presentation/skills/workflow-slides-blocks/SKILL.md` (description hand-off only)
- `plugins/presentation/evals/build-presentation/{cases,graders,expected}.json`, and the `_plugin` cases if one
  of them must change
- `fixtures/22-company-template/` (`template.pptx`, `brief.md`, `README.md`, and the script that made the
  template, kept outside the fixture folder, e.g. `tests/data/make_fixture_22.py`), `fixtures/README.md`,
  `fixtures/EXPECTED.md`
- `tests/test_build_presentation.py`
- `plugins/presentation/README.md`, both `plugin.json`, both `marketplace.json`, root `README.md`, `catalog.json`,
  `CHANGELOG.md`; `tools/validate.py` only if it rejects or ignores `agents/` (decision 8)

Out:

- A Docker image and pipeline wiring (python-pptx + LibreOffice) — a later plan.
- Charts with real data, images or icons on text slides, animations, Google Slides, Keynote.
- Porting `theme-factory` or the Anthropic `pptx` skill.
- Running the evals against a model (the user runs `tools/run_eval.py`; CI never calls a model).

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `plugins/presentation/skills/workflow-slides-blocks/SKILL.md` | Keep; change only the description's hand-off clause (decision 9) |
| `plugins/presentation/skills/workflow-slides-blocks/scripts/wfslides.py` | Keep; `deck.py` reuses its `--check-deps` contract and text-measuring approach (copy the code it needs, do not import across skills) |
| `.../workflow-slides-blocks/scripts/check_pptx.py`, `slide_text.py` | Move to `shared/scripts/pptx/`, materialize back (decision 7) |
| `plugins/presentation/.claude-plugin/plugin.json`, `.github/plugin/plugin.json` | Add `"./skills/build-presentation/"`, bump to 0.2.0, update description; no `agents` key |
| `plugins/presentation/evals/workflow-slides-blocks/` | Keep; its "whole pitch deck" near-miss stays a near-miss for that skill |
| `tests/test_workflow_slides.py` | Keep passing unchanged |
| `.github/workflows/validate.yml` | Keep; it already installs python-pptx and Pillow |

## Tech stack and constraints

Default (AGENTS.md, CONTRIBUTING.md, `.github/instructions/`). `deck.py` requires python-pptx and Pillow under the
same named exception as `wfslides.py` and never installs them. Tests are standard-library scripts with no test framework, in the style
of `tests/test_workflow_slides.py`. `SKILL.md` under 500 lines; it never links outside the plugin folder.

## Acceptance criteria

- [ ] The repository's checks pass — `python3 tools/validate.py`, `python3 tools/materialize.py --check`,
      `python3 tools/check_eval_definitions.py`, `python3 tools/build_catalog.py --check`, and every
      `tests/test_*.py`, as listed in `.github/skills/skills-verification-kit/SKILL.md`
- [ ] Building the fixture keeps the theme — `python3 tests/test_build_presentation.py` builds
      `fixtures/22-company-template/template.pptx` from a test spec and asserts: `check_pptx.py` prints
      `package OK`; theme, master and layout parts are byte-identical to the template; the sample slide is gone;
      `deck.py check` exits 0
- [ ] Appending keeps old slides — same test, `keep_existing: true` on `fixtures/09-wordy-process-slide/deck.pptx`:
      the three old slides are unchanged per `check_pptx.py --original`
- [ ] Failure: overflow is caught — a spec slide with 10 long bullets makes `deck.py check` exit 1 with
      `OVERFLOW` and `TOO_MANY_BULLETS`
- [ ] Failure: an unknown layout name makes `deck.py build` exit 2 and print the template's layouts
- [ ] Failure: without python-pptx, `deck.py --check-deps` exits 1 and prints
      `python3 -m pip install python-pptx Pillow` (tested like `test_workflow_slides.py` does)
- [ ] `tests/test_workflow_slides.py` passes unchanged after the scripts move
- [ ] The agent loads — `claude plugin validate plugins/presentation` passes if the `claude` CLI is present;
      otherwise the coder reports it as not run
- [ ] `fixtures/22-company-template/` contains no real company name, logo or content

## Risks

| Risk | How it is handled |
| --- | --- |
| A real company (Bosch) template reaches a cloud service | Fixture is fake (decision 10); hard rule in the skill (decision 4); the README says to run with a real template only locally |
| Copilot CLI or Claude Code does not pick up `agents/presentation.agent.md` | Acceptance criterion with `claude plugin validate`; Copilot loading is checked by the user on Windows (open question 1) |
| Overflow estimate differs from PowerPoint (fonts missing on the renderer) | Measure with available fonts, keep about 10 % slack like `wfslides.py`, and tell the user to check in PowerPoint |
| Vietnamese text with diacritics measures wider or renders with a fallback font | A test slide in the spec uses Vietnamese text; the check must not crash on non-ASCII |
| Moving `check_pptx.py`/`slide_text.py` breaks `workflow-slides-blocks` | Same destination paths; `tests/test_workflow_slides.py` must pass unchanged |
| Approval wait in step 2 makes the behavior eval hang | The behavior prompt gives the outline and says to build (decision 10) |

## Open questions

1. Does Copilot CLI on the user's Windows machine list the `presentation` agent after
   `copilot plugin install presentation@eurus-labs`? The coder cannot test it here; the user checks after merge.
2. Should the agent pin a model (e.g. Sonnet on Claude Code)? Decision 8 inherits the session's model until the
   user says otherwise.
