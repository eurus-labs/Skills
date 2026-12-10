'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const { EventEmitter } = require('events');

const cat = require('../src/catalog');
const { sample, installed } = require('./fixture');

const entry = (plugins) => ({ state: 'ready', marketplace: 'eurus-labs/Skills', plugins, error: null });
const have = (version, enabled) => ({ version, enabled: enabled !== false });

function state(overrides) {
  return Object.assign({
    catalog: sample(), installed: installed(), inRepo: false, source: { kind: 'github', date: '2026-11-26T10:00:00Z' }, problem: null, job: null, engineError: null,
    ui: { host: 'claude', filter: 'all', q: '', selected: 'planning', evalHost: 'claude', section: 'skills', menuOpen: false, help: false, expanded: {} }
  }, overrides);
}

// --- validation ---

// Plugins and skills counted from the manifests, not through the code under test.
function countsOnDisk() {
  const root = path.join(__dirname, '..', '..');
  const read = (file) => JSON.parse(fs.readFileSync(path.join(root, file), 'utf8'));
  const plugins = read('.github/plugin/marketplace.json').plugins;
  const skills = fs.readdirSync(path.join(root, 'plugins')).filter((name) => name !== '_template')
    .reduce((n, name) => n + read('plugins/' + name + '/.github/plugin/plugin.json').skills.length, 0);
  return { plugins: plugins.length, skills };
}

test('the committed catalog.json passes validation and lists every plugin and skill on disk', () => {
  const text = fs.readFileSync(path.join(__dirname, '..', '..', 'catalog.json'), 'utf8');
  const result = cat.parseCatalog(text);
  assert.strictEqual(result.ok, true, result.error);
  const onDisk = countsOnDisk();
  assert.strictEqual(result.catalog.plugins.length, onDisk.plugins);
  assert.strictEqual(result.catalog.plugins.reduce((n, p) => n + p.skills.length, 0), onDisk.skills);
});

test('a catalog over 1 MB is rejected before it is parsed', () => {
  const big = JSON.stringify(Object.assign(sample(), { padding: 'x'.repeat(cat.MAX_BYTES) }));
  const result = cat.parseCatalog(big);
  assert.strictEqual(result.ok, false);
  assert.match(result.error, /over 1 MB/);
});

test('another schemaVersion is rejected', () => {
  for (const version of [2, 0, '1', undefined]) {
    const result = cat.parseCatalog(JSON.stringify(Object.assign(sample(), { schemaVersion: version })));
    assert.strictEqual(result.ok, false, String(version));
    assert.match(result.error, /schemaVersion/);
  }
});

test('a plugin named a;rm -rf or ../x is rejected, with the name in the reason', () => {
  for (const name of ['a;rm -rf', '../x', 'Upper', 'a b', '$(x)', '']) {
    const doc = sample();
    doc.plugins[1].name = name;
    const result = cat.parseCatalog(JSON.stringify(doc));
    assert.strictEqual(result.ok, false, name);
    assert.strictEqual(result.error, 'Plugin name `' + name + '` is not allowed');
  }
});

test('a case name or a host id that is not a name is rejected too', () => {
  const badCase = sample();
  badCase.plugins[0].cases[0].name = '../../etc/passwd';
  assert.match(cat.parseCatalog(JSON.stringify(badCase)).error, /Case name `\.\.\/\.\.\/etc\/passwd` is not allowed/);
  const badHost = sample();
  badHost.hosts[0].id = 'x;y';
  assert.match(cat.parseCatalog(JSON.stringify(badHost)).error, /Host id `x;y` is not allowed/);
});

test('text that is not a catalog is rejected', () => {
  for (const text of ['not json', '[]', 'null', '{}', JSON.stringify(Object.assign(sample(), { plugins: 'x' }))]) {
    assert.strictEqual(cat.parseCatalog(text).ok, false, text);
  }
});

test('validation keeps only known fields, so nothing else in a file reaches a view', () => {
  const doc = sample();
  doc.extra = '<script>';
  doc.plugins[0].onclick = 'x';
  const result = cat.parseCatalog(JSON.stringify(doc).replace('"schemaVersion"', '"__proto__": {"polluted": true}, "schemaVersion"'));
  assert.strictEqual(result.ok, true);
  assert.strictEqual(result.catalog.extra, undefined);
  assert.strictEqual(result.catalog.plugins[0].onclick, undefined);
  assert.strictEqual({}.polluted, undefined);
});

test('a featured plugin with an unsafe name is dropped', () => {
  const doc = sample();
  doc.featured.plugin = 'a;b';
  assert.strictEqual(cat.parseCatalog(JSON.stringify(doc)).catalog.featured, null);
});

