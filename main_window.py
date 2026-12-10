# -*- coding: utf-8 -*-
"""
主窗口：一张大考勤表
--------------------
布局（从上到下）：
  1. 白色工具栏卡片：软件名 + 月份徽章 + 操作按钮；第二行是筛选
  2. 统计条：人数 / 出勤天数 / 加班小时 / 借支合计 / 应发合计
  3. 大考勤表：左侧冻结「序号 姓名 工种 日工资」，右侧 1-31 日 + 汇总列
  4. 底部状态栏：所有保存/导出/备份的轻提示都走这里，不弹窗打断

交互约定（v1.3）：
  · 单击 = 只选中单元格 / 高亮行，不弹任何窗口
  · 双击 = 打开（姓名 → 员工资料；日期 → 考勤登记；汇总 → 说明或工资明细）
  · 右键 = 分列类型的上下文菜单（日期格 / 姓名 / 汇总列 / 表头）
"""

import os
from datetime import date

from PySide6.QtCore import Qt, QEvent, QTimer, QStandardPaths
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QShortcut, QBrush
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QComboBox, QSpinBox, QTableWidgetItem, QDialog, QApplication,
    QMessageBox, QFileDialog, QFrame, QHeaderView, QAbstractItemView, QPushButton,
)

import database as db_mod
import excel_export
from context_menu import ContextMenu
from dialogs import (
    AttendanceDialog, WorkerDialog, SalaryDialog, SettingsDialog,
    HoursDialog, BatchFillDialog, MonthDetailDialog, SettlementDialog,
    GuideDialog, confirm, error,
)
from theme import (
    APP_TITLE, APP_VERSION, COLORS, STATUS_COLORS,
    MIN_WINDOW_W, MIN_WINDOW_H, ROW_HEIGHT, HEADER_HEIGHT,
    COL_NO_WIDTH, COL_NAME_WIDTH, COL_JOB_WIDTH, COL_WAGE_WIDTH, FROZEN_WIDTH,
    COL_DAY_WIDTH, SUMMARY_HEADERS, SUMMARY_WIDTHS,
    STYLESHEET, StatCard, FrozenTable, AttendanceTable, button, muted_label,
    LEAVE_COLOR, Toast, DayHeader, status_label, chip_text, menu_text,
)

# 汇总列在右侧表格里的偏移（相对 day_count）
SUM_DAYS = 0      # 出勤天数
SUM_HOURS = 1     # 加班小时
SUM_LOAN = 2      # 本月借支
SUM_WAGE = 3      # 应发工资

# ---------------------------------------------------------------
# 列宽自适应参数（v1.4：表格只上下滚动，31 天全部塞进窗口）
# ---------------------------------------------------------------
DAY_MIN_WIDTH = 16        # 日期列硬底线（实在窄时才用，优先保证不出横向滚动条）
DAY_COMFORT_WIDTH = 30    # 用户要求的最小可读宽度（v1.8.5 放大）
DAY_MAX_WIDTH = 52        # 日期列上限（v1.8.5 放大）

# 冻结列：宽屏 / 窄屏两套宽度（v1.5 只剩 序号 + 姓名，姓名列给足宽度）
LEFT_WIDTHS_WIDE = (COL_NO_WIDTH, COL_NAME_WIDTH)
LEFT_WIDTHS_NARROW = (50, 112)

# 汇总列：宽屏 / 窄屏两套宽度
SUMMARY_WIDTHS_NARROW = [60, 58, 68, 82]

# 统计条：每张卡片的固定宽度（v1.5.7：不再拉满整条，收到刚够放数字，整排靠左）
STAT_CARD_W = 176


