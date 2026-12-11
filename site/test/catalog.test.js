'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const cat = require('../src/catalog');
const { sample } = require('./fixture');

// The text of a catalog file as validateCatalog sees it: the page's decodeCatalog (site/model.js) adds the size
// limit and the JSON error on top.
function parse(text) {
  let raw;
  try {
    raw = JSON.parse(text);
  } catch (error) {
    return { ok: false, error: 'not valid JSON' };
  }
  return cat.validateCatalog(raw);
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
  const result = parse(text);
  assert.strictEqual(result.ok, true, result.error);
  const onDisk = countsOnDisk();
  assert.strictEqual(result.catalog.plugins.length, onDisk.plugins);
  assert.strictEqual(result.catalog.plugins.reduce((n, p) => n + p.skills.length, 0), onDisk.skills);
});

test('another schemaVersion is rejected', () => {
  for (const version of [2, 0, '1', undefined]) {
    const result = parse(JSON.stringify(Object.assign(sample(), { schemaVersion: version })));
    assert.strictEqual(result.ok, false, String(version));
    assert.match(result.error, /schemaVersion/);
  }
});

test('a plugin named a;rm -rf or ../x is rejected, with the name in the reason', () => {
  for (const name of ['a;rm -rf', '../x', 'Upper', 'a b', '$(x)', '']) {
    const doc = sample();
    doc.plugins[1].name = name;
    const result = parse(JSON.stringify(doc));
    assert.strictEqual(result.ok, false, name);
    assert.strictEqual(result.error, 'Plugin name `' + name + '` is not allowed');
  }
});

test('a case name or a host id that is not a name is rejected too', () => {
  const badCase = sample();
  badCase.plugins[0].cases[0].name = '../../etc/passwd';
  assert.match(parse(JSON.stringify(badCase)).error, /Case name `\.\.\/\.\.\/etc\/passwd` is not allowed/);
  const badHost = sample();
  badHost.hosts[0].id = 'x;y';
  assert.match(parse(JSON.stringify(badHost)).error, /Host id `x;y` is not allowed/);
});

test('text that is not a catalog is rejected', () => {
  for (const text of ['not json', '[]', 'null', '{}', JSON.stringify(Object.assign(sample(), { plugins: 'x' }))]) {
    assert.strictEqual(parse(text).ok, false, text);
  }
});

test('validation keeps only known fields, so nothing else in a file reaches a view', () => {
  const doc = sample();
  doc.extra = '<script>';
  doc.plugins[0].onclick = 'x';
  const result = parse(JSON.stringify(doc).replace('"schemaVersion"', '"__proto__": {"polluted": true}, "schemaVersion"'));
  assert.strictEqual(result.ok, true);
  assert.strictEqual(result.catalog.extra, undefined);
  assert.strictEqual(result.catalog.plugins[0].onclick, undefined);
  assert.strictEqual({}.polluted, undefined);
});

test('a featured plugin with an unsafe name is dropped', () => {
  const doc = sample();
  doc.featured.plugin = 'a;b';
  assert.strictEqual(parse(JSON.stringify(doc)).catalog.featured, null);
});

// --- rows, summaries, search ---

test('a plugin row shows its skill count, version and the mean score of the chosen host', () => {
  const planning = sample().plugins.find((p) => p.name === 'planning');
  const sum = cat.summary(planning, 'claude');
  const row = cat.rowFor(planning, { key: 'ok', action: null }, sum, 'Claude Code');
  assert.strictEqual(row.sub, '2 skills · v0.1.0');
  assert.strictEqual(row.pill, null);
  assert.strictEqual(row.score.text, '82%', 'the mean over 6 cases: (0.98 x 4 + 0.5 x 2) / 6');
  assert.strictEqual(row.score.role, 'warn');
  assert.strictEqual(cat.summary(planning, 'copilot'), null);
  assert.strictEqual(cat.rowFor(planning, { key: 'ok', action: null }, null, 'Copilot CLI').noScore, true);
});

test('search matches plugin names, descriptions and skill names, ignoring case', () => {
  const plugins = sample().plugins;
  const found = (q) => plugins.filter((p) => cat.matches(p, q)).map((p) => p.name);
  assert.deepStrictEqual(found('group-epics'), ['planning']);
  assert.deepStrictEqual(found('REQUIREMENT'), ['planning']);
  assert.deepStrictEqual(found('document-codebase'), ['docs']);
  assert.deepStrictEqual(found('zzz'), []);
  assert.strictEqual(found('').length, plugins.length);
});

test('a case result is the percentage, "partial" or "error" when it is not trusted, or "Not run"', () => {
  const catalog = sample();
  const [fires, quiet, works, none] = catalog.plugins[0].cases;
  assert.deepStrictEqual([cat.caseResult(fires, 'claude').text, cat.caseResult(fires, 'claude').role, cat.caseResult(fires, 'claude').meta], ['100%', 'ok', '3 runs · 26 Nov']);
  assert.strictEqual(cat.caseResult(quiet, 'claude').text, 'partial');
  assert.strictEqual(cat.caseResult(works, 'claude').text, 'error');
  assert.strictEqual(cat.caseResult(none, 'claude').text, 'Not run');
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

test('dates come from a run stamp or an ISO time', () => {
  assert.strictEqual(cat.day('2026-11-26T06-55-42-435Z'), '26 Nov');
  assert.strictEqual(cat.day('2026-01-02T10:00:00.000Z'), '2 Jan');
  assert.strictEqual(cat.day('nonsense'), '');
  assert.strictEqual(cat.day(undefined), '');
});
