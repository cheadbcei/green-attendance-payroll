# -*- coding: utf-8 -*-
"""
生成商店素材（开发用，不进安装包）
==================================
跑一次就能得到：
  store/Assets/            微软商店/ MSIX 需要的全套图标（含 200% / 400% 缩放）
  store/AppxManifest.xml   MSIX 清单（版本 1.9.0.0）
  app.ico                  顺手重新生成一版更清晰的图标（16—256 全尺寸）

设计沿用原来的图标：绿色圆角方块 + 白色「勤」+ 底部浅绿横条。
用 PIL 按 1024 画母版再缩小，比从 256 的 ico 放大清晰得多。

运行： python tools/make_store_assets.py
"""

import os
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORE = os.path.join(ROOT, "store")
ASSETS = os.path.join(STORE, "Assets")

GREEN = (46, 125, 50, 255)        # #2E7D32 主色
GREEN_LIGHT = (102, 187, 106, 255)  # #66BB6A 外圈
UNDERLINE = (200, 230, 201, 255)  # #C8E6C9
TEXT_DARK = (23, 68, 58, 255)
TEXT_MUTED = (91, 104, 116, 255)
PAGE_BG = (245, 247, 250, 255)    # #F5F7FA

FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_NORMAL = r"C:\Windows\Fonts\msyh.ttc"

APP_NAME = "绿化工程考勤工资管理"
APP_SLOGAN = "工地考勤 · 工资核算 · 借款管理"


def font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.load_default()


def draw_master(size=1024):
    """母版图标：绿色圆角方块 + 白「勤」+ 底部浅绿横条。"""
    s = size * 4  # 先画大图再缩，边缘更干净
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    pad = int(s * 0.055)
    radius = int(s * 0.20)
    # 外圈浅绿，内圈深绿，做出一点点立体边
    d.rounded_rectangle([pad, pad, s - pad, s - pad], radius=radius, fill=GREEN_LIGHT)
    inner = int(s * 0.085)
    d.rounded_rectangle([inner, inner, s - inner, s - inner],
                        radius=int(radius * 0.92), fill=GREEN)

    # 「勤」：按实际字宽居中
    fs = int(s * 0.62)
    f = font(FONT_BOLD, fs)
    ch = "勤"
    box = d.textbbox((0, 0), ch, font=f)
    tw, th = box[2] - box[0], box[3] - box[1]
    cx, cy = s / 2, s * 0.485
    d.text((cx - tw / 2 - box[0], cy - th / 2 - box[1]), ch, font=f, fill=(255, 255, 255, 255))

    # 底部横条
    bar_w, bar_h = int(s * 0.40), int(s * 0.035)
    by = int(s * 0.815)
    d.rounded_rectangle([cx - bar_w / 2, by, cx + bar_w / 2, by + bar_h],
                        radius=bar_h // 2, fill=UNDERLINE)

    return im.resize((size, size), Image.LANCZOS)


def save(im, name, size=None):
    path = os.path.join(ASSETS, name)
    out = im if size is None else im.resize(size, Image.LANCZOS)
    out.save(path, "PNG")
    return path


def fit_font(d, text, path, max_w, size, min_size=8):
    """字号缩到一行放得下为止（中文按实际像素量）。"""
    while size > min_size:
        f = font(path, size)
        if d.textbbox((0, 0), text, font=f)[2] <= max_w:
            return f
        size -= 1
    return font(path, min_size)


def wide_tile(master, w=310, h=150, scale=1):
    """宽磁贴：左边图标，右边三行字（透明底，跟着磁贴背景走）。"""
    w, h = w * scale, h * scale
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pad = int(16 * scale)
    icon = master.resize((h - pad * 2, h - pad * 2), Image.LANCZOS)
    im.alpha_composite(icon, (pad, pad))

    tx = pad * 2 + icon.width
    max_w = w - tx - int(8 * scale)
    f1 = fit_font(d, "绿化工程", FONT_BOLD, max_w, int(17 * scale))
    f2 = fit_font(d, "考勤工资管理", FONT_BOLD, max_w, int(17 * scale))
    f3 = fit_font(d, "工地考勤 · 工资核算", FONT_NORMAL, max_w, int(10 * scale))
    d.text((tx, int(40 * scale)), "绿化工程", font=f1, fill=TEXT_DARK)
    d.text((tx, int(64 * scale)), "考勤工资管理", font=f2, fill=TEXT_DARK)
    d.text((tx, int(92 * scale)), "工地考勤 · 工资核算", font=f3, fill=TEXT_MUTED)
    return im


def splash(master, w=620, h=300, scale=1):
    """启动画面：浅灰底 + 图标 + 标题，和软件本身的浅灰背景一致。"""
    w, h = w * scale, h * scale
    im = Image.new("RGBA", (w, h), PAGE_BG)
    d = ImageDraw.Draw(im)
    icon = master.resize((int(148 * scale), int(148 * scale)), Image.LANCZOS)
    left = int(48 * scale)
    im.alpha_composite(icon, (left, (h - icon.height) // 2))

    x = left + icon.width + int(34 * scale)
    max_w = w - x - int(24 * scale)
    f1 = fit_font(d, APP_NAME, FONT_BOLD, max_w, int(32 * scale))
    f2 = fit_font(d, APP_SLOGAN, FONT_NORMAL, max_w, int(17 * scale))
    d.text((x, int(104 * scale)), APP_NAME, font=f1, fill=TEXT_DARK)
    d.text((x, int(162 * scale)), APP_SLOGAN, font=f2, fill=TEXT_MUTED)
    return im


def make_app_ico(master):
    """重新生成 app.ico（16/24/32/48/64/128/256），exe 和任务栏都用它。"""
    sizes = [16, 24, 32, 48, 64, 128, 256]
    ims = [master.resize((s, s), Image.LANCZOS) for s in sizes]
    path = os.path.join(ROOT, "app.ico")
    ims[-1].save(path, format="ICO", sizes=[(s, s) for s in sizes])
    return path


def main():
    os.makedirs(ASSETS, exist_ok=True)
    master = draw_master(1024)

    # ---- 方形磁贴 / 商店 Logo ----
    save(master, "StoreLogo.png", (50, 50))
    save(master, "StoreLogo.scale-200.png", (100, 100))

    save(master, "Square44x44Logo.png", (44, 44))
    save(master, "Square44x44Logo.scale-200.png", (88, 88))
    save(master, "Square44x44Logo.scale-400.png", (176, 176))
    for ts in (16, 24, 32, 48, 256):
        save(master, "Square44x44Logo.targetsize-%d.png" % ts, (ts, ts))

    save(master, "Square150x150Logo.png", (150, 150))
    save(master, "Square150x150Logo.scale-200.png", (300, 300))
    save(master, "Square150x150Logo.scale-400.png", (600, 600))

    save(master, "Square310x310Logo.png", (310, 310))
    save(master, "Square310x310Logo.scale-200.png", (620, 620))

    # ---- 宽磁贴 ----
    save(wide_tile(master, 310, 150, 1), "Wide310x150Logo.png")
    save(wide_tile(master, 310, 150, 2), "Wide310x150Logo.scale-200.png")

    # ---- 启动画面 ----
    save(splash(master, 620, 300, 1), "SplashScreen.png")
    save(splash(master, 620, 300, 2), "SplashScreen.scale-200.png")

    # ---- 应用图标 ----
    ico = make_app_ico(master)
    # 商店列表里也用得上的大图
    save(master, "AppIcon-512.png", (512, 512))

    print("素材已生成：", ASSETS)
    print("app.ico 已更新：", ico)


if __name__ == "__main__":
    sys.exit(main())
