# Model choice

The source of this file is `.livingprocess/model-choice.md` in the LivingProcess repository. Every other copy is made
from it: change the source, then copy it. Never edit a copy.

Checked against the vendors' documents on 2026-12-24; Gemini column updated on 2026-12-28 to remove Carbon and Hydrogen. The levels are starting points that were not measured here, and the Gemini and GPT columns were not yet tried in this process.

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
| Judge a card or final code on security, CI, a gate or the Clerk | strong | Opus 5.6, `xhigh` | Neon, `xhigh` | GPT-6.3 Astra, `xhigh` |
| Plan, card, hand-off | strong | Opus 5.6, `high` | Neon, `high` | GPT-6.3 Astra, `medium` |
| Judge other final code | strong | Opus 5.6, `high` | Neon, `high` | GPT-6.3 Astra, `high` |
| Write code | middle | Sonnet 5.6, `high` | Helium, `high` | GPT-6.2 Sol, `high` |
| Judge an ordinary card | middle | Sonnet 5.6, `medium` | Helium, `medium` | GPT-6.2 Sol, `medium` |
| Large, repeated, fully specified work | small | Haiku 5.5, `medium` | Helium, `low` | GPT-6 Luna, `high` |

In `AGENTS.md`, "the strongest reasoning model" is the strong tier, "engineer" the middle one and "worker" the small one.

Do not use Gemini Carbon or Gemini Hydrogen (including as fallbacks); use only Gemini Neon and Gemini Helium from the Gemini column.
Default split set by the owner on 2026-12-28: Gemini (Neon for planning, Helium for coding) handles building; GPT (Sol/Astra) handles independent judging only.

## Sources

- Claude: https://platform.claude.com/docs/en/build-with-claude/effort
- Gemini: https://aistudio.google.com/docs/choosing-a-model and https://antigravity.google/docs/models.md
- GPT: https://learn.chatgpt.com/docs/models
