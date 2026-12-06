# cogs/test/welcome_test.py
# ウェルカムカード画像の見た目確認用（一時ファイル）
# /welcome で自分自身に対してカードを生成して送信する

import discord
from discord.ext import commands
from discord import app_commands
import io
import aiohttp
from PIL import Image, ImageDraw, ImageFont


WELCOME_BG_PATH = "assets/welcome_bg.png" ## 500pxから2000pxに変更。500pxはwelcome_bg_500.pngを使用
BORDER_WIDTH    = 12   # アイコン枠線の太さ（px）
BORDER_COLOR    = (165,211,249,255)  # 青枠


def _get_font(size: int) -> ImageFont.FreeTypeFont:
    candidates = [
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJKjp-Regular.otf",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


async def generate_welcome_card(member: discord.Member) -> bytes:
    bg = Image.open(WELCOME_BG_PATH).convert("RGBA")
    bg_w, bg_h = bg.size

    # アバター取得
    async with aiohttp.ClientSession() as session:
        async with session.get(str(member.display_avatar.url)) as resp:
            avatar_bytes = await resp.read()

    avatar_size = min(bg_h // 2, 350)

    # ── アバターを円形に切り抜き ──────────────────────────────────
    avatar = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA").resize((avatar_size, avatar_size))
    circle_mask = Image.new("L", (avatar_size, avatar_size), 0)
    ImageDraw.Draw(circle_mask).ellipse((0, 0, avatar_size, avatar_size), fill=255)
    avatar.putalpha(circle_mask)

    # ── 枠線（アバターより BORDER_WIDTH*2 大きいサイズで円を描く）──
    border_size   = avatar_size + BORDER_WIDTH * 2
    border_canvas = Image.new("RGBA", (border_size, border_size), (0, 0, 0, 0))
    ImageDraw.Draw(border_canvas).ellipse(
        (0, 0, border_size, border_size),
        fill=BORDER_COLOR,
    )
    # アバターを枠の中央に貼り付け
    border_canvas.paste(avatar, (BORDER_WIDTH, BORDER_WIDTH), avatar)

    # ── 背景への貼り付け位置（縦中央・左寄り）────────────────────
    # アイコン下にテキストを置くため、アイコンを少し上にずらす
    font_name   = _get_font(88)
    name_text   = member.display_name
    # テキスト高さを概算（フォントサイズ + 余白）
    text_height = 88 + 24

    # アイコン + テキストの合計高さを縦中央に揃える
    total_height = border_size + text_height
    av_x = 180
    av_y = (bg_h - total_height) // 2

    bg.paste(border_canvas, (av_x, av_y), border_canvas)

    # ── ディスプレイネームをアイコンの下に描画 ────────────────────
    draw   = ImageDraw.Draw(bg)
    name_y = av_y + border_size + 12  # アイコン下端から12px下

    # テキストを中央揃えにするため幅を計算
    bbox   = draw.textbbox((0, 0), name_text, font=font_name)
    name_w = bbox[2] - bbox[0]
    name_x = av_x + (border_size - name_w) // 2  # アイコン幅内で中央揃え

    # 影
    draw.text((name_x + 4, name_y + 4), name_text, font=font_name, fill=(0, 0, 0, 160))
    # 本文
    draw.text((name_x, name_y), name_text, font=font_name, fill=(30, 233, 182, 255))

    output = io.BytesIO()
    bg.convert("RGBA").save(output, format="PNG")
    output.seek(0)
    return output.read()


class WelcomeTestCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="welcome", description="ウェルカムカードの見た目を確認する（テスト用）")
    async def welcome_preview(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            img_bytes = await generate_welcome_card(interaction.user)
            file = discord.File(io.BytesIO(img_bytes), filename="welcome_card.png")
            await interaction.followup.send(
                content="ウェルカムカードのプレビューです。位置・サイズを確認してください。",
                file=file,
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"エラー: `{e}`", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(WelcomeTestCog(bot))