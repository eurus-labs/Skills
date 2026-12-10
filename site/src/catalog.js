'use strict';
// Also loads as a plain script in a browser (the public page): the file is one function, so its names stay
// private, and with no `module` it sets one global, EurusCatalog, instead of module.exports.
(function () {
// The catalog of the public page: validation before anything is drawn, the eval summary of a plugin on a
// host, the rows and the result of a case.

const { mark, percent, scoreRole } = typeof require === 'function' ? require('./theme') : EurusTheme;
const { NAME, VERB } = typeof require === 'function' ? require('./commands') : EurusCommands;

const MAX_BYTES = 1024 * 1024;
const LOW_CONFIDENCE = 3;
const KINDS = ['fires', 'quiet', 'behavior'];
const KIND_LABEL = { fires: 'Must fire', quiet: 'Must stay quiet', behavior: 'Behavior' };
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const HELP_TEXT = 'An eval runs a skill on fixed test prompts and grades what the agent did. The score is the mean ' +
  'over the skill’s cases, each from its newest finished run on the chosen host. Fewer than 3 cases is marked ' +
  'low confidence. Runs that stopped early or errored are not counted.';

// --- validation ------------------------------------------------------------------------------------------

function shown(value) {
  const text = String(value);
  return text.length > 40 ? text.slice(0, 40) + '…' : text;
}

function text(value) {
  return typeof value === 'string' ? value : '';
}

function count(value) {
  return typeof value === 'number' && isFinite(value) && value >= 0 ? value : 0;
}

function score(value) {
  return typeof value === 'number' && isFinite(value) ? value : null;
}

// A new object holding only the known fields, with the types the views rely on, so nothing else a file holds
// reaches the page. Returns {ok: true, catalog} or {ok: false, error}.
function validateCatalog(raw) {
  const fail = (error) => ({ ok: false, error });
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return fail('The catalog is not a JSON object');
  if (raw.schemaVersion !== 1) return fail('The catalog has schemaVersion ' + shown(raw.schemaVersion) + ', and only 1 is supported');
  if (!Array.isArray(raw.hosts) || !raw.hosts.length) return fail('The catalog lists no hosts');
  if (!Array.isArray(raw.plugins)) return fail('The catalog lists no plugins');
  const market = raw.marketplace && typeof raw.marketplace === 'object' ? raw.marketplace : {};
  const hosts = [];
  for (const host of raw.hosts) {
    const id = host && host.id;
    if (typeof id !== 'string' || !NAME.test(id)) return fail('Host id `' + shown(id) + '` is not allowed');
    hosts.push({ id, label: text(host.label) || id });
  }
  const hostIds = hosts.map((h) => h.id);
  const plugins = [];
  for (const plugin of raw.plugins) {
    const name = plugin && plugin.name;
    if (typeof name !== 'string' || !NAME.test(name)) return fail('Plugin name `' + shown(name) + '` is not allowed');
    const skills = (Array.isArray(plugin.skills) ? plugin.skills : []).filter((s) => s && typeof s === 'object').map((s) => {
      const evals = s.evals && typeof s.evals === 'object' ? s.evals : {};
      const byHost = {};
      hostIds.forEach((id) => {
        const h = evals.hosts && evals.hosts[id];
        if (h && typeof h === 'object' && score(h.score) !== null) {
          byHost[id] = { cases: count(h.cases), score: score(h.score), latest: text(h.latest) };
        }
      });
      return { name: text(s.name), description: text(s.description), evals: { cases: count(evals.cases), hosts: byHost } };
    });
    const cases = [];
    for (const c of Array.isArray(plugin.cases) ? plugin.cases : []) {
      const caseName = c && c.name;
      if (typeof caseName !== 'string' || !NAME.test(caseName)) return fail('Case name `' + shown(caseName) + '` is not allowed');
      const latest = {};
      hostIds.forEach((id) => {
        const l = c.latest && c.latest[id];
        if (l && typeof l === 'object') {
          latest[id] = { stamp: text(l.stamp), score: score(l.score), runs: count(l.runs), trusted: l.trusted === true };
        }
      });
      cases.push({ name: caseName, kind: KINDS.indexOf(c.kind) >= 0 ? c.kind : 'fires',
        skills: (Array.isArray(c.skills) ? c.skills : []).filter((s) => typeof s === 'string'),
        description: text(c.description), latest });
    }
    const runs = (Array.isArray(plugin.runs) ? plugin.runs : []).filter((r) => r && typeof r === 'object').map((r) => ({
      stamp: text(r.stamp), host: text(r.host), score: score(r.score), cases: count(r.cases) }));
    plugins.push({ name, version: text(plugin.version), description: text(plugin.description), skills, cases, runs });
  }
  let featured = null;
  const f = raw.featured;
  if (f && typeof f === 'object' && typeof f.plugin === 'string' && NAME.test(f.plugin)) {
    featured = { plugin: f.plugin, note: text(f.note), text: text(f.text) };
  }
  return { ok: true, catalog: { schemaVersion: 1,
    marketplace: { name: text(market.name), version: text(market.version), source: text(market.source) },
    hosts, featured, plugins } };
}

// --- dates, versions -------------------------------------------------------------------------------------

// "26 Nov" from a run stamp (2026-11-26T06-55-42-435Z) or an ISO date.
function day(value) {
  const found = /^(\d{4})-(\d\d)-(\d\d)/.exec(String(value || ''));
  return found ? Number(found[3]) + ' ' + MONTHS[Number(found[2]) - 1] : '';
}

function plural(n, one, many) {
  return n + ' ' + (n === 1 ? one : many);
}

// --- hosts, eval summaries, rows ----------------------------------------------------------------------------------

function hostLabel(catalog, id) {
  const found = catalog.hosts.find((h) => h.id === id);
  return found ? found.label : id;
}

// The eval summary of a plugin on one host, or null when no trusted run exists there.
function summary(plugin, host) {
  const withScore = plugin.skills.filter((s) => s.evals.hosts[host]);
  if (!withScore.length) return null;
  let cases = 0;
  let sum = 0;
  let latest = '';
  withScore.forEach((s) => {
    const h = s.evals.hosts[host];
    cases += h.cases;
    sum += h.score * h.cases;
    if (h.latest > latest) latest = h.latest;
  });
  const total = plugin.cases.length || plugin.skills.reduce((n, s) => n + s.evals.cases, 0);
  const trustedCases = plugin.cases.filter((c) => c.latest[host] && c.latest[host].trusted).length;
  const run = trustedCases || cases;
  return { score: cases ? sum / cases : 0, cases: run, total, latest };
}

function skillCount(plugin) {
  return plural(plugin.skills.length, 'skill', 'skills');
}

// One sidebar row.
function rowFor(plugin, status, evalSummary, hostName) {
  let sub;
  if (status.key === 'update') sub = 'v' + status.installed + ' → v' + plugin.version;
  else if (status.key === 'off') sub = 'Disabled';
  else if (status.key === 'unknown' && status.text !== 'Checking…') sub = status.text;
  else if (status.blocked) sub = status.text;
  else sub = skillCount(plugin) + ' · v' + plugin.version;
  const showAction = status.action !== null || status.blocked === true;
  const action = status.blocked ? 'install' : status.action;
  return {
    name: plugin.name, mark: mark(plugin.name), sub, status: status.key,
    pill: showAction ? { label: status.key === 'none' ? 'Get' : VERB[action], action, primary: status.key === 'update', disabled: status.blocked === true } : null,
    score: !showAction && evalSummary ? { text: percent(evalSummary.score) + '%', role: scoreRole(evalSummary.score),
      title: 'Eval on ' + hostName + ': ' + percent(evalSummary.score) + '% over ' + plural(evalSummary.cases, 'case', 'cases') +
        (evalSummary.cases < LOW_CONFIDENCE ? ', low confidence' : '') } : null,
    noScore: !showAction && !evalSummary
  };
}

function matches(plugin, query) {
  const q = String(query || '').trim().toLowerCase();
  if (!q) return true;
  return plugin.name.toLowerCase().indexOf(q) >= 0 || plugin.description.toLowerCase().indexOf(q) >= 0 ||
    plugin.skills.some((s) => s.name.toLowerCase().indexOf(q) >= 0);
}

// The result column of a case row on the eval host, with a running job's state laid over it.
function caseResult(c, evalHost, item) {
  if (item && (item.status === 'running' || item.status === 'queued' || item.status === 'stopped')) {
    return { text: item.status === 'running' ? 'Running' : item.status === 'queued' ? 'Queued' : 'Stopped',
      role: item.status === 'running' ? 'text' : 'dim', pulse: item.status === 'running', meta: '' };
  }
  if (item && (item.status === 'passed' || item.status === 'failed') && item.trusted === true && item.score !== null) {
    return { text: percent(item.score) + '%', role: scoreRole(item.score), pulse: false, meta: 'just now' };
  }
  if (item && item.status === 'failed' && (item.state === 'partial' || item.state === 'error')) {
    return { text: item.state, role: 'dim', pulse: false, meta: 'just now' };
  }
  const latest = c.latest[evalHost];
  if (!latest) return { text: 'Not run', role: 'dim', pulse: false, meta: '' };
  const when = day(latest.stamp);
  if (!latest.trusted) {
    return { text: latest.score === null ? 'error' : 'partial', role: 'dim', pulse: false,
      meta: plural(latest.runs, 'run', 'runs') + (when ? ' · ' + when : '') };
  }
  return { text: percent(latest.score) + '%', role: scoreRole(latest.score), pulse: false,
    meta: plural(latest.runs, 'run', 'runs') + (when ? ' · ' + when : '') };
}

const api = { MAX_BYTES, LOW_CONFIDENCE, KIND_LABEL, HELP_TEXT, validateCatalog, day, summary, rowFor, matches,
  caseResult, hostLabel, plural };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
else globalThis.EurusCatalog = api;
})();
