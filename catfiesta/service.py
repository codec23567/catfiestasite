"""CLI 와 디스코드 봇이 같이 쓰는 작업들."""

import json
import re
from dataclasses import dataclass

from . import crawl, dcurl, forms, growth, livecheck, model, nyankodb, render
from .config import PREVIEW_DIR, PUBLISHED_FILE, STATE_DIR


# ------------------------------------------------------------
# 글 정보 수집
# ------------------------------------------------------------

def apply_info(post, info):
    """크롤링 결과를 글에 반영. 바뀌었으면 True."""
    before = post.to_dict()
    if info.deleted:
        post.deleted = True
    elif info.ok:
        post.deleted = False
        post.title, post.author, post.date = info.title, info.author, info.date
    return post.to_dict() != before


def crawl_posts(recheck=False, log=print):
    """제목·작성자·날짜가 없는 글(recheck 면 삭제 안 된 모든 글)을 크롤링해서 저장한다."""
    def pick(all_series):
        return [
            (s, p) for s in all_series for c in s.characters for p in c.posts
            if not p.crawled or (recheck and not p.deleted)
        ]

    # 가져오는 동안은 잠그지 않는다 (천천히 도는 매일 점검 동안에도 봇 명령이 막히지 않게)
    urls = [p.url for _, p in pick(model.load_all())]
    log(f"크롤링 대상 {len(urls)}개")
    if not urls:
        return {"checked": 0, "changed": 0, "deleted": [], "failed": []}
    # 전체 다시 확인은 많으니 천천히 하나씩 (디시 차단 피하기), 몇 개만 볼 땐 빠르게
    results = crawl.fetch_slowly(urls, log=log) if recheck else crawl.fetch_many(urls)
    with model.locked():
        all_series = model.load_all()
        targets = [(s, p) for s, p in pick(all_series) if p.url in results]
        changed_series, changed, deleted, failed = set(), 0, [], []
        for series, post in targets:
            info = results[post.url]
            was_deleted = post.deleted
            if apply_info(post, info):
                changed += 1
                changed_series.add(series.slug)
                if post.deleted and not was_deleted:
                    deleted.append(post.url)
            if not info.ok:
                failed.append((post.url, info.error))
        for series in all_series:
            if series.slug in changed_series:
                model.save(series)
    log(f"변경 {changed}개, 새로 삭제 확인 {len(deleted)}개, 실패 {len(failed)}개")
    for url, error in failed:
        log(f"  실패 {url}: {error}")
    return {"checked": len(targets), "changed": changed, "deleted": deleted, "failed": failed}


# ------------------------------------------------------------
# 글 추가 (봇의 입력 흐름)
# ------------------------------------------------------------

@dataclass
class Lookup:
    url: str
    info: crawl.PostInfo
    existing: tuple | None   # 이미 등록돼 있으면 (시리즈, 캐릭터, 글)


def lookup(url):
    """주소를 확인하고 글 정보를 가져온다 (저장하지 않음)."""
    url = dcurl.canonical(url)
    if not dcurl.is_our_gallery(url):
        raise ValueError("냥코 마이너 갤러리(yavetwarch) 글이 아니에요")
    info = crawl.fetch_many([url], retries=2, wait=2)[url]
    existing = model.find_post(model.load_all(), url)
    return Lookup(url=url, info=info, existing=existing)


def add_post(url, series_slug, character_name, growth_value, info=None):
    """글을 캐릭터에 등록한다. 다른 캐릭터에 있던 글이면 옮긴다. 결과 문구를 돌려준다."""
    url = dcurl.canonical(url)
    growth_value = growth.normalize(growth_value)
    with model.locked():
        all_series = model.load_all()
        series = next((s for s in all_series if s.slug == series_slug), None)
        if series is None:
            raise ValueError(f"없는 시리즈: {series_slug}")
        character = series.find(character_name)
        if character is None:
            raise ValueError(f"{series.label} 에 없는 캐릭터: {character_name}")

        touched = {series.slug: series}
        moved_from = None
        existing = model.find_post(all_series, url)
        if existing:
            old_series, old_character, post = existing
            if old_character is not character:
                old_character.posts.remove(post)
                character.posts.append(post)
                touched[old_series.slug] = old_series
                moved_from = f"{old_series.label} {old_character.name}"
            post.growth = growth_value
        else:
            post = model.Post(url=url, growth=growth_value)
            character.posts.append(post)
        if info is not None:
            apply_info(post, info)
        for s in touched.values():
            model.save(s)

    action = f"{moved_from} 에서 옮김" if moved_from else ("수정" if existing else "추가")
    return f"{series.label} · {character.name} · {growth_value or '육성도 없음'} ({action})"


