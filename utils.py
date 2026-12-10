# -*- coding: utf-8 -*-
"""
小工具：程序启动时生成下拉箭头图标
----------------------------------
QSS 里的 `image: url(...)` 需要一个真实存在的图片文件。
系统自带的箭头又丑又随主题变，所以这里用 QPainter 画一个固定样式的
「向下实心三角」（深蓝 #1F4E79，10×6），存成 png 再让 QSS 引用。

为什么存到临时目录而不是程序目录：
  · 打包成 exe 后，程序目录可能在 Program Files（不可写）；
  · 临时目录一定可写，每次启动重新生成，不会出现“资源丢失箭头变方块”。

注意：QPainter 需要 QGuiApplication 已经创建，所以这个函数必须在
QApplication 之后调用（main.py 里就是这么做的）。
"""

import os
import tempfile

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPolygonF

ARROW_DIR_NAME = "lvhua_attendance"
ARROW_FILE_NAME = "arrow_down.png"
ARROW_W = 10          # 逻辑宽度
ARROW_H = 6           # 逻辑高度
ARROW_SCALE = 2       # 2 倍图，高分屏更锐利


def generate_arrow_icon(color="#1F4E79", overwrite=True):
    """
    画一个向下的实心三角，保存为 png，返回绝对路径（反斜杠已转成 /）。

    失败时（极少数环境无写权限）返回空字符串，QSS 会退化成 `image: none`，
    界面仍可用，只是下拉框没有三角。
    """
    try:
        folder = os.path.join(tempfile.gettempdir(), ARROW_DIR_NAME)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, ARROW_FILE_NAME)
        if os.path.exists(path) and not overwrite:
            return path.replace("\\", "/")

        w, h = ARROW_W * ARROW_SCALE, ARROW_H * ARROW_SCALE
        img = QImage(w, h, QImage.Format_ARGB32)
        img.fill(Qt.transparent)

        painter = QPainter(img)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        # 三角形：左上 → 右上 → 底边中点
        poly = QPolygonF([
            QPointF(0.0, 0.0),
            QPointF(float(w), 0.0),
            QPointF(w / 2.0, float(h)),
        ])
        painter.drawPolygon(poly)
        painter.end()

        img.save(path, "PNG")
        return path.replace("\\", "/")
    except Exception:
        return ""


def qss_url(path):
    """把本地路径转成 QSS 里能安全使用的 url(...) 片段。"""
    if not path:
        return "none"
    return 'url("%s")' % path.replace("\\", "/")


# ------------------------------------------------------------------
# 金额大写（v1.10.0，工资确认单要用）
# ------------------------------------------------------------------
_UPPER_DIGITS = "零壹贰叁肆伍陆柒捌玖"
_UPPER_UNITS = ["", "拾", "佰", "仟"]
_UPPER_SECTIONS = ["", "万", "亿", "万亿"]


def rmb_upper(amount):
    """
    人民币金额转大写，例如 1234.56 → 壹仟贰佰叁拾肆元伍角陆分。
    负数（借支大于应发）输出「负」+ 绝对值；0 输出「零元整」。
    """
    try:
        value = round(float(amount or 0), 2)
    except Exception:
        return "零元整"
    if abs(value) < 0.005:
        return "零元整"
    sign = "负" if value < 0 else ""
    cents = int(round(abs(value) * 100))
    yuan, jiao, fen = cents // 100, (cents // 10) % 10, cents % 10

    def conv4(num):
        """四位一组转大写，返回（文本, 是否以零结尾）。"""
        s = ""
        zero = False
        for i in range(3, -1, -1):
            d = (num // (10 ** i)) % 10
            if d == 0:
                zero = True
            else:
                if zero and s:
                    s += "零"
                zero = False
                s += _UPPER_DIGITS[d] + _UPPER_UNITS[i]
        return s

    if yuan == 0:
        head = "零"
    else:
        parts = []
        idx = 0
        while yuan > 0:
            part = yuan % 10000
            if part:
                text = conv4(part) + _UPPER_SECTIONS[idx]
                # 前一组不足四位时补「零」，如 10005 → 壹万零伍
                if parts and part < 1000:
                    text += "零"
                parts.insert(0, text)
            elif parts:
                parts.insert(0, "零")
            yuan //= 10000
            idx += 1
        head = "".join(parts).replace("零零", "零").strip("零") or "零"

    out = sign + head + "元"
    if jiao == 0 and fen == 0:
        out += "整"
    else:
        out += (_UPPER_DIGITS[jiao] + "角") if jiao else "零"
        if fen:
            out += _UPPER_DIGITS[fen] + "分"
    return out
