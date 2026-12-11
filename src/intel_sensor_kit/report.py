"""Self-contained HTML history report with an inline SVG chart."""

from __future__ import annotations

import itertools
from datetime import datetime
from html import escape

from . import protocol
from .history import HistoryRecord, HistorySummary

MODE_LABELS = {
    protocol.MODE_OFF: "off",
    protocol.MODE_COOL: "cool",
    protocol.MODE_HEAT: "heat",
    protocol.MODE_DRY: "dry",
    protocol.MODE_FAN: "fan",
    protocol.MODE_AUTO: "auto",
}
FAN_LABELS = {
    protocol.FAN_LOW: "low",
    protocol.FAN_MEDIUM: "medium",
    protocol.FAN_HIGH: "high",
    protocol.FAN_AUTO: "auto",
}

REPORT_REFRESH_SCRIPT = """<script>
const REPORT_REFRESH_MS = 60000;
const ZOOM_MIN_DRAG_PX = 8;
const ZOOM_MIN_SPAN_SECONDS = 60;
let reportBody = document.getElementById('report-body');
const reportNote = document.getElementById('report-updated');
const reportForm = document.querySelector('form.toolbar');
const zoomOutButton = document.querySelector('[data-zoom-out]');
const rangeHistory = [];

function refreshReportUrl() {
  const url = new URL(window.location.href);
  const tokenInput = reportForm && reportForm.querySelector('input[name="token"]');
  if (tokenInput && tokenInput.value && !url.searchParams.has('token')) {
    url.searchParams.set('token', tokenInput.value);
  }
  return url.toString();
}

function reportUrlFor(from, to) {
  const url = new URL(refreshReportUrl());
  url.searchParams.set('from', String(Math.round(from)));
  url.searchParams.set('to', String(Math.round(to)));
  return url.toString();
}

function setReportNote(text) {
  if (reportNote) reportNote.textContent = text;
}

function pad(value) {
  return String(value).padStart(2, '0');
}

function localInputValue(epochSeconds) {
  const date = new Date(epochSeconds * 1000);
  return date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' +
    pad(date.getDate()) + 'T' + pad(date.getHours()) + ':' +
    pad(date.getMinutes());
}

function localTimeValue(epochSeconds) {
  const date = new Date(epochSeconds * 1000);
  return pad(date.getHours()) + ':' + pad(date.getMinutes());
}

function localDateTimeValue(epochSeconds) {
  const date = new Date(epochSeconds * 1000);
  return date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' +
    pad(date.getDate()) + ' ' + pad(date.getHours()) + ':' +
    pad(date.getMinutes()) + ':' + pad(date.getSeconds());
}

function timezoneLabel() {
  try {
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    const offset = -new Date().getTimezoneOffset();
    const sign = offset >= 0 ? '+' : '-';
    const hours = pad(Math.floor(Math.abs(offset) / 60));
    const minutes = pad(Math.abs(offset) % 60);
    const utc = 'UTC' + sign + hours + ':' + minutes;
    return zone ? ' (' + zone + ', ' + utc + ')' : ' (' + utc + ')';
  } catch (error) {
    return '';
  }
}

function syncRangeInputs(from, to) {
  if (!reportForm) return;
  reportForm.dataset.from = String(from);
  reportForm.dataset.to = String(to);
  const fromInput = reportForm.querySelector('input[name="from"]');
  const toInput = reportForm.querySelector('input[name="to"]');
  if (fromInput) fromInput.value = localInputValue(from);
  if (toInput) toInput.value = localInputValue(to);
}

function applyLocalTimes() {
  document.querySelectorAll('[data-epoch]').forEach((element) => {
    const epoch = Number(element.dataset.epoch);
    if (!Number.isFinite(epoch)) return;
    element.textContent = element.dataset.epochFormat === 'time'
      ? localTimeValue(epoch)
      : localDateTimeValue(epoch);
  });
  const zone = document.getElementById('report-timezone');
  if (zone) zone.textContent = timezoneLabel();
  if (reportForm) {
    const from = Number(reportForm.dataset.from);
    const to = Number(reportForm.dataset.to);
    if (Number.isFinite(from) && Number.isFinite(to)) {
      syncRangeInputs(from, to);
    }
  }
}

function updateZoomOut() {
  if (zoomOutButton) zoomOutButton.disabled = rangeHistory.length === 0;
}

function chartSvg() {
  return document.querySelector('.chart svg[data-from]');
}

function chartRange(svg) {
  return {
    from: Number(svg.dataset.from),
    to: Number(svg.dataset.to),
    first: Number(svg.dataset.first),
    last: Number(svg.dataset.last),
  };
}

async function loadReport(from, to, push = true) {
  if (!(to > from)) return;
  const svg = chartSvg();
  const previous = svg
    ? { from: Number(svg.dataset.from), to: Number(svg.dataset.to) }
    : null;
  if (push && previous) {
    rangeHistory.push(previous);
    if (rangeHistory.length > 50) rangeHistory.shift();
    updateZoomOut();
  }
  setReportNote('Loading ' + new Date(from * 1000).toLocaleString() + ' …');
  try {
    const url = reportUrlFor(from, to);
    const response = await fetch(url, { cache: 'no-store' });
    if (!response.ok) throw new Error('HTTP ' + response.status);
    const text = await response.text();
    const doc = new DOMParser().parseFromString(text, 'text/html');
    const fresh = doc.getElementById('report-body');
    if (!fresh) throw new Error('missing report body');
    reportBody.replaceWith(fresh);
    reportBody = fresh;
    history.replaceState({ from: from, to: to }, '', url);
    syncRangeInputs(from, to);
    applyLocalTimes();
    initChartZoom();
    updateZoomOut();
    setReportNote('Updated ' + new Date().toLocaleTimeString() + ' · drag to zoom');
  } catch (error) {
    if (push && previous) rangeHistory.pop();
    if (!push && previous) rangeHistory.push(previous);
    updateZoomOut();
    setReportNote('Could not load that range; keeping the current view.');
  }
}

function zoomOut() {
  const previous = rangeHistory.pop();
  if (!previous) return;
  updateZoomOut();
  loadReport(previous.from, previous.to, false);
}

function initChartZoom() {
  const svg = chartSvg();
  if (!svg || svg.dataset.zoomReady === '1') return;
  svg.dataset.zoomReady = '1';

  const plotLeft = Number(svg.dataset.plotLeft);
  const plotTop = Number(svg.dataset.plotTop);
  const plotWidth = Number(svg.dataset.plotWidth);
  const plotHeight = Number(svg.dataset.plotHeight);
  const range = chartRange(svg);
  if (!(range.to > range.from) || !(plotWidth > 0)) return;

  const namespace = 'http://www.w3.org/2000/svg';
  const selection = document.createElementNS(namespace, 'rect');
  selection.setAttribute('class', 'zoom-selection');
  selection.setAttribute('x', String(plotLeft));
  selection.setAttribute('y', String(plotTop));
  selection.setAttribute('width', '0');
  selection.setAttribute('height', String(plotHeight));
  selection.setAttribute('fill', '#1f6feb');
  selection.setAttribute('fill-opacity', '0.12');
  selection.setAttribute('stroke', '#1f6feb');
  selection.setAttribute('stroke-dasharray', '5 3');
  selection.setAttribute('pointer-events', 'none');
  selection.style.display = 'none';
  svg.appendChild(selection);

  let dragStart = null;

  function viewX(event) {
    const rect = svg.getBoundingClientRect();
    if (!rect.width) return plotLeft;
    const viewWidth = svg.viewBox.baseVal.width || rect.width;
    const x = (event.clientX - rect.left) * viewWidth / rect.width;
    return Math.min(plotLeft + plotWidth, Math.max(plotLeft, x));
  }

  function showSelection(currentX) {
    const left = Math.min(dragStart, currentX);
    selection.setAttribute('x', String(left));
    selection.setAttribute('width', String(Math.abs(currentX - dragStart)));
    selection.style.display = '';
  }

  svg.addEventListener('pointerdown', (event) => {
    if (event.button !== 0 || !event.isPrimary) return;
    dragStart = viewX(event);
    showSelection(dragStart);
    svg.setPointerCapture(event.pointerId);
    event.preventDefault();
  });

  svg.addEventListener('pointermove', (event) => {
    if (dragStart === null) return;
    showSelection(viewX(event));
    event.preventDefault();
  });

  function finishDrag(event) {
    if (dragStart === null) return;
    const dragEnd = viewX(event);
    const left = Math.min(dragStart, dragEnd);
    const right = Math.max(dragStart, dragEnd);
    dragStart = null;
    selection.style.display = 'none';
    if (svg.hasPointerCapture && svg.hasPointerCapture(event.pointerId)) {
      svg.releasePointerCapture(event.pointerId);
    }
    if (right - left < ZOOM_MIN_DRAG_PX) return;
    const span = range.to - range.from;
    let from = range.from + (left - plotLeft) / plotWidth * span;
    let to = range.from + (right - plotLeft) / plotWidth * span;
    if (to - from < ZOOM_MIN_SPAN_SECONDS) {
      const middle = (from + to) / 2;
      from = middle - ZOOM_MIN_SPAN_SECONDS / 2;
      to = middle + ZOOM_MIN_SPAN_SECONDS / 2;
    }
    loadReport(from, to);
  }

  function cancelDrag(event) {
    if (dragStart === null) return;
    dragStart = null;
    selection.style.display = 'none';
    if (svg.hasPointerCapture && svg.hasPointerCapture(event.pointerId)) {
      svg.releasePointerCapture(event.pointerId);
    }
  }

  svg.addEventListener('pointerup', finishDrag);
  svg.addEventListener('pointercancel', cancelDrag);
}

function applyQuickRange(span) {
  const svg = chartSvg();
  if (!svg) return;
  const range = chartRange(svg);
  let from;
  let to;
  if (span === 'all') {
    from = range.first;
    to = range.last;
  } else {
    to = range.last;
    from = to - Number(span);
  }
  if (to <= from) {
    to = from + ZOOM_MIN_SPAN_SECONDS;
  }
  loadReport(from, to);
}

document.querySelectorAll('[data-range]').forEach((button) => {
  button.addEventListener('click', () => applyQuickRange(button.dataset.range));
});

if (zoomOutButton) {
  zoomOutButton.addEventListener('click', zoomOut);
}

async function refreshReport() {
  if (document.hidden || !reportBody) return;
  try {
    const response = await fetch(refreshReportUrl(), { cache: 'no-store' });
    if (!response.ok) throw new Error('HTTP ' + response.status);
    const text = await response.text();
    const doc = new DOMParser().parseFromString(text, 'text/html');
    const fresh = doc.getElementById('report-body');
    if (!fresh) throw new Error('missing report body');
    reportBody.replaceWith(fresh);
    reportBody = fresh;
    applyLocalTimes();
    initChartZoom();
    setReportNote('Updated ' + new Date().toLocaleTimeString() +
      ' · auto-refresh every 60 s');
  } catch (error) {
    setReportNote('Auto-refresh failed; retrying…');
  }
}

function inputEpoch(input) {
  if (!input || !input.value) return null;
  const parsed = new Date(input.value);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed.getTime() / 1000;
}

if (reportForm) {
  reportForm.addEventListener('submit', () => {
    const fromInput = reportForm.querySelector('input[name="from"]');
    const toInput = reportForm.querySelector('input[name="to"]');
    const from = inputEpoch(fromInput);
    const to = inputEpoch(toInput);
    if (from === null || to === null) return;
    fromInput.disabled = true;
    toInput.disabled = true;
    for (const [name, value] of [['from', from], ['to', to]]) {
      const hidden = document.createElement('input');
      hidden.type = 'hidden';
      hidden.name = name;
      hidden.value = String(value);
      reportForm.appendChild(hidden);
    }
  });
}

applyLocalTimes();
initChartZoom();
updateZoomOut();
setReportNote('Updated ' + new Date().toLocaleTimeString() +
  ' · auto-refresh every 60 s');
setInterval(refreshReport, REPORT_REFRESH_MS);
</script>"""


