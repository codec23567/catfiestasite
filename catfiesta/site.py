"""data/ 로 캐릭터 사이트(index.html, categories/*.html)와 upgrades/ (시리즈별·버전별 강화 기록)를 만든다.

캐릭터 카드마다 진화 사진, 강화 기록, 리뷰 글(육성도·제목·작성자·날짜), 캐릭터 모음집 링크.
첫 화면에는 시리즈 타일(리뷰 수)과 최근 리뷰.
"""

import html
import os

from . import forms, growth, model
from .config import SITE_DIR, UPGRADES_BY_SERIES, UPGRADES_BY_VERSION, UPGRADES_DIR

# ============================================================
# HTML 생성
# ============================================================

RECENT_COUNT = 20   # 첫 화면 '최근 리뷰' 개수

FONT = '-apple-system, "Apple SD Gothic Neo", "Malgun Gothic", sans-serif'

INDEX_CSS = f"""  body {{
    margin: 0;
    font-family: {FONT};
    background: #111318;
    color: #eaeaf0;
    min-height: 100vh;
  }}
  header {{
    padding: 18px 20px;
    border-bottom: 1px solid #2a2d36;
  }}
  .home-btn {{
    color: #eaeaf0;
    text-decoration: none;
    font-weight: bold;
    font-size: 1.2rem;
  }}
  main {{
    max-width: 900px;
    margin: 0 auto;
    padding: 24px 16px 60px;
  }}
  .grid {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 12px;
  }}
  .tile {{
    display: flex;
    align-items: center;
    justify-content: center;
    aspect-ratio: 1.2 / 1;
    background: #000;
    color: #fff;
    text-decoration: none;
    font-weight: bold;
    font-size: 1rem;
    border: 1px solid #2a2d36;
    border-radius: 10px;
    text-align: center;
    padding: 8px;
  }}
  .tile:hover {{
    background: #1a1a1a;
    border-color: #4a4d56;
  }}
  .tile {{
    flex-direction: column;
    gap: 4px;
  }}
  .tile .count {{
    font-size: 0.75rem;
    font-weight: normal;
    color: #8a8da0;
  }}
  h2 {{
    margin: 36px 0 12px;
    font-size: 1.05rem;
    color: #cfd2e0;
    border-bottom: 1px solid #2a2d36;
    padding-bottom: 6px;
  }}
  .recent {{
    list-style: none;
    margin: 0;
    padding: 0;
  }}
  .recent li {{
    padding: 8px 2px;
    border-bottom: 1px solid #1f222a;
    font-size: 0.9rem;
    line-height: 1.5;
  }}
  .recent a {{
    color: #9ec5ff;
    text-decoration: none;
  }}
  .recent a:hover {{
    text-decoration: underline;
  }}
  .recent .meta {{
    color: #8a8da0;
    font-size: 0.8rem;
  }}
  .g {{
    display: inline-block;
    min-width: 2.6em;
    padding: 0 5px;
    margin-right: 4px;
    border-radius: 4px;
    background: #2a2f3d;
    color: #cfd2e0;
    font-size: 0.72rem;
    text-align: center;
  }}
  @media (max-width: 480px) {{
    .grid {{
      grid-template-columns: repeat(2, 1fr);
    }}
  }}"""

