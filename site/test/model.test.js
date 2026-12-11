'use strict';
// model.js: routes (with hostile ones), search, install commands per host, and the score text of a case.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const site = require('../model');
const catalogs = require('../src/catalog');
const { sample } = require('./fixture');

const catalog = catalogs.validateCatalog(sample()).catalog;

// --- routes ---

test('#/ and an empty or missing hash are the catalog', () => {
  for (const hash of ['#/', '', '#', undefined, null, 42, '#/plugins']) assert.deepStrictEqual(site.parseRoute(hash, catalog), { view: 'catalog' }, String(hash));
});

test('#/plugin/<name> is a plugin when the catalog lists it', () => {
  assert.deepStrictEqual(site.parseRoute('#/plugin/planning', catalog), { view: 'plugin', name: 'planning' });
  assert.deepStrictEqual(site.parseRoute('#/plugin/skill-authoring', catalog), { view: 'plugin', name: 'skill-authoring' });
});

test('a hostile or unknown route is the catalog, and never carries the text', () => {
  const hostile = ['#/plugin/../x', '#/plugin/<img src=x>', '#/plugin/<img src=x onerror=alert(1)>', '#/plugin/planning/../../x', '#/plugin/Planning',
    '#/plugin/', '#/plugin/nope', '#/plugin/planning ', '#/plugin/ planning', '#/plugin/%70lanning', '#/plugin/planning?x=1', '#/plugin/planning#x',
    '#/plugin/planning/skills', '#/plugin/__proto__', '#/plugin/constructor', '#/plugin/toString', '#plugin/planning', '#/Plugin/planning',
    'javascript:alert(1)', '#/plugin/a;rm -rf', '#/plugin/$(id)', '#/plugin/planning\n', '#/plugin/-planning', '#/plugin/"><script>alert(1)</script>'];
  for (const hash of hostile) assert.deepStrictEqual(site.parseRoute(hash, catalog), { view: 'catalog' }, JSON.stringify(hash));
});

test('with no catalog every route is the catalog', () => {
  assert.deepStrictEqual(site.parseRoute('#/plugin/planning', null), { view: 'catalog' });
});

test('a link to a plugin is built from a safe name only', () => {
  assert.strictEqual(site.hashFor('planning'), '#/plugin/planning');
  assert.strictEqual(site.hashFor('<img src=x>'), '#/');
  assert.strictEqual(site.hashFor('../x'), '#/');
});

// --- the catalog file ---

test('the committed catalog.json decodes', () => {
  const result = site.decodeCatalog(fs.readFileSync(path.join(__dirname, '..', '..', 'catalog.json'), 'utf8'));
  assert.strictEqual(result.ok, true, result.error);
  const marketplace = JSON.parse(fs.readFileSync(path.join(__dirname, '..', '..', '.github', 'plugin', 'marketplace.json'), 'utf8'));
  assert.strictEqual(result.catalog.plugins.length, marketplace.plugins.length);
});

test('a file that is not JSON, is over 1 MB, has another schemaVersion or an unsafe name is an error with a reason', () => {
  assert.match(site.decodeCatalog('not json').error, /not valid JSON/);
  assert.match(site.decodeCatalog('{"padding":"' + 'x'.repeat(catalogs.MAX_BYTES) + '"}').error, /over 1 MB/);
  assert.match(site.decodeCatalog(JSON.stringify(Object.assign(sample(), { schemaVersion: 2 }))).error, /schemaVersion/);
  const bad = sample();
  bad.plugins[0].name = '<img src=x>';
  assert.match(site.decodeCatalog(JSON.stringify(bad)).error, /is not allowed/);
  assert.match(site.decodeCatalog('[]').error, /not a JSON object/);
  assert.match(site.decodeCatalog('').error, /not valid JSON/);
});

test('a decoded catalog keeps only the known fields', () => {
  const doc = sample();
  doc.plugins[0].injected = '<script>alert(1)</script>';
  doc.extra = { x: 1 };
  const result = site.decodeCatalog(JSON.stringify(doc));
  assert.ok(result.ok);
  assert.ok(!('injected' in result.catalog.plugins[0]));
  assert.ok(!('extra' in result.catalog));
});

// --- search ---

