# reasoning

Plan a change before anyone codes it. One skill answers design questions in the conversation; one writes a
plan to a file on its own branch; one hands the approved plan to a coder and reviews the result. None changes
application code. Analysing a requirement, deriving software requirements and grouping epics is the
`planning` plugin.

Meant for planning sessions on a strong-tier model. Building the plan is `implement`, in the `development`
plugin. No skill here names a model: each step needs a tier (small, middle or strong), and whoever runs it picks
a model of that tier that the host offers.

## Install

```bash
copilot plugin marketplace add eurus-labs/Skills
copilot plugin install reasoning@eurus-labs
```

Install `development@eurus-labs` where the coder subagent runs, which is the planning host, or in the session
where you run a plan yourself. `implement` works from a plan without `reasoning` installed.

`analyze-requirements` was part of `reasoning` 0.4.0. It moved to `planning`, with `derive-software-requirements`
and `group-epics`; install `planning@eurus-labs` to keep it.

## Skills

- **`design-solution`** — an implementation-ready design, grounded in the current code, answered in the
  conversation: goal, scope, acceptance criteria, constraints, affected components, decisions with the
  alternatives they beat, steps, a verification plan, and open questions. Fires on "design this", "compare
  approaches", "which design pattern fits", "how would you fix this bug?". It writes a file only when you ask
  it to save the design, and then into the repository's plan folder.
- **`write-plan`** — a plan document for another session to implement: numbered Decisions, scope, acceptance
  criteria, risks, and open questions, from a bundled template. It creates the plan's branch from the latest
  default branch, commits the plan with `Status: draft`, confirms before the first push, and revises it until
  you approve. The plan's `Decisions` stay binding; its `Approach (open)` is a proposal that the builder may
  leave when it logs the reason. It names the coder's tier in a `Coder:` line of the plan header (middle by
  default, small only for simple, fully specified, mechanical plans), so you approve it with the plan. A plan
  may mark a part as needing no card, with the reason. Cards hold the result and the limits only, and the cards
  of an approved plan are not approved one by one. When the repository has
  `.livingprocess/config.json`, it also writes and freezes one task card per plan part with `write-task-card`
  and runs `judge-plan` in a fresh context (`plan-judge` agent where available), commits cards and verdicts on
  the plan's branch, reports each verdict beside the plan, and stops naming `living-process` to install if that
  plugin is missing; without the config file, nothing changes. Fires on "write the plan to a file", "plan this
  for another session".
- **`coder-handoff`** — starts when you approve a plan. It sets `Status: approved` and pushes (its last push
  to the branch, except the `judge-change` verdicts where living-process is set up), then dispatches the plan to a subagent on a model of the tier the plan's `Coder:` line names. The coder is
  chosen by total cost (tokens, retries, waiting), not by the planner's tier: the middle tier by default, the
  small tier only for large mechanical plans, the strong tier only on your word (approving a plan that names it
  is that word). A model named in an approved plan needs no second question. In Claude Code that is the Agent
  tool with `isolation: worktree`. When the subagent's report returns, it verifies the
  branch with `verify` against the plan's acceptance criteria and opens the pull request only if every one is met, with the
  `verify` report (state diagrams and screenshots included) under `## Verification` in its body; otherwise
  a fixed table decides the next step by the failure's cause and count (the small tier may fail 3 times, then the
  middle tier; the middle tier 2, then it asks you; a plan or environment cause stops at once). No known failure, such as a check that could
  not run for a missing tool, is pushed or left to CI without telling you first. It merges only when you ask. A host that cannot start a subagent
  gets a stop and the instruction to run the plan with `implement`. When the repository has
  `.livingprocess/config.json`, it checks `.livingprocess/bin/clerk.py gate --card <id> --base <Baseline>`
  between Approve and Dispatch (stopping when `stage` is `card` or `plan`), adds the card id and no-edit rule
  to the coder prompt, and before opening the pull request runs `judge-change` in a fresh context, commits the
  verdicts, and runs `.livingprocess/bin/clerk.py gate --changed-since <Baseline>` (blocking when not ready in
  `enforce` mode, including the record in `shadow` mode). With the living process it also follows the lighter
  rules: a small, low-risk change needs no card (never a change to the Clerk, CI, a gate, the judges' rules or
  security); a card held twice goes to the coder with its failed rows as required work; the coder keeps a log
  in `.livingprocess/logs/`; the final code is judged once, then one fix run; and for a part marked as needing no
  card, a card held twice, a card fixed after the final judge and a passed `big` or `owner_only` card the pull
  request opens in both modes and waits for your approving review. Only you
  decide plans and their goal, money, security or data-loss risk, and merges. Fires on "approved, hand it to the coder",
  "hand this plan to the coder", "the coder is done, review the branch", "open the PR for plan 6".

