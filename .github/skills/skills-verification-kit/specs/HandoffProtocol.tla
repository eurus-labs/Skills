---------------------------- MODULE HandoffProtocol ----------------------------
(***************************************************************************)
(* The plan hand-off protocol of this repository: a planning session       *)
(* writes a plan, the user approves it, a coder subagent implements it on  *)
(* the plan's branch, the planner reviews it, opens the pull request, and  *)
(* the user alone says when to merge.                                      *)
(*                                                                         *)
(* This models the protocol's design, not any code. Each invariant is      *)
(* listed in README.md beside the rule it models. Check it with TLC:       *)
(*   java -cp tla2tools.jar tlc2.TLC -config HandoffProtocol.cfg \         *)
(*        HandoffProtocol                                                  *)
(* Two mutant configs show that the invariants can fail. TLC must report  *)
(* a violation for each: HandoffProtocolMutant.cfg sets                    *)
(* AllowEarlyPullRequest to TRUE (PullRequestOnlyAfterReviewPassed), and   *)
(* HandoffProtocolLatePushMutant.cfg sets AllowLatePlannerPush to TRUE     *)
(* (PlannerNeverPushesAfterApproval).                                      *)
(***************************************************************************)
EXTENDS Naturals

CONSTANTS
    AllowEarlyPullRequest,  \* FALSE is the protocol; TRUE is the mutant that opens a pull request any time
    AllowLatePlannerPush,   \* FALSE is the protocol; TRUE is the mutant where the planner pushes after the approval push
    MaxRounds               \* the most runs after the first (review-fix or unfinished) the planner dispatches before it tells the user

ASSUME AllowEarlyPullRequest \in BOOLEAN /\ AllowLatePlannerPush \in BOOLEAN

Statuses     == {"draft", "approved", "implemented"}
CoderStates  == {"idle", "running", "returned"}
Verdicts     == {"unknown", "all", "gaps"}
CommitKinds  == {"none", "status-only", "work"}

VARIABLES
    status,          \* the Status line at the head of the plan's branch
    userApproved,    \* the user said to approve
    approvalPushed,  \* the planner pushed the approval commit
    coder,           \* the coder subagent: idle, running, or returned its report
    hasWork,         \* the current run committed work
    workedAt,        \* every Status the branch had when a run committed work (history)
    lastCommit,      \* the kind of the last commit on the branch
    reviewed,        \* the planner reviewed the branch at its current head
    verdict,         \* the review result: every criterion met (all), or gaps
    rounds,          \* runs dispatched after the first (review-fix and unfinished) so far
    escalated,       \* the planner told the user it cannot close the gaps
    prOpen,          \* the pull request is open
    mergeWord,       \* the user asked to merge
    merged,          \* the pull request is merged
    latePlannerPush  \* the planner pushed after the approval push (history)

vars == <<status, userApproved, approvalPushed, coder, hasWork, workedAt, lastCommit,
          reviewed, verdict, rounds, escalated, prOpen, mergeWord, merged, latePlannerPush>>

TypeOK ==
    /\ status \in Statuses
    /\ userApproved \in BOOLEAN
    /\ approvalPushed \in BOOLEAN
    /\ coder \in CoderStates
    /\ hasWork \in BOOLEAN
    /\ workedAt \subseteq Statuses
    /\ lastCommit \in CommitKinds
    /\ reviewed \in BOOLEAN
    /\ verdict \in Verdicts
    /\ rounds \in 0..MaxRounds
    /\ escalated \in BOOLEAN
    /\ prOpen \in BOOLEAN
    /\ mergeWord \in BOOLEAN
    /\ merged \in BOOLEAN
    /\ latePlannerPush \in BOOLEAN

Init ==
    /\ status = "draft"
    /\ userApproved = FALSE
    /\ approvalPushed = FALSE
    /\ coder = "idle"
    /\ hasWork = FALSE
    /\ workedAt = {}
    /\ lastCommit = "none"
    /\ reviewed = FALSE
    /\ verdict = "unknown"
    /\ rounds = 0
    /\ escalated = FALSE
    /\ prOpen = FALSE
    /\ mergeWord = FALSE
    /\ merged = FALSE
    /\ latePlannerPush = FALSE

(* The planner revises the draft and pushes it. Only an unapproved draft is revised, so this is always a  *)
(* push before the approval push.                                                                          *)
PlannerRevisesDraft ==
    /\ status = "draft"
    /\ ~userApproved
    /\ lastCommit' = "work"
    /\ UNCHANGED <<status, userApproved, approvalPushed, coder, hasWork, workedAt, reviewed, verdict,
                   rounds, escalated, prOpen, mergeWord, merged, latePlannerPush>>

(* The mutant: the planner pushes to the branch after the approval push. Enabled only when the constant *)
(* AllowLatePlannerPush is TRUE, so the protocol itself never takes this step.                          *)
PlannerPushesLate ==
    /\ AllowLatePlannerPush
    /\ approvalPushed
    /\ ~latePlannerPush
    /\ latePlannerPush' = TRUE
    /\ lastCommit' = "work"
    /\ UNCHANGED <<status, userApproved, approvalPushed, coder, hasWork, workedAt, reviewed, verdict,
                   rounds, escalated, prOpen, mergeWord, merged>>

(* Only the user approves; the planner does not approve on its own or on silence. *)
UserApproves ==
    /\ status = "draft"
    /\ ~userApproved
    /\ userApproved' = TRUE
    /\ UNCHANGED <<status, approvalPushed, coder, hasWork, workedAt, lastCommit, reviewed, verdict,
                   rounds, escalated, prOpen, mergeWord, merged, latePlannerPush>>

(* The approval commit changes only the Status line, and is the planner's last push. *)
PlannerPushesApproval ==
    /\ status = "draft"
    /\ userApproved
    /\ ~approvalPushed
    /\ status' = "approved"
    /\ approvalPushed' = TRUE
    /\ lastCommit' = "status-only"
    /\ UNCHANGED <<userApproved, coder, hasWork, workedAt, reviewed, verdict, rounds, escalated,
                   prOpen, mergeWord, merged, latePlannerPush>>

(* The planner dispatches the first run. Later runs go through the re-dispatch steps below. *)
Dispatch ==
    /\ status = "approved"
    /\ coder = "idle"
    /\ ~prOpen
    /\ coder' = "running"
    /\ hasWork' = FALSE
    /\ UNCHANGED <<status, userApproved, approvalPushed, workedAt, lastCommit, reviewed, verdict,
                   rounds, escalated, prOpen, mergeWord, merged, latePlannerPush>>

(* A run dispatched on an implemented branch to close review gaps starts by setting Status back to *)
(* approved, in a commit that changes only that line.                                              *)
CoderReopens ==
    /\ coder = "running"
    /\ status = "implemented"
    /\ rounds > 0
    /\ status' = "approved"
    /\ lastCommit' = "status-only"
    /\ UNCHANGED <<userApproved, approvalPushed, coder, hasWork, workedAt, reviewed, verdict, rounds,
                   escalated, prOpen, mergeWord, merged, latePlannerPush>>

(* The coder works only while Status is approved. *)
CoderWorks ==
    /\ coder = "running"
    /\ status = "approved"
    /\ hasWork' = TRUE
    /\ workedAt' = workedAt \cup {status}
    /\ lastCommit' = "work"
    /\ UNCHANGED <<status, userApproved, approvalPushed, coder, reviewed, verdict, rounds, escalated,
                   prOpen, mergeWord, merged, latePlannerPush>>

(* The coder's last commit changes only the Status line, to implemented. *)
CoderFinishes ==
    /\ coder = "running"
    /\ status = "approved"
    /\ hasWork
    /\ status' = "implemented"
    /\ lastCommit' = "status-only"
    /\ coder' = "returned"
    /\ UNCHANGED <<userApproved, approvalPushed, hasWork, workedAt, reviewed, verdict, rounds, escalated,
                   prOpen, mergeWord, merged, latePlannerPush>>

(* The coder can return without finishing: Status stays approved. *)
CoderReturnsUnfinished ==
    /\ coder = "running"
    /\ status = "approved"
    /\ coder' = "returned"
    /\ UNCHANGED <<status, userApproved, approvalPushed, hasWork, workedAt, lastCommit, reviewed, verdict,
                   rounds, escalated, prOpen, mergeWord, merged, latePlannerPush>>

(* An unfinished return is not reviewed. It counts as a failed run, and while the budget lasts the *)
(* planner re-dispatches it on the same branch with the gaps; the planner pushes nothing.          *)
PlannerRedispatchesUnfinished ==
    /\ coder = "returned"
    /\ status = "approved"
    /\ rounds < MaxRounds
    /\ ~prOpen
    /\ ~escalated
    /\ coder' = "running"
    /\ rounds' = rounds + 1
    /\ hasWork' = FALSE
    /\ UNCHANGED <<status, userApproved, approvalPushed, workedAt, lastCommit, reviewed, verdict,
                   escalated, prOpen, mergeWord, merged, latePlannerPush>>

(* The planner reviews only at implemented, and review changes nothing on the branch. *)
PlannerReviews ==
    /\ coder = "returned"
    /\ status = "implemented"
    /\ ~reviewed
    /\ ~prOpen
    /\ reviewed' = TRUE
    /\ verdict' \in {"all", "gaps"}
    /\ UNCHANGED <<status, userApproved, approvalPushed, coder, hasWork, workedAt, lastCommit, rounds,
                   escalated, prOpen, mergeWord, merged, latePlannerPush>>

(* Gaps go to a new run on the same branch; the planner pushes nothing. *)
PlannerRedispatches ==
    /\ reviewed
    /\ verdict = "gaps"
    /\ rounds < MaxRounds
    /\ ~prOpen
    /\ ~escalated
    /\ coder = "returned"
    /\ coder' = "running"
    /\ rounds' = rounds + 1
    /\ reviewed' = FALSE
    /\ verdict' = "unknown"
    /\ hasWork' = FALSE
    /\ UNCHANGED <<status, userApproved, approvalPushed, workedAt, lastCommit, escalated, prOpen,
                   mergeWord, merged, latePlannerPush>>

(* The budget is spent: after an unfinished run or a review with gaps, the planner tells the user. *)
PlannerEscalates ==
    /\ \/ /\ reviewed
          /\ verdict = "gaps"
       \/ /\ coder = "returned"
          /\ status = "approved"
    /\ rounds = MaxRounds
    /\ ~escalated
    /\ escalated' = TRUE
    /\ UNCHANGED <<status, userApproved, approvalPushed, coder, hasWork, workedAt, lastCommit, reviewed,
                   verdict, rounds, prOpen, mergeWord, merged, latePlannerPush>>

(* A failed run whose cause is the plan or the environment is not retried: the planner stops before  *)
(* any pull request and tells the user. It is the same end state as the budget stop.                *)
PlannerStopsOnCause ==
    /\ coder = "returned"
    /\ ~prOpen
    /\ ~escalated
    /\ \/ status = "approved"
       \/ /\ reviewed
          /\ verdict = "gaps"
    /\ escalated' = TRUE
    /\ UNCHANGED <<status, userApproved, approvalPushed, coder, hasWork, workedAt, lastCommit, reviewed,
                   verdict, rounds, prOpen, mergeWord, merged, latePlannerPush>>

(* The pull request opens at implemented, after a review in which every criterion was met. *)
PlannerOpensPullRequest ==
    /\ ~prOpen
    /\ \/ /\ status = "implemented"
          /\ coder = "returned"
          /\ reviewed
          /\ verdict = "all"
       \/ AllowEarlyPullRequest
    /\ prOpen' = TRUE
    /\ UNCHANGED <<status, userApproved, approvalPushed, coder, hasWork, workedAt, lastCommit, reviewed,
                   verdict, rounds, escalated, mergeWord, merged, latePlannerPush>>

(* The user's word to merge, and the merge it allows. *)
UserSaysMerge ==
    /\ prOpen
    /\ ~mergeWord
    /\ mergeWord' = TRUE
    /\ UNCHANGED <<status, userApproved, approvalPushed, coder, hasWork, workedAt, lastCommit, reviewed,
                   verdict, rounds, escalated, prOpen, merged, latePlannerPush>>

PlannerMerges ==
    /\ prOpen
    /\ mergeWord
    /\ ~merged
    /\ merged' = TRUE
    /\ UNCHANGED <<status, userApproved, approvalPushed, coder, hasWork, workedAt, lastCommit, reviewed,
                   verdict, rounds, escalated, prOpen, mergeWord, latePlannerPush>>

(* The protocol is over when the pull request is merged or the planner has told the user it is stuck; *)
(* this keeps TLC from reporting that end as a deadlock.                                               *)
Finished ==
    /\ merged \/ escalated
    /\ UNCHANGED vars

Next ==
    \/ PlannerRevisesDraft
    \/ PlannerPushesLate
    \/ UserApproves
    \/ PlannerPushesApproval
    \/ Dispatch
    \/ CoderReopens
    \/ CoderWorks
    \/ CoderFinishes
    \/ CoderReturnsUnfinished
    \/ PlannerRedispatchesUnfinished
    \/ PlannerReviews
    \/ PlannerRedispatches
    \/ PlannerEscalates
    \/ PlannerStopsOnCause
    \/ PlannerOpensPullRequest
    \/ UserSaysMerge
    \/ PlannerMerges
    \/ Finished

Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------
(* Invariants *)

\* A run does work only while Status is approved. A run dispatched on an implemented branch first
\* sets Status back to approved (CoderReopens); until then it does nothing.
CoderStartsOnlyWhenApproved == workedAt \subseteq {"approved"}

\* The planner's push after the approval push is the thing that must never happen. Only
\* PlannerPushesLate can set it, and only when AllowLatePlannerPush is TRUE.
PlannerNeverPushesAfterApproval == ~latePlannerPush

\* The pull request is open only at implemented, with every criterion met.
PullRequestOnlyAfterReviewPassed == prOpen => (status = "implemented" /\ verdict = "all")

\* Only the user's word merges.
MergeOnlyOnUserWord == merged => mergeWord

\* implemented is set only by a commit that changes nothing but the Status line.
ImplementedOnlyByStatusOnlyCommit == status = "implemented" => lastCommit = "status-only"

=============================================================================