def format_duration(seconds: float) -> str:
    """Format a duration as M:SS or H:MM:SS."""
    total = max(0, round(seconds))
    if total >= 3600:
        hours, remainder = divmod(total, 3600)
        minutes, remaining = divmod(remainder, 60)
        return f"{hours}:{minutes:02d}:{remaining:02d}"
    minutes, remaining = divmod(total, 60)
    return f"{minutes}:{remaining:02d}"


def _format_summary_duration(seconds: float) -> str:
    text = format_duration(seconds)
    parts = text.split(":")
    if len(parts) == 2:
        return f"{int(parts[0]):02d}:{parts[1]}"
    return text


def _format_timestamp(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")


def _format_input_timestamp(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%dT%H:%M")


def _temp(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f}"


def _mode_label(mode: int) -> str:
    return MODE_LABELS.get(mode, f"unknown({mode})")


def _fan_label(fan: int) -> str:
    return FAN_LABELS.get(fan, f"unknown({fan})")


def _chart_zoom_attrs(
    start: float,
    end: float,
    first: float,
    last: float,
    left: int,
    top: int,
    plot_width: int,
    plot_height: int,
) -> str:
    """Embed the rendered range and plot geometry for client-side zooming."""
    return (
        f'data-from="{start:.3f}" data-to="{end:.3f}" '
        f'data-first="{first:.3f}" data-last="{last:.3f}" '
        f'data-plot-left="{left}" data-plot-top="{top}" '
        f'data-plot-width="{plot_width}" '
        f'data-plot-height="{plot_height}"'
    )


def _chart_svg(rows: list[HistoryRecord], from_ts: float, to_ts: float) -> str:
    width = 960
    height = 320
    left = 70
    right = 30
    top = 20
    bottom = 50
    plot_width = width - left - right
    plot_height = height - top - bottom

    if not rows:
        zoom_attrs = _chart_zoom_attrs(
            from_ts,
            to_ts,
            from_ts,
            to_ts,
            left,
            top,
            plot_width,
            plot_height,
        )
        return (
            f'<svg viewBox="0 0 {width} {height}" {zoom_attrs} role="img" '
            f'aria-label="No data">'
            f'<rect x="{left}" y="{top}" width="{plot_width}" '
            f'height="{plot_height}" fill="#fbfdff" stroke="#c9d3df"/>'
            f'<text x="{width / 2}" y="{height / 2}" text-anchor="middle" '
            f'font-size="18" fill="#5b6b7a">No data in this range</text>'
            f"</svg>"
        )

    start = from_ts
    end = to_ts
    if end <= start:
        start = rows[0].timestamp
        end = rows[-1].timestamp
    if end <= start:
        end = start + 1.0

    zoom_attrs = _chart_zoom_attrs(
        start,
        end,
        rows[0].timestamp,
        rows[-1].timestamp,
        left,
        top,
        plot_width,
        plot_height,
    )

    values = [
        row.measured_temperature for row in rows
    ] + [row.target_temperature for row in rows]
    low = min(values)
    high = max(values)
    if high - low < 1.0:
        low -= 1.0
        high += 1.0
    low -= 1.0
    high += 1.0

    def x(timestamp: float) -> float:
        return left + (timestamp - start) / (end - start) * plot_width

    def y(value: float) -> float:
        return top + (high - value) / (high - low) * plot_height

    parts = [
        (
            f'<svg viewBox="0 0 {width} {height}" {zoom_attrs} role="img" '
            f'aria-label="Measured and target temperature">'
        ),
        (
            f'<rect x="{left}" y="{top}" width="{plot_width}" '
            f'height="{plot_height}" fill="#fbfdff" stroke="#c9d3df"/>'
        ),
    ]

    for current, following in itertools.pairwise(rows):
        if following.timestamp <= current.timestamp:
            continue
        x1 = x(current.timestamp)
        x2 = x(following.timestamp)
        fill = "#e7ebf0" if current.mode == protocol.MODE_OFF else "#e1f4e8"
        parts.append(
            f'<rect x="{x1:.1f}" y="{top}" width="{max(0.0, x2 - x1):.1f}" '
            f'height="{plot_height}" fill="{fill}"/>'
        )

    for index in range(5):
        value = low + (high - low) * index / 4
        py = y(value)
        parts.append(
            f'<line x1="{left}" y1="{py:.1f}" x2="{left + plot_width}" '
            f'y2="{py:.1f}" stroke="#e3e8ee"/>'
        )
        parts.append(
            f'<text x="{left - 8}" y="{py + 4:.1f}" text-anchor="end" '
            f'font-size="11" fill="#5b6b7a">{value:.1f}</text>'
        )

    for attribute, color in (
        ("measured_temperature", "#e67e22"),
        ("target_temperature", "#2f6feb"),
    ):
        points = " ".join(
            f"{x(row.timestamp):.1f},{y(getattr(row, attribute)):.1f}"
            for row in rows
        )
        parts.append(
            f'<polyline points="{points}" fill="none" stroke="{color}" '
            f'stroke-width="2.5"/>'
        )
        for row in rows:
            parts.append(
                f'<circle cx="{x(row.timestamp):.1f}" '
                f'cy="{y(getattr(row, attribute)):.1f}" r="2.5" '
                f'fill="{color}"/>'
            )

    for timestamp in (start, (start + end) / 2, end):
        parts.append(
            f'<text x="{x(timestamp):.1f}" y="{height - 18}" '
            f'text-anchor="middle" font-size="11" fill="#5b6b7a" '
            f'data-epoch="{timestamp:.3f}" data-epoch-format="time">'
            f'{datetime.fromtimestamp(timestamp).strftime("%H:%M")}</text>'
        )

    parts.append(
        f'<text x="{left}" y="14" font-size="12" fill="#e67e22">Measured</text>'
    )
    parts.append(
        f'<text x="{left + 90}" y="14" font-size="12" fill="#2f6feb">Target</text>'
    )
    parts.append("</svg>")
    return "".join(parts)


def render_report(
    kit_name: str,
    rows: list[HistoryRecord],
    summary: HistorySummary,
    from_ts: float,
    to_ts: float,
    *,
    token: str | None = None,
) -> str:
    """Render a standalone HTML report."""
    title = escape(kit_name)
    token_input = ""
    if token is not None:
        token_input = (
            f'<input type="hidden" name="token" value="{escape(token, quote=True)}">'
        )

    mode_summary = ", ".join(
        f"{_mode_label(mode)}: {count}"
        for mode, count in sorted(summary.mode_counts.items())
    ) or "—"

    table_rows = []
    for row in reversed(rows[-200:]):
        table_rows.append(
            "<tr>"
            f"<td data-epoch=\"{row.timestamp:.3f}\">"
            f"{_format_timestamp(row.timestamp)}</td>"
            f"<td>{escape(_mode_label(row.mode))}</td>"
            f"<td>{escape(_fan_label(row.fan))}</td>"
            f"<td>{row.measured_temperature:.1f}</td>"
            f"<td>{row.target_temperature:.1f}</td>"
            f"<td>{'yes' if row.online else 'no'}</td>"
            "</tr>"
        )
    table = ""
    if table_rows:
        table = (
            "<h2>Samples (newest first)</h2>"
            "<table><thead><tr><th>Time</th><th>Mode</th><th>Fan</th>"
            "<th>Measured °C</th><th>Target °C</th><th>Online</th></tr></thead>"
            f"<tbody>{''.join(table_rows)}</tbody></table>"
        )
        if len(rows) > 200:
            table += (
                f"<p class=\"note\">Showing the newest 200 of {len(rows)} "
                "samples.</p>"
            )

    chart = _chart_svg(rows, from_ts, to_ts)

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} temperature report</title>
<style>
  :root {{ color-scheme: light; }}
  body {{ font-family: system-ui, sans-serif; margin: 0; background: #f4f7fa; color: #1f2a36; }}
  header {{ background: #ffffff; border-bottom: 1px solid #dbe3ec; padding: 1rem 1.5rem; }}
  h1 {{ margin: 0; font-size: 1.35rem; }}
  h2 {{ margin: 1.5rem 0 .6rem; font-size: 1.05rem; }}
  main {{ max-width: 1040px; margin: 0 auto; padding: 1rem 1.5rem 3rem; }}
  .toolbar {{ display: flex; flex-wrap: wrap; gap: .6rem; align-items: end; margin: 1rem 0; }}
  .toolbar label {{ display: flex; flex-direction: column; gap: .2rem; font-size: .8rem; color: #5b6b7a; }}
  input, button {{ font: inherit; padding: .42rem .55rem; border: 1px solid #b9c6d4; border-radius: .4rem; background: white; }}
  button {{ cursor: pointer; background: #1f6feb; border-color: #1f6feb; color: white; }}
  .summary {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: .7rem; margin: 1rem 0; }}
  .summary div {{ background: white; border: 1px solid #dbe3ec; border-radius: .6rem; padding: .7rem .8rem; }}
  .summary span {{ display: block; color: #5b6b7a; font-size: .78rem; }}
  .summary b {{ display: block; margin-top: .2rem; font-size: 1.05rem; }}
  .chart {{ background: white; border: 1px solid #dbe3ec; border-radius: .6rem; padding: .5rem; overflow-x: auto; }}
  .chart svg {{ touch-action: pan-y; cursor: crosshair; }}
  .zoom {{ display: flex; flex-wrap: wrap; gap: .4rem; align-items: center; }}
  .zoom button {{ background: white; color: #1f6feb; }}
  .zoom button:disabled {{ color: #9aa8b6; border-color: #d5dee8; cursor: default; }}
  table {{ width: 100%; border-collapse: collapse; background: white; font-size: .85rem; }}
  th, td {{ text-align: left; padding: .4rem .55rem; border-bottom: 1px solid #e5ebf2; }}
  th {{ color: #5b6b7a; font-weight: 600; }}
  .note {{ color: #5b6b7a; font-size: .8rem; }}
  footer {{ margin-top: 2rem; color: #8a9aaa; font-size: .78rem; }}
</style>
</head>
<body>
<header><h1>{title} temperature report</h1></header>
<main>
  <form class="toolbar" method="get" action="/kits/{escape(kit_name, quote=True)}/report" data-from="{from_ts:.3f}" data-to="{to_ts:.3f}">
    {token_input}
    <label>From <input type="datetime-local" name="from" value="{_format_input_timestamp(from_ts)}"></label>
    <label>To <input type="datetime-local" name="to" value="{_format_input_timestamp(to_ts)}"></label>
    <button type="submit">Update report</button>
    <div class="zoom" role="group" aria-label="Chart zoom">
      <button type="button" data-range="3600">1 h</button>
      <button type="button" data-range="21600">6 h</button>
      <button type="button" data-range="86400">24 h</button>
      <button type="button" data-range="all">All</button>
      <button type="button" data-zoom-out disabled>Zoom out</button>
    </div>
  </form>
  <p class="note">Times use your browser's timezone<span id="report-timezone"></span>. Drag across the chart to zoom the time range. Zoom out restores the previous range.</p>
  <p class="note" id="report-updated" aria-live="polite">Auto-refresh every 60 s</p>

  <div id="report-body">
    <div class="summary">
      <div><span>Samples</span><b>{summary.count}</b></div>
      <div><span>Measured min / avg / max</span><b>{_temp(summary.min_measured)} / {_temp(summary.avg_measured)} / {_temp(summary.max_measured)} °C</b></div>
      <div><span>Target min / avg / max</span><b>{_temp(summary.min_target)} / {_temp(summary.avg_target)} / {_temp(summary.max_target)} °C</b></div>
      <div><span>On time</span><b>{_format_summary_duration(summary.on_seconds)}</b></div>
      <div><span>Off time</span><b>{_format_summary_duration(summary.off_seconds)}</b></div>
      <div><span>Modes</span><b>{escape(mode_summary)}</b></div>
    </div>

    <div class="chart">{chart}</div>
    {table}
  </div>
  <footer>Generated locally by intel_sensor_kit. Temperature history is stored on the home agent.</footer>
</main>
{REPORT_REFRESH_SCRIPT}
</body>
</html>
"""
