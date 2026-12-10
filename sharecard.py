"""Карточка-хвастун: брендовый PNG «@ник — теперь твой»."""
import math
import os
import random

from PIL import Image, ImageDraw, ImageFont

import config

BG = (10, 14, 20)
GREEN = (61, 240, 122)
CYAN = (64, 220, 255)
WHITE = (235, 245, 255)
W, H = 900, 450
CX, CY, R = 240, 260, 170

_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:\\Windows\\Fonts\\arialbd.ttf",
    "C:\\Windows\\Fonts\\arial.ttf",
]


def _font(size: int):
    for p in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def make_card(username: str, bot_username: str, out_dir: str | None = None) -> str:
    out_dir = out_dir or config.CARD_DIR
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"card_{username}.png")

    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img, "RGBA")
    rnd = random.Random(7)
    for _ in range(60):
        x, y = rnd.uniform(0, W), rnd.uniform(0, H)
        rr = rnd.choice((1, 1, 2))
        a = rnd.randint(20, 60)
        d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(120, 160, 190, a))
    for rr in (R // 3, 2 * R // 3, R):
        d.ellipse([CX - rr, CY - rr, CX + rr, CY + rr], outline=GREEN + (60,), width=2)
    for ang in range(0, 360, 30):
        x = CX + R * math.cos(math.radians(ang))
        y = CY + R * math.sin(math.radians(ang))
        d.line([CX, CY, x, y], fill=GREEN + (30,), width=1)
    tx = CX + 120 * math.cos(math.radians(-55))
    ty = CY + 120 * math.sin(math.radians(-55))
    d.polygon([CX, CY, CX + R, CY - R * 0.55, CX + R * 0.85, CY + R * 0.6], fill=GREEN + (26,))
    d.ellipse([tx - 9, ty - 9, tx + 9, ty + 9], fill=CYAN + (255,))
    d.ellipse([tx - 18, ty - 18, tx + 18, ty + 18], outline=CYAN + (140,), width=3)

    f_logo = _font(58)
    f_name = _font(52)
    f_sub = _font(34)
    f_bot = _font(24)
    w1 = d.textlength("FROLIK", font=f_logo)
    w2 = d.textlength("RADAR", font=f_logo)
    d.text(((W - w1 - w2) / 2, 28), "FROLIK", font=f_logo, fill=WHITE + (245,))
    d.text(((W - w1 - w2) / 2 + w1 + 8, 28), "RADAR", font=f_logo, fill=GREEN + (255,))

    name_txt = f"@{username}"
    if d.textlength(name_txt, font=f_name) > 430:
        f_name = _font(40)
    wn = d.textlength(name_txt, font=f_name)
    tx0 = (240 + W) / 2 - wn / 2
    d.text((tx0, 170), name_txt, font=f_name, fill=WHITE + (255,))
    sub = "теперь твой!"
    ws = d.textlength(sub, font=f_sub)
    d.text(((240 + W) / 2 - ws / 2, 236), sub, font=f_sub, fill=GREEN + (255,))
    bot_txt = f"лови ники — @{bot_username}"
    wb = d.textlength(bot_txt, font=f_bot)
    d.text((W / 2 - wb / 2, H - 52), bot_txt, font=f_bot, fill=CYAN + (230,))
    d.rectangle([2, 2, W - 3, H - 3], outline=GREEN + (70,), width=2)

    img.save(path, "PNG")
    return path
