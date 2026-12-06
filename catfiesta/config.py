"""경로와 상수. 다른 모듈은 여기 값만 쓴다."""

import os
from pathlib import Path

REPO_DIR = Path(os.environ.get("CATFIESTA_REPO", Path(__file__).resolve().parent.parent))

DATA_DIR = REPO_DIR / "data" / "series"      # 원본 데이터 (시리즈마다 YAML 1개)
ORDER_FILE = REPO_DIR / "data" / "order.txt"  # 시리즈 순서
STATE_DIR = REPO_DIR / "state"               # 기계가 쓰는 파일
FORMS_FILE = STATE_DIR / "forms.json"        # 캐릭터별 폼 이미지 개수
PUBLISHED_FILE = STATE_DIR / "published.json"
LINK_TITLES_FILE = STATE_DIR / "link_titles.json"   # 라인업 메모 맨 위 링크 글의 실제 제목  # 마지막으로 올린 본문 해시
PREVIEW_DIR = STATE_DIR / "preview"          # 미리보기 파일 (git 제외)

SITE_DIR = REPO_DIR                          # GitHub Pages 가 서비스하는 위치
UPGRADES_DIR = REPO_DIR / "upgrades"

# 초본/4진 라인업 메모 글 (강화 기록으로 자동 작성)
LINEUP_URL = "https://m.dcinside.com/board/yavetwarch/1423177"
# 맨 위 링크 글자는 그 글의 실제 제목을 가져와 쓴다 (state/link_titles.json, 매일 점검·/상태·/올리기 때 갱신). 여기 글자는 못 가져왔을 때만
LINEUP_TOP_LINKS = [
    ("https://m.dcinside.com/board/yavetwarch/1475496", "4진, 초본 라인업 정리글1 다군~닼히 (16.0)"),
    ("https://m.dcinside.com/board/yavetwarch/1537021", "4진, 초본 라인업 정리글2 갓즈~바스터즈 (16.0)"),
]
LINEUP_BOTTOM_LINK = ("https://m.dcinside.com/board/yavetwarch/1499797", "버전별 초/4 업데이트 목록")
# 초본/4진 리뷰 모음집 글 (초본·초본a·4진 리뷰만 시리즈별로)
REVIEWS_URL = "https://m.dcinside.com/board/yavetwarch/1397406"
# 버전별 초/4 업데이트 목록 글 (강화 기록으로 자동 작성)
VERSIONS_URL = LINEUP_BOTTOM_LINK[0]
UPGRADES_BY_SERIES = UPGRADES_DIR / "by_series.txt"     # 시리즈별 강화 기록
UPGRADES_BY_VERSION = UPGRADES_DIR / "by_version.txt"   # 버전별 강화 기록

GALLERY_ID = "yavetwarch"

BANNER_URL = "https://raw.githubusercontent.com/shadowgao42/nyankodb/main/img/bnr/gatya_bnr{n}.png"
REPO_RAW_URL = "https://raw.githubusercontent.com/codec23567/catfiestasite/main/{path}"   # 저장소에 올린 사진 (assets/...)
# 콜라보 리뷰 모음집 글 (group: 콜라보 인 시리즈마다 배너 + 시리즈 글 링크)
COLLAB_URL = "https://m.dcinside.com/board/yavetwarch/1170066"
IMAGE_URL = "https://raw.githubusercontent.com/shadowgao42/nyankodb/main/img/u/{unit}/{form}.png"
MAX_FORMS = 10

HTTP_TIMEOUT = 30
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
)
