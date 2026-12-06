"""모음집 게시글 본문 만들기.

시리즈 모음집 (HTML 모드로 통째로 교체)
    캐릭터마다  [폼 이미지] + [링크 줄] + [빈 줄]  을 시리즈 순서대로 잇는다.
    링크 줄은 삭제되지 않은 글 수에 따라 (예전 시트 수식과 같은 규칙):
        0개   : 캐릭터를 넣지 않음
        1개   : 이름 -> 글
        2개   : 이름1 -> 첫 글 / 2 -> 둘째 글
        3개 이상 : 이름 -> 캐릭터 모음집 (모음집이 없으면 경고, 올리기 막음)
    이미지는 정렬 후 맨 앞 글(가장 높은 육성도)의 육성도로 폼을 고른다.

캐릭터 모음집 (HTML 모드로 통째로 교체)
    삭제되지 않은 글이 3개 이상이고 모음집 주소가 있을 때만 만든다.
    육성도별로 '이름(육성도)' 제목을 달고, 그 아래 글마다 제목(링크)·작성자·작성날짜를 적는다.
    (글이 삭제돼 3개 미만이 되면 모음집 글은 건드리지 않는다)
"""

import hashlib
from dataclasses import dataclass, field
from html import escape

from . import growth
from .forms import image_url

LINK_STYLE = "font-size: 22px;"
SPACER = '<div style="font-size:33px;"><br></div>'
MISSING_COLLECTION = "모음집 링크를 입력해주세요"


@dataclass
class Target:
    """디시에 올릴 게시글 하나."""
    key: str            # series:<slug> / character:<slug>:<unit> / lineup
    kind: str           # "html" (시리즈 모음집), "list" (캐릭터 모음집), "lineup" (초본/4진 라인업). 모두 HTML 로 올린다
    url: str            # 수정할 게시글
    label: str          # 사람이 읽을 이름
    body: str
    warnings: list = field(default_factory=list)
    blocked: bool = False   # 경고 때문에 올리면 안 되는 상태

    @property
    def digest(self):
        return hashlib.sha256(self.body.encode("utf-8")).hexdigest()[:16]


def _a(url, text):
    return f'<a href="{escape(url, quote=True)}"><b>{escape(text)}</b></a>'


def link_html(character):
    """캐릭터의 링크 줄. (html, 경고 또는 None). 글이 없으면 ("", None)."""
    posts = character.live_posts()
    name = character.dc_name
    if not posts:
        return "", None
    warning = None
    if len(posts) >= 3:
        if character.collection:
            inner = _a(character.collection, name)
        else:
            # 올리기가 막히는 상태라 디시에 올라가지는 않는다 (미리보기·변경 비교용으로 이름을 남긴다)
            inner = f"<b>{escape(name)}</b> {MISSING_COLLECTION}"
            warning = f"{character.name}: 글이 {len(posts)}개라 캐릭터 모음집 글이 필요해요"
            return f"<br>{inner}{SPACER}", warning
    elif len(posts) == 2:
        inner = f"{_a(posts[0].url, name + '1')} / {_a(posts[1].url, '2')}"
    else:
        inner = _a(posts[0].url, name)
    return f'<br><span style="{LINK_STYLE}">{inner}</span>{SPACER}', warning


def image_html(character, form_counts):
    """(html, 경고 또는 None)."""
    posts = character.live_posts()
    top = max((p.growth for p in posts), key=growth.rank) if posts else ""
    count = form_counts.get(character.unit, 0)
    index, warning = growth.form_index(top, count)
    if index is None:
        return "", f"{character.name}: {warning}"
    html = f'<img src="{image_url(character.unit, index)}">'
    return html, (f"{character.name}: {warning}" if warning else None)


def banner_problem(series):
    """배너가 저장소 사진(assets/...)인데 아직 안 올라왔으면 경고 문구."""
    from .config import REPO_DIR
    b = str(series.banner or "")
    if b.startswith("assets/") and not (REPO_DIR / b).exists():
        return f"{series.label}: 배너 사진 {b} 을 저장소에 올려 주세요"
    return None


NOTE_STYLE = LINK_STYLE


def intro_html(series):
    """시리즈 글 맨 위 소개: 배너 사진 + 소개 줄 (intro 가 있을 때만)."""
    if not series.intro:
        return ""
    lines = "".join(f'<p style="line-height:1.2;"><span style="font-size:16px;">{escape(line)}</span></p>'
                    for line in series.intro)
    image = f'<p><img src="{escape(series.banner_url, quote=True)}"></p>' if series.banner_url else ""
    return image + '<p><br></p>' + lines + '<p><br></p>'


