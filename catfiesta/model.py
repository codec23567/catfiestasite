"""데이터 모델과 YAML 읽기/쓰기.

data/order.txt          시리즈 순서 (한 줄에 slug 하나)
data/series/<slug>.yaml 시리즈 하나

YAML 형식은 README.md 의 "데이터 형식" 참고.
"""

import fcntl
import os
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date as Date

import yaml

from . import dcurl, growth
from .config import DATA_DIR, ORDER_FILE, REPO_DIR


@dataclass
class Post:
    url: str
    growth: str = ""
    title: str = ""
    author: str = ""
    date: str = ""            # YYYY-MM-DD
    deleted: bool = False

    @property
    def no(self):
        return dcurl.post_no(self.url)

    @property
    def crawled(self):
        return self.deleted or bool(self.title and self.author and self.date)

    @property
    def display_date(self):
        return self.date.replace("-", ". ") if self.date else ""

    def to_dict(self):
        data = {"url": self.url}
        if self.growth:
            data["growth"] = self.growth
        for key in ("title", "author", "date"):
            if getattr(self, key):
                data[key] = getattr(self, key)
        if self.deleted:
            data["deleted"] = True
        return data

    @classmethod
    def from_dict(cls, data):
        return cls(
            url=dcurl.canonical(data["url"]),
            growth=growth.normalize(data.get("growth", "")),
            title=str(data.get("title", "") or ""),
            author=str(data.get("author", "") or ""),
            date=_date_str(data.get("date", "")),
            deleted=bool(data.get("deleted", False)),
        )


@dataclass
class Upgrade:
    kind: str
    version: str


@dataclass
class Character:
    name: str                 # 사이트와 모음집 게시글에 쓰는 이름
    unit: int | None          # nyankodb 이미지 폴더 번호
    aliases: list = field(default_factory=list)
    section: str = ""         # 사이트 페이지 안 소제목
    pair: bool = False        # 사이트에서 바로 앞 캐릭터와 한 칸에 나란히
    collection: str = ""      # 캐릭터 모음집 게시글 (링크 3개 이상일 때 사용)
    upgrades: list = field(default_factory=list)
    posts: list = field(default_factory=list)
    post_name: str = ""       # 디시 글에만 다르게 쓸 이름 (금칙어 피하기 등). 비면 name
    max_growth: str = ""      # 강화 전 최고 단계 (2진/3진/본능). 비면 폼 사진 개수로 (3장 이상이면 3진)
    collection_plain: bool = False   # 캐릭터 모음집을 단순 양식으로: '이름(육성도)' 줄 없이, 글은 데이터 순서 그대로
    collection_image: str = ""       # 캐릭터 모음집 맨 위 사진을 이 육성도 사진 하나로 고정 (예: 2진)
    keep_order: bool = False         # 글 순서를 육성도로 정렬하지 않고 데이터 순서 그대로 (시리즈·캐릭터 모음집·사이트)

    @property
    def dc_name(self):
        """디시 게시글(시리즈·캐릭터 모음집)에 쓰는 이름."""
        return self.post_name or self.name

    def names(self):
        """찾을 때 쓰는 이름들 (예전 짧은 이름 등은 aliases 에)."""
        return [self.name, *([self.post_name] if self.post_name else []), *self.aliases]

    def top_growth(self, form_count=None):
        return growth.top(self.max_growth, form_count, [u.kind for u in self.upgrades])

    def next_growths(self, form_count=None):
        return growth.next_growths(self.max_growth, form_count, [u.kind for u in self.upgrades])

    def available_growths(self, form_count=None):
        return growth.available([u.kind for u in self.upgrades], form_count, self.max_growth)

    def live_posts(self):
        """삭제되지 않은 글. 육성도 높은 순, 같은 육성도는 오래된 글 먼저 (keep_order 면 데이터 순서 그대로)."""
        posts = [p for p in self.posts if not p.deleted]
        if self.keep_order:
            return posts
        return sorted(posts, key=lambda p: (-growth.rank(p.growth), p.date or "9999", p.no))

    def to_dict(self):
        data = {"name": self.name, "unit": self.unit}
        if self.post_name:
            data["post_name"] = self.post_name
        if self.aliases:
            data["aliases"] = list(self.aliases)
        if self.section:
            data["section"] = self.section
        if self.pair:
            data["pair"] = True
        if self.collection:
            data["collection"] = self.collection
        if self.max_growth:
            data["max_growth"] = self.max_growth
        if self.collection_plain:
            data["collection_plain"] = True
        if self.collection_image:
            data["collection_image"] = self.collection_image
        if self.keep_order:
            data["keep_order"] = True
        if self.upgrades:
            data["upgrades"] = [{"kind": u.kind, "version": u.version} for u in self.upgrades]
        if self.posts:
            data["posts"] = [p.to_dict() for p in self.posts]
        return data

    @classmethod
    def from_dict(cls, data):
        return cls(
            name=str(data["name"]),
            unit=data.get("unit"),
            post_name=str(data.get("post_name", "") or ""),
            aliases=_aliases(data),
            section=str(data.get("section", "") or ""),
            pair=bool(data.get("pair", False)),
            collection=dcurl.canonical(data["collection"]) if data.get("collection") else "",
            max_growth=str(data.get("max_growth", "") or ""),
            collection_plain=bool(data.get("collection_plain", False)),
            collection_image=growth.normalize(data.get("collection_image", "")),
            keep_order=bool(data.get("keep_order", False)),
            upgrades=[Upgrade(str(u["kind"]), str(u["version"])) for u in data.get("upgrades", []) or []],
            posts=[Post.from_dict(p) for p in data.get("posts", []) or []],
        )


