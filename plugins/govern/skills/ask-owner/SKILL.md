---
name: ask-owner
description: Put a question to the owner as one short ask file, checked by a program, and send the short message the program makes from it instead of a long post. Use when the user says "ask the owner", "write this as an ask", "make this approval request short", "this is too long to read, what do I decide", or when a session needs the person to approve or decide a plan, a card, a change of scope, money, a security risk or a merge. To write the task card itself use `write-task-card`; for a plan document use `write-plan`; to compare designs in the conversation use `design-solution`.
---

# Ask the owner

## Overview

A question to a person becomes one ask file with three parts (Problem, Context, the decision), within word
limits. `scripts/ask_page.py` refuses a file that is too long or incomplete and turns a good one into a chat
message of at most 15 lines, and on request into one page: what is needed to decide on the first screen, the
details closed below it.

## When to use this skill

- The person has to approve or decide something: a plan, a card, a change of scope, money, a security risk, a
  merge, or another question.
- The user says a request is too long or too dense to decide on.

## When not to use this skill

- A task card has to be written — use `write-task-card`.
- A plan document is wanted — use `write-plan`.
- The person asks for advice or a comparison, not for a decision request — use `design-solution` or answer.

This skill does not decide which questions go to the owner.

## Steps

1. **Read `references/ask-format.md`** for the header, the sections and the limits.
2. **Write one ask file** for one question. Put links to the plan, the card or the change under `## Details`.
3. **Check it:** `python3 scripts/ask_page.py lint <ask.md>`. Fix every line it prints and run it again until it
   prints nothing and exits 0.
4. **Make the message:** `python3 scripts/ask_page.py text <ask.md>`.
5. **Make a page when** `## Details` holds more than the person should get in a message, such as an explanation,
   code or several links, or when they ask for a page:
   `python3 scripts/ask_page.py html <ask.md> -o <page.html>` (`--out` is the same as `-o`; without either it
   writes into a new temporary folder). It prints the absolute path. It replaces an existing file only when that
   file is empty or an HTML page. Write the page outside the repository. A relative
   link in it is followed from the folder of the page, not of the ask, so prefer `https://` links.
   A step-by-step picture is optional, for plans and new designs only, and never required for a card. To add one,
   read `references/step-picture.md`, write its JSON file beside the ask and add `--picture <steps.json>`.
6. **Send the output** of `text` to the person instead of free prose, with the page or its path when you made
   one. The page has no script and no buttons: the person answers in the chat.
7. **Only where the status board is installed,** show the question there too, as soon as it is sent.
   Make the page (step 5) if there is none, then write one line:
   `board.py set --source <one of the sources that board.py set --help lists> --id <ask id> --title "<title>" --state needs_you --link <page.html>`.
   The `<title>` here is a few plain words without quotes, backticks, `$` or `\`, because a shell reads those.
8. **Wait for the answer.** When the person has answered, set the board line of step 7, if you wrote one, to done,
   with the same source, id and title:
   `board.py set --source <one of the sources that board.py set --help lists> --id <ask id> --title "<title>" --state done`.

## Hard rules

- Run `lint` before sending. An ask that `lint` refuses is not sent.
- Keep ask files and pages outside the repository, in a temporary folder unless the person names another, and never
  commit them.
- Send the output of `text` as it is. Do not add a longer explanation around it.
- Do not hide bad news: a known failure, a cost that is only a guess, a step that cannot be undone, or a medium or
  high risk is said in level 1, not only in `## Details`.
- Silence is not an answer.

## Output format

```
**Merge the coupon expiry fix?**

**Problem:** Expired coupons are still accepted at checkout.

**Context:** This is the fix for the card you approved. Its tests pass.

Cost: $0 | Risk: low (no gate changes) | Scope: inside

**Your decision**
1. Merge — expired coupons are refused from the next release **(recommended)**
2. Wait — orders keep getting the old discount

**Why:** The change is small, tested, and easy to undo.
```

## Bundled resources

| Path | Load when |
| ---- | --------- |
| `references/ask-format.md` | Step 1: before writing an ask. |
| `references/step-picture.md` | Step 5, only when a plan or a new design gets a picture: before writing its file. |
| `scripts/ask_page.py` | Steps 3 to 5. Run it; do not read it. It needs Python 3.12+, reads the ask file and, with `--picture`, the picture file (drawn by `scripts/step_picture.py`) and uses no network. `html` writes only the page, at `-o` or in a new temporary folder; `lint` and `text` write no file. |

## Conventions

- Write in the person's language. Words are counted the same way in every language.
- Report a failed `lint` run with its lines; never send the ask anyway.
