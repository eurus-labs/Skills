# Plan 65 — Let repositories take later Template changes with Copier

Status: implemented
Date: 2026-12-24
Branch: `docs/copier-updates-plan` here for the plan; `feat/copier-template-updates` (pull request 3) in Template; `docs/copier-updates-note` in `.github`
Baseline: Template `main` at `776908055e9498a329d84b25624d43be96f717d1` plus pull request 4 (`75a33572c681604b6042d852c1aca239faa540c5`); Skills `main` at `c548740a00d5068ec48953be8e7d0ee7c1bf203d`
Target: the public repository `eurus-labs/Template`, and one paragraph of the README in `eurus-labs/.github`
Coder: middle tier — small configuration, one test script and one workflow; the design is settled below

## Goal

A repository made from Template gets one copy and never hears of it again, so the shared rules drift apart. When this
is done, one command, `copier update`, brings a later Template release into such a repository and keeps what the project
wrote itself.

## What was found

Copier 9.19.2 was run on throwaway copies of Template with pull request 4 applied.

1. **Pull request 3 would not deliver the new rules.** It marks `AGENTS.md` as "written once", so only the Git rules, which
   it moves to a file of their own, would ever update. The workflow and model rules of pull request 4 would not.
2. **Its reason does not hold in the trial.** It says that an updated `AGENTS.md` would conflict every time. Copier merges
   only what changed: a project had filled in "This Repository", added a rule and added a CI job, and the update still
   merged cleanly. There was a conflict only where both sides had changed the same line.
3. **A conflict is easy to miss.** `copier update` exits 0 and leaves conflict markers in the file. `git diff --check`
   finds them and exits 2.
4. **Two things pull request 3 waits for are not needed for this goal:** the `v1` tag of the shared check in `.github`,
   and the Renovate app, which needs write access to every repository.
5. **The present repositories are poor candidates.** Three of them were tried. They share about a
   third of their `AGENTS.md` lines with Template, and each one got a conflict in `AGENTS.md` on its first update.
6. **An almost empty repository is a good first user.** Where only a README and a licence existed, the trial copy kept
   both, and the next update was clean.
7. **Pull request 3 conflicts with pull request 4** in `AGENTS.md` and `README.md`.

## Decisions

1. **`AGENTS.md` and `.github/workflows/commits.yml` are merged on update.** Every shared rule then reaches the projects,
   and their own lines stay. Rejected: `AGENTS.md` written once, with the Git rules in a file of their own (pull request 3),
   because of findings 1 and 2.
2. **These files are written once and then belong to the project:** `README.md`, `CHANGELOG.md`, `LICENSE`, `.gitignore` and
   `.livingprocess/model-choice.md`. The model table keeps its own script (`setup_repo.py --model-table`), so it has one
   writer only. Rejected: Copier updating the table, because the copies must stay equal to the source byte for byte.
3. **A person or an agent runs `copier update`, on a branch, and it is reviewed as a pull request.** Rejected for now:
   Renovate, because it is an outside app with write access to every repository, and there is one user so far.
4. **`commits.yml` stays a full copy in each repository.** Rejected: calling the shared check in `.github`, because it adds a
   second release to look after, and the required check `verify` would have to move.
5. **A script proves the update path on every Template pull request, on Linux and Windows.** It makes a project, edits it,
   releases a new version and updates. Rejected: trying it by hand before each release.
6. **Template is released by tag, starting at `v1.0.0`.** Copier takes the newest tag, so a merge without a tag reaches
   nobody. The tag is made only after the owner's yes.
7. **The "Use this template" button is switched off** by the owner, in the repository's settings, after `v1.0.0`. A repository
   made with the button has no `.copier-answers.yml` and cannot update. Rejected: keeping both ways.
8. **The organization's newest, almost empty repository is the first user.** `copier copy` is run there as part of its own
   work. The other present repositories are not converted.
9. **Pull request 3 is reused:** new commits on its branch, a new title and a new description. Its earlier commit stays in
   the history, so nothing is lost. Work starts after pull request 4 is merged.

## Approach (open)

Template, on the branch of pull request 3, after bringing `main` in:

- Remove `.github/instructions/org/`, `.github/workflows/ci.yml` and `renovate.json`; take `AGENTS.md`, `README.md` and
  `commits.yml` back from `main`.
- `copier.yml`: `_min_copier_version`, `_skip_if_exists` (Decision 2) and `_exclude`. Trap: setting `_exclude` replaces
  Copier's own list, so `copier.yml` and `.git` must be named in it, next to the two Template-only files below.