CATEGORY_CSS = f"""  body {{
    margin: 0;
    font-family: {FONT};
    background: #111318;
    color: #eaeaf0;
    min-height: 100vh;
  }}
  header {{
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 16px 20px;
    border-bottom: 1px solid #2a2d36;
  }}
  .home-btn {{
    color: #eaeaf0;
    text-decoration: none;
    font-weight: bold;
    font-size: 1.1rem;
    padding: 6px 12px;
    border: 1px solid #3a3d46;
    border-radius: 8px;
  }}
  .home-btn:hover {{
    background: #1c1f27;
  }}
  header h1 {{
    margin: 0;
    font-size: 1.2rem;
    color: #cfd2e0;
  }}
  main {{
    max-width: 900px;
    margin: 0 auto;
    padding: 24px 16px 60px;
  }}
  main.empty {{
    max-width: 700px;
    padding: 40px 20px;
    text-align: center;
  }}
  main p {{
    color: #9a9db0;
    line-height: 1.6;
  }}
  h2 {{
    margin: 32px 0 12px;
    font-size: 1.1rem;
    color: #cfd2e0;
    border-bottom: 1px solid #2a2d36;
    padding-bottom: 6px;
  }}
  h2:first-child {{
    margin-top: 0;
  }}
  .chars {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
    gap: 12px;
  }}
  .card {{
    background: #1a1d24;
    border: 1px solid #2a2d36;
    border-radius: 10px;
    padding: 10px;
    text-align: center;
  }}
  .card .name {{
    font-size: 0.85rem;
    font-weight: bold;
    color: #eaeaf0;
    margin-bottom: 8px;
    word-break: keep-all;
  }}
  .forms {{
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 3px;
  }}
  .forms img {{
    width: 64px;
    height: auto;
    border-top: 2px solid transparent;
    padding-top: 3px;
  }}
  .forms img.sel {{
    border-top-color: #ffffff;
  }}
  main.wide {{
    max-width: 1100px;
  }}
  .pairs {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(min(100%, 400px), 1fr));
    gap: 12px;
  }}
  .pair {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
    padding: 6px;
    background: #15181e;
    border-radius: 12px;
  }}
  @media (max-width: 560px) {{
    .pair {{
      grid-template-columns: 1fr;
    }}
  }}
  header .coll {{
    margin-left: auto;
    color: #9ec5ff;
    font-size: 0.85rem;
    text-decoration: none;
  }}
  .card .top {{
    margin-top: 6px;
    font-size: 0.75rem;
    color: #b8bfcc;
  }}
  .card .top b {{
    color: #ffffff;
  }}
  .card .upg {{
    margin-top: 6px;
    font-size: 0.72rem;
    color: #e0b86a;
  }}
  .reviews {{
    list-style: none;
    margin: 8px 0 0;
    padding: 6px 0 0;
    border-top: 1px solid #2a2d36;
    text-align: left;
  }}
  .reviews li {{
    font-size: 0.78rem;
    line-height: 1.4;
    margin: 0 0 6px;
  }}
  .reviews a, .card .coll {{
    color: #9ec5ff;
    text-decoration: none;
  }}
  .reviews a:hover, .card .coll:hover, header .coll:hover {{
    text-decoration: underline;
  }}
  .reviews .meta {{
    color: #8a8da0;
    font-size: 0.7rem;
    padding-left: 2px;
  }}
  .card .coll {{
    display: block;
    margin-top: 4px;
    font-size: 0.75rem;
    text-align: right;
  }}
  .g {{
    display: inline-block;
    min-width: 2.6em;
    padding: 0 5px;
    margin-right: 4px;
    border-radius: 4px;
    background: #2a2f3d;
    color: #cfd2e0;
    font-size: 0.7rem;
    text-align: center;
  }}"""


def esc(text):
    return html.escape(text, quote=True)


def page(title, css, body, lang_title=None):
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title)}</title>
<style>
{css}
</style>
</head>
<body>

{body}

</body>
</html>
"""



GROUP_SLUGS = {"콜라보": "collab"}


def _group_slug(name, groups):
    return GROUP_SLUGS.get(name) or f"group_{list(groups).index(name) + 1}"


def _groups(pages):
    groups = {}
    for p in pages:
        if p.get("group"):
            groups.setdefault(p["group"], []).append(p)
    return groups


def _tiles(pages, prefix="categories/"):
    return "\n".join(
        f'    <a class="tile" href="{prefix}{p["slug"]}.html">{esc(p["label"])}'
        f'<span class="count">리뷰 {p["reviews"]}</span></a>'
        for p in pages
    )


def build_index(pages, recent=()):
    """메인: 일반 시리즈 타일 + 묶음(콜라보)마다 타일 하나 → categories/collab.html."""
    tiles = _tiles([p for p in pages if not p.get("group")])
    groups = _groups(pages)
    for name, members in groups.items():
        reviews = sum(m["reviews"] for m in members)
        tiles += (f'\n    <a class="tile" href="categories/{_group_slug(name, groups)}.html">{esc(name)} ▸'
                  f'<span class="count">시리즈 {len(members)} · 리뷰 {reviews}</span></a>')
    recent_html = ""
    if recent:
        items = "\n".join(
            f'    <li>{_badge(post.growth)}<a href="{esc(post.url)}" target="_blank" rel="noopener">{esc(post.title or post.url)}</a>'
            f'<div class="meta">{esc(series.label)} · {esc(character.name)} · {esc(_nick(post.author))} · {esc(post.date)}</div></li>'
            for series, character, post in recent
        )
        recent_html = f"""

  <h2>최근 리뷰</h2>
  <ul class="recent">
{items}
  </ul>"""

    body = f"""<header>
  <a class="home-btn" href="index.html">catfiesta</a>
