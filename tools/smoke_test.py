# -*- coding: utf-8 -*-
"""
冒烟测试（开发用，不影响打包）
在离屏模式下创建窗口、调用各弹窗、跑一遍考勤/工资/导出/备份，确认不报错。
运行： python tools/smoke_test.py
"""

import os
import sys
import tempfile
import traceback

os.environ.setdefault("QT_QPA_PLATFORM", "windows")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from datetime import date  # noqa: E402

from PySide6.QtCore import Qt, QPoint  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

# 测试环境自动应答消息框，避免阻塞
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Ok)
QMessageBox.critical = staticmethod(lambda *a, **k: QMessageBox.Ok)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

import database as db_mod  # noqa: E402
import excel_export  # noqa: E402
from main_window import MainWindow  # noqa: E402
from dialogs import (  # noqa: E402
    AttendanceDialog, WorkerDialog, LoanDialog, SalaryDialog, SettingsDialog,
)
from login import LoginDialog  # noqa: E402

# 测试时自动应答确认框 / 静默错误框
import dialogs as _dlg_mod  # noqa: E402
import main_window as _mw_mod  # noqa: E402
_dlg_mod.confirm = lambda *a, **k: True
_dlg_mod.error = lambda *a, **k: None
_mw_mod.confirm = lambda *a, **k: True
_mw_mod.error = lambda *a, **k: None


