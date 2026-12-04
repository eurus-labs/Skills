'use strict';
// The eval engine: tools/skill_manager.py run headless, and a small client for its local API.
// The token it prints lives in this module and in the extension host only; it never reaches a webview or a log.
// No `vscode` import.

const http = require('http');
const path = require('path');
const childProcess = require('child_process');

const URL_LINE = /^Skill manager: http:\/\/(127\.0\.0\.1):(\d{1,5})\/\?token=([A-Za-z0-9_-]{8,128})\s*$/;
const START_TIMEOUT_MS = 15000;
const REQUEST_TIMEOUT_MS = 15000;
const TAIL_LINES = 20;
const GRACE_MS = 2000; // how long shutdown waits for a running job to record itself as stopped
const TERM_WAIT_MS = 1000; // how long the process group has to leave after SIGTERM before SIGKILL
const POLL_MS = 200;
const EXIT_WAIT_MS = 500;

// {host, port, token} from the line the engine prints, or null. Only 127.0.0.1 is accepted, and a token is required.
function parseUrlLine(line) {
  const found = URL_LINE.exec(String(line));
  if (!found) return null;
  const port = Number(found[2]);
  if (!(port >= 1 && port <= 65535)) return null;
  return { host: found[1], port, token: found[3] };
}

// The text with the token replaced by an ellipsis; any `token=...` is masked too, whatever its value.
function maskToken(value, token) {
  let out = String(value);
  if (token) out = out.split(token).join('…');
  return out.replace(/token=[A-Za-z0-9_-]+/g, 'token=…');
}

// Is this folder a checkout of this marketplace? It holds the engine and a marketplace named eurus-labs.
function isSkillsRepo(folder, fs) {
  try {
    if (!fs.statSync(path.join(folder, 'tools', 'skill_manager.py')).isFile()) return false;
    const manifest = JSON.parse(fs.readFileSync(path.join(folder, '.github', 'plugin', 'marketplace.json'), 'utf8'));
    return !!manifest && manifest.name === 'eurus-labs';
  } catch (error) {
    return false;
  }
}

class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

// The engine's API over Node http, with X-Board-Token on every request.
class EngineApi {
  constructor(options) {
    this.host = options.host || '127.0.0.1';
    this.port = options.port;
    this.token = options.token;
    this.timeoutMs = options.timeoutMs || REQUEST_TIMEOUT_MS;
  }

  request(method, route, body) {
    return new Promise((resolve, reject) => {
      const payload = body === undefined ? null : Buffer.from(JSON.stringify(body), 'utf8');
      const headers = { 'X-Board-Token': this.token, Accept: 'application/json' };
      if (payload) {
        headers['Content-Type'] = 'application/json';
        headers['Content-Length'] = payload.length;
      }
      const req = http.request({ host: this.host, port: this.port, method, path: route, headers }, (res) => {
        const chunks = [];
        res.on('data', (chunk) => chunks.push(chunk));
        res.on('end', () => {
          const raw = Buffer.concat(chunks).toString('utf8');
          let data = null;
          try {
            data = raw ? JSON.parse(raw) : null;
          } catch (error) {
            data = null;
          }
          if (res.statusCode >= 200 && res.statusCode < 300) {
            resolve(data);
            return;
          }
          reject(new ApiError((data && data.error) || 'The eval engine answered HTTP ' + res.statusCode, res.statusCode));
        });
        res.on('error', (error) => reject(new ApiError(error.message, 0)));
      });
      req.on('error', (error) => reject(new ApiError('The eval engine is not reachable: ' + error.message, 0)));
      req.setTimeout(this.timeoutMs, () => {
        req.destroy();
        reject(new ApiError('The eval engine did not answer in time', 0));
      });
      if (payload) req.write(payload);
      req.end();
    });
  }

  catalog() { return this.request('GET', '/api/catalog'); }
  job() { return this.request('GET', '/api/job'); }
  run(body) { return this.request('POST', '/api/run', body); }
  answer(id, reply) { return this.request('POST', '/api/answer', { id, reply }); }
  stop() { return this.request('POST', '/api/stop', {}); }
}

const later = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// Does any process of the group still exist? ESRCH answers no; EPERM means it exists but is not ours to signal.
function groupAlive(kill, pid) {
  try {
    kill(-pid, 0);
    return true;
  } catch (error) {
    return !(error && error.code === 'ESRCH');
  }
}

// Ask the running job to stop and wait until it has, for at most graceMs. Never rejects: whatever goes wrong, the
// caller goes on to kill the process tree.
async function stopJobGracefully(api, graceMs) {
  const deadline = Date.now() + graceMs;
  const within = (promise) => Promise.race([promise, later(Math.max(0, deadline - Date.now())).then(() => { throw new Error('grace period over'); })]);
  try {
    const job = await within(api.job());
    if (!job || job.status !== 'running') return;
    await within(api.stop());
    while (Date.now() < deadline) {
      await later(POLL_MS);
      const now = await within(api.job());
      if (!now || now.status !== 'running') return;
    }
  } catch (error) {
    // The engine is gone, refused, or too slow; the tree kill follows.
  }
}

