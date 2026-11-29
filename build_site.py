"""
characters.txt 로 index.html 과 categories/*.html 을 만든다.

사용법
    python3 build_site.py                 # characters.txt 로 생성
    python3 build_site.py 다른파일.txt    # 다른 목록 파일로 생성

페이지 순서, 캐릭터 순서, 이미지 번호는 모두 characters.txt 에서 관리한다.
(형식 설명은 characters.txt 맨 위 주석 참고)
"""

import html
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LIST = "characters.txt"
UPGRADES_LIST = "upgrades.txt"
UPGRADES_BY_SERIES = "upgrades_by_series.txt"

# 이미지 주소: IMAGE_URL.format(번호=폴더 번호, 폼=png 번호)
#   폴더 안의 0.png, 1.png, 2.png ... 를 없는 번호가 나올 때까지 전부 폼 이미지로 쓴다.
IMAGE_URL = "https://raw.githubusercontent.com/shadowgao42/nyankodb/main/img/u/{번호}/{폼}.png"
MAX_FORMS = 10
TIMEOUT = 20

# ============================================================
# 목록 읽기
# ============================================================
#   pages = [{"slug", "label", "sections": [[소제목 또는 None, [항목, ...]], ...]}, ...]
#   항목  = 캐릭터 (이름, 폴더 번호)  -> resolve_images 후 (이름, [이미지 주소, ...])
#           또는 짝 ("pair", 왼쪽 캐릭터 또는 None, 오른쪽 캐릭터 또는 None)

PAGE_PATTERN = re.compile(r"\[([A-Za-z0-9_-]+)\]\s*(.+)")
SUBTITLE_PATTERN = re.compile(r"==\s*(.+?)\s*==")


class ListError(Exception):
    pass


def parse_character(text, where):
    parts = [part.strip() for part in text.split(":")]

    if len(parts) != 2 or not parts[0]:
        raise ListError(f"{where}: '이름 : 번호' 형식이 아닙니다 -> {text!r}")

    name, number = parts

    if not number.isdigit():
        raise ListError(f"{where}: 번호는 숫자여야 합니다 -> {number!r}")

    return name, int(number)


def load_list(path):
    pages = []

    with open(path, encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            where = f"{os.path.basename(path)} {line_no}번째 줄"

            if not line or line.startswith("#"):
                continue

            header = PAGE_PATTERN.fullmatch(line)
            if header:
                slug, label = header.groups()
                if any(p["slug"] == slug for p in pages):
                    raise ListError(f"{where}: 페이지 '{slug}' 가 두 번 나옵니다")
                pages.append({"slug": slug, "label": label.strip(), "sections": [[None, []]]})
                continue

            if not pages:
                raise ListError(f"{where}: 첫 페이지 [slug] 탭이름 보다 앞에 내용이 있습니다")

            sections = pages[-1]["sections"]

            subtitle = SUBTITLE_PATTERN.fullmatch(line)
            if subtitle:
                if sections == [[None, []]]:
                    sections.clear()
                sections.append([subtitle.group(1), []])
                continue

            if "|" in line:
                sides = [side.strip() for side in line.split("|")]
                if len(sides) != 2:
                    raise ListError(f"{where}: 짝은 '왼쪽 | 오른쪽' 두 칸이어야 합니다")
                left, right = (None if side == "-" else parse_character(side, where) for side in sides)
                if left is None and right is None:
                    raise ListError(f"{where}: 짝의 양쪽이 모두 비어 있습니다")
                sections[-1][1].append(("pair", left, right))
            else:
                sections[-1][1].append(parse_character(line, where))

    for p in pages:
        p["sections"] = [s for s in p["sections"] if s[0] is not None or s[1]]

    return pages


def load_upgrades(path):
    """upgrades.txt -> [(버전, 이름, 강화), ...]"""
    upgrades = []
    version = None

    with open(path, encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            where = f"{os.path.basename(path)} {line_no}번째 줄"

            if not line or line.startswith("#"):
                continue

            header = re.fullmatch(r"\[(.+)\]", line)
            if header:
                version = header.group(1).strip()
                continue

            if version is None:
                raise ListError(f"{where}: 첫 [버전] 보다 앞에 내용이 있습니다")

            parts = [part.strip() for part in line.split(":")]
            if len(parts) != 2 or not all(parts):
                raise ListError(f"{where}: '이름 : 강화' 형식이 아닙니다 -> {line!r}")

            upgrades.append((version, *parts))

    return upgrades


def page_characters(page):
    """페이지의 (소제목 또는 None, 캐릭터 이름) 을 화면 순서대로 (짝은 왼쪽, 오른쪽 순)"""
    for subtitle, items in page["sections"]:
        for item in items:
            sides = item[1:] if item[0] == "pair" else (item,)
            for side in sides:
                if side:
                    yield subtitle, side[0]


def check_upgrades(pages):
    """
    upgrades.txt 의 이름이 characters.txt 에 정확히 한 명으로 있는지,
    한 버전 안에서 시리즈(characters.txt) 순서대로 적혀 있는지 확인하고,
    시리즈별로 다시 묶은 upgrades_by_series.txt 를 만든다.
    """
    path = os.path.join(BASE_DIR, UPGRADES_LIST)

    if not os.path.exists(path):
        return

    counts = {}
    for name, _ in characters_of(pages):
        counts[name] = counts.get(name, 0) + 1

    position = {}
    for page in pages:
        for _, name in page_characters(page):
            position.setdefault(name, len(position))

    by_name = {}
    previous = (None, -1, None)
    for version, name, kind in load_upgrades(path):
        prev_version, prev_pos, prev_name = previous
        pos = position.get(name, -1)
        if version == prev_version and 0 <= pos < prev_pos:
            print(f"[경고] {UPGRADES_LIST} [{version}] '{name}' 이(가) '{prev_name}' 보다 뒤에 있습니다 (시리즈 순서와 다름)")
        if pos >= 0:
            previous = (version, pos, name)
        elif version != prev_version:
            previous = (version, -1, None)

        if counts.get(name, 0) == 0:
            print(f"[경고] {UPGRADES_LIST} [{version}] '{name}' 은(는) characters.txt 에 없는 이름입니다")
        elif counts[name] > 1:
            print(f"[경고] {UPGRADES_LIST} [{version}] '{name}' 은(는) characters.txt 에 {counts[name]}명 있어 구분되지 않습니다")
        by_name.setdefault(name, []).append(f"{kind} {version}")

    lines = [
        "# ============================================================",
        f"# 시리즈별 강화 기록  (자동 생성 — 직접 고치지 말 것)",
        f"#   {UPGRADES_LIST} 를 characters.txt 의 페이지·캐릭터 순서대로 다시 묶은 것.",
        f"#   내용을 바꾸려면 {UPGRADES_LIST} 를 고치고 build_site.py 를 실행한다.",
        "#",
        "#   이름 : 강화 버전, 강화 버전 ...   (강화 기록이 있는 캐릭터만 적는다)",
        "# ============================================================",
    ]

    for page in pages:
        names = [(subtitle, name) for subtitle, name in page_characters(page) if name in by_name]
        if not names:
            continue

        lines += ["", f"[{page['label']}]"]
        current = None
        for subtitle, name in names:
            if subtitle != current:
                current = subtitle
                if subtitle:
                    lines.append(f"== {subtitle} ==")
            lines.append(f"{name} : {', '.join(by_name[name])}")

    write(UPGRADES_BY_SERIES, "\n".join(lines) + "\n")


# ============================================================
# 이미지 확인: 폴더마다 실제로 있는 폼 이미지 주소 목록
# ============================================================

def image_exists(url, retries=5):
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "catfiesta-build"})

    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT):
                return True
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return False
            # 요청이 너무 많거나(429) 서버 오류(5xx)면 잠시 쉬었다가 다시 시도
            if (e.code == 429 or e.code >= 500) and attempt < retries - 1:
                time.sleep(2 ** attempt)
                continue
            raise
        except (urllib.error.URLError, OSError):
            # 연결이 잠깐 끊긴 경우에도 다시 시도
            if attempt < retries - 1:
                time.sleep(2 ** attempt)
                continue
            raise


