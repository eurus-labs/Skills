---
name: validate-presentation
description: Validate that a finished deck is the right talk for its audience (step 4 of 4), and prepare the questions that may come up. Reads the deck as the audience of the brief would: does every slide serve the one message, does the story flow, is each claim backed by a number or marked `[DATA NEEDED]`, is the level right, does the timing fit, is the closing ask clear. Writes `validation-report.md` and `qa-prep.md` (8–12 likely questions in four groups with suggested answers, the hardest marked). Never edits the deck or invents numbers. Use when the user says "will this talk work for my audience", "what questions will they ask", "prepare me for the Q&A", "review my presentation's story", or "is this ready to present". Answers "is it the right talk?". Follows `verify-deck`. To change slides use `build-deck`; to rework the story use `plan-presentation`; to check overflow or the template use `verify-deck`; to draw a process slide use `workflow-slides-blocks`.
---

# Validate the presentation

## Overview

Step 4 of 4. The question this step answers: **is this the right talk for this audience?** Judged against the
brief, by reading. It does not re-run the script checks of `verify-deck` (step 3, the question "is the deck
built right?"); it reads that step's report. It also prepares the speaker for the room: the questions the
audience is most likely to ask.

| Reads | Writes |
| ----- | ------ |
| `talk-plan.md` (the brief), the deck, `verify-report.md` | `validation-report.md`, `qa-prep.md` |

Before: `verify-deck` (step 3). When it was not run, say so at the top of the report and carry on. Next: the
user presents; a content finding goes back to the user and `plan-presentation`, a wording or layout finding
to `build-deck` and then `verify-deck` again.

## When to use this skill

- The deck is built (and verified) and the user wants to know whether it will land with its audience.
- The user wants the likely questions and suggested answers before presenting.

## When not to use this skill

- **Overflow, fonts, leftover template text, package checks:** use `verify-deck`.
- **Changing slides:** use `build-deck`. **Reworking the story or the outline:** use `plan-presentation`.
- **Drawing a workflow slide:** use `workflow-slides-blocks`.
- **No audience or message is known:** ask for the brief first, or run `plan-presentation`.

## Hard rules

1. **Never edit the deck, the outline or the brief.** Write only the two report files.
2. **Never invent numbers.** A suggested answer that needs a fact nobody gave says `[DATA NEEDED]`; every
   answer cites the slide that backs it or says that none does.
3. **Judge against the brief**, not against your taste: the message, the audience, the ask and the length
   in `talk-plan.md`. If there is no brief, write the one you inferred at the top of the report and say so.
4. **The deck is confidential.** Never upload it, and do not search or fetch from the web on your own; ask the
   user first.
5. **Keep the user's terms and acronyms.**

## Steps

1. **Read the inputs.** `talk-plan.md`; the deck with `python3 scripts/slide_text.py deck.pptx` (text and
   notes of every slide; run it, do not read it); `verify-report.md` when present. Do not run the verify
   scripts again.
2. **Validate**, slide by slide and as a whole:
   - Does every slide serve the one-sentence message? Name the slide that does not.
   - Does the story flow, slide to slide, in the shape the plan chose?
   - Is each claim backed by a number or a source, or marked `[DATA NEEDED]`?
   - Is the level right for this audience: jargon, detail, what they already know?
   - Does the timing fit the talk length (the notes and the slide count)?
   - Is the ask on the closing slide clear, with who decides what by when?
3. **Write `validation-report.md`** (format below): per finding the slide, why it matters to this audience and
   the change to make. A **content** change goes back to the user, because it changes the approved outline.
   A **wording or layout** change goes back to `build-deck`.
4. **Write `qa-prep.md`** (format below): 8–12 questions this audience is most likely to ask, grouped as
   clarifying, challenging (objections, risks, cost), data, and next steps. Each has a short suggested
   answer in the speaker's words, the slide that backs it, and `[DATA NEEDED]` where the answer needs a fact
   nobody gave. Mark the 2–3 hardest with a suggested backup slide. Include any question the deck never
   answers, and mark it hard.
5. **Report** the verdict, the findings by kind, the hardest questions, and the next step.

## Output format

```markdown
# Validation report — <talk title>
Brief: <message> | <audience> | <ask> | <length>
Verify report: read | not found
Verdict: right talk | right talk after <n> change(s) | not yet

| # | Slide | Kind | Finding | Why it matters to this audience | Change |
| - | ----- | ---- | ------- | ------------------------------- | ------ |
| 1 | 5 | content | Slide does not serve the message | ... | Cut or justify it (the user decides) |
| 2 | 7 | wording | The ask has no date | ... | Rewrite the closing line (build-deck) |
Next: <user decision | build-deck, then verify-deck | present>
```

```markdown
# Q&A prep — <talk title>
## Clarifying
1. **<question>** — <suggested answer in the speaker's words> (Slide <n>)
## Challenging
2. **<question>** (HARD) — <suggested answer; [DATA NEEDED] if a fact is missing> (Slide <n>; backup: <slide to add>)
## Data
## Next steps
```

## Bundled resources

| Path | Use |
| ---- | --- |
| `scripts/slide_text.py` | Step 1: the text and notes of every slide. Standard library only. |

## Conventions

- **Side effects.** Writes `validation-report.md` and `qa-prep.md` in the working folder only. No network
  access; nothing is installed.
- Reply and write both files in the language of the talk.
