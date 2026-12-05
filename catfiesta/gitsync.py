"""데이터 변경을 GitHub 에 자동으로 커밋·푸시하고, 원격 변경을 받아온다.

봇이 데이터를 바꿀 때마다 바로 푸시하지 않고 모았다가(봇의 sync 루프) 한 번에 올린다.
원격(GitHub 웹 편집, Actions 백업 실행)에서 바뀐 것은 pull --rebase 로 받는다.
"""

import subprocess
import time

from .config import REPO_DIR

TRACKED = ["data", "state", "upgrades_by_series.txt", "index.html", "categories"]


class SyncError(Exception):
    pass


def _git(*args, check=True):
    result = subprocess.run(
        ["git", *args], cwd=REPO_DIR, capture_output=True, text=True, timeout=120
    )
    if check and result.returncode != 0:
        raise SyncError(f"git {' '.join(args)}: {(result.stderr or result.stdout).strip()[:500]}")
    return result


def branch():
    return _git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()


def pull(log=print):
    """원격 변경 받기. 로컬에 커밋 안 된 데이터 변경이 있어도 autostash 로 보존한다."""
    before = _git("rev-parse", "HEAD").stdout.strip()
    _git("pull", "--rebase", "--autostash", "origin", branch())
    after = _git("rev-parse", "HEAD").stdout.strip()
    if before != after:
        log(f"원격 변경 받음: {before[:7]} -> {after[:7]}")
    return before != after


def commit_and_push(message, log=print):
    """바뀐 데이터가 있으면 커밋하고 푸시한다. 커밋했으면 True."""
    _git("add", "--", *TRACKED)
    if _git("diff", "--cached", "--quiet", check=False).returncode == 0:
        return False
    _git("commit", "-q", "-m", message)
    for attempt in range(4):
        try:
            _git("pull", "--rebase", "--autostash", "origin", branch())
            _git("push", "origin", branch())
            log(f"푸시 완료: {message}")
            return True
        except SyncError as e:
            if attempt == 3:
                raise
            log(f"푸시 재시도 ({attempt + 1}): {e}")
            time.sleep(2 ** (attempt + 1))
    return True


def dispatch_publish(keys):
    """GitHub Actions 백업 올리기 실행. 실행 목록 주소를 돌려준다."""
    result = subprocess.run(
        ["gh", "workflow", "run", "publish.yml", "--ref", branch(), "-f", f"keys={' '.join(keys)}"],
        cwd=REPO_DIR, capture_output=True, text=True, timeout=60,
    )
    if result.returncode != 0:
        raise SyncError((result.stderr or result.stdout).strip()[:500])
    repo = subprocess.run(
        ["gh", "repo", "view", "--json", "url", "-q", ".url"], cwd=REPO_DIR, capture_output=True, text=True, timeout=60,
    ).stdout.strip()
    return f"{repo}/actions/workflows/publish.yml"
