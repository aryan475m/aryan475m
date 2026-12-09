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
TEXT_MUTED = "#A1A1AA"
LIME = "#C6FF00"
LANG_COLORS = ["#C6FF00", "#8EA824", "#5A5A66", "#3E3E47", "#2A2A32"]

FONT_MONO = "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"
FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"

CARD_WIDTH = 840

FALLBACK_AXVEL = {
    "tag": "v1.0.0",
    "stars": 1,
    "license": "MIT / APACHE-2.0",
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

GRAPHQL_CALENDAR_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
  }
}
"""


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


def github_graphql(query: str, variables: dict[str, object], token: str, timeout: float = 10.0) -> dict | None:
    """Perform a POST request against the GitHub GraphQL API using stdlib only."""
    if not token:
        return None
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USERNAME}-profile-generator",
    }
    req = urllib.request.Request("https://api.github.com/graphql", data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, dict) and not data.get("errors"):
                return data
            return None
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None


def normalize_license(repo_data: dict) -> str:
    """Normalize license SPDX ID, mapping dual-licensed NOASSERTION to MIT / APACHE-2.0."""
    lic = repo_data.get("license") or {}
    spdx = (lic.get("spdx_id") or "").strip()
    if not spdx or spdx.upper() == "NOASSERTION":
        return "MIT / APACHE-2.0"
    upper = spdx.upper()
    if "MIT" in upper and "APACHE" in upper:
        return "MIT / APACHE-2.0"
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


def fetch_commit_pulse_graphql(token: str, now_utc: datetime) -> list[int] | None:
    """Fetch exact 30-day contribution counts via GitHub GraphQL API."""
    if not token:
        return None
    from_dt = (now_utc - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0)
    variables = {
        "login": USERNAME,
        "from": from_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "to": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    resp = github_graphql(GRAPHQL_CALENDAR_QUERY, variables, token)
    if not isinstance(resp, dict):
        return None
    try:
        weeks = (
            resp["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
        )
        days: list[tuple[str, int]] = []
        for week in weeks:
            for day in week.get("contributionDays", []):
                date_str = day.get("date")
                count = day.get("contributionCount")
                if isinstance(date_str, str) and isinstance(count, int):
                    days.append((date_str, count))
        if not days:
            return None
        days.sort(key=lambda item: item[0])
        counts = [count for _, count in days[-30:]]
        if len(counts) < 30:
            counts = ([0] * (30 - len(counts))) + counts
        return counts
    except (KeyError, TypeError):
        return None


def fetch_commit_pulse(token: str, now_utc: datetime) -> list[int]:
    """Fetch 30-day contribution counts via GraphQL (authenticated) or REST/fallback."""
    gql_counts = fetch_commit_pulse_graphql(token, now_utc)
    if gql_counts is not None:
        return gql_counts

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
    """Render crisp '+' corner registration marks inside an SVG card."""
    pts = [
        (inset, inset),
        (width - inset, inset),
        (inset, height - inset),
        (width - inset, height - inset),
    ]
    lines = []
    for cx, cy in pts:
        lines.append(
            f'<line x1="{cx - arm}" y1="{cy}.5" x2="{cx + arm}" y2="{cy}.5" '
            f'stroke="{BORDER}" stroke-width="1" shape-rendering="crispEdges"/>'
        )
        lines.append(
            f'<line x1="{cx}.5" y1="{cy - arm}" x2="{cx}.5" y2="{cy + arm}" '
            f'stroke="{BORDER}" stroke-width="1" shape-rendering="crispEdges"/>'
        )
    return "\n  ".join(lines)


def build_hero_svg(axvel: dict[str, object]) -> str:
    """Build 840x210 crisp obsidian hero card SVG."""
    w, h = CARD_WIDTH, 210
    tag_upper = str(axvel["tag"]).upper()
    pill_text = f"AXVEL {tag_upper} SHIPPED"
    pill_width = max(196, len(pill_text) * 8 + 40)
    pill_x = w - 28 - pill_width

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" text-rendering="geometricPrecision" role="img" aria-label="Aryan Mahala Systems Profile">
  <rect width="{w}" height="{h}" fill="{OBSIDIAN}" shape-rendering="crispEdges"/>
  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" fill="none" stroke="{BORDER}" stroke-width="1" shape-rendering="crispEdges"/>
  {corner_marks(w, h)}

  <text x="28" y="38" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="11.5" letter-spacing="1.6">SYS.PROFILE // ARYAN475M</text>

  <rect x="{pill_x}.5" y="21.5" width="{pill_width}" height="25" fill="{SURFACE}" stroke="{LIME}" stroke-width="1" shape-rendering="crispEdges"/>
  <circle cx="{pill_x + 15}" cy="34" r="3.5" fill="{LIME}" shape-rendering="geometricPrecision"/>
  <text x="{pill_x + 26}" y="38.5" fill="{LIME}" font-family="{FONT_MONO}" font-size="11.5" font-weight="600" letter-spacing="0.8">{xml_esc(pill_text)}</text>

  <text x="28" y="96" fill="{TEXT_PRIMARY}" font-family="{FONT_SANS}" font-size="36" font-weight="700" letter-spacing="1.4">ARYAN MAHALA</text>
  <text x="28" y="128" fill="{TEXT_MUTED}" font-family="{FONT_SANS}" font-size="15.5" font-weight="400">Systems Engineer · Local-First Software &amp; Air-Gapped AI</text>

  <line x1="28" y1="156.5" x2="{w - 28}" y2="156.5" stroke="{BORDER}" stroke-width="1" shape-rendering="crispEdges"/>

  <text x="28" y="183" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="12" letter-spacing="0.5">VIT Chennai · B.Tech CSE &apos;29</text>
  <text x="{w - 28}" y="183" text-anchor="end" fill="{TEXT_PRIMARY}" font-family="{FONT_MONO}" font-size="12" letter-spacing="0.5">Rust · C/C++ · Python · Linux</text>
</svg>
"""


