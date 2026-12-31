# Model choice

This file (`.livingprocess/model-choice.md` in the Skills repository) is the canonical source. Every other copy is made
from it: change this source, then copy it. Never edit a copy.

The vendor documents were checked on 2026-12-24. The effort levels are starting points that have not been benchmarked here.

## How to use it

1. If a script can give the answer, use the script and no model.
2. Take the tier that the process asks for. This table only fills a tier; it never changes which tier a step needs.
3. Use the model and effort listed for the role.
4. The final code is judged by another vendor than the coder's where there is one.
5. No quota left: use another eligible vendor at the same tier if one is available for the role.
6. A wrong result from too little thought: go one effort level up. A wrong result from not understanding the task: go
   one tier up, as the fallback rule in `AGENTS.md` allows.
7. If your plan or tool does not offer a level, use the highest one it offers and say so in the report.

## Default split

GPT Sol coordinates the work and prepares the plan, card, and handoff. A fresh, independent GPT Sol session judges the
plan. GPT Sol also judges the completed change independently. Gemini Helium makes the change and handles fixes.
Use Gemini Neon for difficult or critical implementation. Reserve GPT Astra for critical tasks.

| Work | Tier | Model | Effort |
| --- | --- | --- | --- |
| Coordinate | As required | GPT-6.2 Sol | `medium` |
| Prepare the plan, card, and handoff | strong | GPT-6.2 Sol | `medium` or `high` |
| Independently judge an ordinary plan or card in a fresh session | middle | GPT-6.2 Sol | `medium` or `high` |
| Independently judge a plan or card about security, CI, a gate, or the Clerk in a fresh session | strong | GPT-6.2 Sol | `medium` or `high` |
| Independently judge the completed change | strong | GPT-6.2 Sol | `high` |
| Make the change and handle fixes | middle | Gemini Helium | `medium` |
| Handle difficult or critical implementation | As required | Gemini Neon | `high`, or `xhigh` if needed |
| Escalate critical GPT work | As required | GPT-6.3 Astra | `high`, or `xhigh` if needed |
| Handle large, repeated, fully specified worker tasks | small | Gemini Helium or GPT-6 Luna | `low` for Helium, `high` for Luna |

In `AGENTS.md`, "the strongest reasoning model" is the strong tier, "engineer" the middle one and "worker" the small one.

Gemini Carbon and Gemini Hydrogen are excluded, including as fallbacks. Claude is inactive.

## Sources

- Claude: https://platform.claude.com/docs/en/build-with-claude/effort
- Gemini: https://aistudio.google.com/docs/choosing-a-model and https://antigravity.google/docs/models.md
- GPT: https://learn.chatgpt.com/docs/models