// --- fetching ---

function fakeGet(status, chunks, error) {
  return (url, options, callback) => {
    const req = new EventEmitter();
    req.setTimeout = () => {};
    req.destroy = () => {};
    process.nextTick(() => {
      if (error) { req.emit('error', new Error(error)); return; }
      const res = new EventEmitter();
      res.statusCode = status;
      res.resume = () => {};
      res.destroy = () => {};
      callback(res);
      chunks.forEach((c) => res.emit('data', Buffer.from(c)));
      res.emit('end');
    });
    return req;
  };
}

test('only an https:// URL is fetched', async () => {
  for (const url of ['http://example.com/catalog.json', 'file:///etc/passwd', 'ftp://x', '', undefined]) {
    await assert.rejects(cat.fetchCatalogText(url, fakeGet(200, ['{}'])), (e) => e.kind === 'rejected' && /https/.test(e.message), String(url));
  }
});

test('a 200 answer gives the text; an error status or a network error is offline', async () => {
  assert.strictEqual(await cat.fetchCatalogText('https://x.test/c.json', fakeGet(200, ['{"a":', '1}'])), '{"a":1}');
  await assert.rejects(cat.fetchCatalogText('https://x.test/c.json', fakeGet(404, [])), (e) => e.kind === 'offline');
  await assert.rejects(cat.fetchCatalogText('https://x.test/c.json', fakeGet(0, [], 'getaddrinfo ENOTFOUND')), (e) => e.kind === 'offline' && /ENOTFOUND/.test(e.message));
});

test('a body past 1 MB is cut off and rejected', async () => {
  await assert.rejects(cat.fetchCatalogText('https://x.test/c.json', fakeGet(200, ['x'.repeat(cat.MAX_BYTES), 'y'])), (e) => e.kind === 'rejected' && /1 MB/.test(e.message));
});

// --- the catalog source: a URL, a file, and what is shown when it fails ---

const DEFAULT_URL = 'https://raw.githubusercontent.com/eurus-labs/Skills/main/catalog.json';

test('an https:// URL, an absolute path and a file:// URI are sources; an empty value is the default', () => {
  assert.deepStrictEqual(cat.parseSource('https://example.test/c.json', DEFAULT_URL), { kind: 'url', url: 'https://example.test/c.json' });
  assert.deepStrictEqual(cat.parseSource('', DEFAULT_URL), { kind: 'url', url: DEFAULT_URL });
  assert.deepStrictEqual(cat.parseSource('   ', DEFAULT_URL), { kind: 'url', url: DEFAULT_URL });
  assert.deepStrictEqual(cat.parseSource(undefined, DEFAULT_URL), { kind: 'url', url: DEFAULT_URL });
  if (process.platform !== 'win32') {
    assert.deepStrictEqual(cat.parseSource('/home/me/catalog.json', DEFAULT_URL), { kind: 'file', path: '/home/me/catalog.json' });
    assert.deepStrictEqual(cat.parseSource('file:///home/me/my%20catalog.json', DEFAULT_URL), { kind: 'file', path: '/home/me/my catalog.json' });
  }
});

test('a relative path, a ~ path, http:// and any other scheme are rejected with a message that names the setting', () => {
  for (const value of ['catalog.json', './catalog.json', '../catalog.json', '~/catalog.json', '~', 'http://example.test/c.json', 'ftp://example.test/c.json',
    'javascript:alert(1)', 'data:application/json,{}', 'file://remote-host/share/c.json', 'file:relative.json']) {
    const source = cat.parseSource(value, DEFAULT_URL);
    assert.strictEqual(source.kind, 'rejected', value);
    assert.match(source.message, /^eurusSkills\.catalogUrl /, value);
    assert.ok(!/\.$/.test(source.message), 'the notice adds the period: ' + value);
  }
  assert.match(cat.parseSource('http://example.test/c.json', DEFAULT_URL).message, /https/);
  assert.match(cat.parseSource('~/c.json', DEFAULT_URL).message, /~/);
  assert.match(cat.parseSource('c.json', DEFAULT_URL).message, /relative/);
});

function fakeFs(options) {
  const calls = { open: 0, read: [], close: 0 };
  const content = options.content || Buffer.alloc(0);
  return {
    calls,
    statSync: () => {
      if (options.error) throw Object.assign(new Error(options.error), { code: 'ENOENT' });
      return { isFile: () => options.isFile !== false, size: options.size === undefined ? content.length : options.size };
    },
    openSync: () => { calls.open += 1; return 7; },
    readSync: (fd, buffer, offset, length, position) => {
      calls.read.push(length);
      return content.copy(buffer, offset, position, position + length);
    },
    closeSync: () => { calls.close += 1; }
  };
}