</header>

<main>
  <div class="grid">
{tiles}
  </div>{recent_html}
</main>"""

    return page("catfiesta", INDEX_CSS, body)


def _nick(author):
    """'닉(아이디)' -> '닉'."""
    author = author or ""
    return author.split("(")[0].strip() or author


def _badge(growth_value):
    return f'<span class="g">{esc(growth_value)}</span>' if growth_value else ""


def render_info(info, indent):
    """카드 아래: 강화 기록, 리뷰 글 목록, 캐릭터 모음집 링크."""
    if not info:
        return ""
    out = []
    if info.get("top"):
        out.append(f'{indent}  <div class="top"><b>{esc(info["top"])}</b></div>')
    if info.get("upgrades"):
        out.append(f'{indent}  <div class="upg">{esc(info["upgrades"])}</div>')
    if info.get("posts"):
        lis = "\n".join(
            f'{indent}    <li>{_badge(p.growth)}<a href="{esc(p.url)}" target="_blank" rel="noopener">{esc(p.title or p.url)}</a>'
            f'<div class="meta">{esc(_nick(p.author))} · {esc(p.date)}</div></li>'
            for p in info["posts"]
        )
        out.append(f'{indent}  <ul class="reviews">\n{lis}\n{indent}  </ul>')
    if info.get("collection"):
        out.append(f'{indent}  <a class="coll" href="{esc(info["collection"])}" target="_blank" rel="noopener">캐릭터 모음집({len(info.get("posts") or [])}) ↗</a>')
    return "\n" + "\n".join(out) if out else ""


def render_card(name, urls, info=None, indent="    "):
    sel = (info or {}).get("sel")
    imgs = "\n".join(
        f'{indent}    <img src="{esc(url)}" alt="{esc(name)}" loading="lazy"{" class=\"sel\"" if i == sel else ""}>'
        for i, url in enumerate(urls)
    )

    return (
        f'{indent}<div class="card">\n'
        f'{indent}  <div class="name">{esc(name)}</div>\n'
        f'{indent}  <div class="forms">\n{imgs}\n{indent}  </div>'
        f'{render_info(info, indent)}\n'
        f'{indent}</div>'
    )


def render_pair(left, right):
    slots = [
        render_card(*side, indent="      ") if side else '      <div class="slot"></div>'
        for side in (left, right)
    ]
    return '    <div class="pair">\n' + "\n".join(slots) + "\n    </div>"


def render_items(items):
    """연속된 일반 캐릭터는 .chars 격자로, 연속된 짝은 .pairs 격자로 묶는다."""
    blocks = []

    for item in items:
        kind = "pairs" if item[0] == "pair" else "chars"
        html_item = render_pair(*item[1:]) if kind == "pairs" else render_card(*item)

        if blocks and blocks[-1][0] == kind:
            blocks[-1][1].append(html_item)
        else:
            blocks.append((kind, [html_item]))

    return "\n".join(
        f'  <div class="{kind}">\n' + "\n".join(parts) + "\n  </div>"
        for kind, parts in blocks
    )


def build_group(name, members):
    """묶음(콜라보) 페이지: 그 묶음의 시리즈 타일."""
    body = f"""<header>
  <a class="home-btn" href="../index.html">◀ catfiesta</a>
