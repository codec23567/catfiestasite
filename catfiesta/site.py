"""data/ 로 캐릭터 사이트(index.html, categories/*.html)와 upgrades_by_series.txt 를 만든다.

HTML 모양은 예전 build_site.py 와 같다.
"""

import html
import os

from . import forms, model
from .config import SITE_DIR, UPGRADES_BY_SERIES

# ============================================================
# HTML 생성
# ============================================================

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



def build_index(pages):
    tiles = "\n".join(
        f'    <a class="tile" href="categories/{p["slug"]}.html">{esc(p["label"])}</a>'
        for p in pages
    )

    body = f"""<header>
  <a class="home-btn" href="index.html">catfiesta</a>
</header>

<main>
  <div class="grid">
{tiles}
  </div>
</main>"""

    return page("catfiesta", INDEX_CSS, body)


def render_card(name, urls, indent="    "):
    imgs = "\n".join(
        f'{indent}    <img src="{esc(url)}" alt="{esc(name)}" loading="lazy">'
        for url in urls
    )

    return (
        f'{indent}<div class="card">\n'
        f'{indent}  <div class="name">{esc(name)}</div>\n'
        f'{indent}  <div class="forms">\n{imgs}\n{indent}  </div>\n'
        f'{indent}</div>'
    )


def render_pair(left, right):
    slots = [
        render_card(*side, "      ") if side else '      <div class="slot"></div>'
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


def build_category(label, sections):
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

    body = f"""<header>
  <a class="home-btn" href="../index.html">◀ catfiesta</a>
  <h1>{esc(label)}</h1>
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
            item = (character.name, [forms.image_url(character.unit, i) for i in range(counts.get(character.unit, 0))])
            items = sections[-1][1]
            if character.pair and items:
                left = items.pop()
                items.append(("pair", left, item))
            else:
                items.append(item)
        pages.append({"slug": series.slug, "label": series.label, "sections": sections})
    return pages


def upgrades_text(all_series):
    lines = [
        "# ============================================================",
        "# 시리즈별 강화 기록  (자동 생성 — 직접 고치지 말 것)",
        "#   data/series/*.yaml 의 upgrades 를 시리즈·캐릭터 순서대로 모은 것.",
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
    write("index.html", build_index(pages))
    for p in pages:
        write(f"categories/{p['slug']}.html", build_category(p["label"], p["sections"]))
    UPGRADES_BY_SERIES.write_text(upgrades_text(all_series), encoding="utf-8")
    log(f"[완료] 사이트 페이지 {len(pages)}개, 캐릭터 {sum(len(s.characters) for s in all_series)}명")