// Kill the engine and everything it started. POSIX: the engine leads its own process group (spawned detached), so
// SIGTERM goes to the group, then SIGKILL to what is left. Windows: taskkill /T takes the tree.
async function killTree(child, exited, io) {
  const pid = child.pid;
  if (!pid) {
    try { child.kill(); } catch (error) { /* already gone */ }
    return;
  }
  if (io.platform === 'win32') {
    await new Promise((done) => {
      try {
        const killer = io.spawn('taskkill', ['/PID', String(pid), '/T', '/F'], { stdio: 'ignore', windowsHide: true, shell: false });
        killer.on('error', done);
        killer.on('exit', done);
      } catch (error) {
        done();
      }
    });
  } else {
    const signal = (name) => {
      try {
        io.kill(-pid, name);
      } catch (error) {
        if (!error || error.code !== 'ESRCH') {
          try { child.kill(name); } catch (inner) { /* already gone */ }
        }
      }
    };
    signal('SIGTERM');
    const end = Date.now() + TERM_WAIT_MS;
    while (groupAlive(io.kill, pid) && Date.now() < end) await later(50);
    if (groupAlive(io.kill, pid)) signal('SIGKILL');
  }
  await Promise.race([exited, later(EXIT_WAIT_MS)]);
}

// What to tell the person when the engine cannot be used. `failure` is {code, message, tail}.
function describeFailure(failure, python) {
  const script = 'tools/skill_manager.py';
  const archive = 'Scores from the archive still show.';
  switch (failure && failure.code) {
    case 'python-not-found':
      return { title: '`' + python + '` was not found',
        body: 'Running evals needs `' + script + '`. Set `eurusSkills.python` to your Python 3.13 or later. ' + archive };
    case 'no-url':
      return { title: 'The eval engine did not start',
        body: 'No address came from `' + script + '` within 15 s. ' + archive + ' The last output lines are in the Eurus Skills output channel.' };
    case 'exited':
      return { title: 'The eval engine stopped',
        body: 'It exited before a run could finish. ' + archive + ' The last output lines are in the Eurus Skills output channel.' };
    case 'untrusted':
      return { title: 'This workspace is not trusted',
        body: 'Running evals starts `' + script + '` from the workspace. Trust the workspace to allow it. ' + archive };
    default:
      return { title: 'The eval engine did not start', body: String((failure && failure.message) || 'Unknown error') + ' ' + archive };
  }
}

// Start the engine. Resolves {api, repo, shutdown, exited} once its address line arrives, and rejects with
// {code: 'python-not-found' | 'no-url' | 'exited', message, tail}. `shutdown(graceMs)` asks a running job to stop,
// then kills the engine's whole process tree, and resolves when that is done. `spawn`, `kill`, `platform` and
// `onLine` are replaceable in tests; onLine gets every output line with the token already masked.
function startEngine(options) {
  const spawn = options.spawn || childProcess.spawn;
  const timeoutMs = options.timeoutMs || START_TIMEOUT_MS;
  const onLine = options.onLine || (() => {});
  const io = { spawn, kill: options.kill || process.kill.bind(process), platform: options.platform || process.platform };
  return new Promise((resolve, reject) => {
    const tail = [];
    let token = '';
    let started = false;
    let settled = false;
    let child;
    let timer;
    const settle = (fn, value) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      fn(value);
    };
    const failure = (code, message) => ({ code, message, tail: tail.slice() });
    let onExit = () => {};
    const exited = new Promise((done) => { onExit = done; });
    try {
      child = spawn(options.python, ['-u', path.join('tools', 'skill_manager.py'), '--no-open'],
        { cwd: options.cwd, stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true, detached: io.platform !== 'win32' });
    } catch (error) {
      reject(failure(error && error.code === 'ENOENT' ? 'python-not-found' : 'exited', String(error.message || error)));
      return;
    }
    let handle = null;
    let shuttingDown = null;
    const shutdown = (graceMs) => {
      if (!shuttingDown) {
        shuttingDown = (async () => {
          if (handle && handle.api) await stopJobGracefully(handle.api, graceMs === undefined ? GRACE_MS : graceMs);
          await killTree(child, exited, io);
        })();
      }
      return shuttingDown;
    };
    const feed = (stream) => {
      let buffer = '';
      stream.setEncoding('utf8');
      stream.on('data', (chunk) => {
        buffer += chunk;
        let at = buffer.indexOf('\n');
        while (at >= 0) {
          const line = buffer.slice(0, at).replace(/\r$/, '');
          buffer = buffer.slice(at + 1);
          const parsed = started ? null : parseUrlLine(line);
          if (parsed) {
            started = true;
            token = parsed.token;
            handle = { api: new EngineApi({ host: parsed.host, port: parsed.port, token }), repo: options.cwd, shutdown, exited };
            settle(resolve, handle);
          }
          const masked = maskToken(line, token);
          tail.push(masked);
          if (tail.length > TAIL_LINES) tail.shift();
          onLine(masked);
          at = buffer.indexOf('\n');
        }
      });
    };
    if (child.stdout) feed(child.stdout);
    if (child.stderr) feed(child.stderr);
    child.on('error', (error) => {
      settle(reject, failure(error && error.code === 'ENOENT' ? 'python-not-found' : 'exited', String(error.message || error)));
      onExit({ code: null });
    });
    child.on('exit', (code) => {
      settle(reject, failure('exited', 'The eval engine exited with code ' + code));
      onExit({ code });
    });
    timer = setTimeout(() => {
      settle(reject, failure('no-url', 'No address within ' + Math.round(timeoutMs / 1000) + ' s'));
      shutdown(0);
    }, timeoutMs);
  });
}

module.exports = { URL_LINE, START_TIMEOUT_MS, GRACE_MS, parseUrlLine, maskToken, isSkillsRepo, ApiError, EngineApi, describeFailure, startEngine };