class MainWindow(QMainWindow):
    def __init__(self, db):
        super().__init__()
        self.db = db
        today = date.today()
        self.year = today.year
        self.month = today.month
        self.workers = []
        self.att = {}
        self.summary = {}
        self.day_count = db_mod.days_in_month(self.year, self.month)
        self.dirty = False

        # 内部剪贴板：只存考勤状态 + 加班小时，不涉及员工信息
        self._clip = None
        # 上次填过的加班小时，作为「设为加班」的默认值
        self._last_overtime = 2.0

        # 列宽自适应（v1.4）
        self._fitting = False          # 防重入
        self._day_width = COL_DAY_WIDTH
        self._last_fit_w = 0           # 上次自适应的窗口宽度，宽度没变就不重算
        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.setInterval(60)   # 拖动窗口时 60ms 防抖
        self._fit_timer.timeout.connect(self.fit_columns_to_width)

        self.setWindowTitle("%s  v%s" % (APP_TITLE, APP_VERSION))
        self.setMinimumSize(MIN_WINDOW_W, MIN_WINDOW_H)
        self.resize(1500, 900)
        self._build()
        self._build_statusbar()
        self.reload()

        # v1.8.1：点表格外面的任何地方（空白、统计卡、标题、工具栏）就把表格里的高亮收掉，
        # 屏幕上「现在选的是谁」始终诚实。用应用级事件过滤，因为点的是子控件，
        # 主窗口自己收不到 mousePressEvent。
        QApplication.instance().installEventFilter(self)

    # ---------------- 选中态 ----------------
    def _in_tables(self, w):
        """这个控件是不是长在左右两张表里（含表头、滚动条、视口）。"""
        while w is not None and w is not self:
            if w is self.right or w is self.left:
                return True
            w = w.parentWidget()
        return False

    def _clear_pick(self):
        """把表格的选择 / 当前格清掉，十字高亮随之消失。"""
        try:
            if (self.right.currentRow() < 0
                    and not self.right.selectionModel().hasSelection()
                    and not self.left.selectionModel().hasSelection()):
                return
            self.right.clearSelection()
            self.left.clearSelection()
            self.right.selectionModel().clearCurrentIndex()
            self.left.selectionModel().clearCurrentIndex()
            self.right.viewport().update()
            self.left.viewport().update()
            self.statusBar().showMessage("就绪　·　单击选中　·　双击编辑")
        except Exception:
            pass


    # ==============================================================
    # 界面搭建
    # ==============================================================
    def _build(self):
        central = QWidget()
        central.setObjectName("Central")
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(14, 12, 14, 10)
        root.setSpacing(10)

        root.addWidget(self._build_toolbar())
        root.addLayout(self._build_stats())

        # v1.5.7：整张大表上方居中显示「年月」，一眼知道在看哪个月
        self.lbl_table_month = QLabel("")
        self.lbl_table_month.setObjectName("TableMonth")
        self.lbl_table_month.setAlignment(Qt.AlignCenter)
        root.addWidget(self.lbl_table_month)

        # v1.7.0：没员工 / 搜不到人时，这里出一条引导提示（不弹窗）
        self.hint_bar = QLabel("")
        self.hint_bar.setObjectName("HintBar")
        self.hint_bar.setWordWrap(True)
        self.hint_bar.hide()
        root.addWidget(self.hint_bar)

        root.addLayout(self._build_tables(), 1)

        # 快捷键
        QShortcut(QKeySequence.Save, self, activated=self.save_all)
        QShortcut(QKeySequence("F5"), self, activated=self.reload)
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self.add_worker)
        QShortcut(QKeySequence("F1"), self, activated=self.open_guide)
        QShortcut(QKeySequence("Ctrl+PgUp"), self, activated=lambda: self._shift_month(-1))
        QShortcut(QKeySequence("Ctrl+PgDown"), self, activated=lambda: self._shift_month(1))
        QShortcut(QKeySequence("Alt+Left"), self, activated=lambda: self._shift_month(-1))
        QShortcut(QKeySequence("Alt+Right"), self, activated=lambda: self._shift_month(1))
        QShortcut(QKeySequence("Ctrl+F"), self,
                  activated=lambda: self.edit_search.setFocus())

        # 右下角浮动提示（懒创建，第一次用时才建）
        self._toast = None

    # ---------------- 工具栏卡片 ----------------
    def _build_toolbar(self):
        card = QFrame()
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(10)

        # 第一行：标题 + 月份徽章 + 操作按钮
        row1 = QHBoxLayout()
        row1.setSpacing(10)

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        self.lbl_title = QLabel(APP_TITLE)
        self.lbl_title.setObjectName("AppTitle")
        self.lbl_month_badge = QLabel("")
        self.lbl_month_badge.setObjectName("MonthBadge")
        title_row.addWidget(self.lbl_title)
        title_row.addWidget(self.lbl_month_badge)
        title_row.addStretch(1)
        title_box.addLayout(title_row)
        title_box.addWidget(muted_label(
            "单击选中　·　双击姓名看资料 / 双击日期记考勤　·　右键有快捷菜单"))
        row1.addLayout(title_box, 1)

        self.btn_add = button("＋ 新增员工")
        # v1.6.2：所有格子改完就即时入库，去掉「保存」按钮（Ctrl+S 仍然可以手动 commit）
        # v1.8.0：「工资核算」去掉深蓝底色，换成和旁边一样的白底按钮（表内也不再刷底色）
        self.btn_salary = button("工资核算")
        self.btn_salary.setToolTip("本月工资明细：带 ✎ 的列双击可改，改完自动保存")
        self.btn_settle = button("年度结算")
        self.btn_export = button("导出 Excel")
        self.btn_backup = button("备份")
        self.btn_settings = button("设置")
        self.btn_guide = button("使用指南", "secondary")
        self.btn_guide.setToolTip("上手流程 + 常用快捷键（F1）")
        self.btn_quit = button("退出", "danger")

        self.btn_add.clicked.connect(self.add_worker)
        self.btn_salary.clicked.connect(self.open_salary)
        self.btn_settle.clicked.connect(self.open_settlement)
        self.btn_export.clicked.connect(self.export_excel)
        self.btn_backup.clicked.connect(self.backup_db)
        self.btn_settings.clicked.connect(self.open_settings)
        self.btn_guide.clicked.connect(self.open_guide)
        self.btn_quit.clicked.connect(self.close)

        for b in (self.btn_add, self.btn_salary, self.btn_settle,
                  self.btn_export, self.btn_backup, self.btn_settings,
                  self.btn_guide, self.btn_quit):
            row1.addWidget(b, 0, Qt.AlignVCenter)
        lay.addLayout(row1)

        # 分隔线
        line = QFrame()
        line.setObjectName("Divider")
        line.setFixedHeight(1)
        lay.addWidget(line)

        # 第二行：月份 / 搜索 / 班组
        row2 = QHBoxLayout()
        row2.setSpacing(8)

        row2.addWidget(QLabel("月份"))
        # v1.7.0：左右箭头切月（也可以 Ctrl+← / →），比开下拉框少两步
        self.btn_prev = button("◀", "secondary")
        self.btn_prev.setFixedWidth(36)
        self.btn_prev.setToolTip("上一个月（Ctrl+←）")
        self.btn_prev.clicked.connect(lambda: self._shift_month(-1))
        row2.addWidget(self.btn_prev)

        self.spin_year = QSpinBox()
        self.spin_year.setButtonSymbols(QSpinBox.NoButtons)
        self.spin_year.setRange(2000, 2100)
        self.spin_year.setValue(self.year)
        self.spin_year.setSuffix(" 年")
        self.spin_year.setFixedWidth(96)
        self.spin_year.valueChanged.connect(lambda *_: self.reload_table())
        row2.addWidget(self.spin_year)

        self.combo_month = QComboBox()
        for m in range(1, 13):
            self.combo_month.addItem("%d 月" % m, m)
        self.combo_month.setCurrentIndex(self.month - 1)
        self.combo_month.setFixedWidth(92)
        self.combo_month.currentIndexChanged.connect(lambda *_: self.reload_table())
        row2.addWidget(self.combo_month)

        self.btn_next = button("▶", "secondary")
        self.btn_next.setFixedWidth(36)
        self.btn_next.setToolTip("下一个月（Ctrl+→）")
        self.btn_next.clicked.connect(lambda: self._shift_month(1))
        row2.addWidget(self.btn_next)

        self.btn_today = button("回到本月", "ghost")
        self.btn_today.clicked.connect(self._goto_current_month)
        row2.addWidget(self.btn_today)

        row2.addSpacing(12)
        row2.addWidget(QLabel("搜索"))
        self.edit_search = QLineEdit()
        self.edit_search.setPlaceholderText("姓名 / 工种 / 班组 / 手机号")
        self.edit_search.setClearButtonEnabled(True)
        self.edit_search.setMinimumWidth(240)
        self.edit_search.setMaximumWidth(300)
        self.edit_search.textChanged.connect(lambda *_: self.reload_table())
        row2.addWidget(self.edit_search)

        row2.addSpacing(8)
        row2.addWidget(QLabel("班组"))
        self.combo_team = QComboBox()
        self.combo_team.setFixedWidth(110)
        self.combo_team.currentIndexChanged.connect(lambda *_: self.reload_table())
        row2.addWidget(self.combo_team)

        row2.addStretch(1)
        # 图例放到底部状态栏，避免和筛选控件抢位置（1200 宽时会被裁掉）
        self.legend_wrap = QWidget()
        self.legend_layout = QHBoxLayout(self.legend_wrap)
        self.legend_layout.setContentsMargins(0, 0, 0, 0)
        self.legend_layout.setSpacing(6)
        self.legend_wrap.setFixedHeight(56)     # v1.8.10：加班图标两行（整工/+），行高再加一档

        lay.addLayout(row2)
        return card

    # ---------------- 增删改查操作条（v1.8.0） ----------------
    # ---------------- 统计条 ----------------
    def _build_stats(self):
        row = QHBoxLayout()
        row.setSpacing(10)
        self.card_person = StatCard("本月人数", "0 人")
        self.card_days = StatCard("整工合计", "0 天")
        self.card_hours = StatCard("加班合计", "0 小时")
        self.card_loan = StatCard("本月借支", "0.00 元")
        self.card_wage = StatCard("应发合计", "0.00 元")
        for c in (self.card_person, self.card_days, self.card_hours,
                  self.card_loan, self.card_wage):
            # v1.5.7：卡片不再拉满整条，宽度收到刚够放数字，整排靠左，右边留空
            c.setFixedWidth(STAT_CARD_W)
            row.addWidget(c)
        row.addStretch(1)
        return row

    # ---------------- 表格区 ----------------
    def _build_tables(self):
        wrap = QHBoxLayout()
        wrap.setSpacing(0)
        wrap.setContentsMargins(0, 0, 0, 0)

        # 左：冻结列（v1.5 只留序号 + 姓名，工种/日工资在员工资料和工资明细里看）
        self.left = FrozenTable()
        self.left.setColumnCount(2)
        self.left.setHorizontalHeaderLabels(["序号", "姓名"])
        self.left.setColumnWidth(0, COL_NO_WIDTH)
        self.left.setColumnWidth(1, COL_NAME_WIDTH)
        self.left.setFixedWidth(COL_NO_WIDTH + COL_NAME_WIDTH + 2)
        self.left.setShowGrid(True)
        # 单击只做高亮（不弹窗），双击才打开资料
        self.left.cellClicked.connect(self._on_left_clicked)
        self.left.cellDoubleClicked.connect(self._on_left_double_clicked)
        self.left.setContextMenuPolicy(Qt.CustomContextMenu)
        self.left.customContextMenuRequested.connect(self._show_left_menu)
        self.left.viewport().installEventFilter(self)
        wrap.addWidget(self.left)

        # v1.8.6：两张表的表头高度都钉死成 HEADER_HEIGHT。
        # 之前只让 QSS 自己撑（左 48 / 右 39），两表第一行的 y 差 9px，看着就是"没对齐"。
        for t in (self.left,):
            th_hdr = t.horizontalHeader()
            th_hdr.setFixedHeight(HEADER_HEIGHT)
            th_hdr.setDefaultAlignment(Qt.AlignCenter)
            t.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)

        # 右：日期 + 汇总
        self.right = AttendanceTable()
        # v1.7.0：换成能标周末/今天的表头（QSS 会盖掉 item 底色，只能自己画）
        self.right.setHorizontalHeader(DayHeader(Qt.Horizontal, self.right))
        # v1.4：只上下滚动，绝不出横向滚动条；表头固定不动
        self.right.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.right.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        hh = self.right.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Fixed)   # 列宽由 fit_columns_to_width 统一算
        hh.setStretchLastSection(False)
        hh.setFixedHeight(HEADER_HEIGHT)             # v1.8.6：与左表表头同高，两边行才对齐
        hh.setDefaultAlignment(Qt.AlignCenter)
        self.right.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        hh.setMinimumSectionSize(14)                 # 默认最小 26px，会撑出横向滚动条
        self.right.verticalScrollBar().valueChanged.connect(
            self.left.verticalScrollBar().setValue)
        # v1.9.0：空库时表格中央给引导（不然一整片白，新用户不知道点哪）
        self.empty_hint = QLabel(self.right.viewport())
        self.empty_hint.setObjectName("EmptyHint")
        self.empty_hint.setAlignment(Qt.AlignCenter)
        self.empty_hint.setTextFormat(Qt.RichText)
        self.empty_hint.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.empty_hint.setText(
            "还没有员工<br>"
            "<span style='font-size:15px;color:#9AA6B6'>"
            "点右上角「＋ 新增员工」建档　·　按 F1 看上手流程<br>"
            "数据只存在这台电脑上，不上传、不联网</span>")
        self.empty_hint.setGeometry(0, 0, 10, 10)
        self.empty_hint.hide()
        self.right.viewport().installEventFilter(self)
        # 单击：只选中（并通过 currentCellChanged 同步左侧高亮）
        self.right.cellClicked.connect(self._on_right_clicked)
        # 双击：打开对应窗口
        self.right.cellDoubleClicked.connect(self._on_right_double_clicked)
        # 回车编辑
        self.right.editRequested.connect(self._on_enter_edit)
        # 右键菜单（单元格）
        self.right.setContextMenuPolicy(Qt.CustomContextMenu)
        self.right.customContextMenuRequested.connect(self._show_right_menu)
        # 右键菜单（表头）
        header = self.right.horizontalHeader()
        header.setContextMenuPolicy(Qt.CustomContextMenu)
        header.customContextMenuRequested.connect(self._show_header_menu)
        # 行高亮同步
        self.right.currentCellChanged.connect(self._on_current_cell_changed)
        wrap.addWidget(self.right, 1)

        # v1.5：十字高亮（当前格 → 整行 + 整列淡蓝），左右两表共用同一个坐标
        self.left.cross.set_provider(lambda: (self.right.currentRow(), None))
        self.right.cross.set_provider(
            lambda: (self.right.currentRow(), self.right.currentColumn())
            if self.right.currentRow() >= 0 else None)
        return wrap

    def _build_statusbar(self):
        sb = self.statusBar()
        sb.setFixedHeight(60)                   # v1.8.10：竖向图例 56px，底部条跟着到 60
        sb.showMessage("就绪")
        # 图例常驻左下方，一眼对照颜色
        sb.addPermanentWidget(self.legend_wrap)
        self.lbl_data_dir = QLabel("数据：%s" % os.path.basename(db_mod.DATA_DIR.rstrip("\\/")))
        self.lbl_data_dir.setObjectName("Muted")
        self.lbl_data_dir.setToolTip(db_mod.DATA_DIR)
        sb.addPermanentWidget(self.lbl_data_dir)

    def _msg(self, text, ms=6000, toast=False):
        """轻提示：统一走状态栏，不弹窗；需要更醒目的在右下角再浮一下。"""
        self.statusBar().showMessage(text, ms)
        if toast:
            self._toast_msg(text)

    def _toast_msg(self, text):
        """右下角浮出的小提示（v1.7.0），2 秒自己消失。"""
        if self._toast is None:
            self._toast = Toast(self)
        self._toast.show_text(text)

    # ==============================================================
    # 数据加载 / 渲染
    # ==============================================================
    def reload(self):
        self._refresh_team_combo()
        self.reload_table()

    def _refresh_team_combo(self):
        current = self.combo_team.currentText()
        teams = self.db.get_teams()
        self.combo_team.blockSignals(True)
        self.combo_team.clear()
        self.combo_team.addItem("全部")
        for t in teams:
            self.combo_team.addItem(t)
        idx = self.combo_team.findText(current)
        self.combo_team.setCurrentIndex(idx if idx >= 0 else 0)
        self.combo_team.blockSignals(False)

    def reload_table(self):
        self.year = self.spin_year.value()
        self.month = self.combo_month.currentData() or 1
        self.day_count = db_mod.days_in_month(self.year, self.month)

        keyword = self.edit_search.text().strip()
        team = self.combo_team.currentText() or "全部"
        # v1.5.7：入职日期晚于本月月末的人整行不出现，省得给「还没入职」的日子记考勤
        self.workers = self.db.workers_for_month(
            self.year, self.month, self.db.get_workers(keyword=keyword, team=team))
        # v1.5.8：已经离职的人统一排到最后，在岗的顶在上面看
        active = [w for w in self.workers if self.db.leave_date_of(w) is None]
        left = [w for w in self.workers if self.db.leave_date_of(w) is not None]
        self.workers = active + left
        self.att = self.db.get_month_attendance(self.year, self.month)
        self.summary = {r["worker_id"]: r for r in
                        self.db.month_summary(self.year, self.month, self.workers)}

        self._build_headers()
        self.fit_columns_to_width()      # 先算好列宽，再按列宽决定单元格文字档位
        self._fill_rows()
        self._update_legend()
        self._update_stats()
        self._update_empty_hint()
        self._update_hint_bar()
        self._update_btn_today()

    def _update_empty_hint(self):
        """空库才显示居中引导；一旦有员工就撤掉。"""
        empty = not self.workers
        self.empty_hint.setVisible(empty)
        if empty:
            self.empty_hint.setGeometry(self.right.viewport().rect())

    def eventFilter(self, obj, ev):
        """右表格子区域大小变了，空状态提示跟着重新居中。"""
        if obj is self.right.viewport() and ev.type() == QEvent.Resize:
            if self.empty_hint.isVisible():
                self.empty_hint.setGeometry(self.right.viewport().rect())
        return super().eventFilter(obj, ev)

    def _update_hint_bar(self):
        """v1.7.0：把"为什么表里没人"讲清楚，而不是让用户盯着一片空白猜。"""
        keyword = self.edit_search.text().strip()
        team = self.combo_team.currentText() or "全部"
        if len(self.db.get_workers()) == 0:
            text, kind = ("还没有员工　·　点右上「＋ 新增员工」建档；"
                          "不知道从哪开始就按 F1 看上手流程"), ""
        elif not self.workers and keyword:
            text, kind = ("没找到「%s」　·　换个字试试，或点搜索框右边的 × 清空"
                          % keyword), "warn"
        elif not self.workers and team not in ("", "全部"):
            text, kind = ("「%s」班组这个月没有要显示的人　·　切回「全部」看看"
                          % team), "warn"
        elif not self.workers:
            text, kind = ("这个月没有要显示的人（可能都还没入职或已离职）　·　换个月份看看"), "warn"
        else:
            self.hint_bar.hide()
            return
        self.hint_bar.setText(text)
        self.hint_bar.setProperty("kind", kind)
        self.hint_bar.style().unpolish(self.hint_bar)
        self.hint_bar.style().polish(self.hint_bar)
        self.hint_bar.show()

    def _update_btn_today(self):
        """已经在看本月时，「回到本月」就没意义了，收起来少添乱。"""
        today = date.today()
        here = (self.year, self.month) == (today.year, today.month)
        self.btn_today.setVisible(not here)

    def _build_headers(self):
        # 右侧表头：日期 + 汇总（v1.8.5 去掉「备注」列，把宽度全让给 31 个日期格）
        headers = ["%d" % d for d in range(1, self.day_count + 1)]
        headers += SUMMARY_HEADERS
        self.right.clear()
        self.right.setColumnCount(len(headers))
        self.right.setHorizontalHeaderLabels(headers)
        self.right.setRowCount(0)
        # 日期表头：11-12px、居中，列窄时也能完整显示
        hdr_font = QFont("Microsoft YaHei")
        hdr_font.setPixelSize(14)
        hdr_font.setBold(True)
        for d in range(self.day_count):
            hi = self.right.horizontalHeaderItem(d)
            if hi is not None:
                hi.setFont(hdr_font)
                hi.setTextAlignment(Qt.AlignCenter)

        # v1.8.4：表头 1—31 号不再区分周末/今天，全部同一个底色同一个字色，
        # 只把日期留在鼠标悬停提示里（"12月9日 周三（今天）"）。
        today = date.today()
        names = "一二三四五六日"
        for d in range(1, self.day_count + 1):
            hi = self.right.horizontalHeaderItem(d - 1)
            if hi is None:
                continue
            wd = date(self.year, self.month, d).weekday()
            if (self.year, self.month, d) == (today.year, today.month, today.day):
                hi.setToolTip("%d 月 %d 日　周%s　（今天）" % (self.month, d, names[wd]))
            else:
                hi.setToolTip("%d 月 %d 日　周%s" % (self.month, d, names[wd]))

        for d in range(self.day_count):
            self.right.setColumnWidth(d, COL_DAY_WIDTH)
        base = self.day_count
        for i, w in enumerate(SUMMARY_WIDTHS):
            self.right.setColumnWidth(base + i, w)
        # 汇总列表头也居中（v1.8.8：全表统一居中）
        for i in range(len(SUMMARY_HEADERS)):
            hi = self.right.horizontalHeaderItem(base + i)
            if hi is not None:
                hi.setTextAlignment(Qt.AlignCenter)

        self.left.clearContents()
        self.left.setRowCount(0)

    # --------------------------------------------------------------
    # 列宽自适应：31 日必须全部塞进窗口，绝不出现横向滚动条
    # --------------------------------------------------------------
    def fit_columns_to_width(self):
        """
        先定左侧冻结列、汇总列、备注列宽度，剩余宽度平均分给 31 个日期列。
        日期列夹在 [DAY_MIN_WIDTH, DAY_MAX_WIDTH]；
        宽度不够时先隐藏「备注」列（内容仍然保留在数据库、员工资料和 Excel 里），
        万不得已才让日期列降到 16-22px，此时字号自动缩小 —— 始终不加横向滚动条。
        """
        if self._fitting:
            return
        self._fitting = True
        try:
            self._do_fit()
        finally:
            self._fitting = False

    def _plan_widths(self, avail, sum_w):
        """按给定汇总列宽，算出日期列宽（v1.8.5：没有备注列了，全部宽度给 31 个日期格）。"""
        dc = max(1, self.day_count)
        rest = avail - sum(sum_w) - 2
        day_w = int(rest / dc)
        day_w = max(DAY_MIN_WIDTH, min(DAY_MAX_WIDTH, day_w))
        return day_w

    def _auto_col_widths(self):
        """v1.8.8：序号 / 姓名 / 出勤 / 加班 / 借支 / 应发工资 六列按内容自适应。

        量的是"表头 + 这一列里最宽的那串数字/名字"，再加一点内边距，
        所以列宽刚好够用、不多占一像素；省下来的宽度全部给 31 个日期格。
        """
        base = self.right.font() if hasattr(self, "right") else QFont("Microsoft YaHei")
        fm = QFontMetrics(base)
        bold = QFont(base)
        bold.setBold(True)
        fmb = QFontMetrics(bold)

        def w(text, pad, metrics=None):
            return (metrics or fm).horizontalAdvance(str(text)) + pad

        # 序号：表头两字 vs 最大行号
        no_w = max(44, w("序号", 20), w(len(self.workers) or 1, 20))
        # 姓名：表头两字 vs 最长的名字（名字是加粗的，用粗体量）
        name_w = max(84, w("姓名", 24))
        for wk in self.workers[:300]:
            name_w = max(name_w, w(wk.get("name", ""), 24, fmb))
        name_w = min(name_w, 132)

        # 四个汇总列：表头 + 最宽数字（数字右对齐，末尾还留一个空格）
        cols = [[], [], [], []]
        for sm in self.summary.values():
            cols[0].append("%.1f" % float(sm.get("days", 0)))
            cols[1].append("%.1f" % float(sm.get("overtime", 0)))
            cols[2].append("%.2f" % float(sm.get("loan_deduct", 0)))
            cols[3].append("%.2f" % float(sm.get("total", 0)))
        floors = [48, 48, 52, 88]
        sum_w = []
        for i, head in enumerate(SUMMARY_HEADERS):
            need = max(floors[i], w(head, 26, fmb))
            for v in cols[i][:400]:
                need = max(need, w(v + " ", 18, fmb))
            sum_w.append(min(int(need), 132))
        return int(no_w), int(name_w), sum_w

    def _do_fit(self):
        central = self.centralWidget()
        if central is None:
            return
        inner = self.width() - 28             # 窗口宽度减去左右外边距 14+14
        if inner < 400:
            return

        # 1) 左表两列 + 四个汇总列全部按内容自适应，剩下的宽度全给日期列
        budget = inner - 20                   # 预留纵向滚动条与表格边框
        no_w, name_w, sum_w = self._auto_col_widths()
        left_w = [no_w, name_w]

        for i, w in enumerate(left_w):
            self.left.setColumnWidth(i, w)
        self.left.setFixedWidth(sum(left_w) + 2)

        # 2) 让布局立刻重排，才能拿到右表真实可视宽度
        top = self.layout()
        if top is not None:
            top.activate()
        lay = central.layout()
        if lay is not None:
            lay.activate()
        avail = self.right.viewport().width()
        guess = inner - sum(left_w) - 20      # 预留表格边框与纵向滚动条
        # 窗口「刚 resize 还没重排」时 viewport 会停留在旧宽度（比窗口还宽），
        # 不夹住它，列宽就会被算得过宽，横向溢出、下次再算更宽——死循环。
        limit = self.width() - 31 - sum(left_w)     # 28 外边距 + 左表 2px 边框 + 右表 1px 边框
        if limit > 200:
            avail = min(avail, limit) if avail > 0 else limit
        if avail < 200:
            # 窗口还没显示 / 刚创建时 viewport 尺寸不可信，用算出来的宽度兜底
            avail = max(300, guess)

        dc = max(1, self.day_count)
        base = self.day_count

        # 3) 日期列宽（v1.8.5 起没有备注列，宽度只分给日期 + 4 个汇总列）
        day_w = self._plan_widths(avail, sum_w)
        self._day_width = day_w

        for d in range(dc):
            self.right.setColumnWidth(d, day_w)
        for i, w in enumerate(sum_w):
            self.right.setColumnWidth(base + i, w)

        # 4) 补零头：总宽尽量等于可视宽度（不出缝隙也不被裁切）
        #    多出来的宽度先给日期列（不超过 DAY_MAX_WIDTH），再给备注列
        fixed_sum = sum(sum_w)
        total = day_w * dc + fixed_sum
        residue = avail - total
        if residue > 0:
            i = 0
            while residue > 0:
                col = i % dc
                if self.right.columnWidth(col) >= DAY_MAX_WIDTH:
                    break
                self.right.setColumnWidth(col, self.right.columnWidth(col) + 1)
                residue -= 1
                i += 1
            if residue > 0:
                # 日期列都到顶了，零头一像素一像素地补到最后几列
                # （v1.8.6 修：以前按 residue//tail+1 一列一列加，会多出 10px 把最右列顶出窗口）
                k = 0
                while residue > 0:
                    col = dc - 1 - (k % dc)
                    self.right.setColumnWidth(col, self.right.columnWidth(col) + 1)
                    residue -= 1
                    k += 1
        elif residue < 0:
            i = 0
            guard = 0
            while residue < 0 and guard < dc * 60:
                col = i % dc
                cur = self.right.columnWidth(col)
                if cur > DAY_MIN_WIDTH:
                    self.right.setColumnWidth(col, cur - 1)
                    residue += 1
                i += 1
                guard += 1

        self._last_fit_w = self.width()
        # 5) 日期格文字按当前宽度重排（只改文字，不重建表格）
        self._refresh_day_texts()

        # 4) 收尾校正（v1.8.6）：竖向滚动条出现后视口会窄 ~10px，
        #    这里按真实视口再平一次，既不会压住最后一列，也不留白条
        real = self.right.viewport().width()
        total = sum(self.right.columnWidth(c) for c in range(self.right.columnCount()))
        delta = real - total
        guard = 0
        while delta and guard < 500:
            col = dc - 1 - (guard % dc)
            cur = self.right.columnWidth(col)
            step = 1 if delta > 0 else -1
            if DAY_MIN_WIDTH <= cur + step <= DAY_MAX_WIDTH:
                self.right.setColumnWidth(col, cur + step)
                delta -= step
            guard += 1
        if delta:
            last = self.right.columnCount() - 1
            self.right.setColumnWidth(last, self.right.columnWidth(last) + delta)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.width() and self.width() != self._last_fit_w:
            self._fit_timer.start()      # 60ms 防抖，拖动时不卡

    def showEvent(self, event):
        super().showEvent(event)
        # 首次显示后 viewport 才有真实宽度，补算一次
        QTimer.singleShot(0, self.fit_columns_to_width)
        # 焦点给表格：一是方向键能直接选格子，二是避免工具栏按钮一进来就顶着一圈焦点框
        QTimer.singleShot(30, self.right.setFocus)

    def _day_font(self, lines=2, maxlen=1):
        """v1.8.7：字号按"几行 + 每行几个字"自动收。

        竖排两个字（出/勤）14px；三个字（仅/加/班）13px；
        「加班 +2」第一行是两个字，字号还要保证 2 个字塞得进列宽（1200 宽下 9px）。
        """
        table = {1: 14, 2: 14, 3: 13, 4: 10, 5: 9}
        px = table.get(lines, 9)
        if self._day_width < 24:
            px = min(px, 12)
        elif self._day_width < 30:
            px = min(px, 13)
        if lines >= 3 and self._day_width < 26:
            px = max(8, px - 1)
        # 一行里不止一个字时，按列宽硬收字号，免得两个字挤出格子
        avail = max(10, int(self._day_width) - 4)
        while px > 8 and px * max(1, maxlen) > avail:
            px -= 1
        f = QFont("Microsoft YaHei")
        f.setPixelSize(px)
        return f

    @staticmethod
    def _text_shape(text):
        """返回 (行数, 汉字行最多几个字)。

        v1.8.11：第二行「+3.5」这类纯数字符号行不参与汉字宽度约束，
        否则会把第一行「整工」一起拖成 8px 小字；数字行由绘制层自己缩。
        """
        parts = text.split("\n")
        cjk = [len(x) for x in parts if any("\u4e00" <= ch <= "\u9fff" for ch in x)]
        return max(1, len(parts)), max(1, max(cjk) if cjk else 1)

    def _day_text(self, status, hours=0.0):
        """v1.8.7：格子里的考勤状态竖排、不简写。

        - 一般状态（出勤 / 半天 / 请假 / 缺勤 / 雨休 …）一个字一行；
        - 「班后加班」不写四行了（班/后/加/班 挤成一列），改成两行：
          第一行「加班」，第二行「+小时数」，例如 加班 / +2；
        - 「仅加班」保持三行 仅/加/班 不变。
        """
        if not status or status == "未录":
            return ""
        h = float(hours or 0)
        if status == "班后加班":
            # 班后加班 = 干满一个整工，再加班几小时
            return ("整工\n+%g" % h) if h > 0 else "整工"
        if status == "半工加班":
            # v1.8.12：干了半个工，之后再加班几小时
            return ("半工\n+%g" % h) if h > 0 else "半工"
        if status == "仅加班":
            # 仅加班 = 没算整工，只加了小时
            return ("无工\n+%g" % h) if h > 0 else "无工"
        return "\n".join(status_label(status))

    def _refresh_day_texts(self):
        """列宽变化后只刷新日期格文字，不重建行，避免卡顿。"""
        rows = self.right.rowCount()
        if rows <= 0:
            return
        font = self._day_font()
        for r in range(rows):
            if r >= len(self.workers):
                break
            for day in range(1, self.day_count + 1):
                item = self.right.item(r, day - 1)
                if item is None:
                    continue
                data = item.data(Qt.UserRole) or ("未录", 0.0)
                status, hours = data[0], float(data[1] or 0)
                if status == "__leave__":
                    item.setFont(self._day_font(1))
                    item.setText("离")
                    continue
                if status in ("__prehire__", "__left__"):
                    item.setText("")
                    continue
                text = self._day_text(status, hours)
                lines, maxlen = self._text_shape(text)
                item.setFont(self._day_font(lines, maxlen))
                item.setText(text)

    def _status_brush(self, status):
        return QBrush(QColor(self.db.status_color(status)))

    def _fill_rows(self):
        n = len(self.workers)
        self.left.setRowCount(n)
        self.right.setRowCount(n)
        today = date.today()

        bold = QFont()
        bold.setBold(True)
        bold.setPointSize(11)

        day_font = self._day_font()

        for r, w in enumerate(self.workers):
            self.left.setRowHeight(r, ROW_HEIGHT)
            self.right.setRowHeight(r, ROW_HEIGHT)

            # ---- 左侧冻结列 ----
            item_no = QTableWidgetItem(str(r + 1))
            item_no.setTextAlignment(Qt.AlignCenter)
            item_no.setForeground(QColor(COLORS["muted"]))
            self.left.setItem(r, 0, item_no)

            item_name = QTableWidgetItem(w["name"])
            item_name.setTextAlignment(Qt.AlignCenter)
            item_name.setFont(bold)
            item_name.setForeground(QColor(COLORS["primary"]))
            leave = self.db.leave_date_of(w)
            if leave is not None:
                # v1.5.8：离职改成「在表里标一天」，名字跟着变灰，不再有在职/离职下拉框
                item_name.setForeground(QColor(COLORS["disabled_fg"]))
                item_name.setToolTip("【已离职 %s】%s　双击可查看资料" % (w.get("leave_date", ""), w["name"]))
            else:
                item_name.setToolTip("双击：编辑「%s」的资料与借款；右键：更多操作" % w["name"])
            self.left.setItem(r, 1, item_name)

            # ---- 右侧每日考勤 ----
            # 入职当月的「入职前那几天」留空：不显示状态、不给记考勤、不算工资
            hire_day = self.db.hire_day_in_month(w, self.year, self.month)
            # 离职当月：离职日画一块「离」，之后的日子同样留空
            leave_day = self.db.leave_day_in_month(w, self.year, self.month)
            for day in range(1, self.day_count + 1):
                if hire_day and day < hire_day:
                    item = QTableWidgetItem("")
                    item.setTextAlignment(Qt.AlignCenter)
                    item.setBackground(QBrush(QColor(COLORS["empty_fill"])))
                    item.setData(Qt.UserRole, ("__prehire__", 0.0))
                    item.setToolTip("%s　%d月%d日　未入职（入职日期 %s）"
                                    % (w["name"], self.month, day, w.get("hire_date", "")))
                    self.right.setItem(r, day - 1, item)
                    continue

                if leave_day and day == leave_day:
                    # 离职日：一块深灰「离」色块，和状态色块同形状（v1.5.8）
                    item = QTableWidgetItem("离")
                    item.setTextAlignment(Qt.AlignCenter)
                    item.setBackground(QBrush(QColor(LEAVE_COLOR)))
                    item.setForeground(QColor("#FFFFFF"))
                    item.setFont(self._day_font(1))
                    item.setData(Qt.UserRole, ("__leave__", 0.0))
                    item.setToolTip("%s　%d月%d日　离职（这天起不在职，之后不再计入工资）\n"
                                    "右键可以取消离职标记" % (w["name"], self.month, day))
                    self.right.setItem(r, day - 1, item)
                    continue

                if leave_day and day > leave_day:
                    item = QTableWidgetItem("")
                    item.setTextAlignment(Qt.AlignCenter)
                    item.setBackground(QBrush(QColor(COLORS["empty_fill"])))
                    item.setData(Qt.UserRole, ("__left__", 0.0))
                    item.setToolTip("%s　%d月%d日　已离职（离职日 %s）"
                                    % (w["name"], self.month, day, w.get("leave_date", "")))
                    self.right.setItem(r, day - 1, item)
                    continue

                rec = self.att.get((w["id"], day))
                status = rec["status"] if rec else "未录"
                hours = float(rec["overtime_hours"]) if rec else 0.0
                note = rec["note"] if rec else ""

                text = self._day_text(status, hours)

                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                # v1.8.2：今天那列的"淡暖底"整个撤掉——表头已经是一块实色橙，
                # 格子里再叠一层米黄，竖着看就是一道洗不掉的杂色。空着就是白的。
                item.setBackground(self._status_brush(status))
                item.setForeground(QColor(COLORS["text"]))
                item.setFont(self._day_font(*self._text_shape(text)) if text else day_font)
                item.setData(Qt.UserRole, (status, hours))   # 原始值，列宽变化时重排文字用
                tip = ["%s　%d月%d日　%s" % (w["name"], self.month, day, status)]
                if hours:
                    tip.append("加班 %g 小时" % hours)
                if note:
                    tip.append("备注：%s" % note)
                tip.append("双击编辑；右键快捷设置 / 复制 / 批量")
                item.setToolTip("\n".join(tip))
                self.right.setItem(r, day - 1, item)

            # ---- 汇总列 ----
            s = self.summary.get(w["id"], {})
            base = self.day_count
            summary_cells = [
                ("%.1f" % s.get("days", 0), COLORS["text"]),
                ("%.1f" % s.get("overtime", 0), COLORS["text"]),
                ("%.2f" % float(s.get("loan_deduct", 0)), COLORS["danger"]
                 if (s.get("loan_deduct") or 0) else COLORS["muted"]),
                ("%.2f" % float(s.get("total", 0)), COLORS["primary"]),
            ]
            for i, (text, color) in enumerate(summary_cells):
                # v1.8.8：全部居中（v1.8.6 的右对齐已按需求撤回）
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                item.setFont(bold)
                item.setForeground(QColor(color))
                item.setToolTip("双击：查看本月构成说明；右键：更多操作")
                self.right.setItem(r, base + i, item)

    def _vchip_label(self, name, color, color_text):
        """v1.8.7：图例小方块做成竖向窄条，字数决定字号，字也竖着排。"""
        txt = chip_text(name)
        chip = QLabel(txt)
        chip.setAlignment(Qt.AlignCenter)
        lines = txt.split("\n")
        maxlen = max(len(x) for x in lines)
        px = 14 if maxlen == 1 else 12
        if len(lines) >= 3:
            px = min(px, 11)
        tw = max(19, px * maxlen + 11)
        th_ = max(46, len(lines) * (px + 3) + 14)
        chip.setFixedSize(tw, th_)
        chip.setStyleSheet(
            "background:%s; color:%s; border:1px solid #C8D4E0;"
            "border-radius:4px; font-size:%dpx;" % (color, color_text, px))
        tip = {"班后加班": "班后加班：整工 + 加班小时（格子里写「整工 / +2」）",
               "仅加班": "仅加班：不算整工，只算加班小时（格子里写「无工 / +2」）",
               "出勤": "出勤（表里显示「整工」）",
               "半天": "半天（表里显示「半工」）"}.get(name, name)
        chip.setToolTip(tip)
        return chip

    def _update_legend(self):
        while self.legend_layout.count():
            it = self.legend_layout.takeAt(0)
            wgt = it.widget()
            if wgt:
                wgt.deleteLater()

        cap = QLabel("图例")
        cap.setObjectName("Muted")
        self.legend_layout.addWidget(cap)
        # v1.8.7：图例也改成竖条——和表格里的格子一个形状：竖着写、竖着贴
        for name, color in self.db.status_map().items():
            if name == "未录":
                continue
            self.legend_layout.addWidget(self._vchip_label(name, color,
                                                           COLORS["text"]))

        # v1.5.8：离职不是考勤状态，是「某天起不在职」的标记，单独一个图例
        chip = self._vchip_label("离职", LEAVE_COLOR, "#FFFFFF")
        chip.setToolTip("在考勤表里右键某一天 →「设为离职日」，那天显示「离」")
        self.legend_layout.addWidget(chip)

    def _update_stats(self):
        total_days = sum(float(s.get("days", 0)) for s in self.summary.values())
        total_hours = sum(float(s.get("overtime", 0)) for s in self.summary.values())
        total_loan = sum(float(s.get("loan_deduct", 0)) for s in self.summary.values())
        total_wage = sum(float(s.get("total", 0)) for s in self.summary.values())

        self.lbl_month_badge.setText("%d年%d月" % (self.year, self.month))
        self.lbl_table_month.setText("%d 年 %d 月" % (self.year, self.month))
        self.card_person.set_value("%d 人" % len(self.workers))
        self.card_days.set_value("%.1f 天" % total_days)
        self.card_hours.set_value("%.1f 小时" % total_hours)
        self.card_loan.set_value("%.2f 元" % total_loan)
        self.card_wage.set_value("%.2f 元" % total_wage)

    # ==============================================================
    # 点击 / 双击
    # ==============================================================
    def eventFilter(self, obj, event):
        """两件事：
        1) 左侧冻结表上的滚轮转发给右侧主表，保证两表同步滚动；
        2) v1.8.1 —— 点表格外面的任何地方（空白、统计卡、标题、工具栏），
           把表格的选中 / 当前格清掉，十字高亮随之消失，屏幕上不留"假选中"。
        """
        et = event.type()
        if obj is self.left.viewport() and et == QEvent.Wheel:
            bar = self.right.verticalScrollBar()
            bar.setValue(bar.value() - event.angleDelta().y() // 120 * 40)
            return True
        if et == QEvent.MouseButtonPress and isinstance(obj, QWidget):
            try:
                if obj.window() is self and not self._in_tables(obj):
                    self._clear_pick()
            except Exception:
                pass
        return super().eventFilter(obj, event)

    def _col_kind(self, col):
        """判断右侧表格某一列是什么类型。"""
        if 0 <= col < self.day_count:
            return "day"
        offset = col - self.day_count
        return {SUM_DAYS: "days", SUM_HOURS: "hours",
                SUM_LOAN: "loan", SUM_WAGE: "wage"}.get(offset, "other")

    def _sync_left_selection(self, row):
        if 0 <= row < self.left.rowCount() and self.left.currentRow() != row:
            self.left.selectRow(row)

    def _on_current_cell_changed(self, row, _col, _prev_row, _prev_col):
        self._sync_left_selection(row)
        # 十字高亮要整行整列重画，所以直接刷两个视口（行数几十行，开销可忽略）
        self.right.viewport().update()
        self.left.viewport().update()
        self._show_cell_context(row, _col)

    def _show_cell_context(self, row, col):
        """v1.7.0：状态栏跟着选中的格子说话，告诉人"这里能干什么"。"""
        bar = self.statusBar()
        if not (0 <= row < len(self.workers)) or col < 0:
            bar.showMessage("就绪　·　单击选中　·　双击编辑")
            return
        w = self.workers[row]
        kind = self._col_kind(col)
        if kind == "day":
            rec = self.att.get((w["id"], col + 1)) or {}
            st = rec.get("status") or "未录"
            hours = float(rec.get("overtime_hours") or 0)
            extra = "，加班 %g 小时" % hours if hours else ""
            bar.showMessage("%s　·　%d月%d日　%s%s　·　双击改这一天的考勤　·　右键批量/快捷设置"
                            % (w["name"], self.month, col + 1, st, extra))
        elif kind == "wage":
            bar.showMessage("%s　·　本月应发 %s 元　·　双击打工资明细"
                            % (w["name"], self.right.item(row, col).text()
                               if self.right.item(row, col) else "0.00"))
        else:
            bar.showMessage("%s　·　%d月汇总（出勤/加班/借支/应发）　·　双击看本月明细"
                            % (w["name"], self.month))

    # ---------- 单击：只选中 ----------
    def _on_left_clicked(self, row, col):
        if 0 <= row < len(self.workers):
            self.right.selectRow(row)

    def _on_right_clicked(self, row, col):
        if 0 <= row < len(self.workers):
            self._sync_left_selection(row)

    # ---------- 双击：打开 ----------
    def _on_left_double_clicked(self, row, col):
        if row < 0 or row >= len(self.workers):
            self._msg("这一行还没有员工，点右上「＋ 新增员工」先建档")
            return
        self.open_worker(self.workers[row]["id"])

    def _on_right_double_clicked(self, row, col):
        if row < 0 or row >= len(self.workers):
            self._msg("请先录入员工资料（点右上「＋ 新增员工」）")
            return
        kind = self._col_kind(col)
        if kind == "day":
            self.open_attendance(row, col + 1)
        elif kind == "wage":
            self.open_salary()
        elif kind in ("days", "hours", "loan"):
            self._open_month_detail(row, kind)

    def _on_enter_edit(self, row, col):
        """回车编辑当前格（保持原行为）。"""
        if row < 0 or row >= len(self.workers):
            return
        kind = self._col_kind(col)
        if kind == "day":
            self.open_attendance(row, col + 1)
        elif kind == "wage":
            self.open_salary()
        elif kind in ("days", "hours", "loan"):
            self._open_month_detail(row, kind)

    # ==============================================================
    # 右键菜单：日期单元格
    # ==============================================================
    def _selected_day_cells(self):
        """当前选中的所有日期格 [(row, day), ...]（去重、只保留有效行）。"""
        cells = []
        seen = set()
        for rng in self.right.selectedRanges():
            for r in range(rng.topRow(), rng.bottomRow() + 1):
                if not (0 <= r < len(self.workers)):
                    continue
                for c in range(rng.leftColumn(), rng.rightColumn() + 1):
                    if 0 <= c < self.day_count and (r, c) not in seen:
                        seen.add((r, c))
                        cells.append((r, c + 1))
        return cells

    def _show_right_menu(self, pos):
        item = self.right.itemAt(pos)
        if item is None:
            self._show_empty_menu(self.right.viewport().mapToGlobal(pos))
            return
        row, col = item.row(), item.column()
        if row < 0 or row >= len(self.workers):
            self._show_empty_menu(self.right.viewport().mapToGlobal(pos))
            return
        kind = self._col_kind(col)
        global_pos = self.right.viewport().mapToGlobal(pos)
        if kind == "day":
            self._menu_day_cell(row, col, global_pos)
        elif kind in ("days", "hours", "loan", "wage"):
            self._menu_summary(row, col, global_pos)
        else:
            self._menu_worker(row, global_pos)

    def _show_empty_menu(self, global_pos):
        """点在空白区域：只给最基础的两个动作。"""
        menu = ContextMenu(self)
        menu.item("新增员工…", "add")
        menu.item("刷新", "refresh")
        key = menu.pick(global_pos)
        if key == "add":
            self.add_worker()
        elif key == "refresh":
            self.reload()

    def _build_day_menu(self, row, col):
        """日期单元格菜单（分四组）。"""
        worker = self.workers[row]
        day = col + 1
        rec = self.att.get((worker["id"], day)) or {}
        status = rec.get("status") or "未录"
        multi = len(self._selected_day_cells()) >= 2

        menu = ContextMenu(self)
        # 第一行：编辑
        menu.item("编辑考勤…　（%s　%d月%d日　%s）" % (
            worker["name"], self.month, day, status), "edit")
        # 第二行（v1.8.2 上调）：批量填充。拖选一片再右键时它是最常用的动作，
        # 原来埋在第 4 条下面，得往下找；没拖选时置灰并说明怎么用。
        n_sel = len(self._selected_day_cells())
        menu.item(("批量填充选中的 %d 格…" % n_sel) if multi else "批量填充…（先拖选几格）",
                  "batch", enabled=multi)
        menu.gap()
        # 第二组：快捷设置状态
        menu.header("快捷设为")
        for name in self.db.status_names():
            if name == "未录":
                continue
            if name in ("班后加班", "半工加班", "仅加班", "加班"):
                # 两种加班都要再填小时
                menu.item(menu_text(name), "set_ot:%s" % name)
            else:
                menu.item(menu_text(name), "set:%s" % name)
        menu.gap()
        # 第三组：清空 / 批量 / 复制 / 粘贴
        menu.item("清空该单元格", "clear")
        menu.item("复制该单元格", "copy")
        menu.item("粘贴到选中单元格", "paste",
                  enabled=multi and self._clip is not None)
        menu.gap()
        # 第四组：离职标记（v1.5.8：离职只在表里标，不在员工资料里选）
        if self._is_leave_day(worker, day):
            menu.item("取消离职标记（恢复在职）", "leave_clear")
        else:
            menu.item("设为离职日（这天起不在职）", "leave_set")
        menu.gap()
        # 第五组：员工
        menu.item("查看该员工资料", "worker")
        menu.item("查看该员工本月借支", "loans")
        return menu

    def _menu_day_cell(self, row, col, global_pos):
        day = col + 1
        key = self._build_day_menu(row, col).pick(global_pos)
        if not key:
            return
        worker = self.workers[row]
        if key == "edit":
            self.open_attendance(row, day)
        elif key.startswith("set_ot"):
            status = key.split(":", 1)[1] if ":" in key else "仅加班"
            hours = self._ask_overtime(row, day, title="设为%s" % status)
            if hours is not None:
                self._quick_set(row, day, status, hours)
        elif key.startswith("set:"):
            self._quick_set(row, day, key.split(":", 1)[1])
        elif key == "clear":
            self._clear_day(row, day)
        elif key == "batch":
            self._batch_fill_dialog()
        elif key == "copy":
            self._copy_cell(row, col)
        elif key == "paste":
            self._paste_cells()
        elif key == "worker":
            self.open_worker(worker["id"])
        elif key == "loans":
            self.open_worker(worker["id"], tab=1)
        elif key == "leave_set":
            self._set_leave_day(row, day)
        elif key == "leave_clear":
            self._clear_leave_day(row)

    # ==============================================================
    # 右键菜单：姓名列
    # ==============================================================
    def _show_left_menu(self, pos):
        row = self.left.rowAt(pos.y())
        if row < 0 or row >= len(self.workers):
            self._show_empty_menu(self.left.viewport().mapToGlobal(pos))
            return
        self._menu_worker(row, self.left.viewport().mapToGlobal(pos))

    def _build_worker_menu(self, row):
        """姓名列菜单。"""
        worker = self.workers[row]
        menu = ContextMenu(self)
        menu.item("编辑员工资料…　（%s）" % worker["name"], "edit")
        menu.item("管理借款记录…", "loans")
        menu.item("复制姓名", "copy_name")
        menu.gap()
        menu.item("新增员工…", "add")
        menu.danger("删除该员工", "delete")
        menu.gap()
        menu.item("查看该员工本月考勤汇总", "summary")
        return menu

    def _menu_worker(self, row, global_pos):
        worker = self.workers[row]
        key = self._build_worker_menu(row).pick(global_pos)
        if not key:
            return
        if key == "edit":
            self.open_worker(worker["id"])
        elif key == "loans":
            self.open_worker(worker["id"], tab=1)
        elif key == "copy_name":
            self._copy_text(worker["name"], "姓名")
        elif key == "add":
            self.add_worker()
        elif key == "delete":
            self._delete_worker(worker)
        elif key == "summary":
            self._open_month_detail(row, "days")

    # ==============================================================
    # 右键菜单：汇总列
    # ==============================================================
    def _build_summary_menu(self, row, col):
        item = self.right.item(row, col)
        value = item.text() if item else ""
        menu = ContextMenu(self)
        menu.item("查看本月工资明细…", "salary")
        menu.item("导出当前月工资明细 Excel…", "export")
        menu.item("复制该数值（%s）" % value, "copy")
        return menu

    def _menu_summary(self, row, col, global_pos):
        item = self.right.item(row, col)
        value = item.text() if item else ""
        key = self._build_summary_menu(row, col).pick(global_pos)
        if not key:
            return
        if key == "salary":
            self.open_salary()
        elif key == "export":
            self.export_salary_excel()
        elif key == "copy":
            self._copy_text(value, "数值")

    # ==============================================================
    # 右键菜单：表头
    # ==============================================================
    def _build_header_menu(self, day):
        menu = ContextMenu(self)
        menu.header("%d月%d日（整列 %d 人）" % (self.month, day, len(self.workers)))
        menu.item("本列全部设为整工", "col:出勤")
        menu.item("本列批量填充…", "col_batch")
        menu.item("本列全部清空", "col_clear")
        return menu

    def _show_header_menu(self, pos):
        header = self.right.horizontalHeader()
        section = header.logicalIndexAt(pos)
        if not (0 <= section < self.day_count):
            return
        day = section + 1
        key = self._build_header_menu(day).pick(header.mapToGlobal(pos))
        if not key:
            return
        if key == "col:出勤":
            self._col_set(day, "出勤")
        elif key == "col_batch":
            self._col_batch(day)
        elif key == "col_clear":
            self._col_clear(day)

    # ==============================================================
    # 写入动作（全部走这里，保证颜色和统计条一起刷新）
    # ==============================================================
    def _date_str(self, day):
        return "%04d-%02d-%02d" % (self.year, self.month, day)

    def _prehire_day(self, row, day):
        """这一格是不是「还没入职」的空档（v1.5.7：入职前不给记任何考勤）。"""
        if not (0 <= row < len(getattr(self, "workers", []))):
            return False
        hire_day = self.db.hire_day_in_month(self.workers[row], self.year, self.month)
        return bool(hire_day and day < hire_day)

    def _is_leave_day(self, worker, day):
        """这一天是不是该员工的离职日（离职标记，v1.5.8）。"""
        leave = self.db.leave_date_of(worker)
        return bool(leave and (leave.year, leave.month, leave.day) ==
                    (self.year, self.month, day))

    def _after_leave_day(self, worker, day):
        """离职日之后的日子（已不在职，不给记考勤）。"""
        leave = self.db.leave_day_in_month(worker, self.year, self.month)
        return bool(leave and day > leave)

    def _set_leave_day(self, row, day):
        """把某天设为离职日：那天显示「离」，之后的日子留空、后面的月份不再出现。"""
        if self._warn_prehire(row, day):
            return
        w = self.workers[row]
        old = w.get("leave_date") or ""
        tip = "把「%s」的离职日标记为 %d 年 %d 月 %d 日 吗？\n\n" \
              "• 这天格子会显示「离」\n" \
              "• 这天之后不再计入出勤和工资\n" \
              "• 之后的月份他不再出现在考勤表里\n\n" \
              "（随时可以右键「取消离职标记」恢复）" % (w["name"], self.year, self.month, day)
        if old:
            tip += "\n\n原来的离职日期是 %s，会被替换。" % old
        if not confirm(self, tip, "设为离职日"):
            return
        try:
            self.db.set_leave_date(w["id"], self._date_str(day))
            self.db.conn.commit()
        except Exception as e:
            self.db.conn.rollback()
            error(self, "保存失败：%s" % e)
            return
        self.reload_table()
        self._msg("已标记「%s」%d月%d日 离职" % (w["name"], self.month, day), toast=True)

    def _clear_leave_day(self, row):
        w = self.workers[row]
        if not confirm(self, "取消「%s」的离职标记吗？\n取消后他重新按在职计算。" % w["name"],
                       "取消离职"):
            return
        try:
            self.db.clear_leave_date(w["id"])
            self.db.conn.commit()
        except Exception as e:
            self.db.conn.rollback()
            error(self, "取消失败：%s" % e)
            return
        self.reload_table()
        self._msg("已取消「%s」的离职标记" % w["name"], toast=True)

    def _warn_left(self, row, day):
        """员工已经离职（离职日及以后）时给出提示，并返回 True 表示已拦下。"""
        if not (0 <= row < len(getattr(self, "workers", []))):
            return False
        w = self.workers[row]
        leave_day = self.db.leave_day_in_month(w, self.year, self.month)
        if not (leave_day and day >= leave_day):
            return False
        if day == leave_day:
            self._msg("「%s」%d月%d日 是离职日（只是标记）；右键可以取消离职"
                      % (w["name"], self.month, day))
        else:
            self._msg("「%s」%d月%d日 已经离职了，不用再记考勤" % (w["name"], self.month, day))
        return True

    def _warn_prehire(self, row, day):
        """提示「该员工还没入职」，并返回 True 表示已拦下。"""
        if not self._prehire_day(row, day):
            return False
        w = self.workers[row]
        self._msg("「%s」是 %s 才入职的，%d月%d日 这之前不用记考勤"
                  % (w["name"], w.get("hire_date") or "—", self.month, day))
        return True

    def _save_cell(self, worker, day, status, hours=0.0, note=""):
        date_str = self._date_str(day)
        # v1.5.7：入职前的日子一律不写库（整列填充 / 粘贴也不会把空档写脏）
        hire_day = self.db.hire_day_in_month(worker, self.year, self.month)
        if hire_day and day < hire_day:
            return
        # v1.5.8：离职日及以后同样不写库（离职是标记，不是状态）
        leave_day = self.db.leave_day_in_month(worker, self.year, self.month)
        if leave_day and day >= leave_day:
            return
        if status in (None, "", "未录"):
            self.db.clear_attendance(worker["id"], date_str)
        else:
            self.db.save_attendance(worker["id"], date_str, status, hours, note)

    def _commit_and_refresh(self):
        try:
            self.db.conn.commit()
        except Exception as e:
            error(self, "保存失败：%s" % e)
            return False
        self.reload_table()
        return True

    def _quick_set(self, row, day, status, hours=0.0, note=""):
        if self._warn_prehire(row, day):
            return
        worker = self.workers[row]
        self._save_cell(worker, day, status, hours, note)
        if not self._commit_and_refresh():
            return
        label = "未录（已清空）" if status == "未录" else status
        if hours:
            label = "%s %g 小时" % (label, hours)
        self._msg("已设为「%s」：%s　%d月%d日" % (label, worker["name"], self.month, day), toast=True)

    def _ask_overtime(self, row, day, title="设为仅加班"):
        worker = self.workers[row]
        rec = self.att.get((worker["id"], day)) or {}
        default = float(rec.get("overtime_hours") or 0) or self._last_overtime
        dlg = HoursDialog(default, title,
                          "%s　%d月%d日" % (worker["name"], self.month, day), self)
        if dlg.exec() != QDialog.Accepted:
            return None
        self._last_overtime = dlg.value()
        return dlg.value()

    def _clear_day(self, row, day):
        worker = self.workers[row]
        self._save_cell(worker, day, "未录")
        if self._commit_and_refresh():
            self._msg("已清空：%s　%d月%d日" % (worker["name"], self.month, day), toast=True)

    def _copy_cell(self, row, col):
        if not (0 <= col < self.day_count) or row >= len(self.workers):
            return
        worker = self.workers[row]
        rec = self.att.get((worker["id"], col + 1)) or {}
        status = rec.get("status") or "未录"
        hours = float(rec.get("overtime_hours") or 0)
        self._clip = {"status": status, "overtime_hours": hours}
        label = "未录" if status == "未录" else status
        if hours:
            label = "%s，加班 %g 小时" % (label, hours)
        self._msg("已复制「%s」；选中多个格子后右键可粘贴" % label)

    def _paste_cells(self):
        if not self._clip:
            self._msg("剪贴板里还没有考勤数据，先右键「复制该单元格」")
            return
        cells = self._selected_day_cells()
        if len(cells) < 2:
            self._msg("请先拖拽选中多个日期格，再右键粘贴")
            return
        status = self._clip["status"]
        hours = self._clip["overtime_hours"]
        for r, day in cells:
            self._save_cell(self.workers[r], day, status, hours)
        if self._commit_and_refresh():
            self._msg("已把「%s」粘贴到 %d 个格子" % (
                "未录" if status == "未录" else status, len(cells)), toast=True)

    def _batch_fill_dialog(self):
        cells = self._selected_day_cells()
        if len(cells) < 2:
            self._msg("请先按住左键拖拽选中多个日期格，再右键批量填充")
            return
        dlg = BatchFillDialog(self.db, len(cells), self)
        if dlg.exec() != QDialog.Accepted:
            return
        data = dlg.data()
        label = "清空" if data["clear"] else data["status"]
        extra = "，加班 %g 小时" % data["overtime_hours"] if data["overtime_hours"] else ""
        if not confirm(self, "确定把选中的 %d 个格子填充为「%s」%s 吗？\n原有记录会被覆盖。" % (
                len(cells), label, extra), "批量填充"):
            return
        for r, day in cells:
            self._save_cell(self.workers[r], day, data["status"],
                            data["overtime_hours"], data["note"])
        if self._commit_and_refresh():
            self._msg("已批量填充 %d 个格子为「%s」" % (len(cells), label), toast=True)

    def _col_set(self, day, status):
        if not self.workers:
            self._msg("还没有员工，先新增员工")
            return
        if not confirm(self, "把 %d月%d日 这一列 %d 人全部设为「%s」吗？\n已有记录会被覆盖。" % (
                self.month, day, len(self.workers), status), "整列设置"):
            return
        for w in self.workers:
            self._save_cell(w, day, status)
        if self._commit_and_refresh():
            self._msg("已把 %d月%d日 整列设为「%s」" % (self.month, day, status), toast=True)

    def _col_clear(self, day):
        if not self.workers:
            self._msg("还没有员工，先新增员工")
            return
        if not confirm(self, "把 %d月%d日 这一列 %d 人的考勤全部清空吗？\n清空后无法恢复。" % (
                self.month, day, len(self.workers)), "整列清空"):
            return
        for w in self.workers:
            self._save_cell(w, day, "未录")
        if self._commit_and_refresh():
            self._msg("已清空 %d月%d日 整列" % (self.month, day), toast=True)

    def _col_batch(self, day):
        if not self.workers:
            self._msg("还没有员工，先新增员工")
            return
        dlg = BatchFillDialog(self.db, len(self.workers), self)
        if dlg.exec() != QDialog.Accepted:
            return
        data = dlg.data()
        label = "清空" if data["clear"] else data["status"]
        if not confirm(self, "把 %d月%d日 这一列 %d 人全部填充为「%s」吗？\n已有记录会被覆盖。" % (
                self.month, day, len(self.workers), label), "整列填充"):
            return
        for w in self.workers:
            self._save_cell(w, day, data["status"],
                            data["overtime_hours"], data["note"])
        if self._commit_and_refresh():
            self._msg("已把 %d月%d日 整列填充为「%s」" % (self.month, day, label), toast=True)

    # ==============================================================
    # 考勤编辑
    # ==============================================================
    def open_attendance(self, row, day):
        if self._warn_prehire(row, day) or self._warn_left(row, day):
            return
        worker = self.workers[row]
        date_str = self._date_str(day)
        rec = self.db.get_attendance_one(worker["id"], date_str) or {}
        day_info = {
            "date": date_str,
            "day": day,
            "status": rec.get("status") or "未录",
            "overtime_hours": rec.get("overtime_hours") or 0,
            "note": rec.get("note") or "",
        }
        dlg = AttendanceDialog(self.db, worker, day_info, self)
        if dlg.exec() == QDialog.Accepted and dlg.result_data:
            data = dlg.result_data
            if data["clear"]:
                self.db.clear_attendance(worker["id"], data["date"])
            else:
                self.db.save_attendance(worker["id"], data["date"], data["status"],
                                        data["overtime_hours"], data["note"])
            self.db.conn.commit()
            self.reload_table()
            self._msg("已保存：%s　%s　%s" % (
                worker["name"], date_str, "清空" if data["clear"] else data["status"]), toast=True)

    # ==============================================================
    # 员工 / 工资 / 设置
    # ==============================================================
    def add_worker(self):
        dlg = WorkerDialog(self.db, None, self)
        dlg.exec()
        self.reload()
        if dlg.saved:
            self._msg("员工已保存", toast=True)

    def open_worker(self, worker_id, tab=0):
        dlg = WorkerDialog(self.db, worker_id, self, tab=tab)
        dlg.exec()
        self.reload()
        if dlg.saved:
            self._msg("员工资料已更新", toast=True)

    def _delete_worker(self, worker):
        if not confirm(self, "确定删除「%s」吗？\n\n"
                             "会同时删除该员工的全部考勤记录、借款记录和工资调整，"
                             "删除后无法恢复。" % worker["name"], "删除员工"):
            return
        try:
            self.db.delete_worker(worker["id"])
            self.db.conn.commit()
        except Exception as e:
            error(self, "删除失败：%s" % e)
            return
        self.reload()
        self._msg("已删除员工：%s（考勤、借款一并删除）" % worker["name"])

    def _open_month_detail(self, row, kind="days"):
        worker = self.workers[row]
        dlg = MonthDetailDialog(self.db, worker, self.year, self.month,
                                self.summary.get(worker["id"], {}), kind, self)
        dlg.exec()
        if dlg.open_salary:
            self.open_salary()

    def open_salary(self):
        dlg = SalaryDialog(self.db, self.year, self.month, self)
        dlg.exec()
        self.reload_table()
        self._msg("工资核算已刷新（%d年%d月）" % (self.year, self.month))

    def open_settlement(self):
        """年度结算：1-12 月逐月应发 / 借支 / 是否已结，可标记结算并导出。"""
        dlg = SettlementDialog(self.db, self.year, self)
        dlg.exec()
        self.reload_table()
        self._msg("结算记录已更新（%d 年）" % self.year)

    def open_settings(self):
        dlg = SettingsDialog(self.db, self)
        if dlg.exec() == QDialog.Accepted:
            self.reload()
            self._msg("设置已保存并生效")

    def _copy_text(self, text, what="内容"):
        QApplication.clipboard().setText(text or "")
        self._msg("已复制%s：%s" % (what, text))

    # ==============================================================
    # 保存 / 导出 / 备份
    # ==============================================================
    def save_all(self):
        try:
            self.db.conn.commit()
            self.dirty = False
            self.reload_table()
            self._msg("已保存（%s）" % date.today().strftime("%H:%M:%S"), toast=True)
        except Exception as e:
            error(self, "保存失败：%s" % e)

    def export_excel(self):
        desktop = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation) or os.getcwd()
        name = excel_export.default_export_name("attendance", self.year, self.month)
        path, _ = QFileDialog.getSaveFileName(
            self, "导出本月考勤表", os.path.join(desktop, name), "Excel 文件 (*.xlsx)")
        if not path:
            return
        try:
            excel_export.export_attendance(self.db, self.year, self.month, path)
            self._msg("考勤表已导出：%s" % path, 10000)
        except Exception as e:
            error(self, "导出失败：%s" % e)

    def export_salary_excel(self):
        desktop = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation) or os.getcwd()
        name = excel_export.default_export_name("salary", self.year, self.month)
        path, _ = QFileDialog.getSaveFileName(
            self, "导出本月工资明细", os.path.join(desktop, name), "Excel 文件 (*.xlsx)")
        if not path:
            return
        try:
            excel_export.export_salary(self.db, self.year, self.month, path)
            self._msg("工资明细已导出：%s" % path, 10000)
        except Exception as e:
            error(self, "导出失败：%s" % e)

    def backup_db(self):
        try:
            path = self.db.backup()
            self._msg("数据库已备份：%s" % path, 10000, toast=True)
        except Exception as e:
            error(self, "备份失败：%s" % e)

    # ==============================================================
    # 月份切换 / 锁屏 / 关闭
    # ==============================================================
    def _goto_current_month(self):
        today = date.today()
        self._set_month(today.year, today.month)

    def _set_month(self, year, month):
        """程序化切月（箭头按钮 / 快捷键 / 回到本月 都走这里）。"""
        self.spin_year.blockSignals(True)
        self.combo_month.blockSignals(True)
        self.spin_year.setValue(year)
        self.combo_month.setCurrentIndex(month - 1)
        self.spin_year.blockSignals(False)
        self.combo_month.blockSignals(False)
        if (year, month) != (self.year, self.month):
            self.reload_table()
        else:
            self.reload_table()

    def _shift_month(self, delta):
        """上一个月 / 下一个月（v1.7.0：Ctrl+← / Ctrl+→ 也能用）。"""
        y, m = self.year, self.month + delta
        while m < 1:
            m += 12
            y -= 1
        while m > 12:
            m -= 12
            y += 1
        self._set_month(y, m)
        self._msg("已切到 %d 年 %d 月" % (self.year, self.month), 2500)

    def open_guide(self):
        """F1 / 工具栏「怎么用？」：上手流程 + 快捷键。"""
        GuideDialog(self).exec()

    def lock_screen(self):
        from login import LoginDialog
        self.hide()
        dlg = LoginDialog(self.db, None, locked=True)
        if dlg.exec() == QDialog.Accepted:
            self.showMaximized()
            self.reload()
            self._msg("已解锁")
        else:
            self.close()

    def closeEvent(self, event):
        if self.dirty:
            ret = QMessageBox.question(
                self, "有未保存的修改", "还有未保存的修改，确定要退出吗？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ret != QMessageBox.Yes:
                event.ignore()
                return
        event.accept()
