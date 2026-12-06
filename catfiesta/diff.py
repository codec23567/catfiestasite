"""올리기 대기 모음집이 '무엇이 바뀌는지' 사람이 읽을 문장으로 만든다.

비교 기준은 마지막으로 올린 본문 (state/published/<키>.txt).
아직 없으면 디시에 실제로 올라가 있는 글을 한 번 가져와 기준으로 저장한다.
"""

import html
import re

from . import dcurl, livecheck, model
from .config import STATE_DIR

BASE_DIR = STATE_DIR / "published"

_IMG = re.compile(r'<img\b[^>]*?(?:data-original|src)="([^"]+)"')
_UNIT = re.compile(r"/img/u/(\d+)/(\d+)\.png")
_LINK = re.compile(r'href="([^"]+)"[^>]*><b>([^<]*)</b>')
_HEADING = re.compile(r'font-weight:\s*700;?">([^<]+)<')
_LNK = re.compile(r"class='lnk' href=\"(https://m\.dcinside\.com/board/[\w-]+/\d+)\"")


def _path(key):
    return BASE_DIR / (key.replace(":", "_") + ".txt")


def save_base(target):
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    _path(target.key).write_text(target.body, encoding="utf-8")


def load_base(target):
    """마지막으로 올린 본문. 없으면 디시 글을 가져와 저장해 둔다."""
    path = _path(target.key)
    if path.exists():
        return path.read_text(encoding="utf-8")
    if not target.url:
        return ""
    live = livecheck.fetch_body(target.url)
    # 예전 OG 카드 형식으로 올라가 있는 캐릭터 모음집은 줄 형식으로 바꿔 저장한다
    body = _live_lines(live) if target.kind != "html" and "og-div" in live else live
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return body


_OG_BLOCK = re.compile(r'<div class="og-div.*?</a>\s*</div>', re.S)
_LNK_TAG = re.compile(r"(<a class='lnk' href=\"[^\"]+\"[^>]*>.*?</a>)", re.S)


def _live_lines(body):
    """디시 캐릭터 모음집 HTML -> 우리 줄 형식 (제목 줄, 주소 줄).

    손으로 꾸민 글은 제목 모양이 제각각이라, 링크 사이에 있는 글자를 모두 제목으로 본다.
    (미리보기 카드 안의 글자는 뺀다)
    """
    tokens = []
    body = _OG_BLOCK.sub("", body)
    for part in _LNK_TAG.split(body):
        if link := _LNK.search(part):
            if link.group(1) not in tokens:
                tokens.append(link.group(1))
            continue
        text = html.unescape(re.sub(r"<[^>]+>", "", part)).replace("​", "")
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            tokens.append(text)
    return "\n".join(tokens)


# ------------------------------------------------------------
# 시리즈 모음집
# ------------------------------------------------------------

def _series_entries(body):
    """[{name, unit, form, links:[(url, text)]}] — 이미지 하나 = 캐릭터 하나."""
    entries = []
    chunks = re.split(r"(?=<img\b)", body)
    for chunk in chunks:
        img = _IMG.search(chunk)
        if not img:
            continue
        unit = form = None
        if m := _UNIT.search(img.group(1)):
            unit, form = int(m.group(1)), int(m.group(2))
        links = [(url, html.unescape(text)) for url, text in _LINK.findall(chunk)]
        if not links and "모음집 링크를 입력해주세요" not in chunk:
            continue   # 링크 없는 사진 (시리즈 소개 배너 등)
        name = links[0][1] if links else ""
        if len(links) >= 2 and name.endswith("1"):
            name = name[:-1]
        if not links and (m := re.search(r"<b>([^<]+)</b> 모음집 링크를 입력해주세요", chunk)):
            name = html.unescape(m.group(1))
        entries.append({"name": name, "unit": unit, "form": form, "links": links})
    return entries


def _match(old_entries, new):
    urls = {u for u, _ in new["links"]}
    for old in old_entries:
        if urls & {u for u, _ in old["links"]}:
            return old
    for old in old_entries:
        if new["unit"] is not None and old["unit"] == new["unit"]:
            return old
    for old in old_entries:
        if old["name"].replace(" ", "") == new["name"].replace(" ", ""):
            return old
    return None


def _link_words(entry):
    links = entry["links"]
    if not links:
        return "링크 없음 (모음집 필요)"
    if len(links) == 1:
        return "링크 1개"
    return f"링크 {len(links)}개"


