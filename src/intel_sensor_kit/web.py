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
  .state { margin: .65rem 0; font-size: .9rem; }
  .controls { display: flex; flex-wrap: wrap; gap: .4rem; margin-top: .75rem; }
  .controls input.temp { width: 5.5rem; }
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

<script>
const TOKEN_KEY = 'intel_sensor_kit_token';
let token = localStorage.getItem(TOKEN_KEY) || '';
let stream = null;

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
      <button data-action="report">Report</button>
    </div>
  </article>`;
}

function render(kits) {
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
  if (action === 'apply') {
    const mode = card.querySelector('.mode').value;
    const fan = card.querySelector('.fan').value;
    const temperature = Number(card.querySelector('.temp').value);
    command(name, 'mode', { mode, fan, temperature });
  }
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