test('a local catalog under 1 MB is read as text', () => {
  const body = JSON.stringify(sample());
  const fsApi = fakeFs({ content: Buffer.from(body) });
  assert.strictEqual(cat.readCatalogFile('/x/c.json', fsApi), body);
  assert.strictEqual(fsApi.calls.close, 1, 'the file is closed');
});

test('a missing or unreadable local catalog is offline', () => {
  assert.throws(() => cat.readCatalogFile('/x/c.json', fakeFs({ error: 'ENOENT: no such file' })), (e) => e.kind === 'offline' && /ENOENT/.test(e.message));
});

test('a local catalog over 1 MB is rejected by its size, and nothing is read', () => {
  const fsApi = fakeFs({ size: cat.MAX_BYTES + 1, content: Buffer.alloc(10) });
  assert.throws(() => cat.readCatalogFile('/x/c.json', fsApi), (e) => e.kind === 'rejected' && /1 MB/.test(e.message));
  assert.strictEqual(fsApi.calls.open, 0);
  assert.deepStrictEqual(fsApi.calls.read, []);
});

test('a file that grows past 1 MB after the size check is cut off one byte past the limit', () => {
  const fsApi = fakeFs({ size: 10, content: Buffer.alloc(cat.MAX_BYTES * 3, 0x20) });
  assert.throws(() => cat.readCatalogFile('/x/c.json', fsApi), (e) => e.kind === 'rejected' && /1 MB/.test(e.message));
  assert.deepStrictEqual(fsApi.calls.read, [cat.MAX_BYTES + 1], 'the read never asks for more than the limit plus one byte');
  assert.strictEqual(fsApi.calls.close, 1);
});

test('a path that is not a regular file is rejected', () => {
  assert.throws(() => cat.readCatalogFile('/x', fakeFs({ isFile: false })), (e) => e.kind === 'rejected');
});

