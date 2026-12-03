#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成 Avatar Forge 图标：1024 绘制 -> 256 PNG + 多尺寸 ICO"""

import os
from PIL import Image, ImageDraw, ImageFont, ImageFilter

OUT_DIR = r"D:\Tools\VRCModWorkbench\assets"
S = 1024          # 绘制尺寸
R = 220           # 圆角

C_TOP = (76, 141, 255)     # #4c8dff
C_BOT = (123, 92, 255)     # #7b5cff
C_DEEP = (30, 32, 39)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def rounded_mask(size, radius):
    m = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return m


def gradient(size, top, bot):
    img = Image.new("RGB", (size, size))
    d = ImageDraw.Draw(img)
    for y in range(size):
        d.line([(0, y), (size, y)], fill=lerp(top, bot, y / (size - 1)))
    return img


def star(draw, cx, cy, r, color, points=4):
    """四角星（火花）"""
    import math
    pts = []
    for i in range(points * 2):
        ang = math.pi / points * i - math.pi / 2
        rr = r if i % 2 == 0 else r * 0.28
        pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
    draw.polygon(pts, fill=color)


def build():
    os.makedirs(OUT_DIR, exist_ok=True)

    # 背景渐变
    bg = gradient(S, C_TOP, C_BOT).convert("RGBA")

    # 顶部高光
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([-S * 0.25, -S * 0.55, S * 1.25, S * 0.45], fill=(255, 255, 255, 46))
    glow = glow.filter(ImageFilter.GaussianBlur(70))
    bg = Image.alpha_composite(bg, glow)

    # 圆角裁切
    bg.putalpha(rounded_mask(S, R))

    # 内描边（细微高光边）
    edge = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ed = ImageDraw.Draw(edge)
    ed.rounded_rectangle([6, 6, S - 7, S - 7], radius=R - 4,
                         outline=(255, 255, 255, 60), width=5)
    bg = Image.alpha_composite(bg, edge)

    # 字母 A
    draw = ImageDraw.Draw(bg)
    font = None
    for path in (r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"):
        if os.path.exists(path):
            font = ImageFont.truetype(path, 600)
            break

    text = "A"
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = (S - tw) / 2 - bbox[0]
    ty = (S - th) / 2 - bbox[1] - 10

    # 字母阴影
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.text((tx + 8, ty + 16), text, font=font, fill=(0, 0, 0, 90))
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    bg = Image.alpha_composite(bg, shadow)

    draw = ImageDraw.Draw(bg)
    draw.text((tx, ty), text, font=font, fill=(255, 255, 255, 255))

    # 火花
    draw = ImageDraw.Draw(bg)
    star(draw, S - 210, 210, 92, (255, 255, 255, 235))
    star(draw, S - 120, 320, 40, (255, 214, 120, 235))

    # 输出
    png = os.path.join(OUT_DIR, "icon.png")
    bg.save(png)

    ico = os.path.join(OUT_DIR, "icon.ico")
    bg.save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])

    print("PNG:", png, os.path.getsize(png), "bytes")
    print("ICO:", ico, os.path.getsize(ico), "bytes")


if __name__ == "__main__":
    build()