def folder_images(number):
    urls = []

    for form in range(MAX_FORMS):
        url = IMAGE_URL.format(번호=number, 폼=form)
        if not image_exists(url):
            break
        urls.append(url)

    return urls


def characters_of(pages):
    for p in pages:
        for _, items in p["sections"]:
            for item in items:
                if item[0] == "pair":
                    yield from (side for side in item[1:] if side)
                else:
                    yield item


def resolve_images(pages):
    """캐릭터의 폴더 번호를 실제 이미지 주소 목록으로 바꾼다."""
    numbers = sorted({number for _, number in characters_of(pages)})
    print(f"[확인] 이미지 폴더 {len(numbers)}개 확인 중...")

    with ThreadPoolExecutor(max_workers=4) as pool:
        images = dict(zip(numbers, pool.map(folder_images, numbers)))

    for _, number in characters_of(pages):
        if not images[number]:
            print(f"[경고] 폴더 {number} 에 이미지가 없습니다")

    def convert(character):
        return (character[0], images[character[1]]) if character else None

    for p in pages:
        for section in p["sections"]:
            section[1] = [
                ("pair", convert(item[1]), convert(item[2])) if item[0] == "pair" else convert(item)
                for item in section[1]
            ]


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


def write(path, text):
    with open(os.path.join(BASE_DIR, path), "w", encoding="utf-8") as f:
        f.write(text)


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(BASE_DIR, DEFAULT_LIST)

    try:
        pages = load_list(path)
    except ListError as e:
        sys.exit(f"[오류] {e}")

    if not pages:
        sys.exit(f"[오류] {path} 에 페이지가 하나도 없습니다")

    try:
        check_upgrades(pages)
    except ListError as e:
        sys.exit(f"[오류] {e}")

    try:
        resolve_images(pages)
    except (urllib.error.URLError, OSError) as e:
        sys.exit(f"[오류] 이미지 서버에 접속하지 못했습니다 (파일은 바꾸지 않았습니다): {e}")

    os.makedirs(os.path.join(BASE_DIR, "categories"), exist_ok=True)
    write("index.html", build_index(pages))

    for p in pages:
        write(f"categories/{p['slug']}.html", build_category(p["label"], p["sections"]))

    known = {f"{p['slug']}.html" for p in pages}
    for name in sorted(os.listdir(os.path.join(BASE_DIR, "categories"))):
        if name.endswith(".html") and name not in known:
            print(f"[알림] 목록에 없는 페이지 파일이 남아 있습니다: categories/{name}")

    count = sum(1 for _ in characters_of(pages))
    print(f"[완료] index.html + categories/*.html {len(pages)}개, 캐릭터 {count}명")


if __name__ == "__main__":
    main()