test('the search matches a plugin name, its description and its skill names, ignoring case', () => {
  const names = (q) => site.pluginList(catalog, 'claude', q).rows.map((r) => r.name);
  assert.deepStrictEqual(names('PLAN'), ['planning']);
  assert.deepStrictEqual(names('work'), ['planning'], 'description: Turn a requirement into work');
  assert.deepStrictEqual(names('group-epics'), ['planning'], 'a skill name');
  assert.deepStrictEqual(names('document-codebase'), ['docs']);
  assert.deepStrictEqual(names('  docs  '), ['docs'], 'the query is trimmed');
  assert.deepStrictEqual(names(''), ['planning', 'docs', 'testing', 'review', 'skill-authoring'], 'every plugin, in the catalog\'s order');
  assert.deepStrictEqual(names('   '), names(''));
});

test('a search that matches nothing says what it searched for', () => {
  const list = site.pluginList(catalog, 'claude', '  zzz<b>  ');
  assert.deepStrictEqual(list.rows, []);
  assert.strictEqual(list.noMatch, 'zzz<b>');
  assert.strictEqual(site.pluginList(catalog, 'claude', '').noMatch, '');
});

test('a row has the monogram, the counts, the link and the score of the chosen host', () => {
  const rows = Object.fromEntries(site.pluginList(catalog, 'claude', '').rows.map((r) => [r.name, r]));
  assert.strictEqual(rows.planning.mark, 'Pl');
  assert.strictEqual(rows.planning.sub, '2 skills · v0.1.0');
  assert.strictEqual(rows.planning.hash, '#/plugin/planning');
  assert.strictEqual(rows.planning.score.text, '82%');
  assert.strictEqual(rows.planning.score.role, 'warn');
  assert.match(rows.planning.score.title, /Eval on Claude Code: 82% over 1 case, low confidence/);
  assert.strictEqual(rows['skill-authoring'].mark, 'SA');
  assert.strictEqual(rows.docs.score, null);
  assert.strictEqual(rows.docs.noScore, true);
  const copilot = Object.fromEntries(site.pluginList(catalog, 'copilot', '').rows.map((r) => [r.name, r]));
  assert.strictEqual(copilot.planning.score, null, 'a host with no trusted run has no score');
});

// --- install commands ---

test('install commands: the marketplace add, then the plugin install, for each host', () => {
  const steps = site.installSteps(catalog, catalog.plugins[0]);
  assert.deepStrictEqual(steps.map((h) => h.id), ['copilot', 'claude']);
  assert.deepStrictEqual(steps[1].commands.map((c) => c.text), ['claude plugin marketplace add eurus-labs/Skills', 'claude plugin install planning@eurus-labs']);
  assert.deepStrictEqual(steps[0].commands.map((c) => c.text), ['copilot plugin marketplace add eurus-labs/Skills', 'copilot plugin install planning@eurus-labs']);
  assert.deepStrictEqual(steps[1].commands.map((c) => c.label), ['Add the marketplace, once', 'Install the plugin']);
});

test('the install commands are the extension\'s commands, pinned by its commands.json', () => {
  const pins = JSON.parse(fs.readFileSync(path.join(__dirname, 'commands.json'), 'utf8'));
  const steps = site.installSteps(catalog, { name: pins.plugin });
  for (const host of steps) {
    const pinned = pins.cases.find((c) => c.host === host.id && c.action === 'install');
    assert.strictEqual(host.commands[1].text, pins.exe[host.id] + ' ' + pinned.args.join(' '));
  }
});

test('an unsafe plugin name or a host without a command gets no install command', () => {
  assert.deepStrictEqual(site.installSteps(catalog, { name: 'a;rm -rf' }), []);
  assert.deepStrictEqual(site.installSteps(catalog, { name: '../x' }), []);
  const other = catalogs.validateCatalog(Object.assign(sample(), { hosts: [{ id: 'claude', label: 'Claude Code' }, { id: 'newhost', label: 'New' }] })).catalog;
  assert.deepStrictEqual(site.installSteps(other, other.plugins[0]).map((h) => h.id), ['claude']);
});

// --- scores ---

