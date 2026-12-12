"""Static full-width panels (header, profile, projects, technology, collaboration).

GitHub forces `width: max-content` on README tables, so table/column widths cannot be
relative there. These panels are SVGs embedded with width="100%" instead, which gives every
section exactly the same lateral margins. Icons are inlined from simple-icons (CC0).
"""
from __future__ import annotations

import json
from pathlib import Path

from render import THEMES, WIDTH, head, label

ICONS = json.loads((Path(__file__).with_name("icons.json")).read_text(encoding="utf-8"))
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"

PROFILE = [("FOCUS", "Digital products"), ("INDUSTRY", "Mobility & Business"),
           ("DEVELOPMENT", "Web & Native"), ("INFRASTRUCTURE", "Self-hosted")]

PROJECTS = [
    ("rubyonrails", "Vangaroo", "Transport and logistics marketplace.", "iOS · Android · Rails API"),
    ("ruby", "CARamel Imports", "European vehicle import platform.", "Rails · PostgreSQL · Docker"),
    ("postgresql", "Taller Sergis", "Motorcycle workshop management software.", "Rails · PostgreSQL"),
    ("apple", "HomeServer Control", "Native remote server management and monitoring.", "Swift · SwiftUI · macOS · SSH"),
    ("astro", "SSCRPNTR", "Personal portfolio and digital development services.", "Astro · TypeScript · Tailwind"),
]

TECH_ROWS = [
    [("rubyonrails", "Backend", "Ruby · Rails · APIs"), ("swift", "Native", "Swift · SwiftUI · macOS")],
    [("astro", "Frontend", "Astro · TypeScript · Tailwind"), ("postgresql", "Database", "PostgreSQL")],
    [("docker", "Infrastructure", "Docker · Linux · Debian"), ("tailscale", "Networking", "SSH · Tailscale · Cloudflare")],
]
STACK = ["ruby", "rubyonrails", "swift", "typescript", "javascript", "astro", "tailwindcss", "nodedotjs",
         "postgresql", "docker", "linux", "debian", "git", "github", "cloudflare", "gnubash"]

COLLAB = [("Web", "Custom platforms"), ("Mobile", "iOS & Android"),
          ("Business", "Management & automation"), ("Infrastructure", "Self-hosted solutions")]


def icon(slug: str, cx: float, cy: float, size: float, color: str) -> str:
    scale = size / 24
    return (f'<path transform="translate({cx - size / 2:.2f} {cy - size / 2:.2f}) scale({scale:.4f})" '
            f'fill="{color}" d="{ICONS[slug]}"/>')


def _vline(x, y1, y2, t) -> str:
    return f'<line x1="{x:g}" y1="{y1:g}" x2="{x:g}" y2="{y2:g}" stroke="{t["grid"]}"/>'


def _hline(y, t, x1=0, x2=WIDTH) -> str:
    return f'<line x1="{x1:g}" y1="{y:g}" x2="{x2:g}" y2="{y:g}" stroke="{t["grid"]}"/>'


def profile(theme: str) -> str:
    t, h = THEMES[theme], 68
    out = head(h, t, "Profile", "Focus, industry, development and infrastructure.")
    col = WIDTH / 4
    for i, (name, value) in enumerate(PROFILE):
        cx = col * i + col / 2
        if i:
            out.append(_vline(col * i, 14, h - 14, t))
        out.append(label(name, cx, 28, t, size=9, anchor="middle", spacing=1.6))
        out.append(label(value, cx, 49, t, size=13, anchor="middle", fill=t["text"], weight=700, spacing=0))
    return "\n".join(out + ["</svg>"]) + "\n"


