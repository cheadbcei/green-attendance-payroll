# -*- coding: utf-8 -*-
"""
绿化工程考勤工资管理 —— 程序入口
--------------------------------
单机离线运行：登录 → 主界面（大考勤表）。
"""

import os
import sys
import tempfile
import traceback
from datetime import datetime

from PySide6.QtCore import Qt, QTranslator, QLibraryInfo, QLockFile
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

import database as db_mod
from theme import (APP_TITLE, APP_VERSION, MIN_WINDOW_W, MIN_WINDOW_H,
                   STYLESHEET, build_stylesheet)
from utils import generate_arrow_icon, qss_url

# 保持翻译器对象引用，避免被回收（否则按钮还是英文）
_TRANSLATORS = []


def install_translator(app):
    """加载 Qt 自带中文翻译，让「确定/取消/是/否」等内置按钮显示中文。"""
    path = QLibraryInfo.path(QLibraryInfo.TranslationsPath)
    for name in ("qtbase_zh_CN", "qt_zh_CN"):
        tr = QTranslator(app)
        if tr.load(name, path):
            app.installTranslator(tr)
            _TRANSLATORS.append(tr)


def resource_path(name):
    """打包后资源在 exe 同级或 _MEIPASS 里。"""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    p = os.path.join(base, name)
    return p if os.path.exists(p) else None


