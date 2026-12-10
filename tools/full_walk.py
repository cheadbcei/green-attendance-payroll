# -*- coding: utf-8 -*-
"""
全功能走查（开发用）：拿一整套演示数据，把界面上每个功能都点一遍
================================================================
跑法（项目根目录）：
    $env:PYTHONPATH="."
    & "C:\Program Files\Python311\python.exe" tools\full_walk.py

做的事：
1. 建临时库 → tools/demo_seed.py 灌 14 人 / 12 个月考勤 / 借款 / 补贴 / 已结算；
2. 登录、切月切年、搜索筛选、点选/双击/右键；
3. 考勤（登记 / 清空 / 批量 / 加班小时 / 复制粘贴）；
4. 员工（新增 / 编辑 / 借支页 / 身份证页 / 设离职日 / 撤销离职 / 删除）；
5. 工资（改补贴扣款应发 / 筛选 / 只看没记 / 导出 / 本月明细）；
6. 年度结算（农历·公历 / 筛选 / 结清 / 取消 / 选月标记 / 额度手调 / 导出）；
7. 设置（四主题 / 密码 / 自定义状态 / 备份 / 恢复）；
8. 主表导出、打印口径、点空白取消高亮、今天列无杂色（像素采样）。
每步打印 OK/FAIL，最后汇总；截图落在 tools/shots/full_*.png。
"""

import os
import re
import sys
import tempfile
import traceback
from datetime import date

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtCore import Qt, QPoint, QEvent  # noqa: E402
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QMessageBox, QDialog, QFileDialog, QInputDialog, QMenu,
)

# ---- 自动应答，避免弹窗卡住 ----
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Ok)
QMessageBox.critical = staticmethod(lambda *a, **k: QMessageBox.Ok)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QDialog.exec = lambda self, *a, **k: QDialog.Rejected
# 右键菜单是 Menu.pick() 里 exec() 阻塞式的，测试里不真弹（菜单已构建出来即可断言）
QInputDialog.getDouble = staticmethod(lambda *a, **k: (0.0, True))
QInputDialog.getText = staticmethod(lambda *a, **k: ("", True))
QInputDialog.getInt = staticmethod(lambda *a, **k: (0, True))

import database as db_mod  # noqa: E402
import context_menu as cm  # noqa: E402
cm.ContextMenu.exec = lambda self, *a, **k: None   # 不真弹菜单，避免阻塞
import excel_export  # noqa: E402
import theme as th  # noqa: E402
from theme import build_stylesheet  # noqa: E402
from utils import generate_arrow_icon, qss_url  # noqa: E402

th.apply_theme("classic")

import dialogs as dlg_mod  # noqa: E402
import main_window as mw_mod  # noqa: E402
dlg_mod.confirm = lambda *a, **k: True
dlg_mod.error = lambda *a, **k: None
mw_mod.confirm = lambda *a, **k: True
mw_mod.error = lambda *a, **k: None

from dialogs import (  # noqa: E402
    WorkerDialog, AttendanceDialog, SalaryDialog, SettingsDialog,
    PaymentDialog, ConfirmSheetDialog,
    SettlementDialog, GuideDialog, BatchFillDialog, HoursDialog,
    MonthDetailDialog, LoanDialog,
)
from main_window import MainWindow  # noqa: E402
from login import LoginDialog  # noqa: E402
import demo_seed  # noqa: E402

SHOTS = os.path.join(ROOT, "tools", "shots")
os.makedirs(SHOTS, exist_ok=True)

ok_count = 0
fails = []


def step(name, fn):
    global ok_count
    try:
        fn()
        ok_count += 1
        print("  OK   %s" % name)
    except Exception:
        print("  FAIL %s" % name)
        fails.append((name, traceback.format_exc()))
        traceback.print_exc()


def shot(widget, name):
    widget.grab().save(os.path.join(SHOTS, name))


