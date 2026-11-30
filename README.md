# catfiestasite

냥코 대전쟁 캐릭터를 시리즈별로 모아 보는 정적 사이트.

## 파일

| 파일 | 설명 |
|---|---|
| `characters.txt` | 페이지·캐릭터·이미지 번호 목록. **사이트 내용은 여기서만 고친다.** |
| `upgrades.txt` | 버전별 강화 기록 (어느 버전에 어느 캐릭터가 초본·4진 등을 받았는지). 이름은 `characters.txt` 와 같게 적는다. |
| `upgrades_by_series.txt` | `upgrades.txt` 를 시리즈(페이지)별로 다시 묶은 것. 자동 생성 — 직접 고치지 않는다. |
| `character_posts.csv` | 구글시트 시리즈 탭(다군~바스/인축)에서 뽑은 캐릭터별 글 목록: 이름, 링크, 육성도, 강화버전, 날짜, 작성자, 모음집링크. 글 1개당 1행. |
| `build_site.py` | `characters.txt` 를 읽어 `index.html` 과 `categories/*.html` 을 만든다. |
| `index.html` | 메인 화면 (페이지 타일). 자동 생성 — 직접 고치지 않는다. |
| `categories/` | 페이지별 캐릭터 목록. 자동 생성 — 직접 고치지 않는다. |

## 수정 방법

1. `characters.txt` 를 고친다 (형식은 파일 맨 위 주석 참고).
   - `이름 : 번호` — 번호는 [nyankodb](https://github.com/shadowgao42/nyankodb/tree/main/img/u) 의 `img/u/<번호>/` 폴더 번호
     (그 폴더의 `0.png, 1.png, ...` 를 전부 폼 이미지로 보여준다)
2. `python3 build_site.py` 실행 (외부 패키지 불필요, 이미지 확인을 위해 인터넷 필요)
3. 바뀐 `characters.txt`, `index.html`, `categories/` 를 함께 커밋한다.
