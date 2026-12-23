---
ask: A-58
kind: plan
title: Approve the plan for short ask pages?
recommended: 1
cost_usd: 5.00
risk: medium
risk_note: the cost is a guess
scope: new
---

## Problem
You approve many plans and cards, and each one is long. It takes too long to find what you must decide, so some wait for days before you answer them.

## Context
A short ask file now becomes a chat message and this page. A script counts the words and refuses long text. You agreed to the word limits last week, before any code was written.

## Options
1. Approve it now — a builder writes the page, and you see it before the merge
2. Change the plan — say what to cut or add, and it comes back once
3. Wait a week — long posts keep coming while we watch the short text
4. Stop the work — the rule to write short messages stays, unchecked by any program

## Why
The cost is small, the work is easy to undo, and every later question to you gets shorter.

## Details
### How it works
A session writes one ask file. The script checks it and then makes:

- a chat message of at most 15 lines;
- one page with no script, which opens from your disk.

```
python3 scripts/ask_page.py lint ask.md
### this line is part of the code, not a new block
python3 scripts/ask_page.py html ask.md -o page.html
```

### Full text
- [The plan](../../doc/plan-58-living-process-ask-pages.md)
- [The ask format](../../plugins/living-process/skills/ask-owner/references/ask-format.md)