def series_changes(old_body, new_body, titles, collections):
    old_entries, new_entries = _series_entries(old_body), _series_entries(new_body)
    lines = []
    used = []
    for new in new_entries:
        old = _match([o for o in old_entries if o not in used], new)
        name = new["name"] or "?"
        if old is None:
            lines.append(f"➕ {name} 추가 ({_describe_links(new, titles, collections)})")
            continue
        used.append(old)
        if old["name"] and new["name"] and old["name"] != new["name"]:
            lines.append(f"✏️ 이름 {old['name']} → {new['name']}")
        if not new["links"]:
            lines.append(f"⛔ {name}: 글이 3개 이상이라 캐릭터 모음집 링크가 필요해요 (/모음집 으로 등록)")
            continue
        old_urls = [u for u, _ in old["links"]]
        new_urls = [u for u, _ in new["links"]]
        if old_urls != new_urls:
            added = [u for u in new_urls if u not in old_urls]
            removed = [u for u in old_urls if u not in new_urls]
            if any(u in collections for u in new_urls) and not any(u in collections for u in old_urls):
                lines.append(f"🔗 {name}: 개별 링크 → 캐릭터 모음집 링크로 바뀜")
            elif any(u in collections for u in old_urls) and not any(u in collections for u in new_urls):
                lines.append(f"🔗 {name}: 캐릭터 모음집 링크 → 개별 링크 ({_link_words(new)})")
            else:
                for u in added:
                    lines.append(f"🔗 {name}: 새 글 「{titles.get(u, u)}」")
                for u in removed:
                    lines.append(f"🔗 {name}: 빠지는 글 「{titles.get(u, u)}」")
                if not added and not removed:
                    lines.append(f"🔗 {name}: 링크 순서 바뀜")
        if old["form"] is not None and new["form"] is not None and old["form"] != new["form"]:
            lines.append(f"🖼️ {name}: 이미지 {old['form'] + 1}폼 → {new['form'] + 1}폼")
    for old in old_entries:
        if old not in used:
            lines.append(f"➖ {old['name'] or '?'} 빠짐")
    # 양쪽에 다 있는 캐릭터의 순서가 바뀌었는지
    pairs = []
    for new in new_entries:
        old = _match(old_entries, new)
        if old is not None:
            pairs.append((old_entries.index(old), new["name"] or old["name"] or "?"))
    if [i for i, _ in pairs] != sorted(i for i, _ in pairs):
        lines.append("🔀 순서 바뀜: " + " · ".join(n for _, n in pairs))
    return lines


def _describe_links(entry, titles, collections):
    urls = [u for u, _ in entry["links"]]
    if not urls:
        return "모음집 필요"
    if urls[0] in collections:
        return "캐릭터 모음집 링크"
    return ", ".join(f"「{titles.get(u, u)}」" for u in urls)


# ------------------------------------------------------------
# 캐릭터 모음집
# ------------------------------------------------------------

_LIST_TOKEN = re.compile(
    _HEADING.pattern + r'|href="(https://m\.dcinside\.com/board/[\w-]+/\d+)"[^>]*>\s*<b>'
)


def _outline(body):
    """캐릭터 모음집 본문 -> (형식, 제목 목록, 주소 목록).

    형식: "og"   예전 OG 카드 형식 (줄 형식 텍스트로 저장된 것)
          "list" 제목·작성자·날짜 목록 형식 (HTML)
    """
    if "<" not in body:
        lines = [l for l in body.split("\n") if l.strip()]
        return "og", [l for l in lines if not l.startswith("http")], [l for l in lines if l.startswith("http")]
    heads, urls = [], []
    for match in _LIST_TOKEN.finditer(body):
        if match.group(1):
            heads.append(html.unescape(match.group(1)).strip())
        elif match.group(2) not in urls:
            urls.append(match.group(2))
    return "list", heads, urls


def list_changes(old_body, new_body, titles):
    old_format, old_heads, old_urls = _outline(old_body)
    _, new_heads, new_urls = _outline(new_body)
    result = []
    if old_format == "og":
        result.append("🔄 형식 변경: OG 카드 → 제목·작성자·날짜 목록")
    for u in new_urls:
        if u not in old_urls:
            result.append(f"➕ 새 글 「{titles.get(u, u)}」")
    for u in old_urls:
        if u not in new_urls:
            result.append(f"➖ 빠지는 글 「{titles.get(u, u)}」")
    if old_heads != new_heads:
        result.append(f"✏️ 제목 {' / '.join(old_heads) or '(없음)'} → {' / '.join(new_heads) or '(없음)'}")
    old_imgs = [f"{int(m[1])+1}진 사진" for m in _UNIT.findall(old_body)] if old_format == "list" else []
    new_imgs = [f"{int(m[1])+1}진 사진" for m in _UNIT.findall(new_body)]
    if old_imgs != new_imgs:
        result.append(f"🖼️ 캐릭터 사진 {' / '.join(old_imgs) or '(없음)'} → {' / '.join(new_imgs) or '(없음)'}")
    if not result and old_urls != new_urls:
        result.append("🔀 글 순서 바뀜")
    if not result:
        result.append("✏️ 글 정보(제목·작성자·날짜)나 글자 모양이 바뀜")
    return result


