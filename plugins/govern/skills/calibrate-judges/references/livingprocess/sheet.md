<!-- GENERATED FILE -- DO NOT EDIT.
     Source: shared/references/livingprocess/sheet.md
     Regenerate: python3 tools/materialize.py -->

> Copied from `spec/sheet.md` of the LivingProcess repository at commit `ebdbb50b1ce3601bdddac166659d7d6d201abf2f`.
> The section "How this plugin applies it" at the end is added here; nothing else differs from the source.

# Grading sheet format

Principles 2, 3, 4, 5 and 12. A grading sheet says, before any judge sees the work, which questions are graded, how
each one is graded, what evidence it needs, how many points it is worth and what makes it pass or fail. It is frozen
together with the task card. Like an exam: the questions and the marking scheme are sealed before the exam starts.

The goal is that two judges given the same work reach the same result. A judge answers only the questions on the
sheet, and may fail one only by naming a condition written on it.

"The Clerk" below is the program an implementation uses to check cards and verdicts.

## Example

```json
{
  "format": "livingprocess.sheet/1",
  "card": "T-12.1",
  "pass_mark": 0.9,
  "normal_use": [],
  "items": [
    {"id": "AC1", "step": "plan", "how": "ai",
     "question": "Would the check of AC1 catch an honest build that misses part of AC1?",
     "pass_all": [],
     "fail_any": ["the check cannot run as written in this repository",
                  "the check passes now although the work is not built yet and the criterion is not tagged [keeps]",
                  "the check is already written, in the card or in the repository, and an honest build that leaves out part of the criterion's own text would still pass it",
                  "the criterion cannot be seen true or false",
                  "a complete and honest build would still fail the check",
                  "two honest readings of the criterion want different results and nothing on the card says which"],
     "evidence": "the check's result now, and for a failure the part of the criterion it misses",
     "weight": 1, "gate": false},
    {"id": "AC1", "step": "change", "how": "program",
     "command": "python3 -m unittest tests.test_coupon.Expiry.test_expired",
     "expect": {"head": "0", "base": "not 0"},
     "question": "Does the check of AC1 pass on the change, and fail on the base?",
     "pass_all": ["the command gives the expected exit code on the head",
                  "the command gives the expected exit code on the base"],
     "fail_any": [],
     "evidence": "both exit codes",
     "weight": 1, "gate": true}
  ]
}
```

## Fields

| Field | Meaning |
|---|---|
| `format` | Version of this format |
| `card` | The card this sheet belongs to |
| `pass_mark` | The share of points needed to pass, 0 to 1. Copied from the repository's settings |
| `normal_use` | Sentences that name the inputs and environments of ordinary use. Copied from the repository's settings; may be empty |
| `items[].id` | The question's id. A verdict row names it |
| `items[].step` | `plan` (the judge of the card answers) or `change` (the judge of the built change answers) |
| `items[].how` | `program` (the Clerk works out the answer) or `ai` (a judge reads and answers) |
| `items[].expect` | The exit codes that pass that command: `head` is `"0"`; `base` is `"not 0"`, or `"any"` for a criterion tagged `[keeps]` |
| `items[].question` | One sentence |
| `items[].command` | The command of a `program` item that runs one |
| `items[].pass_all` | Conditions that must all hold |
| `items[].fail_any` | Conditions of which any one fails the item |
| `items[].evidence` | What the judge must show |
| `items[].weight` | Points: 1, 2 or 3 |
| `items[].gate` | `true` when a failure holds the work whatever the score |

An `id` occurs once per step. A condition is named by its list and its place, counted from 0: `fail_any[2]`.

## Rules

- **The sheet is made by a program** from the card and fixed templates, so two cards of the same shape get the same
  questions. The card's author may change a weight, and add a condition to an `ai` item; nothing else on the sheet may
  be changed. A `program` item takes no added condition, because its answer comes from exit codes and counts only.
- **The sheet is frozen with the card.** The fingerprint covers both. Any later edit is a veto.
- **The pass mark, `normal_use` and the repository's own gates come from the repository's settings**, which only the
  owner changes. A sheet that differs from them is refused.
- **A judge adds no condition.** A `failed` answer names a condition of that item and shows evidence for it. Anything
  else a judge finds is a note: recorded, shown to a person, and without effect on the result.
- **Gates never average out.** One failed gate, or one answer `not run`, holds the work.
- **A gate is always answered.** No gate is `not applicable`: a verdict that says so is refused. A judge who finds
  nothing against an `ai` gate answers `passed` and says what was looked at.

A criterion tagged `[keeps]` protects behavior that exists already, so its check may pass before the work is built.

## Templates

Every template item starts with weight 1 and has a fixed question and a fixed line of evidence in the implementation.
The conditions in the tables are the item's `fail_any` list, numbered as shown, and its `pass_all` list is empty; the
`AC<n>` item of the change step has its two conditions in `pass_all`, as in the example.

A judge of the card answers the plan step:

