'use strict';
// The three extension modules and model.js also load in a browser, where there is no `module` and no `require`.
// Each is run here in a vm context with neither, the way the page loads them as plain scripts, and what it sets
// as a global must be what Node's require gives: the same names, the same functions, the same data.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const REPO = path.join(__dirname, '..', '..');
const SRC = path.join(REPO, 'site', 'src');
const MODULES = [['theme.js', 'SkillsTheme', path.join(SRC, 'theme')], ['commands.js', 'SkillsCommands', path.join(SRC, 'commands')],
  ['catalog.js', 'SkillsCatalog', path.join(SRC, 'catalog')], ['model.js', 'SkillsSite', path.join(REPO, 'site', 'model')]];

function read(file) {
  return fs.readFileSync(file, 'utf8');
}

// A fresh context with no module, no require and no Node globals, and the scripts run in the page's order.
function browser(upTo) {
  const context = vm.createContext({});
  MODULES.slice(0, upTo === undefined ? MODULES.length : upTo).forEach(([file]) => {
    const where = file === 'model.js' ? path.join(REPO, 'site', file) : path.join(SRC, file);
    vm.runInContext(read(where), context, { filename: file });
  });
  return context;
}

test('the context has neither module nor require', () => {
  const context = browser(0);
  assert.strictEqual(vm.runInContext('typeof module + "," + typeof require + "," + typeof Buffer + "," + typeof process', context), 'undefined,undefined,undefined,undefined');
});

for (const [file, name, nodePath] of MODULES) {
  test(file + ' sets ' + name + ', equal to its Node export', () => {
    const context = browser();
    const global = context[name];
    const exported = require(nodePath);
    assert.ok(global && typeof global === 'object', name + ' is set');
    assert.deepStrictEqual(Object.keys(global).sort(), Object.keys(exported).sort(), 'the same names');
    Object.keys(exported).forEach((key) => {
      assert.strictEqual(typeof global[key], typeof exported[key], key);
      if (typeof exported[key] === 'function') assert.strictEqual(String(global[key]), String(exported[key]), key + ' is the same function');
      else assert.strictEqual(JSON.stringify(global[key]), JSON.stringify(exported[key]), key + ' holds the same data');
    });
  });
}

test('the scripts leave nothing else on the page: one global each, and no top-level name that could clash', () => {
  const context = browser();
  const names = Object.keys(context).sort();
  assert.deepStrictEqual(names, ['SkillsCatalog', 'SkillsCommands', 'SkillsSite', 'SkillsTheme']);
  // The same script run twice in one context would throw on a duplicate top-level const if the file were not one function.
  assert.doesNotThrow(() => vm.runInContext(read(path.join(SRC, 'commands.js')), context));
});

test('catalog.js takes theme and commands from the globals, so it needs them first', () => {
  const context = vm.createContext({});
  assert.throws(() => vm.runInContext(read(path.join(SRC, 'catalog.js')), context), /SkillsTheme/);
});

test('the browser build gives the extension\'s answers: install commands, score colors, the catalog check', () => {
  const context = browser();
  const node = { commands: require(path.join(SRC, 'commands')), theme: require(path.join(SRC, 'theme')), catalog: require(path.join(SRC, 'catalog')) };
  for (const host of ['copilot', 'claude']) {
    for (const action of ['install', 'update', 'uninstall']) {
      const expected = node.commands.display(node.commands.build(host, action, { plugin: 'planning' }));
      const got = vm.runInContext('SkillsCommands.display(SkillsCommands.build(' + JSON.stringify(host) + ',' + JSON.stringify(action) + ',{plugin:"planning"}))', context);
      assert.strictEqual(got, expected);
    }
  }
  assert.strictEqual(vm.runInContext('SkillsTheme.mark("skill-authoring") + SkillsTheme.mark("planning") + SkillsTheme.scoreRole(0.9) + SkillsTheme.scoreRole(0.6) + SkillsTheme.scoreRole(0.59)', context),
    node.theme.mark('skill-authoring') + node.theme.mark('planning') + 'ok' + 'warn' + 'bad');
  context.catalogText = read(path.join(REPO, 'catalog.json'));
  const inBrowser = vm.runInContext('JSON.stringify(SkillsCatalog.validateCatalog(JSON.parse(catalogText)))', context);
  assert.strictEqual(inBrowser, JSON.stringify(node.catalog.validateCatalog(JSON.parse(context.catalogText))));
  const hostile = vm.runInContext('JSON.stringify(SkillsCatalog.validateCatalog({schemaVersion: 1, hosts: [{id: "claude"}], plugins: [{name: "a;rm -rf"}]}))', context);
  assert.match(hostile, /Plugin name `a;rm -rf` is not allowed/);
});
