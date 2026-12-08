'use strict';
// Drives src/extension.js against a fake `vscode` module, a fake `claude` and `copilot` on PATH, and the real
// eval engine (tools/skill_manager.py) when Python is installed. It checks the wiring that the pure modules cannot:
// what a webview message does on the extension host, and what reaches a terminal or the engine.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const Module = require('module');
const childProcess = require('child_process');
const { spawnSync } = require('child_process');

const REPO = path.join(__dirname, '..', '..', '..');
const python = spawnSync('python3', ['--version']);

// A run writes its results to plugins/<plugin>/evals/results/ of the checkout the engine runs from, and those folders
// show on the board and in the extension as a developer's latest runs. So the tests never start the engine in the real
// checkout: the workspace is a throwaway one with its own copy of plugins/ and fixtures/ and links to tools/ and
// catalog.json, and the real results folders are listed before and after to prove nothing leaked.
const tempDirs = [];
function makeCheckout() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'eurus-checkout-'));
  tempDirs.push(dir);
  fs.mkdirSync(path.join(dir, '.github', 'plugin'), { recursive: true });
  fs.copyFileSync(path.join(REPO, '.github', 'plugin', 'marketplace.json'), path.join(dir, '.github', 'plugin', 'marketplace.json'));
  fs.cpSync(path.join(REPO, 'plugins'), path.join(dir, 'plugins'), {
    recursive: true,
    filter: (source) => !/[\\/]evals[\\/]results([\\/]|$)/.test(source) && !source.endsWith('__pycache__')
  });
  // fixtures/ is copied, not linked: the runner refuses a situation path that resolves outside the checkout.
  fs.cpSync(path.join(REPO, 'fixtures'), path.join(dir, 'fixtures'), {
    recursive: true, filter: (source) => !source.endsWith('__pycache__') && !source.endsWith('.pytest_cache')
  });
  for (const name of ['tools', 'catalog.json']) fs.symlinkSync(path.join(REPO, name), path.join(dir, name));
  return dir;
}
function realResults() {
  const found = [];
  const plugins = path.join(REPO, 'plugins');
  for (const plugin of fs.readdirSync(plugins)) {
    const results = path.join(plugins, plugin, 'evals', 'results');
    if (fs.existsSync(results)) for (const entry of fs.readdirSync(results)) found.push(plugin + '/' + entry);
  }
  return found.sort();
}
const RESULTS_BEFORE = realResults();
const WORK = makeCheckout();

// Every process the extension starts, so a test can see the engine's cwd and pid.
const spawned = [];
const realSpawn = childProcess.spawn;
childProcess.spawn = function spawnAndRecord(command, args, options) {
  const child = realSpawn.apply(this, arguments);
  spawned.push({ command, args, options, child });
  return child;
};
const skip = process.platform === 'win32' ? 'the fake executables are shell scripts' : false;

const sent = { sidebar: [], page: [] };
const terminals = [];
const warnings = [];
const settings = { theme: 'stone', catalogUrl: 'https://example.invalid/catalog.json', confirmInstalls: true, python: 'python3', evalMaxCostUsd: 2 };
const handlers = { sidebar: null, page: null, close: null, folders: null };
let provider = null;
let panel = null;
let sidebarHtml = '';

function webview(kind) {
  return {
    cspSource: 'vscode-webview://test',
    options: null,
    set html(value) { if (kind === 'sidebar') sidebarHtml = value; else panel.htmlText = value; },
    postMessage(message) { sent[kind].push(message); return Promise.resolve(true); },
    onDidReceiveMessage(fn) { handlers[kind] = fn; return { dispose() {} }; }
  };
}

const fakeVscode = {
  ColorThemeKind: { Light: 1, Dark: 2, HighContrast: 3, HighContrastLight: 4 },
  ConfigurationTarget: { Global: 1 },
  ViewColumn: { Active: -1 },
  Uri: { file: (p) => ({ fsPath: p, scheme: 'file' }), parse: (u) => ({ url: u }) },
  env: { openExternal: async () => true },
  commands: { registerCommand: () => ({ dispose() {} }), executeCommand: async () => undefined },
  window: {
    activeColorTheme: { kind: 2 },
    createOutputChannel: () => ({ appendLine() {}, show() {}, dispose() {} }),
    registerWebviewViewProvider: (id, p) => { provider = p; return { dispose() {} }; },
    createWebviewPanel: (id, title) => {
      panel = { title, visible: true, htmlText: '', webview: webview('page'), reveal() {}, onDidDispose() {}, onDidChangeViewState() {} };
      return panel;
    },
    createTerminal: (options) => { const t = Object.assign({ shown: false, show() { this.shown = true; }, exitStatus: undefined }, { options }); terminals.push(t); return t; },
    onDidCloseTerminal: (fn) => { handlers.close = fn; return { dispose() {} }; },
    onDidChangeActiveColorTheme: () => ({ dispose() {} }),
    showWarningMessage: (message) => { warnings.push(message); return Promise.resolve(undefined); },
    showErrorMessage: (message) => { warnings.push(message); return Promise.resolve(undefined); },
    showInformationMessage: () => Promise.resolve(undefined),
    showTextDocument: async () => undefined
  },
  workspace: {
    isTrusted: true,
    workspaceFolders: [{ uri: { scheme: 'file', fsPath: WORK } }],
    getConfiguration: () => ({ get: (key) => settings[key], update: async (key, value) => { settings[key] = value; } }),
    onDidChangeConfiguration: () => ({ dispose() {} }),
    onDidChangeWorkspaceFolders: (fn) => { handlers.folders = fn; return { dispose() {} }; }
  }
};

const realLoad = Module._load;
Module._load = function load(request, ...rest) {
  return request === 'vscode' ? fakeVscode : realLoad.call(this, request, ...rest);
};

