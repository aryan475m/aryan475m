#!/usr/bin/env python3
"""Generate standalone Obsidian Hardware / Telemetry SVGs for aryan475m."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import urllib.error
import urllib.request
from xml.sax.saxutils import escape

USERNAME = "aryan475m"
HERO_REPO = "aryan475m/Axvel"

# Strict Obsidian Hardware / Telemetry palette
OBSIDIAN = "#09090B"
SURFACE = "#121215"
BORDER = "#242429"
TEXT_PRIMARY = "#F2F2F4"
TEXT_MUTED = "#8A8A96"
LIME = "#C6FF00"
LANG_COLORS = ["#C6FF00", "#8EA824", "#5A5A66", "#3E3E47", "#2A2A32"]

FONT_MONO = "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"
FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"

FALLBACK_AXVEL = {
    "tag": "v1.0.0",
    "stars": 1,
    "license": "OPEN-SOURCE",
    "stack": "Rust · Tauri v2 · Svelte 5",
}
FALLBACK_LANGUAGES = [
    ("Rust", 42.0),
    ("TypeScript", 24.0),
    ("Python", 19.0),
    ("C++", 10.0),
    ("Svelte", 5.0),
]
FALLBACK_PULSE = [
    2, 0, 4, 3, 1, 5, 2, 0, 3, 6,
    4, 2, 1, 0, 3, 5, 7, 4, 2, 3,
    1, 4, 6, 3, 2, 5, 4, 1, 3, 4,
]


def xml_esc(value: object) -> str:
    """Escape text for safe XML/SVG embedding."""
    return escape(str(value), {'"': "&quot;", "'": "&apos;"})


def github_get(path: str, token: str, timeout: float = 10.0) -> object | None:
    """Perform a GET request against the GitHub REST API using stdlib only."""
    url = f"https://api.github.com{path}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USERNAME}-profile-generator",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None


def normalize_license(repo_data: dict) -> str:
    """Normalize license SPDX ID, avoiding GitHub's NOASSERTION sentinel."""
    lic = repo_data.get("license") or {}
    spdx = (lic.get("spdx_id") or "").strip()
    if not spdx or spdx.upper() == "NOASSERTION":
        return "OPEN-SOURCE"
    return spdx


def fetch_axvel_stats(token: str) -> dict[str, object]:
    """Fetch latest release tag, stars, and license for aryan475m/Axvel."""
    stats = dict(FALLBACK_AXVEL)
    repo_data = github_get(f"/repos/{HERO_REPO}", token)
    if isinstance(repo_data, dict):
        if isinstance(repo_data.get("stargazers_count"), int):
            stats["stars"] = repo_data["stargazers_count"]
        stats["license"] = normalize_license(repo_data)

    release_data = github_get(f"/repos/{HERO_REPO}/releases/latest", token)
    if isinstance(release_data, dict) and release_data.get("tag_name"):
        stats["tag"] = str(release_data["tag_name"])
    else:
        tags_data = github_get(f"/repos/{HERO_REPO}/tags?per_page=1", token)
        if isinstance(tags_data, list) and tags_data and isinstance(tags_data[0], dict):
            name = tags_data[0].get("name")
            if name:
                stats["tag"] = str(name)
    return stats


def fetch_language_distribution(token: str) -> list[tuple[str, float]]:
    """Aggregate byte distribution across non-fork public owner repositories."""
    repos = github_get(f"/users/{USERNAME}/repos?per_page=100&type=owner", token)
    if not isinstance(repos, list):
        return list(FALLBACK_LANGUAGES)

    non_forks = [r for r in repos if isinstance(r, dict) and not r.get("fork")]
    if not token:
        non_forks = non_forks[:30]

    totals: dict[str, int] = defaultdict(int)
    for repo in non_forks:
        full_name = repo.get("full_name")
        if not full_name:
            continue
        langs = github_get(f"/repos/{full_name}/languages", token)
        if isinstance(langs, dict):
            for lang, byte_count in langs.items():
                if isinstance(byte_count, int) and byte_count > 0:
                    totals[str(lang)] += byte_count

    total_bytes = sum(totals.values())
    if total_bytes <= 0:
        return list(FALLBACK_LANGUAGES)

    top_five = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:5]
    top_sum = sum(v for _, v in top_five)
    return [(lang, round((count / top_sum) * 100.0, 1)) for lang, count in top_five]


