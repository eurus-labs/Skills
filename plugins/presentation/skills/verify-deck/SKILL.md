---
name: verify-deck
description: Check that a finished deck is built right (step 3 of 4), mostly by script: text that overflows its shape, too many bullets or words, body text under 14 pt, template placeholder text left behind, missing speaker notes, a package that PowerPoint may repair, a changed theme, master or layout, and, against `outline.json`, slides that are missing or out of order. Renders the slides to look at them when LibreOffice is present. Writes `verify-report.md` with each finding, its slide and the fix, and never edits the deck. Use when the user says "check my deck before I present", "does this deck overflow", "does it follow the template", "is anything left over from the template", or hands over a `.pptx` to check. Answers "is the deck built right?". Next is `validate-presentation`. To build or fix slides use `build-deck`; to plan a talk use `plan-presentation`; to judge whether the talk suits its audience use `validate-presentation`; to draw a process slide use `workflow-slides-blocks`.
---

# Verify the deck

## Overview

Step 3 of 4. The question this step answers: **is the deck built right?** Against the outline, the template
and the slide rules, by script and by looking at the render. It never judges whether the content is the right
talk for the audience; that is `validate-presentation` (step 4), which reads this step's report.

| Reads | Writes |
| ----- | ------ |
| The deck `.pptx`; optionally `outline.json` and the template | `verify-report.md` |

Before: `build-deck` (step 2) writes the deck. Next: `validate-presentation` (step 4), once the report is clean.

## When to use this skill

- The user has a deck, built by this plugin or not, and wants it checked before presenting.
- `build-deck` has finished and its result needs checking.

## When not to use this skill

- **Fixing the findings:** use `build-deck`; this step never edits the deck.
- **Judging the story, the level for the audience, or preparing questions:** use `validate-presentation`.
- **Planning the talk or writing an outline:** use `plan-presentation`.
- **Redrawing a process slide:** use `workflow-slides-blocks`.
- **Google Slides, Keynote or a PDF:** not covered; this skill reads `.pptx` only.

## Requirements

- **Required:** Python 3.12+ with `python-pptx`, `lxml` (installed with it), `Pillow` and `defusedxml`. Check
  with `python3 scripts/check_deck.py --check-deps`. If one is missing, stop and give the user
  `python3 -m pip install python-pptx Pillow defusedxml`; **this skill never installs anything.**
- **Optional:** LibreOffice (`soffice`) and Poppler (`pdftoppm`) to render the slides; `scripts/office/soffice.py`
  runs `soffice` with a throwaway profile. Without them, the
  report says the deck was not rendered and must be looked at in PowerPoint.

## Hard rules

1. **Never edit the deck, the outline or the template.** Write only `verify-report.md`.
2. **Report each finding with its slide number and the fix**; never claim a check passed that did not run.
   A check that could not run is listed as `not run` with the reason.
3. **Estimates are estimates.** The overflow check measures with Liberation Sans or DejaVu Sans, not the
   deck's own font; tell the user to check a flagged slide in PowerPoint before changing it.
4. **The template is local and confidential:** never upload the deck or the template.

## Steps

1. **Check the requirements** (above).
2. **Run the script checks** from the folder holding the deck:

   ```bash
   python3 scripts/check_deck.py deck.pptx --outline outline.json
   python3 scripts/check_pptx.py deck.pptx --original template.pptx
   ```

   Leave out `--outline` or `--original` when the user has no outline or template. `check_deck.py` exits 0
   when clean and prints `WARN <CODE> slide <n>` lines otherwise (codes below). `check_pptx.py` must print
   `package OK`; with a template it must also print `changed parts: none`, which says the theme, masters
   and layouts came through unchanged.
3. **Look for template text.** With a template, run `python3 scripts/slide_text.py template.pptx` and
   `python3 scripts/slide_text.py deck.pptx`; any sample sentence of the template that appears in the deck
   is a leftover the script's patterns cannot know. List every `[DATA NEEDED]` in the deck.
4. **Render and look**, when `soffice` is present: `python3 scripts/thumbnail.py deck.pptx grid` makes a
   labelled grid image of every slide; open it, then render any slide that is flagged or looks crowded at a
   larger size with `python3 scripts/office/soffice.py --headless --convert-to pdf deck.pptx` and `pdftoppm -jpeg -r 70 deck.pdf page`.
   Look for text outside its box, clipped lines, a missing logo, uneven spacing, an empty slide. Without
   LibreOffice, write `Not rendered: LibreOffice is not installed` in the report.
5. **Write `verify-report.md`** (format below) and tell the user the verdict, the next step, and what could not
   be checked.

| Code | Meaning | Usual fix, made in `build-deck` |
| ---- | ------- | ------------------------------- |
| `OVERFLOW` | Estimated text height exceeds its shape | Split the slide; never shrink below 14 pt |
| `TOO_MANY_BULLETS` | More than 6 paragraphs in a body shape | Split the slide |
| `TOO_MANY_WORDS` | More than 50 words on a slide (the rule is about 40) | Move words to the notes, or split |
| `TOO_SMALL` | Body text under 14 pt (11 pt on a `workflow` slide) | Restore the template's size and split |
| `LEFTOVER` | Template placeholder text still on the slide | Replace it with the outline's text |
| `NO_NOTES` | The slide has no speaker notes | Add the outline's notes |
| `MISSING_SLIDE` | An outline slide is not in the deck (n is the outline's number) | Build it |
| `TITLE_MISMATCH` | A deck title differs from the outline's, or is not in the outline | Align deck and outline, with the user's OK |

## Output format

```markdown
# Verify report — <deck name>
Verdict: clean | <n> finding(s)
Checked: check_deck.py (outline: yes/no); check_pptx.py (template: yes/no); rendered: yes/no (<reason>)

| # | Slide | Code | Finding | Fix |
| - | ----- | ---- | ------- | --- |
| 1 | 3 | OVERFLOW | Body needs about 525 pt, shape has 338 pt | Split into two slides |

Not run: <check — reason>
Open [DATA NEEDED]: <slide — item>
Next: <build-deck to fix the findings | validate-presentation>
```

## Bundled resources

| Path | Use |
| ---- | --- |
| `scripts/check_deck.py` | Step 2: the slide-rule and outline checks. `--check-deps` checks the requirements. |
| `scripts/check_pptx.py` | Step 2: package check, changed slides and changed theme, master and layout parts. Standard library only. |
| `scripts/slide_text.py` | Step 3: the text of every slide. Standard library only. |
| `scripts/thumbnail.py` | Step 4: a labelled grid image of the slides; needs LibreOffice. |
| `scripts/office/` | Helpers `thumbnail.py` imports; run none of them directly. |

Run the scripts; you do not need to read them.

## Conventions

- **Side effects.** Writes `verify-report.md` and, when rendering, images and a PDF in a temporary or working
  folder. `thumbnail.py` runs LibreOffice (profile in a temporary folder; links to outside resources are cut
  in the copy it renders). No network access; nothing is installed.
- Reply in the user's language.
