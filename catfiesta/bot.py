"""디스코드 봇.

채팅창에 디시 글 주소를 붙여넣으면
    글 정보 표시 -> 시리즈 선택 -> 캐릭터 선택 -> 육성도 선택 -> 저장
슬래시 명령
    /상태      올리기 대기 중인 모음집과 경고
    /미리보기  모음집 미리보기 파일
    /올리기    고른 모음집을 디시에 올리기
    /조회      캐릭터에 등록된 글 보기 (캐릭터를 비우면 시리즈 전체 요약)
    /모음집    캐릭터 모음집 주소 등록
    /시리즈추가  새 시리즈 (이름, 글 주소, 배너 번호, 콜라보 여부)
    /캐릭터추가  시리즈 맨 끝에 새 캐릭터 (시리즈, 이름, 번호). 이미 있으면 새로 받은 육성도를 물어봄
    /강화추가  새로 받은 육성도 (2진->3진, 3진->본능, 본능->초본·4진, 초본->초본a). 초본·4진은 버전도
    /서버비번  서버 SSH 비밀번호 로그인 켜기/끄기/상태 (켜기는 N분 뒤 자동 끄기 가능)
    /글삭제    등록된 글 빼기
    /크롤링    모든 글 정보와 삭제 여부 다시 확인

자동 작업
    데이터가 바뀌면 1분 안에 GitHub 에 커밋·푸시 (사이트·백업용)
    매일 04:37 모든 글 다시 확인, 끝나면 DM (이상 없음 또는 삭제·실패·링크 제목 변경)
    서버에서 올리기가 실패하면 'GitHub Actions 로 다시 시도' 버튼

봇 주인(디스코드 개발자 포털의 애플리케이션 소유자)만 쓸 수 있다.
실행: DISCORD_TOKEN, DC_ID, DC_PW 환경변수 + python -m catfiesta.bot
"""

import asyncio
import datetime
import logging
import os
import re
from functools import partial
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import tasks

from . import forms, gitsync, growth, model, nyankodb, service, site

log = logging.getLogger("catfiesta.bot")

URL_PATTERN = re.compile(r"https?://(?:m\.dcinside\.com/board/[\w-]+/\d+|gall\.dcinside\.com/\S+)")
VIEW_TIMEOUT = 15 * 60
NONE_GROWTH = "없음"

KST = ZoneInfo("Asia/Seoul")
DAILY_CHECK_TIME = datetime.time(hour=4, minute=37, tzinfo=KST)
SYNC_SECONDS = 60          # 데이터 변경을 모았다가 이 간격으로 GitHub 에 푸시
PULL_EVERY = 10            # SYNC_SECONDS 의 몇 배마다 원격 변경을 받을지 (10분)

publish_lock = asyncio.Lock()
changes = []               # 아직 GitHub 에 올리지 않은 변경 설명


async def refresh_link_titles():
    """라인업 메모 맨 위 링크 글 제목 다시 가져오기. 바뀐 줄 목록 (실패는 조용히 넘어감)."""
    try:
        changes = await run(service.refresh_link_titles, log.info)
    except Exception:  # noqa: BLE001
        log.exception("링크 제목 갱신 실패")
        return []
    if changes:
        mark_changed("링크 제목: " + ", ".join(new for _, new in changes))
    return [f"🔗 링크 제목 바뀜: {old} → {new}" for old, new in changes]


def mark_changed(reason):
    changes.append(reason)


async def run(func, *args, **kwargs):
    """막히는 작업(크롤링, 셀레니움)은 스레드에서."""
    return await asyncio.get_running_loop().run_in_executor(None, partial(func, *args, **kwargs))


def chunks(items, size=25):
    return [items[i:i + size] for i in range(0, len(items), size)]


def pending_summary(detail=True, only=None):
    """올리기 대기 목록. detail 이면 모음집마다 올릴 글 주소와 바뀌는 내용을 적는다.
    only 를 주면 그 키의 모음집만 자세히 적고 나머지는 이름만."""
    from . import diff
    pending = service.targets()
    if not pending:
        return "📮 올리기 대기 없음 ✨"
    all_series = model.load_all()
    lines = [f"📮 올리기 대기 **{len(pending)}개**"]
    for t in pending:
        mark = " ⛔" if t.blocked else ""
        if detail and (only is None or t.key in only):
            lines.append(f"\n**{t.label}**{mark}  <{t.url}>" if t.url else f"\n**{t.label}**{mark}")
            lines += [f"　{line}" for line in diff.describe(t, all_series)]
        else:
            lines.append(f"- {t.label}{mark}")
    return "\n".join(lines)


def split_message(text, limit=1900):
    """디스코드 글자 수 제한에 맞게 나눈다. 빈 줄로 나뉜 덩어리(캐릭터 하나 등)는 가능하면 자르지 않고,
    덩어리 하나가 제한보다 길 때만 줄 단위로 자른다."""
    lines = []
    for block in text.split("\n\n"):
        lines.append(block.split("\n"))
    parts, current = [], ""
    for block_lines in lines:
        block = "\n".join(block_lines)
        if len(block) + 2 <= limit:
            if current and len(current) + len(block) + 2 > limit:
                parts.append(current)
                current = ""
            current += block + "\n\n"
            continue
        for line in block_lines:   # 너무 긴 덩어리: 줄 단위
            if len(current) + len(line) + 1 > limit and current:
                parts.append(current)
                current = ""
            current += line[:limit] + "\n"
        current += "\n"
    if current.strip():
        parts.append(current)
    return parts


