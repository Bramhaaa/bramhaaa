#!/usr/bin/env python3
"""
Render GitHub profile cards as standalone SVGs into cards/:
  - Featured Projects (auto-populated from your pinned GitHub repos):
    cards/project-1.svg .. cards/project-N.svg
    Also updates the <!-- FEATURED_PROJECTS_START --> block in README.md so
    every card links directly to its pinned repository.
  - Profile Signal: cards/stats.svg (495x195, matches streak-stats height)
  - Language Stack: cards/stack.svg (860x280)

All cards use GitHub's flat dark background (#0d1117) and border (#30363d)
with no mismatched gradient backgrounds. Supports STATIC=1 and
prefers-reduced-motion.
"""
import base64
import datetime
import glob
import html
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
CARDS_DIR = os.path.join(ROOT, "cards")
FONTS_DIR = os.path.join(ROOT, "fonts")
README_PATH = os.path.join(ROOT, "README.md")

USERNAME = os.environ.get("GH_PROFILE_USER", "bramhaaa")

# Exact GitHub Dark palette (matches the rest of the README)
BG = "#0d1117"
SURFACE = "#161b22"
BORDER = "#30363d"
RULE = "#21262d"
TEXT_MAIN = "#e6edf3"
TEXT_MUTED = "#8b949e"
TEXT_DIM = "#6e7681"
ACCENT = "#818cf8"  # matches streak-stats ring/fire color

W = 880
REPO_W = (W - 12) / 2  # 434px each -> 2 per row with 12px gap
REPO_H = 192
BOTTOM_GAP = 12

FONT_FILES = {
    "sans": ("Geist", "normal", 400, "geist-400.woff"),
    "sans-b": ("Geist", "normal", 600, "geist-600.woff"),
    "mono": ("Geist Mono", "normal", 400, "geistmono-400.woff"),
}

SANS = "Geist, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "'Geist Mono', ui-monospace, SFMono-Regular, Menlo, monospace"

LANG_COLORS = {
    "Dart": "#00B4AB",
    "Python": "#3572A5",
    "C++": "#f34b7d",
    "CMake": "#DA3434",
    "Swift": "#F05138",
    "Java": "#B07219",
    "TypeScript": "#3178C6",
    "JavaScript": "#F1E05A",
    "Shell": "#89E051",
    "Dockerfile": "#384D54",
    "HTML": "#E34C26",
    "CSS": "#563d7c",
    "C#": "#178600",
    "Go": "#00ADD8",
    "Rust": "#DEA584",
    "Kotlin": "#A97BFF",
    "Ruby": "#701516",
    "Jupyter Notebook": "#DA5B0B",
}

FALLBACK_PINNED = [
    {
        "full_name": "Bramhaaa/AutoHeal",
        "name": "AutoHeal",
        "desc": "Autonomous CI/CD incident triage & self-healing system in Java 21 + Spring Boot 3.4.",
        "lang": "Java",
        "langs": [("Java", 80), ("TypeScript", 17), ("Shell", 2), ("Python", 1)],
        "stars": 0,
        "updated": "1d ago",
        "url": "https://github.com/Bramhaaa/AutoHeal",
    },
    {
        "full_name": "Bramhaaa/SyncCanvas",
        "name": "SyncCanvas",
        "desc": "Offline-first real-time collaborative whiteboard built on a custom LWW-Map CRDT & HLC.",
        "lang": "TypeScript",
        "langs": [("TypeScript", 61), ("Java", 37), ("JavaScript", 2)],
        "stars": 0,
        "updated": "1d ago",
        "url": "https://github.com/Bramhaaa/SyncCanvas",
    },
    {
        "full_name": "Bramhaaa/PaperMind",
        "name": "PaperMind",
        "desc": "Local-first, privacy-first document intelligence workspace.",
        "lang": "Dart",
        "langs": [("Dart", 55), ("Python", 27), ("C++", 9), ("CMake", 7)],
        "stars": 0,
        "updated": "5mo ago",
        "url": "https://github.com/Bramhaaa/PaperMind",
    },
    {
        "full_name": "Bramhaaa/Hover-Dock",
        "name": "Hover-Dock",
        "desc": "Dock-adjacent window previews on hover for macOS.",
        "lang": "Swift",
        "langs": [("Swift", 100)],
        "stars": 0,
        "updated": "10mo ago",
        "url": "https://github.com/Bramhaaa/Hover-Dock",
    },
]

