"""nyankodb 캐릭터 페이지에서 육성도 정보 읽기 (참고용: 기록은 사람이 /강화추가 로).

https://shadowgao42.github.io/nyankodb/unit/unitNNN.html
- 단계 탭(data-form) 개수: 2 = 2진, 3 = 3진, 4 = 4진 있음
- talents 의 kind "normal" = 본능, "ultra" = 초본능
DB 는 한국판/일본판을 나누지 않으므로 일본판이 먼저 들어가 있을 수 있다.
추가 초본(초본a)은 DB 로 구분할 수 없다.
"""

import json
import re
import time

import requests

from . import growth

PAGE_URL = "https://raw.githubusercontent.com/shadowgao42/nyankodb/main/unit/unit{unit:03d}.html"
SITE_URL = "https://shadowgao42.github.io/nyankodb/unit/unit{unit:03d}.html"

_TAB = re.compile(r'class="form-tab"[^>]*data-form="(\d)"')
_TALENTS = re.compile(r'"talents":\[')


def _get(url, session=None, tries=3):
    """잠깐 끊기는 오류(연결 끊김·시간 초과·5xx)는 몇 초 쉬고 다시 시도."""
    for attempt in range(tries):
        try:
            r = (session or requests).get(url, timeout=30)
            if r.status_code < 500:
                r.raise_for_status()
                return r.text
            error = requests.HTTPError(f"{r.status_code}")
        except (requests.ConnectionError, requests.Timeout) as e:
            error = e
        time.sleep(5 * (attempt + 1))
    raise error


def fetch(unit, session=None):
    """{forms, instinct, ultra} — 못 읽으면 예외."""
    text = _get(PAGE_URL.format(unit=int(unit)), session)
    forms = len(set(_TAB.findall(text)))
    if not forms:
        raise ValueError(f"번호 {unit}: 단계 정보를 못 찾았어요")
    kinds = []
    if m := _TALENTS.search(text):
        talents, _ = json.JSONDecoder().raw_decode(text, m.end() - 1)
        kinds = [t.get("kind") for t in talents]
    return {"forms": forms, "instinct": "normal" in kinds, "ultra": "ultra" in kinds}


def has(info, value):
    """DB 에 그 육성도가 있는지."""
    return {
        "1진": True,
        "2진": info["forms"] >= 2,
        "3진": info["forms"] >= 3,
        "본능": info["instinct"],
        "초본": info["ultra"],
        "초본a": info["ultra"],   # 추가 초본은 DB 로 구분 불가 → 초본능이 있으면 통과
        "4진": info["forms"] >= 4,
    }.get(value, True)


def top(info):
    if info["forms"] >= 4:
        return "4진"
    if info["ultra"]:
        return "초본"
    if info["instinct"]:
        return "본능"
    return growth.BASE_GROWTHS[min(info["forms"], 3) - 1]


def describe(info):
    yes = lambda b: "있음" if b else "없음"   # noqa: E731
    return (f"{min(info['forms'], 3)}진 · 본능 {yes(info['instinct'])} · "
            f"초본능 {yes(info['ultra'])} · 4진 {yes(info['forms'] >= 4)}")


def same(record_top, db_top):
    """기록과 DB 가 같은지. 기록의 초본a 는 DB 로 구분이 안 되므로 초본과 같게 본다."""
    return ("초본" if record_top == "초본a" else record_top) == db_top


def fetch_all(all_series, delay=0.3, log=print):
    """모든 캐릭터의 DB 정보. ({번호: info}, 확인 실패한 캐릭터 이름 목록)."""
    infos, failed = {}, []
    session = requests.Session()
    for series in all_series:
        for character in series.characters:
            if character.unit in infos:
                continue
            try:
                infos[character.unit] = fetch(character.unit, session)
            except Exception as e:  # noqa: BLE001
                failed.append(f"{series.label} {character.name}")
                log(f"[DB] {series.label} {character.name}: {e}")
            finally:
                time.sleep(delay)
    return infos, failed


def compare(all_series, counts, infos):
    """기록과 DB 가 다른 캐릭터 [(키, 설명)]."""
    diffs = []
    for series in all_series:
        for character in series.characters:
            info = infos.get(character.unit)
            if info is None:
                continue
            record = character.top_growth(counts.get(character.unit))
            db = top(info)
            if not same(record, db):
                key = f"{series.slug}/{character.name}:{record}->{db}"
                diffs.append((key, f"{series.label} · {character.name}: 기록 {record} / DB {db}"
                                   f"  <{SITE_URL.format(unit=character.unit)}>"))
    return diffs
