"""
sts/cogs/systems/bot_status.py
Bot稼働状況モニタリング — discord.py 2.6.4 / LayoutView (Component v2)

依存パッケージ: pip install psutil python-dotenv

.env に以下を追加:
  OWNER_ID=123456789012345678
  Verified=123456789012345678        # 認証済みロールID（ボタン操作権限）
  STATUS_CHANNEL_ID=123456789012345678

コマンド:
  !status  … Ownerのみ。ステータスパネルを強制更新（送信 or 編集）
"""

from __future__ import annotations

import datetime
import json
import os
import time
import traceback
from pathlib import Path
from typing import Optional

import discord
import psutil
from discord.ext import commands, tasks

# ════════════════════════════════════════════════════════════════════════════════
# ⚙️  設定 — ここだけ変えれば OK
# ════════════════════════════════════════════════════════════════════════════════

# 自動更新間隔（分）。1 = 1分ごとに Online/Offline・稼働時間を更新
UPDATE_INTERVAL_MINUTES: int = 1

# 1ページに表示する Bot 数
BOTS_PER_PAGE: int = 5

# Bot一覧: name=表示名, path=bot.py の絶対パス
BOT_CONFIG: list[dict] = [
    {"name": "VGuard",                  "path": os.path.expanduser("~/d.py/VG/bot.py")},
    {"name": "VGuardSupport",           "path": os.path.expanduser("~/d.py/VGS/bot.py")},
    {"name": "ぽこべぇ管理人",          "path": os.path.expanduser("~/d.py/gozaru/bot.py")},
    {"name": "いろはMusic",             "path": os.path.expanduser("~/d.py/im/bot.py")},
    {"name": "KGP Manager",             "path": os.path.expanduser("~/d.py/kgp/bot.py")},
    {"name": "Nufu Bot",                "path": os.path.expanduser("~/d.py/nufu/bot.py")},
    {"name": "NFS Bot",                 "path": os.path.expanduser("~/d.py/nfs/bot.py")},
    # {"name": "ノコ鯖Bot",    "path": os.path.expanduser("~/d.py/noko/bot.py")},
    {"name": "SuiTerminal",              "path": os.path.expanduser("~/d.py/st/bot.py")},
    {"name": "ﾃｽﾄﾎﾞｯﾄ",                  "path": os.path.expanduser("~/d.py/test/bot.py")},
    {"name": "ウェザプラファンサーバー",  "path": os.path.expanduser("~/d.py/wp-fs/bot.py")},
    # {"name": "sts", "path": os.path.expanduser("~/d.py/sts/bot.py")},
]

# ════════════════════════════════════════════════════════════════════════════════
# 🌍  環境変数
# ════════════════════════════════════════════════════════════════════════════════

OWNER_ID:          int = int(os.getenv("SERVER_OWNER_ID",          "0"))
VERIFIED_ROLE_ID:  int = int(os.getenv("VERIFIED_ROLE_ID",          "0"))
STATUS_CHANNEL_ID: int = int(os.getenv("STATUS_CHANNEL_ID", "0"))

# message_id の永続化ファイル（sts/data/ 以下）
_DATA_DIR    = Path(__file__).parent.parent.parent / "data"
_MSG_ID_FILE = _DATA_DIR / "status_message_id.json"

# カラー定数
_GREEN = discord.Colour.from_rgb(67, 181, 129)
_RED   = discord.Colour.from_rgb(240, 71, 71)

# ════════════════════════════════════════════════════════════════════════════════
# 🔧  ユーティリティ
# ════════════════════════════════════════════════════════════════════════════════

def _load_message_id() -> Optional[int]:
    try:
        return json.loads(_MSG_ID_FILE.read_text())["message_id"]
    except Exception:
        return None


def _save_message_id(msg_id: int) -> None:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    _MSG_ID_FILE.write_text(json.dumps({"message_id": msg_id}))


def _clear_message_id() -> None:
    try:
        _MSG_ID_FILE.unlink()
    except FileNotFoundError:
        pass


def _fmt_uptime(td: datetime.timedelta) -> str:
    s = int(td.total_seconds())
    d, r = divmod(s, 86400)
    h, r = divmod(r, 3600)
    m, _ = divmod(r, 60)
    if d:
        return f"{d}日 {h}時間 {m}分"
    if h:
        return f"{h}時間 {m}分"
    return f"{m}分"


# ════════════════════════════════════════════════════════════════════════════════
# 🔍  プロセス検索
# ════════════════════════════════════════════════════════════════════════════════

