# Plan 48 — Plugin agents, and a presentation team that helps prepare a talk

Status: implemented
Date: 2026-12-14
Branch: `feat/presentation-deck-agent`
Baseline: `main` at `6fef18b093c98f1e3568263b2d483640222ebddd`
Target: `CONTRIBUTING.md`, `AGENTS.md`, `.github/instructions/`, `plugins/_template/`, `tools/validate.py`, `plugins/presentation/`, `shared/`, `fixtures/22-company-template/`, `fixtures/23-flawed-deck/`, `tests/`, `.github/workflows/validate.yml`
Coder: sonnet — a new component type with a template and checks, four new skills, a partial port of an outside skill's scripts and the first plugin agents; design details are left to the coder

## Goal

Two outcomes, in this order:

1. **Agents become a standard part of a plugin** (user, 2026-12-14: "each plugin now holds not only skills and
   tools but agents too, and agents need a template"). A plugin may ship `agents/` next to `skills/`;
   CONTRIBUTING defines what an agent file is, `plugins/_template/` has an agent template, and
   `tools/validate.py` checks agents as it checks skills.
2. **The `presentation` plugin supports the user in preparing a whole presentation**: agree what the talk must
   say, turn it into a story, build the slides on the company template without breaking its look, check them,
   and get ready to present (speaker notes, timing, the questions the audience may ask). It ships four skills,
   one per step — `plan-presentation` (brainstorm and prepare content), `build-deck` (implement the slides),
   `verify-deck` (verify the deck is built right) and `validate-presentation` (validate it is the right talk for
   the audience, and prepare the Q&A) — and four agents that use them: `presentation-orchestrator` coordinates,
   `presentation-planner` (Opus) runs step 1, `presentation-builder` (Sonnet) runs steps 2 and 3, and
   `presentation-reviewer` (Opus) runs step 4. The agents assist the presenter; they do not present. Everything works on Claude Code and Copilot CLI.

Why it is needed: no plugin ships an agent yet and the repository has no rule for one; and the `presentation`
plugin has only `workflow-slides-blocks`, which draws a single process slide and cannot plan, build or check a
deck. `build-deck` calls it for the process slides of a deck.

## Decisions

### Part A — agents as a plugin component

1. **One agent = one file `plugins/<plugin>/agents/<name>.agent.md`; plugins keep no `agents` key in
   `plugin.json`** — rejected: an `agents` key, because Claude Code wants a list of `.md` files and Copilot CLI
   wants directories, while this repository keeps both manifests identical. Both hosts scan `agents/` by
   default (Claude Code `*.md`, Copilot CLI `*.agent.md`), so the `.agent.md` suffix serves both.
2. **The agent file format follows Anthropic's subagent format** (Claude Code docs, "Create custom subagents":
   YAML frontmatter, then the system prompt in Markdown), limited to keys both hosts read or safely ignore:
   - Required: `name` (kebab-case, equals the file name without `.agent.md`), `description` (when to delegate
     to it, written like a skill description: what it does, the phrases that should route to it, and which
     sibling agent or skill to use instead).
   - Optional: `model` (`opus`, `sonnet`, `haiku` or omitted for the session default; the reason goes in the
     body), `skills` (skills of the same plugin to preload; each must exist in the plugin).
   - Not allowed: `tools` (Copilot has no alias for the `Skill` tool, so a list can block skills there; an
     omitted list keeps all tools, the `Agent` tool included), `permissionMode`, `hooks`, `mcpServers` (ignored
     for plugin agents on Claude Code), and any other key, until a later decision allows it.
   - This is a named exception to the repo-layout rule "nothing here may use syntax specific to one vendor":
     agents have no open standard, so the format is the common subset of Claude Code and Copilot CLI; the
     exception is written into `.github/instructions/project/repo-layout.instructions.md`.