test('the score text of a case: a trusted run is a percent, an untrusted one partial or error, no run is Not run', () => {
  const planning = catalog.plugins[0];
  const result = (name) => site.caseRow(planning.cases.find((c) => c.name === name), 'claude').result;
  assert.deepStrictEqual([result('analyze-requirements-fires').text, result('analyze-requirements-fires').role], ['100%', 'ok']);
  assert.strictEqual(result('analyze-requirements-quiet').text, 'partial', 'a run that stopped early is not a score');
  assert.strictEqual(result('analyze-requirements-quiet').role, 'dim');
  assert.strictEqual(result('analyze-requirements-works').text, 'error');
  assert.strictEqual(result('group-epics-fires').text, 'Not run');
  assert.strictEqual(site.caseRow(planning.cases[0], 'copilot').result.text, 'Not run', 'no run on the other host');
  assert.strictEqual(result('analyze-requirements-fires').meta, '3 runs · 26 Nov');
});

test('only trusted runs count toward the plugin score and the cases run', () => {
  const view = site.overview(catalog.plugins[0], 'claude', 'Claude Code');
  assert.strictEqual(view.has, true);
  assert.strictEqual(view.score, '82%');
  assert.strictEqual(view.role, 'warn');
  assert.strictEqual(view.kpis[0].label, 'CASES RUN');
  assert.strictEqual(view.kpis[0].value, '1', 'one trusted case of four');
  assert.strictEqual(view.kpis[0].unit, ' / 4');
  assert.strictEqual(view.low, true);
  assert.deepStrictEqual(view.kpis.map((k) => k.label), ['CASES RUN', 'SKILLS', 'VERSION']);
  assert.strictEqual(view.kpis[2].value, '0.1.0');
});

test('a host with no run shows no score and says so', () => {
  const view = site.overview(catalog.plugins[0], 'copilot', 'Copilot CLI');
  assert.strictEqual(view.has, false);
  assert.match(view.title, /No Copilot CLI run in the archive yet/);
  assert.deepStrictEqual(view.kpis.map((k) => k.label), ['SKILLS', 'VERSION']);
});

test('a skill row has its score, its meta and its eval cases grouped by kind', () => {
  const rows = site.skillRows(catalog.plugins[0], 'claude', 'Claude Code');
  const first = rows[0];
  assert.strictEqual(first.name, 'analyze-requirements');
  assert.strictEqual(first.pct, '98%');
  assert.strictEqual(first.role, 'ok');
  assert.strictEqual(first.caseCount, 3);
  assert.deepStrictEqual(first.kinds.map((g) => g.label), ['Must fire', 'Must stay quiet', 'Behavior']);
  assert.strictEqual(rows[1].meta, '2/2 · 25 Nov · low confidence');
  const none = site.skillRows(catalog.plugins[1], 'claude', 'Claude Code')[0];
  assert.strictEqual(none.pct, '—');
  assert.strictEqual(none.meta, 'Not run on Claude Code');
  assert.deepStrictEqual(none.kinds, []);
});

test('the runs tab lists every case once per host', () => {
  const sections = site.runSections(catalog, catalog.plugins[0]);
  assert.deepStrictEqual(sections.map((s) => s.label), ['Copilot CLI', 'Claude Code']);
  assert.ok(sections.every((s) => s.cases.length === 4));
});

// --- the header and the theme ---

test('the date in the header is the newest archived run, and the host defaults to Claude Code', () => {
  assert.strictEqual(site.latestRunDay(catalog), '26 Nov');
  assert.strictEqual(site.latestRunDay({ plugins: [{ runs: [] }] }), '');
  assert.strictEqual(site.defaultHost(catalog), 'claude');
  assert.strictEqual(site.hostOrDefault(catalog, 'copilot'), 'copilot');
  assert.strictEqual(site.hostOrDefault(catalog, 'nope'), 'claude');
  assert.deepStrictEqual(site.counts(catalog), { plugins: 5, skills: 3 });
});

test('the page takes its colors from the extension\'s palettes, and an unknown theme is Stone', () => {
  const stone = Object.fromEntries(site.themeVariables('stone'));
  assert.strictEqual(stone['--bg'], '#f1eee8');
  assert.deepStrictEqual(site.themeVariables('nope'), site.themeVariables('stone'));
  assert.deepStrictEqual(site.themeVariables(undefined), site.themeVariables('stone'));
  assert.strictEqual(Object.fromEntries(site.themeVariables('black'))['--bg'], '#0a0a0a');
  assert.strictEqual(Object.fromEntries(site.themeVariables('charcoal'))['--bg'], '#1b1916');
});

