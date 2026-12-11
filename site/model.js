'use strict';
// What the public page shows, as plain data: routes, the plugin list, the stats, the skill and case rows and the
// install commands. No DOM, so `node --test site/test/` loads it; app.js draws it. The rules (install commands,
// score colors and text, search) come from the page's own src/ modules, which load here through `require` and in a
// browser through the globals the three vendor/ scripts set, so the page and its tests cannot drift.
(function () {
const theme = typeof require === 'function' ? require('./src/theme') : EurusTheme;
const commands = typeof require === 'function' ? require('./src/commands') : EurusCommands;
const catalogs = typeof require === 'function' ? require('./src/catalog') : EurusCatalog;

const ROUTE_PREFIX = '#/plugin/';

// The route of a location hash: {view: 'catalog'} or {view: 'plugin', name}. Anything that is not exactly
// `#/plugin/<name>` with a safe name that the catalog lists is the catalog, so a hostile hash never reaches the DOM.
function parseRoute(hash, catalog) {
  const value = typeof hash === 'string' ? hash : '';
  if (value.indexOf(ROUTE_PREFIX) !== 0) return { view: 'catalog' };
  const name = value.slice(ROUTE_PREFIX.length);
  if (!commands.NAME.test(name)) return { view: 'catalog' };
  if (!catalog || !catalog.plugins.some((p) => p.name === name)) return { view: 'catalog' };
  return { view: 'plugin', name };
}

function hashFor(name) {
  return commands.NAME.test(String(name)) ? ROUTE_PREFIX + name : '#/';
}

function byteLength(text) {
  return typeof TextEncoder === 'function' ? new TextEncoder().encode(text).length : String(text).length;
}

// The text of catalog.json to {ok: true, catalog} or {ok: false, error}: over 1 MB, bad JSON, another schemaVersion
// or an unsafe name is an error, and only the known fields of a good catalog come back.
function decodeCatalog(text) {
  const body = String(text);
  if (byteLength(body) > catalogs.MAX_BYTES) return { ok: false, error: 'The catalog is over 1 MB' };
  let raw;
  try {
    raw = JSON.parse(body);
  } catch (error) {
    return { ok: false, error: 'The catalog is not valid JSON' };
  }
  return catalogs.validateCatalog(raw);
}

function hostLabel(catalog, id) {
  return catalogs.hostLabel(catalog, id);
}

// The host the page opens on: Claude Code when the catalog has it, as the extension does, else the first.
function defaultHost(catalog) {
  return catalog.hosts.some((h) => h.id === 'claude') ? 'claude' : catalog.hosts[0].id;
}

function hostOrDefault(catalog, id) {
  return catalog.hosts.some((h) => h.id === id) ? id : defaultHost(catalog);
}

// The newest archived run in the whole catalog, as "26 Nov" (empty when there is none). The catalog holds no
// build time, so this is the date the scores were last refreshed.
function latestRunDay(catalog) {
  let latest = '';
  catalog.plugins.forEach((p) => p.runs.forEach((r) => { if (r.stamp > latest) latest = r.stamp; }));
  return catalogs.day(latest);
}

function counts(catalog) {
  return { plugins: catalog.plugins.length, skills: catalog.plugins.reduce((n, p) => n + p.skills.length, 0) };
}

// The sidebar list for a host and a search query: the extension's row (monogram, "2 skills · v0.1.0", the score
// for the host and its tooltip), in the marketplace's order. `noMatch` is the trimmed query when nothing matches.
function pluginList(catalog, host, query) {
  const label = hostLabel(catalog, host);
  const rows = catalog.plugins.filter((p) => catalogs.matches(p, query)).map((plugin) => {
    const row = catalogs.rowFor(plugin, { key: 'ok', action: null }, catalogs.summary(plugin, host), label);
    return { name: plugin.name, mark: theme.mark(plugin.name), sub: row.sub, score: row.score, noScore: row.noScore,
      hash: hashFor(plugin.name) };
  });
  return { rows, noMatch: !rows.length && String(query || '').trim() !== '' ? String(query).trim() : '' };
}

// The stats block of a plugin's Overview, for one host.
function overview(plugin, host, label) {
  const sum = catalogs.summary(plugin, host);
  const skills = { label: 'SKILLS', value: String(plugin.skills.length), unit: '', note: plugin.skills.map((s) => s.name.split('-')[0]).join(' · ') };
  const version = { label: 'VERSION', value: plugin.version || '—', unit: '', note: 'in the marketplace' };
  if (!sum) {
    return { has: false, title: 'No ' + label + ' run in the archive yet', body: 'Switch to the other host to see its scores.', kpis: [skills, version] };
  }
  const low = sum.cases < catalogs.LOW_CONFIDENCE;
  return {
    has: true, score: theme.percent(sum.score) + '%', pct: theme.percent(sum.score), role: theme.scoreRole(sum.score), low,
    note: low ? 'low confidence' : 'mean of ' + catalogs.plural(sum.cases, 'case', 'cases'),
    kpis: [{ label: 'CASES RUN', value: String(sum.cases), unit: ' / ' + sum.total, note: 'trusted runs only' }, skills, version]
  };
}

// One case's result on a host: "92%", "partial" or "error" for a latest run that is not trusted, "Not run".
function caseRow(c, host) {
  return { name: c.name, kind: c.kind, kindLabel: catalogs.KIND_LABEL[c.kind], description: c.description, result: catalogs.caseResult(c, host, null) };
}

// The Skills tab: each skill with its score on the host and its eval cases, grouped by kind.
function skillRows(plugin, host, label) {
  return plugin.skills.map((s) => {
    const r = s.evals.hosts[host];
    const low = !!r && r.cases < catalogs.LOW_CONFIDENCE;
    const tied = plugin.cases.filter((c) => c.skills.indexOf(s.name) >= 0).map((c) => caseRow(c, host));
    const byKind = ['fires', 'quiet', 'behavior'].map((kind) => ({ kind, label: catalogs.KIND_LABEL[kind], cases: tied.filter((c) => c.kind === kind) }))
      .filter((group) => group.cases.length);
    return {
      name: s.name, description: s.description, low, kinds: byKind, caseCount: tied.length,
      pct: r ? theme.percent(r.score) + '%' : '—', barPct: r ? Math.max(2, theme.percent(r.score)) : 0, role: r ? theme.scoreRole(r.score) : 'dim',
      meta: r ? r.cases + '/' + s.evals.cases + ' · ' + catalogs.day(r.latest) + (low ? ' · low confidence' : '') : 'Not run on ' + label
    };
  });
}

// The Runs tab: every case of the plugin with its latest result, once per host.
function runSections(catalog, plugin) {
  return catalog.hosts.map((h) => ({ id: h.id, label: h.label, cases: plugin.cases.map((c) => caseRow(c, h.id)) }));
}

// The Install tab: per host, the commands in the order to run them, each as the exact text to copy.
function installSteps(catalog, plugin) {
  const steps = [];
  catalog.hosts.forEach((h) => {
    try {
      steps.push({ id: h.id, label: h.label, commands: [
        { label: 'Add the marketplace, once', text: commands.display(commands.build(h.id, 'marketplace-add', { source: 'github' })) },
        { label: 'Install the plugin', text: commands.display(commands.build(h.id, 'install', { plugin: plugin.name })) }
      ] });
    } catch (error) {
      // a host this version of the page has no command for is left out
    }
  });
  return steps;
}

// The first sentence of a description: up to and including the first period that is followed by a space, or the
// whole text when there is none. `0.1.0` and a period inside a code span are not followed by a space, so they stay.
function firstSentence(text) {
  const body = String(text === null || text === undefined ? '' : text).trim();
  const at = body.indexOf('. ');
  return at < 0 ? body : body.slice(0, at + 1).trim();
}

// One host's two commands for a plugin, as installSteps builds them: {label, add, install}; null when the host is
// not in the catalog, this version of the page has no command for it, or the plugin name is unsafe.
function hostInstall(catalog, host, plugin) {
  const entry = catalog && catalog.hosts ? catalog.hosts.find((h) => h.id === host) : null;
  if (!entry || typeof plugin !== 'string' || !commands.NAME.test(plugin)) return null;
  try {
    return {
      label: entry.label,
      add: commands.display(commands.build(host, 'marketplace-add', { source: 'github' })),
      install: commands.display(commands.build(host, 'install', { plugin }))
    };
  } catch (error) {
    return null;
  }
}

// The home page's plugin cards for a host, in the marketplace's order. `install` is the install command text or null.
function pluginCards(catalog, host) {
  return catalog.plugins.map((p) => {
    const found = hostInstall(catalog, host, p.name);
    return {
      name: p.name, hash: hashFor(p.name), skillCount: p.skills.length, summary: firstSentence(p.description),
      skills: p.skills.map((sk) => ({ name: sk.name, description: sk.description })),
      install: found ? found.install : null
    };
  });
}

// Palette -> CSS custom properties as [name, value] pairs.
function themeVariables(name) {
  const palette = theme.PALETTES[theme.themeName(name)];
  return Object.keys(palette).map((key) => ['--' + key, palette[key]]);
}

const api = { ROUTE_PREFIX, parseRoute, hashFor, decodeCatalog, hostLabel, defaultHost, hostOrDefault, latestRunDay, counts, pluginList,
  overview, caseRow, skillRows, runSections, installSteps, firstSentence, hostInstall, pluginCards, themeVariables };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
else globalThis.EurusSite = api;
})();
