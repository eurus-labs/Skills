# Plan 63 — One model table for every repository

Status: implemented
Date: 2026-12-24
Branch: `feat/living-process-model-table`
Baseline: `main` at `80d00488fe328c0d0d2013105cbeea6ea29f665c`
Target: `AGENTS.md` and `.livingprocess/model-choice.md` in four repositories; `plugins/living-process/skills/run-living-process/scripts/setup_repo.py`
Coder: middle tier (Sonnet) — short texts given below, then one small script mode with tests

## Goal

The process says which tier a step needs (strong, middle, small, script) and names no model. The owner's choice of
model and reasoning effort for each tier lives only in chat, so an agent in a repository cannot see it. When this is
done, one file holds that table for Claude, Gemini and GPT, every repository has the same copy, every `AGENTS.md`
points to it, and one command copies it or reports an old copy. It works with any tool that reads `AGENTS.md`.

## Decisions

1. **The source is `.livingprocess/model-choice.md` in LivingProcess**, and the copy has the same path in Skills,
   LivingOS and LivingAgent. The Clerk already treats every file in `.livingprocess/` as `owner_only`, so no agent can
   quietly give itself a weaker judge, and the pointer line is the same everywhere. Rejected: `org/model-choice.md`,
   proposed first, because it needs a change of the gate's config to be protected and a different pointer in one
   repository.
2. **A copy is byte for byte the source.** The head of the source already says where to edit, so nothing is added while
   copying and a check is a plain comparison. Rejected: a header added to each copy, because then a check must strip it.
3. **The shipped texts stay generic** (plan 62, Decision 12). No skill, agent, plugin README or `spec/` text gets a
   model name or this table. `.livingprocess/` is not part of an installed plugin.
4. **The table fills tiers; it sets no rule.** Which tier a step needs stays in `run-living-process`. Where the table and
   a rule differ, the rule wins. Rejected: moving the tier rules into the table, because then two texts can disagree.
5. **`AGENTS.md` gets no new line.** The last line of "Choosing a Model" is extended. The files have 117 to 120 lines
   and their limit is 120. Rejected: the table inside `AGENTS.md`, because every session would read all of it.
6. **The table says nothing about the owner's plans or subscriptions.** Skills is public. A plan's limit is written in
   general: "use the highest level your plan allows".
7. **`setup_repo.py` gets its own mode, `--model-table <file>`.** It reads a local file, writes only
   `.livingprocess/model-choice.md`, and with `--check` writes nothing. It cannot be used with `--update`. Rejected:
   making it part of `--update`, because in LivingAgent that would also replace Clerk 0.3.0 and add a CI workflow that
   is deferred; a new script, because this one already refuses symlinks and paths outside the repository.
8. **The script makes no network call and opens no pull request.** The person or agent that runs it does. Rejected: a
   GitHub workflow that opens the pull requests, because LivingProcess is private and the workflow would need a token
   that can write to every repository.
9. **Two parts.** Part 1 is text only and starts at approval. Part 2 changes code and waits until the open repair of
   the Clerk (`fix/living-process-after-final-review`) is merged. If Part 2 is never built, Part 1 still works: the copy
   is then made with a plain file copy.
10. **Skills holds a copy too,** although the repository is public (the owner, 24 Dec). The table has only public model
    names. Rejected: leaving Skills out, because an agent that works there would not see the table.

### The table

This exact text is the wanted content of the source file.

```markdown
# Model choice

The source of this file is `.livingprocess/model-choice.md` in the LivingProcess repository. Every other copy is made
from it: change the source, then copy it. Never edit a copy.

Checked against the vendors' documents on 2026-12-24. The levels are starting points that were not measured here, and
the Gemini and GPT columns were not yet tried in this process.

## How to use it

1. If a script can give the answer, use the script and no model.
2. Take the tier that the process asks for. This table only fills a tier; it never changes which tier a step needs.
3. Take the column of the model you can run. A tool that runs models of several vendors uses the column of the model.
4. The final code is judged by another vendor than the coder's where there is one.
5. No quota left: take another vendor in the same row, not a lower row.
6. A wrong result from too little thought: go one effort level up. A wrong result from not understanding the task: go
   one tier up, as the fallback rule in `AGENTS.md` allows.
7. If your plan or tool does not offer a level, use the highest one it offers and say so in the report.

## The table

| Work | Tier | Claude | Gemini | GPT |
| --- | --- | --- | --- | --- |
| Judge a card or final code on security, CI, a gate or the Clerk | strong | Opus 5.6, `xhigh` | Carbon, `high` | GPT-6.3 Astra, `xhigh` |
| Plan, card, hand-off | strong | Opus 5.6, `high` | Neon, `high` | GPT-6.3 Astra, `medium` |
| Judge other final code | strong | Opus 5.6, `high` | Neon, `high` | GPT-6.3 Astra, `high` |
| Write code | middle | Sonnet 5.6, `high` | Helium, `high` | GPT-6.2 Sol, `high` |
| Judge an ordinary card | middle | Sonnet 5.6, `medium` | Helium, `medium` | GPT-6.2 Sol, `medium` |
| Large, repeated, fully specified work | small | Haiku 5.5, `medium` | Helium, `low` | GPT-6 Luna, `high` |

In `AGENTS.md`, "the strongest reasoning model" is the strong tier, "engineer" the middle one and "worker" the small one.

## Sources

- Claude: https://platform.claude.com/docs/en/build-with-claude/effort
- Gemini: https://aistudio.google.com/docs/choosing-a-model and https://antigravity.google/docs/models.md
- GPT: https://learn.chatgpt.com/docs/models
```