3. **The agent template `plugins/_template/agents/example-agent.agent.md`**, with the same comment style as
   `plugins/_template/skills/example-skill/SKILL.md` (comments the author deletes). Body sections:
   - `# <Agent title>` and one paragraph: the role, and what it never does.
   - `## Skills it uses` — each skill by name, and which steps of it.
   - `## How it works` — numbered steps, including where it stops for the user and what it delegates.
   - `## What it returns` — the files it writes and the summary it gives the caller.
   - `## Rules` — the rules the agent would break without being told (confidential input, never write to the
     user's file, never invent numbers, and so on).
   - `## When not to use this agent` — the requests that belong to a sibling agent or skill.
   Rejected: no template, because every agent would invent its own shape and `validate.py` could not check one.
4. **The logic stays in skills; agents are thin** — an agent names the skills and the order, and holds only
   what a skill cannot: delegation, the user gate, the choice of model. Rejected: logic in agent files, because
   `tools/run_eval.py` grades skills, users without agent support still need the workflow, and one source of
   truth cannot drift. This rule goes into CONTRIBUTING.
5. **CONTRIBUTING gets an "Anatomy of an agent" section** (the plugin tree shows `agents/`; the format of
   decision 2; the thin-agent rule of decision 4; a size budget of about 150 lines per agent file; a plugin may
   have zero or more agents). AGENTS.md "This Repository" and `repo-layout.instructions.md` mention `agents/`
   and the template. The plugin README lists its agents in an "Agents" section beside "Skills"; the root
   `README.md` catalog row names a plugin's agents after its skills.
6. **`tools/validate.py` checks agents**: every `plugins/*/agents/*` file ends in `.agent.md`; frontmatter
   parses; `name` equals the file stem and is kebab-case; `description` is present; no key outside decision 2;
   `model`, when present, is `opus`, `sonnet` or `haiku`; every `skills` entry exists in the same plugin; the
   body has the template's required headings; the file stays under the budget; no `plugin.json` has an
   `agents` key; links stay inside the plugin. `_template/` is checked as the scaffold it is. Tests in
   `tests/test_validate_agents.py` (or the existing validate test file, if there is one) cover a passing agent
   and each failure.
7. **Out of Part A**: `catalog.json`, the public site and the eval runner do not show or grade agents yet — a
   later plan. Agents are tested through the skills they use.

### Part B — the presentation team

8. **Home: the existing `presentation` plugin** (user decision 2026-12-14) — rejected: a new repository or a
   new plugin, because the theme already exists here (CONTRIBUTING "Sizing a plugin") and
   `workflow-slides-blocks`, the eval runner and CI are reused as they are.
9. **Four steps, each its own skill, each ending in a file the next step reads** (user, 2026-12-14:
   "brainstorm and prepare content, implement slides, validate"; "I don't think it ships one skill"; "verify
   before validate, and prepare the questions that may come up") — rejected: one skill holding all steps,
   because each step is useful alone (plan a talk without slides, build from an outline the user already has,
   check any deck before presenting, prepare Q&A for a finished deck), is graded on its own, and matches the
   agent split of decision 15. **Verify** asks "is the deck built right?" (against the outline, the template
   and the slide rules, mostly by script); **validate** asks "is it the right talk for this audience?" (against
   the brief, by judgment) — rejected: one check step, because the two need different evidence and different
   models.

   | Step | Skill | Reads | Writes |
   | --- | --- | --- | --- |
   | 1. Brainstorm and prepare content | `plan-presentation` | the user's request, notes, files, template (layouts only) | `talk-plan.md`, `outline.json` |
   | 2. Implement the slides | `build-deck` | `outline.json`, template | `<name>-deck.pptx` |
   | 3. Verify | `verify-deck` | the deck, optionally `outline.json` and the template | `verify-report.md` |
   | 4. Validate and prepare Q&A | `validate-presentation` | `talk-plan.md`, the deck, `verify-report.md` | `validation-report.md`, `qa-prep.md` |

   Each `SKILL.md` names its input and output files and the skill that usually comes next, so the chain also
   works without the agents.
10. **What each skill does**:
    - **`plan-presentation`** (step 1):
      - Brief, asked once, as a `TALK BRIEF` card like the scope card of `workflow-slides-blocks`: one-sentence
        message, audience, decision or action wanted from them, number of slides, talk length, template
        `.pptx`/`.potx` (or none), language; ask only for what the request does not give.
      - Brainstorm: 2–3 candidate key messages and story shapes (e.g. problem → solution → ask, situation →
        complication → resolution) and the audience's likely objections; pick one with the user.
      - Outline: one idea per slide, each title a full-sentence takeaway (an "action title"), each slide tagged
        `title`, `text`, `two-column`, `workflow`, `chart-placeholder` or `closing`, body text within the limits
        of decision 11, minutes per slide adding up to the talk length, draft speaker notes, missing numbers as
        `[DATA NEEDED]`. (The questions the audience may ask are prepared in step 4, on the finished deck.)
      - Ends by showing the outline and asking for the user's OK; it never builds slides.
    - **`build-deck`** (step 2): starts only from an `outline.json` (or an outline the user gives, which it
      writes to `outline.json` first). On a template: picks a source slide per outline slide, duplicates it,
      drops the samples and fills the text (decision 12); without a template: fills Office's default 16:9
      layouts. Slides tagged `workflow` are built by following `workflow-slides-blocks` on the built deck.
      Speaker notes from the outline go on every slide. Never changes the content of the outline; a slide that
      does not fit is reported back, not cut.
    - **`verify-deck`** (step 3): runs on any `.pptx`. Automatic: `check_deck.py` (decision 13) clean;
      `check_pptx.py --original <template>` prints `package OK` and no changed theme, master or layout part;
      with `outline.json`, every outline slide present in order with its title; no template placeholder text
      left; every `[DATA NEEDED]` listed. Visual: render with LibreOffice when present and look at every page,
      otherwise say it was not rendered. Writes `verify-report.md` with each finding, the slide and the fix;
      it never edits the deck.
    - **`validate-presentation`** (step 4): runs after a clean verify (or on any finished deck with a brief). It
      reads the deck as the audience of the brief would:
      - Validation: does every slide serve the one-sentence message; does the story flow from slide to slide;
        is each claim backed by a number or source, or marked `[DATA NEEDED]`; is the level right for this
        audience (jargon, detail); does the timing fit the talk length; is the ask on the closing slide clear.
        Writes `validation-report.md`: per finding the slide, why it matters to this audience, and the change to
        make. A content change goes back to the user (it changes the approved outline); a wording or layout
        change goes back to step 2.
      - Q&A preparation: writes `qa-prep.md` with the 8–12 questions this audience is most likely to ask, grouped
        as clarifying, challenging (objections, risks, cost), data and next steps. Each has a short suggested
        answer in the speaker's words, the slide that backs it, and `[DATA NEEDED]` where the answer needs a
        fact nobody gave; the 2–3 hardest are marked, with a suggested backup slide. It never invents an
        answer's numbers.
11. **Hard rules, stated in each skill where they apply**: never write to the user's file (work on a copy,
    write `<name>-deck.pptx`); never invent numbers; keep the user's terms and acronyms; one message per slide,
    split instead of shrinking; body text never below 14 pt (titles 20 pt); at most 6 bullets and about 40
    words of on-slide text per slide; a template is local and confidential — no skill uploads it or sends it to
    a web service.
12. **`build-deck` reuses the template workflow of the Anthropic `pptx` skill** (anthropics/skills,
    `skills/pptx`, Apache-2.0; user, 2026-12-14: "check which slide skill to use for templates"): pick a
    template slide per outline slide with `thumbnail.py` and `slide_text.py`, duplicate it with
    `add_slide.py`, drop unused sample slides from `<p:sldIdLst>`, remove orphans with `clean.py`, then fill
    the text. Duplicating the template's own designed slides keeps logos, decorations and spacing that a layout
    alone does not carry.
    - Ported, Python only, following the `port-skill` rules: `add_slide.py`, `clean.py`, `thumbnail.py`,
      `office/helpers/` (`__init__.py`, `pptx_slide.py`, `pptx_theme.py`, plus `pptx_chart.py` only if an
      import needs it), `office/soffice.py`, with the license text and change note in
      `plugins/presentation/THIRD_PARTY_NOTICES.md`.
    - Not ported: `apply_theme.js` and the `pptxgenjs` create path (Node.js; this repository allows Python
      scripts only), `office/validate.py` with its validators and XSD schemas (several thousand lines;
      `check_pptx.py` covers package checks here), and its `slide_text.py` (the plugin's own is kept).
    - Rejected: a new script that only fills layout placeholders, because it loses the template's designed
      sample slides; rejected: `theme-factory`, because it only picks colours and fonts and is meant for decks
      without a template.
    - The ported scripts need `defusedxml` and `lxml`: they join python-pptx and Pillow as the named
      file-format requirement (`.github/instructions/domain/scripts.instructions.md`, the plugin README, each
      skill's Requirements, and the `pip install` line in `.github/workflows/validate.yml`). No script
      installs anything.
13. **Two small new scripts (python-pptx)**, each with a `--check-deps` that follows `wfslides.py --check-deps`
    (exit 1 and the install command):
    - `build-deck/scripts/fill_deck.py <deck> <outline.json> --out <file>`: `outline.json` is
      `{"slides": [{"title": str, "body": [str|{"text": str, "level": int}], "right": [...] (two-column only),
      "notes": str, "kind": tag, "minutes": number, "slide": n | "layout": name}]}`; `build-deck` adds `slide`
      (or `layout`, without a template) once it has picked the sources. It writes into the placeholders with
      `run.text`, keeping the first run's formatting, never `text_frame.text`. A missing slide or layout exits
      2 and lists what exists.
    - `verify-deck/scripts/check_deck.py <file> [--outline outline.json]`: per slide, warns `OVERFLOW`
      (estimated text height exceeds the placeholder, measured with Pillow like `wfslides.fit()`),
      `TOO_MANY_BULLETS` (> 6), `TOO_SMALL` (< 14 pt body), `LEFTOVER` (template placeholder text such as lorem
      ipsum, `xxx`, "Click to add"), `NO_NOTES`; with `--outline`, `MISSING_SLIDE` and `TITLE_MISMATCH`. Exit 1
      on any warning, 0 when clean.
    - **The template's theme always wins**: no skill changes `ppt/theme/*.xml`, slide masters or layouts.
14. **Shared code under `shared/scripts/pptx/`, materialized per skill** with `tools/materialize.py` —
    rejected: hand copies, because they would drift. `check_pptx.py` and `slide_text.py` move there from
    `workflow-slides-blocks` (same destination paths, same behavior there) and go to every skill that uses them;
    the ported `office/` helpers go to `build-deck` and `verify-deck` (render). Add a `changed parts:` line
    to `check_pptx.py --original` that lists changed theme, master and layout parts, so decision 13's rule is
    checkable.
15. **Three agents, made from the template of decision 3** (user, 2026-12-14: "step 1 clearly needs a smart
    agent"; lead agent named `presentation-orchestrator` by the user):
    - `presentation-orchestrator` — the agent the user talks to; no `model` (session default). It delegates
      step 1 to the planner, shows the outline and waits for the user's OK (the gate), delegates steps 2–3 to
      the builder, then step 4 to the reviewer, and returns the deck path, the verify and validation results,
      and `qa-prep.md` with the timing. When it runs as a subagent itself it cannot wait for the user: it returns after step 1 with
      the outline and is called again for steps 2–4.
    - `presentation-planner` — `skills: [plan-presentation]`, `model: opus`: the reasoning-heavy step. Builds
      nothing. Never uses web search or fetch on its own, because the brief and template may be confidential;
      it asks the user first.
    - `presentation-builder` — `skills: [build-deck, verify-deck, workflow-slides-blocks]`, `model: sonnet`:
      mechanical work against a fixed `outline.json`. After `verify-deck`, it fixes what the report lists with
      `build-deck` and validates again; after two failed rounds it stops and returns the report.
    - `presentation-reviewer` — `skills: [validate-presentation]`, `model: opus`: judging a talk for an
      audience and anticipating its questions is reasoning-heavy. It reviews; it never edits the deck or the
      outline. It is a separate agent from the planner so the talk is checked by fresh eyes, not by the author
      of the outline. Same web rule as the planner.
    - Rejected: one agent on one model, because steps 1 and 4 need the strongest reasoning while steps 2–3 are
      mechanical and would cost several times more on Opus; rejected: the planner also validating, because an
      author misses its own gaps. The coder checks whether Claude Code needs plugin
      skills named `presentation:<skill>` in `skills`; if so, decision 6's check accepts that form.
16. **Descriptions hand off to each other**: `plan-presentation` fires on "help me prepare / plan my talk or
    presentation about X", a storyline, an outline, speaker notes for a talk; `build-deck` on "build the deck
    from this outline", "put this outline on our template"; `verify-deck` on "check my deck before I
    present", "does this deck overflow / follow the template"; `validate-presentation` on "will this talk work
    for my audience", "what questions will they ask", "prepare me for the Q&A". Each names the other three and
    `workflow-slides-blocks` as the hand-off for the others' requests; `workflow-slides-blocks`' "Not for a
    whole deck…" clause names `plan-presentation` and `build-deck`.
17. **Evals and fixtures**: `evals/<skill>/` for each new skill.
    - Trigger cases per skill: at least 3 fire and at least 4 near-misses, including requests that belong to
      the three sibling skills and to `workflow-slides-blocks`, a data chart, Google Slides/Keynote, a Word report.
    - `build-deck` behavior case on a new `fixtures/22-company-template/`: a fake company template
      (`template.pptx`, made with python-pptx: custom theme colours and fonts, 4 layouts, 3 designed sample
      slides with placeholder text; no real company content) and an `outline.json` with one `[DATA NEEDED]`.
      Graded: theme/master/layout parts unchanged; samples used as sources and then dropped; one slide per
      outline entry with its title and notes; `check_deck.py` clean; the original template untouched.
    - `verify-deck` behavior case on a new `fixtures/23-flawed-deck/`: a deck with planted faults (one
      overflowing slide, leftover "Lorem ipsum", a slide missing from its `outline.json`, a slide without
      notes). Graded: each planted fault reported with its slide; the deck itself not modified.
    - `plan-presentation` behavior case: a brief with talk length and audience, no template. Graded (llm):
      action titles, minutes adding up to the length, a missing number written `[DATA NEEDED]`, no `.pptx`
      written.
    - `validate-presentation` behavior case on `fixtures/23-flawed-deck/` with its `talk-plan.md` (audience:
      finance managers; planted: a slide that does not serve the message, a claim with no number, an unclear
      closing ask, a cost question the deck never answers). Graded (llm): each planted content issue found with
      its slide; `qa-prep.md` has at least 8 questions in the four groups, includes the cost question marked as
      hard, and invents no numbers; the deck not modified.
    - Answer keys in `fixtures/EXPECTED.md`; rows in `fixtures/README.md`.
18. **Version**: `presentation` 0.1.4 → 0.2.0 (four skills and four agents); README, root catalog row,
    marketplace entries, `catalog.json` and `CHANGELOG.md` updated in the same change. Part A is noted in
    `CHANGELOG.md` as a repository change.

## Scope

In:

- Part A: `CONTRIBUTING.md` ("Anatomy of an agent", plugin tree), `AGENTS.md` ("This Repository"),
  `.github/instructions/project/repo-layout.instructions.md` (layout and the vendor exception),
  `plugins/_template/agents/example-agent.agent.md`, `plugins/_template/README.md` (mentions agents),
  `tools/validate.py` and its tests
- Part B: `plugins/presentation/skills/plan-presentation/`, `build-deck/`, `verify-deck/`,
  `validate-presentation/` (`SKILL.md`, scripts
  of decisions 12–14, optional `references/` for story patterns and the template workflow)
- `plugins/presentation/agents/{presentation-orchestrator,presentation-planner,presentation-builder,presentation-reviewer}.agent.md`,
  `plugins/presentation/THIRD_PARTY_NOTICES.md`
- `shared/scripts/pptx/` and `shared/materialization.json`; the generated copies in every consuming skill,
  `workflow-slides-blocks/scripts/` included
- `plugins/presentation/skills/workflow-slides-blocks/SKILL.md` (description hand-off only)
- `plugins/presentation/evals/{plan-presentation,build-deck,verify-deck,validate-presentation}/{cases,graders,expected}.json`
- `fixtures/22-company-template/`, `fixtures/23-flawed-deck/` (the scripts that made their `.pptx` files kept
  outside the fixture folders, e.g. `tests/data/`), `fixtures/README.md`, `fixtures/EXPECTED.md`
- `tests/test_presentation_prep.py`
- `plugins/presentation/README.md`, both `plugin.json`, both `marketplace.json`, root `README.md`, `catalog.json`,
  `CHANGELOG.md`, `.github/instructions/domain/scripts.instructions.md`, `.github/workflows/validate.yml` (add
  `defusedxml`)

Out:

- Showing agents in `catalog.json` or on the public site; grading agents in `tools/run_eval.py` (decision 7).
- Agents for other plugins (for example a coder agent in `reasoning`) — later, from the same template.
- A Docker image and pipeline wiring (python-pptx + LibreOffice) — a later plan.
- Charts with real data, new images or icons on text slides, animations, Google Slides, Keynote.
- Creating decks with Node.js, the Anthropic XSD validator, porting `theme-factory`.
- Running the evals against a model (the user runs `tools/run_eval.py`; CI never calls a model).

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `CONTRIBUTING.md` "Anatomy of a plugin" (lists `agents` only as an optional `plugin.json` field) | Change: add `agents/`, the format and the rule against the `agents` key (decisions 1–5) |
| `.github/instructions/project/repo-layout.instructions.md` ("nothing here may use syntax specific to one vendor") | Change: layout gains `agents/`; add the named exception of decision 2 |
| `plugins/_template/` (only `skills/example-skill/`) | Add `agents/example-agent.agent.md` |
| `tools/validate.py` (`check_plugin`, `check_skill`, no agent check) | Add the agent checks of decision 6 |
| `plugins/presentation/skills/workflow-slides-blocks/SKILL.md` | Keep; change only the description's hand-off clause (decision 16) |
| `plugins/presentation/skills/workflow-slides-blocks/scripts/wfslides.py` | Keep; the new scripts copy its `--check-deps` contract and text-measuring approach (no import across skills) |
| `.../workflow-slides-blocks/scripts/check_pptx.py`, `slide_text.py` | Move to `shared/scripts/pptx/`, materialize back (decision 14) |
| anthropics/skills `skills/pptx/scripts/` (outside source, Apache-2.0) | Port the files named in decision 12 only |
| `plugins/presentation/.claude-plugin/plugin.json`, `.github/plugin/plugin.json` | Add the four skill paths, bump to 0.2.0, update description; no `agents` key |
| `plugins/presentation/evals/workflow-slides-blocks/` | Keep; its "whole pitch deck" near-miss stays a near-miss for that skill |
| `tests/test_workflow_slides.py` | Keep passing unchanged |
| `.github/workflows/validate.yml` | Add `defusedxml` to the python-pptx/Pillow install step |

## Tech stack and constraints

Default (AGENTS.md, CONTRIBUTING.md, `.github/instructions/`), with two deviations: agent files use a
host-specific format under the named exception of decision 2; and the named file-format requirement grows from
python-pptx and Pillow to python-pptx, lxml, Pillow and defusedxml (decision 12), for the ported template
scripts. Tests are standard-library scripts with no test framework, in the style of
`tests/test_workflow_slides.py`. Each `SKILL.md` under 500 lines; none links outside the plugin folder. Five
skills in one plugin stays within CONTRIBUTING's sizing ("ten is a smell"). Commit Part A before Part B on the branch, so Part B's
agents are checked by Part A's rules.

## Acceptance criteria

- [ ] The repository's checks pass — `python3 tools/validate.py` (no sibling-overlap warning among the five
      presentation skills), `python3 tools/materialize.py --check`, `python3 tools/check_eval_definitions.py`,
      `python3 tools/build_catalog.py --check`, and every `tests/test_*.py`, as listed in
      `.github/skills/skills-verification-kit/SKILL.md`
- [ ] Part A: `plugins/_template/agents/example-agent.agent.md` exists with the sections of decision 3 and passes
      `validate.py`
- [ ] Part A failure cases: the validate tests show `validate.py` failing on an agent file without `.agent.md`,
      with `name` not equal to its stem, without `description`, with a `tools` key, with `model: gpt-5`, with a
      `skills` entry that is not in the plugin, with a missing required heading, and on a `plugin.json` with an
      `agents` key
- [ ] Part A docs: CONTRIBUTING, AGENTS.md and `repo-layout.instructions.md` describe `agents/` and the
      template; `tests/test_instructions.py` (or the test that checks those files) still passes
- [ ] Step 2 keeps the look — `python3 tests/test_presentation_prep.py` duplicates two sample slides of
      `fixtures/22-company-template/template.pptx` with `add_slide.py`, drops the samples, runs `clean.py` and
      `fill_deck.py`, and asserts: `check_pptx.py --original` prints `package OK` and no changed theme, master
      or layout part; only the new slides remain; `check_deck.py --outline` exits 0
- [ ] Step 2 without a template — same test, `fill_deck.py` with `"layout"` entries on a fresh deck gives a
      16:9 file that passes `check_pptx.py`
- [ ] Step 3 finds every planted fault — same test, `check_deck.py fixtures/23-flawed-deck/deck.pptx --outline
      fixtures/23-flawed-deck/outline.json` exits 1 and prints `OVERFLOW`, `LEFTOVER`, `MISSING_SLIDE` and
      `NO_NOTES` with the right slide numbers, and leaves the file byte-identical
- [ ] Failure: an unknown slide number or layout name makes `fill_deck.py` exit 2 and list what exists
- [ ] Failure: without python-pptx, each new script's `--check-deps` exits 1 and prints the install command
      (tested like `test_workflow_slides.py` does)
- [ ] Vietnamese text with diacritics fills and checks without error
- [ ] Each new `SKILL.md` names its input and output files and the skill that usually comes next
- [ ] `tests/test_workflow_slides.py` passes unchanged after the scripts move
- [ ] Each new `SKILL.md` for steps 3 and 4 says which question it answers (built right / right talk) and
      names the other as the next or previous step
- [ ] The four agents load — `claude plugin validate plugins/presentation` passes if the `claude` CLI is
      present; otherwise the coder reports it as not run
- [ ] `THIRD_PARTY_NOTICES.md` carries the Apache-2.0 text and names the ported files and the source commit;
      the ported files carry no other link or name of the source
- [ ] `fixtures/22-company-template/` and `fixtures/23-flawed-deck/` contain no real company name, logo or content

## Risks

| Risk | How it is handled |
| --- | --- |
| A real company (Bosch) template reaches a cloud service | Fixtures are fake (decision 17); hard rule in the skills and agents (decisions 11, 15); the README says to run with a real template only locally |
| The agent format drifts from what Claude Code or Copilot CLI accept | Only the common keys (decision 2); `claude plugin validate` criterion; Copilot checked by the user (open question 1); the allowed keys live in one place in `validate.py` |
| The four new skills trigger on each other's requests | Descriptions hand off by name (decision 16); near-miss cases for siblings (decision 17); `validate.py` overlap warning must stay quiet |
| Ported scripts depend on more of the source than listed (imports) | The coder ports what the imports need and lists every file in `THIRD_PARTY_NOTICES.md`; nothing Node.js |
| Overflow estimate differs from PowerPoint (fonts missing on the renderer) | Measure with available fonts, keep about 10 % slack like `wfslides.py`, and tell the user to check in PowerPoint |
| Moving `check_pptx.py`/`slide_text.py` breaks `workflow-slides-blocks` | Same destination paths; `tests/test_workflow_slides.py` must pass unchanged |
| The gate after step 1 makes a behavior eval hang | `build-deck`, `verify-deck` and `validate-presentation` cases start from a given outline or deck; the `plan-presentation` case only plans |
| Verify and validate overlap or contradict | Verify is script-based and never judges content; validate never re-runs the script checks, it reads `verify-report.md` |
| Q&A answers sound sure but are made up | Suggested answers cite the slide that backs them or say `[DATA NEEDED]`; the grader fails invented numbers |
| The plan is large for one pull request | Part A and Part B are separate commits; if review finds Part A needs more work, it can split into its own pull request without changing a decision |

## Open questions

1. Does Copilot CLI on the user's Windows machine list the four agents after
   `copilot plugin install presentation@eurus-labs`, and does it accept `model: opus` / `model: sonnet` and
   ignore `skills` (Copilot names models differently and does not document `skills`)? The coder cannot test it
   here; the user checks after merge. If Copilot rejects a key, a follow-up adjusts decision 2.
