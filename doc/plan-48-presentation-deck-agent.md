# Plan 48 — A presentation-orchestrator agent that helps prepare a talk and its deck

Status: draft
Date: 2026-12-14
Branch: `feat/presentation-deck-agent`
Baseline: `main` at `6fef18b093c98f1e3568263b2d483640222ebddd`
Target: `plugins/presentation/`, `shared/`, `fixtures/22-company-template/`, `tests/`, `.github/workflows/validate.yml`
Coder: sonnet — new skill, a partial port of an outside skill's scripts and a first plugin agent; design details are left to the coder

## Goal

Support the user in preparing a whole presentation: agree what the talk must say, turn it into a story, build
the slides on the company template without breaking its look, check them, and get ready to present (speaker
notes, timing, likely questions). When this plan is done, the `presentation` plugin ships a skill,
`prepare-presentation`, that takes the user through that preparation in three steps, plus three plugin agents
that run the same skill in clean contexts: `presentation-orchestrator` coordinates, `presentation-planner`
(Opus) does the thinking of step 1, and `presentation-builder` (Sonnet) builds and validates. The agents assist
the presenter; they do not present. Both work on Claude Code and Copilot CLI.

Why it is needed: today the plugin has only `workflow-slides-blocks`, which draws a single process slide and
cannot plan or build a deck. The new skill calls it for the process slides of a deck.

## Decisions

