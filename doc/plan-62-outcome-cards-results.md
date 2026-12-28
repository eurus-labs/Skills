# Plan 62 results: the first two cards after it

Plan 62 (Decision 8) set a bar for the next two cards written as results without exact edits. They are T-60.1 and T-60.2
of plan 60, both on the Clerk and both `owner_only`.

| Measure | Bar | T-60.1 | T-60.2 |
| --- | --- | --- | --- |
| New versions after the first freeze | 0 | 0 | 0 |
| Rounds of the plan judge | at most 2 | 1 (score 0.91) | 1 (score 1.0) |
| Coder runs before the final judge | not set | 1 | 1 |
| Final judge | not set | hold: one wrong result (score 0.94) | pass (score 1.0) |
| Fix runs | at most 1 | 1, shared by both cards | the same one |
| Help from the owner | none | none | none, after approving the card's goal |
| Wrong result found later | none | open: count from the merge on | open: count from the merge on |

The bar is met so far. The last row stays open until the change has been in use.

## What to know when reading this

- The plan judge's notes were handed to the coder as required work. Without them, T-60.1 would have missed cases of its
  own Decision 1.
- The wrong result was in the code and not in the card: the builder narrowed which deleted files count, and the gate then
  skipped a card whose only change was the dropped file. The final judge found it by trying it in real repositories.
- The usage limit of the host cut the fix run after its last change and before its commit. The planning session checked
  and committed the work; there was no second fix run.
- Before the freeze, comparing the drafts with the merged plan 62 replaced one card and corrected one criterion that no
  build could have met. Those changes do not count, because nothing was frozen yet.
- Two cards show whether this works here, not that it is better in general.