def notes_html(series):
    """시리즈 글 맨 아래 정리글 링크."""
    return "".join(f'<br><span style="{NOTE_STYLE}">{_a(n["url"], n["title"])}</span>{SPACER}' for n in series.notes)


def series_target(series, form_counts):
    parts, warnings, blocked = [intro_html(series)], [], False
    if series.intro and (problem := banner_problem(series)):
        warnings.append(problem)
        blocked = True
    for character in series.characters:
        links, warning = link_html(character)
        if not links:
            continue
        if warning:
            warnings.append(warning)
            blocked = True
        image, image_warning = image_html(character, form_counts)
        if image_warning:
            warnings.append(image_warning)
        parts.append(image + links)
    parts.append(notes_html(series))
    if not series.collection:
        warnings.append("시리즈 모음집 주소가 없어 올릴 수 없어요")
        blocked = True
    return Target(
        key=f"series:{series.slug}",
        kind="html",
        url=series.collection,
        label=f"{series.label} 시리즈 모음집",
        body="".join(parts),
        warnings=warnings,
        blocked=blocked,
    )


HEADING = '<p><span style="font-size: 22pt; font-weight: 700;">{}</span></p>'
TITLE = '<p><span style="font-size: 15pt;"><a href="{url}"><b>{title}</b></a></span></p>'
PLAIN = "<p>{}</p>"
BLANK = "<p><br></p>"


# 모음집에서 육성도 묶음 위에 올릴 사진 (폼 번호): 4진 -> 4진 사진, 3진~초본a -> 3진 사진, 그 아래 -> 2진 사진
_COLLECTION_FORM = {"4진": 3, "3진": 2, "본능": 2, "초본": 2, "초본a": 2}
IMAGE = '<p><img src="{}"></p>'


def collection_form(growth_value, form_count):
    """모음집에서 이 육성도 묶음 위에 쓸 폼 번호. 폼이 모자라면 있는 것 중 마지막."""
    index = _COLLECTION_FORM.get(growth_value, 1)
    if form_count:
        index = min(index, form_count - 1)
    return index


def collection_html(character, form_counts=None):
    """캐릭터 모음집 본문 (HTML 모드로 통째로 교체).

    사진 단계가 바뀔 때마다 캐릭터 사진 (4진 / 3진(3진·본능·초본·초본a) / 2진(그 아래))
    육성도별로 묶어서
        캐릭터(육성도)        22pt 굵게
        제목 (글로 가는 링크)
        작성자
        작성날짜
        (빈 줄)
    글 순서는 시리즈 모음집과 같다 (육성도 높은 순, 같은 육성도는 오래된 글 먼저).
    """
    count = (form_counts or {}).get(character.unit, 0)
    parts = []
    if character.collection_plain:
        # 단순 양식: 사진 하나(collection_image 또는 첫 글 육성도) + 글 목록 (데이터 순서 그대로, 소제목 없음)
        posts = [p for p in character.posts if not p.deleted]
        first = character.collection_image or (posts[0].growth if posts else "")
        if count:
            parts.append(IMAGE.format(image_url(character.unit, collection_form(first, count))))
        for post in posts:
            parts.append(TITLE.format(url=escape(post.url, quote=True), title=escape(post.title or post.url)))
            parts.append(PLAIN.format(escape(post.author or "작성자 정보 없음")))
            parts.append(PLAIN.format(escape(post.display_date or "날짜 정보 없음")))
            parts.append(BLANK)
        return "".join(parts)
    current = None
    current_form = None
    for post in character.live_posts():
        if post.growth != current:
            if current is not None:
                parts.append(BLANK)
            current = post.growth
            form = collection_form(post.growth, count)
            if form != current_form and count:
                current_form = form
                parts.append(IMAGE.format(image_url(character.unit, form)))
            heading = f"{character.dc_name}({post.growth})" if post.growth else character.dc_name
            parts.append(HEADING.format(escape(heading)))
        parts.append(TITLE.format(url=escape(post.url, quote=True), title=escape(post.title or post.url)))
        parts.append(PLAIN.format(escape(post.author or "작성자 정보 없음")))
        parts.append(PLAIN.format(escape(post.display_date or "날짜 정보 없음")))
        parts.append(BLANK)
    return "".join(parts)


