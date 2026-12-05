"""디스코드 봇.

채팅창에 디시 글 주소를 붙여넣으면
    글 정보 표시 -> 시리즈 선택 -> 캐릭터 선택 -> 육성도 선택 -> 저장
슬래시 명령
    /상태      올리기 대기 중인 모음집과 경고
    /미리보기  모음집 미리보기 파일
    /올리기    고른 모음집을 디시에 올리기
    /조회      캐릭터에 등록된 글 보기
    /모음집    캐릭터 모음집 주소 등록
    /글삭제    등록된 글 빼기
    /크롤링    모든 글 정보와 삭제 여부 다시 확인

봇 주인(디스코드 개발자 포털의 애플리케이션 소유자)만 쓸 수 있다.
실행: DISCORD_TOKEN, DC_ID, DC_PW 환경변수 + python -m catfiesta.bot
"""

import asyncio
import logging
import os
import re
from functools import partial

import discord
from discord import app_commands

from . import growth, model, service

log = logging.getLogger("catfiesta.bot")

URL_PATTERN = re.compile(r"https?://(?:m\.dcinside\.com/board/[\w-]+/\d+|gall\.dcinside\.com/\S+)")
VIEW_TIMEOUT = 15 * 60
NONE_GROWTH = "없음"

publish_lock = asyncio.Lock()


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
    """디스코드 글자 수 제한에 맞게 줄 단위로 나눈다."""
    parts, current = [], ""
    for line in text.split("\n"):
        if len(current) + len(line) + 1 > limit and current:
            parts.append(current)
            current = ""
        current += line[:limit] + "\n"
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

    def show_series(self):
        self.clear_items()
        all_series = model.load_all()
        select = discord.ui.Select(
            placeholder="시리즈 선택",
            options=[discord.SelectOption(label=s.label, value=s.slug) for s in all_series][:25],
        )
        select.callback = self.on_series
        self.add_item(select)
        self.add_cancel()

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
        for i, value in enumerate([*growth.GROWTHS, NONE_GROWTH]):
            button = discord.ui.Button(label=value, style=discord.ButtonStyle.primary, row=i // 4)
            button.callback = partial(self.on_growth, value)
            self.add_item(button)
        self.add_back(self.show_characters, row=2)
        self.add_cancel(row=2)

    def add_back(self, target, row=None):
        button = discord.ui.Button(label="← 뒤로", style=discord.ButtonStyle.secondary, row=row)

        async def back(interaction):
            target()
            step = "시리즈를 골라주세요" if target == self.show_series else "캐릭터를 골라주세요"
            if target == self.show_series:
                self.series = None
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
        self.series = next(s for s in model.load_all() if s.slug == slug)
        self.show_characters()
        await interaction.response.edit_message(content=self.content("캐릭터를 골라주세요"), view=self)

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
        lines = [f"✅ {label}" for label in done] + [f"❌ {label}: {error}" for label, error in failed]
        lines.append("")
        lines.append(await run(pending_summary, False))
        await interaction.edit_original_response(content="\n".join(lines)[:2000])
        if failed:
            await interaction.followup.send(f"<@{self.owner_id}> 올리기 중 {len(failed)}개 실패했어요.")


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
        return [
            app_commands.Choice(name=s.label, value=s.slug)
            for s in model.load_all() if current.replace(" ", "") in s.label.replace(" ", "")
        ][:25]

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
        targets = await run(service.targets)
        if not targets:
            await interaction.followup.send("올릴 것이 없어요 ✨")
            return
        text = await run(pending_summary) + "\n\n👇 올릴 모음집을 고르세요 (⛔ 는 아직 못 올려요)"
        view = PublishView(bot.owner_id, targets, *bot.dc_credentials)
        await send_long(interaction.followup.send, text, view=view if view.children else discord.utils.MISSING)

    @tree.command(name="조회", description="캐릭터에 등록된 글 보기")
    @app_commands.autocomplete(시리즈=series_autocomplete, 캐릭터=character_autocomplete)
    @app_commands.check(owner_only)
    async def show(interaction: discord.Interaction, 시리즈: str, 캐릭터: str):
        try:
            text = await run(service.character_report, 시리즈, 캐릭터)
        except Exception as e:  # noqa: BLE001
            text = f"❌ {e}"
        await interaction.response.send_message(text[:2000])

    @tree.command(name="모음집", description="캐릭터 모음집 글 주소 등록 (주소를 비우면 해제)")
    @app_commands.autocomplete(시리즈=series_autocomplete, 캐릭터=character_autocomplete)
    @app_commands.check(owner_only)
    async def collection(interaction: discord.Interaction, 시리즈: str, 캐릭터: str, 주소: str | None = None):
        try:
            text = "✅ " + await run(service.set_collection, 시리즈, 캐릭터, 주소 or "")
            text += "\n\n" + await run(pending_summary, False)
        except Exception as e:  # noqa: BLE001
            text = f"❌ {e}"
        await interaction.response.send_message(text[:2000])

    @tree.command(name="글삭제", description="등록된 글을 데이터에서 빼기 (디시 글은 그대로)")
    @app_commands.check(owner_only)
    async def remove(interaction: discord.Interaction, 주소: str):
        try:
            text = "✅ " + await run(service.remove_post, 주소)
            text += "\n\n" + await run(pending_summary, False)
        except Exception as e:  # noqa: BLE001
            text = f"❌ {e}"
        await interaction.response.send_message(text[:2000])

    @tree.command(name="크롤링", description="모든 글의 제목·작성자·날짜와 삭제 여부 다시 확인")
    @app_commands.check(owner_only)
    async def recrawl(interaction: discord.Interaction):
        await interaction.response.defer(thinking=True)
        result = await run(service.crawl_posts, True, log.info)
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