FALLBACK_STATS = {
    "stars": 1,
    "contributions": 206,
    "repos": 35,
    "followers": 8,
}

FALLBACK_STACK = [
    ("Python", 80),
    ("TypeScript", 5),
    ("Java", 5),
    ("Dart", 2),
    ("C++", 1),
]

BASE_CSS = """
@keyframes rise{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
@keyframes fade{from{opacity:0}to{opacity:1}}
@keyframes pop{0%{opacity:0;transform:scale(.85)}100%{opacity:1;transform:none}}
@keyframes growx{from{transform:scaleX(0)}to{transform:scaleX(1)}}
@keyframes blink{0%,49%{opacity:1}50%,100%{opacity:0}}
.r{opacity:0;animation:rise .55s cubic-bezier(.2,.7,.2,1) both;transform-box:fill-box}
.f{opacity:0;animation:fade .6s ease-out both}
.p{opacity:0;transform-box:fill-box;transform-origin:center;animation:pop .4s ease-out both}
.gx{transform-box:fill-box;transform-origin:left;transform:scaleX(0);animation:growx .75s cubic-bezier(.2,.7,.2,1) both}
.cur{animation:blink 1.1s step-end infinite}
@media (prefers-reduced-motion: reduce){
  .r,.f,.p,.gx,.cur{animation:none!important;opacity:1!important;transform:none!important}
}
"""


def gh_headers():
    headers = {"User-Agent": "profile-readme-bot/1.0"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def font_face(keys):
    out = []
    for k in keys:
        if k not in FONT_FILES:
            continue
        fam, style, weight, fn = FONT_FILES[k]
        path = os.path.join(FONTS_DIR, fn)
        if os.path.exists(path):
            b64 = base64.b64encode(open(path, "rb").read()).decode()
            out.append(
                f"@font-face{{font-family:'{fam}';font-style:{style};font-weight:{weight};"
                f"src:url(data:font/woff;base64,{b64}) format('woff');}}"
            )
    return "".join(out)


def d(s):
    return f'style="animation-delay:{s:.2f}s"'


def wrap_text(text, max_len):
    words = text.split()
    lines, curr = [], ""
    for w in words:
        if curr and len(curr) + 1 + len(w) > max_len:
            lines.append(curr)
            curr = w
        else:
            curr = f"{curr} {w}".strip()
    if curr:
        lines.append(curr)
    return lines


def format_relative_time(iso_str):
    if not iso_str:
        return "recently"
    try:
        dt = datetime.datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        now = datetime.datetime.now(datetime.timezone.utc)
        secs = max(0, int((now - dt).total_seconds()))
        if secs < 3600:
            return "just now"
        if secs < 86400:
            return f"{secs // 3600}h ago"
        days = secs // 86400
        if days < 30:
            return f"{days}d ago"
        months = days // 30
        if months < 12:
            return f"{months}mo ago"
        return f"{days // 365}y ago"
    except Exception:
        return "recently"


def write_svg(filename, w, h, body, label, fonts=("sans", "sans-b", "mono")):
    css = font_face(fonts) + BASE_CSS
    if os.environ.get("STATIC") == "1":
        css += ".r,.f,.p,.gx,.cur{animation:none!important;opacity:1!important;transform:none!important;}"

    content = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.3f}" height="{h}" '
        f'viewBox="0 0 {w:.3f} {h}" role="img" aria-label="{html.escape(label)}">\n'
        f'<title>{html.escape(label)}</title>\n'
        f'<style>{css}</style>\n{body}\n</svg>'
    )
    os.makedirs(CARDS_DIR, exist_ok=True)
    out_path = os.path.join(CARDS_DIR, filename)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"wrote cards/{filename} ({len(content.encode('utf-8')) / 1024:.1f} KB)")