def fetch_commit_pulse(token: str, now_utc: datetime) -> list[int]:
    """Bucket public PushEvent commits over the last 30 UTC days."""
    today = now_utc.date()
    start_day = today - timedelta(days=29)
    buckets = {start_day + timedelta(days=i): 0 for i in range(30)}

    got_any_response = False
    for page in range(1, 4):
        events = github_get(f"/users/{USERNAME}/events/public?per_page=100&page={page}", token)
        if not isinstance(events, list):
            break
        got_any_response = True
        if not events:
            break

        reached_older = False
        for ev in events:
            if not isinstance(ev, dict):
                continue
            created = ev.get("created_at")
            if not created:
                continue
            try:
                ev_dt = datetime.fromisoformat(str(created).replace("Z", "+00:00"))
            except ValueError:
                continue
            ev_day = ev_dt.astimezone(timezone.utc).date()
            if ev_day < start_day:
                reached_older = True
                continue
            if ev.get("type") == "PushEvent" and ev_day in buckets:
                payload = ev.get("payload") or {}
                size = payload.get("size")
                commits = payload.get("commits")
                count = size if isinstance(size, int) and size > 0 else (
                    len(commits) if isinstance(commits, list) and len(commits) > 0 else 1
                )
                buckets[ev_day] += count

        if reached_older:
            break

    if not got_any_response:
        return list(FALLBACK_PULSE)

    return [buckets[start_day + timedelta(days=i)] for i in range(30)]


def corner_marks(width: int, height: int, inset: int = 12, arm: int = 4) -> str:
    """Render minimal '+' corner registration marks inside an SVG card."""
    pts = [
        (inset, inset),
        (width - inset, inset),
        (inset, height - inset),
        (width - inset, height - inset),
    ]
    lines = []
    for cx, cy in pts:
        lines.append(
            f'<line x1="{cx - arm}" y1="{cy}" x2="{cx + arm}" y2="{cy}" '
            f'stroke="{BORDER}" stroke-width="1"/>'
        )
        lines.append(
            f'<line x1="{cx}" y1="{cy - arm}" x2="{cx}" y2="{cy + arm}" '
            f'stroke="{BORDER}" stroke-width="1"/>'
        )
    return "\n  ".join(lines)


def build_hero_svg(axvel: dict[str, object]) -> str:
    """Build 900x210 obsidian hero card SVG."""
    w, h = 900, 210
    tag_upper = str(axvel["tag"]).upper()
    pill_text = f"AXVEL {tag_upper} SHIPPED"
    pill_width = max(180, len(pill_text) * 8 + 36)
    pill_x = w - 28 - pill_width

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Aryan Mahala Systems Profile">
  <rect width="{w}" height="{h}" fill="{OBSIDIAN}"/>
  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" fill="none" stroke="{BORDER}" stroke-width="1"/>
  {corner_marks(w, h)}

  <text x="28" y="38" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="11" letter-spacing="1.8">SYS.PROFILE // ARYAN475M</text>

  <rect x="{pill_x}" y="22" width="{pill_width}" height="24" fill="{SURFACE}" stroke="{LIME}" stroke-width="1"/>
  <circle cx="{pill_x + 14}" cy="34" r="3" fill="{LIME}"/>
  <text x="{pill_x + 24}" y="38" fill="{LIME}" font-family="{FONT_MONO}" font-size="10.5" font-weight="600" letter-spacing="1">{xml_esc(pill_text)}</text>

  <text x="28" y="96" fill="{TEXT_PRIMARY}" font-family="{FONT_SANS}" font-size="36" font-weight="700" letter-spacing="1.5">ARYAN MAHALA</text>
  <text x="28" y="128" fill="{TEXT_MUTED}" font-family="{FONT_SANS}" font-size="15" font-weight="400">Systems Engineer · Local-First Software &amp; Air-Gapped AI</text>

  <line x1="28" y1="156" x2="{w - 28}" y2="156" stroke="{BORDER}" stroke-width="1"/>

  <text x="28" y="182" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="11.5" letter-spacing="0.6">VIT Chennai · B.Tech CSE &apos;29</text>
  <text x="{w - 28}" y="182" text-anchor="end" fill="{TEXT_PRIMARY}" font-family="{FONT_MONO}" font-size="11.5" letter-spacing="0.6">Rust · C/C++ · Python · Linux</text>
