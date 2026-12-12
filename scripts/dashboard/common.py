"""Shared helpers for the GitHub + Strava dashboard (standard library only)."""
from __future__ import annotations

import datetime as dt
import json
import re
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Madrid")
UTC = dt.timezone.utc
WINDOW_DAYS = 30
CALENDAR_DAYS = 365


class FetchError(RuntimeError):
    """An upstream API failed. Never treated as 'no activity'."""


def today_madrid(now: dt.datetime | None = None) -> dt.date:
    now = now or dt.datetime.now(UTC)
    return now.astimezone(TZ).date()


def window(today: dt.date, days: int = WINDOW_DAYS) -> list[dt.date]:
    """Consecutive dates ending today (inclusive), oldest first."""
    return [today - dt.timedelta(days=i) for i in range(days - 1, -1, -1)]


def madrid_midnight_utc(day: dt.date) -> dt.datetime:
    return dt.datetime.combine(day, dt.time.min, tzinfo=TZ).astimezone(UTC)


def iso_z(value: dt.datetime) -> str:
    return value.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def utc_iso_to_madrid_date(value: str) -> dt.date:
    parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(TZ).date()


def fmt_duration(seconds: int) -> str:
    hours, rest = divmod(int(seconds), 3600)
    return f"{hours}h {rest // 60:02d}m"


def nice_step(max_value: float, intervals: int, candidates=(1, 2, 2.5, 5, 10)) -> float:
    """Smallest 'nice' step so that step * intervals >= max_value."""
    if max_value <= 0:
        return 1.0
    raw = max_value / intervals
    magnitude = 10 ** math.floor(math.log10(raw))
    for factor in candidates:
        step = factor * magnitude
        if step >= raw - 1e-12:
            return float(step)
    return float(10 * magnitude)


def post_json(url: str, payload: dict | None, headers: dict, *, form: bool = False,
              method: str = "POST", retries: int = 3, timeout: int = 30) -> dict | list:
    """HTTP helper with retries on transient errors. Raises FetchError."""
    data = None
    if payload is not None:
        if form:
            from urllib.parse import urlencode
            data = urlencode(payload).encode()
        else:
            data = json.dumps(payload).encode()
    last = "unknown error"
    for attempt in range(1, retries + 1):
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            parsed = urllib.parse.urlsplit(url)
            endpoint = f"{parsed.netloc}{parsed.path}"
            reason = ""
            try:
                body = error.read(8192).decode("utf-8", "replace")
                decoded = json.loads(body)
                if isinstance(decoded, dict):
                    # Keep only allowlisted, bounded fields; never echo raw payloads.
                    candidates = [decoded.get(k) for k in ("message", "error_description", "error")]
                    reason = next((str(x) for x in candidates if isinstance(x, str) and x), "")
                    failures = decoded.get("errors", [])
                    if isinstance(failures, list):
                        details = []
                        for failure in failures[:3]:
                            if not isinstance(failure, dict):
                                continue
                            parts = [str(failure.get(k, "")) for k in ("resource", "field", "code")]
                            safe_parts = [re.sub(r"[^A-Za-z0-9_.:-]", "", item)[:48] for item in parts]
                            detail = ".".join(item for item in safe_parts if item)
                            if detail:
                                details.append(detail)
                        if details:
                            reason = f"{reason} [{'; '.join(details)}]" if reason else "; ".join(details)
                elif isinstance(decoded, list) and decoded and isinstance(decoded[0], dict):
                    reason = str(decoded[0].get("message", ""))
            except (UnicodeDecodeError, json.JSONDecodeError):
                pass
            reason = re.sub(r"(?i)(bearer\s+)[^\s,;]+", r"\1[redacted]", reason)
            reason = re.sub(r"(?i)(client_secret|refresh_token|access_token)([=: ]+)[^&\s,;]+", r"\1\2[redacted]", reason)
            reason = re.sub(r"(?<![A-Za-z0-9])[A-Za-z0-9_-]{32,}(?![A-Za-z0-9])", "[redacted]", reason)
            reason = re.sub(r"[\r\n\x00-\x1f]", " ", reason)[:240]
            detail = f" ({reason})" if reason else ""
            error.close()
            last = f"HTTP {error.code} from {endpoint}{detail}"
            if error.code not in (429, 500, 502, 503, 504):
                break
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            last = f"{type(error).__name__} from {urllib.parse.urlsplit(url).netloc}"
        if attempt < retries:
            time.sleep(2 ** attempt)
    raise FetchError(last)