async def send_long(send, text, **kwargs):
    """긴 글은 나눠 보낸다. kwargs(view, files 등)는 마지막 메시지에만 붙인다."""
    parts = split_message(text)
    for i, part in enumerate(parts):
        last = i == len(parts) - 1
        await send(part, **(kwargs if last else {}))


# ------------------------------------------------------------
# 글 추가 흐름
# ------------------------------------------------------------

def _norm(text):
    return re.sub(r"\s+", "", str(text or "")).lower()


def find_characters(text, all_series):
    """이름(별명 포함)으로 캐릭터 찾기. 띄어쓰기·대소문자 무시. 정확히 같은 이름이 있으면 그것만."""
    key = _norm(text)
    if not key:
        return []
    exact = [(s, c) for s in all_series for c in s.characters if any(_norm(n) == key for n in c.names())]
    if exact:
        return exact
    return [(s, c) for s in all_series for c in s.characters if any(key in _norm(n) for n in c.names())]


def title_guesses(title, all_series):
    """글 제목에 이름(2글자 이상)이 들어 있는 캐릭터. 긴 이름이 먼저."""
    t = _norm(title)
    if not t:
        return []
    hits = []
    for s in all_series:
        for c in s.characters:
            names = [_norm(n) for n in c.names() if len(_norm(n)) >= 2]
            best = max((len(n) for n in names if n in t), default=0)
            if best:
                hits.append((best, s, c))
    hits.sort(key=lambda x: -x[0])
    return [(s, c) for _, s, c in hits]


class CharacterSearchModal(discord.ui.Modal):
    """글 등록: 캐릭터 이름으로 바로 찾기."""
    def __init__(self, flow):
        super().__init__(title="캐릭터 이름으로 찾기", timeout=VIEW_TIMEOUT)
        self.flow = flow
        self.name = discord.ui.TextInput(label="캐릭터 이름 (일부만 써도 돼요)", max_length=40)
        self.add_item(self.name)

    async def on_submit(self, interaction):
        await self.flow.search(interaction, self.name.value.strip())