def character_target(series, character, form_counts=None):
    posts = character.live_posts()
    if len(posts) < 3 or not character.collection:
        return None
    missing = [str(p.no) for p in posts if not p.crawled]
    return Target(
        key=f"character:{series.slug}:{character.unit}",
        kind="list",
        url=character.collection,
        label=f"{character.name} 캐릭터 모음집",
        body=collection_html(character, form_counts),
        warnings=[f"{character.name}: 제목·작성자·날짜를 아직 못 가져온 글 {', '.join(missing)} (/크롤링)"] if missing else [],
    )


# 올리는 순간의 시각으로 바꿔 넣는 자리 (본문 비교·digest 에는 이 글자 그대로 들어간다)
EDITED_AT = "{{수정시각}}"


def edited_at_now():
    """'2026. 9. 17 13시 4분' (한국 시간)."""
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone(timedelta(hours=9)))
    return f"{now.year}. {now.month}. {now.day} {now.hour}시 {now.minute}분"


def link_titles(links):
    """[(주소, 글자)] -> 저장해 둔 실제 글 제목이 있으면 그걸로."""
    import json
    from .config import LINK_TITLES_FILE
    try:
        saved = json.loads(LINK_TITLES_FILE.read_text())
    except (OSError, ValueError):
        saved = {}
    return [(url, saved.get(url) or text) for url, text in links]


def lineup_target(all_series):
    """초본/4진 라인업 메모 글: 시리즈별로 강화받은 캐릭터 (4진이면 '(4진)'), 끝에 개수."""
    from .config import LINEUP_BOTTOM_LINK, LINEUP_TOP_LINKS, LINEUP_URL
    lnk = "<a class='lnk' href=\"{}\" target='_blank'>{}</a>"
    div = "<div>{} </div>"
    parts = [
        "<br>" + "<br>".join("<div>" + lnk.format(escape(url, quote=True),
                                              f'<span style="font-size:22px;">{escape(text)}</span>') + "</div>"
                         for url, text in link_titles(LINEUP_TOP_LINKS)),
        "<br><div>─────────</div>",
        "<br>" + div.format(f"{EDITED_AT} 수정"),
    ]
    chobon, fourth = set(), set()
    for series in all_series:
        names = []
        for c in series.characters:
            kinds = {u.kind for u in c.upgrades}
            if "4진" in kinds:
                names.append(f"{c.dc_name} (4진)")
                fourth.add((series.slug, c.name))
            elif kinds & {"초본", "추가 초본"}:
                names.append(c.dc_name)
                chobon.add((series.slug, c.name))
        if names:
            parts.append("<br>" + div.format(escape(f"<{series.label}>")) + "".join(div.format(escape(n)) for n in names))
    parts.append("<br><br>" + div.format(f"초본 {len(chobon)}개") + div.format(f"4진 {len(fourth)}개"))
    parts.append("<br><br><br><span>" + lnk.format(escape(LINEUP_BOTTOM_LINK[0], quote=True),
                                                   f"<b>{escape(LINEUP_BOTTOM_LINK[1])}</b>") + "</span><div><br></div>")
    return Target(key="lineup", kind="lineup", url=LINEUP_URL, label="초본/4진 라인업 메모", body="".join(parts))


_TOP_GROWTHS = ("초본", "초본a", "4진")
SERIES_HEADING = ('<br><span style="font-size: 28px;">{}</span>'
                  '<div style="font-size:28px;"><br></div>')