def build_telemetry_svg(
    axvel: dict[str, object],
    langs: list[tuple[str, float]],
    pulse: list[int],
    synced_utc: str,
) -> str:
    """Build 840x210 two-column crisp obsidian telemetry panel SVG."""
    w, h = CARD_WIDTH, 210
    tag_str = xml_esc(axvel["tag"])
    stars_str = xml_esc(axvel["stars"])
    lic_str = xml_esc(axvel["license"])
    stack_str = xml_esc(axvel["stack"])

    # Segmented language bar on left column (x=24..404, width=380)
    bar_x = 24
    bar_y = 146
    bar_w = 380
    bar_h = 8
    total_pct = sum(pct for _, pct in langs) or 100.0

    bar_rects = []
    cur_x = float(bar_x)
    for idx, (lang, pct) in enumerate(langs):
        seg_w = (bar_w - (cur_x - bar_x)) if idx == len(langs) - 1 else (bar_w * (pct / total_pct))
        color = LANG_COLORS[idx % len(LANG_COLORS)]
        bar_rects.append(
            f'<rect x="{round(cur_x)}" y="{bar_y}" width="{max(round(seg_w), 1)}" height="{bar_h}" fill="{color}" shape-rendering="crispEdges"/>'
        )
        cur_x += seg_w

    legend_items = []
    row_cols = [24, 152, 280]
    for idx, (lang, pct) in enumerate(langs[:5]):
        color = LANG_COLORS[idx % len(LANG_COLORS)]
        disp_lang = "Jupyter" if lang == "Jupyter Notebook" else lang
        label = f"{disp_lang} {pct:.0f}%"
        row = idx // 3
        col = idx % 3
        lx = row_cols[col]
        ly = 172 + row * 18
        legend_items.append(
            f'<rect x="{lx}" y="{ly - 8}" width="7" height="7" fill="{color}" shape-rendering="crispEdges"/>'
        )
        legend_items.append(
            f'<text x="{lx + 11}" y="{ly}" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="11.5">{xml_esc(label)}</text>'
        )

    # Sparkline on right column (x=436..816, width=380)
    chart_x, chart_y, chart_w, chart_h = 436, 48, 380, 118
    pad_x, pad_y = 12, 16
    plot_w = chart_w - 2 * pad_x
    plot_h = chart_h - 2 * pad_y
    n = len(pulse)
    max_val = max(pulse) if pulse else 0
    total_contributions = sum(pulse)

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

    grid_y1 = round(chart_y + chart_h * 0.33) + 0.5
    grid_y2 = round(chart_y + chart_h * 0.66) + 0.5

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" text-rendering="geometricPrecision" role="img" aria-label="Telemetry and 30-Day Commit Pulse">
  <defs>
    <linearGradient id="pulseFill" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{LIME}" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="{LIME}" stop-opacity="0.0"/>
    </linearGradient>
  </defs>

  <rect width="{w}" height="{h}" fill="{OBSIDIAN}" shape-rendering="crispEdges"/>
  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" fill="none" stroke="{BORDER}" stroke-width="1" shape-rendering="crispEdges"/>
  <line x1="420.5" y1="16" x2="420.5" y2="{h - 16}" stroke="{BORDER}" stroke-width="1" shape-rendering="crispEdges"/>
  {corner_marks(w, h)}

  <!-- Left: Shipped Core -->
  <text x="24" y="34" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="11.5" letter-spacing="1.2">01 // SHIPPED CORE</text>
  <text x="404" y="34" text-anchor="end" fill="{TEXT_PRIMARY}" font-family="{FONT_MONO}" font-size="11.5">{xml_esc(HERO_REPO)}</text>

  <rect x="24.5" y="48.5" width="112" height="52" fill="{SURFACE}" stroke="{BORDER}" stroke-width="1" shape-rendering="crispEdges"/>
  <text x="34" y="66" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="11.5" letter-spacing="0.8">RELEASE</text>
  <text x="34" y="90" fill="{LIME}" font-family="{FONT_MONO}" font-size="18" font-weight="700">{tag_str}</text>

  <rect x="144.5" y="48.5" width="84" height="52" fill="{SURFACE}" stroke="{BORDER}" stroke-width="1" shape-rendering="crispEdges"/>
  <text x="154" y="66" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="11.5" letter-spacing="0.8">STARS</text>
  <text x="154" y="90" fill="{TEXT_PRIMARY}" font-family="{FONT_MONO}" font-size="18" font-weight="700">{stars_str}</text>

  <rect x="236.5" y="48.5" width="168" height="52" fill="{SURFACE}" stroke="{BORDER}" stroke-width="1" shape-rendering="crispEdges"/>
  <text x="246" y="66" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="11.5" letter-spacing="0.8">LICENSE</text>
  <text x="246" y="88" fill="{TEXT_PRIMARY}" font-family="{FONT_MONO}" font-size="13.5" font-weight="700">{lic_str}</text>

  <text x="24" y="120" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="11.5">STACK: <tspan fill="{TEXT_PRIMARY}">{stack_str}</tspan></text>
  <text x="24" y="138" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="11.5" letter-spacing="0.8">PUBLIC LANG DISTRIBUTION</text>
  {''.join(bar_rects)}
  {''.join(legend_items)}

  <!-- Right: 30-Day Commit Pulse -->
  <text x="436" y="34" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="11.5" letter-spacing="1.2">02 // 30-DAY PULSE</text>
  <text x="816" y="34" text-anchor="end" fill="{LIME}" font-family="{FONT_MONO}" font-size="11.5" font-weight="600">{total_contributions} CONTRIBUTIONS</text>

  <rect x="{chart_x}.5" y="{chart_y}.5" width="{chart_w}" height="{chart_h}" fill="{SURFACE}" stroke="{BORDER}" stroke-width="1" shape-rendering="crispEdges"/>
  <line x1="{chart_x + 1}" y1="{grid_y1}" x2="{chart_x + chart_w}" y2="{grid_y1}" stroke="{BORDER}" stroke-width="1" stroke-dasharray="3,4" shape-rendering="crispEdges"/>
  <line x1="{chart_x + 1}" y1="{grid_y2}" x2="{chart_x + chart_w}" y2="{grid_y2}" stroke="{BORDER}" stroke-width="1" stroke-dasharray="3,4" shape-rendering="crispEdges"/>

  <path d="{area_d}" fill="url(#pulseFill)" shape-rendering="geometricPrecision"/>
  <polyline fill="none" stroke="{LIME}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" points="{polyline_pts}" shape-rendering="geometricPrecision"/>
  <circle cx="{last_px:.1f}" cy="{last_py:.1f}" r="3.5" fill="{LIME}" shape-rendering="geometricPrecision"/>

  <text x="436" y="188" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="11.5" letter-spacing="0.6">T-30D .. NOW</text>
  <text x="816" y="188" text-anchor="end" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="11.5" letter-spacing="0.6">SYNCED {xml_esc(synced_utc)}</text>