def fetch_pinned_via_graphql(requests, headers):
    """Fetch pinned repos + language breakdowns in one GraphQL query when GITHUB_TOKEN is available."""
    if "Authorization" not in headers:
        return None
    query = """
    query($login: String!) {
      user(login: $login) {
        pinnedItems(first: 6, types: REPOSITORY) {
          nodes {
            ... on Repository {
              nameWithOwner
              name
              description
              url
              stargazerCount
              pushedAt
              primaryLanguage { name color }
              languages(first: 6, orderBy: {field: SIZE, direction: DESC}) {
                totalSize
                edges {
                  size
                  node { name color }
                }
              }
            }
          }
        }
      }
    }
    """
    resp = requests.post(
        "https://api.github.com/graphql",
        json={"query": query, "variables": {"login": USERNAME}},
        headers=headers,
        timeout=10,
    )
    if resp.status_code != 200:
        return None
    data = resp.json()
    nodes = (
        data.get("data", {})
        .get("user", {})
        .get("pinnedItems", {})
        .get("nodes")
    )
    if not nodes:
        return None

    pinned = []
    for n in nodes:
        if not n:
            continue
        prim = n.get("primaryLanguage") or {}
        if prim.get("name") and prim.get("color"):
            LANG_COLORS.setdefault(prim["name"], prim["color"])
        lang_block = n.get("languages") or {}
        total_size = lang_block.get("totalSize") or 0
        langs = []
        for edge in lang_block.get("edges") or []:
            node = edge.get("node") or {}
            lname = node.get("name")
            if lname and node.get("color"):
                LANG_COLORS.setdefault(lname, node["color"])
            if lname and total_size > 0:
                pct = round(edge.get("size", 0) / total_size * 100)
                if pct > 0:
                    langs.append((lname, pct))
        primary_lang = prim.get("name") or (langs[0][0] if langs else "Code")
        if not langs:
            langs = [(primary_lang, 100)]
        pinned.append(
            {
                "full_name": n["nameWithOwner"],
                "name": n["name"],
                "desc": n.get("description") or "No description provided.",
                "lang": primary_lang,
                "langs": langs,
                "stars": n.get("stargazerCount", 0),
                "updated": format_relative_time(n.get("pushedAt")),
                "url": n.get("url") or f"https://github.com/{n['nameWithOwner']}",
            }
        )
    return pinned or None


def fetch_pinned_via_scrape(requests, headers, by_name):
    """Scrape pinned repository order from the public GitHub profile HTML (no token needed)."""
    resp = requests.get(
        f"https://github.com/{USERNAME}",
        headers={"User-Agent": "profile-readme-bot/1.0"},
        timeout=10,
    )
    if resp.status_code != 200:
        return None
    m = re.search(r"<ol[^>]*js-pinned-items-reorder-list[^>]*>(.*?)</ol>", resp.text, re.S)
    if not m:
        return None
    full_names = re.findall(r'href="/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)"[^>]*class="[^"]*Link[^"]*"', m.group(1))
    if not full_names:
        return None

    pinned = []
    for full_name in full_names[:6]:
        repo_data = by_name.get(full_name.lower())
        if not repo_data:
            rr = requests.get(f"https://api.github.com/repos/{full_name}", headers=headers, timeout=6)
            if rr.status_code == 200:
                repo_data = rr.json()
        if not repo_data:
            repo_data = {"name": full_name.split("/")[-1], "html_url": f"https://github.com/{full_name}"}

        langs = []
        lr = requests.get(f"https://api.github.com/repos/{full_name}/languages", headers=headers, timeout=6)
        if lr.status_code == 200:
            lmap = lr.json()
            total = sum(lmap.values())
            if total > 0:
                langs = [
                    (k, round(v / total * 100))
                    for k, v in sorted(lmap.items(), key=lambda x: -x[1])
                    if round(v / total * 100) > 0
                ]

        primary_lang = repo_data.get("language") or (langs[0][0] if langs else "Code")
        if not langs:
            langs = [(primary_lang, 100)]

        pinned.append(
            {
                "full_name": full_name,
                "name": repo_data.get("name") or full_name.split("/")[-1],
                "desc": repo_data.get("description") or "No description provided.",
                "lang": primary_lang,
                "langs": langs,
                "stars": repo_data.get("stargazers_count", 0),
                "updated": format_relative_time(repo_data.get("pushed_at")),
                "url": repo_data.get("html_url") or f"https://github.com/{full_name}",
            }
        )
    return pinned or None


