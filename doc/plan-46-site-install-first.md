# Plan 46 — Put install first on the public page and show every plugin's skills at a glance

Status: implemented
Date: 2026-12-11
Branch: `feat/site-install-first`
Baseline: `main` at `f40475de487c835d4f607b2e636c74b684e20b4b`
Target: `site/app.js`, `site/model.js`, `site/site.css`, `site/index.html`, `site/test/model.test.js`,
`CHANGELOG.md`
Coder: sonnet — new page layout and small pure functions with tests; some design wording left to the coder

## Goal

A first-time visitor of the public page understands in one screen how to install, then sees every plugin with
its skills and what each skill does, without opening a plugin page. Today the home page leads with a hero, a
"featured" card and three steps about browsing scores; the install commands sit at the bottom ("Add the
marketplace once") or behind each plugin's fourth tab, and the skills of a plugin are only visible after
clicking it. The user asked on 2026-12-11: install first, show which skills each plugin has and what they do,
and how to install, as simple and approachable as possible.

## Decisions

1. **The home page has three parts, in this order: a short hero, an "Install in 3 steps" card, an "All plugins"
   list.**
   - Hero: the title "Skills for your coding agent" and one sentence:
     "<n> plugins, <m> skills for Claude Code and GitHub Copilot CLI. Install a plugin, then just ask: the
     right skill starts on its own." No marketplace version line, no eval sentence.
   - The featured card and the three browsing steps (`.steps`, `.featured`) are removed from the home page.
     `catalog.featured` stays in the catalog and in `catalog.js` validation (the Skill Manager and tests use
     it); the page simply no longer draws it.
   - Rejected: keeping the browsing steps, because they explain scores, not installing, and push install down.
2. **The install card has a host switch and three numbered steps.**
   - Switch: two buttons, "Claude Code" and "Copilot CLI", bound to the same `state.host` as the sidebar's
     host switch, so one click changes the commands on the whole page and the scores in the sidebar. The
     sidebar switch's group label changes from "Eval host" to "Host".
   - Step 1 "Add the marketplace (once)": the `marketplace-add` command for that host, with Copy.
   - Step 2 "Install a plugin": the install command of the first plugin in the catalog as the example, with
     Copy, and the line "Every plugin below has its own install command."
   - Step 3 "Just ask": "Open Claude Code (or Copilot CLI) in your project and ask in plain words, for example
     ‘Write tests for src/parser.py’ or ‘Review my changes’. The matching skill loads on its own." The two
     examples are the README's Quick start examples.
   - Commands come only from `commands.build` / `commands.display`, as today.
   - Rejected: showing both hosts side by side, because it doubles every command and the user asked for simple.
3. **"All plugins" is a list of cards, one per plugin, in the marketplace order.** Each card shows:
   - the plugin name, linking to its page (`#/plugin/<name>`), and its skill count;
   - "What it's for": the first sentence of the plugin `description`;
   - the skills as a list: each skill name (monospace) and its catalog `description` (already one sentence);
   - the plugin's install command for the chosen host, with Copy.
   - No scores on the cards; scores stay in the sidebar and on the plugin page.
   - Rejected: a table, because skill descriptions do not fit columns on a phone; rejected: scores on the
     cards, because they add numbers a newcomer does not need to decide what to install.
4. **The plugin page puts install right under its hero.** A card "Install <plugin>" shows the two commands
   for the chosen host (the same host switch as the home page) above the tabs. The Install tab is removed.
   The tabs become Skills, Scores, Runs, and Skills is the default tab. "Overview" is renamed "Scores"
   because it only holds scores. Arrow-key tab navigation keeps working over three tabs.
   - Rejected: keeping Install as a tab, because the user asked for install at the top.
5. **New pure functions in `site/model.js`, tested in `site/test/model.test.js`; `app.js` only draws.**
   - `firstSentence(text)`: the text up to and including the first `. ` (period then space) or the whole text
     when there is none, trimmed. A period inside a code span or a version number such as `0.1.0` is not
     followed by a space, so it does not cut.
   - `hostInstall(catalog, host, plugin)`: `{label, add, install}` for one host (labels and texts as
     `installSteps` builds them), or `null` when the host has no command or the plugin name is unsafe.
   - `pluginCards(catalog, host)`: `[{name, hash, skillCount, summary, skills: [{name, description}],
     install}]`, where `install` is the install command text or `null`.
   - `installSteps` stays unchanged (its tests pin the extension's commands).
   - Rejected: computing these in `app.js`, because `node --test` cannot load the DOM code.
6. **Plain English, short words.** The page stays English, because `AGENTS.md` says repository documentation is
   written in English and the page is public. Rejected: a Vietnamese page, because it would leave the rest of
   the repository and README in another language.
7. **Small text fixes that follow:** the `<meta name="description">` says "Plugins and skills for Claude Code
   and GitHub Copilot CLI: what each does and the two commands that install it."; the footer keeps its README
   link. A `CHANGELOG.md` line under `[Unreleased]` → `### Changed`.

8. **The band at the top keeps one height in every view** (the user asked on 2026-12-11, after the pull request
   opened, because it grew and shrank when moving between the home page and a plugin page). Home and plugin page
   draw it with one function and three one-line rows: a small meta line, the title, and one line (home: plugin
   and skill counts; plugin: its skill names). Long text ends in an ellipsis with the full text as its tooltip.
   The plugin's full description moves to the top of its Skills tab. On a narrow screen the plugin mark is 48 px.
   - Rejected: a fixed pixel height with a clamped multi-line description, because text would be cut at
     different points on each screen width.

## Scope

In:

- `site/app.js`: `catalogView`, `pluginView`, a new install card, plugin cards, tab list, host switch sync.
- `site/model.js`: `firstSentence`, `hostInstall`, `pluginCards` (exported, so `browser.test.js` sees them).
- `site/site.css`: styles for the install card and plugin cards; remove the now-unused `.steps` and `.featured`
  rules and their media-query lines.
- `site/index.html`: meta description, host switch label.
- `site/test/model.test.js`: tests for the three new functions.
- `CHANGELOG.md`.

Out:

- `catalog.json`, `tools/build_catalog.py`, `tools/build_site.py`, `site/src/*` (no change to the data or the
  command rules).
- The README and the Skill Manager.
- Translating the page.

## Baseline

| Existing | Keep, change, or remove |
| --- | --- |
| `site/app.js` `catalogView` (hero, featured, steps, "Add the marketplace once") | Change to Decisions 1–3 |
| `site/app.js` `pluginView`, `TABS`, `installPanel` | Change to Decision 4; `installPanel` removed |
| `site/app.js` `renderHostSwitch` | Keep; also re-render the main area's switch (Decision 2) |
| `site/app.js` `copyBlock` | Keep and reuse |
| `site/model.js` `installSteps`, `counts`, `hashFor` | Keep; reuse |
| `site/src/commands.js` `build`, `display` | Keep; the only source of command text |
| `site/test/browser.test.js` (globals equal Node exports) | Keep; must still pass with the new exports |
| `site/site.css` `.steps`, `.featured` | Remove |

## Tech stack and constraints

Default: no dependency and no build step; every catalog text reaches the DOM through `textContent` or
`setAttribute`, never `innerHTML`; the page loads only its own files (the CSP in `index.html` is unchanged).

## Acceptance criteria

- [ ] The new functions behave as Decision 5, including failure cases: an unsafe plugin name and a host with
  no command give `install: null` / `hostInstall` `null`; `firstSentence` keeps `0.1.0` and a text with no
  period whole — checked by `node --test site/test/`
- [ ] The home page shows, top to bottom: hero, install card with host switch, all nine plugin cards each
  with its skills and install command; switching host changes every command and the sidebar scores; the
  plugin page shows the install card above three tabs with Skills selected — checked by building
  (`python3 tools/build_site.py --out /tmp/site46`), serving it (`python3 -m http.server --directory
  /tmp/site46 0`) and taking screenshots at 1280 px and 390 px wide, attached to the pull request
- [ ] No `innerHTML` in `site/` — checked by `grep -rn innerHTML site/app.js site/model.js` printing nothing
- [ ] The repository's required checks pass — checked by `python3 tools/validate.py`, `node --test
  site/test/`, `python3 tools/build_site.py --out <tmp>`, and the rows of
  `.github/skills/skills-verification-kit/SKILL.md` that the diff affects (`site-tests-node22`,
  `site-tests-node18`, `pages-site`)

## Risks

| Risk | How it is handled |
| --- | --- |
| Two host switches drift apart | Both render from `state.host`; one function re-renders both on click |
| A long skill description or plugin name overflows a card on a phone | `overflow-wrap:anywhere` and a 390 px screenshot |
| `firstSentence` cuts a description badly | Unit tests with every current plugin description in `catalog.json` |
| `site-tests-node18` cannot run on the planning machine | Install Node 18 as the planning recipe says, or tell the user before pushing |

## Open questions

None.