</svg>
"""


def build_stack_svg() -> str:
    """Build 840x146 three-column crisp hardware spec grid SVG."""
    w, h = CARD_WIDTH, 146
    columns = [
        ("SYSTEMS & RUNTIME", ["Rust", "C/C++", "Linux", "Tauri v2", "SQLite/WAL", "PostgreSQL"]),
        ("LOCAL AI & AGENTS", ["llama.cpp", "LoRA / Unsloth", "Quantization", "OpenVINO", "MCP"]),
        ("ARCHITECTURE", ["Local-First", "Zero-Telemetry", "Open-Weight", "Native Perf"]),
    ]

    parts = []
    for col_idx, (title, items) in enumerate(columns):
        col_x = col_idx * 280
        if col_idx > 0:
            parts.append(
                f'<line x1="{col_x}.5" y1="16" x2="{col_x}.5" y2="{h - 16}" stroke="{BORDER}" stroke-width="1" shape-rendering="crispEdges"/>'
            )

        base_x = col_x + 20
        parts.append(f'<rect x="{base_x}" y="25" width="7" height="7" fill="{LIME}" shape-rendering="crispEdges"/>')
        parts.append(
            f'<text x="{base_x + 14}" y="33" fill="{TEXT_MUTED}" font-family="{FONT_MONO}" font-size="11.5" letter-spacing="1.2">{xml_esc(title)}</text>'
        )

        # 2-column grid of crisp 116x24 pills inside each 280px column
        for idx, item in enumerate(items):
            r = idx // 2
            c = idx % 2
            px = base_x + c * 124
            py = 48 + r * 30
            parts.append(
                f'<rect x="{px}.5" y="{py}.5" width="116" height="24" fill="{SURFACE}" stroke="{BORDER}" stroke-width="1" shape-rendering="crispEdges"/>'
            )
            parts.append(
                f'<text x="{px + 8}" y="{py + 16.5}" fill="{TEXT_PRIMARY}" font-family="{FONT_MONO}" font-size="11.5">{xml_esc(item)}</text>'
            )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" text-rendering="geometricPrecision" role="img" aria-label="Systems and Local AI Stack">
  <rect width="{w}" height="{h}" fill="{OBSIDIAN}" shape-rendering="crispEdges"/>
  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" fill="none" stroke="{BORDER}" stroke-width="1" shape-rendering="crispEdges"/>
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
