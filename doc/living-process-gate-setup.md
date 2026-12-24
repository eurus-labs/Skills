# LivingProcess Gate Setup Guide

This guide covers the owner-only GitHub settings and rollout steps for the `living-process-check` CI gate across `Skills`, `LivingOS`, `livingprocess`, and `LivingAgent`.

The repository setup script (`plugins/living-process/skills/run-living-process/scripts/setup_repo.py`) installs the gate files in `"mode": "shadow"`. It does not change any GitHub repository settings; only the repository owner can apply the settings below.

## Repositories

| Repository | Branch | Setup command | Notes |
| --- | --- | --- | --- |
| `Skills` | plan branch | `python3 plugins/living-process/skills/run-living-process/scripts/setup_repo.py --update --root .` | Already set up. Ships Clerk 0.6.2 and the workflow template. |
| `LivingOS` | a new branch | `python3 <skills>/plugins/living-process/skills/run-living-process/scripts/setup_repo.py --update --root <LivingOS-clone>` | Already set up: setup pull request #7 is merged. `--update` still replaces `.livingprocess/bin/clerk.py` and `.github/workflows/living-process-check.yml` when they differ from the plugin's, here to bring in Clerk 0.6.2, and never touches `config.json`, `cards/`, `verdicts/` or `records/`. Open a new pull request with the change. |
| `livingprocess` | a new branch | `python3 <skills>/plugins/living-process/skills/run-living-process/scripts/setup_repo.py --update --root <livingprocess-clone>` | Already set up: setup pull request #1 is merged. `--update` still replaces `.livingprocess/bin/clerk.py` and `.github/workflows/living-process-check.yml` when they differ from the plugin's, here to bring in Clerk 0.6.2, and never touches `config.json`, `cards/`, `verdicts/` or `records/`. Open a new pull request with the change. |
| `LivingAgent` | `ci/living-process-gate` | `python3 <skills>/plugins/living-process/skills/run-living-process/scripts/setup_repo.py --root <LivingAgent-clone> --update` | Deferred until Plan 1 is complete. It already has `.livingprocess/`, so `--update` replaces only `.livingprocess/bin/clerk.py` and `.github/workflows/living-process-check.yml` and leaves `config.json`, `cards/`, `verdicts/`, and `records/` unchanged. |

To verify any repository without writing files:

```bash
python3 plugins/living-process/skills/run-living-process/scripts/setup_repo.py --check --root <repo>
```

The first setup pull request in a repository with no Clerk on its base commit passes with a message stating that the base commit has no Clerk yet.

## Owner settings checklist

Complete these steps in each repository's GitHub settings.

### 1. Set repository variable `LP_OWNER_LOGINS`

In **Settings -> Secrets and variables -> Actions -> Variables**, create the repository variable:

- Name: `LP_OWNER_LOGINS`
- Value: comma-separated GitHub login(s) of the repository owner(s) whose approval clears the gate on the head commit.

The workflow passes this value to the Clerk through `env:` (`--owners "$LP_OWNER_LOGINS"`), keeping owner logins out of `config.json`. When `LP_OWNER_LOGINS` is empty or unset, no review counts as owner approval.

An `APPROVED` review clears the gate only when all three hold:

1. `state` is `APPROVED` (not `COMMENTED` or `DISMISSED`).
2. `commit_id` matches the pull request's head commit (an approval on an older commit does not count).
3. `user.login` is listed in `LP_OWNER_LOGINS`.

### 2. Add `CODEOWNERS` with required code-owner review

The pull request supplies the workflow file itself, so protect the workflow, Clerk binary, and config from unreviewed edits. Add a `CODEOWNERS` file (for example `.github/CODEOWNERS`) covering all three paths:

```text
.github/workflows/**        @<owner-login>
.livingprocess/config.json  @<owner-login>
.livingprocess/bin/**       @<owner-login>
```

Then enable **Require review from Code Owners** in the repository's branch protection rule or ruleset for `main`.

### 3. Verify one pull request per repository in `shadow` mode

Keep `.livingprocess/config.json` at `"mode": "shadow"` until you observe one real pull request per repository after the setup pull request merges:

1. Confirm the `living-process-check / clerk` job runs and prints the expected Clerk JSON record (including `mode`, `head`, `ready`, `notes`, and `records`).
2. Push a commit to the pull request, then submit a review after the push. Confirm that `pull_request_review` triggers a new run of `living-process-check / clerk` on the head commit and that GitHub reports that newest run as the check result (both `pull_request` and `pull_request_review` share the job name `clerk`).
3. Confirm an owner approval on the head commit adds `approved by the owner on <sha>` to `notes` and marks `ready: true` (including for `big`, `owner_only`, or no-card pull requests).

### 4. Mark `living-process-check / clerk` as a required status check

Once step 3 behaves as expected, open branch protection or the ruleset for `main` and mark `living-process-check / clerk` as a **required status check**.

### 5. Switch `mode` from `shadow` to `enforce`

In `.livingprocess/config.json`, change:

```json
"mode": "shadow"
```

to:

```json
"mode": "enforce"
```

`.livingprocess/config.json` is an `owner_only` file, so this change requires owner approval (via `CODEOWNERS` review and, once active, an owner approval of the head commit). Do not switch to `enforce` until step 3 has been verified on that repository.

## Updating an existing repository

When a newer version of the `living-process` plugin ships a new Clerk or workflow template, update a repository without touching its config, cards, verdicts, or records:

```bash
python3 plugins/living-process/skills/run-living-process/scripts/setup_repo.py --update --root <repo>
```

Then re-run `--check` to confirm exit code `0`.

## Copying the model table

`.livingprocess/model-choice.md` says which model fills each tier. Change it in its source and copy that file into
every other repository:

```bash
python3 <skills>/plugins/living-process/skills/run-living-process/scripts/setup_repo.py --root <repo> --model-table <file>
```

The command reads `<file>` and writes only `.livingprocess/model-choice.md` in `<repo>`. Add `--check` to compare:
it writes nothing and exits 0 for an equal copy and 1 for one that differs or is missing. It compares byte for byte,
so a checkout that changes line endings reads as different. It cannot be used with `--update`. It makes no network
call and opens no pull request: commit the copy and open the pull request yourself.

## What the gate does not cover

- Repository settings (required checks, rulesets, `LP_OWNER_LOGINS`, `CODEOWNERS` enforcement) are not modified by `setup_repo.py`.
- Cryptographic signing of verdict files is not part of this gate; see `doc/plan-55-living-process-auto-gates.md` for scope and trade-offs.
