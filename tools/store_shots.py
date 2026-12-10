# -*- coding: utf-8 -*-
"""
商店截图（开发用，不进安装包）
==============================
用演示库（demo_data/attendance.db）拍出商店展示图，尺寸全部 ≥1366 宽。

商店要求截图宽度至少 1366：主界面在 1440 窗口下本身就有 2160 px，
但弹窗只有 760 宽，所以要分两次跑，弹窗那次把缩放系数调高再截：

    $env:QT_QPA_PLATFORM="windows"; $env:PYTHONPATH="."
    python tools\\store_shots.py main      # 主界面 / 工资 / 结算
    $env:QT_SCALE_FACTOR="2.8"
    python tools\\store_shots.py dialog    # 员工资料 / 月明细 / 考勤转盘 / 批量填充

输出到 store\\截图\\，文件名带序号，直接按顺序传到商店后台。
"""

import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "windows")

from PySide6.QtWidgets import QApplication  # noqa: E402

import database as db_mod  # noqa: E402
import dialogs  # noqa: E402
import theme  # noqa: E402
from main_window import MainWindow  # noqa: E402

OUT = os.path.join(ROOT, "store", "截图")
SRC_DB = os.path.join(ROOT, "demo_data", "attendance.db")
WORK_DB = os.path.join(ROOT, "demo_data", "_store_shot.db")


CANVAS = (1920, 1080)
PAGE_BG = (245, 247, 250)


def compose_16x9(src_path, dst_path, margin=90):
    """把弹窗截图摆到 1920×1080 的浅灰画布中央，加圆角和投影——商店里更好看。"""
    from PIL import Image, ImageDraw, ImageFilter

    im = Image.open(src_path).convert("RGB")
    limit_w, limit_h = CANVAS[0] - margin * 2, CANVAS[1] - margin * 2
    k = min(limit_w / im.width, limit_h / im.height)
    im = im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS)

    canvas = Image.new("RGB", CANVAS, PAGE_BG)
    x = (CANVAS[0] - im.width) // 2
    y = (CANVAS[1] - im.height) // 2

    shadow = Image.new("RGBA", CANVAS, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        [x, y + 10, x + im.width, y + im.height + 10], radius=18, fill=(30, 50, 80, 60))
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    canvas = Image.alpha_composite(canvas.convert("RGBA"), shadow).convert("RGB")

    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, im.width - 1, im.height - 1], radius=16, fill=255)
    canvas.paste(im, (x, y), mask)
    canvas.save(dst_path, "PNG", optimize=True)


def save(widget, name, pad=False):
    """截图前先把窗口撑到 sizeHint 高度：高 DPI 下固定最小高度会把内容压重叠。"""
    hint = widget.sizeHint()
    if hint.height() > widget.height():
        widget.resize(widget.width(), hint.height())
        QApplication.processEvents()
    path = os.path.join(OUT, name)
    widget.grab().save(path)
    if pad:
        raw = path[:-4] + "_raw.png"
        os.replace(path, raw)
        compose_16x9(raw, path)
        os.remove(raw)
    print("saved", name, widget.width(), "x", widget.height())


