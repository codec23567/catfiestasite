"""육성도: 정렬 순위와 이미지로 쓸 폼.

순위 (높을수록 먼저):
    1진 < 2진 < 3진 < 본능 < 초본 < 초본a
    4진은 초본·초본a 와 같은 최상위. 한 캐릭터가 4진 루트와 초본 루트를
    동시에 갖는 경우는 없으므로 4진과 초본 사이의 순서는 실제로 쓰이지 않는다.

폼 번호 (0부터, nyankodb 의 <번호>.png):
    N진          -> N-1
    본능·초본·초본a -> 2 (3번째 폼)
    빈 값        -> 마지막 폼
"""

GROWTHS = ["1진", "2진", "3진", "본능", "초본", "초본a", "4진"]

_RANK = {"": 0, "1진": 1, "2진": 2, "3진": 3, "본능": 4, "초본": 5, "초본a": 6, "4진": 6}

_FORM = {"1진": 0, "2진": 1, "3진": 2, "본능": 2, "초본": 2, "초본a": 2, "4진": 3}


# 강화 기록(upgrades 의 kind) <-> 육성도
_UPGRADE_KIND = {"초본": "초본", "초본a": "추가 초본", "4진": "4진"}
KIND_TO_GROWTH = {v: k for k, v in _UPGRADE_KIND.items()}

# 강화 전 단계 (캐릭터의 max_growth 또는 폼 사진 개수로 정해짐)
BASE_GROWTHS = ["1진", "2진", "3진", "본능"]

# 지금 최고 육성도 -> 새로 받을 수 있는 육성도
NEXT = {"1진": ["2진"], "2진": ["3진"], "3진": ["본능"], "본능": ["초본", "4진"], "초본": ["초본a"], "초본a": [], "4진": []}


def base(max_growth="", form_count=None, upgrade_kinds=()):
    """강화 전 최고 단계: 기록(max_growth)이 있으면 그것, 없으면 폼 사진 개수 (3장 이상이면 3진).
    초본·4진 강화가 있으면 본능까지 있는 것으로 본다."""
    if upgrade_kinds:
        return "본능"
    if max_growth:
        return max_growth
    if form_count:
        return BASE_GROWTHS[min(form_count, 3) - 1]
    return "3진"


def top(max_growth="", form_count=None, upgrade_kinds=()):
    """캐릭터의 지금 최고 육성도."""
    kinds = set(upgrade_kinds)
    if "4진" in kinds:
        return "4진"
    if "추가 초본" in kinds:
        return "초본a"
    if "초본" in kinds:
        return "초본"
    return base(max_growth, form_count, kinds)


def next_growths(max_growth="", form_count=None, upgrade_kinds=()):
    """새로 받을 수 있는 육성도 (2진 -> 3진, 3진 -> 본능, 본능 -> 초본·4진, 초본 -> 초본a)."""
    return list(NEXT[top(max_growth, form_count, upgrade_kinds)])


def available(upgrade_kinds, form_count=None, max_growth=""):
    """글 등록 때 고를 수 있는 육성도: 1진부터 강화 전 최고 단계까지 + 받은 강화."""
    kinds = set(upgrade_kinds)
    top_base = base(max_growth, form_count, kinds)
    if top_base == "2진":
        result = ["2진"]   # 사진 2장(2진이 최고)인 캐릭터의 글은 항상 2진
    else:
        limit = BASE_GROWTHS.index(top_base)
        result = BASE_GROWTHS[:limit + 1]
    result += [g for g in ("초본", "초본a", "4진") if _UPGRADE_KIND[g] in kinds]
    return result


def normalize(value):
    value = str(value or "").strip()
    if value.lower() == "초본a":
        return "초본a"
    if value not in _RANK:
        raise ValueError(f"알 수 없는 육성도: '{value}' (가능: {', '.join(GROWTHS)}, 또는 빈 값)")
    return value


def rank(value):
    return _RANK[normalize(value)]


def form_index(value, form_count):
    """이미지로 쓸 폼 번호. 폼이 모자라면 마지막 폼, 경고 문구도 함께 돌려준다."""
    value = normalize(value)
    if form_count <= 0:
        return None, "폼 이미지가 없음"
    if value == "":
        return form_count - 1, None
    index = _FORM[value]
    if index >= form_count:
        return form_count - 1, f"'{value}' 인데 폼이 {form_count}개뿐이라 마지막 폼 사용"
    return index, None