1. **Home: a new skill and an agent in the existing `presentation` plugin** (user decision 2026-12-14) —
   rejected: a new repository or a new plugin, because the theme already exists here (CONTRIBUTING "Sizing a
   plugin") and `workflow-slides-blocks`, the eval runner and CI are reused as they are.
2. **Role and names: a preparation assistant** (user, 2026-12-14: "support to prepare a presentation") — skill
   `prepare-presentation`; agents `presentation-orchestrator` (coordinator), `presentation-planner` (step 1) and
   `presentation-builder` (steps 2–3) — rejected: `presentation` / `build-presentation`, because the agents
   support the presenter's preparation rather than being the presentation or only building slides.
3. **The logic lives in the skill; the agent files are thin wrappers** that preload the skill and say which
   steps they run — rejected: the logic in the agent files, because `tools/run_eval.py` grades skills, a user
   without agent support still needs the workflow, and one source of truth cannot drift.
4. **The skill's workflow is three steps, each ending in a file the next step reads** (user, 2026-12-14:
   "brainstorm and prepare content, implement slides, validate") — rejected: one continuous flow, because a
   step with a file contract can be rerun, reviewed and later driven by a pipeline. Each step can also run
   alone: step 2 when the user brings an approved outline, step 3 on any existing deck ("check my deck before I
   present").
   1. **Brainstorm and prepare content** → `talk-plan.md` (for the user) and `outline.json` (for step 2).
      - Brief, asked once, as a `TALK BRIEF` card like the scope card of `workflow-slides-blocks`: one-sentence
        message, audience, decision or action wanted from them, number of slides, talk length, template
        `.pptx`/`.potx` (or none), language; ask only for what the request does not give.
      - Brainstorm: 2–3 candidate key messages and story shapes (e.g. problem → solution → ask, situation →
        complication → resolution), the audience's likely objections; pick one with the user.
      - Outline: one idea per slide, each title a full-sentence takeaway (an "action title"), each slide tagged
        `title`, `text`, `two-column`, `workflow`, `chart-placeholder` or `closing`, body text within the limits
        of decision 5, minutes per slide adding up to the talk length, draft speaker notes, missing numbers as
        `[DATA NEEDED]`, and 3–5 likely audience questions with short answers.
      - **Gate: show the outline and wait for the user's OK before step 2**, unless the user already gave or
        approved an outline or said to build without asking.
   2. **Implement the slides** → `<name>-deck.pptx`.
      - On the template (decision 6): pick a source slide per outline slide, duplicate, drop the samples,
        `deck.py fill` from `outline.json`; without a template, `deck.py fill` with layouts.
      - Slides tagged `workflow` are built by following the `workflow-slides-blocks` skill on the built deck
        (that skill draws one process slide as icon blocks; it does not plan a deck).
      - Speaker notes from the outline go on every slide.
   3. **Validate** → `validation-report.md`, then the final reply.
      - Automatic: `deck.py check` clean; `check_pptx.py --original` prints `package OK` and no changed theme,
        master or layout part (decision 7); every outline slide present in order with its title; no template
        placeholder text left; every `[DATA NEEDED]` listed.
      - Visual: render with LibreOffice when present and look at every page; otherwise say it was not rendered.
      - A failure sends the deck back to step 2; after two failed rounds, stop and report what is still wrong.
      - Final reply in the user's language: output path, the outline as built with timing, assumptions,
        whether it was rendered, the likely audience questions (the rehearsal pack), and one question that
        challenges the story.
5. **Hard rules of the skill**: never write to the user's file (work on a copy, write `<name>-deck.pptx`); never
   invent numbers; keep the user's terms and acronyms; one message per slide, split instead of shrinking; body
   text never below 14 pt (titles 20 pt); at most 6 bullets and about 40 words of on-slide text per slide; a
   template is local and confidential — the skill never uploads it or sends it to a web service.
6. **The template step reuses the template workflow of the Anthropic `pptx` skill** (anthropics/skills,
   `skills/pptx`, Apache-2.0; user, 2026-12-14: "check which slide skill to use for templates"): pick a
   template slide per outline slide with `thumbnail.py` and `slide_text.py`, duplicate it with
   `add_slide.py`, drop unused sample slides from `<p:sldIdLst>`, remove orphans with `clean.py`, then fill
   the text. Duplicating the template's own designed slides keeps logos, decorations and spacing that a
   layout alone does not carry.
   - Ported, Python only, following the `port-skill` rules: `scripts/add_slide.py`, `scripts/clean.py`,
     `scripts/thumbnail.py`, `scripts/office/helpers/` (`__init__.py`, `pptx_slide.py`, `pptx_theme.py`, plus
     `pptx_chart.py` only if an import needs it), `scripts/office/soffice.py`, with the license text and change
     note in `plugins/presentation/THIRD_PARTY_NOTICES.md`.
   - Not ported: `apply_theme.js` and the `pptxgenjs` create path (Node.js; this repository allows Python
     scripts only), `scripts/office/validate.py` with its validators and XSD schemas (several thousand lines;
     `check_pptx.py` covers package checks here), and its `slide_text.py` (the plugin's own is kept, decision 8).
   - Rejected: a new script that only fills layout placeholders (the first draft of this plan), because it
     loses the template's designed sample slides; rejected: `theme-factory`, because it only picks colours and
     fonts and is meant for decks without a template.
   - The ported scripts need `defusedxml` and `lxml`: they join python-pptx and Pillow as the named
     file-format requirement (`.github/instructions/domain/scripts.instructions.md`, the plugin README, the
     skill's Requirements, and the `pip install` line in `.github/workflows/validate.yml`). No script installs
     anything.
7. **A small new script `scripts/deck.py` (python-pptx) fills and checks**:
   - `deck.py --check-deps`: same contract as `wfslides.py --check-deps`, for python-pptx, lxml, Pillow and
     defusedxml (exit 1 and the install command).
   - `deck.py fill <deck> <outline.json> --out <file>`: the step 1 file is the spec, `{"slides": [{"slide": n, "title": str,
     "body": [str|{"text": str, "level": int}], "right": [...] (two-column only), "notes": str, "kind": tag,
     "minutes": number}]}` (step 2 adds `slide` once it has picked the source slides); it writes into the
     placeholders of slide `n`, using `run.text` and keeping the first run's formatting, never `text_frame.text`.
     With no template it starts from `Presentation()` at 16:9 and a spec entry names `"layout"` instead of
     `"slide"`. A missing slide or layout exits 2 and lists what exists.
   - `deck.py check <file> [--outline outline.json]`: with `--outline`, warns `MISSING_SLIDE` and
     `TITLE_MISMATCH` against the outline; per slide, warns `OVERFLOW` (estimated text height exceeds the placeholder, measured
     with Pillow like `wfslides.fit()`), `TOO_MANY_BULLETS` (> 6), `TOO_SMALL` (< 14 pt body), `LEFTOVER`
     (template placeholder text such as lorem ipsum, `xxx`, "Click to add"), `NO_NOTES`; exit 1 on any warning,
     0 when clean.
   - **The template's theme always wins**: the skill never changes `ppt/theme/*.xml`, slide masters or layouts.
     Without a template it uses Office's default 16:9 deck and the palette defaults of `workflow-slides-blocks`.
8. **Shared scripts**: the plugin's `check_pptx.py` and `slide_text.py` move to `shared/scripts/pptx/` and are
   materialized into both skills with `tools/materialize.py` — rejected: a hand copy, because the two would drift.
   `workflow-slides-blocks` keeps the same paths and behavior. Add a `changed parts:` line to `check_pptx.py
   --original` that lists changed theme, master and layout parts, so decision 7's rule is checkable.
9. **Three agent files, in Anthropic's subagent format** (Claude Code docs, "Create custom subagents": Markdown
   with YAML frontmatter, then the system prompt; only `name` and `description` are required), also read by
   Copilot CLI as custom agents (user, 2026-12-14: "step 1 clearly needs a smart agent"):
   - `agents/presentation-orchestrator.agent.md` — the coordinator the user talks to. No `model` (session default).
     It delegates step 1 to the planner, shows the outline to the user and waits for the OK (the gate), then
     delegates steps 2–3 to the builder, and returns the rehearsal pack and the file path. When it runs as a
     subagent itself, it cannot wait for the user: it returns after step 1 with the outline, and is called again
     for steps 2–3.
   - `agents/presentation-planner.agent.md` — step 1 only (brainstorm, outline, notes, likely questions),
     `model: opus`: this is the reasoning-heavy step. Writes `talk-plan.md` and `outline.json`; builds nothing.
   - `agents/presentation-builder.agent.md` — steps 2–3 only, `model: sonnet`: mechanical work against a
     fixed `outline.json`, with the two-round validate loop.
   - Rejected: one agent on one model, because step 1 needs the strongest reasoning while steps 2–3 are
     mechanical and would cost several times more on Opus; rejected: Opus for all three agents, for the same
     cost reason.
   - Each file: `name`, `description` saying when to delegate, `skills: [prepare-presentation]` to preload the
     skill on Claude Code (the coder checks whether a plugin skill must be named
     `presentation:prepare-presentation` there); the body names which steps of the skill it runs (the fallback
     where `skills` is not read), the confidentiality rule for templates, and what it returns.
   - No `tools` lists (Copilot has no alias for the `Skill` tool, so a list could block skills there; the
     coordinator needs the Agent tool, which an omitted list keeps). `permissionMode`, `hooks` and `mcpServers`
     are ignored for plugin agents, so they are not used.
   - Paths: `plugins/presentation/agents/*.agent.md`; neither `plugin.json` gets an `agents` key — rejected: an
     `agents` key, because Claude Code wants a list of `.md` files and Copilot CLI wants directories, while this
     repository keeps both manifests identical. Both hosts scan `agents/` by default (Claude Code `*.md`,
     Copilot CLI `*.agent.md`).
   - The planner never uses web search or fetch on its own: the brief and template may be confidential; it asks
     the user first.
10. **Descriptions hand off both ways**: `prepare-presentation` fires on preparing a talk, a whole deck, a pitch,
    "help me prepare my presentation about X", and hands one process slide to `workflow-slides-blocks`;
    `workflow-slides-blocks`' "Not for a whole deck…" clause names `prepare-presentation` instead.
11. **Evals and fixture**: `evals/prepare-presentation/` with trigger cases (at least 4 fire, at least 4
    near-misses: one process slide, a typo fix in one slide, a data chart, Google Slides/Keynote, a Word report)
    and one behavior case on a new `fixtures/22-company-template/`: a fake company template (`template.pptx`,
    made with python-pptx: custom theme colours and fonts, 4 layouts, 3 designed sample slides with placeholder
    text; no real company content) and a `brief.md` with a given outline and one number missing. The prompt asks
    to build from the given outline, so no approval wait is needed. Graded in `fixtures/EXPECTED.md` and graders:
    theme/master/layout parts unchanged; sample slides used as sources and then dropped; every slide has an action
    title, at most 6 bullets and notes; `deck.py check` clean; the missing number written `[DATA NEEDED]`; likely
    audience questions in the reply; the original template untouched.
12. **Version**: `presentation` 0.1.4 → 0.2.0 (new skill and agent); README, root catalog row, marketplace
    entries, `catalog.json` and `CHANGELOG.md` updated in the same change.

## Scope

In:

- `plugins/presentation/skills/prepare-presentation/` (`SKILL.md`, `scripts/deck.py`, the ported scripts of
  decision 6, materialized `scripts/check_pptx.py` and `scripts/slide_text.py`, optional `references/` for story
  patterns and the template workflow)
- `plugins/presentation/agents/{presentation-orchestrator,presentation-planner,presentation-builder}.agent.md`,
  `plugins/presentation/THIRD_PARTY_NOTICES.md`
- `shared/scripts/pptx/check_pptx.py`, `shared/scripts/pptx/slide_text.py`, `shared/materialization.json`; the
  generated copies in `workflow-slides-blocks/scripts/`
- `plugins/presentation/skills/workflow-slides-blocks/SKILL.md` (description hand-off only)
- `plugins/presentation/evals/prepare-presentation/{cases,graders,expected}.json`
- `fixtures/22-company-template/` (`template.pptx`, `brief.md`, `README.md`; the script that made the template
  kept outside the fixture folder, e.g. `tests/data/make_fixture_22.py`), `fixtures/README.md`, `fixtures/EXPECTED.md`
- `tests/test_prepare_presentation.py`
- `plugins/presentation/README.md`, both `plugin.json`, both `marketplace.json`, root `README.md`, `catalog.json`,
  `CHANGELOG.md`, `.github/instructions/domain/scripts.instructions.md`, `.github/workflows/validate.yml` (add
  `defusedxml`); `tools/validate.py` only if it rejects or ignores `agents/` or the ported subfolders

Out:

- A Docker image and pipeline wiring (python-pptx + LibreOffice) — a later plan.
- Charts with real data, new images or icons on text slides, animations, Google Slides, Keynote.
- Creating decks with Node.js, the Anthropic XSD validator, porting `theme-factory`.
- Running the evals against a model (the user runs `tools/run_eval.py`; CI never calls a model).

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `plugins/presentation/skills/workflow-slides-blocks/SKILL.md` | Keep; change only the description's hand-off clause (decision 10) |
| `plugins/presentation/skills/workflow-slides-blocks/scripts/wfslides.py` | Keep; `deck.py` copies its `--check-deps` contract and text-measuring approach (no import across skills) |
| `.../workflow-slides-blocks/scripts/check_pptx.py`, `slide_text.py` | Move to `shared/scripts/pptx/`, materialize back (decision 8) |
| anthropics/skills `skills/pptx/scripts/` (outside source, Apache-2.0) | Port the files named in decision 6 only |
| `plugins/presentation/.claude-plugin/plugin.json`, `.github/plugin/plugin.json` | Add `"./skills/prepare-presentation/"`, bump to 0.2.0, update description; no `agents` key |
| `plugins/presentation/evals/workflow-slides-blocks/` | Keep; its "whole pitch deck" near-miss stays a near-miss for that skill |
| `tests/test_workflow_slides.py` | Keep passing unchanged |
| `.github/workflows/validate.yml` | Add `defusedxml` to the python-pptx/Pillow install step |

## Tech stack and constraints

Default (AGENTS.md, CONTRIBUTING.md, `.github/instructions/`), with one deviation: the named file-format
requirement grows from python-pptx and Pillow to python-pptx, lxml, Pillow and defusedxml (decision 6), for the
ported template scripts. Tests are standard-library scripts with no test framework, in the style of
`tests/test_workflow_slides.py`. `SKILL.md` under 500 lines; it never links outside the plugin folder.

## Acceptance criteria

- [ ] The repository's checks pass — `python3 tools/validate.py`, `python3 tools/materialize.py --check`,
      `python3 tools/check_eval_definitions.py`, `python3 tools/build_catalog.py --check`, and every
      `tests/test_*.py`, as listed in `.github/skills/skills-verification-kit/SKILL.md`
- [ ] The template path keeps the look — `python3 tests/test_prepare_presentation.py` duplicates two sample
      slides of `fixtures/22-company-template/template.pptx` with `add_slide.py`, drops the samples, runs
      `clean.py` and `deck.py fill`, and asserts: `check_pptx.py --original` prints `package OK` and no changed
      theme, master or layout part; only the new slides remain; `deck.py check` exits 0
- [ ] No-template path works — same test, `deck.py fill` with `"layout"` entries on a fresh deck gives a 16:9
      file that passes `check_pptx.py`
- [ ] Failure: overflow is caught — a slide with 10 long bullets makes `deck.py check` exit 1 with `OVERFLOW`
      and `TOO_MANY_BULLETS`; leftover "Lorem ipsum" gives `LEFTOVER`
- [ ] Failure: an unknown slide number or layout name makes `deck.py fill` exit 2 and list what exists
- [ ] Failure: without python-pptx, `deck.py --check-deps` exits 1 and prints the install command (tested like
      `test_workflow_slides.py` does)
- [ ] Vietnamese text with diacritics fills and checks without error
- [ ] Step 3 catches a missing slide — the same test removes one slide that `outline.json` lists, and the
      check the skill names for "every outline slide present" (a `deck.py check --outline outline.json` option)
      exits 1 naming that slide
- [ ] `SKILL.md` names the three steps, the file each one writes (`talk-plan.md`, `outline.json`,
      `<name>-deck.pptx`, `validation-report.md`), the gate after step 1 and the two-round limit in step 3
- [ ] `tests/test_workflow_slides.py` passes unchanged after the scripts move
- [ ] The three agents load — `claude plugin validate plugins/presentation` passes if the `claude` CLI is present;
      otherwise the coder reports it as not run
- [ ] `THIRD_PARTY_NOTICES.md` carries the Apache-2.0 text and names the ported files and the source commit;
      the ported files carry no other link or name of the source
- [ ] `fixtures/22-company-template/` contains no real company name, logo or content

## Risks

| Risk | How it is handled |
| --- | --- |
| A real company (Bosch) template reaches a cloud service | Fixture is fake (decision 11); hard rule in the skill and agent (decisions 5, 9); the README says to run with a real template only locally |
| Copilot CLI or Claude Code does not pick up the `agents/*.agent.md` files, or Claude Code does not resolve `skills: [prepare-presentation]` | `claude plugin validate` criterion; the body tells the agent to follow the skill anyway; Copilot loading is checked by the user on Windows (open question 1) |
| Ported scripts depend on more of the source than listed (imports) | The coder ports what the imports need and lists every file in `THIRD_PARTY_NOTICES.md`; nothing Node.js |
| Overflow estimate differs from PowerPoint (fonts missing on the renderer) | Measure with available fonts, keep about 10 % slack like `wfslides.py`, and tell the user to check in PowerPoint |
| Moving `check_pptx.py`/`slide_text.py` breaks `workflow-slides-blocks` | Same destination paths; `tests/test_workflow_slides.py` must pass unchanged |
| Approval wait in step 2 makes the behavior eval hang | The behavior prompt gives the outline and says to build (decision 11) |

## Open questions

1. Does Copilot CLI on the user's Windows machine list the three agents after
   `copilot plugin install presentation@eurus-labs`, and does it accept `model: opus` / `model: sonnet` (Copilot
   names models differently)? The coder cannot test it here; the user checks after merge. If Copilot rejects
   the aliases, a follow-up drops `model` on Copilot's side or uses its model names.
