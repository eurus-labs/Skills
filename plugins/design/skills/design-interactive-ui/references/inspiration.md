# Interaction design inspiration

These public examples suggest ways to turn relationships into interactions. They are conceptual references.
The source evidence below comes from page descriptions and public captions; no detailed visual audit,
performance test, accessibility test or source-code review underpins these notes.

| Source | What is described | Transferable design question |
| --- | --- | --- |
| [Dilum Sanjaya's portfolio](https://dilum.dev/) and [interactive lab](https://dilum.dev/lab) | Interactive experiments spanning science, engineering and games. | Which part of the user's underlying system or mechanism would become easier to understand by direct manipulation? |
| [Designed to Scale](https://designed-to-scale.vercel.app/) | Step-through animated educational diagrams. | Which intermediate states make a cause-and-effect relationship clear, and which should be revealed only on request? |
| [Dilum Sanjaya's public posts, as mirrored](https://www.xitter.gq/DilumSanjaya) | Captions describing game-inspired warehouse operations and turning static interface concepts into functioning apps. | Which real operational decisions benefit from a spatial view or simulation, and which controls need real state behind them? |

## Optional creative directions

These are original adaptations of the described ideas. Choose one if its representation fits the task.

| Pattern | What to draw | Meaningful interaction | When to simplify |
| --- | --- | --- | --- |
| Domain model as a workspace | A focal diagram or canvas of domain objects, their labels and relationships, with a compact inspector for the selected object. | Select or navigate an object to inspect its details; perform a permitted edit and update the object, related summaries and visible feedback together. | Use a table or list when exact record comparison dominates, or provide it as a fallback for narrow screens and dense scenes. |
| Staged cause-and-effect diagram | A central diagram with clearly labeled inputs and outputs, step controls, and a readout of the current stage or values. | Step forward or back, or change an input; show the affected relationship, update the readout, and reset to a known state. | Show ordered still diagrams with explicit values when motion is unavailable or unnecessary; preserve every explanatory state. |
| Game-inspired operations scenario | A plan of the operational space, its entities, constraints and current status, with one task-focused action area. | Choose an action, preview its consequences and constraints, confirm an allowed change, and reflect the outcome; offer undo for reversible actions. Distinguish simulation from live control. | Replace the scene with a status list and explicit action when spatial information is incidental; omit decorative game elements. |

Apply the questions to the user's own domain and make a new composition. For example, an operations
workspace might expose physical constraints, whereas a scheduling problem could be clearer as a timeline.
Keep the semantics, behavior, accessibility and data integrity central. Use an ordinary table when exact
comparison is the main task. Treat the portfolio and posts as sources of ideas, not as evidence that a
particular style or interface is effective. Use original or authorized assets and implementation.
