"""명령어 도구.

    python -m catfiesta check               데이터 검사
    python -m catfiesta crawl [--recheck]   글 정보 수집 (--recheck: 삭제 여부까지 전부 다시 확인)
    python -m catfiesta add <주소>          글 추가 (터미널에서 질문에 답하기)
    python -m catfiesta build               사이트 생성
    python -m catfiesta status              올리기 대기 중인 모음집과 경고
    python -m catfiesta preview [키...]     미리보기 파일 만들기
    python -m catfiesta publish 키... | --all   디시에 올리기 (DC_ID, DC_PW 환경변수 필요)
    python -m catfiesta baseline            실제 글과 같은 모음집을 '올린 상태'로 표시
"""

import argparse
import os
import sys

from . import checks, growth, model, service, site


def _choose(prompt, options):
    for i, option in enumerate(options, 1):
        print(f"  {i:>2}. {option}")
    while True:
        answer = input(f"{prompt} (번호 또는 이름): ").strip()
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return options[int(answer) - 1]
        matches = [o for o in options if answer and answer.replace(" ", "") in o.replace(" ", "")]
        if len(matches) == 1:
            return matches[0]
        print("  다시 골라주세요")


def cmd_add(args):
    result = service.lookup(args.url)
    info = result.info
    if info.deleted:
        sys.exit("삭제된 글이에요")
    print(f"제목  : {info.title or '(가져오지 못함)'}")
    print(f"작성자: {info.author or '(가져오지 못함)'}")
    print(f"날짜  : {info.date or '(가져오지 못함)'}")
    if result.existing:
        s, c, p = result.existing
        print(f"이미 등록된 글: {s.label} · {c.name} · {p.growth or '육성도 없음'} (계속하면 수정/이동)")
    all_series = model.load_all()
    label = _choose("시리즈", [s.label for s in all_series])
    series = next(s for s in all_series if s.label == label)
    name = _choose("캐릭터", [c.name for c in series.characters])
    value = _choose("육성도", [*growth.GROWTHS, "(없음)"])
    print(service.add_post(result.url, series.slug, name, "" if value == "(없음)" else value, info))


def cmd_status(_args):
    pending = service.targets()
    print(f"올리기 대기 {len(pending)}개")
    for t in pending:
        print(f"  [{t.key}] {t.label}" + (" (막힘)" if t.blocked else ""))
    for line in checks.warnings():
        print(f"  ⚠ {line}")


def cmd_preview(args):
    for t in service.targets(only_changed=not args.keys):
        if args.keys and t.key not in args.keys:
            continue
        print(f"{t.label}: {service.write_preview(t)}")


def cmd_publish(args):
    user_id, user_pw = os.environ.get("DC_ID"), os.environ.get("DC_PW")
    if not user_id or not user_pw:
        sys.exit("DC_ID, DC_PW 환경변수가 필요해요")
    keys = [t.key for t in service.targets()] if args.all else args.keys
    if not keys:
        print("올릴 것이 없어요")
        return
    done, failed = service.publish(keys, user_id, user_pw)
    print(f"완료 {len(done)}개, 실패 {len(failed)}개")
    for label, error in failed:
        print(f"  실패 {label}: {error}")
    if failed:
        sys.exit(1)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="catfiesta")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    crawl = sub.add_parser("crawl")
    crawl.add_argument("--recheck", action="store_true")
    add = sub.add_parser("add")
    add.add_argument("url")
    build = sub.add_parser("build")
    build.add_argument("--refresh-images", action="store_true")
    sub.add_parser("status")
    preview = sub.add_parser("preview")
    preview.add_argument("keys", nargs="*")
    publish = sub.add_parser("publish")
    publish.add_argument("keys", nargs="*")
    publish.add_argument("--all", action="store_true")
    sub.add_parser("baseline")
    args = parser.parse_args(argv)

    if args.command == "check":
        problems = checks.errors()
        for line in problems:
            print(f"✗ {line}")
        for line in checks.warnings():
            print(f"⚠ {line}")
        sys.exit(1 if problems else 0)
    elif args.command == "crawl":
        result = service.crawl_posts(recheck=args.recheck)
        sys.exit(1 if result["failed"] else 0)
    elif args.command == "add":
        cmd_add(args)
    elif args.command == "build":
        site.build(refresh_images=args.refresh_images)
    elif args.command == "status":
        cmd_status(args)
    elif args.command == "preview":
        cmd_preview(args)
    elif args.command == "publish":
        cmd_publish(args)
    elif args.command == "baseline":
        service.baseline()
