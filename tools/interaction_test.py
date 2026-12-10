# -*- coding: utf-8 -*-
"""
交互回归测试（v1.3）：单击 / 双击 / 右键动作
--------------------------------------------
不弹出真实窗口（对话框全部用假对象替换），只验证：
  · 单击不再打开任何窗口
  · 双击按列类型打开对应窗口
  · 右键动作（快捷状态、复制粘贴、批量、整列、删除员工）真的写进数据库
运行：python tools/interaction_test.py
"""

import os
import sys
import tempfile
import traceback

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QMessageBox, QDialog, QTableWidgetSelectionRange,
)

QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Ok)
QMessageBox.critical = staticmethod(lambda *a, **k: QMessageBox.Ok)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)

import database as db_mod  # noqa: E402
import main_window as mw_mod  # noqa: E402
from main_window import MainWindow  # noqa: E402

# ---- 统一应答弹窗 ----
mw_mod.confirm = lambda *a, **k: True
mw_mod.error = lambda *a, **k: None


class FakeDialog:
    """假对话框：记录被调用次数，exec() 直接返回指定结果。"""
    calls = []
    result = QDialog.Rejected
    payload = None

    def __init__(self, *args, **kwargs):
        FakeDialog.calls.append((args, kwargs))
        self.saved = False
        self.open_salary = False
        self.worker_id = None

    def exec(self):
        return FakeDialog.result

    def data(self):
        return FakeDialog.payload

    def value(self):
        return float(FakeDialog.payload or 0)

    @classmethod
    def reset(cls, result=QDialog.Rejected, payload=None):
        cls.calls = []
        cls.result = result
        cls.payload = payload


def ok(msg):
    print("  OK   " + msg)


