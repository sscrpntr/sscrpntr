"""SVG rendering: KPI cards + dual-axis line chart, and the GitHub-style contribution calendar.

Every SVG uses the same 800-unit-wide viewBox and is embedded with width="100%", so all
sections share exactly the same lateral margins. Backgrounds are transparent so the
images blend with GitHub's own light/dark page background.
"""
from __future__ import annotations

import datetime as dt
from xml.sax.saxutils import escape

from common import fmt_duration, nice_step

WIDTH = 800
FONT = "ui-monospace,SFMono-Regular,Menlo,Consolas,'Liberation Mono',monospace"
STRAVA = "#FC5200"
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]

THEMES = {
    "dark": {
        "border": "#30363d", "text": "#f2f2f2", "muted": "#8b949e", "grid": "#21262d",
        "commits": "#ffffff", "icon": "#8b949e",
        "levels": ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"],
    },
    "light": {
        "border": "#d0d7de", "text": "#1f2328", "muted": "#6e7781", "grid": "#e6e8eb",
        "commits": "#1f2328", "icon": "#6e7781",
        "levels": ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"],
    },
}


def head(height: float, t: dict, title: str, desc: str) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height:g}" '
        f'width="{WIDTH}" height="{height:g}" role="img" aria-labelledby="t d" font-family="{FONT}">',
        f'<title id="t">{escape(title)}</title><desc id="d">{escape(desc)}</desc>',
        f'<rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{height - 1:g}" rx="6" '
        f'fill="none" stroke="{t["border"]}"/>',
    ]


def label(text, x, y, t, *, size=10, anchor="start", fill=None, weight=400, spacing=1.2) -> str:
    return (f'<text x="{x:g}" y="{y:g}" font-size="{size}" text-anchor="{anchor}" '
            f'fill="{fill or t["muted"]}" font-weight="{weight}" letter-spacing="{spacing}">'
            f'{escape(str(text))}</text>')


def _fmt_day(day: dt.date) -> str:
    return f"{day.day:02d} {MONTHS[day.month - 1]}"


def _kpi(x: float, w: float, title: str, value: str, sub: str, t: dict) -> list[str]:
    return [
        f'<rect x="{x:g}" y="16" width="{w:g}" height="72" rx="4" fill="{t["text"]}" fill-opacity="0.03" '
        f'stroke="{t["border"]}"/>',
        label(title, x + 16, 38, t, size=10, spacing=1.6),
        label(value, x + 16, 70, t, size=28, fill=t["text"], weight=600, spacing=0),
        label(sub, x + w - 16, 38, t, size=9, anchor="end", spacing=1.0),
    ]


def render_dashboard(data: dict | None, theme: str) -> str:
    """data: {'days': [{'date', 'commits', 'training_seconds'}, ...]} or None (placeholder)."""
    t = THEMES[theme]
    height = 360
    left, right, top, bottom = 52, WIDTH - 52, 128, 290
    plot_w, plot_h = right - left, bottom - top
    half = (WIDTH - 32 - 12) / 2
    out = head(height, t, "Development and training, last 30 days",
               "Line chart: daily GitHub commits and daily Strava training hours.")

    if data:
        days = data["days"]
        commits = [d["commits"] for d in days]
        hours = [d["training_seconds"] / 3600 for d in days]
        sub = f'{_fmt_day(days[0]["date"])} - {_fmt_day(days[-1]["date"])}'
        kpi_commits = f"{sum(commits):,}"
        kpi_time = fmt_duration(sum(d["training_seconds"] for d in days))
    else:
        days, commits, hours = [], [], []
        sub, kpi_commits, kpi_time = "LAST 30 DAYS", "--", "--"

    out += _kpi(16, half, "TOTAL COMMITS", kpi_commits, sub, t)
    out += _kpi(16 + half + 12, half, "TOTAL TRAINING TIME", kpi_time, sub, t)

    intervals = 4
    c_step = nice_step(max(commits, default=0), intervals, candidates=(1, 2, 5, 10))
    h_step = nice_step(max(hours, default=0), intervals)
    c_max, h_max = c_step * intervals, h_step * intervals

    out.append(label("COMMITS", left, 116, t, size=9))
    out.append(label("HOURS", right, 116, t, size=9, anchor="end", fill=STRAVA))
    for i in range(intervals + 1):
        y = bottom - plot_h * i / intervals
        out.append(f'<line x1="{left}" y1="{y:g}" x2="{right}" y2="{y:g}" stroke="{t["grid"]}" stroke-width="1"/>')
        out.append(label(f"{c_step * i:g}", left - 8, y + 3, t, anchor="end", spacing=0))
        out.append(label(f"{h_step * i:g}", right + 8, y + 3, t, fill=STRAVA, spacing=0))

    if data:
        n = len(days)
        xs = [left + plot_w * i / (n - 1) for i in range(n)]
        for i in range(n - 1, -1, -7):  # label every 7th day, anchored on the latest day
            out.append(label(_fmt_day(days[i]["date"]), xs[i], 310, t, anchor="middle", spacing=0.6))

        def line(values, vmax, color):
            pts = " ".join(f"{x:.1f},{bottom - plot_h * v / vmax:.1f}" for x, v in zip(xs, values))
            return (f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.5" '
                    f'stroke-linejoin="round" stroke-linecap="round"/>')

        series = ((commits, c_max, t["commits"]), (hours, h_max, STRAVA))
        for values, vmax, color in series:
            out.append(line(values, vmax, color))
        for values, vmax, color in series:
            out.append(f'<circle cx="{xs[-1]:.1f}" cy="{bottom - plot_h * values[-1] / vmax:.1f}" r="2.5" fill="{color}"/>')
    else:
        out.append(label("AWAITING FIRST SYNC", WIDTH / 2, (top + bottom) / 2 + 4, t,
                         size=11, anchor="middle", spacing=2))

    ly = 342
    out += [
        f'<line x1="224" y1="{ly - 3}" x2="244" y2="{ly - 3}" stroke="{t["commits"]}" stroke-width="1.5"/>',
        label("GITHUB COMMITS", 252, ly, t, spacing=1.4),
        f'<line x1="404" y1="{ly - 3}" x2="424" y2="{ly - 3}" stroke="{STRAVA}" stroke-width="1.5"/>',
        label("STRAVA TRAINING TIME", 432, ly, t, spacing=1.4),
        "</svg>",
    ]
    return "\n".join(out) + "\n"