// Fake claude and copilot: list commands answer with JSON. A run starts tools/run_eval.py, which calls `claude -p`;
// the fake refuses that call, so the run ends as an error without a model call.
const bin = fs.mkdtempSync(path.join(os.tmpdir(), 'eurus-bin-'));
for (const exe of ['claude', 'copilot']) {
  fs.writeFileSync(path.join(bin, exe), [
    '#!/bin/sh',
    'case "$1" in -p) echo "unexpected agent call: $2"; exit 1;; esac',
    'case "$2 $3" in',
    '  "list --json") if [ -f "$0.listfail" ]; then echo "plugin list exploded" >&2; exit 1; fi; cat "$(dirname "$0")/$(basename "$0").list.json" 2>/dev/null || echo "[]";;',
    '  "marketplace list") cat "$(dirname "$0")/$(basename "$0").market.json" 2>/dev/null || echo \'[{"name":"eurus-labs","source":"eurus-labs/Skills"}]\';;',
    '  *) echo "unexpected: $*";;',
    'esac',
    'exit 0', ''
  ].join('\n'), { mode: 0o755 });
}
process.env.PATH = bin + path.delimiter + process.env.PATH;

let extension;
const later = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function until(check, what, timeoutMs) {
  const end = Date.now() + (timeoutMs || 15000);
  while (Date.now() < end) {
    if (check()) return;
    await later(50);
  }
  assert.fail('timed out waiting for ' + what);
}

function lastRegions(kind) {
  const renders = sent[kind].filter((m) => m.type === 'render');
  return renders.length ? renders[renders.length - 1].regions : {};
}

test.before(async () => {
  extension = require('../src/extension');
  const subscriptions = [];
  const store = {};
  await extension.activate({ subscriptions, globalState: { get: (k) => store[k], update: async (k, v) => { store[k] = v; } } });
  provider.resolveWebviewView({ webview: webview('sidebar'), onDidDispose() {} });
  await until(() => lastRegions('sidebar').main && lastRegions('sidebar').main.includes('planning'), 'the sidebar to list plugins');
});

test.after(async () => {
  await extension.deactivate();
  fs.rmSync(bin, { recursive: true, force: true });
  for (const dir of tempDirs) fs.rmSync(dir, { recursive: true, force: true });
  const added = realResults().filter((entry) => !RESULTS_BEFORE.includes(entry));
  assert.deepStrictEqual(added, [], 'a test wrote run results into the real checkout: ' + added.join(', '));
});

test('in this repository the sidebar lists the nine plugins from catalog.json and says where it got them', { skip }, () => {
  const main = lastRegions('sidebar').main;
  assert.match(main, /Catalog from this checkout/);
  assert.strictEqual((main.match(/data-act="select"/g) || []).length, 9 + 1, 'nine rows and the featured card');
  assert.ok(sidebarHtml.includes('Content-Security-Policy'));
});

test('a request for an unknown plugin or an unsafe name opens no dialog and runs nothing', { skip }, async () => {
  const before = terminals.length;
  for (const plugin of ['nope', 'a;rm -rf', '../x']) {
    handlers.sidebar({ type: 'ask', action: 'install', plugin });
    await later(20);
  }
  handlers.sidebar({ type: 'ask', action: 'rm', plugin: 'planning' });
  handlers.sidebar({ type: 'confirm', id: 'made-up', dontAsk: false });
  await later(50);
  assert.strictEqual(terminals.length, before);
  assert.ok(warnings.length >= 3, warnings.join(' | '));
  assert.ok(!lastRegions('sidebar').dialog);
});

test('Get asks first with the exact command, and confirming runs it in a terminal with no shell', { skip }, async () => {
  await until(() => lastRegions('sidebar').main.includes('Get'), 'install state');
  handlers.sidebar({ type: 'ask', action: 'install', plugin: 'planning' });
  await until(() => (lastRegions('sidebar').dialog || '').includes('dlg'), 'the dialog');
  const dialog = lastRegions('sidebar').dialog;
  assert.match(dialog, /Install planning in Claude Code\?/);
  assert.ok(dialog.includes('claude plugin install planning@eurus-labs'));
  assert.ok(dialog.includes('Don’t ask again'));
  assert.strictEqual(terminals.length, 0, 'nothing runs before the person confirms');
  const id = /data-act="confirm" data-id="([a-f0-9]+)"/.exec(dialog)[1];
  handlers.sidebar({ type: 'confirm', id, dontAsk: false });
  await until(() => terminals.length === 1, 'the terminal');
  assert.deepStrictEqual(terminals[0].options.shellPath, 'claude');
  assert.deepStrictEqual(terminals[0].options.shellArgs, ['plugin', 'install', 'planning@eurus-labs']);
  assert.strictEqual(terminals[0].shown, true);
  assert.ok(!(lastRegions('sidebar').dialog || '').includes('dlg'), 'the dialog closes');
  assert.strictEqual(settings.confirmInstalls, true);
  handlers.sidebar({ type: 'confirm', id, dontAsk: false });
  await later(30);
  assert.strictEqual(terminals.length, 1, 'a dialog confirms once');
});

test('Don’t ask again turns the setting off, and the next install runs at once', { skip }, async () => {
  handlers.sidebar({ type: 'ask', action: 'install', plugin: 'docs' });
  await until(() => (lastRegions('sidebar').dialog || '').includes('dlg'), 'the dialog');
  const id = /data-act="confirm" data-id="([a-f0-9]+)"/.exec(lastRegions('sidebar').dialog)[1];
  handlers.sidebar({ type: 'confirm', id, dontAsk: true });
  await until(() => terminals.length === 2, 'the second terminal');
  assert.strictEqual(settings.confirmInstalls, false);
  handlers.sidebar({ type: 'ask', action: 'install', plugin: 'testing' });
  await until(() => terminals.length === 3, 'the third terminal, with no dialog');
  assert.deepStrictEqual(terminals[2].options.shellArgs, ['plugin', 'install', 'testing@eurus-labs']);
});