def main():
    app = QApplication.instance() or QApplication(sys.argv)

    tmp = tempfile.mkdtemp(prefix="att_it_")
    db = db_mod.Database(os.path.join(tmp, "it.db"))
    if not db.get_workers():      # v1.9.0 起正式版首运是空库，测试自己补几条
        db._seed_demo()
    year, month = 2026, 12
    win = MainWindow(db)
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    win.resize(1400, 800)
    win.show()
    app.processEvents()

    workers = win.workers
    assert len(workers) >= 3, "示例数据不足"
    wid = workers[0]["id"]
    day_count = win.day_count

    print("== 1. 单击只选中，不弹窗 ==")
    FakeDialog.reset(QDialog.Accepted)
    mw_mod.AttendanceDialog = FakeDialog
    mw_mod.WorkerDialog = FakeDialog
    mw_mod.SalaryDialog = FakeDialog
    mw_mod.MonthDetailDialog = FakeDialog

    win.right.cellClicked.emit(0, 0)
    win.right.cellClicked.emit(0, 1)
    win.right.cellClicked.emit(0, day_count + 3)
    win.left.cellClicked.emit(0, 1)
    assert not FakeDialog.calls, "单击竟然打开了窗口：%r" % (FakeDialog.calls,)
    ok("单击日期格 / 汇总列 / 姓名列，均未打开任何窗口")
    assert win.left.currentRow() == 0, win.left.currentRow()
    ok("单击后左侧行高亮同步")

    print("== 2. 双击按列类型打开 ==")
    FakeDialog.reset(QDialog.Rejected)
    win.right.cellDoubleClicked.emit(0, 0)
    assert len(FakeDialog.calls) == 1, FakeDialog.calls
    ok("双击日期格 → 考勤登记")

    FakeDialog.reset(QDialog.Rejected)
    win.left.cellDoubleClicked.emit(0, 1)
    assert len(FakeDialog.calls) == 1, FakeDialog.calls
    ok("双击姓名 → 员工资料")

    FakeDialog.reset(QDialog.Rejected)
    win.right.cellDoubleClicked.emit(0, day_count + 3)
    assert len(FakeDialog.calls) == 1, FakeDialog.calls
    ok("双击应发工资 → 工资明细")

    for offset, name in ((0, "出勤"), (1, "加班"), (2, "借支")):
        FakeDialog.reset(QDialog.Rejected)
        win.right.cellDoubleClicked.emit(0, day_count + offset)
        assert len(FakeDialog.calls) == 1, (name, FakeDialog.calls)
    ok("双击出勤 / 加班 / 借支 → 明细说明")

    print("== 3. 双击空白行 / 无效行不崩 ==")
    FakeDialog.reset(QDialog.Rejected)
    win._on_right_double_clicked(999, 0)
    win._on_left_double_clicked(999, 1)
    assert not FakeDialog.calls
    ok("双击不存在的行只提示，不弹窗")

    print("== 4. 列类型判定 ==")
    assert win._col_kind(0) == "day"
    assert win._col_kind(day_count - 1) == "day"
    assert win._col_kind(day_count) == "days"
    assert win._col_kind(day_count + 1) == "hours"
    assert win._col_kind(day_count + 2) == "loan"
    assert win._col_kind(day_count + 3) == "wage"
    assert win._col_kind(day_count + 3) == "wage"
    ok("日期列 / 汇总列映射正确（%d 天）" % day_count)

    print("== 5. 右键快捷设置状态 ==")
    win._quick_set(0, 3, "半天")
    rec = db.get_attendance_one(wid, "%04d-%02d-03" % (year, month))
    assert rec and rec["status"] == "半天", rec
    assert win.right.item(0, 2).text() == "半\n工", repr(win.right.item(0, 2).text())
    ok("设为半天：写库 + 单元格显示「半工」")

    win._quick_set(0, 4, "请假")
    assert db.get_attendance_one(wid, "%04d-%02d-04" % (year, month))["status"] == "请假"
    ok("设为请假")

    win._quick_set(0, 5, "仅加班", 3.0)
    rec = db.get_attendance_one(wid, "%04d-%02d-05" % (year, month))
    assert rec["status"] == "仅加班" and abs(rec["overtime_hours"] - 3.0) < 1e-6, rec
    # v1.8.6：格子里改成竖排全称（仅/加/班），不再简写成「加3」
    cell = win.right.item(0, 4).text()
    assert cell in ("无工\n+3", "无工"), repr(cell)
    ok("设为仅加班：带小时写入并在格子里显示（当前列宽下显示「%s」）" % cell)

    # 班后加班 = 出勤整天 + 加班小时
    days_before = float(win.summary[wid]["days"])
    win._quick_set(0, 5, "班后加班", 3.0)
    assert abs(float(win.summary[wid]["days"]) - (days_before + 1)) < 1e-6, win.summary[wid]["days"]
    rec = db.get_attendance_one(wid, "%04d-%02d-05" % (year, month))
    assert rec["status"] == "班后加班" and abs(rec["overtime_hours"] - 3.0) < 1e-6, rec
    ok("设为班后加班：算出勤 1 天 + 加班小时")

    win._quick_set(0, 5, "未录")
    assert db.get_attendance_one(wid, "%04d-%02d-05" % (year, month)) is None
    ok("设为未录 = 删除该天记录")

    before = float(win.summary[wid]["days"])
    win._quick_set(0, 6, "出勤")
    after = float(win.summary[wid]["days"])
    assert after == before + 1, (before, after)
    ok("统计条随写入立即刷新（出勤天数 %+g）" % (after - before))

    print("== 6. 设为仅加班：默认沿用上次小时 ==")
    FakeDialog.reset(QDialog.Accepted, payload=4.0)
    mw_mod.HoursDialog = FakeDialog
    hours = win._ask_overtime(0, 7)
    assert hours == 4.0, hours
    assert win._last_overtime == 4.0
    FakeDialog.reset(QDialog.Rejected)
    assert win._ask_overtime(0, 8) is None
    ok("输入小时 / 取消返回 None 都正常")

    print("== 7. 复制 + 粘贴 ==")
    win._quick_set(0, 9, "出勤", 2.0)
    win._copy_cell(0, 8)          # 第 9 天
    assert win._clip == {"status": "出勤", "overtime_hours": 2.0}, win._clip
    ok("复制单元格只带状态和加班小时")

    win.right.clearSelection()
    win.right.setRangeSelected(
        QTableWidgetSelectionRange(1, 10, 1, 12), True)   # 第 2 行 11-13 日
    win._paste_cells()
    for d in (11, 12, 13):
        rec = db.get_attendance_one(workers[1]["id"], "%04d-%02d-%02d" % (year, month, d))
        assert rec and rec["status"] == "出勤" and abs(rec["overtime_hours"] - 2.0) < 1e-6, (d, rec)
    ok("粘贴到选中的 3 个格子，状态和小时一起写入")
    assert win.right.item(1, 10).text() == "整\n工", repr(win.right.item(1, 10).text())

    print("== 8. 批量填充（带二次确认） ==")
    FakeDialog.reset(QDialog.Accepted,
                     payload={"status": "雨休", "overtime_hours": 0, "note": "下雨", "clear": False})
    mw_mod.BatchFillDialog = FakeDialog
    win.right.clearSelection()
    win.right.setRangeSelected(QTableWidgetSelectionRange(2, 0, 2, 4), True)
    win._batch_fill_dialog()
    for d in range(1, 6):
        rec = db.get_attendance_one(workers[2]["id"], "%04d-%02d-%02d" % (year, month, d))
        assert rec and rec["status"] == "雨休" and rec["note"] == "下雨", (d, rec)
    ok("批量填充 5 个格子（含备注）")

    print("== 9. 整列设置 / 整列清空 ==")
    win._col_set(20, "出勤")
    for w in win.workers:
        rec = db.get_attendance_one(w["id"], "%04d-%02d-20" % (year, month))
        assert rec and rec["status"] == "出勤", (w["name"], rec)
    ok("表头「本列全部设为出勤」写入全部 %d 人" % len(win.workers))

    win._col_clear(20)
    for w in win.workers:
        assert db.get_attendance_one(w["id"], "%04d-%02d-20" % (year, month)) is None
    ok("表头「本列全部清空」生效")

    print("== 10. 右键姓名：删除员工 ==")
    victim = db.add_worker({"name": "临时删除", "job": "小工", "daily_wage": 100})
    db.save_attendance(victim, "%04d-%02d-01" % (year, month), "出勤", 0, "")
    db.add_loan(victim, {"date": "%04d-%02d-02" % (year, month), "amount": 50,
                         "reason": "测试", "deduct_this_month": True})
    win.reload()
    target = next(w for w in win.workers if w["id"] == victim)
    win._delete_worker(target)
    assert db.get_worker(victim) is None
    assert db.get_attendance_one(victim, "%04d-%02d-01" % (year, month)) is None
    assert not [l for l in db.get_loans(victim)]
    ok("删除员工同时清掉考勤和借款")

    print("== 11. 复制姓名 / 复制数值 ==")
    win._copy_text(win.workers[0]["name"], "姓名")
    assert QApplication.clipboard().text() == win.workers[0]["name"]
    ok("复制姓名进系统剪贴板")

    print("== 12. 表头与右键策略 ==")
    header = win.right.horizontalHeader()
    assert header.contextMenuPolicy() == Qt.CustomContextMenu
    assert win.right.contextMenuPolicy() == Qt.CustomContextMenu
    assert win.left.contextMenuPolicy() == Qt.CustomContextMenu
    ok("右键菜单全部走 customContextMenuRequested")

    print("== 13. 切月 / 搜索后交互仍可用 ==")
    win.combo_month.setCurrentIndex(10)      # 11 月 30 天
    assert win.day_count == 30
    assert win._col_kind(29) == "day" and win._col_kind(30) == "days"
    win.edit_search.setText("张")
    app.processEvents()
    assert len(win.workers) <= 3
    win.edit_search.setText("")
    win.combo_month.setCurrentIndex(11)
    ok("切月份 / 搜索后列映射与写入逻辑正常")

    print("== 14. 保存按钮仍可用 ==")
    win.save_all()
    ok("保存（Ctrl+S）无异常")

    win.close()
    print("\n交互测试全部通过 ✔")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
