# Internal version

This repository is an internal copy of a plugin marketplace. It carries no outside organization, person, repository
or host name: every one of them is a value in `internal.config.json`, and
`tools/configure.py` puts those values into the tree. This page is for the people and agents who keep the copy
configured and up to date. It covers:

- [first setup](#set-it-up);
- [each regular update](#take-a-new-export), through an `upstream` branch that git merges;
- [installing from GitHub Enterprise](#install-from-github-enterprise);
- [CI on GitHub Enterprise](#ci-on-github-enterprise);
- [adding your own plugins](#internal-plugins);
- [what an export does not carry](#what-an-export-does-not-carry).

## How the copy is kept

The internal repository has two long-lived branches.

- `upstream` holds only exports. Every commit on it is one export, configured with the internal repository's own
  `internal.config.json`. Nobody works on it by hand.
- `main` holds the team's work. It starts from `upstream`, and each new export reaches it by a git merge.

Because `upstream` is configured before it is committed, `upstream` and `main` carry the same names and values, so a
merge shows only what the public repository changed. Git also deletes on `main` a file the export no longer has, and
keeps the team's own changes.

Start the internal repository from an export, not from a fork of the public one. An export has no history, so nothing
about the public project's authors travels with it.

## Set it up

You need an empty internal repository (cloned, with no commits), and an export folder that a maintainer of the public
repository gives you. Name three places for the commands below. `INTERNAL` is your clone, `EXPORT` is the export
folder, and `UPSTREAM` is a folder for the `upstream` worktree that the update steps create and remove (first setup
does not use it).

```bash
export INTERNAL=~/work/internal-skills
export EXPORT=~/work/export
export UPSTREAM=~/work/internal-skills-upstream
```

1. Edit `$EXPORT/internal.config.json`. Each key is described below. Every key needs a value of its own.
2. Run the commands below. They configure the export, make it the first commit of a new `upstream` branch, and create
   `main` from that commit.

```bash
python3 "$EXPORT/tools/configure.py"
python3 "$EXPORT/tools/configure.py" --check
git -C "$INTERNAL" switch --orphan upstream
cp -R "$EXPORT"/. "$INTERNAL"/
git -C "$INTERNAL" add -A
git -C "$INTERNAL" commit -q -m "chore: import the first export"
git -C "$INTERNAL" switch -c main
```

3. Push both branches: `git -C "$INTERNAL" push -u origin main upstream`. Protect `upstream` on the server if you can,
   so only the update steps write to it.
4. In the clone, on `main`, run `python3 tools/validate.py` and the tests
   (`for t in tests/test_*.py; do python3 "$t" || break; done`).

`configure.py` replaces each current value with the new one, only in the files listed for that key in
`.internal-config.state.json`, then rebuilds `catalog.json` and updates the state file. It can be run again whenever
the config changes. `python3 tools/configure.py --check` exits 1 when the tree does not match the config, or when a
default placeholder is still there although the config sets a real value.

The values that ship are working placeholders, so the copy passes its checks before anyone configures it.

`configure.py` refuses, and writes nothing, when

- a value is invalid;
- a current value is missing from a file the state file lists for it, because someone edited it by hand;
- a new value already occurs in a file it is about to rewrite (a file the state file lists for a key that changes), so
  it could not be told apart from a real use. The same text in any other file does not matter: `configure.py` never
  touches a file the state file does not list for a key, so a common name such as `platform` is fine.

## The config keys

| Key | Meaning | Where it is used |
| --- | --- | --- |
| `marketplace` | The marketplace name, in kebab-case. It is the part after `@` in `plugin install <plugin>@<marketplace>`. | `marketplace.json` (both copies), install commands in READMEs and docs, the site, `tools/skill_manager.py`, tests |
| `owner` | The organization that owns the marketplace, in kebab-case. | `owner.name` in both `marketplace.json` files |
| `repository` | The repository as `owner/name`, used in the catalog and in links. | `tools/build_catalog.py`, `tools/skill_manager.py`, `catalog.json`, the site, tests |
| `marketplace_source` | The git URL that is the argument of `plugin marketplace add`: an `https://` URL, so it reaches a GitHub Enterprise host. | install commands in `README.md` and the plugin READMEs, `tools/skill_manager.py`, `tools/build_eval_board.py`, `site/src/commands.js`, tests |
| `repository_url` | The `https://` URL of the repository. | `repository` in every `plugin.json`, links from the site, `README.md` |
| `catalog_url` | The `https://` URL of the raw `catalog.json` the public page reads. | the site's tests |
| `pages_url` | The `https://` URL of the public page. | `README.md` |
| `display_name` | The product name shown to people. | the page title and headings of the site, comments in `tools/` |
| `author_name` | The plugin author, as a person or team name. | `author.name` in every `plugin.json` |

`.internal-config.state.json` lists, for each key, the exact files that hold it and how many times; it is the
authority when this table and the tree disagree.

A value is one line, with no quotes, backslashes, angle brackets, `&` or control characters, because values are
written into JSON, JavaScript, HTML and Markdown. `marketplace` and `owner` are kebab-case, `repository` is
`owner/name`, and `marketplace_source` and the three other URLs start with `https://`. A URL with `http://` or a
space is refused. `marketplace_source` and `repository_url` may share a beginning (`.../skills` and `.../skills.git`),
but each key needs a value of its own.

## Rules

- Never hardcode an organization, person, repository or host name in a file. Add a key instead: put it in
  `internal.config.json` and the state file, and ask whoever maintains the export to add it to the mapping, so the
  next export carries it.
- Do not edit a configured value by hand. `configure.py` finds it missing and refuses; fix the config and run it.
- Run `python3 tools/configure.py --check` before every pull request.
- Keep the config in the internal repository. It holds nothing secret, but it is the one file an export never
  overwrites.
- Change a configured value through an update (below), not by running `configure.py` on `main`: edit
  `internal.config.json` on `main`, commit it, then take the update with the export you already have. The values then
  change on `upstream` first, and `main` receives them by the merge.

## Take a new export

When the public repository changes, a maintainer there runs the exporter and gives you a fresh folder. Never copy it
over your checkout: that keeps files the public repository deleted, and overwrites your own changes.

Before you start, have your clone on `main` with a clean working tree, and point `INTERNAL`, `EXPORT` (the new
folder) and `UPSTREAM` (a folder that does not exist yet) as in the setup section. Then run:

```bash
cp "$INTERNAL/internal.config.json" "$EXPORT/internal.config.json"
python3 "$EXPORT/tools/configure.py"
git -C "$INTERNAL" worktree add "$UPSTREAM" upstream
git -C "$UPSTREAM" rm -r -q .
cp -R "$EXPORT"/. "$UPSTREAM"/
git -C "$UPSTREAM" add -A
git -C "$UPSTREAM" commit -q -m "chore: update upstream to a new export"
git -C "$INTERNAL" worktree remove "$UPSTREAM"
git -C "$INTERNAL" merge --no-edit upstream
python3 "$INTERNAL/tools/configure.py" --check
```

What each step does:

1. Copies your config into the export, so the export is configured with your values.
2. Runs `configure.py` there. If it refuses with `internal.config.json is missing '<key>'`, the new export has a key
   your config lacks: add it to `internal.config.json` on `main`, commit, and start again.
3. Adds a worktree for `upstream` in its own folder, so your working tree on `main` is never touched.
4. Removes every tracked file from the `upstream` worktree, so a file the public repository deleted is deleted here
   too.
5. Copies the whole export in, stages it and commits it on `upstream`.
6. Removes the worktree.
7. Merges `upstream` into `main`. Git applies the public changes, deletes what was deleted, and keeps your changes.
8. Checks that `main` still matches the config.

Then run `python3 tools/validate.py` and the tests, and push: `git -C "$INTERNAL" push origin main upstream`.

If the merge reports conflicts, resolve them as for any merge, then commit. Two files conflict often:

- `catalog.json` is generated. Take either side (`git checkout --theirs catalog.json`), then run
  `python3 tools/build_catalog.py`. Never merge it by hand.
- `.github/plugin/marketplace.json` and `.claude-plugin/marketplace.json` conflict when you and the public repository
  both added a plugin at the end. Keep both entries, and keep the two files identical.

If a step failed after `worktree add`, run `git -C "$INTERNAL" worktree remove --force "$UPSTREAM"` and
`git -C "$INTERNAL" worktree prune`, then start again. `.internal-config.state.json` records the source commit of the
export you hold, so you can tell which version it is.

## Install from GitHub Enterprise

The install commands in the READMEs and in the site use the `marketplace_source` value, a full git URL:

```bash
copilot plugin marketplace add <marketplace_source>
copilot plugin install <plugin>@<marketplace>
```

Set `marketplace_source` to the clone URL of your internal repository, for example
`https://ghe.example.com/acme/skills.git`. The `owner/name` shorthand is not used here: it resolves to github.com and
cannot reach a GitHub Enterprise host.

Claude Code: `claude plugin marketplace add --help` says it accepts "a URL, path, or GitHub repo".

GitHub's documentation for the Copilot CLI
(https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/plugins-finding-installing) says: "For a Git
repository hosted elsewhere, use its Git URL", with the example
`copilot plugin marketplace add https://gitlab.com/OWNER/REPO.git`. A full git URL is therefore the documented form
for a host other than github.com. That page does not name GitHub Enterprise, so try it once with the URL of your
repository:

```bash
copilot plugin marketplace add <marketplace_source>
copilot plugin marketplace list
```

Not verified: a branch for a git URL. The page does not document a branch or ref for one, and the `#branch` form in the
README (`...skills.git#some-branch`) is the `owner/name#branch` shorthand with the URL put in its place. If the URL
form fails, check `copilot plugin marketplace add --help`, or use a local checkout:
`copilot plugin marketplace add <path to your clone>`. Record the result here.

## CI on GitHub Enterprise

The export keeps `.github/workflows/validate.yml` and `.github/workflows/pages.yml` unchanged. What they need:

- Where GitHub-hosted runners exist (GitHub Enterprise Cloud), they run as they are.
- On GitHub Enterprise Server, change each `runs-on` to your organization's runner label. This is a one-line edit on
  `main`; it merges cleanly on later updates unless the public workflow changes that same line.
- The actions the workflows use must be available on the instance: `actions/checkout`, `actions/setup-python`,
  `actions/setup-node`, `actions/setup-java`, `actions/upload-pages-artifact` and `actions/deploy-pages`.
- The `handoff_spec` job model-checks the plan hand-off protocol with TLC. It downloads `tla2tools.jar` from its public
  release page and fails unless the file has the SHA-256 written in the workflow. Where the runners cannot reach that
  host, host the same file internally and change `TLA2TOOLS_URL` (keep the hash), or delete the job and its entry in
  the `verify` job's `needs`.
- The runners need the network for `apt-get` (PlantUML) and `pip` (Sphinx, MyST, python-pptx).
- `pages.yml` needs GitHub Pages enabled on the instance. Without it the `deploy` job fails, and the `build` job still
  proves the page assembles.
- The full list of required checks is the checks table in `.github/skills/skills-verification-kit/SKILL.md`. Run it locally with
  `.github/skills/skills-verification-kit/scripts/verify check`.

## Internal plugins

Add the team's own plugins on `main`:

1. Choose a plugin folder name the public repository does not use. A later export that brings a plugin of the same name
   conflicts with yours.
2. Copy `plugins/_template/` to `plugins/<name>/`, and fill in both `plugin.json` files, the README and the skills.
3. Append the plugin's entry at the end of the `plugins` list in both `marketplace.json` files, and keep the two files
   identical.
4. Add a row for it to the catalog table in the root `README.md`.
5. Run `python3 tools/build_catalog.py`, then `python3 tools/validate.py`.

A later update may conflict in `marketplace.json`, when the public repository also appended a plugin. Keep both
entries, keep the two files identical, then run `python3 tools/validate.py` and `python3 tools/build_catalog.py` again.

## What an export does not carry

- The public plans and work logs (`doc/plan-*.md` and the other logs of the public repository's own work).
- The public changelog history. `CHANGELOG.md` starts empty; keep your own.
- The outside review and code-scanning configuration. Choose your own code review and scanning.
- Credentials of any kind.

Running the evals needs your own model key or Copilot plan; see `doc/running-evals.md`.