# ------------------------------------------------------------

_DIV_TEXT = re.compile(r"<div>([^<]*?)\s*</div>")
_EDIT_LINE = re.compile(r"(\{\{수정시각\}\}|\d+\. \d+\. \d+ \d+시 \d+분) 수정")


def _lineup_lines(body):
    """라인업 글 -> [(시리즈, 줄)] (수정 시각 줄·구분선 제외)."""
    out, series = [], ""
    for raw in _DIV_TEXT.findall(body):
        text = html.unescape(raw).strip()
        if not text or text.startswith("─") or _EDIT_LINE.search(text):
            continue
        if text.startswith("<") and text.endswith(">"):
            series = text[1:-1]
            continue
        out.append((series, text))
    return out


def lineup_changes(old_body, new_body, all_series=None):
    """라인업 글 변경. 예전 줄임 이름(베카 등)은 캐릭터 별칭으로 맞춰서 '이름 변경'으로 보여준다."""
    all_series = all_series or model.load_all()
    canonical = {}
    for series in all_series:
        for c in series.characters:
            for n in c.names():
                canonical.setdefault(n.replace(" ", ""), c.dc_name)

    def split(line):
        name, mark = (line[:-5], " (4진)") if line.endswith(" (4진)") else (line, "")
        return name, mark

    old, new = _lineup_lines(old_body), _lineup_lines(new_body)
    counts_old = [t for _, t in old if re.match(r"(초본|4진) \d+개", t)]
    counts_new = [t for _, t in new if re.match(r"(초본|4진) \d+개", t)]
    old = [(s, t) for s, t in old if t not in counts_old]
    new = [(s, t) for s, t in new if t not in counts_new]
    new_keys = {split(t)[0]: (s, t) for s, t in new}
    seen, result = set(), []
    for s, t in old:
        name, mark = split(t)
        canon = canonical.get(name.replace(" ", ""), name)
        if canon in new_keys:
            seen.add(canon)
            new_t = new_keys[canon][1]
            if new_t != t:
                result.append(f"✏️ {t} → {new_t}")
        else:
            result.append(f"➖ {t} ({s})")
    for name, (s, t) in new_keys.items():
        if name not in seen:
            result.append(f"➕ {t} ({s})")
    if counts_old != counts_new:
        result.append(f"🔢 {' / '.join(counts_old)} → {' / '.join(counts_new)}")
    old_series = list(dict.fromkeys(s for s, _ in old if s))
    new_series = list(dict.fromkeys(s for s, _ in new if s))
    if old_series != new_series:
        result.append(f"✏️ 시리즈 제목 {' / '.join(old_series)} → {' / '.join(new_series)}")
    old_links, new_links = _links(old_body), _links(new_body)
    for link in old_links:
        if link not in new_links:
            result.append(f"🔗➖ {link[1]} ({link[0]})")
    for link in new_links:
        if link not in old_links:
            result.append(f"🔗➕ {link[1]} ({link[0]})")
    result.append("🕒 수정 시각 줄은 올리는 순간의 시각으로 바뀜")
    return result


_ANCHOR = re.compile(r"<a [^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>", re.S)


def _links(body):
    """글 안의 링크 [(주소, 글자)]."""
    return [(html.unescape(u), html.unescape(re.sub(r"<[^>]+>", "", t)).strip()) for u, t in _ANCHOR.findall(body)]


_VERSION = re.compile(r"^\d+\.\d+$")


def _version_lines(body):
    """버전 목록 글 -> [(버전, '이름 (종류)')]."""
    out, version = [], ""
    for raw in re.findall(r"<div>([^<]*)</div>", body):
        text = html.unescape(raw).strip()
        if _VERSION.match(text):
            version = text
        elif text.startswith("•"):
            out.append((version, text.lstrip("• ").strip()))
    return out


def versions_changes(old_body, new_body, all_series=None):
    all_series = all_series or model.load_all()
    canonical = {}
    for series in all_series:
        for c in series.characters:
            for n in c.names():
                canonical.setdefault(n.replace(" ", ""), c.dc_name)

    def key(version, line):
        m = re.match(r"(.*) \((.+)\)$", line)
        name, kind = (m.group(1), m.group(2)) if m else (line, "")
        return version, canonical.get(name.replace(" ", ""), name), kind

    old = {key(v, l): (v, l) for v, l in _version_lines(old_body)}
    new = {key(v, l): (v, l) for v, l in _version_lines(new_body)}
    result = []
    for k, (v, l) in old.items():
        if k in new and new[k][1] != l:
            result.append(f"✏️ {v} {l} → {new[k][1]}")
        elif k not in new:
            result.append(f"➖ {v} {l}")
    result += [f"➕ {v} {l}" for k, (v, l) in new.items() if k not in old]
    if not result and old_body != new_body:
        result.append("🔀 순서나 글자 모양만 바뀜")
    return result