# ------------------------------------------------------------
# 미리보기 / 올리기 대상
# ------------------------------------------------------------

def refresh_link_titles(log=print):
    """라인업 메모 맨 위 링크 글들의 실제 제목을 가져와 저장. 바뀐 것 [(옛 제목, 새 제목)]."""
    from .config import LINEUP_TOP_LINKS, LINK_TITLES_FILE
    try:
        saved = json.loads(LINK_TITLES_FILE.read_text())
    except (OSError, ValueError):
        saved = {}
    changes = []
    for url, fallback in LINEUP_TOP_LINKS:
        info = crawl.fetch(url)
        if not info.ok or info.deleted or not info.title:
            log(f"링크 제목 못 가져옴 {url}: {info.error or '삭제됨'}")
            continue
        old = saved.get(url) or fallback
        if info.title != saved.get(url):
            saved[url] = info.title
            if info.title != old:
                changes.append((old, info.title))
    LINK_TITLES_FILE.parent.mkdir(parents=True, exist_ok=True)
    LINK_TITLES_FILE.write_text(json.dumps(saved, ensure_ascii=False, indent=1) + "\n")
    for old, new in changes:
        log(f"링크 제목 바뀜: {old} -> {new}")
    return changes


def load_published():
    if PUBLISHED_FILE.exists():
        return json.loads(PUBLISHED_FILE.read_text())
    return {}


def mark_published(target):
    data = load_published()
    data[target.key] = {"digest": target.digest, "url": target.url}
    PUBLISHED_FILE.parent.mkdir(parents=True, exist_ok=True)
    PUBLISHED_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    from . import diff
    diff.save_base(target)


def targets(only_changed=True):
    all_series = model.load_all()
    counts = forms.ensure([c.unit for s in all_series for c in s.characters])
    result = render.all_targets(all_series, counts)
    if only_changed:
        published = load_published()
        result = [t for t in result if published.get(t.key, {}).get("digest") != t.digest]
    return result


def pending_details():
    """[(대기 모음집, [변경 문장, ...])]."""
    from . import diff
    all_series = model.load_all()
    return [(t, diff.describe(t, all_series)) for t in targets()]


def write_preview(target):
    """미리보기 파일을 만들고 경로를 돌려준다 (봇이 첨부하거나 사람이 열어 본다)."""
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    safe = target.key.replace(":", "_")
    path = PREVIEW_DIR / f"{safe}.html"
    path.write_text(
        '<!DOCTYPE html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        f"<title>{target.label}</title><body style='max-width:720px;margin:auto'>{target.body}</body>",
        encoding="utf-8",
    )
    return path


def baseline(log=print):
    """실제 글과 링크가 같은 모음집은 '올린 상태'로 표시한다. 처음 한 번, 또는 손으로 고친 뒤에 쓴다."""
    marked, different = [], []
    for target in targets(only_changed=True):
        if not target.url:
            continue
        try:
            same, detail = livecheck.same_as_live(target)
        except Exception as e:  # noqa: BLE001
            same, detail = False, f"확인 실패: {e}"
        if same:
            mark_published(target)
            marked.append(target.label)
        else:
            different.append(f"{target.label}: {detail}")
    log(f"올린 상태로 표시 {len(marked)}개, 실제와 다름 {len(different)}개")
    for line in different:
        log(f"  {line}")
    return marked, different


def publish(keys, user_id, user_pw, log=print):
    """keys 에 해당하는 모음집을 디시에 올린다. (성공 목록, 실패 목록)."""
    from .dcinside import Editor

    todo = [t for t in targets(only_changed=False) if t.key in set(keys)]
    blocked = [t for t in todo if t.blocked]
    todo = [t for t in todo if not t.blocked]
    done, failed = [], [(t.label, "올릴 수 없는 상태: " + "; ".join(t.warnings)) for t in blocked]
    if not todo:
        return done, failed
    with Editor(user_id, user_pw, log=log) as editor:
        for target in todo:
            try:
                editor.replace_html(target.url, target.body.replace(render.EDITED_AT, render.edited_at_now()))
            except Exception as e:  # noqa: BLE001 - 하나가 실패해도 나머지는 계속
                failed.append((target.label, str(e)))
                log(f"실패: {target.label}: {e}")
                continue
            mark_published(target)
            done.append(target.label)
    return done, failed


