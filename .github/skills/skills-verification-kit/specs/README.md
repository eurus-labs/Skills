# Plan hand-off protocol, as a TLA+ model

`HandoffProtocol.tla` models how a plan moves from the planning session to a merged pull request: the user
approves, the planner pushes the approval, a coder subagent implements on the plan's branch, the planner reviews
it, opens the pull request only when every criterion is met, and merges only when the user says so. It models the
design of the protocol, not any code; the rules it models are in `plugins/reasoning/skills/coder-handoff/SKILL.md`
and `AGENTS.md`.

TLC explores every order in which these steps can happen, with up to two review-fix rounds, and checks the
invariants below in each state. Run it with a `tla2tools.jar` that you already have, version 1.7.4:

```sh
export TLA2TOOLS_JAR=/path/to/tla2tools.jar
cd .github/skills/skills-verification-kit/specs
java -cp "$TLA2TOOLS_JAR" tlc2.TLC -config HandoffProtocol.cfg HandoffProtocol        # No error has been found
java -cp "$TLA2TOOLS_JAR" tlc2.TLC -config HandoffProtocolMutant.cfg HandoffProtocol   # Invariant ... is violated
```

`HandoffProtocolMutant.cfg` differs only in `AllowEarlyPullRequest = TRUE`. TLC must report
`PullRequestOnlyAfterReviewPassed` as violated for it; if it does not, the invariant checks nothing.

CI runs both in the `handoff_spec` job, after downloading the jar and checking its SHA-256. The kit's CLI never
downloads: `check tlc` is `not run` unless `java` exists and `TLA2TOOLS_JAR` names a file with that hash.
`tests/test_handoff_spec.py` holds the `Status` values and this table to the spec.

## Invariants

| Invariant | What it says | Rule it models |
| --------- | ------------ | -------------- |
| `TypeOK` | Every variable keeps its declared type; a typing check, not a rule. | none |
| `CoderStartsOnlyWhenApproved` | A run commits work only while `Status` is `approved`. A run dispatched on an `implemented` branch first sets `Status` back to `approved` and does nothing before that. | `AGENTS.md`: the coder "starts only when `Status` is `approved`"; `coder-handoff` rule 4 |
| `PlannerNeverPushesAfterApproval` | The planner pushes nothing to the branch after the approval push. | `AGENTS.md`: the planning session "then stops pushing to it"; `coder-handoff` rules 1 and 6 |
| `PullRequestOnlyAfterReviewPassed` | The pull request is open only at `implemented`, with every criterion met. | `AGENTS.md`: the planning session "opens the pull request only when all are met"; `coder-handoff` rule 5 and step 7 |
| `MergeOnlyOnUserWord` | The pull request merges only after the user asked. | `AGENTS.md`: the planning session "merges only when the user asks"; `coder-handoff` rule 5 and step 8 |
| `ImplementedOnlyByStatusOnlyCommit` | `Status` is `implemented` only when the last commit changed nothing but the `Status` line. | `AGENTS.md`: the coder's "last commit change only `Status` to `implemented`"; `coder-handoff` Overview |

## Where the model and the text differ

- `coder-handoff` step 6 tells a run dispatched to close review gaps that `Status` already says `implemented` and to
  leave it alone. The model follows plan 43, Decision 11: that run sets `Status` back to `approved` in a
  `Status`-only commit, fixes the gaps, then makes the `Status`-only `implemented` commit. That is what keeps
  `CoderStartsOnlyWhenApproved` true in the review-fix loop. If the text and the model should agree, one of them
  changes in a plan of its own.
- The model has no clock, no second plan and no failed push. It checks the order of the steps, not that a push
  succeeded.
