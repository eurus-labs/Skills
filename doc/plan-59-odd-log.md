# Plan 59 — log of assumptions and changes of approach

One line per assumption (A) and per change of approach (C), each with its reason, written as the work went.
"Bad" lines are what went badly or slowed the coder down.

## Before the code

- A: `origin/main` is still the plan's Baseline `c9b47a5`, so the plan's Baseline table is used as written — reason: checked with `git rev-parse origin/main` after a fetch.
- A: "every entry ... whose name ends in `.json`" includes a folder, a broken link and the bare name `.json` — reason: the rule says entry, and `load_verdict` already reports what is not a regular file.
- A: a missing or unreadable verdict folder still means "no verdicts" — reason: `glob` did the same, and without a plan pass the card stays not ready.
- A: a lower-case comparison of the name is enough, no Unicode case folding — reason: no other character lower-cases to a letter of `json`, and case folding would add names such as `x.jſon` that nobody means.
- A: the macOS side files `._*.json` are read too and block if committed — reason: they end in `.json`, so the rule covers them; the gate names them and is in shadow mode.
- C: list the folder with `os.listdir` instead of adding a second `glob` pattern — reason: two patterns still miss `.JSON`, and `glob` also finds nothing when the repository path holds `[`, which is one more way to lose a verdict.

## During the build

- A: the four tests go through `gate` on a card that is first shown to be ready — reason: each result is then caused by the added file alone. Run before the fix, the broken-file and hold tests failed with `ready: true` (5 subtests) and the other two passed.
- C: the hold test tries three names, `.Hold.JSON`, `.hold.json` and `hold.JSON`, not only the card's one — reason: the plan and the card name different cases, and the card judge noted that ignoring case only for dot names would pass.
- C: the broken-file test also tries `.Hidden.JSON` and checks that the owner's approving review still opens the gate — reason: the card's Examples and the plan's Limits name both, and no card check tries them.
- A: non-`.json` names are tested with a `hold` as their content — reason: an empty `.gitkeep` alone would not show that such a file is never read.
- A: the version-pin tests are renamed to `..._0_5_2`; changelog history that says 0.5.1 stays — reason: the card lets only version assertions change.
- A: the plugin README gets one sentence on which files the gate reads — reason: the rule is new behavior a user can hit, and the README is in the card's files.
- A: `.github/verification/features/plugin-living-process.md` is not given the new behavior — reason: it is not in the card's `files:`; left for the owner.
- Bad: nothing checks that all 0.5.1 pins in the README and the gate setup guide moved (AC7 needs one 0.5.2 per file) — reason: a gap the card judge left as required work; checked by hand with `grep`, no 0.5.1 is left in either.
- Bad: `AGENTS.md` plus `CONTRIBUTING.md` did not fit in one tool result and had to be read in a second step — reason: size; a small delay only.
- Bad: the card judge left three gaps as required work, because no card check catches them: the changelog text, every 0.5.1 pin, and the `.hold.json` and `hold.JSON` tests — reason: AC7 looks for a bare `0.5.2` and AC2 tries one name. All three are done; the change judge should still look.

## What the trial records

State when the coder finished; the planner and the change judge add what happens after.

- Cards needed after the first freeze (target 0): 1 — T-59.1 was held and T-59.1-v2 replaced it.
- Card judge rounds: 2 (hold, then pass). Coder runs: 2 — the first was cut off by the account's usage limit after its two commits; the second only finished it.
- Final code judge: a fresh Claude Opus, not Codex as Decision 5 says — reason: the owner's laptop was off.
- Times the owner had to step in, not counting plan approval and merge: none during the coder run; before it, not known to the coder.
- Held-out examples that passed on the first try (target 3 of 3): 3 of 3, run by the planner on 29a0d0c; on the
  Baseline Clerk two of them fail. H1 was only partly held out: the card judge's required work had already told the
  coder to test an upper-case name without a dot.
- Changes of approach logged: 3.
- Went badly, including gaps the judges left as required work: the two "Bad" groups above — the AC7 and AC2 gaps, and the split instruction read; also the time lost to the usage limit (cut off about 09:48 UTC or earlier, resumed 10:31 UTC).
- Tokens and cost: not reported to the coder by the host. The card estimates 3.00 USD with a cap of 5.00 USD; neither plan-judge verdict records a cost.
- Added by the planner: subagent tokens were 132k and 124k for the two card judge rounds and 71k for the finishing
  coder run; the first coder run reported none.
- After the final judge, main moved to plugin 0.6.0, so the plugin became 0.6.1 and only version and release files changed; the card's AC7 (0.5.2 in the plugin manifests) and the change verdict therefore describe the commit before this merge.
