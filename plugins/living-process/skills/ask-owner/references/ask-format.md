# Ask format

Source: `spec/ask.md` of the LivingProcess repository. This file repeats its rules so that the installed skill
needs nothing else; `scripts/ask_page.py` checks them.

An ask is one question to a person: approve a plan, spend money, merge a change. The person understands the
problem, the context and what they decide within one phone screen, and opens the details only when they want them.
It is plain Markdown with a short header.

## Example

```markdown
---
ask: A-12               # id of this question
kind: merge             # plan | card | scope | money | security | merge | other
title: Merge the coupon expiry fix?
recommended: 1          # number of the recommended option
cost_usd: 0             # optional tile: estimated cost of saying yes
risk: low               # optional tile: low | medium | high
risk_note: no gate changes   # optional, a few words beside the risk
scope: inside           # optional tile: inside | outside | new
---

## Problem
Expired coupons are still accepted at checkout, so some orders get a discount they should not get.

## Context
This is the fix for the card you approved on Monday. Its tests pass and a second reader found nothing.

## Options
1. Merge — expired coupons are refused from the next release
2. Wait — orders keep getting the old discount until you have read the change

## Why
The change is small, tested, and easy to undo.

## Details
### How it works
The expiry date is compared with today before the discount is added.

### Full text
- The task card and the pull request.
```

## Header

| Key | Required | Value |
|---|---|---|
| `ask` | yes | id of this question |
| `kind` | yes | `plan`, `card`, `scope`, `money`, `security`, `merge`, `other` |
| `title` | yes | the question in a few words |
| `recommended` | yes | number of the recommended option |
| `cost_usd` | no | estimated cost of saying yes: digits with an optional decimal part, such as 0, 5 or 12.50 |
| `risk` | no | `low`, `medium`, `high` |
| `risk_note` | no | a few words beside the risk; needs `risk` |
| `scope` | no | `inside`, `outside`, `new`: compared with what is already approved |

No other key is allowed and none is given twice. A `#` followed by a space starts a comment when it stands at the
beginning of the value or after two or more spaces. A `title` is always kept whole.

## Sections

In this order, each once and none empty: `## Problem`, `## Context`, `## Options`, `## Why`, `## Details`.

- **Problem**: what is wrong today, in words a newcomer understands.
- **Context**: what this belongs to, and what was already decided.
- **Options**: one line each, `1. label — consequence`, numbered 1, 2, 3 in order.
- **Why**: one reason for the recommended option.
- **Details**: the last section. Everything after its heading belongs to it, for example a short explanation under
  `### How it works` and links to the plan, the card or the change under `### Full text`.

## Three levels

| Level | Holds | Who reads it |
|---|---|---|
| 1 | Title, tiles, Problem, Context, Options, Why | The person who decides. Fits one phone screen |
| 2 | How it works: a short explanation | The person, when level 1 is not enough |
| 3 | The full plan, card or change | Judges, and anyone who wants to check |

Level 1 is enough to decide. Levels 2 and 3 come from `## Details`.

## Limits

| Part | Limit |
|---|---|
| Problem | 40 words |
| Context | 40 words |
| Options | 2 to 4 |
| Consequence of an option | 25 words |
| Why | 25 words |
| Level 1 as a whole | 150 words |
| Details | None |

Words are the pieces between white space, in any language. Level 1 as a whole is the title, the risk note and the
text of Problem, Context, Options and Why, without the headings, the option numbers and the dashes. It is lower
than the sum of the single limits, so an ask cannot use every limit at once.

## Rules

- **One ask, one question.** Two decisions are two asks, unless one answer settles both.
- **Say what happens next.** Each option names its consequence, including the option to do nothing.
- **Recommend one option and say why.** The person may pick another, and silence is not an answer.
- **Do not hide bad news.** A known failure, a cost that is only a guess, a step that cannot be undone, or a
  medium or high risk is said in level 1, never only in the details.
- **An ask is a message, not a record.** The decision is recorded where the work is, such as the card or the plan.
  The ask itself need not be kept.

This format does not say which questions go to a person.