It differs in one cell from the table the owner saw in chat: the small tier of Gemini was Hydrogen and is now Helium at
`low`, because Google's guide lists Hydrogen as a model to move away from, to Helium.

The pointer replaces the last line of "Choosing a Model" in all four `AGENTS.md` files:

```markdown
- When proposing work, name the model and reasoning effort chosen for each part and why. `.livingprocess/model-choice.md` lists them per tier and vendor; where it and a rule here differ, the rule wins.
```

## Approach (open)

- Part 1: write the source and the pointer in LivingProcess, copy the file to the other three, change their pointer
  line, and open one pull request per repository. Merge LivingProcess first.
- Part 2: in `main()`, handle `--model-table` before `load_sources()`. Give `unsafe_paths()` the list of paths to look
  at instead of its fixed one. Reuse `read_bytes`, `write_bytes`, and the words `OK`, `MISSING`, `MISMATCH`, `created`,
  `updated`, `unchanged` and `REFUSED`.
- The command for one repository, the same in PowerShell and in a Linux shell:
  `python <skills>/plugins/living-process/skills/run-living-process/scripts/setup_repo.py --root <repo> --model-table <LivingProcess>/.livingprocess/model-choice.md`

| Part of the work | Model | Why |
| --- | --- | --- |
| Plan, card, review of Part 1 | Opus, `high` | judgment |
| Texts of Part 1, code of Part 2 | Sonnet, `high` | the exact text or behavior is given |
| Judge the card and the final code of Part 2 | a fresh Opus, `xhigh`, or another vendor's strong model | the script installs the gate |
| Copy and compare | script | one right answer |

No paid eval is run. The rough size is 0.3 to 0.5 million tokens, nearly all in Part 2; this is a guess.

## Task cards

- Part 1 — no card, because it is text that the plan gives word for word, it changes no rule and no gate, and the owner
  reviews each pull request (`AGENTS.md` and `.livingprocess/` are `owner_only`).
- Part 2 — one card. `setup_repo.py` installs the gate, so it is never small. The card is written after the Clerk repair
  merges, because a newer Clerk refuses a sheet sealed by an older one.

## Scope

In:

- LivingProcess: `.livingprocess/model-choice.md` (source), `AGENTS.md`
- Skills, LivingOS, LivingAgent: `.livingprocess/model-choice.md` (copy), `AGENTS.md`
- Skills, Part 2: `setup_repo.py`, its tests, the setup section of `run-living-process/SKILL.md`,
  `doc/living-process-gate-setup.md`, the plugin's version, README and changelog

Out:

- The Clerk, the CI workflow, `config.json`, `spec/` and the tier rules.
- The Clerk update of LivingAgent.
- Starting a model automatically from the table. An agent or a person reads it.
- Measuring the levels. That needs paid runs and the owner's yes.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `setup_repo.py`: `SOURCES` come only from the plugin's own folder; no network call | keep; the new mode reads one more local file |
| `setup_repo.py --update` replaces `clerk.py` and the workflow | keep unchanged |
| `unsafe_paths()` checks a fixed list of paths | change so that the new mode checks its one path the same way |
| `AGENTS.md`, last line of "Choosing a Model", the same text in all four repositories | replace with the pointer |
| Clerk: a file in `.livingprocess/` needs a person | keep; tried on a copy of LivingOS with Clerk 0.6.0: "an owner_only file changed: .livingprocess/model-choice.md; a person must approve" |
| `tests/test_instructions.py`: Skills' `AGENTS.md` stays under 120 lines | keep |

## Tech stack and constraints

Default: standard library only, Python 3.12+, English only, no owner's name in any file.

## Acceptance criteria

Part 1, with the four clones side by side:

- [ ] The three copies are the source, byte for byte — checked by `git diff --no-index --exit-code LivingProcess/.livingprocess/model-choice.md <repo>/.livingprocess/model-choice.md` for each `<repo>`
- [ ] Each `AGENTS.md` names the file exactly once and has as many lines as before — checked by `grep -c "model-choice.md" <repo>/AGENTS.md` and `git diff --stat origin/main -- AGENTS.md` (1 insertion, 1 deletion)
- [ ] No shipped text gained a model name — checked by `git diff --exit-code origin/main -- plugins/ shared/` in Skills for the Part 1 change

Part 2:

- [ ] The new mode creates or updates only the table; no other file in the repository changes — checked by a new test in `tests/test_living_process.py`
- [ ] `--check --model-table <file>` returns 0 for an equal copy and 1 for an old or missing one, and writes nothing — checked by a new test
- [ ] Failure: a missing source, or `--update` together with `--model-table`, returns 2 and writes nothing — checked by a new test
- [ ] Failure: a symlink at the target or at `.livingprocess` is refused and nothing is written — checked by a new case in `TestSetupSymlink`
- [ ] `--update` and plain setup behave as before — checked by `python3 -m unittest tests.test_living_process`
- [ ] The repository's checks pass — checked by `python3 tools/validate.py`

## Risks

| Risk | How it is handled |
| --- | --- |
| The table gets old when a vendor ships a model | The date is at the top; one edit of the source and one command per repository |
| Someone edits a copy | The head says not to; `--check` finds it; the next copy replaces it |
| The Gemini and GPT columns are untested in this process | The file says so; change a cell after the first real results |
| An agent does not open the file | The pointer sits in the rule about naming the model, so a proposal without a model and effort shows it was skipped |
| The planner's tool ends on 26 Dec before Part 2 | Part 1 does not need Part 2 |

## Open questions

None.
