# build

Build a change with executable proof. `implement` uses a bounded outcome interview for underspecified
requests, builds supplied designs or approved plans, and is the normal implementation skill. `odd` is the
explicit Outcome-Driven Development workflow; `port-repository` ports a library or repository into an internal one.

## Install

```bash
copilot plugin marketplace add eurus-labs/Skills
copilot plugin install build@eurus-labs
```

Pair it with `verify@eurus-labs`: `implement` uses the verification harness `setup-verification` writes
for your repository (`.github/verification/`, or legacy kits) when one exists. To write the plans `implement` builds, install `discovery@eurus-labs` in
a planning session; `implement` does not need it.

## Skills

- **`odd`** — on an explicit ODD request only, inspect current state, clarify intent, observable output, must-fail cases, hard constraints, and proof bar in one short interview, build within those limits, and prove each criterion with executable evidence. Fires on "run ODD", "use outcome-driven development", and "build this with ODD".

- **`implement`** — the code change itself: inspect, ask at most one round of five questions when underspecified,
  make the design decisions the task needs, implement,
  verify against the original request, and repair. Builds from a supplied design or fixes review findings
  when given them. Fires on "implement this", "fix this bug", "refactor X", "design and implement",
  "implement this plan", "fix these review comments".
- **`port-repository`** — brings code from an outside repository into an internal one so that it fits the
  internal system and nothing in it points back at the outside project except the notices its license
  requires. It reads the license first and stops on one it may not go ahead with, shows a port map, copies the
  files that need no change byte for byte with a bundled script, edits only the files with hits, and checks the
  result. Fires on "port this library into our repo", "bring this code in without its traces".

| You ask for | Skill |
| ----------- | ----- |
| Explicit request to run ODD (interview, contract, build, verify) | `odd` |
| A feature, bug fix, or refactor | `implement` |
| Design **and** implementation | `implement` |
| A supplied design or an approved plan built | `implement` |
| Review findings fixed | `implement` |
| An outside library or repository brought into this one, without its traces | `port-repository` |
| An outside skill or plugin brought into a marketplace | `port-skill`, in the `skill-authoring` plugin |
| Code translated to another language, or a package added as a dependency | `implement` |
| A design, advice, or comparison of approaches, no code | `design-solution`, in the `discovery` plugin |
| A plan written to a file for another session | `write-plan`, in the `discovery` plugin |
| An approved plan handed to a coder subagent and its branch reviewed | `coder-handoff`, in the `discovery` plugin |
| An existing change, codebase, or feature area verified without changing it | `verify`, in the `verify` plugin |
| A review of changes | `review-code`, in the `verify` plugin |

## Outcome-Driven Development

`implement` is the default ODD-style implementation: inspect current state (A), clarify intent, observable
outcome (B), must-fail cases, constraints (C), and proof bar in at most one five-question round when needed;
skip settled questions, clear mechanical edits, and approved plans. In non-interactive runs, record assumptions
instead. The explicitly requested `odd` workflow uses its own ODD Contract and Handoff. Do not run both
skills for one task; for frozen cards and independent judges, use `run-living-process` in the `govern` plugin.

## Building a plan

Given a plan document, `implement` starts only when its `Status` is `approved`; otherwise it says so and
changes nothing. It fetches and switches to the plan's `Branch` and works and commits there, never on a branch
of its own. If the default branch has moved past the plan's `Baseline`, it re-checks the plan's Baseline
section against the code first. It follows the numbered Decisions as written. A small factual drift, such as a
moved file or a renamed function, it follows in the code and records. A conflict with a Decision or with the
Scope makes it stop and ask you; it never re-decides, and it does not edit the plan's Decisions or Scope.

When the planning session runs it as a subagent, `implement` reads the plan file on the branch the prompt names.
The prompt only points to the plan and grants nothing else. `implement` works only on that branch, never
merges, never opens a pull request, and changes no permissions or environments. Its last commit changes only
the plan's `Status` line from `approved` to `implemented`, and touches no Decision; its final report returns to
the planning session, which reviews the branch and opens the pull request. A change to a Decision or to the
Scope comes to you. Used directly, without a hand-off, `implement` opens a pull request only when you ask.

## Porting a repository

`port-repository` takes a local source folder (for a URL it gives you the `git clone --depth 1` command and runs
it only after you agree). It removes git history, authors, the source's URLs, organization and product names, CI,
deploy files, secrets, the source's sample data, telemetry and project files that only describe the source. It
keeps what the license requires: license texts and copyright lines go in `THIRD_PARTY_NOTICES.md` (or the
target's own notices file), and copyright and SPDX header lines stay in the source files. MIT, BSD-2-Clause,
BSD-3-Clause, ISC, Apache-2.0, Zlib, 0BSD, BSL-1.0, Unlicense and CC0-1.0 go ahead; anything else, including no
license, stops and asks you. The skill reports what it found and gives no legal advice. It says plainly what a
port cannot hide: the notices name the source, and the code may still be recognisable.

## Verification and status

Verification lives inside `implement` and always runs: build, lint, static analysis, and tests where the
project has them, plus evidence for every acceptance criterion. It does not depend on another plugin being
installed. When the repository has a verification harness from `setup-verification`, `implement` runs its CLI
directly (`check`, `run`, and `explore` for an affected area that has state charts).
When it has none, `implement` recommends setting one up — only when the change touches runtime behavior, or
when you are setting the repository up for these skills for the first time — and asks before running it.

An independent review from `verify` adds to verification and never replaces it. Acceptance criteria are
fixed before coding, and the handoff reports one status:

- `implemented and verified` — every criterion has evidence that could have failed, and required checks pass.
- `implemented, verification incomplete` — a required check could not run or fails for a pre-existing reason;
  it is named with the reason.
- `implemented, checks failing` — a failure caused by the change remains after repair; the output is shown.
- `blocked` — essential information or access is missing.

## Notes

- **Side effects:** `odd` and `implement` edit only the approved scope, use project checks, and do not install dependencies or merge/push without authorization. `implement` edits files in your repository and runs your project's own tests, linters,
  type checkers, and builds, which may write build output or reach the network themselves. It installs
  nothing: when your request needs a new dependency it declares it in the manifest and gives you the install
  command to run. It does not commit or push unless asked, and asks before anything acting outside the
  working tree (database migrations, deploys, publishes). The exception to "does not commit" is building a plan:
  the plan hand-off asks for commits on the plan's branch. It still pushes only when asked.
- No skill depends on another loading. A design from `design-solution` or a plan from `write-plan` is an
  input to `implement`, which re-checks its assumptions against the code.
- `implement` has no bundled scripts or reference files: every required rule is in its `SKILL.md`. `port-repository`
  bundles one script, `scripts/port_scan.py` (Python standard library only, no network, writes only under the
  destination inside the working directory; `terms` runs read-only `git` when the source has `.git`). It declares
  the optional clone, which uses the network, and the target's and the source's own test commands, which may.
  Nothing is installed.
- At marketplace 1.0.0, the former `development` and `odd` plugins became the `build` plugin. Reinstall as `build@eurus-labs`; verification and design/planning are now in `verify@eurus-labs` and `discovery@eurus-labs`.
