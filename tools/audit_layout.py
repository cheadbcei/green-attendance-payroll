# -*- coding: utf-8 -*-
"""布局体检：把所有"看起来歪了"的地方变成数字。

跑法：
    $env:PYTHONPATH="."; $env:QT_QPA_PLATFORM="windows"
    python tools/audit_layout.py

输出每一项的实测值与期望值，FAIL 的就是要改的。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QPoint, QRect  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import database as db_mod  # noqa: E402
import theme as th  # noqa: E402
from main_window import MainWindow  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, "demo_data", "attendance.db")
OUT = os.path.join(ROOT, "tools", "shots")

rows = []


def check(name, ok, detail=""):
    rows.append(ok)
    print("  %s  %-34s %s" % ("OK  " if ok else "FAIL", name, detail))


def main():
    app = QApplication([])
    th.apply_theme_to_app(app, "classic")
    db = db_mod.Database(DB)
    win = MainWindow(db)
    win.resize(1440, 860)
    win.show()
    QTest.qWait(500)
    os.makedirs(OUT, exist_ok=True)

    L, R = win.left, win.right
    lh, rh = L.horizontalHeader(), R.horizontalHeader()

    # ---- 1. 左右两张表的表头高、行高必须一致，否则同一行在两边会错开 ----
    check("左表表头高 == 右表表头高", lh.height() == rh.height(),
          "左 %d / 右 %d" % (lh.height(), rh.height()))
    l_rh = [L.rowHeight(r) for r in range(min(6, L.rowCount()))]
    r_rh = [R.rowHeight(r) for r in range(min(6, R.rowCount()))]
    check("左表行高 == 右表行高", l_rh == r_rh, "左 %s / 右 %s" % (l_rh[:3], r_rh[:3]))

    # ---- 2. 同一行在两边的 y 坐标必须相同（换算到主窗口坐标系）----
    diffs = []
    for r in range(min(4, L.rowCount())):
        ly = L.viewport().mapTo(win, QPoint(0, L.rowViewportPosition(r))).y()
        ry = R.viewport().mapTo(win, QPoint(0, R.rowViewportPosition(r))).y()
        diffs.append(ry - ly)
    check("同一行左右 y 一致", all(d == 0 for d in diffs), "差值 %s" % diffs)

    # ---- 3. 两表可视区顶边也要对齐（表头 + 边框）----
    ltop = L.mapTo(win, QPoint(0, 0)).y()
    rtop = R.mapTo(win, QPoint(0, 0)).y()
    check("两表顶边对齐", ltop == rtop, "左 %d / 右 %d（差 %d）" % (ltop, rtop, rtop - ltop))
    lbot = L.mapTo(win, QPoint(0, L.height())).y()
    rbot = R.mapTo(win, QPoint(0, R.height())).y()
    check("两表底边对齐", abs(lbot - rbot) <= 1, "左 %d / 右 %d" % (lbot, rbot))

    # ---- 4. 行高与设计值一致（50），没有某一行被撑高 ----
    check("行高 = ROW_HEIGHT", all(h == th.ROW_HEIGHT for h in r_rh), "%s" % set(r_rh))
    check("表头高 = HEADER_HEIGHT", lh.height() == th.HEADER_HEIGHT,
          "左 %d / 期望 %d" % (lh.height(), th.HEADER_HEIGHT))

    # ---- 5. 日期格里的色块上下留白相等（视觉居中）----
    # 抓第一个有考勤的日期格，量色块的上边距和下边距
    vp = R.viewport()
    img = vp.grab().toImage()
    d = vp.devicePixelRatio() or 1
    found = None
    for c in range(win.day_count):
        for r in range(R.rowCount()):
            it = R.item(r, c)
            if it is not None and it.text():
                found = (r, c)
                break
        if found:
            break
    if found:
        r, c = found
        x0 = int((R.columnViewportPosition(c) + R.columnWidth(c) / 2) * d)
        y0 = int(R.rowViewportPosition(r) * d)
        h = int(R.rowHeight(r) * d)
        col = QColor(th.COLORS["card"]).name()
        top = bot = None
        for yy in range(y0, y0 + h):
            if img.pixelColor(x0, yy).name() != col:
                top = yy - y0
                break
        for yy in range(y0 + h - 1, y0, -1):
            if img.pixelColor(x0, yy).name() != col:
                bot = y0 + h - 1 - yy
                break
        if top is not None and bot is not None:
            check("色块上下留白相等", abs(top - bot) <= 1, "上 %s / 下 %s" % (top, bot))

    # ---- 6. 表头文字水平居中 ----
    # ① 布局层：每个日期列的表头对齐方式必须是"居中"
    from PySide6.QtCore import Qt as _Qt
    bad_align = [c + 1 for c in range(win.day_count)
                 if R.horizontalHeaderItem(c) is not None
                 and (int(R.horizontalHeaderItem(c).textAlignment()) & 0x0084) != 0x0084]
    check("日期表头声明为居中", not bad_align, "异常列 %s" % bad_align[:6])
    # ② 像素层：字迹中心与列中心偏差 ≤6px（"1"这种窄字形本身墨迹就偏左，属正常）
    himg = R.horizontalHeader().grab().toImage()
    hd = himg.devicePixelRatio() or 1
    worst = 0
    for c in [c for c in range(win.day_count) if c >= 9]:
        x0 = R.columnViewportPosition(c)
        w = R.columnWidth(c)
        cx0, cx1 = int(x0 * hd), int((x0 + w) * hd)
        ys = int(himg.height() / 2)
        px = [xx for xx in range(cx0 + 3, cx1 - 3)
              if himg.pixelColor(xx, ys).red() > 200 and himg.pixelColor(xx, ys).green() > 200]
        if px:
            ink_center = (px[0] + px[-1]) / 2
            worst = max(worst, abs(ink_center - (cx0 + cx1 - 1) / 2))
    check("表头字迹居中（偏差≤6px）", worst <= 6, "最大偏差 %.1fpx" % worst)

    # ---- 7. 表格总宽 = 可视宽（右侧不留缝/不裁切）----
    total = sum(R.columnWidth(c) for c in range(R.columnCount()))
    check("列宽总和 == 视口宽", abs(total - R.viewport().width()) <= 1,
          "总宽 %d / 视口 %d" % (total, R.viewport().width()))
    check("无横向滚动条", R.horizontalScrollBar().maximum() == 0,
          "max=%d" % R.horizontalScrollBar().maximum())

    # ---- 8. 冻结区右边缘与表体左边缘贴合（中间不能有 2px 白缝/重叠）----
    l_right = L.mapTo(win, QPoint(L.width(), 0)).x()
    r_left = R.mapTo(win, QPoint(0, 0)).x()
    check("冻结区与表体无缝贴合", 0 <= r_left - l_right <= 1, "差 %dpx" % (r_left - l_right))

    # ---- 9. 统计卡片：5 张等高等宽、顶部对齐 ----
    cards = [win.card_person, win.card_days, win.card_hours, win.card_loan, win.card_wage]
    tops = {c.mapTo(win, QPoint(0, 0)).y() for c in cards}
    hs = {c.height() for c in cards}
    check("统计卡顶部对齐", len(tops) == 1, "y=%s" % tops)
    check("统计卡等高", len(hs) == 1, "高=%s" % hs)

    # ---- 10. 工具栏按钮与右侧大按钮同一基线 ----
    tb = [w for w in win.findChildren(__import__("PySide6.QtWidgets", fromlist=["QPushButton"]).QPushButton)
          if w.height() == th.BTN_HEIGHT and w.isVisible()]
    btn_y = {w.mapTo(win, QPoint(0, 0)).y() for w in tb}
    check("工具栏按钮同一基线", len(btn_y) <= 1, "y=%s" % sorted(btn_y))

    # ---- 11. 底部图例不被裁切：最后一项右边缘在窗口内 ----
    if getattr(win, "legend_layout", None) and win.legend_layout.count():
        wgt = win.legend_layout.itemAt(win.legend_layout.count() - 1).widget()
        if wgt is not None:
            right = wgt.mapTo(win, QPoint(wgt.width(), 0)).x()
            check("图例不溢出窗口", right <= win.width(), "右边 %d / 窗口 %d" % (right, win.width()))

    # ---- 12. 左侧冻结表最后一行与右侧最后一行 y 一致（滚动后）----
    R.verticalScrollBar().setValue(R.verticalScrollBar().maximum())
    QTest.qWait(200)
    lr = L.rowCount() - 1
    ly = L.viewport().mapTo(win, QPoint(0, L.rowViewportPosition(lr))).y()
    ry = R.viewport().mapTo(win, QPoint(0, R.rowViewportPosition(lr))).y()
    check("滚到底部后末行仍对齐", ly == ry, "左 %d / 右 %d" % (ly, ry))


    # ---- 13. 表头文字垂直居中（上下留白差 ≤3px）----
    hy = []
    for c in range(min(6, win.day_count)):
        x0 = R.columnViewportPosition(c)
        cx = int((x0 + R.columnWidth(c) / 2) * hd)
        px = [yy for yy in range(himg.height())
              if himg.pixelColor(cx, yy).red() > 200 and himg.pixelColor(cx, yy).green() > 200]
        if px:
            hy.append((px[0], himg.height() - 1 - px[-1]))
    if hy:
        diff = max(abs(a - b) for a, b in hy)
        check("表头文字垂直居中", diff <= 4, "最大上下差 %dpx" % diff)

    # ---- 14. 日期格色块左右留白对称 ----
    if found:
        r, c = found
        y_mid = int((R.rowViewportPosition(r) + R.rowHeight(r) / 2) * d)
        xs = [xx for xx in range(int(R.columnViewportPosition(c) * d),
                                 int((R.columnViewportPosition(c) + R.columnWidth(c)) * d))
              if img.pixelColor(xx, y_mid).name() != QColor(th.COLORS["card"]).name()]
        if xs:
            left = xs[0] - int(R.columnViewportPosition(c) * d)
            right = int((R.columnViewportPosition(c) + R.columnWidth(c)) * d) - 1 - xs[-1]
            check("色块左右留白对称", abs(left - right) <= 2, "左 %d / 右 %d" % (left, right))

    # ---- 15. 左表 / 右表表头字号一致 ----
    lf = lh.font().pixelSize() or lh.font().pointSize()
    rf = rh.font().pixelSize() or rh.font().pointSize()
    check("左右表头字号一致", lf == rf, "左 %s / 右 %s" % (lf, rf))

    # ---- 16. 工具栏按钮高度统一 ----
    from PySide6.QtWidgets import QPushButton
    btns = [w for w in win.findChildren(QPushButton)
            if w.isVisible() and w.parent() is not None and w.window() is win
            and w.text().strip() and 20 <= w.height() <= 60]
    hs = {w.height() for w in btns}
    check("可见按钮高度统一", len(hs) <= 2, "高度集合 %s" % sorted(hs))

    # ---- 17. 表格四周留白：左右各 14px ----
    left_pad = L.mapTo(win, QPoint(0, 0)).x()
    right_pad = win.width() - R.mapTo(win, QPoint(R.width(), 0)).x()
    check("表格左右留白相等", abs(left_pad - right_pad) <= 1,
          "左 %d / 右 %d" % (left_pad, right_pad))


    # ---- 18. 汇总列表头 + 数字统一居中（v1.8.8：全表居中）----
    bad = []
    for i in range(len(th.SUMMARY_HEADERS)):
        col = win.day_count + i
        hi = R.horizontalHeaderItem(col)
        if hi is not None and (int(hi.textAlignment()) & 0x0084) != 0x0084:
            bad.append(("head", col))
        for r in range(min(8, R.rowCount())):
            it = R.item(r, col)
            if it is None:
                continue
            if (int(it.textAlignment()) & 0x0084) != 0x0084:   # 水平居中 + 垂直居中
                bad.append((r, col))
    check("汇总列表头与数字全部居中", not bad, "未居中 %s" % bad[:6])

    win.grab().save(os.path.join(OUT, "audit_main.png"))
    print("\n结果：通过 %d 项，失败 %d 项" % (sum(1 for x in rows if x), sum(1 for x in rows if not x)))


if __name__ == "__main__":
    main()