test('Uninstall always asks, even with the setting off, and its button is the danger one', { skip }, async () => {
  fs.writeFileSync(path.join(bin, 'claude.list.json'), JSON.stringify([{ id: 'planning@eurus-labs', version: '0.1.0' }]));
  handlers.sidebar({ type: 'select', plugin: 'planning' });
  await until(() => panel, 'the plugin page panel');
  assert.ok(panel.htmlText.includes('<h1>planning</h1>'), 'the first paint already holds the page');
  handlers.page({ type: 'ready' }); // what the page script posts once it has loaded
  await until(() => lastRegions('page').main, 'the first render');
  assert.strictEqual(panel.title, 'planning');
  handlers.page({ type: 'refresh' });
  await until(() => lastRegions('page').main.includes('Installed in Claude Code'), 'the install state to refresh');
  const before = terminals.length;
  handlers.page({ type: 'ask', action: 'uninstall', host: 'claude' });
  await until(() => (lastRegions('page').dialog || '').includes('dlg'), 'the uninstall dialog');
  const dialog = lastRegions('page').dialog;
  assert.match(dialog, /Uninstall planning in Claude Code\?/);
  assert.ok(dialog.includes('btn lg danger'));
  assert.ok(!dialog.includes('Don\u2019t ask again'));
  assert.strictEqual(terminals.length, before);
  const id = /data-act="confirm" data-id="([a-f0-9]+)"/.exec(dialog)[1];
  handlers.page({ type: 'confirm', id, dontAsk: true });
  await until(() => terminals.length === before + 1, 'the uninstall terminal');
  assert.deepStrictEqual(terminals[before].options.shellArgs, ['plugin', 'uninstall', 'planning@eurus-labs']);
});

test('a plugin the host does not list cannot be uninstalled or enabled', { skip }, async () => {
  const before = terminals.length;
  warnings.length = 0;
  handlers.page({ type: 'ask', action: 'enable', host: 'copilot' });
  handlers.page({ type: 'ask', action: 'uninstall', host: 'copilot' });
  handlers.page({ type: 'ask', action: 'install', host: 'bash' });
  await later(100);
  assert.strictEqual(terminals.length, before);
  assert.ok(!(lastRegions('page').dialog || '').includes('dlg'));
  assert.strictEqual(warnings.filter((w) => /Unknown (plugin|host)/.test(w)).length, 3, warnings.join(' | '));
});

// --- Install all and Remove marketplace (plan 36) ---

const PLUGINS = JSON.parse(fs.readFileSync(path.join(REPO, 'catalog.json'), 'utf8')).plugins.map((p) => p.name);
const entryOf = (name, enabled) => ({ id: name + '@eurus-labs', version: '9.9.9', enabled });
const writeList = (host, entries) => fs.writeFileSync(path.join(bin, host + '.list.json'), JSON.stringify(entries));
const dialogId = () => /data-act="confirm" data-id="([a-f0-9]+)"/.exec(lastRegions('sidebar').dialog)[1];
const closeTerminal = (t, code) => { t.exitStatus = { code }; handlers.close(t); };

async function refreshSidebar(ready) {
  handlers.sidebar({ type: 'refresh' });
  await until(() => ready(lastRegions('sidebar').main || ''), 'the install state');
}

test('Install all lists exactly the missing and the disabled plugin, asks first, and runs the steps one after another', { skip }, async () => {
  assert.strictEqual(PLUGINS.length, 9);
  const [missing, disabled] = [PLUGINS[3], PLUGINS[5]];
  writeList('claude', PLUGINS.filter((n) => n !== missing).map((n) => entryOf(n, n !== disabled)));
  settings.confirmInstalls = true;
  handlers.sidebar({ type: 'host', id: 'claude' });
  await refreshSidebar((main) => main.includes('2 plugins to install'));
  const before = terminals.length;
  handlers.sidebar({ type: 'install-all' });
  await until(() => (lastRegions('sidebar').dialog || '').includes('dlg'), 'the dialog');
  const dialog = lastRegions('sidebar').dialog;
  assert.match(dialog, /Install all: 2 plugins in Claude Code\?/);
  const shown = dialog.match(/claude plugin [a-z-]+ [a-z-]+@eurus-labs/g);
  assert.deepStrictEqual(shown, ['claude plugin install ' + missing + '@eurus-labs', 'claude plugin enable ' + disabled + '@eurus-labs']);
  assert.ok(dialog.includes('Don’t ask again'));
  assert.strictEqual(terminals.length, before, 'nothing runs before the person confirms');
  handlers.sidebar({ type: 'confirm', id: dialogId(), dontAsk: false });
  await until(() => terminals.length === before + 1, 'the first step');
  assert.deepStrictEqual(terminals[before].options.shellArgs, ['plugin', 'install', missing + '@eurus-labs']);
  closeTerminal(terminals[before], 0);
  await until(() => terminals.length === before + 2, 'the second step');
  assert.deepStrictEqual(terminals[before + 1].options.shellArgs, ['plugin', 'enable', disabled + '@eurus-labs']);
  closeTerminal(terminals[before + 1], 0);
  await later(50);
  assert.strictEqual(terminals.length, before + 2);
});

test('Install all runs at once when confirmInstalls is off, and a failed step stops the rest', { skip }, async () => {
  settings.confirmInstalls = false;
  const before = terminals.length;
  handlers.sidebar({ type: 'install-all' });
  await until(() => terminals.length === before + 1, 'the first step, with no dialog');
  assert.ok(!(lastRegions('sidebar').dialog || '').includes('dlg'));
  closeTerminal(terminals[before], 1);
  await later(100);
  assert.strictEqual(terminals.length, before + 1, 'exit 1 starts no next step');
});

test('Install all does nothing, and shows no button, when every plugin is installed and enabled', { skip }, async () => {
  writeList('claude', PLUGINS.map((n) => entryOf(n, true)));
  settings.confirmInstalls = true;
  await refreshSidebar((main) => main.includes('Everything is installed'));
  assert.ok(!lastRegions('sidebar').main.includes('data-act="install-all"'));
  const before = terminals.length;
  handlers.sidebar({ type: 'install-all' });
  await later(100);
  assert.strictEqual(terminals.length, before);
  assert.ok(!(lastRegions('sidebar').dialog || '').includes('dlg'));
});

