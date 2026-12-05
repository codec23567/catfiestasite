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
