# design

Design interactive user interfaces around the decision or task they support. Produce a distinct visual concept,
an interaction specification, or a working prototype, depending on the request.

## Install

```bash
copilot plugin marketplace add eurus-labs/Skills
copilot plugin install design@eurus-labs
```

The same plugin also installs in Claude Code:

```bash
claude plugin marketplace add eurus-labs/Skills
claude plugin install design@eurus-labs
```

## Skills

- **`design-interactive-ui`** - design a new interactive UI, rethink the visual and interaction concept of
  an existing product, or make that design into a functional prototype. Fires on "design a visual
  workspace", "make this workflow interactive", or "design and prototype an operations console".
  Choose representations that fit the task, give controls meaningful state changes, and verify the result.

## Notes

- A design-only request yields a design specification. When a working prototype is requested, the skill may
  edit project files or create the requested artifact using available tools and dependencies.
- The skill installs nothing, does not require an internet connection, and reports any rendering or
  interaction tests it could not perform.
- Three public sources of interaction-design inspiration are documented in the skill's
  [inspiration reference](skills/design-interactive-ui/references/inspiration.md).