def fetch_github_data():
    """Fetch pinned repos, profile signal stats, and aggregate language stack."""
    pinned = list(FALLBACK_PINNED)
    stats = dict(FALLBACK_STATS)
    stack = list(FALLBACK_STACK)

    try:
        import requests

        headers = gh_headers()

        # 1. Profile user info
        u_resp = requests.get(f"https://api.github.com/users/{USERNAME}", headers=headers, timeout=8)
        if u_resp.status_code == 200:
            u = u_resp.json()
            stats["repos"] = u.get("public_repos", stats["repos"])
            stats["followers"] = u.get("followers", stats["followers"])

        # 2. All public repos (stars + language aggregation + cache for pinned)
        r_resp = requests.get(
            f"https://api.github.com/users/{USERNAME}/repos?per_page=100&sort=updated",
            headers=headers,
            timeout=10,
        )
        all_repos = r_resp.json() if r_resp.status_code == 200 and isinstance(r_resp.json(), list) else []
        if all_repos:
            stats["stars"] = sum(r.get("stargazers_count", 0) for r in all_repos)
        by_name = {r.get("full_name", "").lower(): r for r in all_repos}

        # 3. Contributions count from public calendar page (no auth needed)
        c_resp = requests.get(
            f"https://github.com/users/{USERNAME}/contributions",
            headers={"User-Agent": "profile-readme-bot/1.0"},
            timeout=10,
        )
        if c_resp.status_code == 200:
            m = re.search(r"([\d,]+)\s+contributions?\s+in the last year", c_resp.text)
            if m:
                stats["contributions"] = int(m.group(1).replace(",", ""))

        # 4. Pinned repositories (GraphQL first when token present, else public profile scrape)
        live_pinned = fetch_pinned_via_graphql(requests, headers) or fetch_pinned_via_scrape(
            requests, headers, by_name
        )
        if live_pinned:
            pinned = live_pinned

        # 5. Aggregate language stack across non-fork repos
        remaining = int(r_resp.headers.get("X-RateLimit-Remaining", "0") or 0)
        own_repos = [r for r in all_repos if not r.get("fork")]
        if own_repos and remaining >= len(own_repos) + 5:
            lang_totals = {}
            for r in own_repos:
                lurl = r.get("languages_url")
                if not lurl:
                    continue
                lr = requests.get(lurl, headers=headers, timeout=6)
                if lr.status_code != 200:
                    break
                for lname, lbytes in lr.json().items():
                    if lname in ("Jupyter Notebook", "TeX", "CMake", "Makefile", "Batchfile"):
                        continue
                    lang_totals[lname] = lang_totals.get(lname, 0) + lbytes
            total_bytes = sum(lang_totals.values())
            if total_bytes > 0:
                ranked = sorted(lang_totals.items(), key=lambda x: -x[1])[:5]
                stack = [(k, max(1, round(v / total_bytes * 100))) for k, v in ranked]
        elif own_repos:
            lang_weights = {}
            for r in own_repos:
                lang = r.get("language")
                if not lang or lang in ("Jupyter Notebook", "TeX"):
                    continue
                lang_weights[lang] = lang_weights.get(lang, 0) + max(1, r.get("size", 1))
            total_w = sum(lang_weights.values())
            if total_w > 0:
                ranked = sorted(lang_weights.items(), key=lambda x: -x[1])[:5]
                stack = [(k, max(1, round(v / total_w * 100))) for k, v in ranked]

    except Exception as e:
        print(f"github fetch partial/skipped: {e}")

    return pinned, stats, stack