| You ask for | Skill |
| ----------- | ----- |
| A requirement analysed, software requirements derived from it, epics | `analyze-requirements`, `derive-software-requirements`, `group-epics`, in the `planning` plugin |
| Advice, a comparison, or "how would you…", answered in chat | `design-solution` |
| A plan saved to a file | `write-plan` |
| An approved plan given to a coder subagent, then reviewed | `coder-handoff` |
| The change made, or an approved plan built | `implement`, in the `development` plugin |

## How the hand-off works

1. `write-plan` writes the plan with `Status: draft` on its own branch, committed and pushed (after you
   confirm the push), and revises it with you.
2. You approve. `coder-handoff` sets `Status: approved` (only you decide this), pushes it, and stops pushing to
   that branch (except the `judge-change` verdicts where living-process is set up). The order of these steps is model-checked: the repository verification harness holds a TLA+ model of the
   hand-off protocol that CI checks with TLC.
3. It dispatches the plan to a subagent on a model of the tier the plan's `Coder:` line names (middle by
   default, small only for large mechanical plans, strong only on your word). The planner does not touch the branch while
   the subagent runs. If the host cannot start a subagent, it stops and tells you to run the plan with
   `implement`, with the branch, plan path, and baseline sha. It never writes session ids into committed files.
4. `implement` starts only when `Status` is `approved`, works and commits on the plan's branch, follows the
   numbered Decisions as written, and stops to ask on a conflict with a Decision or the Scope. It never opens
   or merges a pull request. Its last commit changes only `Status` to `implemented`, and its final report
   returns to the planner.
5. On the report, the planner reads `Status` at the branch head: `approved` means the coder did not finish, so
   it does not review; `implemented` means it reviews.
6. If every acceptance criterion is met, it opens the pull request and reports to you. If not, it opens
   nothing and sends the gaps to a new subagent run on the same branch. It merges only when you ask.
7. Changes to the plan after hand-off go through you.

Branch naming, commit identity, commit format, and the default branch come from the repository's own
instructions (`AGENTS.md`, `CONTRIBUTING.md`, and similar). When the repository says nothing, the branch is
`<type>/<area>-<outcome>` and the commit identity comes from you, never an AI identity. Plans go in the folder
that already holds plan documents; with none, `write-plan` creates `docs/plans/` and says so.

## Keeping this plugin to planning sessions

The plugin cannot enforce which model uses it. No skill field restricts the model, and a skill that tells a
model to stop "if you are not model X" cannot work, because a model cannot reliably tell which one it is.
Where you install the plugin decides who uses it. Each method below says whether it has been verified.

| Host | How to load it in planning sessions only | Status |
| ---- | ---------------------------------------- | ------ |
| Claude Code, terminal | Install at local scope (`.claude/settings.local.json`) in a checkout you use for planning, or load it for one session with `--plugin-dir` | **Unverified.** Both are documented by Anthropic; neither was tried here |
| Copilot CLI | Load it for one session with `--plugin-dir`, and set `COPILOT_PLUGIN_DIR_ONLY=true` to keep other plugins out | **Verified.** This repository's `tools/run_eval.py --host copilot` runs Copilot with both. Any other Copilot scoping is unverified |
| Claude Code, cloud sessions | Cloud sessions do not load locally installed or repository-enabled plugins; plugins come from the claude.ai account or the organization | **Unverified.** Per-session selection there has not been checked |

## Notes

- **Side effects:** `write-plan` creates a local branch, writes one file, and commits it. It pushes only
  after you confirm, unless you already asked it to push. `coder-handoff` pushes the approval commit, starts a
  subagent, and opens the pull request after a passing review; it merges only when you ask. When
  `.livingprocess/config.json` exists, both run the repository's `.livingprocess/bin/clerk.py` and may commit
  cards or verdicts under `.livingprocess/`; otherwise neither installs anything or runs scripts.
  `design-solution` writes nothing except a design file you ask for.
- `design-solution` was part of `development` before `development` 0.4.0. Install `reasoning@eurus-labs` to
  keep it.
- The plan template is `skills/write-plan/references/plan-template.md`. It is generic: its constraints
  section defaults to the repository's own documented constraints.