def main():
    global ok_count
    app = QApplication.instance() or QApplication(sys.argv)
    th.apply_theme_to_app(app, "classic", qss_url(generate_arrow_icon()))

    tmp = tempfile.mkdtemp(prefix="att_full_")
    db_path = os.path.join(tmp, "demo.db")
    info = demo_seed.build(db_path, 2026)
    db = db_mod.Database(db_path)
    year, month, today = 2026, 12, date.today()
    print("演示库：%s" % info)

    # ================= 登录 =================
    print("\n== 1. 登录 / 密码 ==")
    step("登录窗能建", lambda: LoginDialog(db))
    step("默认密码 admin123 可登录", lambda: (_ for _ in ()).throw(AssertionError())
         if not db.verify_password("admin123") else None)

    def pwd_flow():
        db.set_password("abc888")
        assert db.verify_password("abc888") and not db.verify_password("admin123")
        db.set_password("")
        assert db.verify_password("随便")            # 清空后不再拦
    step("改密码 / 清空密码", pwd_flow)

    # ================= 主界面 =================
    print("\n== 2. 主界面 ==")
    win = MainWindow(db)
    win.resize(1500, 900)
    win.show()
    QTest.qWait(700)

    names = [w["name"] for w in win.workers]
    print("  12 月表里 %d 人：%s" % (len(names), "、".join(names)))

    def order_ok():
        win._set_month(2026, 6)
        QTest.qWait(150)
        ns = [w["name"] for w in win.workers]
        left = [w["name"] for w in win.workers if w["status"] == "离职"]
        assert left and ns[-len(left):] == left, "离职的没排到最后：%s" % ns[-len(left):]
        win._set_month(2026, 12)
        QTest.qWait(150)
        allw = db.get_workers()
        expect = [w for w in allw
                  if (not w.get("hire_date") or w["hire_date"] <= "2026-12-31")
                  and (not w.get("leave_date") or w["leave_date"] >= "2026-12-01")]
        assert len(win.workers) == len(expect), "12 月应在岗 %d 人，实际 %d" % (
            len(expect), len(win.workers))
    step("离职人员排在最后", order_ok)

    def hire_gap():
        win._set_month(2026, 11)
        QTest.qWait(120)
        ns = [w["name"] for w in win.workers]
        assert "卫小东" not in ns, "11 月不该出现 12 月才入职的人"
        win._set_month(2026, 12)
        QTest.qWait(120)
        assert "卫小东" in [w["name"] for w in win.workers], "12 月应该有卫小东"
    step("没入职的人不出现", hire_gap)

    def month_nav():
        win._shift_month(-1)
        assert (win.year, win.month) == (2026, 11)
        win._shift_month(1)
        assert (win.year, win.month) == (2026, 12)
        win.spin_year.setValue(2027)
        QTest.qWait(80)
        win.spin_year.setValue(2026)
        QTest.qWait(80)
        win._goto_current_month()
    step("月份箭头 / 年份切换 / 回到本月", month_nav)

    def search_team():
        win.edit_search.setText("建国")
        QTest.qWait(120)
        assert win.workers and all("建国" in w["name"] for w in win.workers), "搜索不对"
        win.edit_search.setText("")
        QTest.qWait(120)
        idx = win.combo_team.findText("二班")
        win.combo_team.setCurrentIndex(idx)
        QTest.qWait(120)
        assert all(w["team"] == "二班" for w in win.workers), "班组筛选不对"
        win.combo_team.setCurrentIndex(0)
        QTest.qWait(120)
    step("搜索 / 班组筛选", search_team)

    def stats():
        assert win.card_person.lbl_value.text().endswith("人")
        assert re.match(r"^[\d,]+\.?\d* 天$", win.card_days.lbl_value.text()), \
            "出勤合计格式不对：%s" % win.card_days.lbl_value.text()
    step("统计卡有数", stats)

    # ================= 点击 / 右键 =================
    print("\n== 3. 点选 / 双击 / 右键 ==")
    step("点序号列", lambda: win._on_left_clicked(0, 0))
    step("点姓名列", lambda: win._on_left_clicked(0, 1))
    step("点日期格 1 号", lambda: win._on_right_clicked(0, 0))
    step("点应发列", lambda: win._on_right_clicked(0, win.day_count + 3))
    step("点应发列尾", lambda: win._on_right_clicked(0, win.day_count + 3))

    def menus():
        win.right.setCurrentCell(0, 5)
        win._show_right_menu(win.right.visualRect(win.right.model().index(0, 5)).center())
        win._show_header_menu(QPoint(10, 10))
        win.left.setCurrentCell(0, 1)
        win._show_left_menu(win.left.visualRect(win.left.model().index(0, 1)).center())
    step("三类右键菜单能弹出", menus)

    # ================= 考勤 =================
    print("\n== 4. 考勤登记 ==")

    def att_save():
        w = win.workers[0]
        d = AttendanceDialog(db, w, {"date": "2026-12-09", "day": 9, "status": "出勤",
                                     "overtime_hours": 0, "note": ""})
        d._on_save()
        assert d.result_data["status"] == "出勤", d.result_data
        win._save_cell(w, 9, d.result_data["status"], 0, "")
        assert db.get_attendance_one(w["id"], "2026-12-09")["status"] == "出勤"
    step("登记一天考勤", att_save)

    def att_ot():
        w = win.workers[0]
        d = AttendanceDialog(db, w, {"date": "2026-12-10", "day": 10, "status": "出勤",
                                     "overtime_hours": 0, "note": ""})
        d.group.button(0) if False else None
        d._on_save()
        win.open_attendance(0, 9)        # 走主界面入口
    step("从主界面打开考勤", att_ot)

    def att_clear():
        w = win.workers[0]
        d = AttendanceDialog(db, w, {"date": "2026-12-10", "day": 10, "status": "出勤",
                                     "overtime_hours": 0, "note": ""})
        d._on_clear()
        win._save_cell(w, 10, "未录", 0, "")
        assert db.get_attendance_one(w["id"], "2026-12-10") is None
    step("清空某天", att_clear)

    def batch():
        d = BatchFillDialog(db, 5, win)
        assert d.count == 5
    step("批量填充弹窗", batch)

    def hours():
        d = HoursDialog(2.0, "设为班后加班", "", win)
        assert d.spin.value() == 2.0
    step("加班小时弹窗", hours)

    def clip():
        win._quick_set(0, 2, "班后加班", 3.0)
        win._copy_cell(0, 1)
        from PySide6.QtWidgets import QTableWidgetSelectionRange
        win.right.clearSelection()
        win.right.setRangeSelected(QTableWidgetSelectionRange(1, 1, 1, 2), True)
        win._paste_cells()
        rec = db.get_attendance_one(win.workers[1]["id"], "2026-12-02")
        assert rec and rec["status"] == "班后加班", "复制粘贴没生效"
    step("复制 / 粘贴一格", clip)

    def bulk_select():
        from PySide6.QtWidgets import QTableWidgetSelectionRange
        win.right.clearSelection()
        win.right.setRangeSelected(QTableWidgetSelectionRange(0, 2, 1, 5), True)
        cells = win._selected_day_cells()
        assert len(cells) == 8, "拖选识别到的格子数不对：%d" % len(cells)

        class FakeBatch:
            def __init__(self, *a, **k):
                pass

            def exec(self):
                return QDialog.Accepted

            def data(self):
                return {"status": "雨休", "overtime_hours": 0, "note": "", "clear": False}
        old = mw_mod.BatchFillDialog
        mw_mod.BatchFillDialog = FakeBatch
        try:
            win._batch_fill_dialog()
        finally:
            mw_mod.BatchFillDialog = old
        rec = db.get_attendance_one(win.workers[1]["id"], "2026-12-03")
        assert rec and rec["status"] == "雨休", "批量填充没落库"
    step("拖选一片批量改", bulk_select)

    # ================= 员工资料 =================
    print("\n== 5. 员工资料 ==")
    step("打开已有员工（含借支页）", lambda: WorkerDialog(db, win.workers[0]["id"]))
    step("切到借支页", lambda: WorkerDialog(db, win.workers[0]["id"], tab=1))

    def new_worker():
        d = WorkerDialog(db, None)
        d.edit_name.setText("全走查")
        d.edit_job.setText("小工")
        d.edit_team.setText("三班")
        d.spin_wage.setValue(210)
        d._save()
        assert d.worker_id and db.get_worker(d.worker_id)
    step("新增员工", new_worker)

    def edit_worker():
        wid = win.workers[0]["id"]
        d = WorkerDialog(db, wid)
        d.edit_note.setText("走查改过备注")
        d._save()
        assert db.get_worker(wid)["note"] == "走查改过备注"
    step("编辑员工", edit_worker)

    def loan_page():
        d = WorkerDialog(db, win.workers[0]["id"], tab=1)
        before = len(db.get_loans(win.workers[0]["id"]))
        d._add_loan()          # LoanDialog.exec 被拦 → 不加；只是不能崩
        assert len(db.get_loans(win.workers[0]["id"])) == before
    step("借支页能开", loan_page)

    def leave_flow():
        wid = db.add_worker({"name": "待离职", "daily_wage": 200, "hire_date": "2026-10-01",
                             "team": "一班", "job": "小工"})
        db.set_leave_date(wid, "2026-11-30")
        assert db.leave_date_of(db.get_worker(wid)) == date(2026, 11, 30)
        db.clear_leave_date(wid)
        assert db.leave_date_of(db.get_worker(wid)) is None
        db.delete_worker(wid)
    step("设离职日 / 撤销离职", leave_flow)

    def del_worker():
        wid = db.add_worker({"name": "待删除", "daily_wage": 200, "hire_date": "2026-01-01"})
        d = WorkerDialog(db, wid)
        d._del_worker()
        assert db.get_worker(wid) is None
    step("删除员工", del_worker)

    # ================= 工资 =================
    print("\n== 6. 工资核算 / 本月明细 ==")
    win._set_month(year, month)
    QTest.qWait(150)

    def salary_open():
        d = SalaryDialog(db, year, month, win)
        d.resize(1200, 700)
        d.show()
        QTest.qWait(400)
        assert d.table.rowCount() >= 10, "工资明细行数不对：%d" % d.table.rowCount()
        shot(d, "full_salary.png")
        d.close()
    step("工资明细打开 + 截图", salary_open)

    def salary_edit():
        d = SalaryDialog(db, year, month, win)
        r = next(i for i, x in enumerate(d.rows) if x["name"] == "张建国")
        w = db.get_worker(d.rows[r]["worker_id"])
        d.table.item(r, d.COL_SUBSIDY).setText("300")
        d.table.item(r, d.COL_DEDUCT).setText("50")
        d.table.item(r, d.COL_TOTAL).setText("9999")
        d._save_row(r)
        adj = db.get_adjustment(w["id"], year, month)
        assert abs(adj["subsidy"] - 300) < 1e-6 and abs(adj["deduction"] - 50) < 1e-6, adj
        s = db.month_summary(year, month, [db.get_worker(w["id"])])[0]
        assert abs(float(s["total"]) - 9999) < 1e-6, "应发手调没落库：%s" % s["total"]
        db.save_adjustment(w["id"], year, month, 0, 0, "", 0)   # 还原
    step("改补贴 / 扣款 / 应发（手调）", salary_edit)

    def salary_filter():
        d = SalaryDialog(db, year, month, win)
        d.edit_find.setText("王")
        QTest.qWait(120)
        hidden = sum(1 for r in range(d.table.rowCount()) if d.table.isRowHidden(r))
        assert hidden > 0, "姓名筛选没生效"
        d.edit_find.setText("")
        d.btn_missing.setChecked(True)
        QTest.qWait(120)
        assert d.lbl_missing.text()
        d.btn_missing.setChecked(False)
        d.close()
    step("工资明细：筛选 / 只看没记考勤", salary_filter)

    def salary_export():
        p = os.path.join(tmp, "工资.xlsx")
        d = SalaryDialog(db, year, month, win)
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (p, ""))
        d._export()
        assert os.path.exists(p) and os.path.getsize(p) > 5000, "工资 Excel 没导出来"
        print("       工资表 %.0f KB" % (os.path.getsize(p) / 1024))
        d.close()
    step("工资导出 Excel", salary_export)

    def payment_flow():
        d = SalaryDialog(db, year, month, win)
        r = next(i for i, x in enumerate(d.rows) if x["name"] == "张建国")
        item = d.rows[r]
        due = float(item["total"])
        assert abs(float(item["paid"])) < 1e-6, "初始已发应为 0"
        d.table.setCurrentCell(r, 0)
        pay = PaymentDialog(db, item, year, month, d)
        pay.show()
        QTest.qWait(150)
        pay.spin_amount.setValue(round(due * 0.4, 2))
        pay._save()
        assert pay.table.rowCount() == 1, "发放没写进台账"
        shot(pay, "full_payment.png")
        pay.close()
        d.reload()
        row_item = d.rows[r]
        assert abs(float(row_item["paid"]) - round(due * 0.4, 2)) < 1e-6, row_item["paid"]
        assert abs(float(row_item["unpaid"]) - round(due * 0.6, 2)) < 1e-6, row_item["unpaid"]
        assert "欠发" in d.lbl_total.text()

        # 再把剩下的发完：欠发归零（走绿色分支，曾经在这里 KeyError）
        pay2 = PaymentDialog(db, d.rows[r], year, month, d)
        pay2.spin_amount.setValue(round(float(d.rows[r]["unpaid"]), 2))
        pay2._save()
        assert abs(float(pay2.lbl_left.text().replace(",", ""))) < 0.005, "发满后欠发不是 0"
        pay2.close()
        d.reload()
        assert abs(float(d.rows[r]["unpaid"])) < 0.005, "发满后 unpaid 不是 0"
        d.table.setCurrentCell(r, 0)
        d.close()
    step("登记发放 → 已发/欠发回写工资表", payment_flow)

    def confirm_sheet():
        item = next(x for x in db.month_summary(year, month) if x["name"] == "张建国")
        d = ConfirmSheetDialog(db, item, year, month, win)
        d.show()
        QTest.qWait(300)
        doc = d._build_doc()
        assert doc.pageCount() >= 1, "确认单没排出来"
        pdf = os.path.join(tmp, "确认单.pdf")
        pr = d._make_printer()
        pr.setOutputFormat(pr.OutputFormat.PdfFormat)
        pr.setOutputFileName(pdf)
        doc.print_(pr)
        assert os.path.exists(pdf) and os.path.getsize(pdf) > 3000, "确认单 PDF 太小"
        print("       确认单 PDF %.0f KB" % (os.path.getsize(pdf) / 1024))
        shot(d, "full_confirm.png")
        d.close()
    step("工资确认单：排版 + 导出 PDF + 截图", confirm_sheet)

    def cloud_backup():
        cdir = os.path.join(tmp, "OneDrive模拟")
        os.makedirs(cdir, exist_ok=True)
        db.set_cloud(True, cdir, 30)
        assert db.cloud_enabled(), "云盘没开起来"
        db.backup()
        files = [f for f in os.listdir(cdir) if f.endswith(".db")]
        assert files, "云盘目录里没有备份副本"
        print("       云盘目录副本 %d 份" % len(files))
        db.set_cloud(False, "", 60)
        assert not db.cloud_enabled()
    step("云盘备份：开启 / 备份自动同步 / 关闭", cloud_backup)

    def wage_history_flow():
        w = db.get_workers()[0]
        cur, ot = db.wage_at(w, year, month)
        # 从本月起涨 20：本月及以后按新价，上个月还是老价
        db.set_wage(w["id"], year, month, cur + 20, ot)
        assert abs(db.wage_at(w, year, month)[0] - (cur + 20)) < 1e-6, "本月没按新价"
        if month > 1:
            assert abs(db.wage_at(w, year, month - 1)[0] - cur) < 1e-6, "上个月的历史价被改了"
        db.set_wage(w["id"], year, month, cur, ot)
        assert abs(db.wage_at(w, year, month)[0] - cur) < 1e-6, "还原失败"
    step("调薪按生效月写入历史（历史月份不变）", wage_history_flow)

    def detail():
        w = win.workers[0]
        s = db.month_summary(year, month, [db.get_worker(w["id"])])[0]
        d = MonthDetailDialog(db, w, year, month, s, parent=win)
        d.show()
        QTest.qWait(350)
        shot(d, "full_detail.png")
        d.close()
    step("本月明细（新账单页）+ 截图", detail)

    # ================= 年度结算 =================
    print("\n== 7. 年度结算 ==")

    def settle_lunar():
        d = SettlementDialog(db, year, win)
        d.chk_only.setChecked(False)
        d.resize(1180, 820)
        d.show()
        QTest.qWait(500)
        assert d._lunar(), "默认应该是农历口径"
        labels = [r["label"] for r in d.rows]
        assert labels[0].startswith("正月") and labels[-1].startswith("腊月"), labels[:2]
        assert any(str(r.get("label", "")).startswith("腊月") for r in d.rows), "没有腊月"
        shot(d, "full_settle_lunar.png")
        d.chip_greg.setChecked(True)
        d.reload()
        QTest.qWait(300)
        glabels = [str(r.get("label", "")) for r in d.rows]
        assert any(x.startswith("1月") for x in glabels), glabels[:3]
        shot(d, "full_settle_greg.png")
        d.chip_lunar.setChecked(True)
        d.reload()
        QTest.qWait(250)
        d.close()
    step("农历 / 公历口径切换 + 截图", settle_lunar)

    def settle_ops():
        d = SettlementDialog(db, year, win)
        d.chk_only.setChecked(False)
        d.chip_greg.setChecked(True)      # 农历口径下 2026-01 属于上一个农历年，用公历验全量
        d.reload()
        QTest.qWait(150)
        w = next(x for x in db.get_workers() if x["name"] == "赵大勇")
        d._settle_worker(w["id"])
        assert any(k[0] == w["id"] for k in db.settlement_map(year)), "结清此人没落库"
        d._unsettle_worker(w["id"])
        assert not any(k[0] == w["id"] for k in db.settlement_map(year)), "取消结清没落库"
        d._select(w["id"], 12)
        d._mark_settled()
        assert db.settlement_map(year).get((w["id"], 12)), "选月标记没落库"
        d._select(w["id"], 12)
        d._unmark()
        d.chip_unpaid.setChecked(True)
        d._fill_cards()
        assert d._filter_state() == "unpaid"
        d.chip_all.setChecked(True)
        d.close()
    step("结清此人 / 取消 / 选月标记 / 筛选", settle_ops)

    def settle_total():
        d = SettlementDialog(db, year, win)
        w = win.workers[1]
        d._edit_total(w["id"], w["name"], 12345.0)   # getDouble 被拦返回 0，这里直接写库验证
        db.set_year_total(w["id"], year, 12345.0, "")
        assert abs(db.get_year_total(w["id"], year)["total"] - 12345) < 1e-6
        db.clear_year_total(w["id"], year)
        assert db.get_year_total(w["id"], year) is None
        d.close()
    step("年度额度手调 / 还原", settle_total)

    def settle_export():
        d = SettlementDialog(db, year, win)
        p1 = os.path.join(tmp, "农历结算.xlsx")
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (p1, ""))
        d._export()
        assert os.path.exists(p1) and os.path.getsize(p1) > 4000, "农历结算 Excel 没导出来"
        d.chip_greg.setChecked(True)
        d.reload()
        p2 = os.path.join(tmp, "公历结算.xlsx")
        QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (p2, ""))
        d._export()
        assert os.path.exists(p2) and os.path.getsize(p2) > 4000
        print("       农历 %.0f KB / 公历 %.0f KB"
              % (os.path.getsize(p1) / 1024, os.path.getsize(p2) / 1024))
        d.close()
    step("结算导出 Excel（农历 + 公历）", settle_export)

    # ================= 设置 =================
    print("\n== 8. 设置 ==")

    def settings_no_theme():
        """v1.8.3：设置页不再有「界面主题」，只剩经典蓝灰一套。"""
        d = SettingsDialog(db, win)
        d.resize(760, 780)
        d.show()
        QTest.qWait(300)
        assert not hasattr(d, "theme_btns"), "设置页还有主题按钮"
        assert len(th.THEME_ORDER) == 1 and th.current_theme() == "classic", "主题不止一套"
        shot(d, "full_settings.png")
        d.reject()
        d.close()
    step("设置页无主题切换（只留经典）", settings_no_theme)

    def settings_status():
        d = SettingsDialog(db, win)
        before = d.table_status.rowCount()
        d._add_status()
        assert d.table_status.rowCount() == before + 1, "加不了状态"
        d.table_status.selectRow(d.table_status.rowCount() - 1)
        d._del_status()
        assert d.table_status.rowCount() == before, "删不掉状态"
        d.close()
    step("自定义考勤状态增删", settings_status)

    def backup_restore():
        b = db.backup()
        assert b and os.path.exists(b), "备份没生成"
        files = db.list_backups()
        assert files, "备份列表空的"
        one = files[0]
        path = one["path"] if isinstance(one, dict) else one
        db.restore(path)
        assert db.get_workers(), "恢复后没数据了"
        print("       备份 %d 个：%s" % (len(files), files[0].get("name") if isinstance(files[0], dict) else os.path.basename(files[0])))
    step("备份 / 恢复", backup_restore)

    # ================= 导出主表 / 收尾 =================
    print("\n== 9. 主表导出 / 细节 ==")

    def export_att():
        p = os.path.join(tmp, "考勤.xlsx")
        excel_export.export_attendance(db, year, month, p)
        assert os.path.exists(p) and os.path.getsize(p) > 5000
        print("       考勤表 %.0f KB" % (os.path.getsize(p) / 1024))
    step("考勤表导出 Excel", export_att)

    def guide():
        d = GuideDialog(win)
        assert len(d.STEPS) == 7, "指南步数不对（v1.10 加了「发钱留凭证」）"
        d.show()
        QTest.qWait(250)
        shot(d, "full_guide.png")
        d.close()
    step("使用指南", guide)

    def clear_pick():
        win.right.setCurrentCell(2, 4)
        QTest.qWait(100)
        QTest.mouseClick(win.card_wage, Qt.LeftButton)
        QTest.qWait(300)
        assert win.right.currentRow() < 0 and not win.right.selectionModel().hasSelection()
    step("点空白 → 选中和高亮都消失", clear_pick)

    def today_clean():
        """v1.8.4：1—31 号表头长得一模一样，没有任何色差（周末/今天都不特殊）。"""
        win._goto_current_month()
        QTest.qWait(250)
        hdr = win.right.horizontalHeader()
        himg = hdr.grab().toImage()
        d = himg.devicePixelRatio() or 1
        mid_y = int(himg.height() / 2)
        colors = {}
        for c in range(win.day_count):
            x = win.right.columnViewportPosition(c) + win.right.columnWidth(c) // 2
            # 取格子左侧一点，避开居中的数字笔画
            x = win.right.columnViewportPosition(c) + max(3, win.right.columnWidth(c) // 6)
            colors[c + 1] = himg.pixelColor(int(x * d), mid_y).name()
        uniq = sorted(set(colors.values()))
        print("       表头像素：%d 个日期，%d 种颜色 %s" % (len(colors), len(uniq), uniq))
        assert len(uniq) == 1, "表头有 %d 种底色，色差在这几号：%s" % (
            len(uniq), [k for k, v in colors.items() if v != uniq[0]][:8])
        # 格内：今天那一列不该有米黄底（整表统一按状态上色）
        col = today.day - 1
        if col < win.day_count:
            vimg = win.right.viewport().grab().toImage()
            vd = win.right.viewport().devicePixelRatio() or 1
            x0 = int(win.right.columnViewportPosition(col) * vd)
            x1 = x0 + int(win.right.columnWidth(col) * vd) - 1
            fill = QColor(th.COLORS["today_fill"])
            bad = 0
            for xx in range(max(0, x0) + 2, min(vimg.width(), x1) - 1, 2):
                for yy in range(0, vimg.height(), 2):
                    if vimg.pixelColor(xx, yy) == fill:
                        bad += 1
            assert bad == 0, "今天列还有 %d 个米黄底像素" % bad
    step("1—31 号表头完全同色", today_clean)


    def settings_tabs():
        """v1.9.0：设置页三页签（通用 / 考勤状态 / 数据与备份），关于与恢复出厂都在。"""
        d = SettingsDialog(db, win)
        d.show()
        QTest.qWait(300)
        titles = [d.tabs.tabText(i) for i in range(d.tabs.count())]
        print("       页签：", titles)
        assert titles == ["通用", "考勤状态", "数据与备份"], titles
        assert d.btn_reset is not None and d.btn_reset.isEnabled()
        shot(d, "full_settings.png")
        d.close()
    step("设置页三页签 / 恢复出厂入口", settings_tabs)

    def factory_reset():
        """v1.9.0：恢复出厂先备份再清空，员工/考勤/借款全清，状态复位。"""
        tmp2 = os.path.join(tmp, "reset.db")
        if os.path.exists(tmp2):
            os.remove(tmp2)
        d2 = db_mod.Database(tmp2)
        d2._seed_demo()
        w = d2.get_workers()[0]["id"]
        d2.save_attendance(w, "2026-11-03", "出勤", 0, "")
        d2.add_loan(w, {"date": "2026-11-04", "amount": 300, "reason": "测",
                        "deduct_this_month": True, "note": ""})
        n_w, n_a = len(d2.get_workers()), len(d2.get_month_attendance(2026, 11))
        assert n_w >= 1 and n_a >= 1
        bak = d2.factory_reset(keep_password=True)
        assert len(d2.get_workers()) == 0 and len(d2.get_month_attendance(2026, 11)) == 0
        assert d2.conn.execute("SELECT COUNT(*) FROM loans").fetchone()[0] == 0
        assert bak and os.path.exists(bak), bak
        assert len(d2.status_map()) >= 9
        print("       清空前 %d 人 / %d 条考勤；备份 %s" % (n_w, n_a, os.path.basename(bak)))
        d2.close()
    step("恢复出厂：先备份后清空", factory_reset)

    def empty_hint():
        """v1.9.0：空库时表格中央有引导文案，加了员工就消失。"""
        tmp3 = os.path.join(tmp, "empty.db")
        if os.path.exists(tmp3):
            os.remove(tmp3)
        d3 = db_mod.Database(tmp3)
        w3 = MainWindow(d3)
        w3.show()
        QTest.qWait(250)
        assert w3.empty_hint.isVisible() and "还没有员工" in w3.empty_hint.text()
        d3.add_worker({"name": "空库测试", "phone": "", "id_card": "", "job": "绿化工",
                       "team": "一班", "daily_wage": 200, "overtime_rate": 30,
                       "hire_date": "2026-01-01", "status": "在职", "note": ""})
        w3.reload_table()
        QTest.qWait(150)
        assert not w3.empty_hint.isVisible()
        shot(w3, "full_empty.png") if False else None
        w3.close()
        d3.close()
        print("       空库提示出现 / 建档后隐藏 正常")
    step("空库引导文案", empty_hint)

    def shot_main():
        win.right.setCurrentCell(0, today.day - 1 if today.month == win.month else 3)
        QTest.qWait(200)
        shot(win, "full_main.png")
    step("主界面截图", shot_main)

    print("\n==== 结果 ====")
    print("通过 %d 步，失败 %d 步" % (ok_count, len(fails)))
    for name, tb in fails:
        print("\n---- %s ----\n%s" % (name, tb))
    db.close()
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

