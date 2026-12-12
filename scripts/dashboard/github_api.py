"""GitHub GraphQL: daily commit contributions and the yearly contribution calendar."""
from __future__ import annotations

import datetime as dt

from common import (CALENDAR_DAYS, UTC, FetchError, iso_z, madrid_midnight_utc,
                    post_json, utc_iso_to_madrid_date)

API_URL = "https://api.github.com/graphql"

COMMITS_QUERY = """
query($from: DateTime!, $to: DateTime!) {
  viewer {
    contributionsCollection(from: $from, to: $to) {
      commitContributionsByRepository(maxRepositories: 100) {
        repository { id }
        contributions(first: 100) {
          pageInfo { hasNextPage }
          nodes { occurredAt commitCount }
        }
      }
    }
  }
}
"""

CALENDAR_QUERY = """
query($from: DateTime!, $to: DateTime!) {
  viewer {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""


def _graphql(token: str, query: str, variables: dict) -> dict:
    body = post_json(
        API_URL,
        {"query": query, "variables": variables},
        {"Authorization": f"Bearer {token}", "Content-Type": "application/json",
         "User-Agent": "sscrpntr-dashboard"},
    )
    if not isinstance(body, dict) or body.get("errors") or "data" not in body:
        kinds = ",".join(sorted({str(e.get("type", "ERROR")) for e in body.get("errors", [])})) \
            if isinstance(body, dict) else "BAD_RESPONSE"
        raise FetchError(f"GitHub GraphQL error ({kinds or 'no data'})")
    return body["data"]["viewer"]["contributionsCollection"]


def parse_commits(collection: dict, start: dt.date, end: dt.date) -> dict[dt.date, int]:
    """Daily commit counts (Europe/Madrid), de-duplicated per repository and day."""
    repos = collection["commitContributionsByRepository"]
    seen: set[tuple[str, str]] = set()
    daily: dict[dt.date, int] = {}
    for repo in repos:
        if repo["contributions"]["pageInfo"]["hasNextPage"]:
            raise FetchError("A repository has more commit days than one page; refusing partial data")
        for node in repo["contributions"]["nodes"]:
            key = (repo["repository"]["id"], node["occurredAt"])
            if key in seen:
                continue
            seen.add(key)
            day = utc_iso_to_madrid_date(node["occurredAt"])
            if start <= day <= end:
                daily[day] = daily.get(day, 0) + int(node["commitCount"])
    if len(repos) >= 100:
        print("::warning::100 repositories returned; older ones may be truncated")
    return daily


def fetch_commits_daily(token: str, start: dt.date, end: dt.date) -> dict[dt.date, int]:
    collection = _graphql(token, COMMITS_QUERY, {
        "from": iso_z(madrid_midnight_utc(start)),
        "to": iso_z(dt.datetime.now(UTC)),
    })
    return parse_commits(collection, start, end)


def parse_calendar(collection: dict) -> dict:
    calendar = collection["contributionCalendar"]
    days = {}
    for week in calendar["weeks"]:
        for day in week["contributionDays"]:
            days[dt.date.fromisoformat(day["date"])] = int(day["contributionCount"])
    return {"total": int(calendar["totalContributions"]), "days": days}


def fetch_calendar(token: str, today: dt.date) -> dict:
    start = today - dt.timedelta(days=CALENDAR_DAYS - 1)
    collection = _graphql(token, CALENDAR_QUERY, {
        "from": iso_z(madrid_midnight_utc(start)),
        "to": iso_z(dt.datetime.now(UTC)),
    })
    return parse_calendar(collection)