test('a real file is read through the real fs, and invalid content is rejected by the same validation as a download', () => {
  const dir = fs.mkdtempSync(path.join(require('os').tmpdir(), 'eurus-source-'));
  try {
    const good = path.join(dir, 'good.json');
    fs.writeFileSync(good, JSON.stringify(sample()));
    assert.strictEqual(cat.parseCatalog(cat.readCatalogFile(good, fs)).ok, true);
    const bad = path.join(dir, 'bad.json');
    fs.writeFileSync(bad, '{"schemaVersion": 2}');
    assert.strictEqual(cat.parseCatalog(cat.readCatalogFile(bad, fs)).ok, false);
    assert.throws(() => cat.readCatalogFile(path.join(dir, 'missing.json'), fs), (e) => e.kind === 'offline');
    assert.throws(() => cat.readCatalogFile(dir, fs), (e) => e.kind === 'rejected');
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

function stored(version) {
  const catalog = sample();
  catalog.marketplace.version = version;
  return { catalog, fetchedAt: '2026-11-26T10:00:00Z' };
}

test('with no cache and a failed fetch the bundled catalog is shown', () => {
  assert.strictEqual(cat.pickFallback(null, stored('0.7.0')).from, 'bundled');
  assert.strictEqual(cat.pickFallback(null, null), null);
});

test('a cache older than the bundled catalog loses to it; an equal or newer cache wins', () => {
  assert.strictEqual(cat.pickFallback(stored('0.6.0'), stored('0.7.0')).from, 'bundled');
  assert.strictEqual(cat.pickFallback(stored('0.7.0'), stored('0.7.0')).from, 'cache', 'a tie goes to the cache, because it was fetched');
  assert.strictEqual(cat.pickFallback(stored('0.8.0'), stored('0.7.0')).from, 'cache');
  assert.strictEqual(cat.pickFallback(stored('0.9.0'), stored('0.10.0')).from, 'bundled', 'versions compare as numbers');
  assert.strictEqual(cat.pickFallback(stored('later'), stored('0.7.0')).from, 'cache', 'a version that cannot be compared keeps the cache');
  assert.strictEqual(cat.pickFallback(stored('0.1.0'), null).from, 'cache');
});

test('the offline notice names the catalog it shows and says installing still needs GitHub', () => {
  const bundled = cat.sidebarModel(state({ source: { kind: 'bundled', date: null }, problem: { kind: 'offline', message: 'x', from: 'bundled', date: null } })).notices[0];
  assert.strictEqual(bundled.title, 'Showing the catalog built into this extension');
  assert.match(bundled.body, /GitHub could not be reached\./);
  assert.match(bundled.body, /Installing still needs access to GitHub\./);
  assert.ok(!/Saved/.test(bundled.body));
  assert.deepStrictEqual(bundled.buttons.map((b) => b.label), ['Try again']);
  const earlier = cat.sidebarModel(state({ problem: { kind: 'offline', message: 'x', from: 'cache', date: '2026-11-26T00:00:00Z' } })).notices[0];
  assert.strictEqual(earlier.title, 'Showing the catalog from an earlier visit');
  assert.match(earlier.body, /Installing still needs access to GitHub\./);
  const file = cat.sidebarModel(state({ problem: { kind: 'offline', message: 'x', from: 'bundled', source: 'file', date: null } })).notices[0];
  assert.match(file.body, /The catalog file could not be read\./);
  assert.deepStrictEqual(file.buttons.map((b) => b.label), ['Try again', 'Settings']);
});

test('a rejected source says which, and which catalog is still shown', () => {
  const setting = cat.sidebarModel(state({ source: { kind: 'bundled', date: null },
    problem: { kind: 'rejected', message: 'eurusSkills.catalogUrl must use https://, not http://', source: 'setting', from: 'bundled', date: null } })).notices[0];
  assert.strictEqual(setting.title, 'The catalog setting was rejected');
  assert.match(setting.body, /eurusSkills\.catalogUrl must use https:\/\/, not http:\/\/\. Still showing the catalog built into this extension\./);
  const file = cat.sidebarModel(state({ problem: { kind: 'rejected', message: 'The catalog is over 1 MB', source: 'file', from: 'cache', date: '2026-11-26T00:00:00Z' } })).notices[0];
  assert.strictEqual(file.title, 'The catalog file was rejected');
  assert.match(file.body, /Still showing the catalog from 26 Nov\./);
});

test('the footer names the bundled and the local-file source', () => {
  assert.strictEqual(cat.sidebarModel(state({ source: { kind: 'bundled', date: null } })).footer.source, 'Catalog built into this extension');
  assert.strictEqual(cat.sidebarModel(state({ source: { kind: 'file', date: null } })).footer.source, 'Catalog from a local file');
});

// --- statuses, rows, order ---

test('a row shows Get, Update, Enable or the score for not installed, older, disabled and up to date', () => {
  const s = state({ installed: installed(entry({ planning: have('0.1.0'), docs: have('1.8.0'), review: have('0.3.0', false) })) });
  const { rows } = cat.listRows(s.catalog, s.installed, 'claude', 'all', '');
  const by = Object.fromEntries(rows.map((r) => [r.name, r]));
  assert.strictEqual(by.testing.pill.label, 'Get');
  assert.strictEqual(by.testing.pill.action, 'install');
  assert.strictEqual(by.docs.pill.label, 'Update');
  assert.strictEqual(by.docs.pill.primary, true);
  assert.strictEqual(by.docs.sub, 'v1.8.0 → v1.9.0');
  assert.strictEqual(by.review.pill.label, 'Enable');
  assert.strictEqual(by.review.sub, 'Disabled');
  assert.strictEqual(by.planning.pill, null);
  assert.strictEqual(by.planning.score.text, '82%', 'the mean over 6 cases: (0.98 x 4 + 0.5 x 2) / 6');
  assert.strictEqual(by.planning.score.role, 'warn');
  assert.strictEqual(by.planning.sub, '2 skills · v0.1.0');
});

test('rows are ordered updates, then disabled, then installed, then not installed', () => {
  const s = state({ installed: installed(entry({ planning: have('0.1.0'), docs: have('1.8.0'), review: have('0.3.0', false), 'skill-authoring': have('0.1.2') })) });
  const { rows } = cat.listRows(s.catalog, s.installed, 'claude', 'all', '');
  assert.deepStrictEqual(rows.map((r) => r.name), ['docs', 'review', 'planning', 'skill-authoring', 'testing']);
});

test('a newer installed version is not an update, and an unreadable one is not either', () => {
  assert.strictEqual(cat.compareVersions('0.1.0', '0.2.0'), -1);
  assert.strictEqual(cat.compareVersions('1.10.0', '1.9.0'), 1);
  assert.strictEqual(cat.compareVersions('1.9.0', '1.9.0'), 0);
  assert.ok(Number.isNaN(cat.compareVersions('weird', '1.0.0')));
  const s = state({ installed: installed(entry({ docs: have('2.0.0'), testing: have(null) })) });
  const keys = Object.fromEntries(cat.listRows(s.catalog, s.installed, 'claude', 'all', '').rows.map((r) => [r.name, r.status]));
  assert.strictEqual(keys.docs, 'ok');
  assert.strictEqual(keys.testing, 'ok');
});

test('the host switch decides the install state shown', () => {
  const s = state({ installed: installed(entry({}), entry({ docs: have('1.9.0') })) });
  const claude = cat.listRows(s.catalog, s.installed, 'claude', 'installed', '');
  const copilot = cat.listRows(s.catalog, s.installed, 'copilot', 'installed', '');
  assert.strictEqual(claude.rows.length, 0);
  assert.deepStrictEqual(copilot.rows.map((r) => r.name), ['docs']);
  assert.deepStrictEqual(copilot.counts, { all: 5, installed: 1, updates: 0 });
});

test('filters and counts: Installed and Updates, with search over names, descriptions and skill names', () => {
  const s = state({ installed: installed(entry({ planning: have('0.1.0'), docs: have('1.8.0') })) });
  assert.deepStrictEqual(cat.listRows(s.catalog, s.installed, 'claude', 'all', '').counts, { all: 5, installed: 2, updates: 1 });
  assert.deepStrictEqual(cat.listRows(s.catalog, s.installed, 'claude', 'updates', '').rows.map((r) => r.name), ['docs']);
  assert.deepStrictEqual(cat.listRows(s.catalog, s.installed, 'claude', 'all', 'group-epics').rows.map((r) => r.name), ['planning']);
  assert.deepStrictEqual(cat.listRows(s.catalog, s.installed, 'claude', 'all', 'REQUIREMENT').rows.map((r) => r.name), ['planning']);
  assert.deepStrictEqual(cat.listRows(s.catalog, s.installed, 'claude', 'all', 'zzz').rows, []);
  assert.deepStrictEqual(cat.listRows(s.catalog, s.installed, 'claude', 'all', 'document-codebase').rows.map((r) => r.name), ['docs']);
});

test('a host that is not on PATH reads "Install state unknown" and offers no install', () => {
  const s = state({ installed: installed({ state: 'missing-exe', plugins: {} }) });
  const { rows } = cat.listRows(s.catalog, s.installed, 'claude', 'all', '');
  assert.ok(rows.every((r) => r.pill === null));
  assert.strictEqual(rows.find((r) => r.name === 'testing').sub, 'Install state unknown');
  assert.strictEqual(rows.find((r) => r.name === 'planning').score.text, '82%');
});

test('with the marketplace not registered, Get is disabled and says to register first', () => {
  const s = state({ installed: installed({ state: 'no-marketplace', plugins: {} }) });
  const row = cat.listRows(s.catalog, s.installed, 'claude', 'all', '').rows.find((r) => r.name === 'docs');
  assert.strictEqual(row.pill.label, 'Get');
  assert.strictEqual(row.pill.disabled, true);
  assert.strictEqual(row.sub, 'Register first to install');
});

// --- the split button ---

function split(claude, copilot, chosen, plugin) {
  const catalog = sample();
  const p = catalog.plugins.find((x) => x.name === (plugin || 'planning'));
  const statuses = {
    claude: cat.pluginStatus(p, cat.hostInfo({ claude: entry(claude), copilot: entry(copilot) }, 'claude')),
    copilot: cat.pluginStatus(p, cat.hostInfo({ claude: entry(claude), copilot: entry(copilot) }, 'copilot'))
  };
  return cat.splitAction(catalog, statuses, chosen);
}

test('the split button runs the pending action for the chosen host, else for the other one', () => {
  const cases = [
    // [claude has, copilot has, chosen, expected host, expected label]
    [{}, {}, 'claude', 'claude', 'Install in Claude Code'],
    [{}, {}, 'copilot', 'copilot', 'Install in Copilot CLI'],
    [{ planning: have('0.1.0') }, {}, 'claude', 'copilot', 'Install in Copilot CLI'],
    [{ planning: have('0.1.0') }, {}, 'copilot', 'copilot', 'Install in Copilot CLI'],
    [{}, { planning: have('0.1.0') }, 'copilot', 'claude', 'Install in Claude Code'],
    [{ planning: have('0.0.9') }, { planning: have('0.0.9') }, 'copilot', 'copilot', 'Update in Copilot CLI'],
    [{ planning: have('0.0.9') }, { planning: have('0.1.0') }, 'copilot', 'claude', 'Update in Claude Code'],
    [{ planning: have('0.1.0', false) }, { planning: have('0.1.0') }, 'claude', 'claude', 'Enable in Claude Code'],
    [{ planning: have('0.1.0', false) }, { planning: have('0.0.1') }, 'claude', 'claude', 'Enable in Claude Code'],
    [{ planning: have('0.1.0') }, { planning: have('0.1.0') }, 'claude', null, 'Up to date everywhere']
  ];
  for (const [claude, copilot, chosen, host, label] of cases) {
    const result = split(claude, copilot, chosen);
    assert.strictEqual(result.host, host, label + ' / ' + chosen);
    assert.strictEqual(result.label, label, label + ' / ' + chosen);
    assert.strictEqual(result.action === null, host === null);
  }
});

test('the split menu lists every action for both hosts, Uninstall included', () => {
  const result = split({ planning: have('0.0.9') }, {});
  assert.deepStrictEqual(result.menu.map((m) => m.label + '|' + m.host), ['Install|copilot', 'Update|claude', 'Uninstall|claude']);
  assert.strictEqual(split({ planning: have('0.1.0') }, { planning: have('0.1.0') }).menu.length, 2);
  assert.strictEqual(split({ planning: have('0.1.0') }, { planning: have('0.1.0') }).note, 'Nothing is pending');
  assert.strictEqual(split({}, {}).note, 'Runs in a terminal · you confirm first');
});

// --- the sidebar ---

test('the featured card is hidden while searching or filtering, and the Update all strip counts updates', () => {
  const base = state({ installed: installed(entry({ docs: have('1.8.0'), testing: have('0.3.0') })) });
  const plain = cat.sidebarModel(base);
  assert.strictEqual(plain.featured.plugin, 'planning');
  assert.strictEqual(plain.featured.note, 'New in 0.6.0');
  assert.strictEqual(plain.updateAll.count, 2);
  assert.strictEqual(plain.filters.find((f) => f.id === 'updates').hot, true);
  assert.strictEqual(cat.sidebarModel(Object.assign({}, base, { ui: Object.assign({}, base.ui, { q: 'plan' }) })).featured, null);
  assert.strictEqual(cat.sidebarModel(Object.assign({}, base, { ui: Object.assign({}, base.ui, { filter: 'installed' }) })).featured, null);
  const none = cat.sidebarModel(Object.assign({}, base, { installed: installed() }));
  assert.strictEqual(none.updateAll, null);
  assert.strictEqual(none.filters.find((f) => f.id === 'updates').hot, false);
});

test('the bulk row counts the plugins that are missing or disabled, and exists only for a registered marketplace', () => {
  const all = cat.sidebarModel(state({ installed: installed(entry({ docs: have('1.9.0') })) }));
  assert.strictEqual(all.bulk.installAll.count, 4);
  assert.strictEqual(all.bulk.installAll.text, '4 plugins to install');
  const off = cat.sidebarModel(state({ installed: installed(entry({ planning: have('0.1.0'), docs: have('1.9.0'), testing: have('0.3.6'), review: have('0.3.0'),
    'skill-authoring': { version: '0.1.2', enabled: false } })) }));
  assert.strictEqual(off.bulk.installAll.count, 1, 'a disabled plugin counts, an old version does not');
  assert.strictEqual(off.bulk.installAll.text, '1 plugin to install');
  const done = cat.sidebarModel(state({ installed: installed(entry({ planning: have('0.0.1'), docs: have('1.9.0'), testing: have('0.3.6'), review: have('0.3.0'), 'skill-authoring': have('0.1.2') })) }));
  assert.strictEqual(done.bulk.installAll, null);
  assert.notStrictEqual(done.bulk, null, 'Remove marketplace stays');
  for (const kind of ['no-marketplace', 'missing-exe', 'error']) {
    assert.strictEqual(cat.sidebarModel(state({ installed: installed({ state: kind, marketplace: null, plugins: {}, error: null }) })).bulk, null, kind);
  }
});

test('the footer names the source and the marketplace version', () => {
  assert.strictEqual(cat.sidebarModel(state()).footer.source, 'Catalog from GitHub · 26 Nov');
  assert.strictEqual(cat.sidebarModel(state({ source: { kind: 'checkout', date: null } })).footer.source, 'Catalog from this checkout');
  assert.strictEqual(cat.sidebarModel(state()).footer.version, '0.7.0');
});

test('the setup and failure notices say what happened and give one next step', () => {
  const none = cat.sidebarModel(state({ installed: installed({ state: 'no-marketplace', plugins: {} }) }));
  const register = none.notices.find((n) => n.kind === 'register');
  assert.strictEqual(register.title, 'Connect Claude Code to eurus-labs');
  assert.strictEqual(register.command, 'claude plugin marketplace add eurus-labs/Skills');
  assert.deepStrictEqual(register.buttons.map((b) => b.label), ['Register from GitHub']);
  const inRepo = cat.sidebarModel(state({ inRepo: true, installed: installed({ state: 'no-marketplace', plugins: {} }) }));
  assert.deepStrictEqual(inRepo.notices[0].buttons.map((b) => b.label), ['Register from GitHub', 'Use this checkout']);

  const missing = cat.sidebarModel(state({ installed: installed({ state: 'missing-exe', plugins: {} }) })).notices[0];
  assert.strictEqual(missing.code, 'claude');
  assert.match(missing.body, /Install Claude Code, then refresh\. The catalog and Copilot CLI keep working\./);

  const offline = cat.sidebarModel(state({ problem: { kind: 'offline', message: 'x', date: '2026-11-26T00:00:00Z' } })).notices[0];
  assert.strictEqual(offline.title, 'Showing the catalog from an earlier visit');
  assert.match(offline.body, /Saved 26 Nov\./);
  assert.match(offline.body, /GitHub could not be reached\. Install state is live; versions may be behind\./);
  assert.strictEqual(offline.buttons[0].label, 'Try again');

  const rejected = cat.sidebarModel(state({ problem: { kind: 'rejected', message: 'Plugin name `a;rm -rf` is not allowed', date: '2026-11-26T00:00:00Z' } })).notices[0];
  assert.match(rejected.body, /Plugin name `a;rm -rf` is not allowed\. Still showing the catalog from 26 Nov\./);
  assert.deepStrictEqual(rejected.buttons.map((b) => b.label), ['Try again', 'Settings']);
});

test('with no catalog the sidebar is an empty model that carries the problem', () => {
  const model = cat.sidebarModel(state({ catalog: null, source: null, problem: { kind: 'offline', message: 'offline' } }));
  assert.strictEqual(model.empty, true);
  assert.strictEqual(model.problem.message, 'offline');
});

// --- the plugin page ---

test('the page shows the status pills and the eval stats of the chosen host', () => {
  const s = state({ installed: installed(entry({ planning: have('0.1.0') }), entry({ planning: have('0.0.1') })) });
  const m = cat.pluginModel(s);
  assert.deepStrictEqual(m.pills.map((p) => p.text), ['Update available in Copilot CLI', 'Installed in Claude Code']);
  assert.strictEqual(m.eval.has, true);
  assert.strictEqual(m.eval.kpis[0].value, '1');
  assert.strictEqual(m.eval.kpis[0].unit, ' / 4');
  assert.strictEqual(m.eval.low, true, 'one trusted case is low confidence');
  assert.strictEqual(m.eval.kpis[1].value, '26');
  assert.strictEqual(m.eval.kpis[1].unit, ' Nov');
  assert.strictEqual(m.skills[0].low, false);
  assert.strictEqual(m.skills[0].meta, '4/4 · 26 Nov');
});

test('a skill with fewer than 3 cases on the host is marked low confidence', () => {
  const m = cat.pluginModel(state());
  const group = m.skills.find((x) => x.name === 'group-epics');
  assert.strictEqual(group.low, true);
  assert.match(group.meta, /low confidence/);
  assert.strictEqual(group.role, 'bad');
});

test('with no run on the host one panel replaces the four cards and says so', () => {
  const s = state();
  s.ui = Object.assign({}, s.ui, { evalHost: 'copilot' });
  const m = cat.pluginModel(s);
  assert.strictEqual(m.eval.has, false);
  assert.strictEqual(m.eval.title, 'No Copilot CLI run in the archive yet');
  assert.strictEqual(m.skills[0].pct, '—');
  assert.strictEqual(m.skills[0].meta, 'Not run on Copilot CLI');
});

test('the contributor surface is absent outside the repository and present inside it', () => {
  const outside = cat.pluginModel(state());
  assert.strictEqual(outside.contributor, null);
  assert.ok(outside.skills.every((x) => !x.canExpand));
  const s = state({ inRepo: true });
  s.ui = Object.assign({}, s.ui, { expanded: { 'analyze-requirements': true } });
  const inside = cat.pluginModel(s);
  assert.strictEqual(inside.contributor.summary, '2 must fire · 1 must stay quiet · 1 behavior');
  assert.strictEqual(inside.contributor.runAllLabel, 'Run all 4 cases');
  const first = inside.skills[0];
  assert.strictEqual(first.open, true);
  assert.strictEqual(first.runLabel, 'Run 3 cases');
  assert.deepStrictEqual(first.cases.map((c) => c.kindLabel), ['Must fire', 'Must stay quiet', 'Behavior']);
  assert.strictEqual(inside.skills[1].open, false);
});

test('a case result is the percentage, "partial" or "error" when it is not trusted, or "Not run"', () => {
  const m = cat.pluginModel(Object.assign(state({ inRepo: true }), {}));
  const catalog = sample();
  const [fires, quiet, works, none] = catalog.plugins[0].cases;
  assert.deepStrictEqual([cat.caseResult(fires, 'claude').text, cat.caseResult(fires, 'claude').role, cat.caseResult(fires, 'claude').meta], ['100%', 'ok', '3 runs · 26 Nov']);
  assert.strictEqual(cat.caseResult(quiet, 'claude').text, 'partial');
  assert.strictEqual(cat.caseResult(works, 'claude').text, 'error');
  assert.strictEqual(cat.caseResult(none, 'claude').text, 'Not run');
  assert.ok(m);
});

test('a running job overlays its cases, and a fresh score replaces the old one', () => {
  const [fires, quiet] = sample().plugins[0].cases;
  assert.strictEqual(cat.caseResult(fires, 'claude', { status: 'running' }).text, 'Running');
  assert.strictEqual(cat.caseResult(fires, 'claude', { status: 'running' }).pulse, true);
  assert.strictEqual(cat.caseResult(fires, 'claude', { status: 'queued' }).text, 'Queued');
  assert.strictEqual(cat.caseResult(fires, 'claude', { status: 'stopped' }).text, 'Stopped');
  assert.deepStrictEqual([cat.caseResult(quiet, 'claude', { status: 'failed', score: 0.4, trusted: true }).text, cat.caseResult(quiet, 'claude', { status: 'failed', score: 0.4, trusted: true }).meta], ['40%', 'just now']);
});

test('a fresh result that is not trusted shows partial or error, never a percentage', () => {
  const [fires] = sample().plugins[0].cases;
  const partial = cat.caseResult(fires, 'claude', { status: 'failed', score: 0.9, trusted: false, state: 'partial' });
  assert.deepStrictEqual([partial.text, partial.role], ['partial', 'dim']);
  assert.strictEqual(cat.caseResult(fires, 'claude', { status: 'failed', score: null, trusted: false, state: 'error' }).text, 'error');
  assert.strictEqual(cat.caseResult(fires, 'claude', { status: 'passed', score: 0.9 }).text, '100%', 'with no trusted item it falls back to the catalog row');
});

test('Run buttons are disabled while a run is in progress', () => {
  const s = state({ inRepo: true, job: { plan: { plugin: 'planning', host: 'claude', cases: [] }, view: { running: true, items: [] } } });
  assert.strictEqual(cat.pluginModel(s).contributor.disabled, true);
  assert.strictEqual(cat.pluginModel(s).jobRunning, true);
  assert.strictEqual(cat.pluginModel(state({ inRepo: true })).contributor.disabled, false);
});

test('runs are listed oldest first with the date, its number and the case count', () => {
  const m = cat.pluginModel(state());
  assert.deepStrictEqual(m.runs.map((r) => [r.pct, r.when, r.cases]), [['100%', '26 Nov #1', '9 cases'], ['69%', '26 Nov #2', '4 cases']]);
  assert.strictEqual(m.runs[1].role, 'warn');
});

test('the Install tab has one row per host with its status, the command, and two fixed slots', () => {
  const s = state({ installed: installed(entry({ planning: have('0.0.9') }), entry({ planning: have('0.1.0') })) });
  const m = cat.pluginModel(s);
  const [copilot, claude] = m.install;
  assert.strictEqual(copilot.upToDate, true);
  assert.strictEqual(copilot.primary, null);
  assert.strictEqual(copilot.canUninstall, true);
  assert.strictEqual(claude.primary.label, 'Update');
  assert.strictEqual(claude.command, 'claude plugin update planning@eurus-labs');
  assert.strictEqual(claude.status, 'v0.0.9 installed · v0.1.0 available');
  const fresh = cat.pluginModel(state()).install[0];
  assert.strictEqual(fresh.canUninstall, false);
  assert.strictEqual(fresh.primary.label, 'Install');
  const missing = cat.pluginModel(state({ installed: installed({ state: 'missing-exe', plugins: {} }) })).install[1];
  assert.strictEqual(missing.primary.disabled, true);
  assert.strictEqual(missing.status, 'claude is not on PATH');
});

test('dates come from a run stamp or an ISO time', () => {
  assert.strictEqual(cat.day('2026-11-26T06-55-42-435Z'), '26 Nov');
  assert.strictEqual(cat.day('2026-01-02T10:00:00.000Z'), '2 Jan');
  assert.strictEqual(cat.day('nonsense'), '');
  assert.strictEqual(cat.day(undefined), '');
});
