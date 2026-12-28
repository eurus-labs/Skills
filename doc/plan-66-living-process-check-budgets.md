# Plan 66 — Bound and explain LivingProcess check runs

Status: draft
Date: 2026-12-28
Branch: `feat/living-process-check-budgets`
Baseline: `main` at `90280c9dd050e1edb89441fd15bc1a4f57d84a86`
Target: `shared/scripts/clerk.py`, its generated and installed copies, and the existing Clerk tests
Coder: middle tier, with Gemini Helium Medium proposed for the implementation after approval and sign-in

## Goal

Let the owner give a slow check enough time and tell what stopped it, while preserving the evidence required for a pass.
In the reported 0.8.0 pilot, 126 of 126 tests passed in about 136 seconds, but the 120-second Clerk check timed out and
the result was held. Those pilot figures were supplied by the owner and have not been rerun for this plan.

## Decisions

1. Put the per-check limit in owner-controlled Clerk configuration. An absent setting keeps 120 seconds. Accept
   only positive whole seconds within a safe ceiling. Use the trusted base configuration where CI already uses it.
   Keeping a fixed 120 seconds leaves the pilot failure in place. A card or PR-head config would let the change set
   the conditions for its own verification.
2. Apply the same per-check policy to packet checks on head and base, card lint and freeze checks, verdict checking
   and undo. Undo also keeps its existing aggregate deadline. Its work gets the smaller of the per-check limit and
   the remaining budget. When that budget runs out, report unfinished work. Raising only the packet timeout would
   leave equivalent checks failing or collecting incomplete evidence in other paths.
3. Report a stable reason and measured duration for an attempt, while preserving verdict result words, scores,
   exit conventions, and readable evidence. A timeout or process failure remains incomplete and cannot become PASS.
   A command's nonzero exit and a trusted evidence or specification failure must remain distinguishable. A new
   verdict format would force a migration with no benefit to the gate.
4. Keep CI evidence on the existing `expect ci` path. It must verify the open PR, the exact head and the newest
   matching workflow run, and reject missing, pending, failed or stale evidence. A green run elsewhere cannot
   satisfy the current head. Keep shadow mode and current gate and review requirements.

## Approach (open)

- Add one optional `check_timeout_seconds` field through `load_config`. Proposed range is 1 through 300 seconds.
  Test the pilot case with a 180-second setting. Leave shipping and repository defaults at 120, and reject invalid
  values explicitly. Read the trusted config before entering a clean copy so that a card command or checked-out
  branch cannot override the current run. The same policy applies to both commits in a comparison.
- Reuse the existing execution helpers. Record elapsed time from a monotonic clock, the effective limit and a known
  exit code alongside the current diagnostics. Add the metadata to the existing packet or undo result where the
  attempt is already reported. Distinguish `CHECK_TIMEOUT`, `PROCESS_ERROR`, `NONZERO_EXIT`, and
  `EVIDENCE_FAILURE`. Use the trusted `expect` helper's exit contract for the last category. Preserve exit 1 for a
  false claim and exit 2 for helper or usage errors. An arbitrary test's output cannot classify itself as evidence.
- Audit the remaining-budget calculation before old-code, head and mutation checks in `undo`, including the packet's
  cached results and the quick/slow check split. Preserve the current positive explicit `--max-seconds` override
  and its 240-second default. Stop scheduling further work at the deadline, bound subprocess work within undo by the
  remaining time, and preserve clean-copy and child-process cleanup. Distinguish aggregate exhaustion in the existing
  reason text. Packet head/base checks performed before undo remain governed by their own per-check limit.
- Keep retries operator-driven. Preserve the first failure and timing. Once the owner selects a valid budget or
  fixes a transient environment problem, rerun the same frozen check with evidence tied to the same head. Any
  repeated failure, unresolved evidence failure or incomplete undo remains visible under the current hold rules.
- Regenerate the declared Clerk copies and update the installed Skills copy through the existing update flow.
  Document the new setting where Clerk configuration is documented. Legacy configs and sealed cards work without
  edits. Before rollout, leave the optional key absent until the Clerk on the trusted base understands it, then use
  the existing owner-controlled config review to opt in. Roll back the override by removing the key.

## Task cards

