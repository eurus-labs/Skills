# odd

Run **Outcome-Driven Development (ODD)** as a lightweight standalone workflow: inspect the current codebase (`A`),
clarify intent, observable output (`B`), must-fail cases, hard constraints (`C`), and proof bar in at most one
5-question interview, build freely within those limits (`S`), and verify every criterion with executable evidence.

## Install

```bash
copilot plugin marketplace add eurus-labs/Skills
copilot plugin install odd@eurus-labs
```

In Claude Code:

```bash
claude plugin marketplace add eurus-labs/Skills
claude plugin install odd@eurus-labs
```

## Skills

- **`odd`** - runs the full lightweight ODD loop (inspect -> 1-round interview -> contract -> build -> verify -> handoff).
  Fires on "run ODD", "use outcome-driven development", "interview me on expected output and constraints before building",
  and "build this with ODD".

| You ask for | Use |
| ----------- | --- |
| Full lightweight ODD workflow (interview + contract + build + verify) | `odd` (`odd@eurus-labs`) |
| Direct build or supplied approved plan without an ODD interview | `implement` (`development@eurus-labs`) |
| Frozen card, lock, grading sheet, dual independent judges, and Clerk CI gate | `run-living-process` (`living-process@eurus-labs`) |
| Design advice or written plan without coding | `design-solution` or `write-plan` (`reasoning@eurus-labs`) |