def write_error_log(text):
    """把错误写到 data\\error.log，方便事后排查（弹窗里会给路径）。"""
    try:
        log_path = os.path.join(db_mod.DATA_DIR, "error.log")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write("\n===== %s =====\n" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            f.write(text)
            f.write("\n")
        return log_path
    except Exception:
        return ""


def install_exception_hook():
    """把未捕获异常弹窗提示并写日志，避免打包后直接闪退看不到原因。"""

    def handle(exc_type, exc_value, exc_tb):
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            if sys.stderr is not None:
                sys.stderr.write(text)
        except Exception:
            pass
        log_path = write_error_log(text)
        try:
            box = QMessageBox()
            box.setIcon(QMessageBox.Critical)
            box.setWindowTitle("程序出错")
            box.setText("这一步操作出错了，其他数据不会受影响。\n"
                        "错误信息已记录到：\n%s\n\n"
                        "如果反复出现，请把 error.log 发给技术支持。" % (log_path or "（未写入）"))
            box.setDetailedText(text)
            box.addButton("知道了", QMessageBox.AcceptRole)
            detail_btn = box.addButton("查看详细信息", QMessageBox.ActionRole)
            box.exec()
            if box.clickedButton() is detail_btn:
                box2 = QMessageBox()
                box2.setWindowTitle("错误详细信息")
                box2.setText(text[-1500:])
                box2.addButton("关闭", QMessageBox.AcceptRole)
                box2.exec()
        except Exception:
            pass

    sys.excepthook = handle


_INSTANCE_LOCK = None


def acquire_single_instance():
    """
    同一个数据目录只允许开一个窗口（多开会互相覆盖数据）。
    锁文件放在数据目录里，用户看不到；异常退出留下的死锁 5 秒后自动失效。
    """
    global _INSTANCE_LOCK
    lock = QLockFile(os.path.join(db_mod.DATA_DIR, "app.lock"))
    lock.setStaleLockTime(5000)
    if lock.tryLock(200):
        _INSTANCE_LOCK = lock
        return True
    return False


def run_selftest(db):
    """
    打包后自检（命令行加 --selftest 触发）：
    把最容易崩的几个界面动作跑一遍，结果写到 data\\selftest.txt。
    """
    import traceback as _tb
    result = "SELFTEST OK"
    try:
        # 不弹任何框、不等待用户
        QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
        QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Ok)
        QMessageBox.critical = staticmethod(lambda *a, **k: QMessageBox.Ok)
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
        from PySide6.QtWidgets import QDialog
        QDialog.exec = lambda self, *a, **k: QDialog.Rejected

        # v1.9.0：正式版首次运行是空库，自检自己临时建一个人，跑完删干净，
        # 既验证了真实数据目录能读能写，又不在用户库里留垃圾。
        tmp_worker = None
        backups_before = set(b["path"] for b in db.list_backups())
        if not db.get_workers():
            tmp_worker = db.add_worker({
                "name": "自检临时", "phone": "", "id_card": "", "job": "绿化工",
                "team": "一班", "daily_wage": 200, "overtime_rate": 30,
                "hire_date": "2026-01-01", "status": "在职", "note": "自检用，可删",
            })

        from main_window import MainWindow
        win = MainWindow(db)
        checks = []

        def check(name, fn):
            fn()
            checks.append(name)

        check("主界面构建", lambda: None)
        win.right.clearSelection()
        check("单击日期格（只选中）", lambda: win.right.cellClicked.emit(0, 0))
        check("双击日期格 → 考勤", lambda: win._on_right_double_clicked(0, 2))
        check("双击应发工资 → 工资明细", lambda: win._on_right_double_clicked(0, win.day_count + 3))
        check("双击姓名 → 员工资料", lambda: win._on_left_double_clicked(0, 1))
        check("构建日期右键菜单", lambda: win._build_day_menu(0, 0))
        check("构建姓名右键菜单", lambda: win._build_worker_menu(0))
        check("构建汇总右键菜单", lambda: win._build_summary_menu(0, win.day_count + 3))
        check("构建表头右键菜单", lambda: win._build_header_menu(1))
        # v1.4：表格只上下滚动 + 下拉箭头图标
        def _no_hscroll():
            win.resize(MIN_WINDOW_W, MIN_WINDOW_H)
            QApplication.processEvents()
            win.fit_columns_to_width()
            QApplication.processEvents()
            assert win.right.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff
            assert win.right.horizontalScrollBar().maximum() == 0
            assert all(not win.right.isColumnHidden(c) for c in range(win.day_count))
        check("31 天全部显示且无横向滚动", _no_hscroll)
        check("下拉箭头图片已生成", lambda: (_ for _ in ()).throw(AssertionError("无箭头"))
              if not os.path.exists(os.path.join(tempfile.gettempdir(),
                                                 "lvhua_attendance", "arrow_down.png"))
              else None)
        # v1.5：左表只留序号 / 姓名；加班拆成「班后加班」「仅加班」
        def _two_cols():
            assert win.left.columnCount() == 2, win.left.columnCount()
            assert win.left.horizontalHeaderItem(0).text() == "序号"
            assert win.left.horizontalHeaderItem(1).text() == "姓名"
        check("左表只剩序号/姓名两列", _two_cols)

        def _two_overtime():
            names = db.status_names()
            assert "班后加班" in names and "仅加班" in names, names
            assert "加班" not in names, names
        check("状态含班后加班/仅加班", _two_overtime)

        def _day_menu_items():
            menu = win._build_day_menu(0, 0)
            texts = [a.text() for a in menu.actions()]
            # v1.8.10 起右键叫法改成「设为加班（整工 + 小时）…」「设为仅加班（无工 + 小时）…」
            assert any("设为加班（整工" in t for t in texts), texts
            assert any("设为仅加班（无工" in t for t in texts), texts
            assert any("设为整工" in t and "加班" not in t for t in texts), texts
        check("日期右键菜单含两种加班", _day_menu_items)

        def _salary_cols():
            from dialogs import SalaryDialog
            assert "加班" in SalaryDialog.COLS and "班后" not in SalaryDialog.COLS, SalaryDialog.COLS
        check("工资明细含班后加班列", _salary_cols)

        def _ot_text():
            # v1.8.7：班后加班写「加班 / +小时」，仅加班保持三行竖排
            assert win._day_text("班后加班", 2.0) == "整工\n+2"
            assert win._day_text("仅加班", 2.0) == "无工\n+2"
            assert win._day_text("半工加班", 2.0) == "半工\n+2"
            assert win._day_text("出勤", 0) == "整\n工"      # 出勤=整工、半天=半工（v1.8.9 显示名）
        check("日期格竖排全称（加班+小时/仅加班）", _ot_text)
        check("打开工资核算", win.open_salary)
        check("打开设置", win.open_settings)
        check("打开员工资料", lambda: win.open_worker(win.workers[0]["id"]))
        check("保存", win.save_all)
        check("备份数据库", win.backup_db)
        result = "SELFTEST OK\n" + "\n".join("  - " + c for c in checks)
    except Exception:
        result = "SELFTEST FAILED\n" + _tb.format_exc()
        write_error_log(result)
    finally:
        # 清掉自检留下的临时数据与备份（用户第一次打开必须是干干净净的空库）
        try:
            if tmp_worker:
                db.delete_worker(tmp_worker)
            for b in db.list_backups():
                if b["path"] not in backups_before:
                    try:
                        os.remove(b["path"])
                    except OSError:
                        pass
        except Exception:
            pass
    try:
        with open(os.path.join(db_mod.DATA_DIR, "selftest.txt"), "w", encoding="utf-8") as f:
            f.write(result + "\n")
    except Exception:
        pass
    return 0 if result.startswith("SELFTEST OK") else 1


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setApplicationDisplayName(APP_TITLE)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(APP_TITLE)
    app.setDesktopFileName("LvHuaAttendance")
    app.setFont(QFont("Microsoft YaHei", 10))
    # 启动时生成下拉箭头图片，再拼进 QSS（打包后也不依赖任何外部资源）
    _arrow = generate_arrow_icon()
    app.setStyleSheet(build_stylesheet(qss_url(_arrow)))
    install_translator(app)

    icon = resource_path("app.ico")
    if icon:
        app.setWindowIcon(QIcon(icon))

    install_exception_hook()

    # 单实例：自检模式不占锁，方便打包后一边跑自检一边开着界面
    if "--selftest" not in sys.argv and not acquire_single_instance():
        QMessageBox.information(None, APP_TITLE,
                                "软件已经在运行了，请在任务栏里切到那个窗口。\n\n"
                                "（同一份数据只能由一个窗口打开，避免两边互相覆盖）")
        return 0

    # 打开（或首次创建）数据库
    try:
        db = db_mod.Database()
    except Exception as e:
        QMessageBox.critical(None, "数据库错误",
                             "无法打开数据库：\n%s\n\n数据目录：%s" % (e, db_mod.DATA_DIR))
        return 1

    # v1.8.3：只剩经典蓝灰一套配色，启动直接套上（老库里残留的 theme 设置不再读取）
    try:
        from theme import apply_theme_to_app
        apply_theme_to_app(app, "classic", qss_url(_arrow))
    except Exception:
        pass

    # 自检模式（打包后验证用）：不再进入登录界面
    if "--selftest" in sys.argv:
        code = run_selftest(db)
        db.close()
        return code

    # v1.10：每天第一次打开自动备份一次（开了云盘就顺手同步过去；失败不打扰人）
    try:
        db.auto_backup()
    except Exception:
        pass

    # 登录
    from login import LoginDialog
    login = LoginDialog(db)
    if login.exec() != LoginDialog.Accepted:
        db.close()
        return 0

    # 主界面
    from main_window import MainWindow
    win = MainWindow(db)
    win.showMaximized()
    code = app.exec()
    db.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