class AddFlow(discord.ui.View):
    def __init__(self, owner_id, lookup):
        super().__init__(timeout=VIEW_TIMEOUT)
        self.owner_id = owner_id
        self.lookup = lookup
        self.series = None
        self.character = None
        self.message = None
        self.show_series()

    async def interaction_check(self, interaction):
        return interaction.user.id == self.owner_id

    async def on_timeout(self):
        if self.message:
            try:
                await self.message.edit(content="⌛ 시간이 지나 취소됐어요. 주소를 다시 붙여넣어 주세요.", view=None)
            except discord.HTTPException:
                pass

    # ---------- 화면

    def header(self):
        info = self.lookup.info
        lines = [
            f"📄 **{info.title or '(제목을 가져오지 못함)'}**",
            f"✍️ {info.author or '?'} · 📅 {info.date.replace('-', '. ') if info.date else '?'}",
            f"<{self.lookup.url}>",
        ]
        if info.error:
            lines.append(f"⚠️ 글 정보를 다 가져오지 못했어요: {info.error} (저장은 할 수 있어요)")
        if self.lookup.existing:
            s, c, p = self.lookup.existing
            lines.append(f"ℹ️ 이미 등록된 글: {s.label} · {c.name} · {p.growth or '육성도 없음'} → 고르면 수정/이동돼요")
        return "\n".join(lines)

    def content(self, step):
        picked = " · ".join(x for x in (
            self.series.label if self.series else "",
            self.character.name if self.character else "",
        ) if x)
        return f"{self.header()}\n\n**{step}**" + (f"  ({picked})" if picked else "")

    def show_series(self, group=None):
        """시리즈 선택. 콜라보 같은 묶음은 한 항목으로 보이고, 고르면 그 아래에 묶음 안 시리즈 목록이 뜬다."""
        self.clear_items()
        all_series = model.load_all()
        options, groups = [], []
        for s in all_series:
            if not s.group:
                options.append(discord.SelectOption(label=s.label, value=s.slug))
            elif s.group not in groups:
                groups.append(s.group)
                count = sum(1 for x in all_series if x.group == s.group)
                options.append(discord.SelectOption(label=f"{s.group} ▸", value=f"group:{s.group}",
                                                    description=f"시리즈 {count}개", default=s.group == group))
        select = discord.ui.Select(placeholder="시리즈 선택", options=options[:25], row=0)
        select.callback = self.on_series
        self.add_item(select)
        if group:
            sub = discord.ui.Select(
                placeholder=f"{group} 시리즈 선택",
                options=[discord.SelectOption(label=s.label, value=s.slug) for s in all_series if s.group == group][:25],
                row=1,
            )
            sub.callback = self.on_series
            self.add_item(sub)
        else:
            guesses = title_guesses(self.lookup.info.title, all_series)
            if guesses:
                pick = discord.ui.Select(
                    placeholder="💡 제목에서 찾은 캐릭터",
                    options=[discord.SelectOption(label=f"{c.name}", value=f"{s.slug}|{c.name}", description=s.label)
                             for s, c in guesses[:25]],
                    row=1,
                )
                pick.callback = self.on_found
                self.add_item(pick)
        search = discord.ui.Button(label="🔍 캐릭터 이름으로 찾기", style=discord.ButtonStyle.primary, row=2)
        search.callback = self.open_search
        self.add_item(search)
        self.add_cancel(row=2)

    def show_found(self, found):
        """이름 검색 결과가 여러 개일 때."""
        self.clear_items()
        pick = discord.ui.Select(
            placeholder="캐릭터 선택",
            options=[discord.SelectOption(label=c.name, value=f"{s.slug}|{c.name}", description=s.label)
                     for s, c in found[:25]],
            row=0,
        )
        pick.callback = self.on_found
        self.add_item(pick)
        search = discord.ui.Button(label="🔍 다시 찾기", style=discord.ButtonStyle.primary, row=1)
        search.callback = self.open_search
        self.add_item(search)
        self.add_back(self.show_series, row=1)
        self.add_cancel(row=1)

    def show_characters(self):
        self.clear_items()
        for i, group in enumerate(chunks(self.series.characters)[:4]):
            first, last = group[0].name, group[-1].name
            select = discord.ui.Select(
                placeholder=f"캐릭터 선택 ({first} ~ {last})" if len(self.series.characters) > 25 else "캐릭터 선택",
                options=[
                    discord.SelectOption(label=c.name, value=c.name, description=f"글 {len(c.live_posts())}개")
                    for c in group
                ],
                row=i,
            )
            select.callback = self.on_character
            self.add_item(select)
        self.add_back(self.show_series, row=4)
        self.add_cancel(row=4)

    def show_growths(self):
        self.clear_items()
        c = self.character
        choices = c.available_growths(forms.load().get(c.unit))
        # 이미 등록된 글의 육성도는 목록에 없더라도 남겨 둔다 (기존 값 유지용)
        if self.lookup.existing and self.lookup.existing[1].name == c.name:
            current = self.lookup.existing[2].growth
            if current and current not in choices:
                choices = [g for g in growth.GROWTHS if g in choices or g == current]
        for i, value in enumerate([*choices, NONE_GROWTH]):
            button = discord.ui.Button(label=value, style=discord.ButtonStyle.primary, row=i // 4)
            button.callback = partial(self.on_growth, value)
            self.add_item(button)
        self.add_back(self.show_characters, row=2)
        self.add_cancel(row=2)

    def add_back(self, target, row=None):
        button = discord.ui.Button(label="← 뒤로", style=discord.ButtonStyle.secondary, row=row)

        async def back(interaction):
            if target == self.show_series:
                group = self.series.group if self.series else None   # 콜라보 시리즈였으면 콜라보 목록이 펼쳐진 채로
                target(group or None)
                step = f"{group} 시리즈를 골라주세요" if group else "시리즈를 골라주세요"
                self.series = None
            else:
                target()
                step = "캐릭터를 골라주세요"
            self.character = None
            await interaction.response.edit_message(content=self.content(step), view=self)

        button.callback = back
        self.add_item(button)

    def add_cancel(self, row=None):
        button = discord.ui.Button(label="취소", style=discord.ButtonStyle.danger, row=row)

        async def cancel(interaction):
            self.stop()
            await interaction.response.edit_message(content=f"{self.header()}\n\n취소했어요.", view=None)

        button.callback = cancel
        self.add_item(button)

    # ---------- 선택 처리

    async def on_series(self, interaction):
        slug = interaction.data["values"][0]
        if slug.startswith("group:"):
            group = slug.split(":", 1)[1]
            self.show_series(group)
            await interaction.response.edit_message(content=self.content(f"{group} 시리즈를 골라주세요"), view=self)
            return
        self.series = next(s for s in model.load_all() if s.slug == slug)
        self.show_characters()
        await interaction.response.edit_message(content=self.content("캐릭터를 골라주세요"), view=self)

    async def open_search(self, interaction):
        await interaction.response.send_modal(CharacterSearchModal(self))

    async def search(self, interaction, text):
        found = find_characters(text, model.load_all())
        if len(found) == 1:
            self.series, self.character = found[0]
            self.show_growths()
            await interaction.response.edit_message(content=self.content("육성도를 골라주세요"), view=self)
        elif found:
            self.series = self.character = None
            self.show_found(found)
            await interaction.response.edit_message(
                content=self.content(f"'{text}' 검색 결과 {len(found)}명 — 골라주세요"), view=self)
        else:
            self.series = self.character = None
            self.show_series()
            await interaction.response.edit_message(
                content=self.content(f"'{text}' 와 맞는 캐릭터가 없어요. 다시 찾거나 시리즈를 골라주세요"), view=self)

    async def on_found(self, interaction):
        slug, name = interaction.data["values"][0].split("|", 1)
        self.series = next(s for s in model.load_all() if s.slug == slug)
        self.character = self.series.find(name)
        self.show_growths()
        await interaction.response.edit_message(content=self.content("육성도를 골라주세요"), view=self)

    async def on_character(self, interaction):
        self.character = self.series.find(interaction.data["values"][0])
        self.show_growths()
        await interaction.response.edit_message(content=self.content("육성도를 골라주세요"), view=self)

    async def on_growth(self, value, interaction):
        value = "" if value == NONE_GROWTH else value
        await interaction.response.edit_message(content=self.content("저장 중…"), view=None)
        self.stop()
        try:
            result = await run(
                service.add_post, self.lookup.url, self.series.slug, self.character.name, value, self.lookup.info
            )
        except Exception as e:  # noqa: BLE001
            await interaction.edit_original_response(content=f"{self.header()}\n\n❌ 저장 실패: {e}")
            return
        mark_changed(f"글 등록: {result}")
        summary = await run(pending_summary, True, {f"series:{self.series.slug}", *self._character_keys()})
        text = f"{self.header()}\n\n✅ **{result}**\n\n{summary}"
        parts = split_message(text)
        await interaction.edit_original_response(content=parts[0])
        for part in parts[1:]:
            await interaction.followup.send(part)

    def _character_keys(self):
        return {f"character:{self.series.slug}:{self.character.unit}"} if self.character else set()


# ------------------------------------------------------------
# 올리기 화면
# ------------------------------------------------------------

class VersionModal(discord.ui.Modal):
    """강화 버전 입력 창."""
    def __init__(self, series_slug, character_name, kind):
        super().__init__(title=f"{character_name} {kind}"[:45], timeout=VIEW_TIMEOUT)
        self.args = (series_slug, character_name, kind)
        self.version = discord.ui.TextInput(label="업데이트 버전 (예: 16.1)", max_length=10)
        self.add_item(self.version)

    async def on_submit(self, interaction):
        await interaction.response.defer(thinking=True)
        try:
            result = await run(service.add_upgrade, *self.args, self.version.value)
            mark_changed(f"강화 추가: {self.args[1]} {self.args[2]}")
            text = "✅ " + result + "\n\n" + await run(pending_summary, False)
        except Exception as e:  # noqa: BLE001
            text = f"❌ {e}"
        await send_long(interaction.followup.send, text)


class UpgradeKindView(discord.ui.View):
    """새로 받은 육성도 고르기: 지금 최고 육성도의 다음 단계만 (2진->3진, 3진->본능, 본능->초본·4진, 초본->초본a).
    초본·초본a·4진은 버전 입력 창, 3진·본능은 바로 기록."""
    def __init__(self, owner_id, series_slug, character_name, next_growths, db_info=None):
        super().__init__(timeout=VIEW_TIMEOUT)
        self.owner_id = owner_id
        self.db_info = db_info
        for value in next_growths:
            button = discord.ui.Button(label=value, style=discord.ButtonStyle.primary)
            button.callback = partial(self.pick, series_slug, character_name, value)
            self.add_item(button)
        button = discord.ui.Button(label="사진 다시 확인", style=discord.ButtonStyle.secondary)
        button.callback = partial(self.recount, series_slug, character_name)
        self.add_item(button)

    async def interaction_check(self, interaction):
        return interaction.user.id == self.owner_id

    async def pick(self, series_slug, character_name, value, interaction):
        """DB 에 없는 육성도면 한 번 더 확인."""
        if self.db_info and not nyankodb.has(self.db_info, value):
            confirm = discord.ui.View(timeout=VIEW_TIMEOUT)
            yes = discord.ui.Button(label=f"그래도 {value} 기록", style=discord.ButtonStyle.danger)
            yes.callback = partial(self.record, series_slug, character_name, value)
            no = discord.ui.Button(label="취소", style=discord.ButtonStyle.secondary)

            async def cancel(i):
                await i.response.edit_message(content="취소했어요", view=None)
            no.callback = cancel
            confirm.add_item(yes)
            confirm.add_item(no)
            confirm.interaction_check = self.interaction_check
            await interaction.response.send_message(
                f"⚠️ nyankodb 에는 {character_name} 의 {value} 가 없어요 ({nyankodb.describe(self.db_info)}).\n"
                "DB 가 아직 반영 안 했을 수도 있어요. 그래도 기록할까요?", view=confirm)
            return
        await self.record(series_slug, character_name, value, interaction)

    async def record(self, series_slug, character_name, value, interaction):
        if value in service.NEEDS_VERSION:
            await interaction.response.send_modal(VersionModal(series_slug, character_name, value))
            return
        await interaction.response.defer(thinking=True)
        try:
            result = await run(service.add_upgrade, series_slug, character_name, value)
            mark_changed(f"육성도 추가: {character_name} {value}")
            text = "✅ " + result
        except Exception as e:  # noqa: BLE001
            text = f"❌ {e}"
        self.stop()
        await interaction.followup.send(text)

    async def recount(self, series_slug, character_name, interaction):
        await interaction.response.defer(thinking=True)
        try:
            text = "🖼️ " + await run(service.recount_forms, series_slug, character_name)
            mark_changed(f"사진 다시 확인: {character_name}")   # 사이트 사진도 갱신
            text += "\n\n" + await run(pending_summary, False)
        except Exception as e:  # noqa: BLE001
            text = f"❌ {e}"
        await send_long(interaction.followup.send, text)


async def ask_new_growth(interaction, owner_id, series_slug, character_name, intro=""):
    """캐릭터의 지금 최고 육성도와 새로 받을 수 있는 육성도 버튼을 보여준다."""
    character, top, nexts = await run(service.growth_options, series_slug, character_name)
    upgrades = ", ".join(f"{u.version} {u.kind}" for u in character.upgrades)
    text = (intro + f"**{character.name}** (번호 {character.unit}) 지금 최고 육성도: **{top}**"
            + (f" (강화: {upgrades})" if upgrades else ""))
    try:
        db_info = await run(nyankodb.fetch, character.unit)
        text += f"\n📚 DB: {nyankodb.describe(db_info)}"
    except Exception as e:  # noqa: BLE001
        db_info = None
        text += f"\n📚 DB 확인 실패 ({str(e)[:80]})"
    text += ("\n👇 새로 받은 육성도를 고르세요" if nexts else "\n더 받을 육성도가 없어요 (사진만 다시 확인할 수 있어요)")
    await interaction.followup.send(text, view=UpgradeKindView(owner_id, series_slug, character.name, nexts, db_info))


class PublishView(discord.ui.View):
    def __init__(self, owner_id, targets, user_id, user_pw):
        super().__init__(timeout=VIEW_TIMEOUT)
        self.owner_id = owner_id
        self.credentials = (user_id, user_pw)
        ready = [t for t in targets if not t.blocked]
        for i, target in enumerate(ready[:20]):
            button = discord.ui.Button(label=target.label[:80], style=discord.ButtonStyle.primary, row=i // 5)
            button.callback = partial(self.publish, [target.key])
            self.add_item(button)
        if len(ready) > 1:
            button = discord.ui.Button(label=f"전체 올리기 ({len(ready)}개)", style=discord.ButtonStyle.success, row=4)
            button.callback = partial(self.publish, [t.key for t in ready])
            self.add_item(button)

    async def interaction_check(self, interaction):
        return interaction.user.id == self.owner_id

    async def publish(self, keys, interaction):
        await interaction.response.edit_message(content=f"⏳ {len(keys)}개 올리는 중… (하나에 20~40초)", view=None)
        self.stop()
        if publish_lock.locked():
            await interaction.edit_original_response(content="⏳ 다른 올리기가 진행 중이라 끝난 뒤에 시작해요…")
        async with publish_lock:
            try:
                done, failed = await run(service.publish, keys, *self.credentials, log=log.info)
            except Exception as e:  # noqa: BLE001
                await interaction.edit_original_response(content=f"❌ 올리기 실패: {e}")
                return
        if done:
            mark_changed(f"올리기: {', '.join(done)}")
        lines = [f"✅ {label}" for label in done] + [f"❌ {label}: {error}" for label, error in failed]
        lines.append("")
        lines.append(await run(pending_summary, False))
        await interaction.edit_original_response(content="\n".join(lines)[:2000])
        if failed:
            failed_labels = {label for label, _ in failed}
            keys_failed = [t.key for t in await run(service.targets, False) if t.label in failed_labels and not t.blocked]
            view = RetryView(self.owner_id, keys_failed) if keys_failed else discord.utils.MISSING
            await interaction.followup.send(
                f"<@{self.owner_id}> 올리기 중 {len(failed)}개 실패했어요."
                + ("\n서버에서 다시 시도하려면 `/올리기`, GitHub 에서 시도하려면 아래 버튼." if keys_failed else ""),
                view=view,
            )


class RetryView(discord.ui.View):
    """실패한 모음집을 GitHub Actions 에서 다시 올린다 (서버 크롬·네트워크 문제일 때)."""

    def __init__(self, owner_id, keys):
        super().__init__(timeout=VIEW_TIMEOUT)
        self.owner_id, self.keys = owner_id, keys

    async def interaction_check(self, interaction):
        return interaction.user.id == self.owner_id

    @discord.ui.button(label="GitHub Actions 로 다시 시도", style=discord.ButtonStyle.secondary)
    async def retry(self, interaction, button):
        await interaction.response.edit_message(content="⏳ 데이터를 GitHub 에 올리고 Actions 를 시작하는 중…", view=None)
        self.stop()
        try:
            await run(gitsync.commit_and_push, "올리기 재시도 전 데이터 동기화", log.info)
            url = await run(gitsync.dispatch_publish, self.keys)
        except Exception as e:  # noqa: BLE001
            await interaction.edit_original_response(content=f"❌ Actions 시작 실패: {e}")
            return
        await interaction.edit_original_response(
            content=f"🚀 GitHub Actions 에서 {len(self.keys)}개 올리기를 시작했어요 (2~5분).\n진행 상황: <{url}>\n"
                    "끝나면 서버가 10분 안에 결과를 받아와요. `/상태` 로 확인하세요."
        )


# ------------------------------------------------------------
# 봇
# ------------------------------------------------------------

class Bot(discord.Client):
    def __init__(self, user_id, user_pw):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self.dc_credentials = (user_id, user_pw)
        self.owner_id = None
        register_commands(self)

    async def setup_hook(self):
        info = await self.application_info()
        self.owner_id = int(os.environ.get("DISCORD_OWNER_ID") or (info.team.owner_id if info.team else info.owner.id))
        self.sync_loop.start()
        self.daily_check.start()

    async def notify(self, text):
        """봇 주인에게 DM."""
        try:
            owner = self.get_user(self.owner_id) or await self.fetch_user(self.owner_id)
            for part in split_message(text):
                await owner.send(part)
        except discord.HTTPException:
            log.exception("DM 실패")

    ssh_off_task = None

    async def ssh_auto_off(self, seconds):
        """/서버비번 켜기 분:N 의 자동 끄기."""
        from . import sshpass
        try:
            await asyncio.sleep(seconds)
            await run(sshpass.set_enabled, False)
            await self.notify("🔒 예약대로 서버 비밀번호 로그인을 껐어요")
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            await self.notify(f"⚠️ 서버 비밀번호 자동 끄기 실패: {e}")
        finally:
            if self.ssh_off_task is asyncio.current_task():
                self.ssh_off_task = None

    @tasks.loop(seconds=SYNC_SECONDS)
    async def sync_loop(self):
        """모아 둔 변경을 GitHub 에 올리고, 가끔 원격 변경을 받는다."""
        self._ticks = getattr(self, "_ticks", 0) + 1
        try:
            if changes:
                reasons = list(dict.fromkeys(changes))
                changes.clear()
                message = reasons[0] if len(reasons) == 1 else f"봇 변경 {len(reasons)}건: " + "; ".join(reasons)
                try:
                    await run(site.build, False, lambda *_: None)   # 캐릭터 사이트도 같이 갱신
                except Exception:  # noqa: BLE001 - 사이트 실패가 데이터 저장을 막지 않게
                    log.exception("사이트 갱신 실패")
                await run(gitsync.commit_and_push, message[:200], log.info)
            elif self._ticks % PULL_EVERY == 0 and not publish_lock.locked():
                await run(gitsync.pull, log.info)
        except Exception as e:  # noqa: BLE001
            log.exception("GitHub 동기화 실패")
            if self._ticks % PULL_EVERY == 0:
                await self.notify(f"⚠️ GitHub 동기화 실패 (데이터는 서버에 안전하게 있어요): {e}")

    @sync_loop.before_loop
    async def before_sync(self):
        await self.wait_until_ready()

    @tasks.loop(time=DAILY_CHECK_TIME)
    async def daily_check(self):
        """매일: 모든 글 다시 확인. 알릴 것이 있을 때만 DM."""
        try:
            result = await run(service.crawl_posts, True, log.info)
        except Exception as e:  # noqa: BLE001
            await self.notify(f"⚠️ 매일 점검 실패: {e}")
            return
        if result["changed"]:
            mark_changed(f"매일 점검: 글 정보 {result['changed']}개 갱신")
        lines = []
        if result["deleted"]:
            lines.append("🗑️ 새로 삭제된 글:\n" + "\n".join(f"- <{u}>" for u in result["deleted"]))
        if result["failed"]:
            lines.append(f"⚠️ 확인 실패 {len(result['failed'])}개 (내일 다시 시도해요)")
        lines += await refresh_link_titles()
        db_note = ""
        try:
            db_lines, db_ongoing, photos_changed = await run(service.check_db, log.info)
            lines += db_lines
            if photos_changed:
                mark_changed("매일 점검: nyankodb 사진 추가 반영")
            if db_ongoing:
                db_note = "\n📚 아직 기록 안 한 DB 차이 (맞으면 /강화추가): " + ", ".join(db_ongoing)
        except Exception as e:  # noqa: BLE001
            lines.append(f"⚠️ DB 육성도 확인 실패: {e}")
        pending = await run(service.targets)
        if (result["deleted"] or any(l.startswith(("🔗", "🖼️")) for l in lines)) and pending:
            lines.append(await run(pending_summary))
        summary = f"{result['checked']}개 확인, 바뀐 글 {result['changed']}개"
        if lines:
            await self.notify(f"🌅 매일 점검 ({summary})\n" + "\n\n".join(lines) + db_note)
        else:
            await self.notify(f"🌅 매일 점검 이상 없음 ✅ ({summary})" + db_note)

    @daily_check.before_loop
    async def before_daily(self):
        await self.wait_until_ready()

    async def on_ready(self):
        for guild in self.guilds:
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        log.info("로그인: %s, 서버 %d개", self.user, len(self.guilds))

    async def on_guild_join(self, guild):
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)

    async def on_message(self, message):
        if message.author.bot or message.author.id != self.owner_id:
            return
        for url in dict.fromkeys(URL_PATTERN.findall(message.content)):
            async with message.channel.typing():
                try:
                    lookup = await run(service.lookup, url)
                except Exception as e:  # noqa: BLE001
                    await message.reply(f"❌ {url}\n{e}", mention_author=False)
                    continue
            if lookup.info.deleted:
                await message.reply(f"🗑️ 삭제된 글이에요: <{lookup.url}>", mention_author=False)
                continue
            view = AddFlow(self.owner_id, lookup)
            view.message = await message.reply(view.content("시리즈를 골라주세요"), view=view, mention_author=False)


def register_commands(bot):
    tree = bot.tree

    def owner_only(interaction):
        return interaction.user.id == bot.owner_id

    async def series_autocomplete(interaction, current):
        """빈 칸: 일반 시리즈 + '콜라보 ▸' 한 줄. '콜라보'를 치면 콜라보 시리즈 목록.
        다른 글자를 치면 콜라보 포함 모든 시리즈에서 이름으로 찾음."""
        all_series = model.load_all()
        key = current.replace(" ", "").replace("▸", "")
        groups = list(dict.fromkeys(s.group for s in all_series if s.group))
        if not key:
            series = [s for s in all_series if not s.group]
            choices = [app_commands.Choice(name=s.label, value=s.slug) for s in series]
            for g in groups:
                count = sum(1 for s in all_series if s.group == g)
                choices.append(app_commands.Choice(name=f"{g} ▸ (시리즈 {count}개, '{g}' 입력하면 목록)",
                                                   value=f"group:{g}"))
            return choices[:25]
        hit = [g for g in groups if key in g or g in key]
        series = [s for s in all_series
                  if (s.group and s.group in hit) or key in s.label.replace(" ", "")]
        return [app_commands.Choice(name=s.label, value=s.slug) for s in series][:25]

    def group_picked(시리즈):
        """시리즈 칸에 '콜라보 ▸' 를 그대로 골라 보냈을 때 안내."""
        if 시리즈.startswith("group:"):
            g = 시리즈.split(":", 1)[1]
            return f"❌ {g} 시리즈를 하나 골라 주세요. 시리즈 칸에 '{g}'를 입력하면 목록이 떠요."
        return None

    async def character_autocomplete(interaction, current):
        slug = interaction.namespace.시리즈
        series = next((s for s in model.load_all() if s.slug == slug), None)
        if not series:
            return []
        key = current.replace(" ", "").lower()
        return [
            app_commands.Choice(name=c.name, value=c.name)
            for c in series.characters if any(key in n.replace(" ", "").lower() for n in c.names())
        ][:25]

    async def target_autocomplete(interaction, current):
        return [
            app_commands.Choice(name=t.label[:100], value=t.key)
            for t in service.targets(only_changed=False) if current in t.label
        ][:25]

    @tree.command(name="상태", description="올리기 대기 중인 모음집과 경고")
    @app_commands.check(owner_only)
    async def status(interaction: discord.Interaction):
        await interaction.response.defer(thinking=True)
        from . import checks
        await refresh_link_titles()
        text = await run(pending_summary)
        warnings = [w for w in await run(checks.warnings) if "캐릭터 모음집 글이 필요" not in w]
        if warnings:
            text += "\n\n" + "\n".join(f"⚠️ {w}" for w in warnings)
        await send_long(interaction.followup.send, text)

    @tree.command(name="미리보기", description="모음집 미리보기 파일 (대상을 비우면 올리기 대기 전부)")
    @app_commands.describe(대상="모음집")
    @app_commands.autocomplete(대상=target_autocomplete)
    @app_commands.check(owner_only)
    async def preview(interaction: discord.Interaction, 대상: str | None = None):
        await interaction.response.defer(thinking=True)
        targets = await run(service.targets, not 대상)
        if 대상:
            targets = [t for t in targets if t.key == 대상]
        if not targets:
            await interaction.followup.send("미리 볼 것이 없어요 (올리기 대기 없음)")
            return
        files = [discord.File(await run(service.write_preview, t)) for t in targets[:10]]
        lines = [f"- {t.label}" + "".join(f"\n  ⚠️ {w}" for w in t.warnings) for t in targets]
        await interaction.followup.send("👀 미리보기 (HTML 파일은 브라우저로 열어보세요)\n" + "\n".join(lines)[:1800], files=files)

    @tree.command(name="올리기", description="모음집을 디시에 올리기")
    @app_commands.check(owner_only)
    async def publish(interaction: discord.Interaction):
        await interaction.response.defer(thinking=True)
        await refresh_link_titles()
        targets = await run(service.targets)
        if not targets:
            await interaction.followup.send("올릴 것이 없어요 ✨")
            return
        text = await run(pending_summary) + "\n\n👇 올릴 모음집을 고르세요 (⛔ 는 아직 못 올려요)"
        view = PublishView(bot.owner_id, targets, *bot.dc_credentials)
        await send_long(interaction.followup.send, text, view=view if view.children else discord.utils.MISSING)

    @tree.command(name="조회", description="캐릭터에 등록된 글 보기 (캐릭터를 비우면 시리즈 전체)")
    @app_commands.autocomplete(시리즈=series_autocomplete, 캐릭터=character_autocomplete)
    @app_commands.check(owner_only)
    async def show(interaction: discord.Interaction, 시리즈: str, 캐릭터: str | None = None):
        if msg := group_picked(시리즈):
            await interaction.response.send_message(msg)
            return
        await interaction.response.defer(thinking=True)
        try:
            if 캐릭터:
                text = await run(service.character_report, 시리즈, 캐릭터)
            else:
                text = await run(service.series_report, 시리즈)
        except Exception as e:  # noqa: BLE001
            text = f"❌ {e}"
        await send_long(interaction.followup.send, text)

    @tree.command(name="모음집", description="캐릭터 모음집 글 주소 등록 (주소를 비우면 해제)")
    @app_commands.autocomplete(시리즈=series_autocomplete, 캐릭터=character_autocomplete)
    @app_commands.check(owner_only)
    async def collection(interaction: discord.Interaction, 시리즈: str, 캐릭터: str, 주소: str | None = None):
        if msg := group_picked(시리즈):
            await interaction.response.send_message(msg)
            return
        try:
            result = await run(service.set_collection, 시리즈, 캐릭터, 주소 or "")
            mark_changed(f"모음집 주소: {result}")
            text = "✅ " + result
            text += "\n\n" + await run(pending_summary, False)
        except Exception as e:  # noqa: BLE001
            text = f"❌ {e}"
        await interaction.response.send_message(text[:2000])

    @tree.command(name="캐릭터추가", description="시리즈 맨 끝에 새 캐릭터 추가")
    @app_commands.describe(시리즈="시리즈", 이름="사이트·모음집에 쓸 이름", 번호="캐릭터 번호 (nyankodb 사진 폴더 번호)")
    @app_commands.autocomplete(시리즈=series_autocomplete)
    @app_commands.check(owner_only)
    async def add_character(interaction: discord.Interaction, 시리즈: str, 이름: str, 번호: app_commands.Range[int, 0, 9999]):
        if msg := group_picked(시리즈):
            await interaction.response.send_message(msg)
            return
        await interaction.response.defer(thinking=True)
        try:
            found = await run(service.existing_character, 이름, 번호)
            if found:
                series, character = found
                await ask_new_growth(interaction, bot.owner_id, series.slug, character.name,
                                     f"ℹ️ 이미 있는 캐릭터예요: {series.label}\n")
                return
            result = await run(service.add_character, 시리즈, 이름, 번호)
            mark_changed(f"캐릭터 추가: {이름}")
            text = "✅ " + result
        except Exception as e:  # noqa: BLE001
            text = f"❌ {e}"
        await interaction.followup.send(text[:2000])

    @tree.command(name="시리즈추가", description="새 시리즈 추가 (콜라보면 콜라보 리뷰 모음집에도 들어감)")
    @app_commands.describe(이름="시리즈 이름 (사이트·봇 메뉴·모음집 글에 쓰임)", 글주소="이 시리즈 모음집 게시글 주소",
                           배너="nyankodb 배너 번호 (gatya_bnr 뒤 숫자) 또는 사진 주소", 콜라보="콜라보 시리즈인지 (기본: 예)")
    @app_commands.check(owner_only)
    async def add_series(interaction: discord.Interaction, 이름: str, 글주소: str, 배너: str | None = None, 콜라보: bool = True):
        await interaction.response.defer(thinking=True)
        try:
            result = await run(service.add_series, 이름, 글주소, 배너 or "", 콜라보)
            mark_changed(f"시리즈 추가: {이름}")
            text = "✅ " + result
        except Exception as e:  # noqa: BLE001
            text = f"❌ {e}"
        await interaction.followup.send(text[:2000])

    @tree.command(name="강화추가", description="캐릭터가 새로 받은 육성도 기록 (3진·본능·초본·초본a·4진)")
    @app_commands.describe(시리즈="시리즈", 캐릭터="캐릭터")
    @app_commands.autocomplete(시리즈=series_autocomplete, 캐릭터=character_autocomplete)
    @app_commands.check(owner_only)
    async def add_upgrade(interaction: discord.Interaction, 시리즈: str, 캐릭터: str):
        if msg := group_picked(시리즈):
            await interaction.response.send_message(msg)
            return
        await interaction.response.defer(thinking=True)
        try:
            await ask_new_growth(interaction, bot.owner_id, 시리즈, 캐릭터)
        except Exception as e:  # noqa: BLE001
            await interaction.followup.send(f"❌ {e}")

    @tree.command(name="서버비번", description="서버 SSH 비밀번호 로그인 켜기/끄기/상태")
    @app_commands.describe(동작="켜기 / 끄기 / 상태", 분="켜기만: 이 시간(분)이 지나면 자동으로 끄기 (비우면 계속 켜 둠)")
    @app_commands.choices(동작=[app_commands.Choice(name=n, value=n) for n in ("상태", "켜기", "끄기")])
    @app_commands.check(owner_only)
    async def ssh_password(interaction: discord.Interaction, 동작: str, 분: app_commands.Range[int, 1, 1440] | None = None):
        from . import sshpass
        await interaction.response.defer(thinking=True)
        if bot.ssh_off_task:
            if 동작 != "상태":
                bot.ssh_off_task.cancel()
                bot.ssh_off_task = None
        try:
            if 동작 == "켜기":
                await run(sshpass.set_enabled, True)
                text = "🔓 서버 비밀번호 로그인 **켜짐**"
                if 분:
                    bot.ssh_off_task = asyncio.create_task(bot.ssh_auto_off(분 * 60))
                    text += f" — {분}분 뒤 자동으로 꺼요 (봇이 다시 시작되면 예약은 사라져요)"
            elif 동작 == "끄기":
                await run(sshpass.set_enabled, False)
                text = ("🔒 서버 비밀번호 로그인 **꺼짐** (이미 접속한 세션은 그대로)\n"
                        "다시 켜려면 `/서버비번 켜기`, 봇이 죽었으면 Vultr 웹 콘솔로 들어가요")
            else:
                on = await run(sshpass.status)
                text = f"서버 비밀번호 로그인: **{'켜짐 🔓' if on else '꺼짐 🔒'}**"
                if bot.ssh_off_task:
                    text += " (자동 끄기 예약 있음)"
        except Exception as e:  # noqa: BLE001
            text = f"❌ {e}"
        log.info("서버비번 %s: %s", 동작, text.splitlines()[0])
        await interaction.followup.send(text)

    @tree.command(name="글삭제", description="등록된 글을 데이터에서 빼기 (디시 글은 그대로)")
    @app_commands.check(owner_only)
    async def remove(interaction: discord.Interaction, 주소: str):
        try:
            result = await run(service.remove_post, 주소)
            mark_changed(f"글 빼기: {result}")
            text = "✅ " + result
            text += "\n\n" + await run(pending_summary, False)
        except Exception as e:  # noqa: BLE001
            text = f"❌ {e}"
        await interaction.response.send_message(text[:2000])

    @tree.command(name="크롤링", description="모든 글의 제목·작성자·날짜와 삭제 여부 다시 확인")
    @app_commands.check(owner_only)
    async def recrawl(interaction: discord.Interaction):
        await interaction.response.defer(thinking=True)
        result = await run(service.crawl_posts, True, log.info)
        if result["changed"]:
            mark_changed(f"크롤링: 글 정보 {result['changed']}개 갱신")
        text = f"🔎 {result['checked']}개 확인, 바뀐 글 {result['changed']}개"
        if result["deleted"]:
            text += "\n🗑️ 새로 삭제된 글:\n" + "\n".join(f"- <{u}>" for u in result["deleted"])
        if result["failed"]:
            text += f"\n⚠️ 확인 실패 {len(result['failed'])}개"
        text += "\n\n" + await run(pending_summary, False)
        await send_long(interaction.followup.send, text)

    @tree.error
    async def on_error(interaction, error):
        message = "봇 주인만 쓸 수 있어요" if isinstance(error, app_commands.CheckFailure) else f"❌ 오류: {error}"
        log.exception("명령 오류", exc_info=error)
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    bot = Bot(os.environ["DC_ID"], os.environ["DC_PW"])
    bot.run(os.environ["DISCORD_TOKEN"], log_handler=None)


if __name__ == "__main__":
    main()
