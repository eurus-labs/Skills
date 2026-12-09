# Internal export

`tools/export_internal.py` writes an internal version of this repository: the tracked files at `HEAD`, with no
`.git` folder, no history, and no outside organization, person, repository or host name. A team that keeps its own
copy runs `tools/configure.py` in it to set those names from one config file. This page is for the maintainers who
produce the export. The people who keep a copy read `INTERNAL.md`, which the export carries
(its source is `tools/internal/INTERNAL.md`).

## Run the exporter

```bash
python3 tools/export_internal.py --out /path/to/new-empty-folder
```

- `--out` must be missing or empty, and outside this repository. The exporter never writes anywhere else, and a failed
  run leaves nothing at `--out`.
- It exports `HEAD`, and reads `tools/internal_export.json` from the same snapshot, so an uncommitted edit to the
  mapping changes nothing. Only an explicit `--mapping <file>` is read from disk. Uncommitted changes are not in the
  export; it warns when there are some.
- A path that is empty, absolute, has a `.` or `..` part or a backslash, or resolves outside the export folder is
  refused, and nothing is left at `--out`.
- The same commit and mapping give the same files. The source commit sha is recorded in
  `.internal-config.state.json` and nowhere else.
- After the scan (below) it checks the export in a scratch copy with the lowest supported Python it finds, preferring
  `python3.12` on `PATH`: `tools/validate.py`, `tools/materialize.py --check`, `tools/build_catalog.py --check`,
  `tools/archive_eval_results.py --check`, `tools/check_eval_definitions.py`, `tools/configure.py --check`, every
  `tests/test_*.py` and `node --test site/test/`. It prints which interpreter ran, and says so when 3.12 is not on
  `PATH`. `--no-tests` skips the test files, `--no-self-check` skips all of it, and `--keep-on-failure` keeps the
  incomplete export for inspection.
- It then scans the whole export, case-insensitively, for the forbidden terms in the mapping, and for outside hosts
  outside the allowed paths. Each hit is printed with its path and line, and the run exits 1.

## What the mapping holds

`tools/internal_export.json` is the single list of what changes.

| Section | What it does |
| --- | --- |
| `keys` | The config keys: each has a neutral working `default`, a validation `rule` and a `meaning`. `INTERNAL.md` lists exactly these keys; `tests/test_export_internal.py` checks it. `marketplace_source` is the git URL in the `marketplace add` commands (and `GITHUB_SOURCE` in `tools/skill_manager.py` and `site/src/commands.js`); `repository` keeps `owner/name` for the catalog and links, and for the command text the eval board shows (`tests/test_eval_board.py` allows no `https://` text in that page). |
| `remove` | Files left out: every `doc/plan-*.md`, `doc/e2e-evaluation.md`, `doc/eval-results.md`, `doc/skill-manager-redesign.md`, this page, and the exporter, its mapping and its test. |
| `remove_text` | An exact block of text removed from a file. |
| `rename` | A file whose name carries an outside term. |
| `replace` | An exact `old` text, in the files matching `paths`, becomes a key's default (`key`) or fixed neutral text (`new`). `within` narrows it to `old` inside a longer text, for a value that means two things. Entries apply in order, so list a longer text before a text inside it. |
| `write` | A file replaced by a starter (`CHANGELOG.md`). |
| `generated` | A file rebuilt in the export instead of edited (`catalog.json`). |
| `allowed_outside_hosts` | The paths that may keep an outside host. |
| `forbidden_terms`, `outside_host_patterns` | What the final scan looks for. |

There is no key for links to the Claude Code documentation: only the archived eval runs hold them today, and those
are kept as recorded (see `allowed_outside_hosts`). Add a key the day a file outside the archive holds one.

The defaults are working values, so the export passes its own checks before anyone configures it. The exporter checks
that each default occurs only where the mapping put it, because `configure.py` replaces a key only in the files the
state file lists for it.

## When the exporter reports drift

The mapping describes the source as it was. When the source changes, the exporter stops and names the cause:

- **An entry matches nothing.** The text it replaced or removed is gone or moved. Edit the entry to the new text, or
  delete it when the source no longer needs it.
- **A forbidden term or an outside host is left behind.** New text mentions an outside organization, person or host.
  Prefer to fix the source. Where the value is real information about the project, add a `replace` entry; where it
  is a name that should be configurable, add a key.
- **A default occurs where the mapping did not put it.** Ordinary text now contains a placeholder such as
  `your-org`. Reword the text, or choose a different default.
- **A config key is not used.** Drop it from `keys`, or add the `replace` entry that uses it.

A pull request that adds an outside value, such as a new repository link, must add the mapping entry in the same pull
request. Add a key to `keys` only for a value an internal team would set differently; update `tools/internal/INTERNAL.md`
and `tools/configure.py` rules in the same change.

## How a team takes the export

A team keeps its internal copy on two branches: `upstream` holds only exports, each configured with the team's
`internal.config.json`, and `main` holds the team's own work. Each export is committed on `upstream` after the whole
worktree is replaced (so a file deleted here is deleted there), and `main` then merges `upstream`. Configuring before
the commit makes both branches carry the same values, so a merge shows only what changed in this repository. The
exact commands are in `tools/internal/INTERNAL.md`; `tests/test_export_internal.py` runs them on temporary git
repositories and fails when the page and the test differ. Hand the team a folder from `--out`; do not copy it over
their checkout. A new config key needs the team to add it to their config before they take the export that carries
it, so say so when you add one.

## `configure.py`

`tools/configure.py` lives in this repository too, so it is tested here, and the export carries it. Its behavior is
in its docstring and in `INTERNAL.md`. It replaces a key only in the files the state file lists for it, and refuses a
new value only when that value already occurs in a file it is about to rewrite; the same text in an unlisted file is
ignored, because that file is never touched. `python3 tests/test_configure.py` covers it on throwaway trees, and
`python3 tests/test_export_internal.py` runs it on a real export.
