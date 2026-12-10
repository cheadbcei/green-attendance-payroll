# -*- coding: utf-8 -*-
"""全功能演示截图：用 demo 库（22 人）把每个页面都拍一张。

运行（项目根，需真实 windows 平台）：
    $env:QT_QPA_PLATFORM="windows"; $env:PYTHONPATH="."
    python tools\\gallery.py
输出到 docs\\screenshots\\65_*.png ...
"""

import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "windows")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import database as db_mod  # noqa: E402
import dialogs  # noqa: E402
import theme  # noqa: E402
from main_window import MainWindow  # noqa: E402

SHOT = os.path.join(ROOT, "docs", "screenshots")
SRC_DB = os.path.join(ROOT, "demo_data", "attendance.db")
WORK_DB = os.path.join(ROOT, "demo_data", "_shot.db")


def save(widget, name, dpr=1.33):
    widget.grab().save(os.path.join(SHOT, name))
    print("saved", name, widget.width(), "x", widget.height())


def main():
    os.makedirs(SHOT, exist_ok=True)
    if os.path.exists(WORK_DB):
        os.remove(WORK_DB)
    shutil.copy2(SRC_DB, WORK_DB)

    app = QApplication(sys.argv)
    from utils import generate_arrow_icon, qss_url
    arrow = generate_arrow_icon()
    app.setStyleSheet(theme.build_stylesheet(qss_url(arrow)))
    db = db_mod.Database(WORK_DB)

    win = MainWindow(db)
    win.resize(1440, 1040)
    win.show()
    app.processEvents()
    # 切到 11 月（整月 30 天，数据最满）
    win.spin_year.setValue(2026)
    win.combo_month.setCurrentIndex(10)
    for _ in range(8):
        app.processEvents()
    save(win, "65_main_22p_1440.png")
    win.right.verticalScrollBar().setValue(win.right.verticalScrollBar().maximum())
    win.left.verticalScrollBar().setValue(win.left.verticalScrollBar().maximum())
    for _ in range(4):
        app.processEvents()
    save(win, "65b_main_bottom.png")
    win.right.verticalScrollBar().setValue(0)
    win.left.verticalScrollBar().setValue(0)
    for _ in range(4):
        app.processEvents()

    # 右侧右键菜单（不改数据，只弹出来截）
    menu = win._build_day_menu(2, 8)
    menu.resize(menu.sizeHint())
    menu.show()
    app.processEvents()
    save(menu, "66_menu.png")
    menu.hide()

    win.resize(1200, 780)
    app.processEvents()
    app.processEvents()
    save(win, "67_main_22p_1200.png")
    win.resize(1440, 1040)
    win.combo_month.setCurrentIndex(9)
    for _ in range(8):
        app.processEvents()
    save(win, "67b_main_oct.png")

    # 员工资料：基本信息 / 借款记录 / 证件照片 三页都拍
    by_name = {w["name"]: w for w in db.get_workers()}
    wd = dialogs.WorkerDialog(db, by_name["张建国"]["id"], win, tab=0)
    wd.show()
    app.processEvents()
    save(wd, "68_worker_profile.png")
    wd.close()

    wl = dialogs.WorkerDialog(db, by_name["曹丽华"]["id"], win, tab=1)
    wl.show()
    app.processEvents()
    save(wl, "68b_worker_loans.png")
    wl.close()

    wi = dialogs.WorkerDialog(db, by_name["张建国"]["id"], win, tab=2)
    wi.show()
    app.processEvents()
    save(wi, "68c_worker_idcard.png")
    wi.close()

    # 工资核算（22 人全表）
    sd = dialogs.SalaryDialog(db, 2026, 10, win)
    sd.show()
    app.processEvents()
    save(sd, "69_salary.png")
    sd.close()

    # 年度结算（农历口径）
    st = dialogs.SettlementDialog(db, 2026, win)
    st.show()
    app.processEvents()
    save(st, "70_settlement.png")
    st.close()

    # 月度明细（双击汇总列出来的那个）
    workers = db.get_workers()
    w0 = workers[0]
    summary = db.month_summary(2026, 10, [w0]).pop()
    md = dialogs.MonthDetailDialog(db, w0, 2026, 10, summary, "days", win)
    md.show()
    app.processEvents()
    save(md, "71_month_detail.png")
    md.close()

    # 批量填充（竖排色块 + 关键字）
    bf = dialogs.BatchFillDialog(db, 6, win)
    bf.show()
    app.processEvents()
    save(bf, "72_batch_fill.png")
    bf.close()

    # 单日考勤弹窗
    ad = dialogs.AttendanceDialog(db, w0, {"date": "2026-11-18", "status": "出勤",
                                          "hours": 0, "note": ""}, win)
    ad.show()
    app.processEvents()
    save(ad, "73_attendance_dialog.png")
    ad.close()

    # 设置页
    se = dialogs.SettingsDialog(db, win)
    se.show()
    app.processEvents()
    save(se, "74_settings.png")
    se.close()

    db.close()


if __name__ == "__main__":
    main()
