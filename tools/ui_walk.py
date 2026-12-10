# -*- coding: utf-8 -*-
"""
走查脚本（开发用）
逐个执行主界面上会点到的功能，一旦报错就打印完整堆栈。
运行： python tools/ui_walk.py
"""

import os
import sys
import tempfile
import traceback

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QMessageBox, QDialog, QFileDialog,
)

# 自动应答，避免弹窗卡住
QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Ok)
QMessageBox.critical = staticmethod(lambda *a, **k: QMessageBox.Ok)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
QDialog.exec = lambda self, *a, **k: QDialog.Rejected
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: ("", ""))
QFileDialog.getColor = staticmethod(None)

import database as db_mod  # noqa: E402
from theme import build_stylesheet  # noqa: E402
from utils import generate_arrow_icon, qss_url  # noqa: E402
from main_window import MainWindow  # noqa: E402
from dialogs import (WorkerDialog, AttendanceDialog, SalaryDialog, SettingsDialog,  # noqa: E402
                     SettlementDialog, GuideDialog)
from login import LoginDialog  # noqa: E402

# 测试时自动应答确认框 / 静默错误框
import dialogs as _dlg_mod  # noqa: E402
import main_window as _mw_mod  # noqa: E402
_dlg_mod.confirm = lambda *a, **k: True
_dlg_mod.error = lambda *a, **k: None
_mw_mod.confirm = lambda *a, **k: True
_mw_mod.error = lambda *a, **k: None

errors = []


