# docs

Write verified repository documentation and prepare presentations and workflow slides on your company template.

## Install

```bash
copilot plugin install docs@eurus-labs
```

In Claude Code:

```bash
claude plugin install docs@eurus-labs
```

## Skills

| Skill | What it does |
| ----- | ------------ |
| [`document-codebase`](skills/document-codebase/SKILL.md) | Write architecture docs, a product manual, or template-driven docs with `file:line` citations and verified dependency evidence. |
| [`plan-presentation`](skills/plan-presentation/SKILL.md) | Plan a talk, audience goals, and slide outline before building slides. |
| [`build-deck`](skills/build-deck/SKILL.md) | Build slides on your company `.pptx` template without breaking its layout or theme. |
| [`verify-deck`](skills/verify-deck/SKILL.md) | Check a built `.pptx` deck structurally and visually. |
| [`validate-presentation`](skills/validate-presentation/SKILL.md) | Validate a talk for its audience and prepare Q&A notes. |
| [`workflow-slides-blocks`](skills/workflow-slides-blocks/SKILL.md) | Draw workflow or process slides as framed icon blocks. |

## Agents

- `agents/presentation-orchestrator.agent.md`
- `agents/presentation-planner.agent.md`
- `agents/presentation-builder.agent.md`
- `agents/presentation-reviewer.agent.md`

## Safety & Requirements

Bundled scripts never install packages. The presentation skills require `python-pptx`, `Pillow`, and `defusedxml` (and optionally LibreOffice for slide thumbnails), which they never install. See [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) for notices carried from the merged `presentation` plugin.

Consolidates the former `docs` and `presentation` plugins.
