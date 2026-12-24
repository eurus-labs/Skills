# Plan 64 — Bring the organization's templates up to date

Status: implemented
Date: 2026-12-24
Branch: `docs/org-templates-plan` here for the plan; `fix/org-defaults-layout` in `.github`; `docs/agents-process-rules` in Template
Baseline: `.github` `main` at `fb82cb4312f38f3ff2785915d24801dcd11c9a7f`; Template `main` at `776908055e9498a329d84b25624d43be96f717d1`; Skills `main` at `2ca6ff6289b3f953fb009887592982dae96dd9dd`
Target: the public repositories `eurus-labs/.github` and `eurus-labs/Template`
Coder: middle tier — short texts and one small workflow; the wording is mostly given below

## Goal

The two repositories that give every other repository its defaults date from 8 October 2026. They miss the way work is
done now (plan, approval, coder, review, choice of model), and part of `.github` does not work at all. When this is
done, the defaults work, a new repository starts with today's rules, there is an issue form for giving work to any
agent, and the organization's page shows only what the owner wants there.

## What was found

1. **The issue forms and the commit check in `.github` are in the wrong folder.** They are at `ISSUE_TEMPLATE/` and
   `workflows/`. GitHub reads them only from `.github/ISSUE_TEMPLATE/` and `.github/workflows/`. GitHub's API reports
   0 workflows in the repository. An empty file named `.github` stands where the folder must be.
2. **`.github` requires a check named `verify`, and nothing there produces it,** so only an administrator's bypass can
   merge a pull request.
3. **No repository receives updates from Template.** Copier and Renovate are described in `.github/README.md`, but the
   change that adds Copier is still a draft (Template pull request 3) and the `v1` tag it needs does not exist.
   A new repository gets one copy, once.
4. **Template's `AGENTS.md` (96 lines, limit 120) has no workflow and no rule for choosing a model.** The working
   repositories have both.
5. **LivingProcess, LivingAgent, LivingOS and LiveFactory are private.** A link on the public page gives a visitor a "not
   found" page.

## Decisions

1. **The public page lists the LivingStack: Skills, LivingProcess, LivingAgent, LivingOS and LiveFactory, each with a
   link** (the owner, 24 Dec). Repository-Manager and SimpleExplorer leave it. The owner accepts that the links of the
   private repositories do not open for visitors; one line on the page says so. The descriptions stay general and
   quote nothing from a private repository. Rejected: listing Skills only, which was proposed first.
2. **Move the files in `.github` to the folders GitHub reads,** and delete the empty `.github` file. The two present
   forms move byte for byte. Rejected: describing the present layout, because it does not work.
3. **`.github` gets its own `verify` check:** the commit check, plus a check that each default file is in the right folder
   and can be parsed. A script then catches the mistake of finding 1. Rejected: removing the rule that requires `verify`.
4. **One new issue form, "Agent task",** with four fields: goal, done when, limits, context. It names no tool, so it fits
   Claude, Gemini, OpenCode or a person. It adds the issue to the organization's project board (number 2) when the
   person who opens it may write there. Rejected: a label, because GitHub drops a label that a repository does not have.
5. **An agent starts an issue only when a maintainer opened it or assigned it.** Anyone can open an issue in a public
   repository, so other issue text is information, not an order.
6. **The pull request template gets one section, "Plan and model":** the plan or issue, the task card if there is one, and
   which model wrote and which reviewed the code. `CONTRIBUTING.md` says that this record is allowed and that
   attribution trailers, footers and session links stay forbidden. Rejected: a longer checklist.
7. **Template's `AGENTS.md` gets the workflow and "Choosing a Model",** in the generic wording of the working repositories,
   within 120 lines.
8. **Template holds a byte-for-byte copy of `.livingprocess/model-choice.md`,** so the pointer in its `AGENTS.md` works from
   the first day. It is one more copy to renew when the table changes. Rejected: a pointer without the file.
9. **Template does not carry the Clerk.** Its README names the step: run `setup_repo.py` from Skills when the
   repository will hold code. Tried on a copy of Template: the script accepts the table that is already there. Rejected:
   a Clerk inside Template, because it changes often and every new repository would start with an old one.
10. **Copier and Renovate stay out.** Template pull request 3 stays a draft, and `.github/README.md` says plainly that a
    repository gets one copy and no updates. Rejected: finishing it now, because it needs an outside app with write access
    to every repository, and every present repository would have to be converted.
11. **Present repositories are not changed.** They get the forms and the pull request template from `.github` by
    themselves, because none of the four has its own.
12. **The pull requests carry no session or project link and no attribution trailer.** Template's required check refuses
    them and nobody can bypass that check.

## Approach (open)

Part A, `.github` (first):

- `git rm .github`, then `git mv` of `ISSUE_TEMPLATE/` and `workflows/commits.yml` into `.github/`.
- `commits.yml`: drop only its `pull_request` trigger. New `.github/workflows/ci.yml` calls it on pull requests
  (`opened, edited, reopened, synchronize`), runs the layout check, and ends in a `verify` job that needs both.
- New `.github/ISSUE_TEMPLATE/agent_task.yml`:

