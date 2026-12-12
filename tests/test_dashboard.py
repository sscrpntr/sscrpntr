"""Tests use synthetic fixtures only; no published statistics are simulated."""
import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from xml.dom import minidom

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "dashboard"))

import build  # noqa: E402
import github_api  # noqa: E402
import render  # noqa: E402
import strava_api  # noqa: E402
from common import FetchError, fmt_duration, nice_step, utc_iso_to_madrid_date, window  # noqa: E402

D = dt.date


def sample_doc(today=D(2026, 12, 12)):
    days = [{"date": d, "commits": i % 5, "training_seconds": (i % 4) * 1800}
            for i, d in enumerate(window(today))]
    days[3]["commits"] = 0  # explicit days without activity must stay in the series
    days[3]["training_seconds"] = 0
    cal = {D(2026, 12, 12) - dt.timedelta(days=i): (i * 7) % 11 for i in range(365)}
    return {"days": [{**d, "date": d["date"]} for d in days], "calendar": {"total": sum(cal.values()), "days": cal}}


class TimeAndScales(unittest.TestCase):
    def test_madrid_bucketing_around_midnight_and_dst(self):
        self.assertEqual(utc_iso_to_madrid_date("2026-12-11T23:30:00Z"), D(2026, 12, 12))  # CET
        self.assertEqual(utc_iso_to_madrid_date("2026-07-01T22:30:00Z"), D(2026, 7, 2))    # CEST
        self.assertEqual(utc_iso_to_madrid_date("2026-12-11T22:30:00Z"), D(2026, 12, 11))

    def test_window_has_30_consecutive_days_ending_today(self):
        w = window(D(2026, 12, 12))
        self.assertEqual((len(w), w[0], w[-1]), (30, D(2026, 11, 13), D(2026, 12, 12)))

    def test_duration_format(self):
        self.assertEqual(fmt_duration(3600 * 12 + 60 * 5), "12h 05m")
        self.assertEqual(fmt_duration(0), "0h 00m")

    def test_nice_step(self):
        self.assertEqual(nice_step(0, 4), 1.0)
        self.assertEqual(nice_step(17, 4, candidates=(1, 2, 5, 10)), 5.0)
        self.assertEqual(nice_step(3.1, 4), 1.0)
        self.assertEqual(nice_step(0.4, 4), 0.1)
        self.assertEqual(nice_step(0.45, 4), 0.2)


class StravaAggregation(unittest.TestCase):
    def test_sums_all_sports_and_dedupes(self):
        acts = [
            {"id": 1, "start_date": "2026-12-10T08:00:00Z", "moving_time": 3600},
            {"id": 2, "start_date": "2026-12-10T17:00:00Z", "moving_time": 1800},
            {"id": 2, "start_date": "2026-12-10T17:00:00Z", "moving_time": 1800},  # duplicate page overlap
            {"id": 3, "start_date": "2026-12-11T23:30:00Z", "moving_time": 600},   # -> 12 Dec Madrid
            {"id": 4, "start_date": "2026-12-01T08:00:00Z", "moving_time": None},
            {"id": 5, "start_date": "2026-01-01T08:00:00Z", "moving_time": 999},   # outside window
        ]
        out = strava_api.aggregate_activities(acts, D(2026, 11, 13), D(2026, 12, 12))
        self.assertEqual(out[D(2026, 12, 10)], 5400)
        self.assertEqual(out[D(2026, 12, 12)], 600)
        self.assertEqual(out[D(2026, 12, 1)], 0)
        self.assertNotIn(D(2026, 1, 1), out)


class GitHubParsing(unittest.TestCase):
    def collection(self, repos):
        return {"commitContributionsByRepository": repos}

    def repo(self, rid, nodes, more=False):
        return {"repository": {"id": rid},
                "contributions": {"pageInfo": {"hasNextPage": more}, "nodes": nodes}}

    def test_sums_repos_and_dedupes_same_repo_day(self):
        node = {"occurredAt": "2026-12-10T00:00:00Z", "commitCount": 3}
        col = self.collection([
            self.repo("A", [node, dict(node)]),                                   # duplicated node
            self.repo("B", [{"occurredAt": "2026-12-10T00:00:00Z", "commitCount": 2}]),
            self.repo("C", [{"occurredAt": "2025-01-01T00:00:00Z", "commitCount": 9}]),
        ])
        out = github_api.parse_commits(col, D(2026, 11, 13), D(2026, 12, 12))
        self.assertEqual(out, {D(2026, 12, 10): 5})

    def test_partial_pages_are_rejected(self):
        with self.assertRaises(FetchError):
            github_api.parse_commits(self.collection([self.repo("A", [], more=True)]), D(2026, 11, 13), D(2026, 12, 12))

    def test_calendar_is_separate_from_commits(self):
        cal = github_api.parse_calendar({"contributionCalendar": {"totalContributions": 7, "weeks": [
            {"contributionDays": [{"date": "2026-12-10", "contributionCount": 4},
                                  {"date": "2026-12-11", "contributionCount": 3}]}]}})
        self.assertEqual(cal["total"], 7)
        self.assertEqual(cal["days"][D(2026, 12, 11)], 3)