# ------------------------------------------------------------
# 그 밖의 편집
# ------------------------------------------------------------

def set_collection(series_slug, character_name, url):
    """캐릭터 모음집 주소 등록 (빈 값이면 해제)."""
    url = dcurl.canonical(url) if url else ""
    with model.locked():
        all_series = model.load_all()
        series = next(s for s in all_series if s.slug == series_slug)
        character = series.find(character_name)
        if character is None:
            raise ValueError(f"{series.label} 에 없는 캐릭터: {character_name}")
        character.collection = url
        model.save(series)
    return f"{series.label} · {character.name} 캐릭터 모음집: {url or '해제'}"


_FORM_NAMES = ["1진", "2진", "3진", "4진"]


def _forms_text(count):
    if not count:
        return "nyankodb 사진 없음"
    return "사진 " + "·".join(_FORM_NAMES[i] if i < len(_FORM_NAMES) else f"{i + 1}폼" for i in range(count))


def add_series(label, collection_url, banner="", collab=True, title=""):
    """새 시리즈. 콜라보면 맨 끝(콜라보 리뷰 모음집에도 들어감), 아니면 콜라보 시리즈들 앞에."""
    import requests
    from .config import HTTP_TIMEOUT
    label = str(label).strip()
    if not label:
        raise ValueError("이름이 비었어요")
    url = dcurl.canonical(collection_url) if collection_url else ""
    banner = str(banner or "").strip()
    series = model.Series(slug="", label=label, title=str(title or "").strip(), collection=url,
                          group="콜라보" if collab else "", banner=banner)
    if banner and not banner.startswith("assets/"):
        check = requests.head(series.banner_url, timeout=HTTP_TIMEOUT, allow_redirects=True)
        if check.status_code != 200:
            raise ValueError(f"배너 사진이 없어요 ({check.status_code}): {series.banner_url}")
    with model.locked():
        all_series = model.load_all()
        for s in all_series:
            if s.label.replace(" ", "") == label.replace(" ", ""):
                raise ValueError(f"이미 있는 시리즈예요: {s.label}")
            if url and s.collection == url:
                raise ValueError(f"그 글은 이미 {s.label} 시리즈 글이에요")
        slugs = {s.slug for s in all_series}
        prefix = "collab" if collab else "series"
        n = 1
        while f"{prefix}_{n}" in slugs:
            n += 1
        series.slug = f"{prefix}_{n}"
        model.save(series)
        order = [s.slug for s in all_series]
        if collab:
            order.append(series.slug)
        else:
            first_collab = next((i for i, s in enumerate(all_series) if s.group), len(order))
            order.insert(first_collab, series.slug)
        model.save_order(order)
    where = "콜라보 맨 끝 (콜라보 리뷰 모음집에도 들어가요)" if collab else "콜라보 앞"
    return (f"시리즈 **{label}** 추가 — {where}\n시리즈 글: {url or '없음'}\n배너: {series.banner_url or '없음'}\n"
            f"이제 /캐릭터추가 로 캐릭터를 넣으세요")


def existing_character(name, unit):
    """같은 번호(또는 같은 이름)의 캐릭터가 있으면 (시리즈, 캐릭터). 이름과 번호가 서로 다른 캐릭터를 가리키면 오류."""
    all_series = model.load_all()
    by_unit = next(((s, c) for s in all_series for c in s.characters if c.unit == int(unit)), None)
    by_name = next(((s, c) for s in all_series if (c := s.find(name)) is not None), None)
    if by_unit and by_name and by_unit[1] is not by_name[1]:
        raise ValueError(f"번호 {unit} 은 {by_unit[0].label} · {by_unit[1].name} 인데, "
                         f"이름 {name} 은 {by_name[0].label} · {by_name[1].name} 이에요. 확인해 주세요")
    if by_name and not by_unit and by_name[1].unit is not None:
        raise ValueError(f"{by_name[0].label} · {by_name[1].name} 은 번호가 {by_name[1].unit} 이에요 ({unit} 아님)")
    return by_unit or by_name