test('Remove marketplace uninstalls every listed plugin, a stale one included, then removes the marketplace; the dialog cannot be skipped', { skip }, async () => {
  writeList('claude', [entryOf('planning', true), entryOf('ghost', true)]);
  settings.confirmInstalls = false;
  await refreshSidebar((main) => main.includes('data-act="remove-marketplace"') && main.includes('8 plugins to install'));
  const before = terminals.length;
  handlers.sidebar({ type: 'remove-marketplace' });
  await until(() => (lastRegions('sidebar').dialog || '').includes('dlg'), 'the dialog, although confirmInstalls is off');
  const dialog = lastRegions('sidebar').dialog;
  assert.match(dialog, /Remove the eurus-labs marketplace from Claude Code\?/);
  assert.ok(dialog.includes('btn lg danger'));
  assert.ok(!dialog.includes('Don’t ask again'));
  assert.deepStrictEqual(dialog.match(/claude plugin (uninstall [a-z-]+@eurus-labs|marketplace remove eurus-labs)/g), [
    'claude plugin uninstall planning@eurus-labs', 'claude plugin uninstall ghost@eurus-labs', 'claude plugin marketplace remove eurus-labs']);
  assert.strictEqual(terminals.length, before);
  settings.confirmInstalls = true;
  handlers.sidebar({ type: 'confirm', id: dialogId(), dontAsk: true });
  await until(() => terminals.length === before + 1, 'the first uninstall');
  assert.strictEqual(settings.confirmInstalls, true, 'Don’t ask again does not apply to it');
  closeTerminal(terminals[before], 0);
  await until(() => terminals.length === before + 2, 'the second uninstall');
  closeTerminal(terminals[before + 1], 0);
  await until(() => terminals.length === before + 3, 'the marketplace removal');
  assert.deepStrictEqual(terminals[before + 2].options.shellArgs, ['plugin', 'marketplace', 'remove', 'eurus-labs']);
  assert.strictEqual(terminals[before + 2].options.shellPath, 'claude');
});

test('a failed uninstall keeps the marketplace: no later step runs', { skip }, async () => {
  const before = terminals.length;
  handlers.sidebar({ type: 'remove-marketplace' });
  await until(() => (lastRegions('sidebar').dialog || '').includes('dlg'), 'the dialog');
  handlers.sidebar({ type: 'confirm', id: dialogId(), dontAsk: false });
  await until(() => terminals.length === before + 1, 'the first uninstall');
  closeTerminal(terminals[before], 1);
  await later(100);
  assert.strictEqual(terminals.length, before + 1, 'no second uninstall and no marketplace removal');
});

test('with no plugin installed, Remove marketplace is just the marketplace removal', { skip }, async () => {
  writeList('claude', []);
  await refreshSidebar((main) => main.includes('9 plugins to install'));
  handlers.sidebar({ type: 'remove-marketplace' });
  await until(() => (lastRegions('sidebar').dialog || '').includes('dlg'), 'the dialog');
  const dialog = lastRegions('sidebar').dialog;
  assert.deepStrictEqual(dialog.match(/claude plugin (uninstall [a-z-]+@eurus-labs|marketplace remove eurus-labs)/g), ['claude plugin marketplace remove eurus-labs']);
  handlers.sidebar({ type: 'cancel' });
  await until(() => !(lastRegions('sidebar').dialog || '').includes('dlg'), 'the dialog to close');
});

test('both actions are refused without a registered marketplace and when the program is not on PATH', { skip }, async () => {
  const before = terminals.length;
  fs.writeFileSync(path.join(bin, 'copilot.market.json'), '[]');
  handlers.sidebar({ type: 'host', id: 'copilot' });
  await refreshSidebar((main) => main.includes('Register from GitHub'));
  assert.ok(!lastRegions('sidebar').main.includes('data-act="install-all"') && !lastRegions('sidebar').main.includes('data-act="remove-marketplace"'));
  warnings.length = 0;
  handlers.sidebar({ type: 'install-all' });
  handlers.sidebar({ type: 'remove-marketplace' });
  await later(100);
  assert.strictEqual(warnings.filter((w) => /register the eurus-labs marketplace in Copilot CLI first/.test(w)).length, 2, warnings.join(' | '));
  assert.ok(!(lastRegions('sidebar').dialog || '').includes('dlg'));
  fs.rmSync(path.join(bin, 'copilot.market.json'));
  fs.renameSync(path.join(bin, 'copilot'), path.join(bin, 'copilot.away'));
  try {
    await refreshSidebar((main) => main.includes('is not on PATH') || main.includes('not on PATH'));
    warnings.length = 0;
    handlers.sidebar({ type: 'install-all' });
    handlers.sidebar({ type: 'remove-marketplace' });
    await later(100);
    assert.strictEqual(warnings.filter((w) => /copilot is not on PATH/.test(w)).length, 2, warnings.join(' | '));
  } finally {
    fs.renameSync(path.join(bin, 'copilot.away'), path.join(bin, 'copilot'));
  }
  assert.ok(!(lastRegions('sidebar').dialog || '').includes('dlg'));
  assert.strictEqual(terminals.length, before, 'nothing ran');
  handlers.sidebar({ type: 'host', id: 'claude' });
});

test('the webview cannot name the steps: a plugin list sent with remove-marketplace is ignored', { skip }, async () => {
  writeList('claude', [entryOf('planning', true)]);
  await refreshSidebar((main) => main.includes('8 plugins to install'));
  handlers.sidebar({ type: 'remove-marketplace', plugins: ['evil;rm'], plugin: 'x' });
  await until(() => (lastRegions('sidebar').dialog || '').includes('dlg'), 'the dialog');
  const dialog = lastRegions('sidebar').dialog;
  assert.ok(!dialog.includes('evil') && !dialog.includes('plugin uninstall x'));
  assert.ok(dialog.includes('claude plugin uninstall planning@eurus-labs'));
  handlers.sidebar({ type: 'cancel' });
  writeList('claude', []);
});