def _find_process(bot_path: str) -> Optional[psutil.Process]:
    """
    bot_path に対応する Python プロセスを返す。
    'python bot.py'（cwd形式）/ 'python /full/path/bot.py' どちらでも対応。
    """
    resolved = str(Path(bot_path).resolve())
    for proc in psutil.process_iter(["pid", "cmdline", "cwd"]):
        try:
            cmdline: list[str] = proc.info["cmdline"] or []
            if not cmdline:
                continue
            # ① 引数にフルパス
            for arg in cmdline:
                try:
                    if str(Path(arg).resolve()) == resolved:
                        return proc
                except (OSError, ValueError):
                    pass
            # ② 'python bot.py' + cwd
            cwd = proc.info.get("cwd") or ""
            if "bot.py" in cmdline:
                try:
                    if str((Path(cwd) / "bot.py").resolve()) == resolved:
                        return proc
                except (OSError, ValueError):
                    pass
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            pass
    return None


def _get_status(bot_path: str) -> dict:
    proc = _find_process(bot_path)
    if proc is None:
        return {"online": False}
    try:
        create_dt = datetime.datetime.fromtimestamp(proc.create_time())
        uptime    = datetime.datetime.now() - create_dt
        mem_mb    = proc.memory_info().rss / (1024 ** 2)
        proc.cpu_percent()
        time.sleep(0.05)
        cpu = proc.cpu_percent()
        return {"online": True, "pid": proc.pid, "uptime": uptime,
                "cpu": cpu, "mem_mb": mem_mb}
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return {"online": False}


# ════════════════════════════════════════════════════════════════════════════════
# 🧩  NoCopy ミックスイン
# ════════════════════════════════════════════════════════════════════════════════

class NoCopy:
    """
    LayoutView は __init__ 時に container を deepcopy する。
    cog / bot 参照（asyncio.Future を含む）を持つコンポーネントは
    deepcopy でクラッシュするため、これを継承してスキップさせる。
    """
    def __deepcopy__(self, memo):
        return self


# ════════════════════════════════════════════════════════════════════════════════
# 🔐  権限チェックヘルパー
# ════════════════════════════════════════════════════════════════════════════════

async def _check_verified(interaction: discord.Interaction) -> bool:
    """Verified ロールを持っているか確認。持っていなければエラーを返信して False を返す。"""
    if not isinstance(interaction.user, discord.Member):
        await interaction.response.send_message(
            "このボタンはサーバー内でのみ使用できます。", ephemeral=True
        )
        return False
    if VERIFIED_ROLE_ID == 0 or any(r.id == VERIFIED_ROLE_ID for r in interaction.user.roles):
        return True
    await interaction.response.send_message(
        "❌ このボタンを操作する権限がありません。", ephemeral=True
    )
    return False


# ════════════════════════════════════════════════════════════════════════════════
# 🪟  詳細情報用の ephemeral LayoutView ファクトリ
# ════════════════════════════════════════════════════════════════════════════════

def _make_detail_view(body: str, online: bool = True) -> discord.ui.LayoutView:
    colour = _GREEN if online else _RED

    class _DetailView(discord.ui.LayoutView):
        container = discord.ui.Container(
            discord.ui.TextDisplay(body),
            accent_colour=colour,
        )
    return _DetailView(timeout=120)


# ════════════════════════════════════════════════════════════════════════════════
# 🔘  ボタン定義（custom_id 固定 → 永続化対応）
# ════════════════════════════════════════════════════════════════════════════════