def shot_main(app, db):
    win = MainWindow(db)
    win.resize(1440, 810)   # 16:9，商店截图不用再裁
    win.show()
    app.processEvents()
    win.spin_year.setValue(2026)
    win.combo_month.setCurrentIndex(10)   # 11 月，整月 30 天，数据最满
    for _ in range(10):
        app.processEvents()
    save(win, "01_主界面.png")

    win.right.verticalScrollBar().setValue(win.right.verticalScrollBar().maximum())
    win.left.verticalScrollBar().setValue(win.left.verticalScrollBar().maximum())
    for _ in range(4):
        app.processEvents()
    save(win, "02_主界面_下半.png")
    win.right.verticalScrollBar().setValue(0)
    win.left.verticalScrollBar().setValue(0)
    for _ in range(4):
        app.processEvents()

    sd = dialogs.SalaryDialog(db, 2026, 10, win)
    sd.show()
    app.processEvents()
    save(sd, "03_工资核算.png", pad=True)
    sd.close()

    st = dialogs.SettlementDialog(db, 2026, win)
    st.show()
    app.processEvents()
    save(st, "04_年度结算.png", pad=True)
    st.close()

    # v1.10：登记发放 + 工资确认单（在 1:1 缩放里拍，弹窗才摆得下整张 A4）
    target = sorted(db.month_summary(2026, 11), key=lambda r: -float(r["total"]))[0]
    pd = dialogs.PaymentDialog(db, target, 2026, 11, win)
    pd.show()
    for _ in range(3):
        app.processEvents()
    save(pd, "10_登记发放.png", pad=True)
    pd.close()

    cd = dialogs.ConfirmSheetDialog(db, target, 2026, 11, win)
    cd.resize(780, 1010)
    cd.show()
    for _ in range(6):
        app.processEvents()
    cd.resize(780, cd.sizeHint().height() + 44)
    for _ in range(3):
        app.processEvents()
    save(cd, "09_工资确认单.png", pad=True)
    cd.close()
    win.close()


def seed_payments(db, year, month):
    """给演示库补几笔发放，让「已发/欠发」「确认单」看起来像真账（只改临时副本）。"""
    sums = {r["worker_id"]: r for r in db.month_summary(year, month)}
    for i, w in enumerate(db.get_workers()):
        r = sums.get(w["id"])
        if not r or float(r["total"] or 0) <= 0:
            continue
        if i % 4 == 3:          # 留几个人完全没发，展示红色欠发
            continue
        ratio = 1.0 if i % 4 == 0 else 0.6
        amount = round(float(r["total"]) * ratio, 2)
        db.add_payment(w["id"], year, month, "%d-%02d-30" % (year, month), amount,
                       "微信" if i % 2 else "现金", "月底结" if ratio == 1.0 else "先给一部分")


def shot_dialog(app, db):
    by_name = {w["name"]: w for w in db.get_workers()}

    wd = dialogs.WorkerDialog(db, by_name["张建国"]["id"], None, tab=0)
    wd.show()
    app.processEvents()
    save(wd, "05_员工资料.png", pad=True)
    wd.close()

    w0 = db.get_workers()[0]
    summary = db.month_summary(2026, 10, [w0]).pop()
    md = dialogs.MonthDetailDialog(db, w0, 2026, 10, summary, "days", None)
    md.show()
    app.processEvents()
    save(md, "06_工资明细.png", pad=True)
    md.close()

    ad = dialogs.AttendanceDialog(db, by_name["曹丽华"],
                                  {"date": "2026-11-18", "status": "半工加班",
                                   "overtime_hours": 3, "note": ""}, None)
    ad.show()
    app.processEvents()
    save(ad, "07_考勤转盘.png", pad=True)
    ad.close()

    bf = dialogs.BatchFillDialog(db, 6, None)
    bf.show()
    app.processEvents()
    save(bf, "08_批量填充.png", pad=True)
    bf.close()




def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "main"
    os.makedirs(OUT, exist_ok=True)
    if os.path.exists(WORK_DB):
        os.remove(WORK_DB)
    shutil.copy2(SRC_DB, WORK_DB)

    app = QApplication(sys.argv[:1])
    from utils import generate_arrow_icon, qss_url
    app.setStyleSheet(theme.build_stylesheet(qss_url(generate_arrow_icon())))
    db = db_mod.Database(WORK_DB)
    seed_payments(db, 2026, 11 if mode == "main" else 10)
    try:
        if mode == "main":
            shot_main(app, db)
        else:
            shot_dialog(app, db)
    finally:
        db.close()
        if os.path.exists(WORK_DB):
            os.remove(WORK_DB)


if __name__ == "__main__":
    main()
