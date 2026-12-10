"""데이터 검사.

errors   : 고쳐야 하는 것 (같은 글이 두 곳에, 같은 이름이 한 시리즈에 둘 등)
warnings : 알아둘 것 (모음집 글이 필요한 캐릭터, 폼이 모자란 육성도 등)
"""

from collections import Counter

from . import forms, model, render


def errors(all_series=None):
    all_series = all_series or model.load_all()
    problems = []

    seen = {}
    for s in all_series:
        for c in s.characters:
            for p in c.posts:
                where = f"{s.label} {c.name}"
                if p.no in seen:
                    problems.append(f"글 {p.no} 가 두 곳에 있음: {seen[p.no]}, {where}")
                seen[p.no] = where

    slugs = Counter(s.slug for s in all_series)
    problems += [f"시리즈 slug 중복: {slug}" for slug, n in slugs.items() if n > 1]

    for s in all_series:
        # 사이트·디시 이름은 시리즈 안에서 하나뿐이어야 한다. 별명은 여러 캐릭터가 같이 가져도 된다 (검색하면 다 나옴).
        key = lambda x: x.replace(" ", "")   # noqa: E731
        main = Counter(n for c in s.characters for n in {key(x) for x in (c.name, c.post_name) if x})
        problems += [f"{s.label}: 이름 '{n}' 이 여러 캐릭터에 있음" for n, k in main.items() if k > 1]
        for c in s.characters:
            for a in c.aliases:
                owners = [o.name for o in s.characters if o is not c and key(a) in {key(x) for x in (o.name, o.post_name) if x}]
                if owners:
                    problems.append(f"{s.label} {c.name}: 별명 '{a}' 이 다른 캐릭터({owners[0]})의 이름과 같음")
        for c in s.characters:
            if c.unit is None:
                problems.append(f"{s.label} {c.name}: unit(이미지 번호) 없음")
    return problems


def warnings(all_series=None):
    all_series = all_series or model.load_all()
    counts = forms.ensure([c.unit for s in all_series for c in s.characters])
    result = []
    for target in render.all_targets(all_series, counts):
        result += [f"{target.label}: {w}" for w in target.warnings]
    for s in all_series:
        for c in s.characters:
            failed = [p.no for p in c.posts if not p.crawled]
            if failed:
                result.append(f"{s.label} {c.name}: 정보를 못 가져온 글 {failed}")
    return result