def contribution_levels(counts: list[int]) -> tuple[int, int, int]:
    """Quartile thresholds over non-zero days (GitHub-like scale)."""
    nonzero = sorted(c for c in counts if c > 0)
    if not nonzero:
        return (1, 2, 3)
    pick = lambda q: nonzero[min(len(nonzero) - 1, int(len(nonzero) * q))]
    return (pick(0.25), pick(0.5), pick(0.75))


def level_for(count: int, thresholds: tuple[int, int, int]) -> int:
    if count <= 0:
        return 0
    for level, limit in enumerate(thresholds, start=1):
        if count <= limit:
            return level
    return 4


def render_calendar(calendar: dict | None, today: dt.date, theme: str) -> str:
    """calendar: {'total': int, 'days': {date: count}} or None (placeholder). Weeks start on Sunday.
    The grid stretches to the full width of the image."""
    t = THEMES[theme]
    pad, gutter, gap, grid_top = 20, 30, 3, 64
    if not calendar:
        out = head(206, t, "GitHub contributions, last 12 months", "Contribution calendar (awaiting data).")
        out.append(label("CONTRIBUTIONS / LAST 12 MONTHS", 24, 30, t, size=10, spacing=1.6))
        out.append(label("AWAITING FIRST SYNC", WIDTH / 2, 110, t, size=11, anchor="middle", spacing=2))
        return "\n".join(out + ["</svg>"]) + "\n"

    days = calendar["days"]
    first = min(days)
    first_sunday = first - dt.timedelta(days=(first.weekday() + 1) % 7)
    n_weeks = ((today - first_sunday).days // 7) + 1
    left = pad + gutter
    step = (WIDTH - left - pad + gap) / n_weeks
    cell = step - gap
    legend_y = grid_top + 7 * step + 12
    height = legend_y + cell + 16
    thresholds = contribution_levels(list(days.values()))

    out = head(round(height, 1), t, "GitHub contributions, last 12 months",
               "Contribution calendar with GitHub-style activity levels.")
    out.append(label("CONTRIBUTIONS / LAST 12 MONTHS", 24, 30, t, size=10, spacing=1.6))
    out.append(label(f'{calendar["total"]:,} CONTRIBUTIONS', WIDTH - 24, 30, t, size=10,
                     anchor="end", fill=t["text"], spacing=1.2))

    last_col, prev_month = -10, None
    for col in range(n_weeks):
        sunday = first_sunday + dt.timedelta(weeks=col)
        if sunday.month != prev_month:
            if col - last_col >= 3:
                out.append(label(MONTHS[sunday.month - 1].title(), left + col * step, 56, t, size=9, spacing=0.4))
                last_col = col
            prev_month = sunday.month
    for row, name in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        out.append(label(name, left - 8, grid_top + row * step + cell * 0.8, t, size=9, anchor="end", spacing=0.4))

    for col in range(n_weeks):
        for row in range(7):
            day = first_sunday + dt.timedelta(days=col * 7 + row)
            if day < first or day > today:
                continue
            color = t["levels"][level_for(days.get(day, 0), thresholds)]
            out.append(f'<rect x="{left + col * step:.2f}" y="{grid_top + row * step:.2f}" '
                       f'width="{cell:.2f}" height="{cell:.2f}" rx="2" fill="{color}"/>')

    base_x = WIDTH - pad - (5 * step + 40)
    out.append(label("Less", base_x, legend_y + cell * 0.8, t, size=9, anchor="end", spacing=0.4))
    for i, color in enumerate(t["levels"]):
        out.append(f'<rect x="{base_x + 8 + i * step:.2f}" y="{legend_y:.2f}" width="{cell:.2f}" '
                   f'height="{cell:.2f}" rx="2" fill="{color}"/>')
    out.append(label("More", base_x + 8 + 5 * step + 4, legend_y + cell * 0.8, t, size=9, spacing=0.4))
    out.append("</svg>")
    return "\n".join(out) + "\n"
