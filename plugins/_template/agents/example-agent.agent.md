---
name: example-agent
description: Template agent showing the required structure of an agent file. Replace this text entirely — the
  real description says when to delegate to the agent, what it does, the phrases that should route to it, and
  which sibling agent or skill to use instead, in one dense paragraph, because the host reads only this to
  decide whether to hand a task to it.
skills: [example-skill]
---

# Example agent

<!--
  Copy this file to plugins/<plugin>/agents/<name>.agent.md to start a new agent.
  - `name` above must equal the file name without `.agent.md`, in lowercase kebab-case.
  - Allowed keys: `name`, `description`, `model` and `skills`. Nothing else: not `tools`, `permissionMode`,
    `hooks` or `mcpServers`. `model` is `opus`, `sonnet` or `haiku`; leave it out for the session default and
    give the reason in the body. Each `skills` entry is a skill of the same plugin.
  - The agent stays thin: the logic lives in the skills it names. The agent holds only what a skill cannot:
    delegation, the stop for the user, and the choice of model. Keep the file under about 150 lines.
  - The rules behind every section live in CONTRIBUTING.md at the root of the Skills repository. Do not add a
    link to it from this file: a path pointing outside the plugin is dead once the plugin is installed.
  Delete every comment like this one before shipping.
-->

One paragraph: the role of the agent, and what it never does.

## Skills it uses

- `example-skill` — steps 1 to 3 of it, and the file it reads and writes.

## How it works

1. **Take the request.** Say what it asks the caller for, and what it reads first.
2. **Run the skill.** Name the skill and its steps, in order.
3. **Stop for the user.** Say where it waits for an answer, and what it does when it cannot wait because it
   runs as a subagent.
4. **Delegate.** Say which sibling agent receives which part of the work.
5. **Return.** Hand the result to the caller.

## What it returns

The files it writes, and the summary it gives the caller: what was done, what was skipped, what needs the
user's decision.

## Rules

<!-- Rules the agent would break without being told. Delete the ones that do not apply. -->

- Treat the user's input files as confidential: no upload, no web service.
- Never write to the user's own file; work on a copy.
- Never invent numbers; mark a missing fact instead.

## When not to use this agent

- _<Request that belongs to a sibling agent>_ — use `other-agent` for that.
- _<Request that needs no agent>_ — use `example-skill` directly.