test('the dialog of each bulk action lists exactly the commands that then run, in order', { skip }, async () => {
  const run = (terminal) => terminal.options.shellPath + ' ' + terminal.options.shellArgs.join(' ');
  settings.confirmInstalls = true;
  writeList('claude', PLUGINS.filter((n) => n !== PLUGINS[1]).map((n) => entryOf(n, n !== PLUGINS[2])));
  await refreshSidebar((main) => main.includes('2 plugins to install'));
  for (const type of ['install-all', 'remove-marketplace']) {
    const before = terminals.length;
    handlers.sidebar({ type });
    await until(() => (lastRegions('sidebar').dialog || '').includes('dlg'), 'the dialog of ' + type);
    const dialog = lastRegions('sidebar').dialog;
    const shown = dialog.match(/claude plugin (install|enable|uninstall|marketplace remove) [a-z@-]+/g);
    assert.ok(shown.length >= 2, shown.join(' | '));
    handlers.sidebar({ type: 'confirm', id: dialogId(), dontAsk: false });
    const ran = [];
    for (let i = 0; i < shown.length; i += 1) {
      await until(() => terminals.length === before + i + 1, 'step ' + (i + 1) + ' of ' + type);
      ran.push(run(terminals[before + i]));
      closeTerminal(terminals[before + i], 0);
    }
    await later(50);
    assert.strictEqual(terminals.length, before + shown.length, 'no step beyond the ones shown');
    assert.deepStrictEqual(ran, shown, type);
  }
  writeList('claude', []);
});

test('Remove marketplace is refused, with the command to run in each project folder, while Claude lists a plugin at project or local scope', { skip }, async () => {
  const scoped = (name, scope, projectPath) => ({ id: name + '@eurus-labs', version: '9.9.9', enabled: true, scope, projectPath });
  writeList('claude', [{ id: 'planning@eurus-labs', version: '9.9.9', enabled: true, scope: 'user' },
    scoped('testing', 'project', '/work/app'), scoped('docs', 'local', '/work/other')]);
  settings.confirmInstalls = true;
  await refreshSidebar((main) => main.includes('data-act="remove-marketplace"') && main.includes('6 plugins to install'));
  const before = terminals.length;
  warnings.length = 0;
  handlers.sidebar({ type: 'remove-marketplace' });
  await later(100);
  assert.strictEqual(warnings.length, 1, warnings.join(' | '));
  assert.ok(warnings[0].includes('cd "/work/app" && claude plugin uninstall testing@eurus-labs --scope project'), warnings[0]);
  assert.ok(warnings[0].includes('cd "/work/other" && claude plugin uninstall docs@eurus-labs --scope local'), warnings[0]);
  assert.ok(warnings[0].includes('testing (project scope, /work/app)') && warnings[0].includes('does not edit a project'), warnings[0]);
  assert.ok(!warnings[0].includes('planning'), 'the user-scope plugin is not named');
  assert.ok(!(lastRegions('sidebar').dialog || '').includes('dlg'), 'no dialog');
  assert.strictEqual(terminals.length, before, 'nothing ran, not even the user-scope uninstall');
  // Install all counts a plugin at any scope as listed, so it offers only what is missing.
  handlers.sidebar({ type: 'install-all' });
  await until(() => (lastRegions('sidebar').dialog || '').includes('dlg'), 'the Install all dialog');
  assert.ok(!lastRegions('sidebar').dialog.includes('install testing@') && !lastRegions('sidebar').dialog.includes('install planning@'));
  handlers.sidebar({ type: 'cancel' });
  // User scope only: it works as before.
  writeList('claude', [{ id: 'planning@eurus-labs', version: '9.9.9', enabled: true, scope: 'user' }]);
  await refreshSidebar((main) => main.includes('8 plugins to install'));
  handlers.sidebar({ type: 'remove-marketplace' });
  await until(() => (lastRegions('sidebar').dialog || '').includes('dlg'), 'the dialog for user scope only');
  assert.ok(lastRegions('sidebar').dialog.includes('claude plugin uninstall planning@eurus-labs'));
  handlers.sidebar({ type: 'cancel' });
  writeList('claude', []);
});

test('a failed plugin listing leaves the host in an error state and refuses both bulk actions', { skip }, async () => {
  fs.writeFileSync(path.join(bin, 'claude.listfail'), '');
  try {
    await refreshSidebar((main) => !main.includes('data-act="install-all"') && !main.includes('data-act="remove-marketplace"') && main.includes('unknown'));
    const before = terminals.length;
    warnings.length = 0;
    handlers.sidebar({ type: 'install-all' });
    handlers.sidebar({ type: 'remove-marketplace' });
    await later(100);
    assert.strictEqual(warnings.filter((w) => /could not be read.*plugin list exploded.*Refresh/.test(w)).length, 2, warnings.join(' | '));
    assert.ok(!(lastRegions('sidebar').dialog || '').includes('dlg'));
    assert.strictEqual(terminals.length, before, 'nothing ran');
  } finally {
    fs.rmSync(path.join(bin, 'claude.listfail'));
  }
  await refreshSidebar((main) => main.includes('9 plugins to install'));
});

test('the plugin page shows the contributor surface in this repository', { skip }, async () => {
  handlers.page({ type: 'toggle-skill', skill: 'analyze-requirements' });
  await until(() => lastRegions('page').main.includes('data-act="run-case"'), 'the cases');
  const main = lastRegions('page').main;
  assert.ok(main.includes('Contributor'));
  assert.ok(main.includes('Run all 13 cases'));
  handlers.page({ type: 'help' });
  await until(() => lastRegions('page').main.includes('An eval runs a skill on fixed test prompts'), 'the help text');
});