class DetailButton(NoCopy, discord.ui.Button):
    """各Botの「🔗 詳しく見る」ボタン。custom_id を bot 名で固定して永続化。"""

    def __init__(self, bot_name: str, bot_path: str) -> None:
        # custom_id は固定文字列にする（再起動後もボタンを機能させるため）
        super().__init__(
            label="🔗 詳しく見る",
            style=discord.ButtonStyle.primary,
            custom_id=f"sts_detail_{bot_name}",
        )
        self._bot_name = bot_name
        self._bot_path = bot_path

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await _check_verified(interaction):
            return

        await interaction.response.defer(ephemeral=True)
        st     = _get_status(self._bot_path)
        sv     = psutil.virtual_memory()
        sv_cpu = psutil.cpu_percent(interval=0.3)
        sv_info = (
            f"\n\n─────────────────────\n"
            f"🖥️ **サーバーCPU:** {sv_cpu:.1f}%\n"
            f"🗂️ **サーバーメモリ:** {sv.percent:.1f}%"
            f"（{sv.used / 1024**3:.1f} / {sv.total / 1024**3:.1f} GB）"
        )

        if not st["online"]:
            body = (
                f"## ❌ {self._bot_name} — オフライン\n"
                f"プロセスが見つかりませんでした。\n"
                f"`bot.py` が停止していないか確認してください。"
                f"{sv_info}"
            )
            online = False
        else:
            body = (
                f"## 🤖 {self._bot_name} — 詳細情報\n\n"
                f"🟢 **ステータス:** Online\n"
                f"⏱️ **稼働時間:** {_fmt_uptime(st['uptime'])}\n"
                f"🆔 **PID:** `{st['pid']}`\n"
                f"💻 **プロセスCPU:** {st['cpu']:.1f}%\n"
                f"🗃️ **プロセスメモリ:** {st['mem_mb']:.1f} MB"
                f"{sv_info}"
            )
            online = True

        await interaction.followup.send(
            view=_make_detail_view(body, online=online),
            ephemeral=True,
        )


