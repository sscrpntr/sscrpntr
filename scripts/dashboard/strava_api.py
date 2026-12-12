"""Strava API: token refresh and daily moving time (all sports). Only aggregates leave this module."""
from __future__ import annotations

import datetime as dt

from common import FetchError, madrid_midnight_utc, post_json, utc_iso_to_madrid_date

TOKEN_URL = "https://www.strava.com/oauth/token"
ACTIVITIES_URL = "https://www.strava.com/api/v3/athlete/activities"
PER_PAGE = 200
MAX_PAGES = 20


def refresh_access_token(client_id: str, client_secret: str, refresh_token: str) -> tuple[str, str]:
    """Returns (access_token, refresh_token). Strava may rotate the refresh token."""
    body = post_json(TOKEN_URL, {
        "client_id": client_id,
        "client_secret": client_secret,
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    }, {"Content-Type": "application/x-www-form-urlencoded"}, form=True)
    if not isinstance(body, dict) or "access_token" not in body:
        raise FetchError("Strava token refresh returned no access token")
    return body["access_token"], body.get("refresh_token", refresh_token)


def aggregate_activities(activities: list[dict], start: dt.date, end: dt.date) -> dict[dt.date, int]:
    """Sum moving_time per Europe/Madrid day. Uses only start_date and moving_time."""
    seen: set[int] = set()
    daily: dict[dt.date, int] = {}
    for activity in activities:
        activity_id = activity.get("id")
        if activity_id is not None:
            if activity_id in seen:
                continue
            seen.add(activity_id)
        day = utc_iso_to_madrid_date(activity["start_date"])
        if start <= day <= end:
            daily[day] = daily.get(day, 0) + int(activity.get("moving_time") or 0)
    return daily


def fetch_daily_seconds(access_token: str, start: dt.date, end: dt.date) -> dict[dt.date, int]:
    after = int(madrid_midnight_utc(start - dt.timedelta(days=1)).timestamp())
    before = int(madrid_midnight_utc(end + dt.timedelta(days=2)).timestamp())
    activities: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        url = f"{ACTIVITIES_URL}?after={after}&before={before}&per_page={PER_PAGE}&page={page}"
        batch = post_json(url, None, {"Authorization": f"Bearer {access_token}",
                                      "User-Agent": "sscrpntr-dashboard"}, method="GET")
        if not isinstance(batch, list):
            raise FetchError("Strava activities returned an unexpected payload")
        activities.extend({"id": a.get("id"), "start_date": a["start_date"],
                           "moving_time": a.get("moving_time")} for a in batch)
        if len(batch) < PER_PAGE:
            break
    else:
        raise FetchError("Too many Strava pages; refusing partial data")
    return aggregate_activities(activities, start, end)
