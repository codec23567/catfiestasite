"""서버 SSH 비밀번호 로그인 켜기/끄기 (디스코드 /서버비번).

/etc/ssh/sshd_config.d/00-catfiesta-password.conf 한 파일로만 조절한다.
sshd 는 같은 설정이 여러 번 나오면 처음 것을 쓰므로, 이름이 00 으로 시작하는 이 파일이
50-cloud-init.conf 의 'PasswordAuthentication yes' 보다 먼저 읽혀서 이긴다.
바꾼 뒤 'sshd -t' 로 검사하고 통과할 때만 ssh 를 reload 한다 (이미 접속한 세션은 끊기지 않는다).
비밀번호를 꺼도 Vultr 웹 콘솔로는 언제든 들어갈 수 있다.
"""

import subprocess
from pathlib import Path

DROP_IN = Path("/etc/ssh/sshd_config.d/00-catfiesta-password.conf")
HEADER = "# 디스코드 /서버비번 으로 바뀌는 파일 (catfiesta 봇)\n"


def status():
    """True = 비밀번호 로그인 켜짐 (sshd 가 실제로 쓰는 값)."""
    out = subprocess.run(["sshd", "-T"], capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        if line.lower().startswith("passwordauthentication "):
            return line.split()[1].lower() == "yes"
    return False


def set_enabled(enabled):
    """비밀번호 로그인 켜기/끄기. 검사에 실패하면 예전 파일로 되돌리고 오류."""
    old = DROP_IN.read_text() if DROP_IN.exists() else None
    DROP_IN.write_text(HEADER + f"PasswordAuthentication {'yes' if enabled else 'no'}\n")
    DROP_IN.chmod(0o644)
    check = subprocess.run(["sshd", "-t"], capture_output=True, text=True)
    if check.returncode != 0:
        if old is None:
            DROP_IN.unlink()
        else:
            DROP_IN.write_text(old)
        raise RuntimeError(f"sshd 설정 검사 실패, 되돌렸어요: {check.stderr.strip()[:300]}")
    subprocess.run(["systemctl", "reload", "ssh"], check=True)
    now = status()
    if now != enabled:
        raise RuntimeError(f"바꿨는데 실제 값이 {'켜짐' if now else '꺼짐'} 이에요")
    return now