class ServerInfoButton(NoCopy, discord.ui.Button):
    """「🖥️ サーバー情報を見る」ボタン。"""

    def __init__(self) -> None:
        super().__init__(
            label="🖥️ サーバー情報を見る",
            style=discord.ButtonStyle.success,
            custom_id="sts_server_info",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await _check_verified(interaction):
            return

        await interaction.response.defer(ephemeral=True)
        sv        = psutil.virtual_memory()
        disk      = psutil.disk_usage("/")
        cpu       = psutil.cpu_percent(interval=0.5)
        server_up = datetime.datetime.now() - datetime.datetime.fromtimestamp(psutil.boot_time())
        py_count  = sum(
            1 for p in psutil.process_iter(["name"])
            if (p.info.get("name") or "").lower().startswith("python")
        )
        body = (
            f"## 🖥️ サーバー情報\n\n"
            f"🔄 **サーバー稼働時間:** {_fmt_uptime(server_up)}\n"
            f"💻 **CPU使用率:** {cpu:.1f}%\n"
            f"🗂️ **メモリ:** {sv.percent:.1f}%"
            f"（{sv.used / 1024**3:.1f} / {sv.total / 1024**3:.1f} GB）\n"
            f"💾 **ディスク(/):** {disk.percent:.1f}%"
            f"（{disk.used / 1024**3:.1f} / {disk.total / 1024**3:.1f} GB）\n"
            f"🐍 **Pythonプロセス数:** {py_count} 個"
        )
        await interaction.followup.send(
            view=_make_detail_view(body, online=True),
            ephemeral=True,
        )


class PagePrevButton(NoCopy, discord.ui.Button):
    """「←」ページ戻しボタン。"""

    def __init__(self, current_page: int, total_pages: int) -> None:
        super().__init__(
            label="←",
            style=discord.ButtonStyle.secondary,
            custom_id=f"sts_page_prev_{current_page}",
            disabled=(current_page == 0),
        )
        self._current_page = current_page
        self._total_pages  = total_pages

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await _check_verified(interaction):
            return
        await interaction.response.defer()
        await interaction.message.edit(
            view=make_status_view(page=self._current_page - 1)
        )


class PageLabelButton(discord.ui.Button):
    """「N/M」ページ表示ボタン。無効化して表示専用にする。"""

    def __init__(self, current_page: int, total_pages: int) -> None:
        super().__init__(
            label=f"{current_page + 1}/{total_pages}",
            style=discord.ButtonStyle.secondary,
            custom_id=f"sts_page_label_{current_page}",
            disabled=True,
        )


class PageNextButton(NoCopy, discord.ui.Button):
    """「→」ページ送りボタン。"""

    def __init__(self, current_page: int, total_pages: int) -> None:
        super().__init__(
            label="→",
            style=discord.ButtonStyle.secondary,
            custom_id=f"sts_page_next_{current_page}",
            disabled=(current_page >= total_pages - 1),
        )
        self._current_page = current_page
        self._total_pages  = total_pages

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await _check_verified(interaction):
            return
        await interaction.response.defer()
        await interaction.message.edit(
            view=make_status_view(page=self._current_page + 1)
        )


# ════════════════════════════════════════════════════════════════════════════════
# 🏭  ステータスパネル LayoutView ファクトリ
# ════════════════════════════════════════════════════════════════════════════════

def make_status_view(page: int = 0) -> discord.ui.LayoutView:
    """
    指定ページの Bot ステータスを反映した LayoutView を生成して返す。

    LayoutView の container はクラス変数でなければならないため、
    ファクトリ関数内でクラスごと動的に定義する（クロージャパターン）。
    timeout=None かつ custom_id 固定で永続化対応。
    """
    total_pages = max(1, -(-len(BOT_CONFIG) // BOTS_PER_PAGE))  # ceil 除算
    page        = max(0, min(page, total_pages - 1))             # 範囲クランプ
    page_bots   = BOT_CONFIG[page * BOTS_PER_PAGE : (page + 1) * BOTS_PER_PAGE]
    now         = datetime.datetime.now().strftime("%m/%d %H:%M")

    children: list = [
        discord.ui.TextDisplay(
            "## 🤖 Bot稼働状況\n現在提供しているBotの稼働状況は以下の通りです。"
        ),
        discord.ui.Separator(spacing=discord.SeparatorSpacing.large),
    ]

    for cfg in page_bots:
        name = cfg["name"]
        st   = _get_status(cfg["path"])

        if st["online"]:
            line = f"**{name}**　🟢 Online\n稼働時間: {_fmt_uptime(st['uptime'])}"
        else:
            line = f"**{name}**　🔴 Offline"

        # Section の accessory にボタンを渡すとテキスト右横に配置される
        children.append(discord.ui.Section(
            discord.ui.TextDisplay(line),
            accessory=DetailButton(name, cfg["path"]),
        ))
        children.append(discord.ui.Separator(spacing=discord.SeparatorSpacing.small))

    # 末尾の小セパレータを除去
    if isinstance(children[-1], discord.ui.Separator):
        children.pop()

    children.append(discord.ui.Separator(spacing=discord.SeparatorSpacing.large))

    # ページナビ（← N/M →）
    children.append(discord.ui.ActionRow(
        PagePrevButton(page, total_pages),
        PageLabelButton(page, total_pages),
        PageNextButton(page, total_pages),
    ))

    children.append(discord.ui.TextDisplay(
        f"サーバー本体の情報は以下のボタンから確認できます。\n-# 最終更新: {now}"
    ))
    children.append(discord.ui.ActionRow(ServerInfoButton()))

    class _StatusView(discord.ui.LayoutView):
        container = discord.ui.Container(
            *children,
            accent_colour=_GREEN,
        )

    # timeout=None … 再起動後もボタンが機能するように（custom_id + add_view と組み合わせる）
    return _StatusView(timeout=None)


def _make_persistent_registration_view() -> discord.ui.LayoutView:
    """
    on_ready で bot.add_view() に渡すためだけのスケルトンビュー。
    実際の表示には使わない。custom_id の callback を登録することが目的。
    無効化ボタン（← 1ページ目 / → 最終ページ / ページラベル）は
    callback が不要なので登録不要。有効になりうるボタンのみ登録する。
    """
    total_pages = max(1, -(-len(BOT_CONFIG) // BOTS_PER_PAGE))
    reg_children: list = []

    # DetailButton — 全 Bot 分
    for cfg in BOT_CONFIG:
        reg_children.append(discord.ui.Section(
            discord.ui.TextDisplay(cfg["name"]),
            accessory=DetailButton(cfg["name"], cfg["path"]),
        ))

    # ページナビ — 有効になりうる全パターンを登録
    # （disabled=True のボタンは Discord が interaction を送らないので登録不要）
    for p in range(total_pages):
        nav_row: list = []
        if p > 0:                    # ← が有効になるページ
            nav_row.append(PagePrevButton(p, total_pages))
        if p < total_pages - 1:      # → が有効になるページ
            nav_row.append(PageNextButton(p, total_pages))
        if nav_row:
            reg_children.append(discord.ui.ActionRow(*nav_row))

    reg_children.append(discord.ui.ActionRow(ServerInfoButton()))

    class _RegView(discord.ui.LayoutView):
        container = discord.ui.Container(*reg_children)

    return _RegView(timeout=None)


# ════════════════════════════════════════════════════════════════════════════════
# ⚙️  Cog
# ════════════════════════════════════════════════════════════════════════════════

class BotStatusCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot     = bot
        self._msg: Optional[discord.Message] = None  # メッセージキャッシュ
        self._msg_id: Optional[int] = _load_message_id()

    # ── ライフサイクル ────────────────────────────────────────────────────────

    async def cog_load(self) -> None:
        self.update_loop.start()

    def cog_unload(self) -> None:
        self.update_loop.cancel()

    # ── on_ready: 永続ビューを登録 ────────────────────────────────────────────

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        # 再起動後もボタンの callback を有効にするために登録
        self.bot.add_view(_make_persistent_registration_view())

    # ── 自動更新ループ ────────────────────────────────────────────────────────

    @tasks.loop(minutes=UPDATE_INTERVAL_MINUTES)
    async def update_loop(self) -> None:
        await self._update_status_message()

    @update_loop.before_loop
    async def _before_loop(self) -> None:
        await self.bot.wait_until_ready()

    # ── メッセージ管理 ────────────────────────────────────────────────────────

    async def _get_status_channel(self) -> Optional[discord.TextChannel]:
        ch = self.bot.get_channel(STATUS_CHANNEL_ID)
        if ch is None:
            try:
                ch = await self.bot.fetch_channel(STATUS_CHANNEL_ID)
            except Exception:
                print("[STS - StatusSystem] ⚠️ STATUS_CHANNEL_ID が見つかりません。.env を確認してください。")
                return None
        return ch  # type: ignore

    async def _resolve_message(self) -> Optional[discord.Message]:
        """
        ステータスメッセージを取得する。優先順位:
          1. キャッシュ (_msg)
          2. 保存された message_id から fetch
          3. チャンネル履歴を最大50件スキャンして Bot 自身のメッセージを探す
          4. 見つからなければ None（呼び出し側で新規送信する）
        """
        channel = await self._get_status_channel()
        if channel is None:
            return None

        # キャッシュが有効ならそのまま使う
        if self._msg is not None:
            return self._msg

        # 保存された ID で fetch
        if self._msg_id is not None:
            try:
                self._msg = await channel.fetch_message(self._msg_id)
                return self._msg
            except (discord.NotFound, discord.Forbidden):
                print("[STS - StatusSystem] 保存されていたメッセージが見つかりません。履歴をスキャンします。")
                _clear_message_id()
                self._msg_id = None

        # チャンネル履歴から Bot 自身のメッセージを探す
        # （チャンネルは専用なので先頭付近に必ずあるはず）
        try:
            async for msg in channel.history(limit=50):
                if msg.author.id == self.bot.user.id:  # type: ignore
                    print(f"[STS - StatusSystem] 既存のステータスメッセージを発見 (id={msg.id})")
                    self._msg    = msg
                    self._msg_id = msg.id
                    _save_message_id(msg.id)
                    return self._msg
        except Exception as e:
            print(f"[STS - StatusSystem] 履歴スキャン失敗: {e}")

        return None

    async def _update_status_message(self) -> None:
        """
        ステータスメッセージを更新する。
          - 既存メッセージがあれば view を edit
          - なければ新規送信して message_id を保存
        """
        channel = await self._get_status_channel()
        if channel is None:
            return

        try:
            new_view = make_status_view(page=0)
            msg      = await self._resolve_message()

            if msg is not None:
                try:
                    await msg.edit(view=new_view)
                except discord.NotFound:
                    # 編集中に削除された → 再送信
                    print("[STS - StatusSystem] メッセージが削除されていました。再送信します。")
                    self._msg    = None
                    self._msg_id = None
                    _clear_message_id()
                    await self._send_new(channel, new_view)
            else:
                await self._send_new(channel, new_view)

        except Exception:
            traceback.print_exc()

    async def _send_new(
        self,
        channel: discord.TextChannel,
        view: discord.ui.LayoutView,
    ) -> None:
        msg = await channel.send(view=view)
        self._msg    = msg
        self._msg_id = msg.id
        _save_message_id(msg.id)
        print(f"[STS - StatusSystem] 新規ステータスメッセージを送信しました (id={msg.id})")

    # ── !status コマンド（Owner のみ・手動強制更新） ──────────────────────────

    @commands.command(name="status", aliases=["稼働", "botstatus"])
    async def status_command(self, ctx: commands.Context) -> None:
        """Bot稼働状況パネルを強制更新する（Ownerのみ）"""
        if ctx.author.id != OWNER_ID:
            # 権限のない人には無反応（コマンドの存在を知られないように）
            return
        try:
            await self._update_status_message()
            await ctx.message.add_reaction("✅")
        except Exception:
            traceback.print_exc()
            await ctx.send("```\nエラーが発生しました。コンソールを確認してください。\n```")


# ════════════════════════════════════════════════════════════════════════════════
# 🔌  setup
# ════════════════════════════════════════════════════════════════════════════════

async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(BotStatusCog(bot))