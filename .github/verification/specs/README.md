# Plan hand-off protocol, as a TLA+ model

`HandoffProtocol.tla` models how a plan moves from the planning session to a merged pull request: the user
approves, the planner pushes the approval, a coder subagent implements on the plan's branch, the planner reviews
it, opens the pull request only when every criterion is met, and merges only when the user says so. It models the
design of the protocol, not any code; the rules it models are in `plugins/reasoning/skills/coder-handoff/SKILL.md`
and `AGENTS.md`.

TLC explores every order in which these steps can happen, with up to four re-dispatched runs after the first (review-fix or unfinished; 3 runs on the small tier and 2 on the middle tier make 5), and a stop for a plan or environment cause at any return, and checks the
invariants below in each state. Run it with a `tla2tools.jar` that you already have, version 1.7.4:

```sh
export TLA2TOOLS_JAR=/path/to/tla2tools.jar
cd .github/verification/specs
java -cp "$TLA2TOOLS_JAR" tlc2.TLC -config HandoffProtocol.cfg HandoffProtocol        # No error has been found
java -cp "$TLA2TOOLS_JAR" tlc2.TLC -config HandoffProtocolMutant.cfg HandoffProtocol   # Invariant ... is violated
java -cp "$TLA2TOOLS_JAR" tlc2.TLC -config HandoffProtocolLatePushMutant.cfg HandoffProtocol   # Invariant ... is violated
```

Each mutant config differs from `HandoffProtocol.cfg` in one constant, and TLC must report the invariant that constant
targets as violated; if it does not, that invariant checks nothing:

| Config | Constant set to `TRUE` | TLC must report |
| ------ | ---------------------- | --------------- |
| `HandoffProtocolMutant.cfg` | `AllowEarlyPullRequest`: the planner may open the pull request at any time | `Invariant PullRequestOnlyAfterReviewPassed is violated` |
| `HandoffProtocolLatePushMutant.cfg` | `AllowLatePlannerPush`: the planner may push after the approval push | `Invariant PlannerNeverPushesAfterApproval is violated` |

CI runs all three in the `handoff_spec` job, after downloading the jar and checking its SHA-256. The harness CLI never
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

- In a repository with `.livingprocess/config.json`, `coder-handoff` rule 6 lets the planner push the
  `judge-change` verdicts, and nothing else, after the review passes: before the pull request opens, or when the
  final judge's finding stops it. The model leaves this push out: `PlannerNeverPushesAfterApproval` and `ImplementedOnlyByStatusOnlyCommit` hold for every
  other push of the planner.
- In a repository with `.livingprocess/config.json`, `coder-handoff` step 7 also sends one fix run after the
  final judge, from a branch whose review passed, and hands over a card held twice or a part without a card. The
  model re-dispatches only after a failed review and has no cards, so TLC does not explore these; the planner
  still reviews the fix run before the pull request opens.
- The model has no clock, no second plan and no failed push. It checks the order of the steps, not that a push
  succeeded.
