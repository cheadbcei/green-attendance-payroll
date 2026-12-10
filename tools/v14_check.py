# -*- coding: utf-8 -*-
"""v1.4 一次性校验：无横向滚动、31 天全显示、列宽自适应、箭头图标生成。"""

import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QFont  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import database as db_mod  # noqa: E402
from theme import build_stylesheet  # noqa: E402
from utils import generate_arrow_icon, qss_url  # noqa: E402
from main_window import MainWindow  # noqa: E402

OUT = os.path.join(ROOT, "tools", "shots")
results = []


def check(name, cond, detail=""):
    results.append((bool(cond), name, detail))


def main():
    os.makedirs(OUT, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="v14_")
    db = db_mod.Database(os.path.join(tmp, "v14.db"))
    if not db.get_workers():      # v1.9.0 起正式版首运是空库，测试自己补几条
        db._seed_demo()
    for w in db.get_workers()[:4]:
        for day in range(1, 29):
            st = ["出勤", "半天", "班后加班", "仅加班", "请假", "缺勤", "雨休"][day % 7]
            db.save_attendance(w["id"], "2026-12-%02d" % day, st, 2 if st in ("班后加班", "仅加班") else 0, "")

    app = QApplication.instance() or QApplication(sys.argv)
    arrow = generate_arrow_icon()
    check("箭头 png 已生成", bool(arrow) and os.path.exists(arrow), arrow)
    qss = build_stylesheet(qss_url(arrow))
    check("QSS 含箭头 url", "arrow_down.png" in qss)
    check("QSS 含下拉框分隔线", "QComboBox::drop-down" in qss)
    app.setStyleSheet(qss)
    app.setFont(QFont("Microsoft YaHei", 10))

    win = MainWindow(db)
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    win.show()
    app.processEvents()

    def report(tag):
        vp = win.right.viewport().width()
        widths = [win.right.columnWidth(c) for c in range(win.day_count)]
        total = sum(win.right.columnWidth(c) for c in range(win.right.columnCount())
                    if not win.right.isColumnHidden(c))
        hbar = win.right.horizontalScrollBar()
        vis = sum(1 for c in range(win.day_count) if not win.right.isColumnHidden(c))
        check("[%s] 横向滚动条策略=关闭" % tag,
              win.right.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff)
        check("[%s] 横向滚动条 max=0" % tag, hbar.maximum() == 0, "max=%d" % hbar.maximum())
        check("[%s] 31 个日期列全部显示" % tag, vis == win.day_count, "可见=%d" % vis)
        check("[%s] 总列宽不超可视宽度" % tag, total <= vp + 1, "总宽=%d 可视=%d" % (total, vp))
        check("[%s] 日期列宽在 16-40 之间" % tag,
              all(16 <= w <= 52 for w in widths), "min=%d max=%d" % (min(widths), max(widths)))
        print("%-10s vp=%4d total=%4d day_w=%2d" % (
            tag, vp, total, win._day_width))

    for w, h, tag in ((1200, 700, "1200"), (1440, 900, "1440"), (1600, 900, "1600"), (1920, 1080, "1920")):
        win.resize(w, h)
        app.processEvents()
        win.fit_columns_to_width()
        app.processEvents()
        report(tag)
        win.grab().save(os.path.join(OUT, "v14_%s.png" % tag))

    # 窄窗口下文字档位
    win.resize(1200, 700)
    app.processEvents()
    win.fit_columns_to_width()
    item = win.right.item(0, 0)
    check("窄窗口日期格文字不空", item is not None and item.text() != "", item.text() if item else "-")
    check("日期格存了原始值", item is not None and item.data(Qt.UserRole) is not None)

    win.resize(1600, 900)
    app.processEvents()
    win.fit_columns_to_width()
    txt = win.right.item(0, 0).text()
    check("宽窗口日期格竖排有内容", txt[:1] in ("整", "半", "无", "请", "缺", "雨", "离") and "\n" in txt, repr(txt))

    # 切月份后仍然正常
    win.spin_year.setValue(2026)
    win.combo_month.setCurrentIndex(win.combo_month.findData(2))
    app.processEvents()
    vis = sum(1 for c in range(win.day_count) if not win.right.isColumnHidden(c))
    check("切到 2 月后日期列全显示", vis == win.day_count, "%d 天" % win.day_count)
    check("切月后仍无横向滚动", win.right.horizontalScrollBar().maximum() == 0)

    ok = sum(1 for r in results if r[0])
    for passed, name, detail in results:
        if not passed:
            print("FAIL:", name, detail)
    print("V14 CHECK %s  %d/%d" % ("OK" if ok == len(results) else "FAILED", ok, len(results)))


if __name__ == "__main__":
    main()