_SERIES_HEAD = re.compile(r'<span style="font-size: ?28px;?">(.*?)</span>\s*<div style="font-size: ?28px;?"><br\s*/?></div>', re.S)


def reviews_changes(old_body, new_body, titles, collections, all_series):
    """리뷰 모음집: 시리즈 머리글 비교 + 캐릭터 줄은 시리즈 모음집과 같은 방식.
    예전 짧은 이름(베카 등)은 별칭으로 맞춰서 '이름 변경'으로 보여준다."""
    def heads(body):
        return [html.unescape(re.sub(r"<[^>]+>", "", h)).strip() for h in _SERIES_HEAD.findall(body)]
    lines = []
    old_heads, new_heads = heads(old_body), heads(new_body)
    if old_heads != new_heads:
        lines.append(f"✏️ 시리즈 머리글 {' / '.join(old_heads)} → {' / '.join(new_heads)}")
    canonical = {n.replace(" ", ""): c.dc_name for s in all_series for c in s.characters for n in c.names()}
    for line in series_changes(_SERIES_HEAD.sub("", old_body), _SERIES_HEAD.sub("", new_body), titles, collections):
        if line.startswith("✏️ 이름 ") and " → " in line:
            a, b = line[len("✏️ 이름 "):].split(" → ", 1)
            if canonical.get(a.replace(" ", "")) == b:
                line = f"✏️ 이름 {a} → {b} (사이트 이름)"
        lines.append(line)
    return lines


def _is_post(url):
    try:
        dcurl.post_no(url)
        return True
    except ValueError:
        return False


def _drop_links(body, post_nos):
    """정리글처럼 캐릭터가 아닌 링크를 본문에서 지운다 (시리즈 글 비교용)."""
    if not post_nos:
        return body
    pattern = "|".join(str(n) for n in post_nos)
    return re.sub(rf'<a [^>]*href="[^"]*/(?:{pattern})"[^>]*>.*?</a>', "", body, flags=re.S)


def collab_changes(old_body, new_body):
    """콜라보 리뷰 모음집: 시리즈 링크 추가·삭제·이름 변경, 배너 사진 수."""
    old, new = _links(old_body), _links(new_body)
    old_by = {u: t for u, t in old}
    new_by = {u: t for u, t in new}
    lines = []
    for u, t in new:
        if u not in old_by:
            lines.append(f"➕ {t}")
        elif old_by[u] != t:
            lines.append(f"✏️ {old_by[u]} → {t}")
    lines += [f"➖ {t}" for u, t in old if u not in new_by]
    if [u for u, _ in old if u in new_by] != [u for u, _ in new if u in old_by]:
        lines.append("🔀 순서 바뀜")
    o, n = _IMG.findall(old_body), _IMG.findall(new_body)
    if o != n:
        lines.append(f"🖼️ 배너 사진 바뀜 ({len(o)}장 → {len(n)}장)")
    return lines


def describe(target, all_series=None):
    """대기 모음집 하나의 변경 내용 (문장 목록). 기준을 못 가져오면 그 사실을 적는다."""
    all_series = all_series or model.load_all()
    titles = {p.url: p.title or str(p.no) for s in all_series for c in s.characters for p in c.posts}
    collections = {c.collection for s in all_series for c in s.characters if c.collection}
    try:
        base = load_base(target)
    except Exception as e:  # noqa: BLE001
        return [f"(지금 올라간 글을 가져오지 못해 비교하지 못했어요: {e})"]
    if target.kind == "reviews":
        changes = reviews_changes(base, target.body, titles, collections, all_series)
    elif target.kind == "versions":
        changes = versions_changes(base, target.body, all_series)
    elif target.kind == "lineup":
        changes = lineup_changes(base, target.body, all_series)
    elif target.kind == "collab":
        changes = collab_changes(base, target.body)
    elif target.kind == "html":
        series = next((s for s in all_series if f"series:{s.slug}" == target.key), None)
        notes = {dcurl.post_no(n["url"]): n["title"] for n in (series.notes if series else [])}
        old_body, new_body = _drop_links(base, notes), _drop_links(target.body, notes)
        changes = series_changes(old_body, new_body, titles, collections)
        old_notes = {dcurl.post_no(u) for u, _ in _links(base) if _is_post(u)} & set(notes)
        for no, title in notes.items():
            if no not in old_notes:
                changes.append(f"📎 정리글 추가: {title}")
    else:
        changes = list_changes(base, target.body, titles)
    return changes or ["✏️ 글자 모양만 바뀜 (손으로 넣은 꾸밈이나 디시콘은 사라져요)"]
