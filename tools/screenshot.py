# -*- coding: utf-8 -*-
"""开发用：离屏渲染界面截图，检查排版与配色。运行： python tools/screenshot.py"""

import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Ok)
QMessageBox.critical = staticmethod(lambda *a, **k: QMessageBox.Ok)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

import database as db_mod  # noqa: E402
from theme import build_stylesheet  # noqa: E402
from utils import generate_arrow_icon, qss_url  # noqa: E402
from main_window import MainWindow  # noqa: E402
from dialogs import AttendanceDialog, WorkerDialog, SalaryDialog  # noqa: E402
from login import LoginDialog  # noqa: E402

OUT = os.path.join(ROOT, "tools", "shots")


def main():
    os.makedirs(OUT, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="att_shot_")
    db = db_mod.Database(os.path.join(tmp, "shot.db"))
    wid = db.get_workers()[0]["id"]

    # 造一批考勤数据，方便看颜色
    pattern = ["出勤", "出勤", "出勤", "半天", "出勤", "请假", "雨休",
               "出勤", "班后加班", "缺勤", "出勤", "出勤", "半天", "出勤", "仅加班"]
    for day in range(1, 29):
        st = pattern[(day - 1) % len(pattern)]
        db.save_attendance(wid, "2026-12-%02d" % day, st, 2 if st in ("班后加班", "仅加班") else (1 if day % 5 == 0 else 0), "")
    db.add_loan(wid, {"date": "2026-12-03", "amount": 300, "reason": "家里急用",
                      "deduct_this_month": True, "note": ""})

    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(build_stylesheet(qss_url(generate_arrow_icon())))
    app.setFont(__import__("PySide6.QtGui", fromlist=["QFont"]).QFont("Microsoft YaHei", 10))

    win = MainWindow(db)
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    win.resize(1600, 900)
    win.show()
    app.processEvents()
    win.grab().save(os.path.join(OUT, "01_main.png"))

    worker = win.workers[0]
    d = AttendanceDialog(db, worker, {"date": "2026-12-01", "day": 1, "status": "出勤",
                                      "overtime_hours": 0, "note": ""})
    d.setAttribute(Qt.WA_DontShowOnScreen, True)
    d.show()
    app.processEvents()
    d.grab().save(os.path.join(OUT, "02_attendance.png"))

    d2 = WorkerDialog(db, wid)
    d2.setAttribute(Qt.WA_DontShowOnScreen, True)
    d2.show()
    app.processEvents()
    d2.grab().save(os.path.join(OUT, "03_worker.png"))

    d3 = SalaryDialog(db, 2026, 12)
    d3.setAttribute(Qt.WA_DontShowOnScreen, True)
    d3.show()
    app.processEvents()
    d3.grab().save(os.path.join(OUT, "04_salary.png"))

    lg = LoginDialog(db)
    lg.setAttribute(Qt.WA_DontShowOnScreen, True)
    lg.show()
    app.processEvents()
    lg.grab().save(os.path.join(OUT, "05_login.png"))

    print("截图已保存到：", OUT)
    print(os.listdir(OUT))


if __name__ == "__main__":
    main()
