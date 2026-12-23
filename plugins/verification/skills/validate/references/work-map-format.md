# The work-map file

A work map is a Markdown file a person writes by hand. `scripts/work_map.py check` reads it and never writes
it. The default place is `.github/verification/work-map.md` in the repository where `validate` runs.

## Example

```markdown
# Work map

## W-1 Judges grade badly
Problem: "The plan-judge misses errors and gives a different answer each round." (owner, 2026-12-19)
Done when: the judge lists all findings in one pass; after 2 holds the owner decides
Plans: northwind-tools/checkout:doc/plan-52-one-run-check.md, northwind-tools/checkout:doc/plan-53-consistent-judge.md@feat/consistent-judge
Confirmed: owner, 2026-12-20

## W-2 Random branches in billing
Problem: "Agents create branches everywhere in billing." (owner, 2026-12-20)
No plan: small change, AGENTS.md only
PRs: northwind-tools/billing#1
```

## Lines

A file holds, in this order:

- at most one title line, which starts with `# ` and comes before the first problem;
- one or more problems. A problem starts with `## <id> <title>`. The id is ASCII letters, digits, `.`, `_` or
  `-`, its first character is a letter or a digit (`W-1`), and each id is used once;
- under a problem, one `Key: value` line per key, each key at most once. A value is never empty and never wraps
  onto a second line.

Blank lines are ignored. Any other line stops the run.

## Keys

| Key | Required | Value |
| --- | --- | --- |
| `Problem:` | yes | What hurts, as a quote with its source. |
| `Done when:` | no | What has to be true for the problem to be gone. |
| `Plans:` | no | Plan refs, separated by commas. |
| `No plan:` | no | Why there is no plan. Not allowed together with `Plans:`, and it needs `PRs:` to pass. |
| `PRs:` | no | PR refs, separated by commas, for work that has no plan or a PR on another branch. |
| `Confirmed:` | no | Who confirmed that the pain is gone, and when. Only a person writes this line. |

## Refs

- **Plan ref:** `<owner>/<repo>:<path>[@<ref>]`. Without `@<ref>` the plan is read from the repository's default
  branch. A plan that is not merged yet needs `@<its branch>`.
- **PR ref:** `<owner>/<repo>#<number>`.

A path or `@<ref>` may hold ASCII letters, digits and `. _ / + -`. It must not start with `-` or `/`, end with
`/`, or hold `..`, `//` or a `.` folder. So a space, `&`, `?`, `#` or a full URL does not parse. This keeps
text from the map from changing what is asked of GitHub.

## Errors

A file that does not parse ends the run with exit code 3, and the message names the line: a map with no problem
(line 1), a heading without id or title, a repeated id or key, an unknown key or line, an empty value, a ref
that does not match the forms above, a problem without `Problem:`, or `Plans:` together with `No plan:`.

## Result

The run writes one file, `work-map.html`, prints the result as one line of JSON, then the page's path. Exit code
0 is `validated` (every problem solved), 1 is `failed` (a problem is broken), 2 is `validation incomplete`, and
3 means nothing could be checked. The script calls `gh api --method GET` only, and only for repositories the
map names. `--save FILE` records the answers, `--offline FILE` replays them without `gh`, and `--out DIR` chooses
the folder of the page.