class Rendering(unittest.TestCase):
    def test_all_svgs_are_well_formed(self):
        doc = sample_doc()
        today = D(2026, 12, 12)
        for theme in ("dark", "light"):
            for svg in (render.render_dashboard({"days": doc["days"]}, theme),
                        render.render_dashboard(None, theme),
                        render.render_calendar(doc["calendar"], today, theme),
                        render.render_calendar(None, today, theme)):
                minidom.parseString(svg)

    def test_line_chart_has_two_lines_with_30_points_and_no_bars(self):
        svg = render.render_dashboard({"days": sample_doc()["days"]}, "dark")
        self.assertEqual(svg.count("<polyline"), 2)
        for line in [l for l in svg.splitlines() if l.startswith("<polyline")]:
            self.assertEqual(len(line.split('points="')[1].split('"')[0].split()), 30)
        self.assertIn('stroke="#FC5200"', svg)
        self.assertIn('stroke="#ffffff"', svg)
        self.assertNotIn("<rect x=\"5", svg)  # no bar series

    def test_kpis_are_computed_from_the_series(self):
        days = sample_doc()["days"]
        svg = render.render_dashboard({"days": days}, "dark")
        self.assertIn(f"{sum(d['commits'] for d in days):,}", svg)
        self.assertIn(fmt_duration(sum(d["training_seconds"] for d in days)), svg)

    def test_calendar_uses_github_green_scale_and_legend(self):
        svg = render.render_calendar(sample_doc()["calendar"], D(2026, 12, 12), "dark")
        for color in render.THEMES["dark"]["levels"]:
            self.assertIn(color, svg)
        self.assertIn(">Less<", svg)
        self.assertIn(">More<", svg)
        self.assertIn("Mon", svg)
        self.assertNotIn("#ffffff", svg.split("<rect")[2])  # no white cells

    def test_levels(self):
        th = render.contribution_levels([0, 1, 2, 3, 4, 5, 6, 7, 8])
        self.assertEqual(render.level_for(0, th), 0)
        self.assertEqual(render.level_for(8, th), 4)
        self.assertGreaterEqual(render.level_for(1, th), 1)


class FailureKeepsLastValidCharts(unittest.TestCase):
    def test_api_failure_does_not_touch_existing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            assets, data = tmp / "assets", tmp / "data" / "dashboard.json"
            assets.mkdir()
            data.parent.mkdir()
            (assets / "dashboard-dark.svg").write_text("LAST VALID")
            data.write_text("LAST VALID")
            with mock.patch.object(build, "ASSETS", assets), mock.patch.object(build, "DATA_FILE", data), \
                    mock.patch.object(build, "fetch_everything", side_effect=FetchError("HTTP 503")):
                self.assertEqual(build.main([]), 1)
            self.assertEqual((assets / "dashboard-dark.svg").read_text(), "LAST VALID")
            self.assertEqual(data.read_text(), "LAST VALID")

    def test_missing_secrets_fail_without_writing(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(FetchError):
                build.require_env("GH_STATS_TOKEN")

    def test_unchanged_data_produces_identical_svgs(self):
        doc = {"days": sample_doc()["days"]}
        self.assertEqual(render.render_dashboard(doc, "dark"), render.render_dashboard(doc, "dark"))


if __name__ == "__main__":
    unittest.main()


class PanelsAndWidthTests(unittest.TestCase):
    def test_all_svgs_share_viewbox_width_and_parse(self):
        import re
        import xml.dom.minidom
        import panels
        import render
        import datetime as dt
        today = dt.date(2026, 12, 12)
        cal = {"total": 10, "days": {today - dt.timedelta(days=i): i % 5 for i in range(365)}}
        svgs = list(panels.static_assets().values())
        svgs += [render.render_calendar(cal, today, t) for t in ("dark", "light")]
        svgs += [render.render_dashboard(None, t) for t in ("dark", "light")]
        for svg in svgs:
            xml.dom.minidom.parseString(svg)
            self.assertIn(f'viewBox="0 0 {render.WIDTH} ', svg)

    def test_calendar_fills_width_and_uses_exact_palette(self):
        import re
        import render
        import datetime as dt
        today = dt.date(2026, 12, 12)
        cal = {"total": 1, "days": {today - dt.timedelta(days=i): (i % 7) * 3 for i in range(365)}}
        svg = render.render_calendar(cal, today, "dark")
        right = max(float(x) + float(w) for x, w in re.findall(r'<rect x="([\d.]+)" y="[\d.]+" width="([\d.]+)"', svg))
        self.assertGreater(right, render.WIDTH - 60)
        self.assertLessEqual(right, render.WIDTH)
        for color in ("#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"):
            self.assertIn(color, svg)
