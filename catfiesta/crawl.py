"""디시 게시글에서 제목·작성자·날짜 가져오기."""

import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import requests
from bs4 import BeautifulSoup

from . import dcurl
from .config import HTTP_TIMEOUT, USER_AGENT


@dataclass
class PostInfo:
    url: str
    title: str = ""
    author: str = ""
    date: str = ""          # YYYY-MM-DD
    deleted: bool = False
    error: str = ""

    @property
    def ok(self):
        return self.deleted or bool(self.title and self.author and self.date)


def fetch(url):
    """글 하나. 실패해도 예외 대신 error 를 채워서 돌려준다."""
    info = PostInfo(url=url)
    try:
        response = requests.get(
            dcurl.view_url(url), headers={"User-Agent": USER_AGENT}, timeout=HTTP_TIMEOUT
        )
        if response.status_code == 404:
            info.deleted = True
            return info
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")

        # 삭제된 글은 200 으로 안내 페이지를 주기도 한다
        if soup.select_one("div.gallview_head") is None:
            if "삭제된 게시물" in response.text or "존재하지 않는" in response.text:
                info.deleted = True
                return info
            raise ValueError("글 머리 영역이 없음 (차단 페이지이거나 사이트 구조가 바뀜)")

        head = soup.select_one("div.gallview_head")

        title = head.select_one("span.title_subject")
        info.title = title.get_text(strip=True) if title else ""

        # 댓글 작성자와 헷갈리지 않도록 글 머리 영역 안에서만 찾는다
        writer = head.select_one("[data-nick]")
        if writer and writer.get("data-nick"):
            uid = writer.get("data-uid") or writer.get("data-ip") or ""
            info.author = f"{writer['data-nick']}({uid})" if uid else writer["data-nick"]

        date_tag = head.select_one("span.gall_date[title]")
        raw = date_tag["title"] if date_tag else ""
        if not raw:
            date_tag = head.select_one("span.gall_date, span.date")
            raw = date_tag.get_text(strip=True) if date_tag else ""
        match = re.search(r"(\d{4})[.-](\d{1,2})[.-](\d{1,2})", raw)
        if match:
            info.date = f"{int(match[1]):04d}-{int(match[2]):02d}-{int(match[3]):02d}"

        if not info.ok:
            missing = [k for k in ("title", "author", "date") if not getattr(info, k)]
            info.error = f"추출 실패: {', '.join(missing)}"
    except Exception as e:  # noqa: BLE001 - 어떤 오류든 재시도 대상
        info.error = str(e) or type(e).__name__
    return info


def fetch_many(urls, retries=3, workers=4, wait=5):
    """여러 글. 실패한 것만 최대 retries 번 다시 시도한다."""
    results = {}
    pending = list(dict.fromkeys(urls))
    for attempt in range(retries):
        if not pending:
            break
        if attempt:
            time.sleep(wait * 2 ** (attempt - 1))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for info in pool.map(fetch, pending):
                results[info.url] = info
        pending = [url for url in pending if not results[url].ok]
    return results