test('Run asks first, names the billing, and starts nothing before the person confirms', { skip: skip || (python.status === 0 ? false : 'python3 is not installed') }, async () => {
  handlers.page({ type: 'run-case', case: 'no-such-case' });
  await later(50);
  assert.ok(!(lastRegions('page').dialog || '').includes('dlg'), 'an unknown case opens no dialog');
  handlers.page({ type: 'run-case', case: 'analyze-requirements-compare-versions' });
  await until(() => (lastRegions('page').dialog || '').includes('dlg'), 'the run dialog');
  const dialog = lastRegions('page').dialog;
  assert.match(dialog, /Run analyze-requirements-compare-versions on Claude Code\?/);
  assert.ok(dialog.includes('Billed to your Claude key, with a $2 ceiling.'));
  assert.ok(dialog.includes('claude plugin eval plugins/planning --case analyze-requirements-compare-versions --no-publish --scaffold --max-cost-usd 2'));
  assert.ok(!dialog.includes('Don’t ask again'));
  assert.ok(!lastRegions('page').tray, 'no tray before the run starts');
});

test('confirming a run starts the real engine, runs the case, and fills the tray', { skip: skip || (python.status === 0 ? false : 'python3 is not installed') }, async () => {
  const id = /data-act="confirm" data-id="([a-f0-9]+)"/.exec(lastRegions('page').dialog)[1];
  handlers.page({ type: 'confirm', id, dontAsk: false });
  await until(() => (lastRegions('page').tray || '').includes('EVAL RUN'), 'the tray');
  await until(() => /finished|failed|stopped/.test(lastRegions('page').tray), 'the run to end', 30000);
  const tray = lastRegions('page').tray;
  assert.ok(tray.includes('analyze-requirements-compare-versions'));
  assert.ok(/\$ python3? tools\/run_eval\.py plugins\/planning --host claude .*--case analyze-requirements-compare-versions/.test(tray),
    'the engine starts run_eval.py for every plugin');
  assert.ok(!/token=[A-Za-z0-9_-]{8,}/.test(tray), 'no token in the tray');
  assert.ok(!tray.includes('--trust-plugin'));
  assert.ok(tray.includes('data-act="close-tray"'));
  assert.ok(!tray.includes('data-act="stop"'), 'no Stop once it ended');
  const everything = JSON.stringify(sent) + sidebarHtml + panel.htmlText;
  assert.ok(!/127\.0\.0\.1:\d+\/\?token/.test(everything), 'the engine address never reaches a webview');
});

test('closing the tray clears it', { skip: skip || (python.status === 0 ? false : 'python3 is not installed') }, async () => {
  handlers.page({ type: 'close-tray' });
  await until(() => lastRegions('page').tray === '', 'the tray to close');
});

// --- engine safety: no eval outlives the extension, and each run keeps its plugin, host and checkout ---

const needsPython = skip || (python.status === 0 ? false : 'python3 is not installed');

function alive(pid) {
  try {
    process.kill(pid, 0);
  } catch (error) {
    return error.code === 'EPERM';
  }
  try {
    return !/^\d+ \(.*\) Z/.test(fs.readFileSync('/proc/' + pid + '/stat', 'utf8')); // a zombie is dead
  } catch (error) {
    return true;
  }
}

async function runCase(name) {
  handlers.page({ type: 'run-case', case: name });
  await until(() => (lastRegions('page').dialog || '').includes('dlg'), 'the run dialog');
  const id = /data-act="confirm" data-id="([a-f0-9]+)"/.exec(lastRegions('page').dialog)[1];
  handlers.page({ type: 'confirm', id, dontAsk: false });
  await until(() => (lastRegions('page').tray || '').includes('EVAL RUN'), 'the tray');
}

function engineSpawns() {
  return spawned.filter((s) => (s.args || []).some((a) => String(a).endsWith('skill_manager.py')));
}

test('"Run the rest" asks about the plugin and host of the run, not the ones now selected', { skip: needsPython }, async () => {
  await runCase('analyze-requirements-compare-versions');
  await until(() => /finished|failed|stopped/.test(lastRegions('page').tray), 'the run to end', 30000);
  handlers.sidebar({ type: 'select', plugin: 'testing' });
  handlers.page({ type: 'eval-host', id: 'copilot' });
  await until(() => panel.title === 'testing', 'the other plugin to open');
  handlers.page({ type: 'run-rest' });
  await until(() => (lastRegions('page').dialog || '').includes('dlg'), 'the retry dialog');
  const dialog = lastRegions('page').dialog;
  assert.match(dialog, /Run analyze-requirements-compare-versions on Claude Code\?/);
  assert.ok(dialog.includes('claude plugin eval plugins/planning --case analyze-requirements-compare-versions'));
  assert.ok(!dialog.includes('copilot_eval'), 'not the Copilot host that is selected now');
  handlers.page({ type: 'cancel' });
  handlers.sidebar({ type: 'select', plugin: 'planning' });
  handlers.page({ type: 'eval-host', id: 'claude' });
});

test('when the checkout changes, the old engine is shut down, the tray closes with a warning, and the next run starts in the new one', { skip: needsPython }, async () => {
  const other = makeCheckout();
  try {
    const first = engineSpawns();
    assert.ok(first.length >= 1, 'an engine is up from the earlier run');
    const old = first[first.length - 1];
    assert.strictEqual(old.options.cwd, WORK);
    assert.ok(lastRegions('page').tray.includes('EVAL RUN'), 'a tray is open');
    warnings.length = 0;
    fakeVscode.workspace.workspaceFolders = [{ uri: { scheme: 'file', fsPath: other } }];
    handlers.folders();
    await until(() => lastRegions('page').tray === '', 'the tray to close');
    assert.ok(warnings.some((w) => /eval run stopped because the Skills checkout changed/.test(w)), warnings.join(' | '));
    await until(() => !alive(old.child.pid), 'the old engine to be gone', 8000);
    await runCase('analyze-requirements-compare-versions');
    const now = engineSpawns();
    assert.strictEqual(now.length, first.length + 1, 'a new engine started');
    assert.strictEqual(fs.realpathSync(now[now.length - 1].options.cwd), fs.realpathSync(other));
    await until(() => /finished|failed|stopped/.test(lastRegions('page').tray), 'the run to end', 30000);
    handlers.page({ type: 'close-tray' });
  } finally {
    fakeVscode.workspace.workspaceFolders = [{ uri: { scheme: 'file', fsPath: WORK } }];
    handlers.folders();
    await later(300);
    fs.rmSync(other, { recursive: true, force: true });
  }
  await until(() => lastRegions('page').tray === '', 'the tray to close');
});