</svg>
"""


def build_telemetry_svg(
    axvel: dict[str, object],
    langs: list[tuple[str, float]],
    pulse: list[int],
    synced_utc: str,
) -> str:
    """Build 900x190 two-column obsidian telemetry panel SVG."""
    w, h = 900, 190
    tag_str = xml_esc(axvel["tag"])
    stars_str = xml_esc(axvel["stars"])
    lic_str = xml_esc(axvel["license"])
    stack_str = xml_esc(axvel["stack"])

    # Segmented language bar on left column (x=28..422, width=394)
    bar_x = 28
    bar_y = 130
    bar_w = 394
    bar_h = 7
    total_pct = sum(pct for _, pct in langs) or 100.0

    bar_rects = []
    cur_x = float(bar_x)
    for idx, (lang, pct) in enumerate(langs):
        seg_w = (bar_w - (cur_x - bar_x)) if idx == len(langs) - 1 else (bar_w * (pct / total_pct))
        color = LANG_COLORS[idx % len(LANG_COLORS)]
        bar_rects.append(
            f'<rect x="{cur_x:.2f}" y="{bar_y}" width="{max(seg_w, 1.0):.2f}" height="{bar_h}" fill="{color}"/>'
        )
        cur_x += seg_w

    legend_items = []
    row_cols = [28, 164, 300]
    for idx, (lang, pct) in enumerate(langs[:5]):
        color = LANG_COLORS[idx % len(LANG_COLORS)]
        disp_lang = "Jupyter" if lang == "Jupyter Notebook" else lang
        label = f"{disp_lang} {pct:.1f}%"
        row = idx // 3
        col = idx % 3
        lx = row_cols[col]
        ly = 152 + row * 16
        legend_items.append(f'<rect x="{lx}" y="{ly - 6}" width="6" height="6" fill="{color}"/>')
        legend_items.append(
            f'<text x="{lx + 10}" y="{ly}" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="9.5">{xml_esc(label)}</text>'
        )

    # Sparkline on right column
    chart_x, chart_y, chart_w, chart_h = 478, 56, 394, 88
    pad_x, pad_y = 10, 14
    plot_w = chart_w - 2 * pad_x
    plot_h = chart_h - 2 * pad_y
    n = len(pulse)
    max_val = max(pulse) if pulse else 0
    total_commits = sum(pulse)

    points = []
    for i, val in enumerate(pulse):
        px = chart_x + pad_x + (plot_w * i / max(n - 1, 1))
        if max_val <= 0:
            py = chart_y + chart_h - pad_y
        else:
            py = chart_y + pad_y + plot_h * (1.0 - (val / max_val))
        points.append((px, py))

    polyline_pts = " ".join(f"{px:.1f},{py:.1f}" for px, py in points)
    base_y = chart_y + chart_h - pad_y
    area_d = (
        f"M {points[0][0]:.1f},{base_y:.1f} "
        + " ".join(f"L {px:.1f},{py:.1f}" for px, py in points)
        + f" L {points[-1][0]:.1f},{base_y:.1f} Z"
    )
    last_px, last_py = points[-1]

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Telemetry and 30-Day Commit Pulse">
  <defs>
    <linearGradient id="pulseFill" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{LIME}" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="{LIME}" stop-opacity="0.0"/>
    </linearGradient>
  </defs>

  <rect width="{w}" height="{h}" fill="{OBSIDIAN}"/>
  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" fill="none" stroke="{BORDER}" stroke-width="1"/>
  <line x1="450" y1="16" x2="450" y2="{h - 16}" stroke="{BORDER}" stroke-width="1"/>
  {corner_marks(w, h)}

  <!-- Left: Shipped Core -->
  <text x="28" y="34" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="10.5" letter-spacing="1.5">01 // SHIPPED CORE</text>
  <text x="422" y="34" text-anchor="end" fill="{TEXT_PRIMARY}" font-family="{FONT_MONO}" font-size="10.5">{xml_esc(HERO_REPO)}</text>

  <rect x="28" y="48" width="126" height="46" fill="{SURFACE}" stroke="{BORDER}" stroke-width="1"/>
  <text x="38" y="64" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="1">RELEASE</text>
  <text x="38" y="83" fill="{LIME}" font-family="{FONT_MONO}" font-size="14" font-weight="700">{tag_str}</text>

  <rect x="162" y="48" width="126" height="46" fill="{SURFACE}" stroke="{BORDER}" stroke-width="1"/>
  <text x="172" y="64" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="1">STARS</text>
  <text x="172" y="83" fill="{TEXT_PRIMARY}" font-family="{FONT_MONO}" font-size="14" font-weight="700">{stars_str}</text>

  <rect x="296" y="48" width="126" height="46" fill="{SURFACE}" stroke="{BORDER}" stroke-width="1"/>
  <text x="306" y="64" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="1">LICENSE</text>
  <text x="306" y="83" fill="{TEXT_PRIMARY}" font-family="{FONT_MONO}" font-size="12.5" font-weight="600">{lic_str}</text>

  <text x="28" y="110" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="10">STACK: <tspan fill="{TEXT_PRIMARY}">{stack_str}</tspan></text>
  <text x="28" y="124" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="1">PUBLIC LANG DISTRIBUTION</text>
  {''.join(bar_rects)}
  {''.join(legend_items)}

  <!-- Right: 30-Day Commit Pulse -->
  <text x="478" y="34" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="10.5" letter-spacing="1.5">02 // 30-DAY COMMIT PULSE</text>
  <text x="872" y="34" text-anchor="end" fill="{LIME}" font-family="{FONT_MONO}" font-size="10.5">{total_commits} COMMITS</text>

  <rect x="{chart_x}" y="{chart_y}" width="{chart_w}" height="{chart_h}" fill="{SURFACE}" stroke="{BORDER}" stroke-width="1"/>
  <line x1="{chart_x + 1}" y1="{chart_y + chart_h * 0.33:.1f}" x2="{chart_x + chart_w - 1}" y2="{chart_y + chart_h * 0.33:.1f}" stroke="{BORDER}" stroke-width="1" stroke-dasharray="3,4"/>
  <line x1="{chart_x + 1}" y1="{chart_y + chart_h * 0.66:.1f}" x2="{chart_x + chart_w - 1}" y2="{chart_y + chart_h * 0.66:.1f}" stroke="{BORDER}" stroke-width="1" stroke-dasharray="3,4"/>

  <path d="{area_d}" fill="url(#pulseFill)"/>
  <polyline fill="none" stroke="{LIME}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" points="{polyline_pts}"/>
  <circle cx="{last_px:.1f}" cy="{last_py:.1f}" r="3" fill="{LIME}"/>

  <text x="478" y="164" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="0.8">WINDOW: T-30D .. T-0</text>
  <text x="872" y="164" text-anchor="end" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="9.5" letter-spacing="0.8">SYNCED {xml_esc(synced_utc)}</text>
</svg>
"""


