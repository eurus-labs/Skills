---
name: build-deck
description: Build the slides of a talk from an approved `outline.json` (step 2 of 4), on the user's company template without breaking its look. Picks a designed sample slide of the template for each outline slide, duplicates it, drops the samples, and fills the text and speaker notes, keeping the template's theme, masters, layouts, logos and spacing; without a template it fills Office's default 16:9 layouts. Writes `<name>-deck.pptx` and never changes the user's file or the outline's content. Use when the user says "build the deck from this outline", "put this outline on our template", "make the slides from outline.json", or hands over an outline and a `.pptx` or `.potx` template. Next is `verify-deck`. For the outline itself use `plan-presentation`; for a check of a finished deck use `verify-deck`; for a judgement of the talk use `validate-presentation`; for one workflow or process slide use `workflow-slides-blocks`.
---

# Build the deck

## Overview

Step 2 of 4: implement the slides. Duplicate the template's own designed slides (they carry the logo,
decoration and spacing that a layout alone does not), then fill them from the outline.

| Reads | Writes |
| ----- | ------ |
| `outline.json`; the template `.pptx` or `.potx` | `<name>-deck.pptx` |

Next: `verify-deck` (step 3). Before: `plan-presentation` (step 1) writes the outline.

## When to use this skill

- An approved `outline.json` exists, or the user gives an outline in words or a table (write it to
  `outline.json` first, in the format of `plan-presentation`).
- The user wants those slides on a company template, or on a plain 16:9 deck.

## When not to use this skill

- **No outline yet, or the story is not settled:** use `plan-presentation`.
- **Checking a deck** that is already built: use `verify-deck`.
- **Judging the talk for its audience** or preparing questions: use `validate-presentation`.
- **A single process or workflow slide on its own:** use `workflow-slides-blocks`. (This skill calls it for
  slides tagged `workflow`.)
- **Charts with real data, animations, Google Slides, Keynote:** not covered.

## Requirements

- **Required:** Python 3.12+ with `python-pptx`, `lxml` (installed with it), `Pillow` and `defusedxml`. Check
  with `python3 scripts/fill_deck.py --check-deps`. If one is missing, stop and give the user
  `python3 -m pip install python-pptx Pillow defusedxml`; **this skill never installs anything.**
- **Optional:** LibreOffice (`soffice`) and Poppler (`pdftoppm`) to look at the template and the result.

`scripts/check_pptx.py` and `scripts/slide_text.py` use the standard library only.

## Hard rules

1. **Never write to the user's file.** Work on a copy; the result is `<name>-deck.pptx` in the working folder
   (or the path the user names). Keep build scripts out of the folder that holds the user's files.
2. **The template's theme wins.** No step changes `ppt/theme/*.xml`, a slide master or a slide layout.
   `scripts/check_pptx.py <deck> --original <template>` must print `package OK` and `changed parts: none`.
3. **Never change the outline's content.** A slide whose text does not fit is reported back to the user, not
   cut or shrunk. Never invent numbers; `[DATA NEEDED]` stays as written. Keep the user's terms and acronyms.
4. **One message per slide; split instead of shrinking.** Body text never below 14 pt (titles 20 pt), at most
   6 bullets and about 40 words per slide.
5. **The template is local and confidential:** never upload it or send it to a web service.

## Steps

1. **Check the requirements** and read `outline.json`. Copy the template into a working folder.
2. **With a template, choose a source slide per outline slide.** Run
   `python3 scripts/thumbnail.py template.pptx grid` (a grid image of every slide, needs LibreOffice; look
   at it) and `python3 scripts/slide_text.py template.pptx`. Match by kind: `title` and `closing` to the
   cover design, `text` to the bulleted slide, `two-column` to the two-column slide. Add `"slide": n` (the
   position in the template of the chosen sample) to each outline entry in a working copy of the outline,
   never in the user's.
3. **Duplicate** each chosen sample once per use, in outline order:
   `python3 scripts/add_slide.py work.pptx slide2.xml` (the part name of the sample, as `thumbnail.py` labels
   it). Then drop the template's own samples and remove what is left over; `references/template-workflow.md`
   gives the exact commands. Renumber each entry's `slide` to the new position.
4. **Without a template:** start from `Presentation()` with a 16:9 size and give each entry
   `"layout": "<layout name>"` (`Title Slide`, `Title and Content`, `Two Content`) instead of `slide`.
5. **Fill the text:** `python3 scripts/fill_deck.py work.pptx outline-work.json --out <name>-deck.pptx`.
   It writes with `run.text` into the template's own paragraphs, so fonts, sizes and bullets stay. Exit 2
   names the slides and layouts that exist; exit 1 lists text that found no placeholder and slides the outline
   gives no speaker notes (none are written for them). Report those slides.
6. **Draw `workflow` slides** by following `workflow-slides-blocks` on the built deck, for those slides only.
7. **Check the package:** `python3 scripts/check_pptx.py <name>-deck.pptx --original template.pptx` must print
   `package OK`, and `changed parts: none` when there is a template. Look at the result with
   `scripts/thumbnail.py` when LibreOffice is present; otherwise say it was not rendered.
8. **Report** the output path, the source slide used for each outline slide, anything that did not fit, the
   open `[DATA NEEDED]` items, and that `verify-deck` is next.

## Output format

```text
Built   : <name>-deck.pptx (<n> slides) from outline.json on <template or "the default 16:9 layouts">
Sources : 1 title <- slide 1 | 2 text <- slide 2 | ...
Checks  : package OK; changed parts: none; rendered: yes/no
Open    : <slides that did not fit, [DATA NEEDED] items>
Next    : verify-deck
```

## Bundled resources

| Path | Use |
| ---- | --- |
| `scripts/fill_deck.py` | Step 5: writes the outline's text and notes into the slides. `--check-deps` checks the requirements. |
| `scripts/add_slide.py` | Step 3: duplicates a slide, or adds one from a layout, with all package bookkeeping. |
| `scripts/clean.py` | Step 3: removes parts that nothing references, from an unpacked deck. |
| `scripts/thumbnail.py` | Steps 2 and 7: a labelled grid image of the slides; needs LibreOffice. |
| `scripts/check_pptx.py`, `scripts/slide_text.py` | Steps 2 and 7: package check and slide text. Standard library only. |
| `scripts/office/` | Helpers the scripts above import; run none of them directly. |
| `references/template-workflow.md` | Step 3: unpack, drop samples, clean, repack; read it before step 3. |

Run the scripts; you do not need to read them.

## Conventions

- **Side effects.** Writes the working copy, the result file and temporary files in the working folder. `thumbnail.py`
  runs LibreOffice on the deck (its profile goes to a temporary folder; document links to outside resources
  are cut in the copy it renders). No network access; nothing is installed.
- Reply in the user's language; keep slide text in the outline's language, diacritics included.