def main():
    tmp = tempfile.mkdtemp(prefix="att_test_")
    db_path = os.path.join(tmp, "attendance.db")
    db = db_mod.Database(db_path)
    if not db.get_workers():      # v1.9.0 起正式版首运是空库，测试自己补几条
        db._seed_demo()
    print("[1] 建库成功：", db_path)

    workers = db.get_workers()
    print("[2] 示例工人：", [w["name"] for w in workers])
    assert len(workers) >= 1

    wid = workers[0]["id"]
    year, month = 2026, 12
    for day, st, h in [(1, "出勤", 0), (2, "出勤", 2), (3, "半天", 0),
                       (4, "请假", 0), (5, "缺勤", 0), (6, "雨休", 0),
                       (7, "仅加班", 3), (8, "班后加班", 2)]:
        db.save_attendance(wid, "%04d-%02d-%02d" % (year, month, day), st, h, "测试备注%d" % day)
    att = db.get_month_attendance(year, month)
    print("[3] 考勤记录数：", len(att))
    assert len(att) == 8

    db.add_loan(wid, {"date": "%04d-%02d-05" % (year, month), "amount": 500,
                      "reason": "家里急用", "deduct_this_month": True, "note": ""})
    db.add_loan(wid, {"date": "%04d-%02d-06" % (year, month), "amount": 200,
                      "reason": "下月扣", "deduct_this_month": False, "note": ""})
    db.save_adjustment(wid, year, month, 100, 50, "高温补贴")
    rows = db.month_summary(year, month)
    r0 = rows[0]
    print("[4] 工资明细：出勤折合 %.1f 天，加班 %g 小时，补贴 %s，扣款 %s，借支 %s，应发 %s" % (
        r0["days"], r0["overtime"], r0["subsidy"], r0["deduction"], r0["loan_deduct"], r0["total"]))
    # 校验公式：3 个整天（出勤 2 + 班后加班 1）+ 0.5 半天 => 3.5 天；加班 2+3+2=7 小时
    assert r0["days"] == 3.5, r0["days"]
    assert r0["overtime"] == 7, r0["overtime"]
    assert r0["ot_after_cnt"] == 1 and r0["ot_only_cnt"] == 1, (r0["ot_after_cnt"], r0["ot_only_cnt"])
    assert r0["loan_deduct"] == 500
    expect = 3 * r0["daily_wage"] + 0.5 * r0["daily_wage"] + 7 * r0["ot_rate"] + 100 - 50 - 500
    assert abs(r0["total"] - expect) < 1e-6, (r0["total"], expect)

    app = QApplication.instance() or QApplication(sys.argv)

    # 登录窗口（v1.5：密码默认清空，任意输入都放行；设了密码才校验）
    login = LoginDialog(db)
    assert db.has_password() is False
    assert db.verify_password("")
    assert db.verify_password("随便写")
    db.set_password("admin123")
    assert db.verify_password("admin123")
    assert not db.verify_password("wrong")
    db.set_password("")          # 还原成“密码为空”
    assert db.verify_password("")
    print("[5] 登录窗口创建正常（密码为空可直登）")

    # 主窗口
    win = MainWindow(db)
    print("[6] 主窗口：%d 行 × %d 列（右侧），左侧 %d 行" % (
        win.right.rowCount(), win.right.columnCount(), win.left.rowCount()))
    assert win.right.columnCount() == 31 + 4
    assert win.left.columnCount() == 2      # v1.5：主表只留 序号 / 姓名
    assert win.right.rowCount() == len(win.workers)

    # 切换月份（走真实信号，验证信号槽没问题）
    win.spin_year.setValue(2026)
    win.combo_month.setCurrentIndex(10)  # 11 月
    assert win.day_count == 30, win.day_count
    assert win.right.columnCount() == 30 + 4, win.right.columnCount()
    print("[7] 切换月份正常（11 月 30 天）")
    win._goto_current_month()   # 回到真实当月
    assert win.day_count == db_mod.days_in_month(date.today().year, date.today().month)
    win.combo_month.setCurrentIndex(11)  # 12 月，后面测试用
    assert win.day_count == 31

    # 搜索筛选（走 textChanged 信号）
    total_rows = win.right.rowCount()
    win.edit_search.setText("张")
    assert win.right.rowCount() <= total_rows
    filtered = win.right.rowCount()
    win.edit_search.clear()
    assert win.right.rowCount() == total_rows
    print("[8] 搜索筛选正常（筛选后 %d 行 / 共 %d 行）" % (filtered, total_rows))

    # 冻结列滚动同步
    for i in range(25):
        db.add_worker({"name": "测试工%02d" % i, "job": "绿化工", "team": "三班",
                       "daily_wage": 180, "overtime_rate": 0})
    win.edit_search.clear()
    win.reload_table()
    win.resize(1400, 700)
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    win.show()
    app.processEvents()
    win.right.verticalScrollBar().setValue(10)
    app.processEvents()
    assert win.left.verticalScrollBar().value() == 10, win.left.verticalScrollBar().value()
    win.right.verticalScrollBar().setValue(0)
    app.processEvents()
    print("[9] 左侧冻结列与右侧同步滚动正常（%d 行）" % win.right.rowCount())

    # 各弹窗构造
    worker = win.workers[0]
    d1 = AttendanceDialog(db, worker, {
        "date": "2026-12-01", "day": 1, "status": "出勤", "overtime_hours": 0, "note": ""})
    d1._on_save()
    print("[9.1] 考勤弹窗回传：", d1.result_data)

    d2 = WorkerDialog(db, worker["id"])
    assert d2.table_loans.rowCount() == 2
    print("[10] 员工资料弹窗，借款 %d 条" % d2.table_loans.rowCount())

    d3 = LoanDialog(None, None, worker["name"])
    d3.spin_amount.setValue(300)
    print("[11] 借款弹窗正常")

    d4 = SalaryDialog(db, year, month)
    rows = db.month_summary(year, month)
    assert d4.table.rowCount() == len(rows), (d4.table.rowCount(), len(rows))
    # v1.6.2：补贴/扣款/应发都在表里直接改，改完即时落库（没有保存按钮、没有「手动调整」列）
    assert "手动调整" not in d4.COLS
    d4.table.item(0, d4.COL_SUBSIDY).setText("88")
    d4.table.item(0, d4.COL_TOTAL).setText("999.00")
    d4b = SalaryDialog(db, year, month)
    assert d4b.table.item(0, d4b.COL_TOTAL).text() == "999.00", "应发手改没自动保存"
    print("[12] 工资弹窗正常（应发可手改 + 自动保存），合计：", d4b.lbl_total.text())

    d5 = SettingsDialog(db)
    assert d5.table_status.rowCount() >= 8
    print("[13] 设置弹窗正常，状态数：", d5.table_status.rowCount())

    # 状态改名 + 改颜色（改名后已有考勤记录要跟着变）
    for r in range(d5.table_status.rowCount()):
        if d5.table_status.item(r, 0).text() == "半天":
            d5.table_status.item(r, 0).setText("半班")
            d5.table_status.item(r, 1).setText("#D0F0C0")
            break
    d5._save()
    assert "半班" in db.status_map() and "半天" not in db.status_map(), db.status_map()
    assert db.status_map()["半班"] == "#D0F0C0"
    renamed = [v["status"] for v in db.get_month_attendance(year, month).values()]
    assert "半班" in renamed and "半天" not in renamed
    print("[13.1] 状态改名 / 改色已同步到历史考勤")

    # 导出 Excel
    x1 = os.path.join(tmp, "attendance.xlsx")
    x2 = os.path.join(tmp, "salary.xlsx")
    excel_export.export_attendance(db, year, month, x1)
    excel_export.export_salary(db, year, month, x2)
    assert os.path.getsize(x1) > 3000 and os.path.getsize(x2) > 3000
    print("[14] Excel 导出成功：%d / %d 字节" % (os.path.getsize(x1), os.path.getsize(x2)))

    # 备份 + 恢复
    bak = db.backup()
    print("[15] 数据库备份：", bak)
    assert os.path.exists(bak)
    assert len(db.list_backups()) >= 1

    # 关闭重开数据仍在
    db.close()
    db2 = db_mod.Database(db_path)
    assert len(db2.get_month_attendance(year, month)) == 8
    print("[16] 关闭重开数据仍在")

    # 入职日期：入职前的月份整行不出现，入职当月只从入职那天开始算
    db2.close()
    db3 = db_mod.Database(db_path)
    wid = db3.get_workers()[0]["id"]
    w = db3.get_worker(wid)
    db3.update_worker(wid, {**w, "hire_date": "%04d-%02d-10" % (year, month)})
    assert db3.hire_day_in_month(db3.get_worker(wid), year, month) == 10
    next_month = month % 12 + 1
    next_year = year + (1 if month == 12 else 0)
    assert wid in [x["id"] for x in db3.workers_for_month(year, month)]
    assert wid in [x["id"] for x in db3.workers_for_month(next_year, next_month)]
    # 未来才入职的人，本月名单里不应该有
    future = db3.add_worker({"name": "临时未来工", "hire_date": "%04d-01-05" % (year + 1)})
    assert future not in [x["id"] for x in db3.workers_for_month(year, month)]
    assert db3.month_summary(year, month, [db3.get_worker(future)])[0]["days"] == 0
    print("[17] 入职日期筛选正常（入职当月 10 号起算，入职前的月份不显示）")

    # 年度结算：标记 -> 读到 -> 取消
    db3.save_settlement(wid, year, month, 1234.5)
    got = db3.settlement_map(year).get((wid, month))
    assert got is not None and abs(float(got["amount"]) - 1234.5) < 0.01
    rows = db3.year_settlement_rows(year)
    assert rows and rows[0]["month"] >= 1
    db3.delete_settlement(wid, year, month)
    assert db3.settlement_map(year).get((wid, month)) is None
    print("[18] 年度结算：标记 / 读取 / 取消 正常（全年明细 %d 行）" % len(rows))

    # v1.5.9：年度额度手调（存绝对值 -> 读到 -> 清回按考勤算）
    db3.set_year_total(wid, year, 10000.0, "一口价")
    man = db3.get_year_total(wid, year)
    assert man is not None and abs(float(man["total"]) - 10000.0) < 0.01
    assert db3.year_total_map(year).get(wid) is not None
    db3.clear_year_total(wid, year)
    assert db3.get_year_total(wid, year) is None
    print("[19] 年度额度手调：设置 / 读取 / 恢复 正常")

    # v1.6.0：身份证照片存取（造一张 1×1 的小图当素材）
    import struct, zlib
    def _tiny_png(path):
        raw = b"\x00\xff\xff\xff"
        def chunk(tag, data):
            c = struct.pack(">I", len(data)) + tag + data
            return c + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
        png = (b"\x89PNG\r\n\x1a\n"
               + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
        with open(path, "wb") as f:
            f.write(png)
    tmp_png = os.path.join(tempfile.gettempdir(), "smoke_idcard.png")
    _tiny_png(tmp_png)
    name = db3.save_idcard(wid, "front", tmp_png)
    db3.conn.commit()
    assert db3.get_worker(wid)["id_card_front"] == name
    assert db3.idcard_abs(name)
    db3.remove_idcard(wid, "front")
    assert not db3.get_worker(wid)["id_card_front"]
    assert db3.idcard_abs(name) == ""
    print("[20] 身份证照片：上传 / 路径 / 删除 正常")
    db3.delete_worker(future)
    db3.close()

    # [21] v1.8.12：状态转盘——拖动会转、点一下能选中、半工加班按半个工算
    db4 = db_mod.Database(os.path.join(tempfile.gettempdir(), "smoke_wheel.db"))
    w4 = db4.get_workers()[0]
    dlg4 = AttendanceDialog(db4, w4, {"date": "2026-11-18", "status": "出勤",
                                     "overtime_hours": 0, "note": ""})
    dlg4.show()
    QTest.qWait(30)
    wheel = dlg4.wheel
    assert "未录" not in [it[0] for it in wheel.items], [it[0] for it in wheel.items]
    assert "半工加班" in [it[0] for it in wheel.items]
    a0 = wheel.angle
    # 在圆心右侧按住后往上拖，模拟"转一圈"
    c = wheel.rect().center()
    QTest.mousePress(wheel, Qt.LeftButton, Qt.NoModifier, c + QPoint(120, 0))
    for k in range(1, 7):
        QTest.mouseMove(wheel, c + QPoint(120 - k * 12, -k * 14))
    QTest.mouseRelease(wheel, Qt.LeftButton, Qt.NoModifier, c + QPoint(48, -84))
    assert abs(wheel.angle - a0) > 5, (a0, wheel.angle)
    wheel._select("半工加班")
    for _ in range(60):          # 等自转动画停稳（选中的那格转到顶上）
        QTest.qWait(16)
        if wheel._target is None:
            break
    assert wheel.current_name() == "半工加班"
    # v1.8.13：转盘是扁椭圆，选中的那格转到了顶上（聚焦系数 1），远的虚化
    assert wheel._ry() < wheel._rx() * 0.9, (wheel._rx(), wheel._ry())
    i0 = [it[0] for it in wheel.items].index("半工加班")
    assert wheel._focus(i0) > 0.95, wheel._focus(i0)
    # 咔哒声：合成出来的 wav 有内容，播放不抛异常
    assert len(_dlg_mod._tick_wav()) > 500
    _dlg_mod.play_tick("tick", gap=0)
    dlg4.spin_hours.setValue(3)
    data = dlg4._on_save() or dlg4.result_data
    assert dlg4.result_data["status"] == "半工加班"
    assert dlg4.result_data["overtime_hours"] == 3
    dlg4.close()
    # 半个工 + 3 小时：0.5×日工资 + 3×单价
    db4.save_attendance(w4["id"], "2026-11-18", "半工加班", 3, "")
    db4.conn.commit()
    row = db4.month_summary(2026, 11, [w4]).pop()
    assert row["half_days"] == 1 and row["ot_half_cnt"] == 1, row
    expect = 0.5 * float(w4["daily_wage"]) + 3 * float(w4["overtime_rate"])
    assert abs(row["base_pay"] + row["ot_pay"] - expect) < 0.01, (row, expect)
    print("[21] 状态转盘：拖动旋转 / 点击选中 / 半工加班按半个工算 正常")
    db4.close()

    print("\n全部冒烟测试通过 ✔")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)