def build_stack_svg() -> str:
    """Build 900x130 three-column hardware spec grid SVG."""
    w, h = 900, 130
    columns = [
        ("SYSTEMS & RUNTIME", ["Rust", "C/C++", "Linux", "Tauri v2", "SQLite/WAL", "PostgreSQL"]),
        ("LOCAL AI & AGENTS", ["llama.cpp", "LoRA / Unsloth", "Quantization", "OpenVINO", "MCP"]),
        ("ARCHITECTURE", ["Local-First", "Zero-Telemetry", "Open-Weight", "Native Perf"]),
    ]

    parts = []
    for col_idx, (title, items) in enumerate(columns):
        col_x = col_idx * 300
        if col_idx > 0:
            parts.append(
                f'<line x1="{col_x}" y1="16" x2="{col_x}" y2="{h - 16}" stroke="{BORDER}" stroke-width="1"/>'
            )

        base_x = col_x + 26
        parts.append(f'<rect x="{base_x}" y="27" width="6" height="6" fill="{LIME}"/>')
        parts.append(
            f'<text x="{base_x + 14}" y="34" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="10.5" letter-spacing="1.4">{xml_esc(title)}</text>'
        )

        # 2-column grid of crisp 120x20 pills inside each 300px column
        for idx, item in enumerate(items):
            r = idx // 2
            c = idx % 2
            px = base_x + c * 126
            py = 46 + r * 25
            parts.append(
                f'<rect x="{px}" y="{py}" width="120" height="20" fill="{SURFACE}" stroke="{BORDER}" stroke-width="1"/>'
            )
            parts.append(
                f'<text x="{px + 8}" y="{py + 13.5}" fill="{TEXT_PRIMARY}" font-family="{FONT_MONO}" font-size="10">{xml_esc(item)}</text>'
            )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Systems and Local AI Stack">
  <rect width="{w}" height="{h}" fill="{OBSIDIAN}"/>
  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" fill="none" stroke="{BORDER}" stroke-width="1"/>
  {corner_marks(w, h)}
  {"".join(parts)}
</svg>
"""


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    now_utc = datetime.now(timezone.utc)
    synced_utc = now_utc.strftime("%Y-%m-%d %H:%M UTC")

    axvel = fetch_axvel_stats(token)
    langs = fetch_language_distribution(token)
    pulse = fetch_commit_pulse(token, now_utc)

    assets_dir = Path(__file__).resolve().parent.parent / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    (assets_dir / "hero.svg").write_text(build_hero_svg(axvel), encoding="utf-8")
    (assets_dir / "telemetry.svg").write_text(
        build_telemetry_svg(axvel, langs, pulse, synced_utc), encoding="utf-8"
    )
    (assets_dir / "stack.svg").write_text(build_stack_svg(), encoding="utf-8")


if __name__ == "__main__":
    main()