def step(name, fn):
    try:
        fn()
        print("  OK   %s" % name)
    except Exception:
        print("  FAIL %s" % name)
        errors.append((name, traceback.format_exc()))
        traceback.print_exc()


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(build_stylesheet(qss_url(generate_arrow_icon())))

    tmp = tempfile.mkdtemp(prefix="att_walk_")
    db = db_mod.Database(os.path.join(tmp, "walk.db"))
    if not db.get_workers():      # v1.9.0 起正式版首运是空库，测试自己补几条
        db._seed_demo()
    year, month = 2026, 12

    print("== 登录 ==")
    step("创建登录窗", lambda: LoginDialog(db))
    assert db.verify_password("admin123")
    print("  OK   默认密码校验")

    print("== 主界面 ==")
    win = MainWindow(db)
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    win.resize(1400, 800)
    win.show()
    app.processEvents()
    print("  行数 %d，右侧列数 %d" % (win.right.rowCount(), win.right.columnCount()))

    # 开关月份（走真实信号）
    step("切到上个月", lambda: win.combo_month.setCurrentIndex(10))
    step("切回 12 月", lambda: win.combo_month.setCurrentIndex(11))
    step("年份+1", lambda: win.spin_year.setValue(2027))
    step("年份-1", lambda: win.spin_year.setValue(2026))
    step("搜索'张'", lambda: win.edit_search.setText("张"))
    step("清空搜索", lambda: win.edit_search.setText(""))
    step("班组筛选", lambda: win.combo_team.setCurrentIndex(win.combo_team.count() - 1))
    step("班组恢复全部", lambda: win.combo_team.setCurrentIndex(0))

    # v1.7.0：月份左右箭头 / 快捷键切月 / 使用指南
    print("== 月份导航 / 指南 ==")
    step("箭头切到上个月", lambda: win._shift_month(-1))
    assert (win.year, win.month) == (year, month - 1), "箭头切月不对：%s" % ((win.year, win.month),)
    step("箭头切回 12 月", lambda: win._shift_month(1))
    assert (win.year, win.month) == (year, month), "箭头切月没回来"
    step("回到本月", win._goto_current_month)
    step("打开使用指南", lambda: GuideDialog(win))

    def guide_and_filter():
        d = GuideDialog(win)
        assert d.STEPS and d.KEYS, "指南内容为空"
        # 主界面提示条：搜不到人时应该出来
        win.edit_search.setText("这个人肯定不存在")
        app.processEvents()
        assert win.hint_bar.isVisible(), "搜索无结果时没出引导提示"
        win.edit_search.setText("")
        app.processEvents()
        assert not win.hint_bar.isVisible(), "有数据时提示条应该收起"

    step("指南内容 + 搜索无结果提示", guide_and_filter)


    print("== 点击行为 ==")
    step("点姓名列", lambda: win._on_left_clicked(0, 1))

    def click_day(col):
        win.right.clearSelection()      # 清掉上一行整行选中，确保走到弹窗分支
        win._on_right_clicked(0, col)

    step("点序号列", lambda: win._on_left_clicked(0, 0))
    step("点日期格 1 号", lambda: click_day(0))
    step("点日期格 31 号", lambda: click_day(30))
    step("点应发工资列", lambda: win._on_right_clicked(0, 31 + 3))
    step("点应发列", lambda: win._on_right_clicked(0, 31 + 3))
    step("直接调 open_attendance", lambda: win.open_attendance(0, 2))
    step("直接调 open_worker", lambda: win.open_worker(win.workers[0]["id"]))
    step("直接调 open_salary", win.open_salary)
    step("直接调 open_settings", win.open_settings)

    print("== 考勤弹窗 ==")

    def att_save():
        w = win.workers[0]
        dlg = AttendanceDialog(db, w, {"date": "2026-12-01", "day": 1, "status": "出勤",
                                       "overtime_hours": 0, "note": ""})
        dlg._on_save()
        assert dlg.result_data["status"] == "出勤"

    step("考勤弹窗保存", att_save)

    def att_clear():
        w = win.workers[0]
        dlg = AttendanceDialog(db, w, {"date": "2026-12-01", "day": 1, "status": "出勤",
                                       "overtime_hours": 0, "note": ""})
        dlg._on_clear()

    step("考勤弹窗清空该天", att_clear)

    print("== 员工资料 ==")
    step("打开老员工", lambda: WorkerDialog(db, win.workers[0]["id"]))
    step("新增员工弹窗", lambda: WorkerDialog(db, None))

    def new_worker_save():
        dlg = WorkerDialog(db, None)
        dlg.edit_name.setText("走查新工")
        dlg.edit_job.setText("小工")
        dlg.edit_team.setText("三班")
        dlg.spin_wage.setValue(190)
        dlg._save()
        assert dlg.worker_id, "新员工没写进库"

    step("新增员工保存", new_worker_save)

    def del_worker():
        dlg = WorkerDialog(db, None)
        dlg.edit_name.setText("临时工")
        dlg._save()
        wid = dlg.worker_id
        dlg._del_worker()          # question 已被打成 Yes
        assert db.get_worker(wid) is None

    step("删除员工（含二次确认）", del_worker)

    print("== 工资 / 设置 / 保存 / 导出 / 备份 ==")
    step("打开工资明细", lambda: SalaryDialog(db, year, month))
    step("打开设置", lambda: SettingsDialog(db))

    def settle_flow():
        """v1.6.1 卡片式结算页：建卡 -> 选月份 -> 标记 -> 取消。"""
        d = SettlementDialog(db, year)
        assert d.cards_box.count() >= 1, "结算页没生成卡片"
        d.chk_only.setChecked(False)     # 空月份也要能选（走查库里有几个月是空的）
        w = win.workers[0]
        d._select(w["id"], month)
        assert d.sel == (w["id"], month), "选月份没生效"
        d._mark_settled()          # question 已被打成 Yes
        assert db.settlement_map(year).get((w["id"], month)), "标记没写进库"
        d._select(w["id"], month)
        d._unmark()
        assert not db.settlement_map(year).get((w["id"], month)), "取消没生效"
        del d

    step("年度结算：选月 / 标记 / 取消", settle_flow)

    def settle_v17():
        """v1.7.0：顶部筛选胶囊 + 卡片内「结清此人 / 取消结清」。"""
        win._set_month(year, month)
        win._quick_set(0, 2, "出勤")     # 先给第一个人在 12/2 记一天，才有可结的月份
        d = SettlementDialog(db, year)
        d.chk_only.setChecked(False)
        w = win.workers[0]
        total_cards = d.cards_box.count()
        d.chip_paid.setChecked(True)
        d._fill_cards()
        assert d._filter_state() == "paid"
        d.chip_all.setChecked(True)
        d._fill_cards()
        assert d.cards_box.count() == total_cards, "筛回全部后卡片数不对"
        d._settle_worker(w["id"])          # question 已被打成 Yes
        paid = db.settlement_map(year)
        assert any(k[0] == w["id"] for k in paid), "「结清此人」没写进库"
        d2 = SettlementDialog(db, year)
        d2.chk_only.setChecked(False)
        d2._unsettle_worker(w["id"])
        assert not any(k[0] == w["id"] for k in db.settlement_map(year)), "「取消结清」没清掉"

    step("年度结算：筛选胶囊 / 结清此人 / 取消结清", settle_v17)

    def salary_filter():
        """v1.7.0：工资明细按姓名筛选 + 只看没记考勤的。"""
        d = SalaryDialog(db, year, month)
        name = d.rows[0]["name"][:1]
        d.edit_find.setText(name)
        app.processEvents()
        hidden = sum(1 for r in range(d.table.rowCount()) if d.table.isRowHidden(r))
        assert hidden > 0, "按姓名筛选没隐藏任何人"
        d.edit_find.setText("")
        d.btn_missing.setChecked(True)
        app.processEvents()
        assert "没记考勤" in d.lbl_missing.text() or "都记过" in d.lbl_missing.text()
        d.btn_missing.setChecked(False)

    step("工资明细：姓名筛选 / 只看没记考勤", salary_filter)

    def ops_bar():
        """v1.8.1：「增删改查」按钮条已按用户要求去掉，动作全回到右键菜单；
        另外验证「点表格外面 → 高亮消失」。"""
        assert not hasattr(win, "btn_op_edit"), "操作条没拆干净"
        assert not hasattr(win, "lbl_action"), "「当前行」标签没拆干净"
        # 选中一个格子 → 高亮应在
        win.right.setCurrentCell(0, 3)
        QTest.qWait(80)
        assert win.right.currentRow() == 0
        # 点表格外面的统计卡（属于主窗口、不属于表格）→ 高亮应收掉
        QTest.mouseClick(win.card_person, Qt.LeftButton)
        QTest.qWait(120)
        assert win.right.currentRow() < 0, "点空白后当前行没清掉"
        assert not win.right.selectionModel().hasSelection(), "点空白后选区还在"
        # 点回表格里 → 又能选中
        win.right.setCurrentCell(1, 5)
        QTest.qWait(80)
        assert win.right.currentRow() == 1
    step("主页面：操作条已去掉 + 点空白收高亮", ops_bar)


    def theme_switch():
        """v1.8.3：设置页去掉加班单价、也去掉主题切换（只留经典蓝灰）。"""
        import theme as th
        d = SettingsDialog(db)
        assert not hasattr(d, "spin_ot"), "设置里还留着「默认加班单价」"
        assert not hasattr(d, "theme_btns"), "设置里还留着主题按钮"
        assert th.THEME_ORDER == ["classic"], "主题不止一套：%s" % th.THEME_ORDER
        assert th.current_theme() == "classic"

    step("设置：无加班单价 / 无主题切换", theme_switch)

    def settle_lunar():
        """v1.8.0：年度结算默认农历年（正月—腊月），可切回公历年。"""
        d = SettlementDialog(db, year)
        assert d._lunar(), "默认不是农历口径"
        d.chk_only.setChecked(False)
        d.chip_greg.setChecked(True)
        d.reload()
        labels = [r["label"] for r in d.rows]
        assert labels and labels[0] == "1月", labels[:3]
        d.chip_lunar.setChecked(True)
        d.reload()
        labels = [r["label"] for r in d.rows]
        assert labels[0].startswith("正月"), labels[:3]
        assert labels[-1].startswith("腊月"), labels[-3:]
        assert "农历" in d.lbl_mode.text()
        # 腊月属于次年 1 月，落库要用公历年份
        last = d.rows[-1]
        assert last["gyear"] == year + 1 and last["month"] == 1, (last["gyear"], last["month"])
        d._select(last["worker_id"], 1)
        d._mark_settled()
        assert db.settlement_map(year + 1).get((last["worker_id"], 1)), "腊月没按公历年份落库"
        d._unmark()

    step("年度结算：农历 / 公历口径切换", settle_lunar)


    def salary_edit():
        """v1.6.2：补贴/扣款/应发 改完即时入库，没有保存按钮。"""
        d = SalaryDialog(db, year, month)
        d.table.item(0, d.COL_SUBSIDY).setText("66.5")
        d.table.item(0, d.COL_DEDUCT).setText("12")
        d.table.item(0, d.COL_TOTAL).setText("888.00")
        assert d.table.item(0, d.COL_TOTAL).text() == "888.00", "应发没按输入保留"
        # 再打开一次，确认 888 已经落库（差额记成手动调整）
        again = SalaryDialog(db, year, month)
        assert again.table.item(0, again.COL_TOTAL).text() == "888.00", "应发没有自动保存"

    step("工资改补贴/扣款/应发（自动保存）", salary_edit)
    step("主界面保存", win.save_all)
    step("导出 Excel", win.export_excel)
    step("备份数据库", win.backup_db)

    print("== 批量 / 冻结滚动 ==")

    def batch():
        win.reload_table()
        win.right.setRangeSelected(
            __import__("PySide6.QtWidgets", fromlist=["QTableWidgetSelectionRange"]).QTableWidgetSelectionRange(0, 3, 0, 8),
            True)
        win._copy_cell(0, 0)
        win._paste_cells()

    step("复制 + 粘贴选中区域", batch)

    def scroll():
        for i in range(30):
            db.add_worker({"name": "压测%02d" % i, "daily_wage": 150})
        win.reload_table()
        app.processEvents()             # 等滚动条范围刷新
        win.right.verticalScrollBar().setValue(8)
        app.processEvents()
        assert win.left.verticalScrollBar().value() == 8, win.left.verticalScrollBar().value()
        win.right.verticalScrollBar().setValue(0)

    step("冻结列滚动同步", scroll)

    print("== 锁屏 ==")
    step("锁屏（执行后窗口关闭）", win.lock_screen)

    db.close()
    print("\n==== 结果 ====")
    if errors:
        print("发现 %d 个问题：" % len(errors))
        for name, tb in errors:
            print("\n---- %s ----\n%s" % (name, tb))
        sys.exit(1)
    print("没有报错")


if __name__ == "__main__":
    main()
