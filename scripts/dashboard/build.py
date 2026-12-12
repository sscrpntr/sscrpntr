"""Builds the dashboard SVGs from real GitHub and Strava data.

Usage:
  build.py                 fetch data, update data/dashboard.json and assets/*.svg
  build.py --render-only   re-render the SVGs from data/dashboard.json
  build.py --placeholder   write 'awaiting first sync' SVGs (no data)

Each source is fetched and persisted independently. A failed source keeps its last
valid data; successful GitHub data can update the contribution calendar when Strava fails.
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
GITHUB_FILE = ROOT / "data" / "github.json"
STRAVA_FILE = ROOT / "data" / "strava.json"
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


def _load(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def fetch_sources() -> tuple[dict | None, dict | None, list[str]]:
    """Fetch independently and persist each source only after a successful response."""
    today = today_madrid()
    start = window(today)[0]
    errors: list[str] = []
    github = _load(GITHUB_FILE)
    strava = _load(STRAVA_FILE)

    token = os.environ.get("GH_STATS_TOKEN")
    if token:
        fresh_github = dict(github or {})
        try:
            calendar = github_api.fetch_calendar(token, today)
            fresh_github.update({"window_end": today.isoformat(),
                                 "calendar": {"total": calendar["total"],
                                             "days": {d.isoformat(): n for d, n in calendar["days"].items()}}})
        except FetchError as error:
            errors.append(f"GitHub contribution calendar: {error}")
        try:
            commits = github_api.fetch_commits_daily(token, start, today)
            fresh_github.update({"window_end": today.isoformat(),
                                 "commits": {d.isoformat(): n for d, n in commits.items()}})
        except FetchError as error:
            errors.append(f"GitHub daily commits: {error}")
        if fresh_github != (github or {}):
            write_if_changed(GITHUB_FILE, json.dumps(fresh_github, indent=1, sort_keys=True) + "\n")
            github = fresh_github
    else:
        errors.append("GitHub: missing GH_STATS_TOKEN")

    strava_env = [os.environ.get(k) for k in ("STRAVA_CLIENT_ID", "STRAVA_CLIENT_SECRET", "STRAVA_REFRESH_TOKEN")]
    if all(strava_env):
        try:
            access, new_refresh = strava_api.refresh_access_token(*strava_env)
            out = os.environ.get("STRAVA_TOKEN_OUT")
            if out and new_refresh != strava_env[2]:
                fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w") as handle:
                    handle.write(new_refresh)
            seconds = strava_api.fetch_daily_seconds(access, start, today)
            fresh = {"window_end": today.isoformat(),
                     "seconds": {d.isoformat(): n for d, n in seconds.items()}}
            write_if_changed(STRAVA_FILE, json.dumps(fresh, indent=1, sort_keys=True) + "\n")
            strava = fresh
        except FetchError as error:
            errors.append(f"Strava: {error}")
    else:
        errors.append("Strava: missing one or more STRAVA_* secrets")
    return github, strava, errors


def build_document(github: dict, strava: dict) -> dict:
    today = today_madrid()
    start = window(today)[0]
    commits = {dt.date.fromisoformat(k): v for k, v in github["commits"].items()}
    seconds = {dt.date.fromisoformat(k): v for k, v in strava["seconds"].items()}
    calendar = {"total": github["calendar"]["total"],
                "days": {dt.date.fromisoformat(k): v for k, v in github["calendar"]["days"].items()}}
    doc = assemble(today, commits, seconds, calendar)
    validate(doc)
    return doc


def render_calendar_source(github: dict) -> list[str]:
    today = today_madrid()
    calendar = {"total": github["calendar"]["total"],
                "days": {dt.date.fromisoformat(k): v for k, v in github["calendar"]["days"].items()}}
    changed = []
    for theme in ("dark", "light"):
        path = ASSETS / f"calendar-{theme}.svg"
        if write_if_changed(path, render.render_calendar(calendar, today, theme)):
            changed.append(path.name)
    return changed


def main(argv: list[str]) -> int:
    if "--placeholder" in argv:
        print("Updated:", render_all(None) or "nothing")
        return 0
    if "--render-only" in argv:
        doc = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        print("Updated:", render_all(doc) or "nothing")
        return 0

    github, strava, errors = fetch_sources()
    changed: list[str] = []
    if github and github.get("calendar"):
        changed += render_calendar_source(github)
    if github and strava:
        try:
            doc = build_document(github, strava)
            write_if_changed(DATA_FILE, json.dumps(doc, indent=1, sort_keys=True) + "\n")
            changed += render_all(doc)
        except (FetchError, KeyError, ValueError) as error:
            errors.append(f"Dashboard rendering: {error}")
    else:
        print("::warning::Combined chart retained because at least one source has no valid cached data")
    if errors:
        for error in errors:
            print(f"::warning::Source not refreshed; last valid data retained: {error}")
    print("Updated:", sorted(set(changed)) or "nothing")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
