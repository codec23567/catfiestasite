# catfiestasite

냥코 대전쟁 캐릭터 리뷰글을 관리하는 저장소.

- **캐릭터 사이트**: https://codec23567.github.io/catfiestasite/ (시리즈별 캐릭터, 진화 사진, 강화 기록, 리뷰 글 목록, 최근 리뷰. 봇이 데이터를 바꾸면 자동으로 다시 만든다)
- **냥코 DB (nyankodb)**: https://shadowgao42.github.io/nyankodb/ (캐릭터 사진·배너·육성도를 가져오는 곳. 저장소: https://github.com/shadowgao42/nyankodb)
- **모음집 자동 수정**: 디시 냥코 마이너 갤러리의 시리즈 모음집과 캐릭터 모음집 글
- **디스코드 봇**: 글 주소를 붙여넣어 등록하고, 버튼으로 모음집을 올린다

구글시트는 더 이상 쓰지 않는다. 원본 데이터는 `data/` 에만 있다.

## 사용법 (디스코드)

| 하는 일 | 방법 |
|---|---|
| 리뷰글 등록 | 채팅창에 글 주소를 붙여넣기 → 시리즈 → 캐릭터 → 육성도 선택 |
| 올리기 대기 확인 | `/상태` (모음집마다 올릴 글 주소와 바뀌는 내용) |
| 미리보기 | `/미리보기` (HTML 파일) |
| 디시에 올리기 | `/올리기` → 버튼 |
| 캐릭터 글 목록 | `/조회` |
| 캐릭터 모음집 주소 등록 | `/모음집` (글이 3개 이상이 되면 필요) |
| 잘못 등록한 글 빼기 | `/글삭제` |
| 삭제된 글 확인 | `/크롤링` |

등록만으로는 디시가 바뀌지 않는다. `/올리기` 에서 버튼을 눌러야 올라간다.

## 모음집 규칙

글 정렬: 육성도 높은 순, 같은 육성도는 오래된 글 먼저.
육성도 순서: `1진 < 2진 < 3진 < 본능 < 초본 < 초본a`, `4진` 은 초본·초본a 와 같은 최상위.
삭제된 글은 세지 않는다.

**시리즈 모음집** — 캐릭터마다 폼 이미지 + 링크 줄

| 글 수 | 링크 줄 |
|---|---|
| 0개 | 캐릭터를 넣지 않음 |
| 1개 | `이름` → 글 |
| 2개 | `이름1` / `2` → 각 글 |
| 3개 이상 | `이름` → 캐릭터 모음집 (모음집 주소가 없으면 올리기가 막힘) |

이미지는 맨 앞 글의 육성도로 폼을 고른다: `N진` → N번째 폼, 본능·초본·초본a → 3번째 폼, 빈 값 → 마지막 폼.
이미지와 이름은 캐릭터 사이트와 같다.

**캐릭터 모음집** — 글이 3개 이상이고 주소가 등록된 캐릭터만. 육성도별로

```
캐릭터(육성도)
제목 (글 링크)
작성자
작성날짜
```

글이 지워져 3개 미만이 되면 캐릭터 모음집 글은 그대로 두고, 시리즈 모음집에는 1개·2개 규칙을 쓴다.

## 데이터 형식

`data/order.txt` 시리즈 순서, `data/series/<slug>.yaml` 시리즈 하나.

```yaml
slug: dynamites
label: 다군                                   # 사이트 타일·봇 메뉴 이름
collection: https://m.dcinside.com/board/yavetwarch/1169934   # 시리즈 모음집
characters:
- name: 베이비카트                            # 사이트·모음집에 쓰는 이름
  unit: 59                                    # nyankodb 이미지 번호 (img/u/59/)
  aliases: [베카]                             # 봇에서 찾을 때 쓰는 다른 이름
  post_name: 알1리칸토                         # (선택) 디시 글에만 다르게 쓸 이름 (금칙어 피하기 등)
  section: 바스터즈                           # (선택) 사이트 페이지 안 소제목
  pair: true                                  # (선택) 사이트에서 앞 캐릭터와 나란히
  collection: https://m.dcinside.com/board/yavetwarch/1289252   # 캐릭터 모음집
  upgrades:
  - {kind: 4진, version: '13.5'}
  posts:
  - url: https://m.dcinside.com/board/yavetwarch/1288529
    growth: 4진
    title: 베이비월드 리뷰                    # title/author/date/deleted 는 크롤러가 채운다
    author: ㅇㅇ(premonition64)
    date: '2025-06-08'
```

`state/` 는 프로그램이 쓰는 파일 (폼 이미지 수, 마지막으로 올린 본문). 직접 고치지 않는다.

## 명령어

```bash
pip install -r requirements.txt
python -m catfiesta check            # 데이터 검사
python -m catfiesta crawl [--recheck]
python -m catfiesta build            # 사이트 생성 (index.html, categories/, upgrades/by_series.txt, upgrades/by_version.txt)
python -m catfiesta status           # 올리기 대기
python -m catfiesta preview
DC_ID=... DC_PW=... python -m catfiesta publish --all
python -m catfiesta.bot              # 디스코드 봇 (DISCORD_TOKEN, DC_ID, DC_PW)
```

## 서버

봇은 `deploy/catfiesta-bot.service` 로 상시 실행한다. 비밀값은 서버의 `/etc/catfiesta/secrets.env` (저장소에 넣지 않음).

```
DISCORD_TOKEN=...
DC_ID=...
DC_PW=...
```

## 코드

| 파일 | 내용 |
|---|---|
| `catfiesta/model.py` | 데이터 읽기·쓰기 |
| `catfiesta/crawl.py` | 글 제목·작성자·날짜·삭제 여부 |
| `catfiesta/render.py` | 모음집 본문 생성 |
| `catfiesta/diff.py` | 올리기 대기 변경 내용 설명 |
| `catfiesta/dcinside.py` | 디시 로그인·글 수정 (셀레니움) |
| `catfiesta/site.py` | 캐릭터 사이트 생성 |
| `catfiesta/service.py` | 봇·명령어가 같이 쓰는 작업 |
| `catfiesta/bot.py` | 디스코드 봇 |