</header>

<main>
  <h2>{esc(name)}</h2>
  <div class="grid">
{_tiles(members, prefix="")}
  </div>
</main>"""
    return page(f"{name} - catfiesta", INDEX_CSS, body)


def build_category(label, sections, collection="", back=("../index.html", "◀ catfiesta")):
    if sections:
        parts = []
        has_pairs = False

        for subtitle, items in sections:
            heading = f"  <h2>{esc(subtitle)}</h2>\n" if subtitle else ""
            parts.append(heading + render_items(items))
            has_pairs = has_pairs or any(item[0] == "pair" for item in items)

        main_class = ' class="wide"' if has_pairs else ""
        main = f'<main{main_class}>\n' + "\n\n".join(parts) + "\n</main>"
    else:
        main = f"""<main class="empty">
  <p>"{esc(label)}" 카테고리 목록이 여기에 들어갈 예정입니다.</p>
  <p>(내용 준비 중)</p>
</main>"""

    coll_link = (
        f'\n  <a class="coll" href="{esc(collection)}" target="_blank" rel="noopener">디시 모음집 ↗</a>'
        if collection else ""
    )
    body = f"""<header>
  <a class="home-btn" href="{back[0]}">{esc(back[1])}</a>
  <h1>{esc(label)}</h1>{coll_link}
</header>

