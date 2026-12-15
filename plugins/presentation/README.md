# presentation

Help a presenter prepare a whole talk: agree what it must say, turn it into a story, build the slides on the
company template without breaking its look, check them, and get ready to present (speaker notes, timing, the
questions the audience may ask). The plugin also draws single workflow slides as visual blocks. Its agents
assist the presenter; they do not present.

## Install

```bash
copilot plugin marketplace add eurus-labs/Skills
copilot plugin install presentation@eurus-labs
```

## Skills

The four steps each end in a file the next step reads, and each skill works alone.

| Step | Skill | Reads | Writes |
| ---- | ----- | ----- | ------ |
| 1. Brainstorm and prepare content | **`plan-presentation`** | your request, notes, files, the template (layouts only) | `talk-plan.md`, `outline.json` |
| 2. Implement the slides | **`build-deck`** | `outline.json`, the template | `<name>-deck.pptx` |
| 3. Verify: is the deck built right? | **`verify-deck`** | the deck, optionally `outline.json` and the template | `verify-report.md` |
| 4. Validate: is it the right talk? | **`validate-presentation`** | `talk-plan.md`, the deck, `verify-report.md` | `validation-report.md`, `qa-prep.md` |

- **`plan-presentation`** — fixes the talk's one message, audience, ask and length on a brief, brainstorms
  storylines and the audience's likely objections, and writes the outline: one idea per slide, a full-sentence
  title, minutes, draft speaker notes, `[DATA NEEDED]` for missing numbers. It builds no slides. Fires on "help
  me prepare my presentation", "plan my talk", "give me a storyline".
- **`build-deck`** — builds the slides from `outline.json`. On a template it duplicates the template's own
  designed slides (so logos, decoration and spacing stay), drops the samples and fills the text and notes; its
  theme, masters and layouts are never changed. Without a template it fills Office's default 16:9 layouts.
  Fires on "build the deck from this outline", "put this outline on our template".
- **`verify-deck`** — checks the deck mostly by script: text overflow, bullet and word limits, font size,
  leftover template text, missing notes, a changed theme, and slides missing or out of order against the
  outline; it also renders the slides when LibreOffice is present. It never edits the deck. Fires on "check my
  deck before I present".
- **`validate-presentation`** — reads the deck as its audience would: does every slide serve the message, does
  the story flow, is each claim backed by a number, is the ask clear. It also writes 8–12 likely questions with
  suggested answers, the hardest marked. Fires on "will this talk work for my audience", "what questions will
  they ask".
- **`workflow-slides-blocks`** — rebuilds one slide, or makes a new one, as 1–4 framed blocks of icon +
  short-label nodes joined by arrows, in 2–3 colours taken from your deck's theme when it has one. It starts
  with a **scope card**, moves sentences to the speaker notes, writes `[DATA NEEDED]` for numbers nobody gave,
  checks the layout for wrapped, overflowing, crossing and overlapping text, validates the saved file and
  renders the slide when LibreOffice is available. Fires on "refine this slide", "redraw this slide", "make a
  workflow slide". `build-deck` calls it for the slides of a deck tagged `workflow`.

## Agents

Agents run the skills in order, on the model each step needs.

The `model` line of each agent (`opus` or `sonnet`) is read by Claude Code only. Copilot CLI uses model ids such
as `claude-opus-5.5` and does not recognise these aliases, so on Copilot CLI the `model` line is not honoured and
every agent runs on the session model.

- **`presentation-orchestrator`** — the agent you talk to. It delegates step 1 to the planner, shows you the
  outline and waits for your OK, delegates steps 2 and 3 to the builder and step 4 to the reviewer, and returns
  the deck path, the verify and validation results, and `qa-prep.md` with the timing.
- **`presentation-planner`** (Opus) — step 1. It builds nothing and never searches the web on its own.
- **`presentation-builder`** (Sonnet) — steps 2 and 3, and `workflow-slides-blocks`: mechanical work against a
  fixed outline. It fixes what the verify report lists and checks again; after two failed rounds it stops.
- **`presentation-reviewer`** (Opus) — step 4. It reviews and never edits the deck or the outline; it is not
  the planner, so the talk is checked by fresh eyes.

