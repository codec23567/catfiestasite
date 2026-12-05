"""디시 게시글 주소 해석."""

import re
from urllib.parse import parse_qs, urlparse

from .config import GALLERY_ID

_MOBILE = re.compile(r"^https?://m\.dcinside\.com/board/([\w-]+)/(\d+)")


def parse(url):
    """주소에서 (갤러리 id, 글 번호) 를 뽑는다. 디시 글 주소가 아니면 None."""
    url = str(url or "").strip()
    match = _MOBILE.match(url)
    if match:
        return match.group(1), int(match.group(2))
    parsed = urlparse(url)
    if parsed.netloc.endswith("gall.dcinside.com"):
        query = parse_qs(parsed.query)
        if "id" in query and "no" in query and query["no"][0].isdigit():
            return query["id"][0], int(query["no"][0])
    return None


def canonical(url):
    """저장용 주소 (모바일 주소로 통일). 디시 글 주소가 아니면 ValueError."""
    parsed = parse(url)
    if not parsed:
        raise ValueError(f"디시 게시글 주소가 아닙니다: {url}")
    gallery, no = parsed
    return f"https://m.dcinside.com/board/{gallery}/{no}"


def view_url(url):
    gallery, no = parse(url)
    return f"https://gall.dcinside.com/mgallery/board/view/?id={gallery}&no={no}"


def modify_url(url):
    gallery, no = parse(url)
    return f"https://gall.dcinside.com/mgallery/board/modify/?id={gallery}&no={no}"


def post_no(url):
    return parse(url)[1]


def is_our_gallery(url):
    parsed = parse(url)
    return bool(parsed) and parsed[0] == GALLERY_ID