# ==============================================================================
# 1 · FEATURED PROJECT CARDS (auto-populated from pinned repos)
# ==============================================================================
def build_donut_ring(cx, cy, r, langs, delay):
    circ = 2 * 3.14159265 * r
    primary_pct = langs[0][1] if langs else 100
    segments = [f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{RULE}" stroke-width="6.5"/>']

    offset = 0.0
    for idx, (lname, pct) in enumerate(langs[:4]):
        if pct <= 0:
            continue
        seg_len = circ * (pct / 100.0)
        color = LANG_COLORS.get(lname, "#58a6ff")
        segments.append(
            f'<circle class="f" {d(delay + 0.12 + idx * 0.06)} cx="{cx}" cy="{cy}" r="{r}" '
            f'fill="none" stroke="{color}" stroke-width="6.5" '
            f'stroke-dasharray="{seg_len:.2f} {circ:.2f}" stroke-dashoffset="{-offset:.2f}" '
            f'transform="rotate(-90 {cx} {cy})"/>'
        )
        offset += seg_len

    segments.append(
        f'<text class="p" {d(delay + 0.22)} x="{cx}" y="{cy + 4}" text-anchor="middle" '
        f'font-family="{MONO}" font-size="12" font-weight="600" fill="{TEXT_MAIN}">{primary_pct}%</text>'
    )
    return "".join(segments)


def render_project_card(i, repo):
    name = repo["name"]
    desc = repo["desc"]
    lang = repo["lang"]
    langs = repo["langs"]
    stars = repo["stars"]
    updated = repo["updated"]

    primary_color = LANG_COLORS.get(lang, "#58a6ff")
    delay = i * 0.08
    desc_lines = wrap_text(desc, 42)[:3]
    desc_svg = "".join(
        f'<text x="24" y="{88 + idx * 19}" font-family="{SANS}" font-size="13" fill="{TEXT_MUTED}">{html.escape(l)}</text>'
        for idx, l in enumerate(desc_lines)
    )

    pill_w = max(56, len(lang) * 7.4 + 20)
    ring_svg = build_donut_ring(REPO_W - 58, 102, 27, langs, delay)
    col = i % 2
    left = 6 if col == 1 else 0
    right = 6 if col == 0 else 0

    body = f"""
<rect x="0.75" y="0.75" width="{REPO_W - 1.5}" height="{REPO_H - 1.5}" rx="12" fill="{BG}" stroke="{BORDER}" stroke-width="1.2"/>

<!-- Top subtle bar -->
<line x1="1" y1="36" x2="{REPO_W - 1}" y2="36" stroke="{RULE}" stroke-width="1"/>
<circle cx="24" cy="18" r="3.5" fill="{primary_color}"/>
<text x="36" y="22" font-family="{MONO}" font-size="11" fill="{TEXT_MUTED}">{html.escape(name)}</text>
<circle cx="{REPO_W - 22}" cy="18" r="3.5" fill="{BORDER}"/>

<g class="r" {d(delay)}>
  <text x="24" y="64" font-family="{SANS}" font-weight="600" font-size="18" fill="{TEXT_MAIN}">{html.escape(name)}</text>
  {desc_svg}

  <!-- Language pill -->
  <rect x="24" y="{REPO_H - 54}" width="{pill_w:.0f}" height="20" rx="10" fill="{primary_color}22" stroke="{primary_color}66" stroke-width="1"/>
  <text x="{24 + pill_w / 2:.1f}" y="{REPO_H - 40.5}" text-anchor="middle" font-family="{MONO}" font-size="10.5" fill="{TEXT_MAIN}">{html.escape(lang)}</text>

  <!-- Footer metadata -->
  <text x="24" y="{REPO_H - 16}" font-family="{MONO}" font-size="11" fill="{TEXT_DIM}">&#9733; {stars}  &#183;  updated {html.escape(updated)}</text>
</g>

<!-- Language breakdown ring -->
{ring_svg}
"""
    if left:
        body = f'<g transform="translate({left:.3f} 0)">{body}</g>'

    filename = f"project-{i + 1}.svg"
    write_svg(filename, REPO_W + left + right, REPO_H + BOTTOM_GAP, body, f"{name}: {desc}")
    return filename


def update_readme_projects(pinned):
    """Sync the <!-- FEATURED_PROJECTS_START --> block in README.md with the currently pinned repos."""
    if not os.path.exists(README_PATH):
        return
    with open(README_PATH, "r", encoding="utf-8") as f:
        readme = f.read()

    rows = []
    for row_start in range(0, len(pinned), 2):
        pair = pinned[row_start : row_start + 2]
        line_tags = "".join(
            f'<a href="{repo["url"]}"><img src="./cards/project-{row_start + j + 1}.svg" '
            f'alt="{html.escape(repo["name"])}" width="49.5%" /></a>'
            for j, repo in enumerate(pair)
        )
        rows.append(f"  {line_tags}")

    block = (
        "<!-- FEATURED_PROJECTS_START -->\n"
        '<p align="center">\n'
        + "<br>\n".join(rows)
        + "\n</p>\n"
        "<!-- FEATURED_PROJECTS_END -->"
    )

    pattern = re.compile(
        r"<!-- FEATURED_PROJECTS_START -->.*?<!-- FEATURED_PROJECTS_END -->",
        re.S,
    )
    if pattern.search(readme):
        updated = pattern.sub(block, readme, count=1)
        if updated != readme:
            with open(README_PATH, "w", encoding="utf-8") as f:
                f.write(updated)
            print("updated README.md Featured Projects block")


# ==============================================================================
# 2 · PROFILE SIGNAL CARD (495x195 — matches streak-stats beside it)
# ==============================================================================
def render_stats_card(stats):
    w, h = 495, 195
    items = [
        ("Stars", f'{stats["stars"]:,}', "#f59e0b"),
        ("Contributions", f'{stats["contributions"]:,}', ACCENT),
        ("Repos", f'{stats["repos"]:,}', "#38bdf8"),
        ("Followers", f'{stats["followers"]:,}', "#34d399"),
    ]

    tiles = []
    tw, th = 216, 56
    gx, gy = 24, 58
    gap_x, gap_y = 15, 12

    for idx, (label, val, color) in enumerate(items):
        col, row = idx % 2, idx // 2
        x = gx + col * (tw + gap_x)
        y = gy + row * (th + gap_y)
        delay = 0.06 * idx
        tiles.append(
            f'<g class="r" {d(delay)}>'
            f'<rect x="{x}" y="{y}" width="{tw}" height="{th}" rx="8" fill="{SURFACE}" stroke="{RULE}" stroke-width="1"/>'
            f'<circle cx="{x + 16}" cy="{y + 20}" r="3" fill="{color}"/>'
            f'<text x="{x + 26}" y="{y + 24}" font-family="{MONO}" font-size="11" fill="{TEXT_MUTED}">{label}</text>'
            f'<text x="{x + 16}" y="{y + 46}" font-family="{SANS}" font-weight="600" font-size="20" fill="{TEXT_MAIN}">{val}</text>'
            f'</g>'
        )

    body = f"""
<rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="10" fill="{BG}" stroke="{BORDER}" stroke-width="1.2"/>

<!-- Header -->
<circle cx="26" cy="24" r="4" fill="{ACCENT}"/>
<text x="38" y="29" font-family="{SANS}" font-weight="600" font-size="15" fill="{TEXT_MAIN}">Profile Signal</text>
<text x="{w - 24}" y="28" text-anchor="end" font-family="{MONO}" font-size="10.5" fill="{TEXT_DIM}">LIVE GITHUB STATS</text>
<line x1="1" y1="44" x2="{w - 1}" y2="44" stroke="{RULE}" stroke-width="1"/>

{''.join(tiles)}
"""
    write_svg(
        "stats.svg",
        w,
        h,
        body,
        f'Profile Signal: {stats["stars"]} stars, {stats["contributions"]} contributions, {stats["repos"]} repos, {stats["followers"]} followers',
    )


# ==============================================================================
# 3 · LANGUAGE STACK CARD (860x280)
# ==============================================================================
def render_stack_card(stack):
    w, h = 860, 280
    pad_x = 32
    bar_total_w = w - pad_x * 2

    # Segmented overview bar
    seg_total = sum(pct for _, pct in stack) or 100
    seg_x = pad_x
    segs = []
    for idx, (lname, pct) in enumerate(stack):
        sw = max(6, bar_total_w * (pct / seg_total))
        if idx == len(stack) - 1:
            sw = max(4, (pad_x + bar_total_w) - seg_x)
        color = LANG_COLORS.get(lname, ACCENT)
        segs.append(
            f'<rect class="gx" {d(0.05 + idx * 0.05)} x="{seg_x:.1f}" y="78" width="{sw:.1f}" height="8" fill="{color}"/>'
        )
        seg_x += sw

    # Individual language rows
    rows = []
    track_x = 172
    track_w = 590

    for idx, (lname, pct) in enumerate(stack[:5]):
        ry = 122 + idx * 32
        color = LANG_COLORS.get(lname, ACCENT)
        fill_w = max(8, track_w * (pct / 100.0))
        delay = 0.08 + idx * 0.07
        rows.append(
            f'<g class="r" {d(delay)}>'
            f'<circle cx="{pad_x + 6}" cy="{ry - 4}" r="4.5" fill="{color}"/>'
            f'<text x="{pad_x + 20}" y="{ry}" font-family="{SANS}" font-weight="600" font-size="13.5" fill="{TEXT_MAIN}">{html.escape(lname)}</text>'
            f'<rect x="{track_x}" y="{ry - 10}" width="{track_w}" height="10" rx="5" fill="{SURFACE}" stroke="{RULE}" stroke-width="0.8"/>'
            f'<rect class="gx" {d(delay + 0.10)} x="{track_x}" y="{ry - 10}" width="{fill_w:.1f}" height="10" rx="5" fill="{color}"/>'
            f'<text x="{w - pad_x}" y="{ry}" text-anchor="end" font-family="{MONO}" font-size="12.5" fill="{TEXT_MUTED}">{pct}%</text>'
            f'</g>'
        )

    body = f"""
<defs>
  <clipPath id="stack-bar-clip">
    <rect x="{pad_x}" y="78" width="{bar_total_w}" height="8" rx="4"/>
  </clipPath>
</defs>

<rect x="0.75" y="0.75" width="{w - 1.5}" height="{h - 1.5}" rx="12" fill="{BG}" stroke="{BORDER}" stroke-width="1.2"/>

<!-- Header -->
<text x="{pad_x}" y="34" font-family="{SANS}" font-weight="600" font-size="17" fill="{TEXT_MAIN}">Language Stack</text>
<text x="{pad_x}" y="52" font-family="{SANS}" font-size="12" fill="{TEXT_MUTED}">Repository-weighted technologies</text>

<text x="{w - pad_x - 10}" y="42" text-anchor="end" font-family="{MONO}" font-size="12" fill="{TEXT_MUTED}">&gt; stack.scan</text>
<text class="cur" x="{w - pad_x}" y="42" text-anchor="end" font-family="{MONO}" font-size="12" fill="{ACCENT}">_</text>

<line x1="1" y1="64" x2="{w - 1}" y2="64" stroke="{RULE}" stroke-width="1"/>

<!-- Segmented overview bar -->
<g clip-path="url(#stack-bar-clip)">
  <rect x="{pad_x}" y="78" width="{bar_total_w}" height="8" fill="{SURFACE}"/>
  {''.join(segs)}
</g>

<!-- Language rows -->
{''.join(rows)}
"""
    summary = ", ".join(f"{k} {v}%" for k, v in stack[:5])
    write_svg("stack.svg", w, h, body, f"Language Stack: {summary}")


def main():
    pinned, stats, stack = fetch_github_data()

    # Remove stale project/repo card files so pin count changes stay clean
    for old in glob.glob(os.path.join(CARDS_DIR, "project-*.svg")) + glob.glob(os.path.join(CARDS_DIR, "repo-*.svg")):
        os.remove(old)

    for i, repo in enumerate(pinned):
        render_project_card(i, repo)

    update_readme_projects(pinned)
    render_stats_card(stats)
    render_stack_card(stack)


if __name__ == "__main__":
    main()
