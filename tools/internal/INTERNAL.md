# Internal version

This repository is an internal copy of a plugin marketplace. It carries no outside organization, person, repository
or host name: every one of them is a value in `internal.config.json`, and
`tools/configure.py` puts those values into the tree. This page is for the people and agents who keep the copy
configured.

## Set it up

1. Edit `internal.config.json`. Each key is described below. Every key needs a value of its own.
2. Run `python3 tools/configure.py`. It replaces each current value with the new one, only in the files listed for
   that key in `.internal-config.state.json`, then rebuilds `catalog.json` and updates the state file. It can be
   run again whenever the config changes.
3. Run `python3 tools/configure.py --check`. It exits 1 when the tree does not match the config, or when a default
   placeholder is still there although the config sets a real value.
4. Run `python3 tools/validate.py` and the tests (`for t in tests/test_*.py; do python3 "$t" || break; done`).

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
| `repository` | The repository as `owner/name`, the argument of `marketplace add`. | `tools/build_catalog.py`, `tools/skill_manager.py`, `catalog.json`, the site, READMEs, tests |
| `repository_url` | The `https://` URL of the repository. | `repository` in every `plugin.json`, links from the site, `README.md` |
| `catalog_url` | The `https://` URL of the raw `catalog.json` the public page reads. | the site's tests |
| `pages_url` | The `https://` URL of the public page. | `README.md` |
| `display_name` | The product name shown to people. | the page title and headings of the site, comments in `tools/` |
| `author_name` | The plugin author, as a person or team name. | `author.name` in every `plugin.json` |

`.internal-config.state.json` lists, for each key, the exact files that hold it and how many times; it is the
authority when this table and the tree disagree.

A value is one line, with no quotes, backslashes, angle brackets, `&` or control characters, because values are
written into JSON, JavaScript, HTML and Markdown. `marketplace` and `owner` are kebab-case, `repository` is
`owner/name`, and the three URLs start with `https://`.

## Rules

- Never hardcode an organization, person, repository or host name in a file. Add a key instead: put it in
  `internal.config.json` and the state file, and ask whoever maintains the export to add it to the mapping, so the
  next export carries it.
- Do not edit a configured value by hand. `configure.py` finds it missing and refuses; fix the config and run it.
- Run `python3 tools/configure.py --check` before every pull request.
- Keep the config in the internal repository. It holds nothing secret, but it is the one file an export never
  overwrites.
- Start the internal repository from an export, not from a fork of the public one. An export has no history, so
  nothing about the public project's authors travels with it.

## Take a new export

When the public repository changes, a maintainer there runs the exporter and gives you a fresh folder. Then:

1. Copy the new files over your internal checkout, except `internal.config.json`.
2. Run `python3 tools/configure.py`, then `python3 tools/configure.py --check`.
3. Merge by hand any internal change the copy overwrote. Review the diff before committing; `git diff` shows
   exactly what the new export changed.

`.internal-config.state.json` records the source commit of the export you hold, so you can tell which version it is.
