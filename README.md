# Skills (demo MVP)

A small marketplace of Agent Skills,
grouped into installable **plugins**. They work in GitHub Copilot, Claude Code and any other skills-compatible
agent. This is a trimmed demo: two plugins, five skills, a web page to browse them and a local manager to
register and install them.

> This checkout is a **template**. Organization, repository and product names are placeholders such as
> `{{ORG_NAME}}`. Fill them once from a config file (see [Run the demo](#run-the-demo)).

## Plugins

| Plugin | Skills | What it's for |
| ------ | ------ | ------------- |
| [`verification`](plugins/verification/) | `setup-verification`, `verify-change` | Give a repo its own verification kit (build, lint, static analysis and test checks with pass criteria, a feature map, evidence capture), then verify any change against its goal with evidence for every check and one honest verdict |
| [`testing`](plugins/testing/) | `write-tests`, `review-tests`, `debug-failing-test` | Write, audit and debug tests in the framework the repo already uses. **Can install your project's test runner**, with your agreement, never unattended |

## Run the demo

You need Python 3.12+ and, for the web page tests, Node 18+. There is nothing to install.

**1. Fill the placeholders.** Copy the sample config, edit the values, and write a filled copy:

```bash
cp config.example.toml my-config.toml        # edit the values
python3 tools/fill_placeholders.py my-config.toml --out ../skills-demo --verify
cd ../skills-demo
```

`--verify` runs the structure check, the shared-copy check and the catalog check on the result. What each value
means: [`doc/placeholders.md`](doc/placeholders.md).

**2. Browse the plugins on the web page.** It is plain HTML and JavaScript, built from `catalog.json`:

```bash
python3 tools/build_site.py --out /tmp/skills-site
python3 -m http.server -d /tmp/skills-site 8000      # open http://localhost:8000/
```

The page lists each plugin with its skills and the exact commands that register the marketplace and install it.

**3. Register and install with the Skill Manager.** A local page, on `127.0.0.1` only, to register the marketplace
with Copilot CLI or Claude Code and install, update or remove plugins:

```bash
python3 tools/skill_manager.py
```

Or use the commands directly (with your values):

```bash
claude plugin marketplace add <REPO_SLUG>
claude plugin install verification@<MARKETPLACE_NAME>
```

**4. Try a skill on a deliberately broken project.** [`fixtures/`](fixtures/) holds small projects with planted
defects. Open one scenario folder in your agent and ask, for example, "verify my branch" in
`fixtures/07-unverified-change/`. [`fixtures/EXPECTED.md`](fixtures/EXPECTED.md) is the answer key: keep it out
of the session.

## Check everything

```bash
python3 tools/validate.py                      # structure of the plugins and manifests
python3 tools/materialize.py --check           # shared files and their copies agree
python3 tools/build_catalog.py --check         # catalog.json is up to date
for t in tests/test_*.py; do python3 "$t" || break; done
node --test site/test/                         # the web page
```

Run these on the filled copy: the template still holds placeholders.

Some skills say "use `review-code`" or "use `document-codebase`" when a request belongs to a sibling skill. Those
siblings live in plugins of the full marketplace that this demo does not ship.

## Safety

Skills are injected into an agent's context and are **not verified by the platform**: review anything you install.
Bundled scripts never install packages. The one exception is `testing`, which can install your project's
existing test runner: it tells you first, asks before anything that rewrites your files, and never runs where no
one can be asked (CI, coding agents, `-p` mode, subagents).
See [`plugins/testing/README.md`](plugins/testing/README.md#installing-packages).

## Contributing

Read [`CONTRIBUTING.md`](CONTRIBUTING.md). A new plugin needs an entry in
[`.github/plugin/marketplace.json`](.github/plugin/marketplace.json) (and its identical copy in
`.claude-plugin/`) **and** a row in the table above. Content shared between plugins lives in
[`shared/`](shared/) and is copied in by `tools/materialize.py`: edit the source, never the copies.
[`doc/running-evals.md`](doc/running-evals.md) shows how to run the evals.
