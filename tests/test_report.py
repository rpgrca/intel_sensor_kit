"""Unit tests for the self-contained HTML history report."""

from __future__ import annotations

import unittest

from intel_sensor_kit import protocol
from intel_sensor_kit.history import HistoryRecord, HistorySummary
from intel_sensor_kit.report import format_duration, render_report

ROWS = [
    HistoryRecord(
        timestamp=0.0,
        kit="office",
        online=True,
        mode=protocol.MODE_COOL,
        fan=protocol.FAN_MEDIUM,
        flags=0,
        measured_temperature=20.0,
        target_temperature=22.0,
        timer_on_minutes=0,
        timer_off_minutes=0,
    ),
    HistoryRecord(
        timestamp=60.0,
        kit="office",
        online=True,
        mode=protocol.MODE_OFF,
        fan=protocol.FAN_LOW,
        flags=0,
        measured_temperature=21.0,
        target_temperature=22.0,
        timer_on_minutes=0,
        timer_off_minutes=0,
    ),
    HistoryRecord(
        timestamp=120.0,
        kit="office",
        online=True,
        mode=protocol.MODE_COOL,
        fan=protocol.FAN_HIGH,
        flags=0x10,
        measured_temperature=22.0,
        target_temperature=23.0,
        timer_on_minutes=0,
        timer_off_minutes=0,
    ),
]

SUMMARY = HistorySummary(
    start=0.0,
    end=120.0,
    count=3,
    min_measured=20.0,
    max_measured=22.0,
    avg_measured=21.0,
    min_target=22.0,
    max_target=23.0,
    avg_target=22.333,
    on_seconds=120.0,
    off_seconds=60.0,
    mode_counts={protocol.MODE_COOL: 2, protocol.MODE_OFF: 1},
)


class ReportTests(unittest.TestCase):
    def test_report_contains_chart_and_summary(self) -> None:
        html = render_report("office", ROWS, SUMMARY, 0.0, 120.0)

        self.assertIn("<svg", html)
        self.assertIn("polyline", html)
        self.assertIn("Measured", html)
        self.assertIn("Target", html)
        self.assertIn("20.0", html)
        self.assertIn("22.0", html)
        self.assertIn("office", html)
        self.assertIn("On time", html)
        self.assertIn("Off time", html)
        self.assertIn("02:00", html)  # 120 seconds on
        self.assertIn('<svg viewBox="0 0 960 320"', html)
        self.assertIn('x="70" y="20" width="860" height="250"', html)
        self.assertIn('x="70.0" y="20" width="430.0" height="250" fill="#e1f4e8"', html)
        self.assertIn('x="500.0" y="20" width="430.0" height="250" fill="#e7ebf0"', html)
        self.assertIn(
            'points="70.0,220.0 500.0,170.0 930.0,120.0"',
            html,
        )
        self.assertIn(
            'points="70.0,120.0 500.0,120.0 930.0,70.0"',
            html,
        )
        self.assertIn("<title>office temperature report</title>", html)
        self.assertIn('id="report-body"', html)
        self.assertIn("refreshReport", html)
        self.assertIn("setInterval", html)

    def test_report_samples_are_newest_first(self) -> None:
        html = render_report("office", ROWS, SUMMARY, 0.0, 120.0)

        newest = html.index('<td data-epoch="120.000">')
        middle = html.index('<td data-epoch="60.000">')
        oldest = html.index('<td data-epoch="0.000">')
        self.assertLess(newest, middle)
        self.assertLess(middle, oldest)
        self.assertIn("Samples (newest first)", html)

    def test_report_timestamps_use_browser_timezone(self) -> None:
        html = render_report("office", ROWS, SUMMARY, 0.0, 120.0)

        self.assertIn('data-epoch="0.000"', html)
        self.assertIn('data-epoch="60.000"', html)
        self.assertIn('data-epoch-format="time"', html)
        self.assertIn('data-from="0.000" data-to="120.000"', html)
        self.assertIn("applyLocalTimes", html)
        self.assertIn("localDateTimeValue", html)
        self.assertIn("timezoneLabel", html)
        self.assertIn('id="report-timezone"', html)
        self.assertIn("addEventListener('submit'", html)
        self.assertIn("Times use your browser's timezone", html)

    def test_report_chart_exposes_zoom_controls(self) -> None:
        html = render_report("office", ROWS, SUMMARY, 0.0, 120.0)

        self.assertIn('data-from="0.000"', html)
        self.assertIn('data-to="120.000"', html)
        self.assertIn('data-first="0.000"', html)
        self.assertIn('data-last="120.000"', html)
        self.assertIn('data-plot-left="70"', html)
        self.assertIn('data-plot-top="20"', html)
        self.assertIn('data-plot-width="860"', html)
        self.assertIn('data-plot-height="250"', html)
        self.assertIn('data-range="3600"', html)
        self.assertIn('data-zoom-out', html)
        self.assertIn("initChartZoom", html)
        self.assertIn("Drag across the chart to zoom", html)

    def test_empty_chart_also_exposes_zoom_range(self) -> None:
        empty = HistorySummary(
            start=0.0,
            end=120.0,
            count=0,
            min_measured=None,
            max_measured=None,
            avg_measured=None,
            min_target=None,
            max_target=None,
            avg_target=None,
            on_seconds=0.0,
            off_seconds=0.0,
            mode_counts={},
        )

        html = render_report("office", [], empty, 0.0, 120.0)

        self.assertIn('data-from="0.000"', html)
        self.assertIn('data-to="120.000"', html)
        self.assertIn('data-first="0.000"', html)
        self.assertIn('data-last="120.000"', html)

    def test_report_shows_empty_state(self) -> None:
        empty = HistorySummary(
            start=0.0,
            end=120.0,
            count=0,
            min_measured=None,
            max_measured=None,
            avg_measured=None,
            min_target=None,
            max_target=None,
            avg_target=None,
            on_seconds=0.0,
            off_seconds=0.0,
            mode_counts={},
        )

        html = render_report("office", [], empty, 0.0, 120.0)

        self.assertIn("No data", html)
        self.assertIn("office", html)

    def test_report_preserves_token_and_range(self) -> None:
        html = render_report(
            "office",
            ROWS,
            SUMMARY,
            0.0,
            120.0,
            token="secret",
        )

        self.assertIn('name="token" value="secret"', html)
        self.assertIn('name="from"', html)
        self.assertIn('name="to"', html)

    def test_report_escapes_kit_name(self) -> None:
        html = render_report("<office>", ROWS, SUMMARY, 0.0, 120.0)

        self.assertIn("&lt;office&gt;", html)
        self.assertIn("<title>&lt;office&gt; temperature report</title>", html)

    def test_format_duration(self) -> None:
        self.assertEqual(format_duration(0), "0:00")
        self.assertEqual(format_duration(59), "0:59")
        self.assertEqual(format_duration(60), "1:00")
        self.assertEqual(format_duration(3661), "1:01:01")


if __name__ == "__main__":
    unittest.main()