@dataclass
class Series:
    slug: str
    label: str                # 짧은 이름 (사이트 타일, 봇 메뉴)
    title: str = ""           # 긴 이름
    collection: str = ""      # 시리즈 모음집 게시글
    characters: list = field(default_factory=list)
    group: str = ""           # "콜라보" 면 콜라보 리뷰 모음집 글에 들어간다
    banner: str = ""          # 배너 사진: nyankodb 배너 번호(예: 925) 또는 사진 주소 / assets/ 경로
    intro: list = field(default_factory=list)   # 시리즈 글 맨 위 소개 (배너 사진 + 이 줄들). 비면 소개 없음
    notes: list = field(default_factory=list)   # 시리즈 글 맨 아래 정리글 [{url, title}]

    @property
    def banner_url(self):
        from .config import BANNER_URL, REPO_RAW_URL
        b = str(self.banner or "").strip()
        if not b:
            return ""
        if b.isdigit():
            return BANNER_URL.format(n=b)
        if b.startswith("assets/"):
            return REPO_RAW_URL.format(path=b)
        return b

    def to_dict(self):
        data = {"slug": self.slug, "label": self.label}
        if self.title:
            data["title"] = self.title
        if self.collection:
            data["collection"] = self.collection
        if self.group:
            data["group"] = self.group
        if self.banner:
            data["banner"] = self.banner
        if self.intro:
            data["intro"] = list(self.intro)
        if self.notes:
            data["notes"] = [dict(n) for n in self.notes]
        data["characters"] = [c.to_dict() for c in self.characters]
        return data

    @classmethod
    def from_dict(cls, data):
        return cls(
            slug=data["slug"],
            label=str(data["label"]),
            title=str(data.get("title", "") or ""),
            collection=dcurl.canonical(data["collection"]) if data.get("collection") else "",
            characters=[Character.from_dict(c) for c in data.get("characters", []) or []],
            group=str(data.get("group", "") or ""),
            banner=str(data.get("banner", "") or ""),
            intro=[str(x) for x in data.get("intro", []) or []],
            notes=[{"url": dcurl.canonical(n["url"]), "title": str(n.get("title", ""))} for n in data.get("notes", []) or []],
        )

    def find(self, name):
        """이름(사이트 이름, 짧은 이름, 다른 이름)으로 캐릭터 찾기."""
        key = _key(name)
        for character in self.characters:   # 사이트·디시 이름이 먼저
            if key in {_key(n) for n in (character.name, character.post_name) if n}:
                return character
        for character in self.characters:   # 그다음 별명 (여러 캐릭터가 같은 별명이면 앞 캐릭터)
            if key in {_key(n) for n in character.aliases if n}:
                return character
        return None


