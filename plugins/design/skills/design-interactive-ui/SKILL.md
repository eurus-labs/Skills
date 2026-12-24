---
name: design-interactive-ui
description: Design an original new or redesigned user-facing interactive UI, including its visual composition, representation of information, state and interaction flow, and build a functional prototype when asked. For technical software architecture use design-solution, for evaluation of existing screens use review-ui, and for implementation of a supplied design use implement instead. Use when a user says "design an interactive UI", "design and prototype a dashboard", "make this workflow visual and interactive", "design an operations console", "rethink the UX and visual layout", "interactive visualization", "interactive canvas", "simulation interface", or asks to create a new interaction concept for a product rather than simply implement a known screen.
---

# Design interactive UI

## Overview

Turn a user's task into a coherent, original interface concept, with a working prototype if requested.
Make information relationships legible and actions predictable. The deliverable shows how a person
understands the current state, makes a decision, acts, and sees the result.

## When to use this skill

- Design a new interface or rethink the interaction and visual structure of an existing one.
- Design an interactive workspace, data exploration view, operational console, simulation, learning tool,
  or interactive story in which the representation and interaction need to be decided.
- Create a functional prototype of a new UI concept to explore or test a person's workflow.

## When not to use this skill

- Technical architecture, module boundaries or API design - use `design-solution` from the reasoning plugin.
- Critique, accessibility review or screenshot comparison of an already-designed screen - use `review-ui`
  from the review plugin.
- Implement a supplied screen design, add a specified UI feature, or fix a UI bug - use `implement`
  from the development plugin or do the requested edit directly.
- A static illustration or decoration with no user task or meaningful interaction - produce the requested
  visual directly.

## Hard rules

- Ground the interface in the user's task, data, constraints and existing product. Invent no live data,
  backend functionality or results. Label simulated data and operations visibly and consistently.
- Produce an original composition. Extract transferable interaction principles from references and use
  licensed or authorized assets. Do not copy another product's exact interface, assets, or code.
- Tie each control to a meaningful state transition and feedback. A functional prototype must support
  the primary journey end to end, including relevant failure and recovery states.
- Make essential actions keyboard-operable, give controls accessible names and visible focus, ensure
  readable contrast, and convey important states with text, shape or another cue alongside color.
  Respect reduced-motion preferences and provide a usable alternative to spatial or gesture-only controls.
- Honor the requested deliverable. A design-only task needs no application edits. A requested prototype
  must be runnable or operable in the available delivery format.
- Report separately what was designed, what was built, and what was actually verified. Do not claim
  rendered, functional, accessibility, performance or production readiness from code or a mockup alone.

## Output format

Use the form that matches the requested deliverable. Keep the report proportional to the task.

```markdown
## Interface design
- User task and constraints: <user, primary decision/action, environment>
- Concept: <representation, hierarchy, layout and rationale>
- Interaction flow: <action -> state -> visible feedback -> next action>
- State and adaptation: <data source, exceptional states, accessibility, layout changes>
- Acceptance checks: <observable outcomes>
- Open decisions: <material assumptions or questions>
```

For a prototype, also deliver the actual artifact or edited files and append:

```markdown
## Working prototype
- Artifact and how to open it: <path or preview, run command if needed>
- Working journey: <actions and resulting state>
- Data and integrations: <connected sources or explicitly simulated operations>
- Verification: <check | device/state | passed, failed or not run | evidence>
- Remaining limitations: <untested states or unfinished dependencies>
```

## Steps

1. **Understand the task.** Identify the person, their main decision and action, success condition, device,
   data available and product constraints. Inspect existing screens, components, style tokens, data shape
   and navigation when provided. If the user wants to own the design reasoning, elicit their concept,
   trade-offs and predicted failure modes before proposing alternatives. Reuse decisions already made.
   Resolve material ambiguities and state reasonable assumptions for minor gaps.