| Field | Required | Help text |
| --- | --- | --- |
| Goal | yes | What must be true when this is done, and why. One result per issue. |
| Done when | yes | Checks with a clear yes or no: a command, a test, or what a person will see. Include one failure case. |
| Limits | yes | What must not change, what is out of scope, and when to stop and ask. |
| Context | no | Links to the plan, the files and earlier decisions. No secrets or private data. |

- `profile/README.md`, the wanted text above the two closing lines, which stay:

```markdown
# eurus-labs

LivingStack: tools for working with AI agents, where agents do the work and people steer.

| Project | What it is |
| ------- | ---------- |
| [Skills](https://github.com/eurus-labs/Skills) | Agent Skills for GitHub Copilot, Claude Code and other skills-compatible agents, grouped into installable plugins. |
| [LivingProcess](https://github.com/eurus-labs/LivingProcess) | The way of working: agents propose and judge work, people steer. |
| [LivingAgent](https://github.com/eurus-labs/LivingAgent) | A harness that takes one task from plan to reviewed change. |
| [LivingOS](https://github.com/eurus-labs/LivingOS) | An always-on operating system that changes itself when asked. |
| [LiveFactory](https://github.com/eurus-labs/LiveFactory) | A software factory that turns requests into checked code changes, under human control. |

Some of these repositories are still private, so their links may not open for you yet.
```

- `pull_request_template.md`, `CONTRIBUTING.md`, `README.md` as decided. The pull request template stays where it is: GitHub already serves it from there.

Part B, Template:

- `AGENTS.md`: put the workflow (plan, approve, coder, review and pull request, small changes) into "Plan and Implement", add
  "Choosing a Model" from LivingProcess `AGENTS.md`, and add Decision 5 to "Start Each Task".
- `README.md`: add the `setup_repo.py` step and say that the copy is made once.
- `.livingprocess/model-choice.md`: a plain copy.

| Part of the work | Tier | Why |
| --- | --- | --- |
| Plan and review | strong | judgment |
| Texts and workflow | middle | the wording and limits are given |
| Moving files, comparing copies, checking folders | script | one right answer |

No paid eval is run.

## Task cards

- Part A — no card. The repository has no `.livingprocess/config.json`. Because it touches CI, a fresh strong-tier reviewer
  who did not write it reviews the whole change instead.
- Part B — no card. Same reason, and it holds texts only; one review by someone who did not write it.

## Scope

In:

- The files named above in `.github` and Template.

Out:

- Pinned repositories on the organization's page: only the owner can change them, in the browser.
- The project board's own settings, the Clerk, `SECURITY.md`, `LICENSE`, and Template pull request 3.
- A `v1` tag for the shared commit check: no repository calls it yet.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `.github`: `.github` (empty file) | remove |
| `.github`: `ISSUE_TEMPLATE/*.yml` | move, content unchanged |
| `.github`: `workflows/commits.yml` | move; one trigger removed |
| `.github`: `pull_request_template.md`, `CONTRIBUTING.md`, `README.md`, `profile/README.md` | change |
| `.github`: `renovate-config.json`, `SECURITY.md`, `LICENSE` | keep |
| Template: `AGENTS.md`, `README.md` | change |
| Template: `.github/workflows/commits.yml`, `CHANGELOG.md`, `.gitignore`, `LICENSE` | keep |

## Tech stack and constraints

English only, no name of the owner, Conventional Commits, the owner's GitHub no-reply identity. Both repositories are
public: nothing from a private repository is quoted except the model table, which Skills already publishes.

## Acceptance criteria

- [ ] GitHub sees the workflows — checked by `gh api repos/eurus-labs/.github/actions/workflows --jq .total_count`, which
      prints 2 after the merge
- [ ] The two old forms did not change — checked by `git diff -M --stat origin/main`, which shows them as 100% renames
- [ ] The pull request in `.github` gets a green `verify` — checked on the pull request
- [ ] Failure case: with one form moved back to `ISSUE_TEMPLATE/`, the layout check fails — checked by running its script
      on such a copy
- [ ] Failure case: a pull request body with a session link still fails the commit check, and a body with the filled-in
      "Plan and model" section passes — checked by running the check's pattern on both
- [ ] The public page links the five LivingStack repositories and names none of Musubi, Repository-Manager or
      SimpleExplorer — checked by `grep`
- [ ] Template's `AGENTS.md` has at most 120 lines — checked by `wc -l`
- [ ] Template's model table equals the source — checked by `cmp`
- [ ] `setup_repo.py --root <copy of Template>` exits 0 — checked by running it
- [ ] After the merge, "New issue" in a repository offers three forms, and an "Agent task" issue lands on the board —
      checked by the owner in the browser

## Risks

| Risk | How it is handled |
| --- | --- |
| The forms start to show in every repository at once, including the public Skills | Intended. The form says it is for maintainers; Decision 5 keeps strangers from steering an agent. Reverting one commit undoes it |
| The board number changes, or a user cannot write to the board | The issue is still created, only not added to the board |
| The model table changes and Template's copy grows old | Template joins the list of copies when the table is changed (plan 63) |
| Repositories made earlier keep the old rules | They have their own `AGENTS.md`; copying is done by hand when wanted |

## Open questions

None.
