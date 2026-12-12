"""Tests use synthetic fixtures only; no published statistics are simulated."""
import datetime as dt
import sys
import tempfile
import io
import json
import os
import urllib.error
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
    return {"days": [{**d, "date": d["date"]} for d in days]}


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


class Rendering(unittest.TestCase):
    def test_all_svgs_are_well_formed(self):
        doc = sample_doc()
        today = D(2026, 12, 12)
        for theme in ("dark", "light"):
            for svg in (render.render_dashboard({"days": doc["days"]}, theme),
                        render.render_dashboard(None, theme)):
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
                    mock.patch.object(build, "fetch_sources", return_value=(None, None, ["GitHub: HTTP 503"])):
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
        svgs = list(panels.static_assets().values())
        svgs += [render.render_dashboard(None, t) for t in ("dark", "light")]
        for svg in svgs:
            xml.dom.minidom.parseString(svg)
            self.assertIn(f'viewBox="0 0 {render.WIDTH} ', svg)


class IndependentSources(unittest.TestCase):
    def test_github_commits_update_when_strava_fails_and_cache_is_kept(self):
        today = D(2026, 12, 12)
        with tempfile.TemporaryDirectory() as tmp:
            github_file, strava_file = Path(tmp) / "github.json", Path(tmp) / "strava.json"
            previous_strava = {"window_end": today.isoformat(), "seconds": {today.isoformat(): 90}}
            strava_file.write_text(json.dumps(previous_strava))
            with mock.patch.object(build, "GITHUB_FILE", github_file), \
                    mock.patch.object(build, "STRAVA_FILE", strava_file), \
                    mock.patch.object(build, "today_madrid", return_value=today), \
                    mock.patch.object(github_api, "fetch_commits_daily", return_value={today: 3}), \
                    mock.patch.object(strava_api, "refresh_access_token", return_value=("access", "refresh")), \
                    mock.patch.object(strava_api, "fetch_daily_seconds", side_effect=FetchError("HTTP 401 from www.strava.com/api/v3/athlete/activities (Authorization Error)")), \
                    mock.patch.dict(os.environ, {"GH_STATS_TOKEN": "test-gh", "STRAVA_CLIENT_ID": "id", "STRAVA_CLIENT_SECRET": "secret", "STRAVA_REFRESH_TOKEN": "refresh"}, clear=True):
                github, strava, errors = build.fetch_sources()
            self.assertEqual(strava, previous_strava)
            self.assertEqual(json.loads(github_file.read_text())["commits"][today.isoformat()], 3)
            self.assertNotIn("calendar", json.loads(github_file.read_text()))
            self.assertIn("Strava:", errors[0])

    def test_strava_refresh_rotation_is_persisted_before_activity_fetch(self):
        today = D(2026, 12, 12)
        with tempfile.TemporaryDirectory() as tmp:
            github_file, strava_file, token_out = (Path(tmp) / n for n in ("github.json", "strava.json", "token"))
            with mock.patch.object(build, "GITHUB_FILE", github_file), \
                    mock.patch.object(build, "STRAVA_FILE", strava_file), \
                    mock.patch.object(build, "today_madrid", return_value=today), \
                    mock.patch.object(github_api, "fetch_commits_daily", side_effect=FetchError("GitHub down")), \
                    mock.patch.object(strava_api, "refresh_access_token", return_value=("access-test", "rotated-test")), \
                    mock.patch.object(strava_api, "fetch_daily_seconds", side_effect=FetchError("HTTP 401 from www.strava.com/api/v3/athlete/activities (Authorization Error)")), \
                    mock.patch.dict(os.environ, {"STRAVA_CLIENT_ID": "id", "STRAVA_CLIENT_SECRET": "secret", "STRAVA_REFRESH_TOKEN": "old", "STRAVA_TOKEN_OUT": str(token_out)}, clear=True):
                _, _, errors = build.fetch_sources()
            self.assertEqual(token_out.read_text(), "rotated-test")
            self.assertTrue(any("Strava:" in e for e in errors))
            self.assertFalse(strava_file.exists())


class StravaTransport(unittest.TestCase):
    def test_refresh_uses_form_post_and_returns_rotated_token(self):
        with mock.patch.object(strava_api, "post_json", return_value={"access_token": "a", "refresh_token": "r2"}) as post:
            self.assertEqual(strava_api.refresh_access_token("id", "secret", "r1"), ("a", "r2"))
        args, kwargs = post.call_args
        self.assertEqual(args[0], strava_api.TOKEN_URL)
        self.assertEqual(args[1], {"client_id": "id", "client_secret": "secret", "grant_type": "refresh_token", "refresh_token": "r1"})
        self.assertTrue(kwargs["form"])
        self.assertEqual(args[2]["Content-Type"], "application/x-www-form-urlencoded")

    def test_activities_uses_bearer_header_and_get(self):
        # urlopen response is parsed as JSON by post_json.
        with mock.patch("urllib.request.urlopen") as open_url:
            response = mock.MagicMock()
            response.__enter__.return_value = response
            response.__exit__.return_value = False
            response.read.return_value = b"[]"
            open_url.return_value = response
            result = strava_api.fetch_daily_seconds("access-secret", D(2026, 12, 12), D(2026, 12, 12))
        self.assertEqual(result, {})
        request = open_url.call_args.args[0]
        self.assertEqual(request.method, "GET")
        self.assertEqual(request.get_header("Authorization"), "Bearer access-secret")
        self.assertIn("/api/v3/athlete/activities", request.full_url)


class HTTPDiagnostics(unittest.TestCase):
    def test_http_failure_names_endpoint_and_safe_reason_without_token(self):
        body = b'{"message":"Authorization Error","errors":[{"resource":"AccessToken","field":"scope","code":"missing"}]}'
        error = urllib.error.HTTPError("https://www.strava.com/api/v3/athlete/activities?page=1", 401, "Unauthorized", {}, io.BytesIO(body))
        with mock.patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(FetchError, r"HTTP 401 from www\.strava\.com/api/v3/athlete/activities \(Authorization Error \[AccessToken\.scope\.missing\]\)"):
                from common import post_json
                post_json("https://www.strava.com/api/v3/athlete/activities?page=1", None,
                          {"Authorization": "Bearer do-not-log"}, method="GET")
        self.assertNotIn("do-not-log", str(error))


class ProfileLayoutTests(unittest.TestCase):
    def test_readme_keeps_the_two_theme_training_chart_without_custom_calendar(self):
        root = Path(__file__).resolve().parents[1]
        readme = (root / "README.md").read_text(encoding="utf-8")
        self.assertIn('srcset="assets/dashboard-light.svg"', readme)
        self.assertIn('src="assets/dashboard-dark.svg"', readme)
        self.assertNotIn("calendar-", readme)
        self.assertNotIn("View full contribution history", readme)
        self.assertNotIn("last 12 months", readme.lower())
        root = Path(__file__).resolve().parents[1]
        self.assertFalse((root / "assets" / "calendar-light.svg").exists())
        self.assertFalse((root / "assets" / "calendar-dark.svg").exists())

    def test_workflow_keeps_six_hour_schedule_and_strava_secret_rotation(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github" / "workflows" / "dashboard.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "17 */6 * * *"', workflow)
        for secret in ("STRAVA_CLIENT_ID", "STRAVA_CLIENT_SECRET", "STRAVA_REFRESH_TOKEN", "STRAVA_TOKEN_OUT"):
            self.assertIn(secret, workflow)
        self.assertIn("gh secret set STRAVA_REFRESH_TOKEN", workflow)
