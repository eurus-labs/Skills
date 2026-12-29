# Step picture

A small isometric picture that explains a plan or a new design step by step. It is optional and never required for
a card. `scripts/ask_page.py html <ask.md> --picture <steps.json>` draws it into the page as the first closed block,
`Step by step`: one drawing per step, with Back, Next and the step numbers. The page has no script.

The script places everything. You only choose a spot on a 3 by 3 grid for each box.

## Example

```json
{
  "boxes": [
    {"id": "card", "label": "Task card", "x": 0, "y": 1, "shape": "document"},
    {"id": "coder", "label": "Coder", "x": 1, "y": 0},
    {"id": "judge", "label": "Change judge", "x": 2, "y": 1},
    {"id": "log", "label": "Records", "x": 1, "y": 2, "shape": "store"}
  ],
  "arrows": [
    {"from": "card", "to": "coder"},
    {"from": "coder", "to": "judge"},
    {"from": "judge", "to": "log"}
  ],
  "steps": [
    {"name": "Before", "title": "Nobody checks the change",
     "text": "The coder builds the card and the change is merged as it is.",
     "states": {"judge": "hidden", "log": "hidden"}, "active": [["card", "coder"]]},
    {"name": "Change", "title": "A judge reads every change",
     "text": "A second reader compares the change with the card before it can merge.",
     "states": {"judge": "new", "log": "hidden"}, "active": [["coder", "judge"]]},
    {"name": "After", "title": "Each answer is kept",
     "text": "The answer of the judge is written down, so you can read later why a change passed.",
     "states": {"judge": "good", "log": "new"}, "active": [["judge", "log"]]}
  ]
}
```

## Fields

The file is strict JSON in UTF-8: no `NaN`, no comment, no key twice. A field not listed here is refused.

| Where | Field | Required | Value |
|---|---|---|---|
| top | `boxes` | yes | list of 1 to 7 boxes |
| top | `arrows` | yes | list of 0 to 10 arrows |
| top | `steps` | yes | list of 2 to 6 steps |
| box | `id` | yes | a name, unique among the boxes; it is not shown |
| box | `label` | yes | the text under the box, at most 14 characters |
| box | `x`, `y` | yes | the spot, each 0, 1 or 2; one box per spot |
| box | `shape` | no | `box` (default), `document` or `store` |
| arrow | `from`, `to` | yes | ids of two different boxes; one arrow per ordered pair |
| step | `name` | yes | the label of the step's number, at most 12 characters |
| step | `title` | yes | at most 8 words |
| step | `text` | yes | at most 30 words |
| step | `states` | no | box id to `normal` (default), `new`, `good`, `bad` or `hidden` |
| step | `active` | no | list of `[from, to]` pairs of existing arrows that move in this step |

## Spots

`x` goes down to the right and `y` down to the left, so `0,0` is at the top and `2,2` at the bottom. Spots with the
same `x + y` are side by side.

## States

| State | Drawn as |
|---|---|
| `normal` | sand |
| `new` | blue, a plus sign |
| `good` | green, a tick |
| `bad` | red, an exclamation mark, a dashed label frame |
| `hidden` | not drawn, and neither are its arrows; naming one of them in `active` is an error |

## When it is refused

The script prints one line that names the place of the first problem, exits 1 and writes no page. An arrow that
would run through the drawing of a third box is refused too, when at least one step shows both ends of the arrow and
that box together: choose another spot for one of the three boxes. An arrow is drawn in every step that shows both
its ends, so hiding the third box helps only when it is hidden in all of those steps. An arrow between neighbouring
spots, straight or diagonal, is always drawn.