def add_character(series_slug, name, unit):
    """시리즈 맨 끝에 새 캐릭터. 같은 이름이나 같은 번호가 있으면 거절."""
    name = str(name).strip()
    if not name:
        raise ValueError("이름이 비었어요")
    unit = int(unit)
    with model.locked():
        all_series = model.load_all()
        series = next(s for s in all_series if s.slug == series_slug)
        for s in all_series:
            if (c := s.find(name)) is not None:
                raise ValueError(f"이미 있는 이름이에요: {s.label} · {c.name}")
            for c in s.characters:
                if c.unit == unit:
                    raise ValueError(f"번호 {unit} 은 이미 {s.label} · {c.name} 이에요")
        series.characters.append(model.Character(name=name, unit=unit))
        model.save(series)
    count = forms.ensure([unit], refresh=True)[unit]
    text = f"{series.label} 맨 끝에 {name} (번호 {unit}) 추가 — {_forms_text(count)}"
    if not count:
        text += "\n⚠️ 번호가 맞는지 확인해 주세요 (nyankodb 에 아직 안 올라온 캐릭터일 수도 있어요)"
    return text


NEEDS_VERSION = ("초본", "초본a", "4진")   # 버전을 적는 강화 (라인업·버전 목록에 들어감)


def _find(all_series, series_slug, character_name):
    series = next(s for s in all_series if s.slug == series_slug)
    character = series.find(character_name)
    if character is None:
        raise ValueError(f"{series.label} 에 없는 캐릭터: {character_name}")
    return series, character


def growth_options(series_slug, character_name):
    """(캐릭터, 지금 최고 육성도, 새로 받을 수 있는 육성도). 사진 개수를 먼저 다시 센다."""
    series, character = _find(model.load_all(), series_slug, character_name)
    count = forms.ensure([character.unit], refresh=True).get(character.unit) if character.unit else None
    return character, character.top_growth(count), character.next_growths(count)


def add_upgrade(series_slug, character_name, new_growth, version=""):
    """새 육성도 받기: 2진 -> 3진, 3진 -> 본능, 본능 -> 초본·4진, 초본 -> 초본a.
    3진·본능은 캐릭터의 max_growth 로, 초본·초본a·4진은 버전과 함께 강화 기록(upgrades)으로 남긴다."""
    new_growth = growth.normalize(new_growth)
    version = str(version or "").strip()
    if new_growth in NEEDS_VERSION and not re.fullmatch(r"\d+\.\d+", version):
        raise ValueError(f"버전은 16.1 처럼 적어 주세요: {version or '(비어 있음)'}")
    with model.locked():
        all_series = model.load_all()
        series, character = _find(all_series, series_slug, character_name)
        count = forms.ensure([character.unit], refresh=True).get(character.unit) if character.unit else None
        before = character.top_growth(count)
        allowed = character.next_growths(count)
        if new_growth not in allowed:
            raise ValueError(f"{character.name} 은 지금 최고 육성도가 {before} 라서 "
                             + (f"{' / '.join(allowed)} 만 받을 수 있어요" if allowed else "더 받을 육성도가 없어요"))
        if new_growth in NEEDS_VERSION:
            character.upgrades.append(model.Upgrade(growth._UPGRADE_KIND[new_growth], version))
        else:
            character.max_growth = new_growth
        model.save(series)
    label = f"{version} {new_growth}" if new_growth in NEEDS_VERSION else new_growth
    text = f"{series.label} · {character.name}: {before} → **{label}** — {_forms_text(count)}"
    need = {"3진": 3, "4진": 4}.get(new_growth)
    if need and (count or 0) < need:
        text += (f"\n⚠️ nyankodb 에 {new_growth} 사진이 아직 없어요. 올라온 뒤 /강화추가 의 '사진 다시 확인' 을 누르면 "
                 f"사진이 바뀌어요 (그 전엔 있는 사진 중 마지막)")
    return text


def recount_forms(series_slug, character_name):
    """그 캐릭터 사진 개수만 다시 세기."""
    series, character = _find(model.load_all(), series_slug, character_name)
    count = forms.ensure([character.unit], refresh=True).get(character.unit, 0) if character.unit else 0
    return f"{series.label} · {character.name}: {_forms_text(count)}"


def remove_post(url):
    with model.locked():
        all_series = model.load_all()
        found = model.find_post(all_series, url)
        if not found:
            raise ValueError("등록되지 않은 글이에요")
        series, character, post = found
        character.posts.remove(post)
        model.save(series)
    return f"{series.label} · {character.name} 에서 글 {post.no} 를 뺐어요"