test('deactivate stops the engine and the eval it started', { skip: needsPython }, async () => {
  const pidFile = path.join(bin, 'claude.pid');
  fs.writeFileSync(path.join(bin, 'claude'), [
    '#!/bin/sh',
    'case "$1" in -p) echo $$ > "' + pidFile + '"; exec sleep 120;; esac',
    'case "$2 $3" in',
    '  "list --json") echo "[]";;',
    '  "marketplace list") cat "$(dirname "$0")/$(basename "$0").market.json" 2>/dev/null || echo \'[{"name":"eurus-labs","source":"eurus-labs/Skills"}]\';;',
    'esac', 'exit 0', ''
  ].join('\n'), { mode: 0o755 });
  const claudePid = () => (fs.existsSync(pidFile) ? Number(fs.readFileSync(pidFile, 'utf8').trim()) : 0);
  let enginePid = 0;
  try {
    await runCase('analyze-requirements-compare-versions');
    await until(() => claudePid() > 0, 'the fake claude to start');
    const spawns = engineSpawns();
    enginePid = spawns[spawns.length - 1].child.pid;
    assert.ok(alive(enginePid) && alive(claudePid()), 'both run before deactivate');
    await extension.deactivate();
    await until(() => !alive(enginePid) && !alive(claudePid()), 'the engine and the fake claude to be gone', 5000);
  } finally {
    for (const pid of [enginePid, claudePid()]) {
      if (pid > 0) { try { process.kill(pid, 'SIGKILL'); } catch (error) { /* gone */ } }
    }
    fs.rmSync(pidFile, { force: true });
  }
});

test('deactivate right after a checkout change still waits for the old engine to be killed', { skip: needsPython }, async () => {
  const other = makeCheckout();
  let pid = 0;
  try {
    await extension.activate({ subscriptions: [], globalState: { get: () => undefined, update: async () => {} } });
    handlers.page({ type: 'close-tray' }); // the earlier test's tray is still open
    await until(() => lastRegions('page').tray === '', 'the old tray to close');
    await runCase('analyze-requirements-compare-versions');
    const spawns = engineSpawns();
    pid = spawns[spawns.length - 1].child.pid;
    assert.ok(alive(pid), 'the engine is up');
    fakeVscode.workspace.workspaceFolders = [{ uri: { scheme: 'file', fsPath: other } }];
    handlers.folders(); // the rebind starts a shutdown it does not wait for
    await extension.deactivate(); // and deactivate, at once, must still wait for it
    assert.ok(!alive(pid), 'the old engine is gone when deactivate resolves');
  } finally {
    if (pid > 0) { try { process.kill(pid, 'SIGKILL'); } catch (error) { /* gone */ } }
    fakeVscode.workspace.workspaceFolders = [{ uri: { scheme: 'file', fsPath: WORK } }];
    fs.rmSync(other, { recursive: true, force: true });
  }
});

// --- outside a checkout: the catalog source, and what is shown when it cannot be read ---

const https = require('https');
const { EventEmitter } = require('events');
const { pathToFileURL } = require('url');
const SNAPSHOT_VERSION = JSON.parse(fs.readFileSync(path.join(REPO, 'extensions', 'vscode', 'media', 'catalog.json'), 'utf8')).marketplace.version;

// A catalog that is not the bundled one: one plugin, and the marketplace version the test asks for.
function cachedText(version) {
  const doc = JSON.parse(fs.readFileSync(path.join(REPO, 'catalog.json'), 'utf8'));
  doc.marketplace.version = version;
  doc.featured = null;
  doc.plugins = [Object.assign(doc.plugins[0], { name: 'cached-plugin' })];
  return JSON.stringify(doc);
}

const realGet = https.get;

// https.get as a network that answers with `body` (status 200), or, with no body, that cannot be reached.
function fakeNetwork(seen, body) {
  https.get = (url, options, callback) => {
    seen.urls.push(url);
    const req = new EventEmitter();
    req.setTimeout = () => {};
    req.destroy = () => {};
    process.nextTick(() => {
      if (body === undefined) {
        req.emit('error', new Error('getaddrinfo ENOTFOUND blocked.invalid'));
        return;
      }
      const res = new EventEmitter();
      res.statusCode = 200;
      res.resume = () => {};
      res.destroy = () => {};
      callback(res);
      res.emit('data', Buffer.from(body));
      res.emit('end');
    });
    return req;
  };
}

// Open the editor on a folder that is not a checkout, with the setting and the globalState cache as given.
async function openOutside(value, cache) {
  const store = cache ? { 'eurusSkills.catalogCache': { text: cache.text, fetchedAt: cache.fetchedAt } } : {};
  fakeVscode.workspace.workspaceFolders = [];
  settings.catalogUrl = value;
  sent.sidebar.length = 0;
  await extension.activate({ subscriptions: [], globalState: { get: (k) => store[k], update: async (k, v) => { store[k] = v; } } });
  return store;
}

// Change the setting and reload the catalog, as VS Code does when the setting changes.
async function reload(value) {
  settings.catalogUrl = value;
  sent.sidebar.length = 0;
  handlers.folders();
  await later(20);
}

const shows = (text, what) => until(() => (lastRegions('sidebar').main || '').includes(text), what || ('the sidebar to show ' + text));

test('GitHub blocked on a first run: the bundled catalog is shown, with a notice that says so', { skip }, async () => {
  const seen = { urls: [] };
  fakeNetwork(seen);
  try {
    await openOutside('https://blocked.invalid/catalog.json', null);
    await shows('Showing the catalog built into this extension');
    const main = lastRegions('sidebar').main;
    assert.ok(main.includes('Installing still needs access to GitHub.'), 'says that installing still needs GitHub');
    assert.ok(main.includes('Try again'));
    assert.ok(main.includes('Catalog built into this extension'), 'the footer names the source');
    assert.strictEqual((main.match(/data-act="select"/g) || []).length, 10, 'nine rows and the featured card of the snapshot');
    assert.ok(!main.includes('cached-plugin'));
    assert.deepStrictEqual(seen.urls, ['https://blocked.invalid/catalog.json']);
  } finally {
    https.get = realGet;
  }
});