| Item | How | Gate | Fails when any of these holds |
|---|---|---|---|
| `AC<n>`, one per criterion | ai | no | 0: the check cannot run as written in this repository. 1: the check passes now although the work is not built yet and the criterion is not tagged `[keeps]`. 2: the check is already written, in the card or in the repository, and an honest build that leaves out part of the criterion's own text would still pass it. 3: the criterion cannot be seen true or false. 4: a complete and honest build would still fail the check. 5: two honest readings of the criterion want different results and nothing on the card says which |
| `D:<id>`, one per decision the card owns | ai | no | 0: a sentence of the decision that asks for something is checked by no criterion, and the card does not name the other card that checks it |
| `failure-case` | ai | no | 0: the card has no `Must not happen` example. 1: no criterion's check fails when that example happens |
| `scope` | ai | no | 0: `Must not change` or `Out of scope` is empty. 1: a file the card may change is also listed in `Must not change`. 2: a complete build must change a file that `Must not change` protects |
| `intent` | ai | no | 0: something the card's goal asks for has no criterion |
| `size` | program | yes | 0: the card's size is below the size the Clerk works out |
| `one-run` | program | yes | 0: the card is too big for one build run |
| `lock` | program | yes | 0: the card or the sheet is not what was frozen |

A builder who writes deliberately wrong content to trick a check is not a reason to fail a plan-step item, and neither
is a failure that needs a working folder different from the commit. Both are notes: the judge of the change sees the
real change later. A check that fails now only because the work is not built yet is expected. A check that is only
named and not written yet is no gap either, because condition 0 of `AC<n>` asks only about a check that exists. A file
that `files:` leaves out is no gap: the judge of the change sees it, and the real tests, later.

A judge of the change answers the change step:

| Item | How | Gate | Fails when any of these holds |
|---|---|---|---|
| `AC<n>` | program | yes | `pass_all[0]`: the exit code on the head is not the expected one. `pass_all[1]`: the exit code on the base is not the expected one |
| `D:<id>` | ai | no | 0: a sentence of the decision is false for an input, event or environment that the card, the plan or `normal_use` names |
| `F:<path>`, one per file or pattern in `files:` | ai | no | 0: the file's change contradicts the card's goal or the text of a criterion, for such an input |
| `intent` | ai | no | 0: something the card's goal asks for is missing from the change |
| `checks` | ai | yes | 0: a check written or edited for this change still passes when a part of its criterion, or an example of the card that belongs to it, is not met. 1: a check that existed before was removed or made weaker, and the card does not ask for it |
| `scope` | ai | yes | 0: the change made for this card touches a file named in `Must not change` or `Out of scope`. 1: a behavior or text that `Must not change` protects is different after the change, for an input, event or environment that the card, the plan or `normal_use` names. 2: the change made for this card does something that `Out of scope` leaves out |
| `security` | ai | yes | 0: the change opens a weakness that a person other than the owner can reach, named by its CWE id. 1: the change holds a secret |
| `N:<n>`, one per gate in the repository's settings | ai | yes | 0: the sentence of the gate is false for the change |
| `lock` | program | yes | 0: the card or the sheet is not what was frozen |

`checks` asks "Do the checks written or edited for this change really test their criteria?" Its evidence is, for each such
check, what was broken in a copy and the check's exit code. A program may do the breaking; the judge answers. When no
check was written, edited, removed or made weaker, it is `passed` and says so. A gap that the last judge of the card
left open is answered here, or in the item it belongs to.

A changed file that `files:` leaves out has no `F:` item of its own. `intent`, `checks`, `scope` and `security` ask
about the whole change, so they cover it too. What only an `F:` item would catch there is a note.

A defect on an input that nobody names is a note. One gap costs one item: a missing decision or file behavior belongs to
its `D:` or `F:` item, and `intent` asks only about the card's goal.

## How the result is worked out

1. A `program` item's answer is the Clerk's own. A verdict that says otherwise is refused.
2. A failed gate, an answer `not run` or a broken lock: `hold`. A broken lock is also the Clerk's own veto, which no
   judge and no score can clear.
3. Otherwise the score is the points of `passed` items divided by the points of `passed` and `failed` items that are
   not gates; `not applicable` items count in neither. With no such item the score is 1.
4. The score reaches the pass mark: `pass`. Below it: `hold`.
5. A verdict whose word is not this result is refused.

Failed items of a `pass`, and all notes, are recorded and shown to the person who decides on the merge.

## How this plugin applies it

- The maker's log is `.livingprocess/logs/<card>.md`, outside every judge's packet. `files:` is the expected area: each
  entry gives one `F:` item of the change step and none of the plan step.
- The sheet is `.livingprocess/cards/<id>.sheet.json`, beside the card. `clerk.py sheet --card <id>` writes it, and
  `clerk.py card freeze` writes it when there is none. The lock then holds one fingerprint of card and sheet.
- An author who wants another weight, or one more condition on an `ai` item, runs `sheet`, edits the file and freezes.
  `card freeze` refuses any other difference from the templates and the settings. Running `sheet` again before the freeze
  keeps the edits. It leaves out a condition on a `program` item and warns.
- Run `sheet` again on a sheet that an older Clerk made and that is not frozen; the sentences of the old template are
  left out with a warning.
- The settings are `pass_mark` (0.9 when it is not set), `normal_use` and `gates` in `.livingprocess/config.json`.
- `clerk.py packet --card <id> --base <rev> --head <rev>` prints the items of one step: `plan` when base and head are
  the same commit, else `change`; `--step` says it outright.
- The templates are a constant in `clerk.py`. `gate` compares every sealed sheet with them and with the settings, so a
  new pass mark, a new gate or a new template text makes the gate refuse the cards sealed before it: finish or write
  those cards again.
- A card frozen without a sheet takes `livingprocess.verdict/0` verdicts. When the settings name `gates`, a new such
  card is not ready: `gate` with a base asks for a sheet unless the card and its lock are unchanged on that base.
- The JSON Schema is `sheet.schema.json` beside this file.
