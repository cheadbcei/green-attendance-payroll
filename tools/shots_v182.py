# -*- coding: utf-8 -*-
"""v1.8.2 截图：主界面（含今天列 + 十字高亮）、今天列特写、右键菜单第二行。
用演示库 demo_data/attendance.db，输出到 docs/screenshots/。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt, QPoint  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import database as db_mod  # noqa: E402
import theme as th  # noqa: E402
from main_window import MainWindow  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "screenshots")
DB = os.path.join(ROOT, "demo_data", "attendance.db")


def shot(widget, name):
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, name)
    widget.grab().save(p)
    print("  →", name)
    return p


def main():
    app = QApplication([])
    th.apply_theme("classic")
    th.apply_theme_to_app(app, "classic")
    db = db_mod.Database(DB)
    win = MainWindow(db)
    win.resize(1280, 780)
    win.show()
    QTest.qWait(400)

    # 主界面：光标放在今天那一列第 4 行，十字高亮整行整列都能看到
    today = win.year == 2026 and win.month == 12
    col = 9 - 1 if today else 3
    win.right.setCurrentCell(3, col)
    QTest.qWait(350)
    shot(win, "46_main_v182.png")

    # 今天列特写：表头 + 前 8 行，验证格子里没有米黄底
    hdr_h = win.right.horizontalHeader().height()
    vp = win.right.viewport()
    x0 = win.right.columnViewportPosition(max(0, col - 3))
    x1 = win.right.columnViewportPosition(col) + win.right.columnWidth(col) + 2
    img = vp.grab().toImage()
    d = vp.devicePixelRatio() or 1
    crop = img.copy(int(x0 * d), 0, int((x1 - x0) * d), int(min(img.height(), 8 * win.right.rowHeight(0)) + 2))
    path = os.path.join(OUT, "_tmp_body.png")
    crop.save(path)
    # 表头单独抓一段，拼在格子上面
    himg = win.right.horizontalHeader().grab().toImage()
    hcrop = himg.copy(int(x0 * d), 0, int((x1 - x0) * d), himg.height())
    from PySide6.QtGui import QImage, QPainter
    com = QImage(crop.width(), hcrop.height() + crop.height(), QImage.Format_ARGB32)
    com.fill(QColor("#FFFFFF"))
    pt = QPainter(com)
    pt.drawImage(0, 0, hcrop)
    pt.drawImage(0, hcrop.height(), crop)
    pt.end()
    com.save(os.path.join(OUT, "47_today_column.png"))
    print("  → 47_today_column.png")

    # 右键菜单（第二行是批量填充）：先拖选 3 格
    from PySide6.QtWidgets import QTableWidgetSelectionRange
    win.right.clearSelection()
    win.right.setRangeSelected(QTableWidgetSelectionRange(3, col, 4, col + 2), True)
    menu = win._build_day_menu(3, col + 1)
    menu.popup(win.mapToGlobal(QPoint(240, 300)))
    QTest.qWait(300)
    shot(menu, "48_day_menu_v182.png")
    menu.close()

    win.close()
    db.close() if hasattr(db, "close") else None


if __name__ == "__main__":
    main()