def reviews_target(all_series, form_counts):
    """초본/4진 리뷰 모음집 글 (예전 시트 수식과 같은 규칙).

    시리즈마다 머리글 <긴 이름> (시리즈 모음집 링크), 그 아래 초본·초본a·4진 리뷰가 있는 캐릭터마다
    [사진] + [이름 링크]. 사진은 4진 리뷰가 있으면 4진, 아니면 3진.
    이름 링크: 캐릭터 글이 (육성도 상관없이) 3개 이상이면 캐릭터 모음집,
    아니면 초본/4진 리뷰가 2개면 '이름1 / 2', 1개면 '이름'.
    """
    from .config import REVIEWS_URL
    parts, warnings, blocked = [], [], False
    for series in all_series:
        chunk = []
        for c in series.characters:
            top = [p for p in c.live_posts() if p.growth in _TOP_GROWTHS]
            if not top:
                continue
            name = c.dc_name
            if len(c.live_posts()) >= 3:
                if c.collection:
                    inner = _a(c.collection, name)
                else:
                    inner = f"<b>{escape(name)}</b> {MISSING_COLLECTION}"
                    warnings.append(f"{c.name}: 글이 3개 이상이라 캐릭터 모음집 글이 필요해요")
                    blocked = True
            elif len(top) == 2:
                inner = f"{_a(top[0].url, name + '1')} / {_a(top[1].url, '2')}"
            else:
                inner = _a(top[0].url, name)
            count = form_counts.get(c.unit, 0)
            image = ""
            if count:
                image = f'<img src="{image_url(c.unit, collection_form(top[0].growth, count))}">'
            else:
                warnings.append(f"{c.name}: 폼 이미지가 없음")
            chunk.append(f'{image}<br><span style="{LINK_STYLE}">{inner}</span>{SPACER}')
        if chunk:
            title = f"<{series.title or series.label}>"
            head = _a(series.collection, title) if series.collection else f"<b>{escape(title)}</b>"
            if not series.collection:
                warnings.append(f"{series.label}: 시리즈 모음집 주소가 없어 머리글에 링크가 없어요")
            parts.append(SERIES_HEADING.format(head) + "".join(chunk))
    return Target(key="reviews", kind="reviews", url=REVIEWS_URL, label="초본/4진 리뷰 모음집",
                  body="".join(parts), warnings=warnings, blocked=blocked)


def collab_target(all_series):
    """콜라보 리뷰 모음집 글: 콜라보 시리즈마다 [배너] + 시리즈 글 링크 (24px)."""
    from .config import COLLAB_URL
    parts, warnings, blocked = [], [], False
    for series in all_series:
        if series.group != "콜라보":
            continue
        if not series.collection:
            warnings.append(f"{series.label}: 시리즈 글 주소가 없어 빠졌어요")
            continue
        if problem := banner_problem(series):
            warnings.append(problem)
            blocked = True
        image = f'<img src="{escape(series.banner_url, quote=True)}">' if series.banner_url else ""
        if not series.banner_url:
            warnings.append(f"{series.label}: 배너가 없어요")
        parts.append(f'{image}<br><span style="font-size: 24px;">{_a(series.collection, series.title or series.label)}</span>{SPACER}')
    return Target(key="collab", kind="collab", url=COLLAB_URL, label="콜라보 리뷰 모음집",
                  body="".join(parts), warnings=warnings, blocked=blocked)


def _version_key(version):
    return tuple(int(x) if x.isdigit() else 0 for x in str(version).split("."))


def versions_target(all_series):
    """버전별 초/4 업데이트 목록 글: 버전마다 '• 이름 (종류)', 큰 버전(12, 13, ...)이 바뀔 때 구분선.
    같은 버전 안은 시리즈·캐릭터 순서. 큰 버전마다 X.0 줄은 비어 있어도 적는다."""
    from .config import VERSIONS_URL
    by_version = {}
    for series in all_series:
        for c in series.characters:
            for u in c.upgrades:
                by_version.setdefault(u.version, []).append(f"• {c.dc_name} ({u.kind})")
    majors = sorted({_version_key(v)[0] for v in by_version})
    for m in majors:
        by_version.setdefault(f"{m}.0", [])
    groups = []
    for m in majors:
        chunk = []
        for v in sorted((v for v in by_version if _version_key(v)[0] == m), key=_version_key):
            chunk.append(f"<br><div>{escape(v)}</div>" + "".join(f"<div>{escape(line)}</div>" for line in by_version[v]))
        groups.append("".join(chunk))
    body = "<br><div>─────</div>".join(groups)
    return Target(key="versions", kind="versions", url=VERSIONS_URL, label="버전별 초/4 업데이트 목록", body=body)


def all_targets(all_series, form_counts):
    targets = []
    for series in all_series:
        if not any(c.live_posts() for c in series.characters) and not series.collection:
            continue
        targets.append(series_target(series, form_counts))
        for character in series.characters:
            target = character_target(series, character, form_counts)
            if target:
                targets.append(target)
    targets.append(lineup_target(all_series))
    targets.append(versions_target(all_series))
    targets.append(reviews_target(all_series, form_counts))
    targets.append(collab_target(all_series))
    return targets
