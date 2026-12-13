"""Minimal single-page browser UI for the local daemon."""

from __future__ import annotations

INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>intel_sensor_kit</title>
<style>
  :root { color-scheme: light dark; }
  body { font-family: system-ui, sans-serif; margin: 0; background: #101418; color: #e8edf2; }
  header { display: flex; gap: 1rem; align-items: baseline; padding: 1rem 1.25rem; border-bottom: 1px solid #2a333d; }
  h1 { font-size: 1.2rem; margin: 0; }
  #status { color: #9fb0c0; font-size: .9rem; }
  #auto-refresh-note { color: #93a4b4; font-size: .8rem; margin-left: auto; }
  main { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 1rem; padding: 1rem; }
  .auth { display: flex; flex-wrap: wrap; gap: .5rem; align-items: center; padding: 1rem 1.25rem; border-bottom: 1px solid #2a333d; background: #161d24; }
  .auth label { font-size: .9rem; color: #b9c6d2; }
  input, select, button { font: inherit; padding: .45rem .6rem; border-radius: .4rem; border: 1px solid #3a4653; background: #0d1116; color: #e8edf2; }
  button { cursor: pointer; background: #1f6feb; border-color: #1f6feb; color: white; }
  button:hover { filter: brightness(1.1); }
  .kit { border: 1px solid #2a333d; border-radius: .75rem; padding: 1rem; background: #151b22; }
  .kit h2 { font-size: 1.05rem; margin: 0 0 .35rem; display: flex; justify-content: space-between; gap: .5rem; }
  .badge { font-size: .75rem; padding: .15rem .45rem; border-radius: 999px; }
  .online { background: #173f2a; color: #7ee2a8; }
  .offline { background: #4a2020; color: #ffb4b4; }
  .meta, .ir { color: #93a4b4; font-size: .8rem; margin: .2rem 0; }
  .ir.warn { color: #ffb4b4; }
  .ir.low { color: #f0c674; }
  .warning { color: #f0c674; }
  .state { margin: .65rem 0; font-size: .9rem; }
  .controls { display: flex; flex-wrap: wrap; gap: .4rem; margin-top: .75rem; }
  .controls input.temp { width: 5.5rem; }
  .modal { position: fixed; inset: 0; z-index: 20; display: flex; align-items: center; justify-content: center; padding: 1rem; background: rgba(0, 0, 0, .65); }
  .modal[hidden] { display: none; }
  .modal-card { width: min(760px, 100%); max-height: 90vh; overflow: auto; padding: 1rem 1.25rem; border: 1px solid #2a333d; border-radius: .75rem; background: #151b22; }
  .modal-head { display: flex; align-items: center; justify-content: space-between; gap: 1rem; }
  .modal h2 { margin: 0; font-size: 1.1rem; }
  .modal h3 { margin: 1rem 0 .35rem; font-size: .95rem; }
  .modal ol { margin: .3rem 0 .6rem 1.2rem; padding: 0; }
  .modal li { margin: .25rem 0; }
  #logs-body { max-height: 60vh; overflow: auto; margin-top: .5rem; }
  table.logs { width: 100%; border-collapse: collapse; font-size: .8rem; }
  table.logs th, table.logs td { padding: .25rem .4rem; border-bottom: 1px solid #2a333d; text-align: left; vertical-align: top; }
  table.logs .log-text { white-space: pre-wrap; font-family: monospace; }
  .setup-actions { display: flex; flex-wrap: wrap; gap: .4rem; align-items: end; margin: .5rem 0; }
  .setup-actions label { display: flex; flex-direction: column; gap: .2rem; font-size: .8rem; color: #b9c6d2; }
  .setup-actions input[type=number] { width: 6rem; }
  #setup-state, #setup-log { white-space: pre-wrap; }
</style>
</head>
<body>
<header>
  <h1>intel_sensor_kit</h1>
  <span id="status">loading…</span>
  <span id="auto-refresh-note">auto-refresh 60 s</span>
</header>

<section class="auth">
  <label for="token">API token</label>
  <input id="token" type="password" autocomplete="current-password" placeholder="test-token">
  <button id="save">Save token</button>
  <button id="refresh">Refresh</button>
</section>

<main id="kits"></main>

<div id="setup" class="modal" hidden>
  <div class="modal-card" role="dialog" aria-modal="true" aria-labelledby="setup-title">
    <div class="modal-head">
      <h2 id="setup-title">IR unit setup</h2>
      <button id="setup-close" type="button">Close</button>
    </div>
    <p id="setup-state" class="note"></p>

    <section>
      <h3>1. Bind or resync the IR unit</h3>
      <ol>
        <li>After charging, reinsert all three cells and <b>short-press</b> the IR unit button.</li>
        <li>If it is still not recognized: remove one cell, press the IR unit link button,
          hold the base link button for about 5 seconds until the base LED turns red,
          then reinsert the cell.</li>
        <li>Use <b>Refresh IR status</b> until RSSI and battery appear.</li>
      </ol>
      <p class="note">A <b>long press</b> factory-resets the IR unit and requires re-binding and
        codec setup. Only use it intentionally.</p>
      <button id="setup-query-ir" type="button">Refresh IR status</button>
    </section>

    <section>
      <h3>2. Learn the codec and position the IR unit</h3>
      <ol>
        <li>Enter learning mode.</li>
        <li>Point the original remote at the IR unit and press POWER twice.</li>
        <li>Use the beep test and move the IR unit until the air conditioner beeps on each
          emission; that is the mounting position.</li>
      </ol>
      <p class="warning"><b>Do not use the remote for normal control while learning mode is
        active.</b> Only press POWER twice when prompted; other button presses can be captured
        as codec input or change the AC. Leave learning mode before normal use.</p>
      <div class="setup-actions">
        <button type="button" data-setup="learn-on">Enter learning mode</button>
        <button type="button" data-setup="learn-off">Leave learning mode</button>
        <button id="setup-beep" type="button">Beep once</button>
        <button id="setup-beep-toggle" type="button">Start beep every 3 s</button>
      </div>
      <p>Detected codec: <b id="setup-codec">—</b></p>
    </section>

    <section>
      <h3>3. Store the configuration</h3>
      <div class="setup-actions">
        <label>Codec <input id="setup-codec-input" type="number" min="0" max="255"></label>
        <label>Sensor
          <select id="setup-sensor">
            <option value="0">0 — none / non-toggle</option>
            <option value="1">1 — consumption outlet</option>
            <option value="2">2 — vibration (IR on AC)</option>
          </select>
        </label>
        <button id="setup-set-codec" type="button">Set codec</button>
        <button id="setup-calibrate" type="button">Calibrate and store</button>
      </div>
      <p class="note">For the vibration sensor: attach the IR unit, turn the AC off, let it stop
        completely, then calibrate. Leave learning mode when finished.</p>
    </section>

    <p id="setup-log" class="note" aria-live="polite"></p>
  </div>
</div>

<div id="logs" class="modal" hidden>
  <div class="modal-card" role="dialog" aria-modal="true" aria-labelledby="logs-title">
    <div class="modal-head">
      <h2 id="logs-title">Cloud logs</h2>
      <button id="logs-close" type="button">Close</button>
    </div>
    <p class="note">Plaintext UDP 20911 telemetry received from the base. The sender is
      identified by the packet source MAC; the source IP is a fallback.</p>
    <div class="setup-actions">
      <button id="logs-refresh" type="button">Refresh</button>
      <span id="logs-state" class="note" aria-live="polite"></span>
    </div>
    <div id="logs-body"></div>
  </div>
</div>

<script>
const TOKEN_KEY = 'intel_sensor_kit_token';
let token = localStorage.getItem(TOKEN_KEY) || '';
let stream = null;
let lastKits = [];
let setupKitName = null;
let logsKitName = null;
let beepTimer = null;

const statusEl = document.getElementById('status');
const kitsEl = document.getElementById('kits');
const tokenEl = document.getElementById('token');

function setStatus(text) { statusEl.textContent = text; }

function esc(value) {
  return String(value).replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[ch]));
}

function num(value) {
  return value === null || value === undefined ? '—' : Number(value).toFixed(1);
}

function irHtml(ir) {
  if (!ir) return '<div class="ir">IR: not available</div>';
  const age = ir.age_seconds === null || ir.age_seconds === undefined
    ? ''
    : ` · updated ${Math.round(ir.age_seconds)}s ago`;
  if (ir.present === false) {
    return `<div class="ir warn">IR unit: offline or battery missing${age}</div>`;
  }
  if (ir.low_battery) {
    return `<div class="ir low">IR unit: battery low (${esc(ir.battery)} mV)${age}</div>`;
  }
  return `<div class="ir">IR: rssi ${esc(ir.rssi)} · battery ${esc(ir.battery)} mV${age}</div>`;
}

function authHeaders(extra) {
  const headers = Object.assign({}, extra || {});
  if (token) headers['Authorization'] = 'Bearer ' + token;
  return headers;
}

async function load(reconnect) {
  if (!token) {
    setStatus('save a token to connect');
    kitsEl.innerHTML = '';
    return;
  }
  setStatus('loading…');
  try {
    const response = await fetch('/kits', { headers: authHeaders() });
    if (response.status === 401) {
      setStatus('unauthorized — check the token');
      kitsEl.innerHTML = '';
      return;
    }
    if (!response.ok) {
      setStatus('HTTP ' + response.status);
      return;
    }
    const data = await response.json();
    render(data.kits || []);
    setStatus('connected');
    if (reconnect !== false) connectStream();
  } catch (err) {
    setStatus('error: ' + err);
  }
}

function kitCard(kit) {
  const status = kit.status || {};
  const ir = kit.ir;
  const target = status.target_temperature === undefined ? 24 : status.target_temperature;
  const mode = status.mode || 'off';
  const fan = status.fan || 'medium';
  const modes = ['off', 'cool', 'heat', 'dry', 'fan', 'auto'];
  const fans = ['low', 'medium', 'high', 'auto'];

  return `<article class="kit" data-name="${esc(kit.name)}">
    <h2><span>${esc(kit.name)}</span>
      <span class="badge ${kit.online ? 'online' : 'offline'}">${kit.online ? 'online' : 'offline'}</span>
    </h2>
    <div class="meta">${esc(kit.host)} · ${esc(kit.mac)}</div>
    <div class="state">
      mode <b>${esc(mode)}</b> · fan <b>${esc(fan)}</b><br>
      measured <b>${num(status.measured_temperature)}</b> °C · target <b>${num(status.target_temperature)}</b> °C
    </div>
    <div class="ir">${irHtml(ir)}</div>
    <div class="controls">
      <button data-action="on">On</button>
      <button data-action="off">Off</button>
      <select class="mode">${modes.map((m) => `<option${m === mode ? ' selected' : ''}>${m}</option>`).join('')}</select>
      <input class="temp" type="number" min="16" max="30" step="0.5" value="${esc(target)}">
      <select class="fan">${fans.map((f) => `<option${f === fan ? ' selected' : ''}>${f}</option>`).join('')}</select>
      <button data-action="apply">Apply</button>
      <button data-action="resync">Resync</button>
      <button data-action="report">Report</button>
      <button data-action="logs">Logs</button>
      <button data-action="setup">Setup</button>
    </div>
  </article>`;
}

function render(kits) {
  lastKits = kits;
  if (setupKitName) renderSetup();
  if (!kits.length) {
    kitsEl.innerHTML = '<p>No kits configured.</p>';
    return;
  }
  kitsEl.innerHTML = kits.map(kitCard).join('');
}

async function command(kit, action, payload) {
  try {
    const response = await fetch('/kits/' + encodeURIComponent(kit) + '/' + action, {
      method: 'POST',
      headers: authHeaders({ 'Content-Type': 'application/json' }),
      body: payload === undefined ? undefined : JSON.stringify(payload),
    });
    if (!response.ok) {
      setStatus('command failed: HTTP ' + response.status);
      return;
    }
    await load(false);
  } catch (err) {
    setStatus('command error: ' + err);
  }
}

kitsEl.addEventListener('click', (event) => {
  const button = event.target.closest('button[data-action]');
  if (!button) return;
  const card = button.closest('.kit');
  if (!card) return;
  const name = card.dataset.name;
  const action = button.dataset.action;

  if (action === 'on' || action === 'off') {
    command(name, action);
    return;
  }
  if (action === 'resync') {
    setStatus('resync sent to ' + name);
    command(name, 'resync');
    return;
  }
  if (action === 'report') {
    if (!token) {
      setStatus('save a token first');
      return;
    }
    window.open(
      '/kits/' + encodeURIComponent(name) + '/report?token=' + encodeURIComponent(token),
      '_blank'
    );
    return;
  }
  if (action === 'setup') {
    openSetup(name);
    return;
  }
  if (action === 'logs') {
    openLogs(name);
    return;
  }
  if (action === 'apply') {
    const mode = card.querySelector('.mode').value;
    const fan = card.querySelector('.fan').value;
    const temperature = Number(card.querySelector('.temp').value);
    command(name, 'mode', { mode, fan, temperature });
  }
});

async function openLogs(name) {
  logsKitName = name;
  document.getElementById('logs-title').textContent = 'Cloud logs — ' + name;
  document.getElementById('logs').hidden = false;
  await refreshLogs();
}

function closeLogs() {
  logsKitName = null;
  document.getElementById('logs').hidden = true;
}

async function refreshLogs() {
  if (!logsKitName) return;
  const state = document.getElementById('logs-state');
  state.textContent = 'loading…';
  try {
    const response = await fetch(
      '/kits/' + encodeURIComponent(logsKitName) + '/logs?limit=200',
      { headers: authHeaders() }
    );
    if (response.status === 401) {
      state.textContent = 'unauthorized — check the token';
      return;
    }
    if (!response.ok) {
      state.textContent = 'HTTP ' + response.status;
      return;
    }
    const data = await response.json();
    const logs = data.logs || [];
    renderLogs(logs);
    state.textContent = logs.length + ' entries';
  } catch (err) {
    state.textContent = 'error: ' + err;
  }
}

function renderLogs(logs) {
  const body = document.getElementById('logs-body');
  if (!logs.length) {
    body.innerHTML = '<p class="note">No cloud logs yet.</p>';
    return;
  }
  body.innerHTML = '<table class="logs"><thead><tr>' +
    '<th>Time</th><th>Kind</th><th>Source</th><th>Text</th>' +
    '</tr></thead><tbody>' +
    logs.map((log) => {
      const time = new Date(log.timestamp * 1000).toLocaleString();
      const source = esc(log.source_ip || '') +
        (log.source_mac ? ' · ' + esc(log.source_mac) : '');
      const text = log.text
        ? esc(log.text)
        : 'cmd ' + esc(log.command) +
          (log.subcommand === null || log.subcommand === undefined
            ? ''
            : '/' + esc(log.subcommand));
      return `<tr><td>${esc(time)}</td><td>${esc(log.kind)}</td>` +
        `<td>${source}</td><td class="log-text">${text}</td></tr>`;
    }).join('') +
    '</tbody></table>';
}

function findKit(name) {
  return lastKits.find((kit) => kit.name === name);
}

function setupLog(text) {
  const log = document.getElementById('setup-log');
  if (log) log.textContent = text;
}

function renderSetup() {
  if (!setupKitName) return;
  const kit = findKit(setupKitName);
  const state = document.getElementById('setup-state');
  const codec = document.getElementById('setup-codec');
  if (!state || !codec) return;
  if (!kit) {
    state.textContent = 'This kit is no longer available.';
    return;
  }
  const ir = kit.ir;
  const parts = [];
  if (!ir) {
    parts.push('IR: no status yet');
  } else if (!ir.present) {
    parts.push('IR: offline, battery missing, or not recognized');
  } else {
    parts.push('IR: RSSI ' + ir.rssi + ', battery ' + ir.battery + ' mV' +
      (ir.low_battery ? ' (LOW)' : ''));
  }
  parts.push('learning mode: ' + (kit.learn_mode ? 'on' : 'off'));
  parts.push('detected codec: ' + (kit.detected_codec === null ||
    kit.detected_codec === undefined ? '—' : kit.detected_codec));
  if (kit.configured_codec !== null && kit.configured_codec !== undefined) {
    parts.push('stored: codec ' + kit.configured_codec +
      ', sensor ' + kit.configured_sensor);
  }
  state.textContent = parts.join(' · ');
  codec.textContent = (kit.detected_codec === null ||
    kit.detected_codec === undefined) ? '—' : String(kit.detected_codec);
}

function openSetup(name) {
  stopBeeps();
  setupKitName = name;
  const title = document.getElementById('setup-title');
  if (title) title.textContent = name + ' — IR unit setup';
  const kit = findKit(name);
  const codecInput = document.getElementById('setup-codec-input');
  const sensorInput = document.getElementById('setup-sensor');
  if (codecInput) {
    const value = kit ? (kit.detected_codec ?? kit.configured_codec) : null;
    codecInput.value = (value === null || value === undefined) ? '' : String(value);
  }
  if (sensorInput) {
    const sensor = kit ? kit.configured_sensor : null;
    sensorInput.value = (sensor === null || sensor === undefined) ? '0' : String(sensor);
  }
  document.getElementById('setup').hidden = false;
  setupLog('');
  renderSetup();
  setupCommand('ir/query', undefined, 'IR status query');
}

function closeSetup() {
  setupKitName = null;
  stopBeeps();
  document.getElementById('setup').hidden = true;
}

async function postSetup(action, payload) {
  const headers = payload === undefined
    ? authHeaders()
    : authHeaders({ 'Content-Type': 'application/json' });
  const response = await fetch(
    '/kits/' + encodeURIComponent(setupKitName) + '/' + action,
    {
      method: 'POST',
      headers,
      body: payload === undefined ? undefined : JSON.stringify(payload),
    }
  );
  if (!response.ok) {
    const text = await response.text();
    throw new Error('HTTP ' + response.status + (text ? ': ' + text : ''));
  }
}

async function setupCommand(action, payload, label) {
  if (!setupKitName) return;
  setupLog('Sending ' + label + '…');
  try {
    await postSetup(action, payload);
    setupLog(label + ' sent');
    await load(false);
    renderSetup();
  } catch (err) {
    setupLog('Error: ' + err.message);
  }
}

async function beepOnce() {
  if (!setupKitName) return;
  try {
    await postSetup('beep');
    setupLog('beep sent');
  } catch (err) {
    setupLog('Beep error: ' + err.message);
  }
}

function stopBeeps() {
  if (beepTimer) {
    clearInterval(beepTimer);
    beepTimer = null;
  }
  const button = document.getElementById('setup-beep-toggle');
  if (button) button.textContent = 'Start beep every 3 s';
}

function toggleBeeps() {
  const button = document.getElementById('setup-beep-toggle');
  if (beepTimer) {
    stopBeeps();
    setupLog('beep loop stopped');
    return;
  }
  beepOnce();
  beepTimer = setInterval(beepOnce, 3000);
  if (button) button.textContent = 'Stop beeps';
  setupLog('beep loop started (every 3 s)');
}

function applyCodec() {
  const codecInput = document.getElementById('setup-codec-input');
  const sensorInput = document.getElementById('setup-sensor');
  const codec = Number(codecInput.value);
  const sensor = Number(sensorInput.value);
  if (!Number.isInteger(codec) || codec < 0 || codec > 255) {
    setupLog('codec must be an integer between 0 and 255');
    return;
  }
  setupCommand('codec', { codec, sensor },
    'codec ' + codec + ' / sensor ' + sensor);
}

document.getElementById('setup-close').addEventListener('click', closeSetup);
document.getElementById('setup').addEventListener('click', (event) => {
  if (event.target.id === 'setup') closeSetup();
});
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && setupKitName) closeSetup();
  if (event.key === 'Escape' && logsKitName) closeLogs();
});
document.getElementById('setup').addEventListener('click', (event) => {
  const button = event.target.closest('button[data-setup]');
  if (!button) return;
  if (button.dataset.setup === 'learn-on') {
    setupCommand('learn', { enabled: true }, 'learning mode on');
  } else if (button.dataset.setup === 'learn-off') {
    setupCommand('learn', { enabled: false }, 'learning mode off');
  }
});
document.getElementById('setup-query-ir').addEventListener('click', () => {
  setupCommand('ir/query', undefined, 'IR status query');
});
document.getElementById('setup-beep').addEventListener('click', beepOnce);
document.getElementById('setup-beep-toggle').addEventListener('click', toggleBeeps);
document.getElementById('setup-set-codec').addEventListener('click', applyCodec);
document.getElementById('setup-calibrate').addEventListener('click', () => {
  setupCommand('calibrate', undefined, 'calibrate and store');
});
document.getElementById('logs-close').addEventListener('click', closeLogs);
document.getElementById('logs-refresh').addEventListener('click', refreshLogs);
document.getElementById('logs').addEventListener('click', (event) => {
  if (event.target.id === 'logs') closeLogs();
});

function connectStream() {
  if (stream) stream.close();
  if (!token) return;
  stream = new EventSource('/events?token=' + encodeURIComponent(token));
  stream.addEventListener('snapshot', autoRefresh);
  stream.addEventListener('update', autoRefresh);
  stream.onerror = () => setStatus('stream disconnected');
}

function autoRefresh() {
  if (!token || document.hidden) return;
  const active = document.activeElement;
  if (active && active.closest &&
      (active.closest('.kit') || active.closest('.auth'))) {
    return;
  }
  load(false);
}

document.getElementById('save').addEventListener('click', () => {
  token = tokenEl.value.trim();
  localStorage.setItem(TOKEN_KEY, token);
  load();
});

document.getElementById('refresh').addEventListener('click', () => load());

tokenEl.value = token;
load();
setInterval(autoRefresh, 60000);
</script>
</body>
</html>
"""