- Keep `{{_copier_conf.answers_file}}.jinja`; drop the mention of Renovate.
- `tests/copier_update_test.py`: standard-library Python that calls `copier`, with the cases listed under Acceptance criteria.
- `.github/workflows/template-check.yml`: runs that script on `ubuntu-latest` and `windows-latest` with Copier pinned.
- `AGENTS.md`, two lines at most: shared rules arrive with `copier update`; run `git diff --check` afterwards; never edit
  `.copier-answers.yml` by hand.
- `README.md`: replace "This copy is made once" with the commands below. Leave out `--trust`, which pull request 3 used:
  the template runs no commands, so it needs no such right.

```sh
python -m pip install copier
copier copy gh:eurus-labs/Template my-project   # a new repository
copier update                                   # later, on a clean branch
git diff --check                                # must print nothing
```

- After `v1.0.0`, leave the placeholder lines of "This Repository" alone: every project rewrites them, so a change there
  conflicts everywhere.

`.github`, after its plan 64 pull request is merged and `v1.0.0` exists: correct the last paragraph of `README.md`, which says
that no repository gets updates.

| Part of the work | Tier | Why |
| --- | --- | --- |
| Plan and review | strong | judgment; the change touches CI |
| Configuration, script, workflow, texts | middle | the design is given |
| Proving that an update works | script | one right answer, repeated for each release |

No paid eval is run.

## Task cards

- Template — no card: it has no `.livingprocess/config.json`. Because the change touches CI, a fresh strong-tier reviewer
  who did not write it reviews all of it instead.
- `.github` — no card: one paragraph of text; one review by someone who did not write it.

## Scope

In:

- `copier.yml`, the answers file template, the test script, its workflow, and the texts named above.

Out:

- Renovate and the preset in `.github`, the shared check and its `v1` tag, the model table's script, the Clerk.
- Converting any other present repository.
- The content of the first user's repository.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| Template pull request 3: `copier.yml`, answers file template | change |
| Template pull request 3: `.github/instructions/org/`, `ci.yml`, short `commits.yml`, `renovate.json` | remove from the branch |
| Template: `AGENTS.md` (111 lines with pull request 4), `README.md` | change |
| Template: `commits.yml`, `CHANGELOG.md`, `LICENSE`, `.gitignore`, `.livingprocess/model-choice.md` | keep |
| `.github`: `README.md` | change one paragraph |

## Tech stack and constraints

Copier 9 (9.19.2 needs Python 3.11 or later). English only, no name of the owner, Conventional Commits, the owner's GitHub
no-reply identity. Commits and pull requests carry no attribution trailer, footer or session link, because Template's
required check refuses them. If a tool adds a footer to a description, the owner deletes it in the browser.

## Acceptance criteria

The script `tests/copier_update_test.py` checks these, and passes on Linux and Windows:

- [ ] A new project has `.copier-answers.yml` and none of `copier.yml`, `tests/` or `template-check.yml`
- [ ] After a Template release that changes a rule in `AGENTS.md` and a line in `commits.yml`, `copier update` brings both in
      and keeps the project's own section, added rule and added CI job
- [ ] The five files of Decision 2 stay as the project wrote them
- [ ] Failure case: when both sides changed the same line, `git diff --check` exits with an error
- [ ] Failure case: with uncommitted changes in the project, `copier update` refuses

Beside the script:

- [ ] Failure case: with `AGENTS.md` added to `_skip_if_exists`, the script fails — checked by running it on such a copy
- [ ] `AGENTS.md` has at most 120 lines — checked by `wc -l AGENTS.md`
- [ ] The pull request gets a green `verify` — checked on the pull request
- [ ] After the tag, `copier copy gh:eurus-labs/Template <dir>` records `_commit: v1.0.0` — checked by running it

## Risks

| Risk | How it is handled |
| --- | --- |
| Someone commits conflict markers | `git diff --check` is in `AGENTS.md` and the README, and the update is reviewed as a pull request |
| A deleted "written once" file comes back on the next update (seen with `CHANGELOG.md`) | The README says so; delete it again in the same pull request |
| Copier on real Windows was not tried; only Windows line endings were imitated on Linux, and worked | The workflow runs the script on Windows before the merge |
| A merge to Template without a tag reaches nobody | The README's release step names the tag |
| Projects forget to update | Accepted for now; Renovate can be looked at again when there are several users |

## Open questions

None.