def _aliases(data):
    names = [str(a) for a in data.get("aliases", []) or []]
    old = str(data.get("short", "") or "")      # 예전 형식 호환
    if old and old != data["name"] and old not in names:
        names.insert(0, old)
    return names


def _key(name):
    return str(name).replace(" ", "").lower()


def _date_str(value):
    if not value:
        return ""
    if isinstance(value, Date):
        return value.isoformat()
    text = str(value).strip().replace(". ", "-").replace(".", "-").rstrip("-")
    parts = text.split("-")
    if len(parts) == 3:
        return f"{int(parts[0]):04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"
    raise ValueError(f"날짜 형식이 아닙니다: {value}")


# ------------------------------------------------------------
# 읽기 / 쓰기
# ------------------------------------------------------------

class _Dumper(yaml.SafeDumper):
    pass


def _str_presenter(dumper, value):
    # 버전 "13.0" 같은 값이 숫자로 바뀌지 않도록 SafeDumper 가 알아서 따옴표를 붙인다
    return dumper.represent_scalar("tag:yaml.org,2002:str", value)


_Dumper.add_representer(str, _str_presenter)


def _flow_dict(dumper, value):
    return dumper.represent_mapping("tag:yaml.org,2002:map", value, flow_style=True)


class _Flow(dict):
    pass


_Dumper.add_representer(_Flow, _flow_dict)


def _dump(series):
    data = series.to_dict()
    for character in data["characters"]:
        if "upgrades" in character:
            character["upgrades"] = [_Flow(u) for u in character["upgrades"]]
    header = (
        f"# {series.label} — 직접 고쳐도 되고, 봇이 고치기도 한다.\n"
        "# title/author/date/deleted 는 크롤러가 채운다.\n"
    )
    return header + yaml.dump(data, Dumper=_Dumper, allow_unicode=True, sort_keys=False, width=200)


def series_order():
    if not ORDER_FILE.exists():
        return []
    lines = ORDER_FILE.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def load_all():
    order = series_order()
    found = {path.stem: path for path in DATA_DIR.glob("*.yaml")}
    missing = [slug for slug in order if slug not in found]
    if missing:
        raise ValueError(f"order.txt 에 있는데 파일이 없음: {missing}")
    slugs = order + sorted(slug for slug in found if slug not in order)
    result = []
    for slug in slugs:
        data = yaml.safe_load(found[slug].read_text(encoding="utf-8"))
        series = Series.from_dict(data)
        if series.slug != slug:
            raise ValueError(f"{found[slug].name}: slug 가 파일 이름과 다름 ({series.slug})")
        result.append(series)
    return result


def save(series):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / f"{series.slug}.yaml"
    text = _dump(series)
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def save_order(slugs):
    ORDER_FILE.parent.mkdir(parents=True, exist_ok=True)
    ORDER_FILE.write_text("# 시리즈 순서 (사이트 타일, 봇 메뉴 순서)\n" + "\n".join(slugs) + "\n", encoding="utf-8")


@contextmanager
def locked():
    """데이터를 고치는 동안 다른 프로세스(봇, 타이머)가 동시에 고치지 못하게 막는다."""
    lock_path = REPO_DIR / "state" / ".lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def find_post(all_series, url):
    """이미 등록된 글이면 (시리즈, 캐릭터, 글)."""
    no = dcurl.post_no(url)
    for series in all_series:
        for character in series.characters:
            for post in character.posts:
                if post.no == no:
                    return series, character, post
    return None