- One Clerk card, with an independent strong-tier plan judge and change judge. Resolve the policy choices below
  before freezing the card. The draft plan has no frozen card or verdict yet.

## Scope

In: the shared Clerk, its existing copies, configuration documentation and regression cases in the existing Clerk
test files. Use the existing verification suite and release/materialization paths. The later implementation needs
the existing owner review for installed Clerk changes or a repository settings change.

Out: automatic retries, new workflows, framework or telemetry, release rollout, model routing, changes to pass
thresholds or approval rules, enabling enforce mode, and a live Gemini run as an acceptance test.

## Baseline

| Existing | Keep or change |
| --- | --- |
| [Plan 62, Decisions 9 and 11](plan-62-living-process-outcome-cards.md) | Keep the existing class runner and undo evidence. This focused follow-up addresses their check budget. |
| [Plan 60](plan-60-living-process-before-enforce.md) | Keep shadow mode, trusted-base execution and the owner approval rule. |
| `load_config`, `exec_in_copy`, `check_code`, `lint_run`, `cmd_packet`, `criterion_word` and `undo` in `shared/scripts/clerk.py` | Route the owner policy through the present call sites and reuse existing timing and cleanup. |
| `expect_ci` in `shared/scripts/clerk.py` and tests in `tests/test_living_process_checks.py` | Keep exact-head matching and the newest-run rule. Extend regression coverage around classification. |

## Tech stack and constraints

Default. Use Python 3.12 and 3.13, the standard library, and injected process and clock results in deterministic
tests. Leave CI job time limits and requirements as they are.

## Acceptance criteria

- [ ] Missing config uses 120 seconds, a trusted owner override above 136 seconds reaches every check path, and
  invalid values including booleans, zero and values above the approved cap are refused before execution. A
  simulated 136-second check exits 0 only under the larger budget.
  Run `python3 -m unittest tests.test_living_process_checks.CleanCopyTests.test_owner_check_budget_reaches_all_paths`.
- [ ] Timeout, startup or process error, nonzero exit, and a false trusted evidence claim are distinct, preserve the
  legacy output and verdict contracts, and cannot establish a passing check on the head. An incomplete base run
  cannot establish an expected base failure. Simulate timeout after success-looking output and check elapsed time,
  effective limit and exit availability. A rerun yields separate evidence.
  Run `python3 -m unittest tests.test_living_process_checks.CleanCopyTests.test_check_attempt_outcomes_and_timing`.
- [ ] With a fake monotonic clock, undo uses the smaller remaining budget, starts no further check after expiry,
  reports incomplete work, and leaves no temporary copy or child behind. Exercise both packet and standalone undo.
  Run `python3 -m unittest tests.test_living_process_checks.CleanCopyTests.test_undo_honors_check_and_total_budgets`.
- [ ] An older green run cannot satisfy a newer pending or failed run or a moved head. Exercise the existing
  GitHub fixture, without network calls, and verify evidence classification for false claims and helper failures.
  Run `python3 -m unittest tests.test_living_process_checks.ExpectTests`.
- [ ] Existing sealed cards, verdicts, legacy configs and approval rules pass the regression suite. The shipped and
  installed copies match the canonical source under the existing comparison. Run `python3 tools/materialize.py --check`,
  `python3 tools/validate.py` and `.github/verification/verify check`. Confirm the existing CI matrix on the implementation PR.

## Risks

| Failure prediction | Control |
| --- | --- |
| The ordinary check uses the new limit while lint, verdict checking or undo still times out at 120 seconds. | Exercise each entry point with the same simulated 136-second command. |
| The larger limit multiplies wall time or leaves child processes running after undo expires. | Keep the aggregate deadline and verify cleanup deterministically. |
| Output says PASS just before timeout or a failed command prints a green summary. | Derive the result from the process outcome and trusted evidence. |
| A newer PR head or an earlier green run masks the current CI state. | Assert the exact PR head and newest matching workflow run with fixtures. |

## Open questions

1. Is 300 seconds the safe maximum for the optional per-check setting, and should the owner opt in to 180 seconds
   for the first pilot rerun after the implementation lands?
2. Confirm the proposed retry policy of one owner-authorized rerun after a timeout or transient process failure,
   then HOLD if evidence is still incomplete. Until decided, keep the current manual behavior.
