"""디시 로그인 후 게시글 수정 (셀레니움). 본문은 항상 HTML 모드로 통째로 바꾼다.

    with Editor(user_id, user_pw, log) as editor:
        editor.replace_html(url, html)   # 시리즈·캐릭터 모음집 모두 HTML 모드로 본문을 통째로 교체

브라우저는 Editor 하나당 한 번만 띄우고 로그인도 한 번만 한다.
실패하면 EditError 를 던진다 (저장이 확인되지 않으면 실패로 본다).
"""

import os
import shutil
import time

from . import dcurl
from .config import USER_AGENT

LOGIN_URL = "https://sign.dcinside.com/login?s_url=https://www.dcinside.com/"

# 저장할 때 떠도 괜찮다고 알려진 경고창 문구
SAFE_ALERTS = ["유튜브 링크가 포함되어 있습니다"]



class EditError(Exception):
    pass


def _chrome_binary():
    for name in (os.environ.get("CHROME_BIN"), "google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        if name and (path := shutil.which(name) or (os.path.exists(name) and name)):
            return path
    raise EditError("크롬을 찾을 수 없어요 (CHROME_BIN 으로 경로 지정)")


class Editor:
    def __init__(self, user_id, user_pw, log=print, wait_seconds=15):
        self.user_id, self.user_pw, self.log = user_id, user_pw, log
        self.wait_seconds = wait_seconds
        self.driver = None

    # -------------------------------------------------- 브라우저

    def __enter__(self):
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options

        options = Options()
        options.binary_location = _chrome_binary()
        for arg in (
            "--headless=new", "--no-sandbox", "--disable-dev-shm-usage", "--window-size=1920,1080",
            "--disable-gpu", "--disable-extensions", "--disable-background-networking", "--disable-sync",
            "--metrics-recording-only", "--disable-default-apps", f"--user-agent={USER_AGENT}",
        ):
            options.add_argument(arg)
        options.add_experimental_option("prefs", {"profile.managed_default_content_settings.images": 2})
        self.driver = webdriver.Chrome(options=options)
        try:
            self._login()
        except Exception:
            self.driver.quit()
            raise
        return self

    def __exit__(self, *exc):
        if self.driver:
            self.driver.quit()
            self.driver = None

    def _wait(self, seconds=None):
        from selenium.webdriver.support.ui import WebDriverWait
        return WebDriverWait(self.driver, seconds or self.wait_seconds)

    def _login(self):
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support import expected_conditions as EC

        start = time.perf_counter()
        self.driver.get(LOGIN_URL)
        wait = self._wait()
        id_input = wait.until(EC.visibility_of_element_located((By.NAME, "user_id")))
        id_input.clear()
        id_input.send_keys(self.user_id)
        pw_input = wait.until(EC.visibility_of_element_located((By.NAME, "pw")))
        pw_input.clear()
        pw_input.send_keys(self.user_pw)
        wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, "button[type='submit']"))).click()
        try:
            wait.until(EC.url_changes(LOGIN_URL))
        except Exception as e:
            raise EditError("로그인 실패 (아이디/비밀번호 또는 보안문자 확인)") from e
        self.log(f"로그인 {time.perf_counter() - start:.1f}초")

    # -------------------------------------------------- 에디터 조작

    def _open(self, url):
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support import expected_conditions as EC

        self.driver.get(dcurl.modify_url(url))
        try:
            self.html_button = self._wait().until(
                EC.element_to_be_clickable((By.XPATH, "//button[normalize-space()='HTML']"))
            )
        except Exception as e:
            raise EditError("수정 페이지를 열지 못했어요 (내 글이 아니거나 삭제된 글)") from e

    def _codable(self):
        """HTML 모드로 바꾸고 소스 입력칸을 돌려준다."""
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support import expected_conditions as EC

        self.html_button.click()
        return self._wait().until(EC.visibility_of_element_located((By.CSS_SELECTOR, ".note-codable")))


    def _set_source(self, area, value, append=False):
        self.driver.execute_script(
            """
            const area = arguments[0];
            area.value = arguments[2] ? area.value + arguments[1] : arguments[1];
            area.dispatchEvent(new Event('input', { bubbles: true }));
            area.dispatchEvent(new Event('change', { bubbles: true }));
            return area.value.length;
            """,
            area, value, append,
        )



    def _save(self):
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support import expected_conditions as EC

        button = self._wait().until(EC.element_to_be_clickable((By.CSS_SELECTOR, "button.btn_blue.write")))
        before = self.driver.current_url
        button.click()

        problem = None
        try:
            alert = self._wait(3).until(EC.alert_is_present())
            text = alert.text
            alert.accept()
            self.log(f"경고창: {text}")
            if not any(k in text for k in SAFE_ALERTS):
                problem = f"알 수 없는 경고창: {text}"
        except Exception:
            pass

        try:
            self._wait(10).until(EC.url_changes(before))
        except Exception:
            errors = [e.text for e in self.driver.find_elements(By.CSS_SELECTOR, ".error_msg, .alert_msg, .layer_error") if e.text]
            problem = problem or ("저장 후 오류: " + " / ".join(errors) if errors else "저장이 확인되지 않음 (주소가 바뀌지 않음)")
        if problem:
            raise EditError(problem)

    # -------------------------------------------------- 공개 기능

    def replace_html(self, url, html):
        """본문을 html 로 통째로 바꾼다."""
        start = time.perf_counter()
        self._open(url)
        area = self._codable()
        self._set_source(area, html)
        length = self.driver.execute_script("return arguments[0].value.length;", area)
        if length != len(html):
            raise EditError(f"본문 입력 길이 불일치: {len(html)}자 중 {length}자")
        self._save()
        self.log(f"수정 완료 {time.perf_counter() - start:.1f}초: {url}")
