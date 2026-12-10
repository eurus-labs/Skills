'use strict';
// Draws the public catalog page. Every catalog text reaches the DOM through textContent or setAttribute, never
// through innerHTML, and the page loads nothing but its own files (see the CSP in index.html). The data and the
// rules come from model.js and the src/ modules in vendor/.
(function () {
const theme = SkillsTheme;
const catalogs = SkillsCatalog;
const site = SkillsSite;

const THEME_KEY = 'skills-site-theme';
const SVG = 'http://www.w3.org/2000/svg';
const TABS = [['overview', 'Overview'], ['skills', 'Skills'], ['runs', 'Runs'], ['install', 'Install']];

const state = { catalog: null, error: null, loading: true, theme: theme.DEFAULT_THEME, host: null, q: '', tab: 'overview', route: { view: 'catalog' } };

// --- small DOM helpers: text only ------------------------------------------------------------------------

// h('a', {class: 'x', href: '#/'}, 'text', child): `text` and `class` are special, every other key is an attribute.
function h(tag, attrs, ...kids) {
  const node = document.createElement(tag);
  fill(node, attrs, kids);
  return node;
}

function s(tag, attrs, ...kids) {
  const node = document.createElementNS(SVG, tag);
  fill(node, attrs, kids);
  return node;
}

function fill(node, attrs, kids) {
  Object.keys(attrs || {}).forEach((key) => {
    const value = attrs[key];
    if (value === null || value === undefined || value === false) return;
    if (key === 'text') node.textContent = String(value);
    else if (key === 'class') node.setAttribute('class', value);
    else node.setAttribute(key, value === true ? '' : String(value));
  });
  kids.forEach((kid) => {
    if (kid === null || kid === undefined || kid === false) return;
    node.appendChild(typeof kid === 'string' ? document.createTextNode(kid) : kid);
  });
}

function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function put(node, ...kids) {
  clear(node);
  kids.forEach((kid) => { if (kid) node.appendChild(kid); });
}

function tile(text, size) {
  return h('span', { class: 'tile s' + size, 'aria-hidden': 'true', text });
}

function icon(paths, size) {
  const svg = s('svg', { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': 2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' });
  paths.forEach((d) => svg.appendChild(s('path', { d })));
  return svg;
}

const ICON = {
  copy: ['M9 9h10v10H9z', 'M5 15V5h10'],
  check: ['M5 12.5l4.5 4.5L19 7.5'],
  alert: ['M12 8v5', 'M12 16.5v.01', 'M10.3 3.9 2.6 17.5A2 2 0 0 0 4.4 20.5h15.2a2 2 0 0 0 1.8-3L13.7 3.9a2 2 0 0 0-3.4 0z']
};

// --- storage and theme -----------------------------------------------------------------------------------

function readStored() {
  try {
    return window.localStorage.getItem(THEME_KEY);
  } catch (error) {
    return null;
  }
}

function storeTheme(name) {
  try {
    window.localStorage.setItem(THEME_KEY, name);
  } catch (error) {
    // storage is blocked: the choice lasts for this visit only
  }
}

function applyTheme(name) {
  const chosen = theme.themeName(name);
  state.theme = chosen;
  const root = document.documentElement;
  site.themeVariables(chosen).forEach((pair) => root.style.setProperty(pair[0], pair[1]));
  root.setAttribute('data-theme', chosen);
  renderThemeSwitch();
}

function renderThemeSwitch() {
  const box = document.getElementById('theme-switch');
  put(box, ...theme.THEMES.map((name) => {
    const button = h('button', { type: 'button', 'aria-pressed': String(name === state.theme), text: name.charAt(0).toUpperCase() + name.slice(1) });
    button.addEventListener('click', () => {
      storeTheme(name);
      applyTheme(name);
    });
    return button;
  }));
}

// --- the catalog file ------------------------------------------------------------------------------------

// The body of a response as text, stopping at the 1 MB limit instead of reading the rest.
async function readLimited(response) {
  const max = catalogs.MAX_BYTES;
  if (!response.body || typeof response.body.getReader !== 'function') {
    const text = await response.text();
    if (text.length > max) throw new Error('The catalog is over 1 MB');
    return text;
  }
  const reader = response.body.getReader();
  const chunks = [];
  let size = 0;
  for (;;) {
    const part = await reader.read();
    if (part.done) break;
    size += part.value.length;
    if (size > max) {
      reader.cancel();
      throw new Error('The catalog is over 1 MB');
    }
    chunks.push(part.value);
  }
  const bytes = new Uint8Array(size);
  let at = 0;
  chunks.forEach((chunk) => { bytes.set(chunk, at); at += chunk.length; });
  return new TextDecoder('utf-8').decode(bytes);
}

async function loadCatalog() {
  state.loading = true;
  state.error = null;
  render();
  try {
    const response = await fetch('catalog.json', { cache: 'no-cache', credentials: 'omit' });
    if (!response.ok) throw new Error('catalog.json could not be loaded (HTTP ' + response.status + ')');
    const decoded = site.decodeCatalog(await readLimited(response));
    if (!decoded.ok) throw new Error(decoded.error);
    state.catalog = decoded.catalog;
    state.host = site.hostOrDefault(decoded.catalog, state.host);
  } catch (error) {
    state.catalog = null;
    state.error = error && error.message ? error.message : 'catalog.json could not be loaded';
  }
  state.loading = false;
  state.route = site.parseRoute(window.location.hash, state.catalog);
  render();
}

// --- pieces ----------------------------------------------------------------------------------------------

function ring(pct, role) {
  const clamp = Math.max(0, Math.min(100, pct));
  return s('svg', { width: 58, height: 58, viewBox: '0 0 58 58', 'aria-hidden': 'true' },
    s('circle', { class: 'track', cx: 29, cy: 29, r: 24, fill: 'none', 'stroke-width': 6 }),
    s('circle', { class: 'arc ' + role, cx: 29, cy: 29, r: 24, fill: 'none', 'stroke-width': 6, 'stroke-linecap': 'round', pathLength: 100,
      'stroke-dasharray': clamp + ' 100', transform: 'rotate(-90 29 29)' }));
}

function stat(label, value, unit, note) {
  return h('div', { class: 'card stat' }, h('span', { class: 'k', text: label }),
    h('span', { class: 'v' }, value, unit ? h('small', { text: unit }) : null), h('span', { class: 'n', text: note }));
}

// The exact text shown is the text copied; the "$ " is drawn by CSS, so it is not part of either.
function copyBlock(label, text) {
  const button = h('button', { type: 'button', class: 'btn sm', 'aria-label': 'Copy: ' + text }, icon(ICON.copy, 13), h('span', { text: 'Copy' }));
  button.addEventListener('click', async () => {
    const done = await copyText(text);
    put(button, icon(done ? ICON.check : ICON.alert, 13), h('span', { text: done ? 'Copied' : 'Select and copy' }));
    window.setTimeout(() => put(button, icon(ICON.copy, 13), h('span', { text: 'Copy' })), 1800);
  });
  return h('div', { class: 'cmd' }, h('span', { class: 'lbl', text: label }), h('div', { class: 'line' }, h('code', { text }), button));
}

async function copyText(text) {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch (error) {
    // fall through to the older route
  }
  try {
    const area = h('textarea', { class: 'sr', 'aria-hidden': 'true', tabindex: '-1', readonly: true });
    area.value = text;
    document.body.appendChild(area);
    area.select();
    const done = document.execCommand('copy');
    document.body.removeChild(area);
    return done;
  } catch (error) {
    return false;
  }
}

function resultNode(result) {
  return h('div', { class: 'res' }, h('span', { class: 'rt c-' + result.role, text: result.text }), h('span', { class: 'rm', text: result.meta }));
}

function caseRowNode(c) {
  return h('div', { class: 'crow' }, h('span', { class: 'kind ' + c.kind, text: c.kindLabel }),
    h('div', { class: 'cn' }, h('span', { class: 'cname', text: c.name }), h('span', { class: 'cdesc', text: c.description })), resultNode(c.result));
}

// --- the sidebar -----------------------------------------------------------------------------------------

function renderHostSwitch() {
  const box = document.getElementById('host-switch');
  if (!state.catalog) {
    put(box);
    return;
  }
  put(box, ...state.catalog.hosts.map((host) => {
    const button = h('button', { type: 'button', 'aria-pressed': String(host.id === state.host), text: host.label });
    button.addEventListener('click', () => {
      state.host = host.id;
      renderHostSwitch();
      renderList();
      renderMain();
    });
    return button;
  }));
}

function renderList() {
  const nav = document.getElementById('plugin-list');
  if (!state.catalog) {
    put(nav);
    return;
  }
  const list = site.pluginList(state.catalog, state.host, state.q);
  const current = state.route.view === 'plugin' ? state.route.name : null;
  const rows = list.rows.map((row) => h('a', { class: 'prow', href: row.hash, 'aria-current': row.name === current ? 'page' : null },
    tile(row.mark, 30),
    h('span', { class: 'names' }, h('span', { class: 'pname', text: row.name }), h('span', { class: 'psub', text: row.sub })),
    row.score ? h('span', { class: 'pscore c-' + row.score.role, title: row.score.title, text: row.score.text })
      : h('span', { class: 'pscore c-dim', title: 'No ' + site.hostLabel(state.catalog, state.host) + ' eval run yet', text: '—' })));
  put(nav, ...rows, list.noMatch ? h('p', { class: 'nomatch', role: 'status', text: 'No plugin or skill matches “' + list.noMatch + '”.' }) : null);
}

// --- the main area ---------------------------------------------------------------------------------------

function errorView() {
  const retry = h('button', { type: 'button', class: 'btn', text: 'Try again' });
  retry.addEventListener('click', loadCatalog);
  return h('div', { class: 'wrap' }, h('div', { class: 'notice bad', role: 'alert' }, h('span', { class: 'icon' }, icon(ICON.alert, 18)),
    h('div', { class: 'stack' }, h('span', { class: 'title', text: 'The catalog could not be loaded' }), h('span', { class: 'body', text: state.error }),
      h('div', { class: 'actions' }, retry))));
}

function catalogView() {
  const catalog = state.catalog;
  const total = site.counts(catalog);
  const featured = catalog.featured && catalog.plugins.find((p) => p.name === catalog.featured.plugin);
  const day = site.latestRunDay(catalog);
  const hero = h('section', { class: 'hero' }, h('div', { class: 'inner' }, h('div', { class: 'text' },
    h('span', { class: 'hmeta' }, h('span', { class: 'eyebrow', text: 'MARKETPLACE' }), h('span', { text: (catalog.marketplace.name || '{{MARKETPLACE_NAME}}') + (catalog.marketplace.version ? ' · v' + catalog.marketplace.version : '') })),
    h('h1', { text: 'Skills for your coding agent' }),
    h('p', { class: 'desc', text: catalogs.plural(total.plugins, 'plugin', 'plugins') + ' with ' + catalogs.plural(total.skills, 'skill', 'skills') +
      ' for GitHub Copilot CLI and Claude Code. Each one shows how well it scores in evals' + (day ? ' (latest run ' + day + ')' : '') +
      ' and the exact commands that install it.' }))));
  const steps = h('ol', { class: 'steps' },
    h('li', { class: 'card' }, h('span', { class: 'n', text: 'STEP 1' }), h('span', { class: 't', text: 'Pick a plugin' }), h('span', { class: 's', text: 'Search by plugin, description or skill name, or open one from the list.' })),
    h('li', { class: 'card' }, h('span', { class: 'n', text: 'STEP 2' }), h('span', { class: 't', text: 'Check its scores' }), h('span', { class: 's', text: 'The Skills and Runs tabs show every eval case and its latest result on each host.' })),
    h('li', { class: 'card' }, h('span', { class: 'n', text: 'STEP 3' }), h('span', { class: 't', text: 'Copy the install commands' }), h('span', { class: 's', text: 'The Install tab has the two commands for Copilot CLI and for Claude Code.' })));
  const card = featured ? h('a', { class: 'featured', href: site.hashFor(featured.name) }, h('span', { class: 'badge', text: catalog.featured.note }),
    h('span', { class: 'name', text: featured.name }), h('span', { class: 'text', text: catalog.featured.text })) : null;
  const first = site.installSteps(catalog, catalog.plugins[0] || { name: 'planning' });
  const add = first.length ? h('section', { class: 'card sections' }, h('div', { class: 'panel' }, h('h2', { class: 'section', text: 'Add the marketplace once' }),
    ...first.map((host) => copyBlock(host.label, host.commands[0].text)))) : null;
  return h('div', null, hero, h('div', { class: 'wrap' }, card, steps, add));
}

function overviewPanel(plugin, label) {
  const view = site.overview(plugin, state.host, label);
  const stats = view.has
    ? h('div', { class: 'pstats' }, h('div', { class: 'card stat ring' }, ring(view.pct, view.role), h('div', { class: 'col' }, h('span', { class: 'k', text: 'EVAL SCORE' }),
      h('span', { class: 'v', text: view.score }), h('span', { class: 'n' + (view.low ? ' c-warn' : ''), text: view.note }))),
    ...view.kpis.map((k) => stat(k.label, k.value, k.unit, k.note)))
    : h('div', null, h('div', { class: 'empty' }, h('span', { class: 't', text: view.title }), h('span', { class: 's', text: view.body })),
      h('div', { class: 'pstats' }, ...view.kpis.map((k) => stat(k.label, k.value, k.unit, k.note))));
  return h('div', { class: 'panel' }, stats, h('p', { class: 'helpbox', text: catalogs.HELP_TEXT }));
}

function skillsPanel(plugin, label) {
  const rows = site.skillRows(plugin, state.host, label);
  if (!rows.length) return h('div', { class: 'panel' }, h('p', { class: 'runnote', text: 'This plugin has no skills listed.' }));
  return h('div', { class: 'panel' }, h('div', { class: 'hostbar', text: 'Scores on ' + label + '. Change the host above the plugin list.' }),
    ...rows.map((row) => {
      const bar = h('span', { class: 'bar' }, h('span', { class: 'bg-' + row.role }));
      bar.firstChild.style.width = row.barPct + '%';
      const line = h('div', { class: 'line' }, h('div', { class: 'nm' }, h('span', { class: 'sname', text: row.name }), h('span', { class: 'sdesc', text: row.description })),
        h('div', { class: 'score' }, bar, h('span', { class: 'pct c-' + row.role, text: row.pct })), h('span', { class: 'meta ' + (row.low ? 'c-warn' : 'c-dim'), text: row.meta }));
      const cases = row.caseCount
        ? h('details', { class: 'cases', open: true }, h('summary', null, h('b', { text: catalogs.plural(row.caseCount, 'eval case', 'eval cases') }), ' on ' + label),
          ...row.kinds.map((group) => h('div', { class: 'group' }, h('h3', { text: group.label }), ...group.cases.map(caseRowNode))))
        : h('p', { class: 'runnote', text: 'No eval case is tied to this skill yet.' });
      return h('div', { class: 'srow' }, line, cases);
    }));
}

function runsPanel(plugin) {
  if (!plugin.cases.length) return h('div', { class: 'panel' }, h('p', { class: 'runnote', text: 'This plugin has no eval cases yet.' }));
  return h('div', { class: 'panel' }, h('p', { class: 'runnote', text: 'The latest result of each case on each host. Only a finished (trusted) run counts toward a score; a run that stopped early shows partial or error, and a case nobody has run shows Not run.' }),
    ...site.runSections(state.catalog, plugin).map((section) => h('section', { class: 'runhost' }, h('h3', { text: section.label }),
      h('div', { class: 'runs-list' }, ...section.cases.map(caseRowNode)))));
}

function installPanel(plugin) {
  const hosts = site.installSteps(state.catalog, plugin);
  return h('div', { class: 'panel' }, h('p', { class: 'runnote', text: 'Run the two commands in a terminal, in this order. The first registers the marketplace and is needed once per host.' }),
    ...hosts.map((host) => h('div', { class: 'irow' }, h('h3', { text: host.label }), ...host.commands.map((c) => copyBlock(c.label, c.text)))));
}

function pluginView(plugin) {
  const label = site.hostLabel(state.catalog, state.host);
  const counts = { overview: null, skills: plugin.skills.length, runs: plugin.cases.length, install: state.catalog.hosts.length };
  const tabs = h('div', { class: 'tabs', role: 'tablist', 'aria-label': 'Sections of ' + plugin.name }, ...TABS.map((tab) => {
    const button = h('button', { type: 'button', role: 'tab', id: 'tab-' + tab[0], 'aria-controls': 'panel', 'aria-selected': String(state.tab === tab[0]), tabindex: state.tab === tab[0] ? null : '-1' },
      tab[1], counts[tab[0]] === null ? null : h('span', { class: 'n', text: String(counts[tab[0]]) }));
    button.addEventListener('click', () => {
      state.tab = tab[0];
      renderMain();
    });
    button.addEventListener('keydown', (event) => {
      const at = TABS.findIndex((t) => t[0] === state.tab);
      const next = event.key === 'ArrowRight' ? (at + 1) % TABS.length : event.key === 'ArrowLeft' ? (at + TABS.length - 1) % TABS.length : -1;
      if (next < 0) return;
      event.preventDefault();
      state.tab = TABS[next][0];
      renderMain();
      document.getElementById('tab-' + state.tab).focus();
    });
    return button;
  }));
  const panel = state.tab === 'skills' ? skillsPanel(plugin, label) : state.tab === 'runs' ? runsPanel(plugin)
    : state.tab === 'install' ? installPanel(plugin) : overviewPanel(plugin, label);
  const body = h('div', { id: 'panel', role: 'tabpanel', 'aria-labelledby': 'tab-' + state.tab }, panel);
  const hero = h('section', { class: 'hero' }, h('div', { class: 'inner' }, tile(theme.mark(plugin.name), 76), h('div', { class: 'text' },
    h('span', { class: 'hmeta' }, h('span', { text: (state.catalog.marketplace.name || '{{MARKETPLACE_NAME}}') + ' · v' + plugin.version }),
      h('span', { text: catalogs.plural(plugin.skills.length, 'skill', 'skills') })),
    h('h1', { text: plugin.name }), h('p', { class: 'desc', text: plugin.description }))));
  return h('div', null, hero, h('div', { class: 'wrap' }, h('div', { class: 'card sections' }, tabs, body)));
}

function renderMain() {
  const main = document.getElementById('main');
  if (state.loading) {
    put(main, h('div', { class: 'wrap' }, h('p', { class: 'c-dim', role: 'status', text: 'Loading the catalog…' })));
    return;
  }
  if (!state.catalog) {
    put(main, errorView());
    return;
  }
  const plugin = state.route.view === 'plugin' ? state.catalog.plugins.find((p) => p.name === state.route.name) : null;
  document.title = plugin ? plugin.name + ' · {{PRODUCT_NAME}}' : '{{PRODUCT_NAME}}';
  put(main, plugin ? pluginView(plugin) : catalogView());
}

function renderHeader() {
  const meta = document.getElementById('meta');
  if (!state.catalog) {
    meta.textContent = '';
    return;
  }
  const day = site.latestRunDay(state.catalog);
  meta.textContent = (state.catalog.marketplace.name || '{{MARKETPLACE_NAME}}') + (day ? ' · latest eval run ' + day : '');
}

function render() {
  document.querySelector('.side').hidden = !state.catalog;
  document.querySelector('.layout').classList.toggle('solo', !state.catalog);
  renderHeader();
  renderHostSwitch();
  renderList();
  renderMain();
}

// --- start -----------------------------------------------------------------------------------------------

function onRoute() {
  const next = site.parseRoute(window.location.hash, state.catalog);
  const changed = next.view !== state.route.view || next.name !== state.route.name;
  state.route = next;
  if (changed) {
    state.tab = 'overview';
    window.scrollTo(0, 0);
  }
  renderList();
  renderMain();
}

function start() {
  document.getElementById('q').addEventListener('input', (event) => {
    state.q = event.target.value;
    renderList();
  });
  document.addEventListener('keydown', (event) => {
    const tag = event.target && event.target.tagName;
    if (event.key === '/' && tag !== 'INPUT' && tag !== 'TEXTAREA' && !event.metaKey && !event.ctrlKey && !event.altKey) {
      event.preventDefault();
      document.getElementById('q').focus();
    }
  });
  window.addEventListener('hashchange', onRoute);
  applyTheme(readStored());
  document.documentElement.classList.add('ready');
  loadCatalog();
}

start();
})();