{main}"""

    return page(f"{label} - catfiesta", CATEGORY_CSS, body)


# ============================================================
# 데이터 -> 페이지 구조
# ============================================================
#   pages = [{"slug", "label", "sections": [[소제목 또는 None, [항목, ...]], ...]}, ...]
#   항목  = (이름, [이미지 주소, ...]) 또는 ("pair", 왼쪽, 오른쪽)

def to_pages(all_series, counts):
    pages = []
    for series in all_series:
        sections = []
        for character in series.characters:
            title = character.section or None
            if not sections or sections[-1][0] != title:
                sections.append([title, []])
            posts = character.live_posts()
            count = counts.get(character.unit, 0)
            info = {
                # 시리즈 모음집 글에 쓰는 사진 (글 기준 최고 육성도의 폼) — 카드에서 그 사진 위에 흰 줄
                "sel": growth.form_index(max((p.growth for p in posts), key=growth.rank), count)[0] if posts and count else None,
                "top": character.top_growth(counts.get(character.unit)),
                "upgrades": ", ".join(f"{u.kind} {u.version}" for u in character.upgrades),
                "posts": character.live_posts(),
                "collection": character.collection if len(character.live_posts()) >= 3 else "",
            }
            item = (character.name, [forms.image_url(character.unit, i) for i in range(counts.get(character.unit, 0))], info)
            items = sections[-1][1]
            if character.pair and items:
                left = items.pop()
                items.append(("pair", left, item))
            else:
                items.append(item)
        pages.append({
            "slug": series.slug, "label": series.label, "sections": sections, "collection": series.collection,
            "group": series.group, "banner": series.banner_url,
            "reviews": sum(len(c.live_posts()) for c in series.characters),
        })
    return pages


def upgrades_text(all_series):
    lines = [
        "# ============================================================",
        "# 시리즈별 강화 기록  (자동 생성 — 직접 고치지 말 것)",
        "#   data/series/*.yaml 의 upgrades 를 시리즈·캐릭터 순서대로 모은 것.",
        "#   버전 순서로 보려면 by_version.txt",
        "#",
        "#   이름 : 강화 버전, 강화 버전 ...   (강화 기록이 있는 캐릭터만 적는다)",
        "# ============================================================",
    ]
    for series in all_series:
        characters = [c for c in series.characters if c.upgrades]
        if not characters:
            continue
        lines += ["", f"[{series.label}]"]
        current = None
        for c in characters:
            if (c.section or None) != current:
                current = c.section or None
                if current:
                    lines.append(f"== {current} ==")
            lines.append(f"{c.name} : {', '.join(f'{u.kind} {u.version}' for u in c.upgrades)}")
    lines += ["", upgrades_summary(all_series)]
    return "\n".join(lines) + "\n"


def upgrades_summary(all_series):
    """'# 초본 38명, 4진 24명 (합계 62명)'. 추가 초본은 초본을 받은 캐릭터에 붙는 것이라 따로 세지 않는다."""
    route = {"초본": "초본", "추가 초본": "초본", "4진": "4진"}
    counted = {}
    for series in all_series:
        for c in series.characters:
            for u in c.upgrades:
                counted.setdefault(route.get(u.kind, u.kind), set()).add((series.slug, c.name))
    total = len(set().union(*counted.values())) if counted else 0
    parts = [f"{k} {len(counted[k])}명" for k in ("초본", "4진") if k in counted]
    return "# " + ", ".join(parts) + f" (합계 {total}명)"


def _version_key(version):
    return tuple(int(x) if x.isdigit() else 0 for x in str(version).split("."))


def _width(text):
    """고정폭 글꼴에서 보이는 폭 (한글은 2칸)."""
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _pad(text, width):
    return text + " " * (width - _width(text))


def upgrades_by_version_text(all_series):
    """같은 강화 기록을 게임 버전 순으로 (오래된 버전 먼저)."""
    by_version = {}
    for series in all_series:
        for c in series.characters:
            for u in c.upgrades:
                by_version.setdefault(u.version, []).append((u.kind, series.label, c.name))
    order = ["초본", "추가 초본", "4진"]
    lines = [
        "# ============================================================",
        "# 버전별 강화 기록  (자동 생성 — 직접 고치지 말 것)",
        "#   by_series.txt 와 같은 내용(data/series/*.yaml 의 upgrades)을 버전 순으로 모은 것.",
        "#",
        "#   [버전]  (그 버전의 강화 수)",
        "#   종류  시리즈  이름",
        "# ============================================================",
    ]
    for version in sorted(by_version, key=_version_key):
        items = sorted(by_version[version], key=lambda x: (order.index(x[0]) if x[0] in order else 9))
        lines += ["", f"[{version}]  ({len(items)})"]
        kind_w = max(_width(k) for k, _, _ in items)
        series_w = max(_width(sr) for _, sr, _ in items)
        lines += [f"{_pad(kind, kind_w)}  {_pad(series, series_w)}  {name}" for kind, series, name in items]
    lines += ["", upgrades_summary(all_series)]
    return "\n".join(lines) + "\n"


def write(path, text):
    full = os.path.join(SITE_DIR, path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as f:
        f.write(text)


def build(refresh_images=False, log=print):
    all_series = model.load_all()
    counts = forms.ensure([c.unit for s in all_series for c in s.characters], refresh=refresh_images)
    for s in all_series:
        for c in s.characters:
            if not counts.get(c.unit):
                log(f"[경고] {s.label} {c.name}: 이미지 폴더 {c.unit} 에 이미지가 없습니다")
    pages = to_pages(all_series, counts)
    recent = sorted(
        ((s, c, p) for s in all_series for c in s.characters for p in c.live_posts() if p.date),
        key=lambda x: (x[2].date, x[2].no), reverse=True,
    )[:RECENT_COUNT]
    write("index.html", build_index(pages, recent))
    groups = _groups(pages)
    for name, members in groups.items():
        write(f"categories/{_group_slug(name, groups)}.html", build_group(name, members))
    for p in pages:
        back = (f"{_group_slug(p['group'], groups)}.html", f"◀ {p['group']}") if p.get("group") else ("../index.html", "◀ catfiesta")
        write(f"categories/{p['slug']}.html", build_category(p["label"], p["sections"], p["collection"], back))
    UPGRADES_DIR.mkdir(exist_ok=True)
    UPGRADES_BY_SERIES.write_text(upgrades_text(all_series), encoding="utf-8")
    UPGRADES_BY_VERSION.write_text(upgrades_by_version_text(all_series), encoding="utf-8")
    log(f"[완료] 사이트 페이지 {len(pages)}개, 캐릭터 {sum(len(s.characters) for s in all_series)}명")