// --- the home page's plugin cards ---

test('firstSentence cuts at a period and a space, and keeps versions, code spans and a text with no period whole', () => {
  assert.strictEqual(site.firstSentence('Turn a requirement into work. Then more.'), 'Turn a requirement into work.');
  assert.strictEqual(site.firstSentence('Turn a requirement into work.'), 'Turn a requirement into work.');
  assert.strictEqual(site.firstSentence('  No period here  '), 'No period here');
  assert.strictEqual(site.firstSentence('Needs v0.1.0 or later. Next.'), 'Needs v0.1.0 or later.');
  assert.strictEqual(site.firstSentence('Run `a.b.c` first. Next.'), 'Run `a.b.c` first.');
  assert.strictEqual(site.firstSentence(''), '');
  assert.strictEqual(site.firstSentence(undefined), '');
  assert.strictEqual(site.firstSentence(null), '');
});

test('firstSentence gives a short, whole first sentence for every plugin in catalog.json', () => {
  const real = catalogs.validateCatalog(JSON.parse(fs.readFileSync(path.join(__dirname, '..', '..', 'catalog.json'), 'utf8'))).catalog;
  assert.ok(real.plugins.length > 0);
  for (const p of real.plugins) {
    const first = site.firstSentence(p.description);
    assert.ok(first.length > 0 && p.description.startsWith(first), p.name);
    assert.ok(!/\s$/.test(first), p.name);
    assert.ok(first.endsWith('.') || first === p.description.trim(), p.name);
    assert.ok(first.indexOf('. ') < 0, p.name);
  }
});

test('hostInstall gives the two commands for one host, and null for an unknown host or an unsafe name', () => {
  const claude = site.hostInstall(catalog, 'claude', 'planning');
  assert.strictEqual(claude.label, 'Claude Code');
  assert.strictEqual(claude.install, 'claude plugin install planning@eurus-labs');
  const steps = site.installSteps(catalog, { name: 'planning' }).find((h) => h.id === 'copilot');
  const copilot = site.hostInstall(catalog, 'copilot', 'planning');
  assert.strictEqual(copilot.label, steps.label);
  assert.strictEqual(copilot.add, steps.commands[0].text);
  assert.strictEqual(copilot.install, steps.commands[1].text);
  for (const bad of ['a;rm -rf', '<img src=x>', '', 'Planning', undefined, null, 42, { name: 'planning' }]) assert.strictEqual(site.hostInstall(catalog, 'claude', bad), null, JSON.stringify(bad));
  assert.strictEqual(site.hostInstall(catalog, 'nope', 'planning'), null);
  assert.strictEqual(site.hostInstall(catalog, undefined, 'planning'), null);
});

test('pluginCards lists every plugin in order with its skills, summary, link and install command', () => {
  const cards = site.pluginCards(catalog, 'claude');
  assert.deepStrictEqual(cards.map((c) => c.name), catalog.plugins.map((p) => p.name));
  assert.deepStrictEqual(cards[0], {
    name: 'planning', hash: '#/plugin/planning', skillCount: 2, summary: 'Turn a requirement into work.',
    skills: [{ name: 'analyze-requirements', description: 'Analyze.' }, { name: 'group-epics', description: 'Group.' }],
    install: 'claude plugin install planning@eurus-labs'
  });
  assert.strictEqual(cards[2].skillCount, 0);
  assert.deepStrictEqual(cards[2].skills, []);
  assert.notStrictEqual(site.pluginCards(catalog, 'copilot')[0].install, cards[0].install);
});

test('pluginCards gives install null for a host with no command and for an unsafe plugin name', () => {
  assert.ok(site.pluginCards(catalog, 'nope').every((c) => c.install === null));
  const odd = JSON.parse(JSON.stringify(catalog));
  odd.plugins[1].name = 'a;rm -rf';
  const cards = site.pluginCards(odd, 'claude');
  assert.strictEqual(cards[1].install, null);
  assert.strictEqual(cards[1].hash, '#/');
  assert.strictEqual(cards[0].install, 'claude plugin install planning@eurus-labs');
});
