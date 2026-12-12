"""Builds the dashboard SVGs from real GitHub and Strava data.

Usage:
  build.py                 fetch data, update data/dashboard.json and assets/*.svg
  build.py --render-only   re-render the SVGs from data/dashboard.json
  build.py --placeholder   write 'awaiting first sync' SVGs (no data)

If any API fails, NOTHING is overwritten: the last valid charts stay in place and the
run fails loudly. A failed request is never interpreted as a day without activity.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

import github_api
import panels
import render
import strava_api
from common import CALENDAR_DAYS, WINDOW_DAYS, FetchError, today_madrid, window

ROOT = Path(__file__).resolve().parents[2]
DATA_FILE = ROOT / "data" / "dashboard.json"
ASSETS = ROOT / "assets"


def write_if_changed(path: Path, content: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False
    path.write_text(content, encoding="utf-8")
    return True


def require_env(*names: str) -> dict[str, str]:
    missing = [n for n in names if not os.environ.get(n)]
    if missing:
        raise FetchError("Missing secrets: " + ", ".join(missing))
    return {n: os.environ[n] for n in names}


def assemble(today: dt.date, commits: dict, seconds: dict, calendar: dict) -> dict:
    days = [{"date": d.isoformat(), "commits": commits.get(d, 0), "training_seconds": seconds.get(d, 0)}
            for d in window(today, WINDOW_DAYS)]
    cal_days = {k.isoformat(): v for k, v in sorted(calendar["days"].items())}
    return {"window_end": today.isoformat(), "days": days,
            "calendar": {"total": calendar["total"], "days": cal_days}}


def validate(doc: dict) -> None:
    if len(doc["days"]) != WINDOW_DAYS:
        raise FetchError("Unexpected window length")
    if any(d["commits"] < 0 or d["training_seconds"] < 0 for d in doc["days"]):
        raise FetchError("Negative values in data")
    if not doc["calendar"]["days"]:
        raise FetchError("Empty contribution calendar")


def render_all(doc: dict | None) -> list[str]:
    today = dt.date.fromisoformat(doc["window_end"]) if doc else today_madrid()
    dash = cal = None
    if doc:
        dash = {"days": [{"date": dt.date.fromisoformat(d["date"]), "commits": d["commits"],
                          "training_seconds": d["training_seconds"]} for d in doc["days"]]}
        cal = {"total": doc["calendar"]["total"],
               "days": {dt.date.fromisoformat(k): v for k, v in doc["calendar"]["days"].items()}}
    changed = []
    for theme in ("dark", "light"):
        for name, svg in (("dashboard", render.render_dashboard(dash, theme)),
                          ("calendar", render.render_calendar(cal, today, theme))):
            path = ASSETS / f"{name}-{theme}.svg"
            if write_if_changed(path, svg):
                changed.append(path.name)
    for name, svg in panels.static_assets().items():
        if write_if_changed(ASSETS / name, svg):
            changed.append(name)
    return changed


def fetch_everything() -> dict:
    env = require_env("GH_STATS_TOKEN", "STRAVA_CLIENT_ID", "STRAVA_CLIENT_SECRET", "STRAVA_REFRESH_TOKEN")
    today = today_madrid()
    start = window(today)[0]

    # Strava first: if the refresh token rotates, persist it before anything else can fail.
    access, new_refresh = strava_api.refresh_access_token(
        env["STRAVA_CLIENT_ID"], env["STRAVA_CLIENT_SECRET"], env["STRAVA_REFRESH_TOKEN"])
    out = os.environ.get("STRAVA_TOKEN_OUT")
    if out and new_refresh != env["STRAVA_REFRESH_TOKEN"]:
        fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as handle:
            handle.write(new_refresh)

    seconds = strava_api.fetch_daily_seconds(access, start, today)
    commits = github_api.fetch_commits_daily(env["GH_STATS_TOKEN"], start, today)
    calendar = github_api.fetch_calendar(env["GH_STATS_TOKEN"], today)
    doc = assemble(today, commits, seconds, calendar)
    validate(doc)
    return doc


def main(argv: list[str]) -> int:
    if "--placeholder" in argv:
        print("Updated:", render_all(None) or "nothing")
        return 0
    if "--render-only" in argv:
        doc = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        print("Updated:", render_all(doc) or "nothing")
        return 0
    try:
        doc = fetch_everything()
    except FetchError as error:
        print(f"::error::Dashboard not updated, last valid charts kept: {error}")
        return 1
    write_if_changed(DATA_FILE, json.dumps(doc, indent=1, sort_keys=True) + "\n")
    print("Updated:", render_all(doc) or "nothing")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
