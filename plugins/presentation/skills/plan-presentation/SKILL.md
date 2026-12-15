---
name: plan-presentation
description: Plan a talk before any slide exists (step 1 of 4). Agrees the talk's one message, audience, ask and length on a TALK BRIEF card, brainstorms two or three storylines, and writes the outline, one idea per slide with a full-sentence title, minutes, draft speaker notes and `[DATA NEEDED]` for missing numbers, as `talk-plan.md` and `outline.json`; it builds no slides. Use when the user says "help me prepare my presentation", "plan my talk about X", "what should my deck say", "give me a storyline", "outline the slides", or "write speaker notes for my talk". Next is `build-deck`. For slides from an outline use `build-deck`; for checking a deck use `verify-deck`; to judge a talk for its audience and prepare questions use `validate-presentation`; to draw one process slide use `workflow-slides-blocks`.
---

# Plan a presentation

## Overview

Step 1 of 4: brainstorm and prepare the content. The result is a short brief, one agreed storyline and an
outline the user approves. Nothing here touches a `.pptx` except reading the user's template to see what
kinds of slide it offers.

| Reads | Writes |
| ----- | ------ |
| The user's request, notes and files; the company template, for its sample slides only | `talk-plan.md`, `outline.json` |

Next: `build-deck` (step 2) reads `outline.json`. Step 4, `validate-presentation`, reads `talk-plan.md`.

## When to use this skill

- The user wants help deciding what a talk should say, in what order, for whom.
- The user has notes, a document or an idea and needs a storyline, an outline or speaker notes.
- The user wants the outline before deciding whether to build slides at all.

## When not to use this skill

- **Building slides from an outline** the user already has: use `build-deck`.
- **Checking a finished deck** for overflow, template or leftover text: use `verify-deck`.
- **Judging whether a talk suits its audience, or preparing for questions:** use `validate-presentation`.
- **One process or workflow slide:** use `workflow-slides-blocks`.
- **A data chart, a Google Slides or Keynote file, or a written report:** not covered by this plugin.

## Hard rules

1. **Never build slides and never write a `.pptx`.** This step ends with the outline and the user's OK.
2. **Never invent numbers.** A figure nobody gave is written `[DATA NEEDED]`, in the outline and the notes.
3. **Keep the user's terms and acronyms** exactly as given; do not expand one by guessing.
4. **One message per slide.** Split a slide that carries two; never shrink text to fit.
5. **Slide text limits:** at most 6 bullets and about 40 words of on-slide text per slide; body text is
   never below 14 pt and titles 20 pt (the build step enforces the sizes).
6. **The template is local and confidential.** Never upload it, paste it into a web service or search the web
   with its content. Do not search or fetch from the web on your own either: the brief may be confidential,
   so ask the user first.
7. **Never write to the user's files.** Write `talk-plan.md` and `outline.json` in the working folder.

## Steps

1. **Read what the user gave.** Notes, documents, an existing deck. If a template `.pptx` or `.potx` is given,
   run `python3 scripts/slide_text.py template.pptx` (standard library only; run it, do not read it) to see its
   sample slides, so the outline uses kinds the template can carry.
2. **Show the TALK BRIEF card** with what the request already gives, and ask only for the blanks, once:

   ```text
   TALK BRIEF — <working title>
   Message  : <one sentence the audience must remember>
   Audience : <who, what they know, what they care about>
   Ask      : <the decision or action wanted from them>
   Slides   : <number>          Length: <minutes>
   Template : <file name, or none>
   Language : <language of the slides>
   ```

3. **Brainstorm.** Offer 2–3 candidate key messages and story shapes (`references/story-patterns.md` lists
   them) and the objections this audience is likely to raise. Recommend one and let the user pick.
4. **Write the outline.** One idea per slide; each title a full-sentence takeaway; each slide tagged `title`,
   `text`, `two-column`, `workflow`, `chart-placeholder` or `closing`; body within rule 5; minutes per slide
   adding up to the talk length; draft speaker notes; `[DATA NEEDED]` for each missing number.
5. **Write the files** (formats below) and show the outline as a table: number, title, kind, minutes.
6. **Ask for the user's OK** and stop. A requested change goes back to step 4. Do not start `build-deck`
   unless the user asks.
7. **Report:** the two file paths, the open `[DATA NEEDED]` items, and the next step. The questions the
   audience may ask are prepared in step 4, on the finished deck.

## Output format

`outline.json`, one entry per slide, in talk order:

```json
{
  "slides": [
    {"kind": "title", "title": "Delivery times fell in Q3, and two fixes will cut them further",
     "body": ["Q3 delivery review"], "notes": "Welcome. ...", "minutes": 1},
    {"kind": "text", "title": "We shipped faster because pick lists were rebuilt",
     "body": ["Average delivery time fell to [DATA NEEDED] days",
              {"text": "Walking distance per order dropped", "level": 1}],
     "notes": "...", "minutes": 3},
    {"kind": "two-column", "title": "...", "body": ["..."], "right": ["..."], "notes": "...", "minutes": 3}
  ]
}
```

`body` and `right` hold strings or `{"text", "level"}`; `right` is for `two-column` only; `workflow` and
`chart-placeholder` slides carry a title and notes, and `body` is a one-line description of what to draw.

`talk-plan.md`:

```markdown
# Talk plan — <title>
## Talk brief        (the card, filled in)
## Story             (the chosen shape in one line, then slide titles in order)
## Numbers           (every figure the talk uses with its source, and each [DATA NEEDED])
## Open questions    (what the user still has to decide)
```

## Bundled resources

| Path | Use |
| ---- | --- |
| `scripts/slide_text.py` | Step 1: the text of every slide of a template or deck. Standard library only. |
| `references/story-patterns.md` | Step 3: story shapes and how to choose between them. |

## Conventions

- **Side effects.** Writes `talk-plan.md` and `outline.json` in the working folder only. No network access,
  nothing installed.
- Reply in the user's language; write the outline in the language of the talk.
