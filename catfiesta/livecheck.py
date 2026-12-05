"""디시에 실제로 올라가 있는 모음집과 만든 본문 비교.

이미지 주소는 비교하지 않는다 (디시가 외부 이미지를 자체 서버로 옮겨 저장하는 경우가 있어서).
링크 주소와 링크 글자, 순서만 비교한다.
"""

import html
import re

import requests

from . import dcurl
from .config import HTTP_TIMEOUT, USER_AGENT

_BODY = re.compile(r'<div class="write_div"[^>]*>(.*?)<script', re.S)
_SERIES_LINK = re.compile(r'href="([^"]+)"[^>]*><b>([^<]+)</b>')
_LIST_LINK = re.compile(r'href="(https://m\.dcinside\.com/board/[\w-]+/\d+)"')
_LNK = re.compile(r"class='lnk' href=\"(https://m\.dcinside\.com/board/[\w-]+/\d+)\"")


def fetch_body(url):
    response = requests.get(dcurl.view_url(url), headers={"User-Agent": USER_AGENT}, timeout=HTTP_TIMEOUT)
    response.raise_for_status()
    match = _BODY.search(response.text)
    if not match:
        raise ValueError("본문을 찾지 못했어요")
    return match.group(1)


def series_links(body):
    return [(url, html.unescape(text)) for url, text in _SERIES_LINK.findall(html.unescape(body) if "&lt;" not in body else body)]


def character_links(body):
    return list(dict.fromkeys(_LNK.findall(body)))


def same_as_live(target):
    """(같은지, 설명)."""
    live = fetch_body(target.url)
    if target.kind == "html":
        ours, theirs = series_links(target.body), series_links(live)
    else:
        ours = list(dict.fromkeys(_LIST_LINK.findall(target.body)))
        theirs = character_links(live)
    if ours == theirs:
        return True, "같음"
    only_ours = [x for x in ours if x not in theirs]
    only_live = [x for x in theirs if x not in ours]
    return False, f"새로 들어갈 것 {len(only_ours)}개, 빠질 것 {len(only_live)}개" + (" (순서만 다름)" if not only_ours and not only_live else "")