| You ask for | Use |
| ----------- | --- |
| The whole talk, from notes to Q&A | `presentation-orchestrator` |
| A storyline and an outline | `plan-presentation` (`presentation-planner`) |
| Slides from an outline, on your template | `build-deck` (`presentation-builder`) |
| A check of a finished deck | `verify-deck` (`presentation-builder`) |
| A review for the audience, and the Q&A | `validate-presentation` (`presentation-reviewer`) |
| One process, workflow, before/after or operating-model slide | `workflow-slides-blocks` |
| Documentation of a codebase | `document-codebase`, in the `docs` plugin |

## Requirements

- **Required:** Python 3.12+ with **`python-pptx`**, **`Pillow`** and **`defusedxml`** (`lxml` is installed with
  python-pptx): `python3 -m pip install python-pptx Pillow defusedxml`. Each skill checks for them first and
  stops with that command if they are missing. **Nothing here installs anything.**
- **Optional:** LibreOffice (`soffice`) and Poppler (`pdftoppm`), to render slides and look at them. Without
  them, a skill says the deck was not rendered.

## Evals

`evals/<skill>/` holds the evals as JSON (`cases.json`, `graders.json` and `expected.json` per skill, and
`evals/_plugin/` for cases no single skill owns), run and graded by `tools/run_eval.py`:

- **Trigger cases:** for each of the four new skills, three requests it must fire on and eight near-misses it
  must stay quiet on (the three sibling steps, `workflow-slides-blocks`, a data chart, Google Slides, Keynote
  and a Word report). `workflow-slides-blocks` keeps its own four and five.
- **Behavior cases:**
  - `build-deck`, on `fixtures/22-company-template`: five slides from three designed samples, with the theme,
    masters and layouts unchanged and the template untouched.
  - `verify-deck`, on `fixtures/23-flawed-deck`: four planted build faults, each reported with its slide.
  - `plan-presentation`: a brief with a length and an audience and no template; action titles, minutes that add
    up, a missing number marked, no slides built.
  - `validate-presentation`, on `fixtures/23-flawed-deck`: four planted content issues, and a Q&A that includes
    the cost question and invents no number.
  - `workflow-slides-blocks`, on `fixtures/09`: one wordy slide becomes a visual flow.

Run from the repository root, on Claude Code or Copilot CLI:

```bash
python3 tools/run_eval.py plugins/presentation --host claude --tag trigger --arms with --max-cost-usd 3
python3 tools/run_eval.py plugins/presentation --host claude --tag behavior --max-cost-usd 5
```

[`doc/running-evals.md`](../../doc/running-evals.md#running-the-evals-run_evalpy) has the details. The
behavior cases need the packages above where the eval runs. The graders state what is planted, so like
`fixtures/EXPECTED.md` they are an answer key: keep this directory out of a fixture demo session. Agents are not
graded yet; they are tested through the skills they use.

## Notes

- **Confidential material:** a company template and a brief may be confidential. Everything runs on your
  machine: no skill uploads a template or a deck, or sends them to a web service, and the planner and reviewer
  do not search the web on their own. Run with a real template only locally.
- **Side effects:** no skill writes to your file. They write copies, reports (`talk-plan.md`, `outline.json`,
  `<name>-deck.pptx`, `verify-report.md`, `validation-report.md`, `qa-prep.md`), build scripts and renders in
  the working folder or the path you name. No network access. Rendering runs LibreOffice, which may write its
  profile to a temporary folder.
- **Bundled scripts:** the scripts that write or read the deck's structure (`wfslides.py`, `fill_deck.py`,
  `check_deck.py`, and the template scripts `add_slide.py`, `clean.py`, `thumbnail.py`) require python-pptx,
  Pillow and defusedxml where noted above. This is the repository's one named exception to standard-library-only
  scripts, for an output format the standard library cannot write. `slide_text.py` and `check_pptx.py` use the
  standard library only. The template scripts are adapted from third-party work under the Apache License 2.0;
  see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
- **Icons:** `workflow-slides-blocks` uses your or your team's outlined PNG icon set when you point to one.
  Otherwise it uses outline icons drawn as native PowerPoint shapes, which you can edit like any other shape.
- **Fonts:** a render and the overflow estimate use the fonts installed where they run. If your deck's font is
  missing there, the result is approximate; check a flagged slide in PowerPoint.
- **Agents:** the agent files use the format Claude Code and Copilot CLI share (`name`, `description`, `model`,
  `skills`). On a host that cannot start agents, run the four skills in order; each names the next.
