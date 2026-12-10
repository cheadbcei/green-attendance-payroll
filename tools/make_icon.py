# -*- coding: utf-8 -*-
"""开发用：生成 app.ico（绿色底 + 白色“勤”字/树叶图形）。运行： python tools/make_icon.py"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def render(size):
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)

    # 圆角绿色底
    path = QPainterPath()
    r = size * 0.18
    path.addRoundedRect(QRectF(size * 0.04, size * 0.04, size * 0.92, size * 0.92), r, r)
    p.fillPath(path, QColor("#2E7D32"))

    # 内圈浅色描边
    pen = QPen(QColor("#A5D6A7"))
    pen.setWidthF(max(1.0, size * 0.02))
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)

    # 中间的“勤”字
    f = QFont("Microsoft YaHei", int(size * 0.46))
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(QRectF(0, -size * 0.04, size, size), Qt.AlignCenter, "勤")

    # 底部一条浅绿横杠，像考勤表
    p.fillRect(QRectF(size * 0.24, size * 0.85, size * 0.52, size * 0.05), QColor("#C8E6C9"))
    p.end()
    return img


def main():
    app = QApplication(sys.argv)
    png = os.path.join(ROOT, "tools", "icon_512.png")
    img = render(512)
    img.save(png)

    from PIL import Image
    base = Image.open(png).convert("RGBA")
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    base.save(os.path.join(ROOT, "app.ico"), format="ICO", sizes=sizes)
    print("已生成：", os.path.join(ROOT, "app.ico"))


if __name__ == "__main__":
    main()