def series_report(series_slug):
    """시리즈 한눈에: 캐릭터마다 번호, 강화, 글 수와 육성도별 개수, 모음집 여부."""
    series = next(s for s in model.load_all() if s.slug == series_slug)
    total = sum(len(c.live_posts()) for c in series.characters)
    lines = [f"**{series.label}** ({series.title or series.label}) · 캐릭터 {len(series.characters)}명 · 글 {total}개"]
    lines.append(f"시리즈 모음집: <{series.collection}>" if series.collection else "시리즈 모음집: 없음")
    for c in series.characters:
        posts = c.live_posts()
        lines.append("")   # 캐릭터 사이 빈 줄
        line = f"**{c.name}** ({c.unit})"
        if c.upgrades:
            line += " · " + "/".join(f"{u.kind} {u.version}" for u in c.upgrades)
        line += f" — 글 {len(posts)}개"
        if c.collection:
            line += f" · [📚모음집](<{c.collection}>)"
        elif len(posts) >= 3:
            line += " · ⛔모음집 필요"
        lines.append(line)
        for p in posts:
            title = (p.title or str(p.no)).replace("[", "(").replace("]", ")")
            lines.append(f"　└ {p.growth or '육성도 없음'} · [{title}](<{p.url}>)")
    return "\n".join(lines)


def character_report(series_slug, character_name):
    series = next(s for s in model.load_all() if s.slug == series_slug)
    character = series.find(character_name)
    if character is None:
        raise ValueError(f"{series.label} 에 없는 캐릭터: {character_name}")
    lines = [f"**{series.label} · {character.name}** (이미지 {character.unit})"]
    if character.collection:
        lines.append(f"캐릭터 모음집: {character.collection}")
    for p in character.live_posts():
        lines.append(f"- {p.growth or '육성도 없음'} · {p.display_date} · {p.title} <{p.url}>")
    deleted = [p for p in character.posts if p.deleted]
    for p in deleted:
        lines.append(f"- ~~삭제됨~~ <{p.url}>")
    if not character.posts:
        lines.append("등록된 글 없음")
    return "\n".join(lines)


DB_DIFFS_FILE = STATE_DIR / "db_diffs.json"   # 이미 알린 DB 와 다른 육성도


def check_db(log=print):
    """매일 점검: 모든 캐릭터 육성도를 nyankodb 와 비교. 육성도는 자동으로 바꾸지 않는다.
    육성도가 다르거나 DB 단계 수보다 사진이 적은 캐릭터는 사진 개수를 다시 확인한다 (늘었으면 반영).
    (알림 줄들, 전에 알렸고 아직 남은 차이 수, 사진이 바뀌었는지)."""
    all_series = model.load_all()
    units = [c.unit for s in all_series for c in s.characters]
    counts = forms.ensure(units)
    infos, failed = nyankodb.fetch_all(all_series, log=log)

    # 사진 다시 확인
    growth_diff = {key.split(":")[0] for key, _ in nyankodb.compare(all_series, counts, infos)}
    recheck = sorted({
        c.unit for s in all_series for c in s.characters
        if c.unit in infos and (infos[c.unit]["forms"] > counts.get(c.unit, 0) or f"{s.slug}/{c.name}" in growth_diff)
    })
    photo_lines = []
    if recheck:
        before = dict(counts)
        counts = forms.ensure(recheck, refresh=True)
        for s in all_series:
            for c in s.characters:
                if c.unit in recheck and counts.get(c.unit) != before.get(c.unit):
                    photo_lines.append(f"- {s.label} · {c.name}: 사진 {before.get(c.unit, 0)}장 → {counts.get(c.unit)}장")
                    log(f"[DB] 사진 바뀜 {c.name} {before.get(c.unit)} -> {counts.get(c.unit)}")

    diffs = nyankodb.compare(all_series, counts, infos)
    known = set(json.loads(DB_DIFFS_FILE.read_text())) if DB_DIFFS_FILE.exists() else set()
    new = [text for key, text in diffs if key not in known]
    DB_DIFFS_FILE.write_text(json.dumps(sorted(k for k, _ in diffs), ensure_ascii=False, indent=1))
    lines = []
    if photo_lines:
        lines.append("🖼️ nyankodb 에 사진이 추가돼서 반영했어요 (사이트·모음집 사진):\n" + "\n".join(photo_lines))
    if new:
        lines.append("📚 nyankodb 와 육성도가 달라진 캐릭터 (자동으로 안 바꿔요, 맞으면 /강화추가):\n"
                     + "\n".join(f"- {t}" for t in new))
    if failed:
        lines.append(f"⚠️ DB 확인 실패 {len(failed)}명 (연결 문제, 내일 다시 확인): {', '.join(failed)}")
    ongoing = [text.split("  <")[0] for key, text in diffs if key in known]   # 링크 빼고 "시리즈 · 이름: 기록 X / DB Y"
    return lines, ongoing, bool(photo_lines)