def projects(theme: str) -> str:
    t, row_h = THEMES[theme], 58
    c1, c2 = WIDTH * 0.06, WIDTH * 0.68   # column boundaries: 6% / 62% / 32%
    out = head(row_h * len(PROJECTS), t, "Selected projects", "Projects, descriptions and technologies.")
    for i, (slug, name, desc, tech) in enumerate(PROJECTS):
        y = row_h * i
        if i:
            out.append(_hline(y, t))
        out.append(icon(slug, c1 / 2, y + row_h / 2, 22, t["icon"]))
        out.append(label(name, c1 + 12, y + 25, t, size=13, fill=t["text"], weight=700, spacing=0))
        out.append(label(desc, c1 + 12, y + 43, t, size=11, spacing=0))
        out.append(label(tech, c2 + 12, y + row_h / 2 + 4, t, size=11, spacing=0))
    out += [_vline(c1, 0, row_h * len(PROJECTS), t), _vline(c2, 0, row_h * len(PROJECTS), t), "</svg>"]
    return "\n".join(out) + "\n"


def technology(theme: str) -> str:
    t, row_h = THEMES[theme], 68
    h = row_h * len(TECH_ROWS)
    w1, w2 = WIDTH * 0.29, WIDTH * 0.29    # category columns: 29% / 29% / 42% (as in the original grid)
    out = head(h, t, "Technology", "Technology categories and stack icons.")
    for r, row in enumerate(TECH_ROWS):
        y = row_h * r
        if r:
            out.append(_hline(y, t, 0, w1 + w2))
        for c, (slug, title, sub) in enumerate(row):
            cx = w1 * c + w1 / 2
            out.append(icon(slug, cx, y + 17, 22, t["icon"]))
            out.append(label(title, cx, y + 45, t, size=12, anchor="middle", fill=t["text"], weight=700, spacing=0))
            out.append(label(sub, cx, y + 59, t, size=10, anchor="middle", spacing=0))
    out += [_vline(w1, 0, h, t), _vline(w1 + w2, 0, h, t)]
    tile, gap = 40, 10
    block = 4 * tile + 3 * gap
    x0 = w1 + w2 + (WIDTH - w1 - w2 - block) / 2
    y0 = (h - block) / 2
    for i, slug in enumerate(STACK):
        x, y = x0 + (i % 4) * (tile + gap), y0 + (i // 4) * (tile + gap)
        out.append(f'<rect x="{x:g}" y="{y:g}" width="{tile}" height="{tile}" rx="8" fill="none" stroke="{t["grid"]}"/>')
        out.append(icon(slug, x + tile / 2, y + tile / 2, 22, t["icon"]))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def collaboration(theme: str) -> str:
    t, h = THEMES[theme], 64
    out = head(h, t, "Collaboration", "Web, mobile, business and infrastructure.")
    col = WIDTH / 4
    for i, (name, sub) in enumerate(COLLAB):
        cx = col * i + col / 2
        if i:
            out.append(_vline(col * i, 12, h - 12, t))
        out.append(label(name, cx, 28, t, size=13, anchor="middle", fill=t["text"], weight=700, spacing=0))
        out.append(label(sub, cx, 46, t, size=10, anchor="middle", spacing=0))
    return "\n".join(out + ["</svg>"]) + "\n"


def header() -> str:
    """Own replacement for the external capsule-render banner (same dark gradient, full width)."""
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} 120" width="{WIDTH}" height="120" '
        f'role="img" aria-labelledby="t" font-family="{SANS}">',
        '<title id="t">Sergi Escarpenter - Independent product builder</title>',
        '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0" stop-color="#111111"/><stop offset="1" stop-color="#252525"/></linearGradient></defs>',
        f'<rect width="{WIDTH}" height="120" fill="url(#g)"/>',
        f'<text x="{WIDTH / 2:g}" y="56" font-size="34" font-weight="700" text-anchor="middle" '
        f'fill="#ffffff" letter-spacing="1">SERGI ESCARPENTER</text>',
        f'<text x="{WIDTH / 2:g}" y="86" font-size="12" text-anchor="middle" fill="#ffffff" '
        f'fill-opacity="0.75" letter-spacing="3">INDEPENDENT PRODUCT BUILDER</text>',
        "</svg>",
    ]) + "\n"


def static_assets() -> dict[str, str]:
    files = {"header.svg": header()}
    for theme in ("dark", "light"):
        for name, fn in (("profile", profile), ("projects", projects),
                         ("technology", technology), ("collaboration", collaboration)):
            files[f"{name}-{theme}.svg"] = fn(theme)
    return files
