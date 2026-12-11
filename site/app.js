'use strict';
// Draws the public catalog page. Every catalog text reaches the DOM through textContent or setAttribute, never
// through HTML strings, and the page loads nothing but its own files (see the CSP in index.html). The data and the
// rules come from model.js and the src/ modules in vendor/.
(function () {
const theme = EurusTheme;
const catalogs = EurusCatalog;
const site = EurusSite;

const THEME_KEY = 'eurus-skills-theme';
const SVG = 'http://www.w3.org/2000/svg';
const TABS = [['skills', 'Skills'], ['scores', 'Scores'], ['runs', 'Runs']];

const state = { catalog: null, error: null, loading: true, theme: theme.DEFAULT_THEME, host: null, q: '', tab: 'skills', route: { view: 'catalog' } };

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

// One button per host, bound to state.host. The sidebar and the install card draw the same buttons, so one click
// changes the commands and the scores everywhere.
function hostButtons(where) {
  return state.catalog.hosts.map((host) => {
    const button = h('button', { type: 'button', 'data-host': host.id, 'aria-pressed': String(host.id === state.host), text: host.label });
    button.addEventListener('click', () => {
      state.host = host.id;
      renderHostSwitch();
      renderList();
      renderMain();
      if (where === 'main') {
        const again = document.querySelector('#main [data-host="' + host.id + '"]');
        if (again) again.focus();
      }
    });
    return button;
  });
}

function hostSwitch() {
  return h('div', { class: 'seg', role: 'group', 'aria-label': 'Host' }, ...hostButtons('main'));
}

function renderHostSwitch() {
  const box = document.getElementById('host-switch');
  if (!state.catalog) {
    put(box);
    return;
  }
  put(box, ...hostButtons('side'));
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

function installCard() {
  const catalog = state.catalog;
  const first = catalog.plugins[0] ? catalog.plugins[0].name : null;
  const found = first ? site.hostInstall(catalog, state.host, first) : null;
  const step = (n, title, ...body) => h('li', { class: 'step' }, h('span', { class: 'num', 'aria-hidden': 'true', text: String(n) }),
    h('div', { class: 'sbody' }, h('h3', { text: title }), ...body));
  const steps = h('ol', { class: 'isteps' },
    step(1, 'Add the marketplace (once)', found ? copyBlock(found.label, found.add) : h('p', { class: 'runnote', text: 'This page has no command for that host.' })),
    step(2, 'Install a plugin', found ? copyBlock(found.label, found.install) : null, h('p', { class: 'note', text: 'Every plugin below has its own install command.' })),
    step(3, 'Just ask', h('p', { class: 'note', text: 'Open Claude Code (or Copilot CLI) in your project and ask in plain words, for example ‘Write tests for src/parser.py’ or ‘Review my changes’. The matching skill loads on its own.' })));
  return h('section', { class: 'card install' }, h('div', { class: 'ihead' }, h('h2', { class: 'section', text: 'Install in 3 steps' }), hostSwitch()), steps);
}

function pluginCard(card) {
  const skills = card.skills.length
    ? h('ul', { class: 'cskills' }, ...card.skills.map((sk) => h('li', null, h('span', { class: 'sname', text: sk.name }), h('span', { class: 'sdesc', text: sk.description }))))
    : h('p', { class: 'runnote', text: 'No skills listed.' });
  return h('article', { class: 'card pcard' },
    h('div', { class: 'phead' }, h('h3', null, h('a', { href: card.hash, text: card.name })), h('span', { class: 'count', text: catalogs.plural(card.skillCount, 'skill', 'skills') })),
    h('p', { class: 'summary', text: card.summary }), skills,
    card.install ? copyBlock('Install', card.install) : null);
}

// The band at the top of every view. It has the same three one-line rows on the home page and on a plugin page, so
// its height does not jump when the view changes; long text ends in an ellipsis and the full text is its tooltip.
function heroBlock(mark, meta, title, line) {
  return h('section', { class: 'hero' }, h('div', { class: 'inner' }, mark ? tile(mark, 76) : null, h('div', { class: 'text' },
    h('span', { class: 'hmeta', text: meta }), h('h1', { text: title, title }), h('p', { class: 'desc', text: line, title: line }))));
}

function catalogView() {
  const catalog = state.catalog;
  const total = site.counts(catalog);
  const hero = heroBlock(null, 'Claude Code · GitHub Copilot CLI', 'Skills for your coding agent',
    catalogs.plural(total.plugins, 'plugin', 'plugins') + ', ' + catalogs.plural(total.skills, 'skill', 'skills') + '. Install one, then just ask.');
  const cards = site.pluginCards(catalog, state.host);
  const list = h('section', { class: 'plugins' }, h('h2', { class: 'section', text: 'All plugins' }), h('div', { class: 'pgrid' }, ...cards.map(pluginCard)));
  return h('div', null, hero, h('div', { class: 'wrap' }, installCard(), list));
}

function scoresPanel(plugin, label) {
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
  return h('div', { class: 'panel' }, h('p', { class: 'about', text: plugin.description }),
    h('div', { class: 'hostbar', text: 'Scores on ' + label + '. Change the host above the plugin list.' }),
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

function pluginView(plugin) {
  const label = site.hostLabel(state.catalog, state.host);
  const counts = { skills: plugin.skills.length, scores: null, runs: plugin.cases.length };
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
  const panel = state.tab === 'scores' ? scoresPanel(plugin, label) : state.tab === 'runs' ? runsPanel(plugin) : skillsPanel(plugin, label);
  const body = h('div', { id: 'panel', role: 'tabpanel', 'aria-labelledby': 'tab-' + state.tab }, panel);
  const hero = heroBlock(theme.mark(plugin.name), (state.catalog.marketplace.name || 'eurus-labs') + ' · v' + plugin.version, plugin.name,
    catalogs.plural(plugin.skills.length, 'skill', 'skills') + ': ' + plugin.skills.map((sk) => sk.name).join(', '));
  const found = site.hostInstall(state.catalog, state.host, plugin.name);
  const install = h('section', { class: 'card install' }, h('div', { class: 'ihead' }, h('h2', { class: 'section', text: 'Install ' + plugin.name }), hostSwitch()),
    found ? h('div', { class: 'icmds' }, copyBlock('Add the marketplace, once', found.add), copyBlock('Install the plugin', found.install))
      : h('p', { class: 'runnote', text: 'This page has no command for that host.' }));
  return h('div', null, hero, h('div', { class: 'wrap' }, install, h('div', { class: 'card sections' }, tabs, body)));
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
  document.title = plugin ? plugin.name + ' · Eurus Skills' : 'Eurus Skills';
  put(main, plugin ? pluginView(plugin) : catalogView());
}

function renderHeader() {
  const meta = document.getElementById('meta');
  if (!state.catalog) {
    meta.textContent = '';
    return;
  }
  const day = site.latestRunDay(state.catalog);
  meta.textContent = (state.catalog.marketplace.name || 'eurus-labs') + (day ? ' · latest eval run ' + day : '');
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
    state.tab = 'skills';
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
