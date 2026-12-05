"""nyankodb 폼 이미지 개수 확인 (결과는 state/forms.json 에 저장해 두고 재사용)."""

import json
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from .config import FORMS_FILE, HTTP_TIMEOUT, IMAGE_URL, MAX_FORMS, USER_AGENT


def image_url(unit, form):
    return IMAGE_URL.format(unit=unit, form=form)


def _exists(url, retries=4):
    for attempt in range(retries):
        try:
            response = requests.head(url, headers={"User-Agent": USER_AGENT}, timeout=HTTP_TIMEOUT)
            if response.status_code == 200:
                return True
            if response.status_code == 404:
                return False
        except requests.RequestException:
            pass
        time.sleep(1 + attempt)
    raise RuntimeError(f"이미지 확인 실패 (네트워크): {url}")


def _count(unit):
    count = 0
    while count < MAX_FORMS and _exists(image_url(unit, count)):
        count += 1
    return count


def load():
    if FORMS_FILE.exists():
        return {int(k): v for k, v in json.loads(FORMS_FILE.read_text()).items()}
    return {}


def ensure(units, refresh=False):
    """units 의 폼 개수를 돌려준다. 캐시에 없거나 refresh 면 확인한다."""
    cache = load()
    todo = sorted({u for u in units if u is not None and (refresh or u not in cache)})
    if todo:
        with ThreadPoolExecutor(max_workers=8) as pool:
            for unit, count in zip(todo, pool.map(_count, todo)):
                cache[unit] = count
        FORMS_FILE.parent.mkdir(parents=True, exist_ok=True)
        FORMS_FILE.write_text(json.dumps({str(k): cache[k] for k in sorted(cache)}, indent=0) + "\n")
    return cache