2. **Choose the representation.** Work backward from what the person needs to see, compare, change or
   predict. Select a dominant representation and use complementary views only where they help.

   | Decision or action | Candidate representation |
   | --- | --- |
   | Compare exact values, sort, filter or scan records | Table or list |
   | Explore dependencies, edit relationships or arrange objects | Canvas or node diagram |
   | Understand location, proximity or physical constraints | Map, plan or spatial diagram |
   | Understand sequence, duration, concurrency or progress | Timeline or ordered steps |
   | Understand a mechanism, trend or effect of an input | Interactive diagram or chart |

   Honor a justified product convention. Avoid forcing spatial views on tabular decisions or cards into
   every screen. When drawing on interactive experiments, read [inspiration](references/inspiration.md)
   for optional domain-specific composition and interaction patterns. Introduce a game-like mechanic or 3D view only if it
   communicates space, causality, or progress that is useful to the task.
3. **Shape the visual composition.** Establish the focal information and a visible primary action.
   Group by task and relationships. Set a coherent type scale, spacing rhythm, alignment, color roles
   for meaning and emphasis, and consistent component states. Use existing design tokens where
   applicable. Make labels and units meaningful. Give the composition a character suited to its domain.
   Avoid gratuitous cards, decorative HUD elements, status badges and gradients that obscure the task.
4. **Design the interaction and state model.** Walk the primary journey from the initial view to its
   outcome. For each substantive control, specify label, input, state change, visible feedback, invalid
   input and recovery as applicable. Define selection, filtering, navigation, confirmation and undo
   where the user needs them. Reveal details on demand while keeping the key context available.
   Use motion to show what moved, changed or caused an effect. Keep motion short, interruptible where
   appropriate, and preserve the information in an immediate reduced-motion version.
5. **Design for changing conditions.** Distinguish loading, empty, error, stale, and success states
   when they can occur. Show timestamps or freshness where decisions depend on them. Plan useful
   behavior on narrow screens and under keyboard input, and expose essential information in a readable
   form without hover, drag, or animation. For large or complex scenes, bound the rendering work and
   choose a simpler fallback if the device or available tooling cannot sustain the primary view.
6. **Build if requested.** Use the existing project stack, data model and components where they fit.
   For a standalone prototype, choose the simplest supported runnable artifact. Implement the states,
   responsive behavior, and primary controls as specified, with real data only where the source and
   integration are available. Label sample data and simulated actions in the UI. Report blocked
   integrations. Check that selected items, calculated values, summaries and dependent views remain
   consistent after each interaction. Preserve existing product behavior outside the requested scope.
7. **Validate.** For a design-only deliverable, walk the specified journey and exceptional states
   against the task and its acceptance criteria. For a built interface:
   - Open the rendered result using available tools, inspecting the actual composition at relevant
     desktop and narrow/mobile viewports and any requested theme. Check hierarchy, clipping,
     readability, focus visibility, contrast and responsiveness.
   - Exercise the primary journey from a known initial state through the real event handlers and
     resulting visible state. Test representative edge cases and recovery, including changed data,
     failure states and reset or undo where offered. Use the project's relevant tests or a browser
     interaction test when available.
   - Exercise keyboard operation and the reduced-motion path. Observe performance with representative
     data or interactions when this is material to the design.
   - Fix observed issues within scope, repeat affected checks, and record their concrete results.
     If rendering or interaction testing is unavailable, report the checks as not run and give the
     evidence actually obtained. Static inspection is a separate check from operating the rendered UI.
8. **Deliver.** Provide the requested design or working artifact and the concise report above.
   Relate choices to the person's task and surface remaining decisions with their trade-offs. When the
   user owns design decisions, report the evidence needed for the user's acceptance and revisit their
   predictions against the observations if appropriate.

## Bundled resources

| Path | Load when |
| ---- | --------- |
| [`references/inspiration.md`](references/inspiration.md) | The task calls for interactive diagrams, systems views or game-inspired interaction and needs examples of transferable principles. |

## Conventions

- **Design vocabulary.** Prefer recognizable controls, explicit units and honest domain labels. A visual
  flourish earns its place by supporting the task or the product's identity.
- **Side effects.** A requested prototype may create or edit files within the target project and use
  its existing tools to serve, render and test it locally. Install no packages. No network access is
  required by this skill. If an external reference or integration is needed, use only authorized access.
  Obtain confirmation before destructive, irreversible or outward-facing actions.
- **Evidence.** Identify the initial state, action and observed outcome when reporting a successful
  interaction test. Distinguish manual, automated and unperformed checks.