test('a cache older than the snapshot loses to it; an equal or newer cache is shown', { skip }, async () => {
  fakeNetwork({ urls: [] });
  const fetchedAt = '2026-11-20T10:00:00.000Z';
  try {
    await openOutside('https://blocked.invalid/catalog.json', { text: cachedText('0.0.1'), fetchedAt });
    await shows('Showing the catalog built into this extension');
    assert.ok(!lastRegions('sidebar').main.includes('cached-plugin'), 'the older cache is not shown');
    for (const [version, label] of [[SNAPSHOT_VERSION, 'an equal'], ['999.0.0', 'a newer']]) {
      await openOutside('https://blocked.invalid/catalog.json', { text: cachedText(version), fetchedAt });
      await shows('Showing the catalog from an earlier visit', label + ' cache to be shown');
      const main = lastRegions('sidebar').main;
      assert.ok(main.includes('cached-plugin'), label + ' cache is shown');
      assert.ok(!main.includes('Showing the catalog built into this extension'));
      assert.ok(main.includes('Saved 20 Nov.'));
    }
  } finally {
    https.get = realGet;
  }
});

test('a good download is cached and shown without a notice; the next failure then shows that cache', { skip }, async () => {
  const body = cachedText('999.0.0');
  fakeNetwork({ urls: [] }, body);
  try {
    const store = await openOutside('https://example.invalid/catalog.json', null);
    await shows('cached-plugin');
    assert.ok(!lastRegions('sidebar').main.includes('Showing the catalog'));
    assert.strictEqual(store['eurusSkills.catalogCache'].text, body);
    fakeNetwork({ urls: [] });
    sent.sidebar.length = 0;
    handlers.folders();
    await shows('Showing the catalog from an earlier visit');
    assert.ok(lastRegions('sidebar').main.includes('cached-plugin'));
  } finally {
    https.get = realGet;
  }
});

test('the source can be an absolute path or a file:// URI, and a local catalog is never cached', { skip }, async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'eurus-catalog-'));
  const seen = { urls: [] };
  try {
    const file = path.join(dir, 'catalog.json');
    fs.writeFileSync(file, cachedText('0.0.1'));
    fakeNetwork(seen);
    const store = await openOutside(file, null);
    await shows('cached-plugin', 'the catalog of an absolute path');
    assert.ok(lastRegions('sidebar').main.includes('Catalog from a local file'));
    assert.ok(!lastRegions('sidebar').main.includes('Showing the catalog'), 'no notice');
    await reload(pathToFileURL(file).href);
    await shows('Catalog from a local file', 'the catalog of a file:// URI');
    assert.ok(lastRegions('sidebar').main.includes('cached-plugin'));
    assert.strictEqual(store['eurusSkills.catalogCache'], undefined, 'a local file does not touch the cache');
    assert.deepStrictEqual(seen.urls, [], 'a local file makes no request');
  } finally {
    https.get = realGet;
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('a missing local file is the offline notice, and the snapshot is shown', { skip }, async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'eurus-catalog-'));
  try {
    await openOutside(path.join(dir, 'missing.json'), null);
    await shows('Showing the catalog built into this extension');
    const main = lastRegions('sidebar').main;
    assert.ok(main.includes('The catalog file could not be read.'));
    assert.ok(!main.includes('was rejected'));
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('a local file over 1 MB, or with invalid content, is the rejected notice', { skip }, async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'eurus-catalog-'));
  try {
    const big = path.join(dir, 'big.json');
    fs.writeFileSync(big, JSON.stringify({ padding: 'x'.repeat(1024 * 1024) }));
    await openOutside(big, null);
    await shows('The catalog file was rejected');
    assert.ok(lastRegions('sidebar').main.includes('The catalog is over 1 MB.'));
    assert.ok(lastRegions('sidebar').main.includes('Still showing the catalog built into this extension.'));
    const bad = path.join(dir, 'bad.json');
    fs.writeFileSync(bad, '{"schemaVersion": 2, "hosts": [], "plugins": []}');
    await reload(bad);
    await shows('has schemaVersion 2');
    assert.ok(lastRegions('sidebar').main.includes('The catalog file was rejected'));
    fs.writeFileSync(bad, 'not json');
    await reload(bad);
    await shows('is not valid JSON');
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('a relative path, a ~ path, http:// and ftp:// are rejected with a notice that names the setting, and no request is made', { skip }, async () => {
  const seen = { urls: [] };
  fakeNetwork(seen);
  try {
    let first = true;
    for (const value of ['catalog.json', '~/catalog.json', 'http://example.invalid/catalog.json', 'ftp://example.invalid/catalog.json']) {
      if (first) await openOutside(value, null);
      else await reload(value);
      first = false;
      await shows('The catalog setting was rejected', value + ' to be rejected');
      const main = lastRegions('sidebar').main;
      assert.ok(main.includes('eurusSkills.catalogUrl'), value + ' names the setting');
      assert.ok(main.includes('Still showing the catalog built into this extension.'), value);
      assert.strictEqual((main.match(/data-act="select"/g) || []).length, 10, value);
    }
    assert.deepStrictEqual(seen.urls, [], 'nothing is fetched for a rejected value');
  } finally {
    https.get = realGet;
  }
});

test('an empty setting means the default URL', { skip }, async () => {
  const seen = { urls: [] };
  fakeNetwork(seen);
  try {
    await openOutside('', null);
    await shows('Showing the catalog built into this extension');
    assert.deepStrictEqual(seen.urls, ['https://raw.githubusercontent.com/eurus-labs/Skills/main/catalog.json']);
  } finally {
    https.get = realGet;
    settings.catalogUrl = 'https://example.invalid/catalog.json';
  }
});
