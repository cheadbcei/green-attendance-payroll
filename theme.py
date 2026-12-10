# -*- coding: utf-8 -*-
"""
主题与通用控件（UI 统一规范）
============================
所有颜色、字号、间距、QSS 样式都集中在本文件，其他文件不再写样式。
风格：蓝灰商务风，大字体、高对比、硬朗，适合工地现场。

外部只需：
    from theme import build_stylesheet, button, StatCard, FrozenTable, AttendanceTable, COLORS

    # 程序启动时（QApplication 之后）：
    from utils import generate_arrow_icon, qss_url
    app.setStyleSheet(build_stylesheet(qss_url(generate_arrow_icon())))

注意：QSS 是写在 Python 代码里的字符串，打包成 exe 不会因为路径问题丢失；
下拉箭头图片是运行时用 QPainter 生成的，同样不依赖任何外部资源文件。
"""

import os
from string import Template

from PySide6.QtCore import Qt, Signal, QSize, QTimer, QPoint, QPointF, QRect, QRectF
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPalette, QBrush
from PySide6.QtWidgets import (
    QFrame, QLabel, QPushButton, QTableWidget, QHeaderView, QAbstractItemView,
    QVBoxLayout, QHBoxLayout, QSizePolicy, QStyledItemDelegate, QStyleOptionViewItem,
    QStyle,
)

# ==================================================================
# 一、基本信息
# ==================================================================

APP_TITLE = "绿化工程考勤工资管理"
APP_VERSION = "1.10.0"

# v1.5.8：离职标记的颜色（考勤表里那块「离」）
LEAVE_COLOR = "#7A8794"

# ==================================================================
# 二、设计令牌（Design Tokens）
# ==================================================================

COLORS = {
    "primary": "#1F4E79",        # 主色：深蓝
    "primary_hover": "#2A6399",  # 主色悬停
    "primary_dark": "#173C5D",   # 主色按下
    "primary_light": "#DDEBF7",  # 辅助浅蓝
    "bg": "#F5F7FA",             # 页面背景
    "card": "#FFFFFF",           # 卡片
    "text": "#1F2937",           # 正文深灰
    "muted": "#6B7280",          # 次要文字
    "border": "#D9E2EC",         # 边框
    "row_alt": "#F7FAFD",        # 隔行浅灰白
    "select": "#DDEBF7",         # 选中浅蓝
    "danger": "#C0392B",         # 危险红
    "danger_hover": "#A93226",
    "danger_light": "#FDECEA",
    "success": "#2E7D32",        # 结清 / 已给完的绿
    "success_light": "#EAF5EC",
    "grid": "#E3E9F0",           # 网格线
}

# 考勤状态色（只用于单元格底色，文字用深色保证可读）
STATUS_COLORS = {
    "出勤": "#C6EFCE",
    "半天": "#E2F0D9",
    "班后加班": "#BDD7EE",
    "仅加班": "#9DC3E6",
    "请假": "#FFEB9C",
    "缺勤": "#FFC7CE",
    "雨休": "#D9D9D9",
    "未录": "#FFFFFF",
    # 老版本遗留名字，兼容历史库
    "加班": "#BDD7EE",
}

RADIUS = 6          # 统一圆角

# ==================================================================
# 二·B、主题（v1.8.3：只保留经典蓝灰一套；结构留着，以后要加皮肤只往 THEMES 里塞）
# ==================================================================
# 每套主题只是一组颜色令牌 + 一小段覆盖样式；
# 结构完全一样，切主题不会改变任何布局与交互。

_BASE_KEYS = [
    "primary", "primary_hover", "primary_dark", "primary_light",
    "bg", "card", "text", "muted", "border", "row_alt", "select",
    "danger", "danger_hover", "danger_light", "grid",
    "hover", "hover_border", "input_hover",
    "disabled_bg", "disabled_fg", "disabled_border",
    "on_primary", "panel_bg",
    "header_bg", "header_fg", "header_border",
    "scroll", "scroll_hover",
    "chip_bg", "chip_border", "chip_fg",
    "chip_toward", "chip_ratio",
    "today_fill", "empty_fill", "today_header", "today_header_fg", "today_header_bar",
]

THEMES = {
    "classic": {
        "name": "经典蓝灰（默认）",
        "hint": "办公室、打印出来也清楚",
        "palette": {
            "primary": "#1F4E79", "primary_hover": "#2A6399", "primary_dark": "#173C5D",
            "primary_light": "#DDEBF7",
            "bg": "#F5F7FA", "card": "#FFFFFF", "text": "#1F2937", "muted": "#6B7280",
            "border": "#D9E2EC", "row_alt": "#F7FAFD", "select": "#DDEBF7",
            "danger": "#C0392B", "danger_hover": "#A93226", "danger_light": "#FDECEA",
            "success": "#2E7D32", "success_light": "#EAF5EC",
            "grid": "#E3E9F0",
            "hover": "#EAF2FA", "hover_border": "#9DBBDA", "input_hover": "#B6C7D8",
            "disabled_bg": "#F3F5F7", "disabled_fg": "#9AA5B1", "disabled_border": "#E3E9F0",
            "on_primary": "#FFFFFF", "panel_bg": "#EEF2F7",
            "header_bg": "#1F4E79", "header_fg": "#FFFFFF", "header_border": "#2E6394",
            "scroll": "#C3D2E0", "scroll_hover": "#9DBBDA",
            "chip_bg": "#EDF3FA", "chip_border": "#C9DBEF", "chip_fg": "#1F4E79",
            "chip_toward": "#FFFFFF", "chip_ratio": 0.28,
            "today_fill": "#FFF9EE", "empty_fill": "#EFF2F6",
            "today_header": "#C87F2B", "today_header_fg": "#FFFFFF", "today_header_bar": "#FFD9A0",
        },
        "extra": "",
    },
}

THEME_ORDER = ["classic"]
_current_theme = "classic"


def theme_options():
    """给设置页用：[("classic", "经典蓝灰（默认）")]（v1.8.3 起只有一套）"""
    return [(k, THEMES[k]["name"]) for k in THEME_ORDER]


def current_theme():
    return _current_theme


def theme_palette(name=None):
    return dict(THEMES.get(name or _current_theme, THEMES["classic"])["palette"])


def apply_theme(name):
    """把某套主题装进全局 COLORS（表格自绘、状态栏等高亮都读这里）。"""
    global _current_theme
    if name not in THEMES:
        name = "classic"
    _current_theme = name
    COLORS.update(theme_palette(name))
    return _current_theme


def build_app_palette(name=None):
    """QPalette 版的主题：表格里没单独设颜色的文字靠它。"""
    p = theme_palette(name)
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(p["bg"]))
    pal.setColor(QPalette.WindowText, QColor(p["text"]))
    pal.setColor(QPalette.Base, QColor(p["card"]))
    pal.setColor(QPalette.AlternateBase, QColor(p["row_alt"]))
    pal.setColor(QPalette.Text, QColor(p["text"]))
    pal.setColor(QPalette.Button, QColor(p["card"]))
    pal.setColor(QPalette.ButtonText, QColor(p["text"]))
    pal.setColor(QPalette.Highlight, QColor(p["select"]))
    pal.setColor(QPalette.HighlightedText, QColor(p["text"]))
    pal.setColor(QPalette.ToolTipBase, QColor(p["card"]))
    pal.setColor(QPalette.ToolTipText, QColor(p["text"]))
    try:
        pal.setColor(QPalette.PlaceholderText, QColor(p["muted"]))
    except Exception:
        pass
    return pal


def apply_theme_to_app(app, name, arrow_url="none"):
    """运行时切主题的唯一入口：调色板 + COLORS + 全局 QSS 一起换。"""
    apply_theme(name)
    app.setPalette(build_app_palette(name))
    app.setStyleSheet(build_stylesheet(arrow_url, name))
    return _current_theme
BTN_HEIGHT = 38     # 按钮高度（v1.8.6：与输入框同高，工具栏一条基线）
BTN_HEIGHT_SM = 34  # 小按钮
INPUT_HEIGHT = 38   # 输入框高度（v1.8.6：34 → 38，跟按钮一样高）
ROW_HEIGHT = 56     # 表格行高（v1.8.6：竖排最多 4 个字，56 刚好放下）
HEADER_HEIGHT = 48  # 表头高度（v1.8.5：38 → 48）

# 主窗口
MIN_WINDOW_W = 1200
MIN_WINDOW_H = 700

# 冻结列宽（v1.5：主表只保留「序号 / 姓名」，工种和日工资已移出主表）
COL_NO_WIDTH = 62
COL_NAME_WIDTH = 140
COL_JOB_WIDTH = 88      # 仍用于员工资料/工资明细等弹窗
COL_WAGE_WIDTH = 90
FROZEN_WIDTH = COL_NO_WIDTH + COL_NAME_WIDTH + 2

COL_DAY_WIDTH = 72
SUMMARY_WIDTHS = [56, 56, 60, 96]
SUMMARY_HEADERS = ["出勤", "加班", "借支", "应发工资"]

# v1.8.9：表格里习惯叫「整工 / 半工」，数据库里仍然存「出勤 / 半天」，
# 显示时统一换成这套叫法，工资公式和已有数据一个字都不动。
STATUS_ALIAS = {"出勤": "整工", "半天": "半工", "仅加班": "无工"}


def status_label(name):
    """状态显示名：出勤 → 整工，半天 → 半工，仅加班 → 无工，其余原样返回。"""
    return STATUS_ALIAS.get(name, name)


# 图标（图例 / 弹窗色块）里的文字：加班类统一写成「第一行 + 第二行小时」
STATUS_CHIP = {
    "出勤": "整\n工",
    "半天": "半\n工",
    "班后加班": "整工\n+?",
    "半工加班": "半工\n+?",
    "仅加班": "无工\n+?",
}


def chip_text(name):
    """色块里要写的字：班后加班 = 整工 + 小时，仅加班 = 无工 + 小时，其余竖排原名。"""
    return STATUS_CHIP.get(name) or "\n".join(status_label(name))


# 右键菜单里的叫法（带一句解释，避免「整工 / 加班」两个词混起来）
STATUS_MENU = {
    "出勤": "设为整工",
    "半天": "设为半工",
    "班后加班": "设为加班（整工 + 小时）…",
    "半工加班": "设为半工加班（半工 + 小时）…",
    "仅加班": "设为仅加班（无工 + 小时）…",
}


def menu_text(name):
    return STATUS_MENU.get(name) or ("设为%s" % status_label(name))
NOTE_WIDTH = 150   # 保留常量；v1.8.5 起主表不再有备注列


def status_color(name):
    """按状态名取颜色（优先用设置里改过的颜色由调用方传入）。"""
    return STATUS_COLORS.get(name, "#FFFFFF")


# ==================================================================
# 三、全局样式表
# ==================================================================

_QSS = Template("""
/* ---------- 基础 ---------- */
QWidget {
    font-family: "Microsoft YaHei", "微软雅黑", sans-serif;
    font-size: 14px;
    color: $TEXT;
}
QMainWindow, QDialog {
    background: $BG;
}
QWidget#Central {
    background: $BG;
}

/* ---------- 文字层级 ---------- */
QLabel#AppTitle {
    font-size: 20px;
    font-weight: bold;
    color: $PRIMARY;
}
QLabel#DialogTitle {
    font-size: 18px;
    font-weight: bold;
    color: $PRIMARY;
}
QLabel#SectionTitle {
    font-size: 14px;
    font-weight: bold;
    color: $TEXT;
}
QLabel#Muted {
    font-size: 12px;
    color: $MUTED;
}
QLabel#StatValue {
    font-size: 20px;
    font-weight: bold;
    color: $PRIMARY;
}
QLabel#StatCaption {
    font-size: 12px;
    color: $MUTED;
}
QLabel#MonthBadge {
    font-size: 13px;
    font-weight: bold;
    color: $PRIMARY;
    background: $PRIMARY_LIGHT;
    border-radius: $RADIUS;
    padding: 4px 10px;
}
/* v1.5.7：大表上方居中的「年份 月份」 */
QLabel#TableMonth {
    font-size: 15px;
    font-weight: bold;
    color: $PRIMARY;
    letter-spacing: 2px;
    padding: 1px 0 0 0;
}
/* v1.6.0：员工资料里的身份证缩略图 */
QLabel#IdCardPreview {
    background: $BG;
    border: 1px dashed $BORDER;
    border-radius: $RADIUS;
    color: $MUTED;
    font-size: 12px;
}

/* ---------- 卡片 ---------- */
QFrame#Card {
    background: $CARD;
    border: 1px solid $BORDER;
    border-radius: $RADIUS;
}
QFrame#StatCard {
    background: $CARD;
    border: 1px solid $BORDER;
    border-radius: $RADIUS;
}
QFrame#Divider {
    background: $BORDER;
    max-height: 1px;
    border: none;
}

/* ---------- 按钮 ---------- */
QPushButton {
    min-height: ${BTN_HEIGHT}px;
    padding: 0 14px;
    border-radius: $RADIUS;
    border: 1px solid $BORDER;
    background: $CARD;
    color: $PRIMARY;
    font-size: 13px;
    font-weight: bold;
}
QPushButton:hover {
    background: $HOVER;
    border-color: $HOVER_BORDER;
}
QPushButton:pressed {
    background: $PRIMARY_LIGHT;
}
QPushButton:disabled {
    color: $DISABLED_FG;
    background: $DISABLED_BG;
    border-color: $DISABLED_BORDER;
}
QPushButton[role="primary"] {
    background: $PRIMARY;
    color: $ON_PRIMARY;
    border: 1px solid $PRIMARY;
}
QPushButton[role="primary"]:hover {
    background: $PRIMARY_HOVER;
    border-color: $PRIMARY_HOVER;
}
QPushButton[role="primary"]:pressed {
    background: $PRIMARY_DARK;
}
QPushButton[role="danger"] {
    background: $DANGER;
    color: $ON_PRIMARY;
    border: 1px solid $DANGER;
}
QPushButton[role="danger"]:hover {
    background: $DANGER_HOVER;
    border-color: $DANGER_HOVER;
}
QPushButton[role="ghost"] {
    background: transparent;
    border: 1px solid transparent;
    color: $MUTED;
    font-weight: normal;
}
QPushButton[role="ghost"]:hover {
    background: $HOVER;
    color: $PRIMARY;
    border-color: $BORDER;
}
QPushButton[flat="true"] {
    border: none;
    background: transparent;
}

/* ---------- 输入控件 ---------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QDateEdit, QPlainTextEdit, QTextEdit {
    min-height: ${INPUT_HEIGHT}px;
    padding: 2px 8px;
    border: 1px solid $BORDER;
    border-radius: $RADIUS;
    background: $CARD;
    font-size: 13px;
    selection-background-color: $PRIMARY_LIGHT;
    selection-color: $TEXT;
}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover, QDateEdit:hover {
    border-color: $INPUT_HOVER;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus {
    border: 1px solid $PRIMARY;
}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {
    background: $DISABLED_BG;
    color: $DISABLED_FG;
}

/* ---------- 下拉框 / 带箭头控件（统一自绘箭头） ---------- */
QComboBox {
    min-height: ${INPUT_HEIGHT}px;
    /* 右边不留 padding：箭头区宽度由下面的 drop-down 子控件自己占掉，
       再写 padding-right 会被 Qt 重复扣一次，导致“12 月”的“月”被吞掉 */
    padding: 0 0 0 10px;
    border: 1px solid $BORDER;
    border-radius: $RADIUS;
    background: $CARD;
    font-size: 13px;
    color: $TEXT;
}
QComboBox:hover {
    border-color: $PRIMARY;
}
QComboBox:focus {
    border: 1px solid $PRIMARY;
}
QComboBox:on {
    border-color: $PRIMARY;
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 30px;
    border: none;
    border-left: 1px solid $BORDER;
    background: transparent;
}
QComboBox::drop-down:hover {
    background: $PRIMARY_LIGHT;
}
QComboBox::down-arrow {
    image: $ARROW;
    width: 10px;
    height: 6px;
}
QComboBox::down-arrow:disabled {
    image: none;
}
/* 下拉列表 */
QComboBox QAbstractItemView {
    font-size: 13px;
    outline: none;
    border: 1px solid $BORDER;
    border-radius: $RADIUS;
    background: $CARD;
    padding: 4px;
    selection-background-color: $PRIMARY_LIGHT;
    selection-color: $PRIMARY;
}
QComboBox QAbstractItemView::item {
    min-height: 30px;
    padding-left: 10px;
    border-radius: 4px;
}
QComboBox QAbstractItemView::item:selected {
    background: $PRIMARY_LIGHT;
    color: $PRIMARY;
}
/* 日期框 / 数字框：箭头跟下拉框一致（用 NoButtons 时不会显示） */
QDateEdit, QDateTimeEdit {
    padding: 0 0 0 10px;   /* 同理：日历按钮宽度由 drop-down 自己占 */
}
QDateEdit::drop-down, QDateTimeEdit::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 30px;
    border: none;
    border-left: 1px solid $BORDER;
    background: transparent;
}
QDateEdit::down-arrow, QDateTimeEdit::down-arrow {
    image: $ARROW;
    width: 10px;
    height: 6px;
}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {
    width: 18px;
    border: none;
    border-left: 1px solid $BORDER;
    background: transparent;
}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    image: $ARROW;
    width: 10px;
    height: 6px;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {
    image: none;
}

/* ---------- 表格 ---------- */
QTableWidget, QTableView {
    background: $CARD;
    alternate-background-color: $ROW_ALT;
    border: 1px solid $BORDER;
    border-radius: $RADIUS;
    gridline-color: $GRID;
    font-size: 13px;
    outline: none;
    selection-background-color: $SELECT;
    selection-color: $TEXT;
}
/* 注意：这里【不要】再写 QTableWidget::item / ::item:selected 的 background、border、padding。
   Qt 只要看到 ::item 这类规则，就会改用它自己的样式去画单元格底板，
   把代码里 setBackground() 设的考勤色块整个盖成白底 —— v1.5 踩过这个坑。
   选中态靠上面 QTableWidget 的 selection-background-color 就够了。 */
QHeaderView::section {
    background: $HEADER_BG;
    color: $HEADER_FG;
    font-size: 14px;
    font-weight: bold;
    border: none;
    border-right: 1px solid $HEADER_BORDER;
    padding: 6px 4px;
}
QHeaderView::section:last {
    border-right: none;
}
QTableCornerButton::section {
    background: $HEADER_BG;
    border: none;
}
/* 左右两张表拼成一张表的观感 */
QTableWidget#FrozenTable {
    border-right: none;
    border-top-right-radius: 0px;
    border-bottom-right-radius: 0px;
}
QTableWidget#MainTable {
    border-left: none;
    border-top-left-radius: 0px;
    border-bottom-left-radius: 0px;
}
/* 主考勤表表头：日期列很窄，字号和内边距都收一点 */
QTableWidget#MainTable QHeaderView::section {
    font-size: 13px;
    padding: 6px 0px;
}

/* ---------- 标签页 ---------- */
QTabWidget::pane {
    border: 1px solid $BORDER;
    border-radius: $RADIUS;
    background: $CARD;
    top: -1px;
}
QTabBar::tab {
    background: transparent;
    color: $MUTED;
    font-size: 14px;
    padding: 8px 20px;
    border: none;
    border-bottom: 2px solid transparent;
}
QTabBar::tab:hover {
    color: $PRIMARY;
}
QTabBar::tab:selected {
    color: $PRIMARY;
    font-weight: bold;
    border-bottom: 2px solid $PRIMARY;
}

/* ---------- 滚动条 ---------- */
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 0px;
}
QScrollBar::handle:vertical {
    background: $SCROLL;
    border-radius: 5px;
    min-height: 30px;
}
QScrollBar::handle:vertical:hover {
    background: $SCROLL_HOVER;
}
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 0px;
}
QScrollBar::handle:horizontal {
    background: $SCROLL;
    border-radius: 5px;
    min-width: 40px;
}
QScrollBar::handle:horizontal:hover {
    background: $SCROLL_HOVER;
}
QScrollBar::add-line, QScrollBar::sub-line {
    width: 0px;
    height: 0px;
}
QScrollBar::add-page, QScrollBar::sub-page {
    background: transparent;
}

/* ---------- 菜单 / 提示 ---------- */
QMenu {
    background: $CARD;
    border: 1px solid $BORDER;
    border-radius: $RADIUS;
    padding: 6px;
}
QMenu::item {
    padding: 7px 24px 7px 16px;
    border-radius: 4px;
    font-size: 13px;
}
QMenu::item:selected {
    background: $PRIMARY_LIGHT;
    color: $PRIMARY;
}
QMenu::separator {
    height: 1px;
    background: $BORDER;
    margin: 4px 8px;
}
/* 右键菜单（context_menu.ContextMenu，objectName = AppMenu） */
QMenu#AppMenu::item {
    height: 30px;
    padding: 0 28px 0 22px;
    border-radius: 4px;
    font-size: 13px;
}
QMenu#AppMenu::item:disabled {
    color: #A7B1BD;
}
QMenu#AppMenu::separator {
    height: 1px;
    background: $BORDER;
    margin: 5px 10px;
}
QLabel#MenuHeader {
    color: $MUTED;
    font-size: 12px;
    padding: 4px 10px 2px 22px;
}
QPushButton#MenuDangerButton {
    text-align: left;
    color: #C0392B;
    background: transparent;
    border: none;
    border-radius: 4px;
    font-size: 13px;
    min-height: 30px;
    padding: 0 28px 0 22px;
}
QPushButton#MenuDangerButton:hover {
    background: #FDECEC;
}
QPushButton#MenuDangerButton:disabled {
    color: #D9A7A0;
}
QToolTip {
    background: #FFFFFF;
    color: $TEXT;
    border: 1px solid $BORDER;
    border-radius: 4px;
    padding: 6px 8px;
    font-size: 12px;
}

/* ---------- 状态栏 ---------- */
QStatusBar {
    background: $CARD;
    border-top: 1px solid $BORDER;
    color: $MUTED;
    font-size: 12px;
}
QStatusBar::item {
    border: none;
}

/* ---------- 其他 ---------- */
QCheckBox {
    font-size: 13px;
    spacing: 8px;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid #B6C7D8;
    border-radius: 3px;
    background: #FFFFFF;
}
QCheckBox::indicator:checked {
    background: $PRIMARY;
    border-color: $PRIMARY;
}
QLabel#EmptyHint {
    color: $TEXT;
    font-size: 20px;
    font-weight: bold;
    background: transparent;
}
QGroupBox {
    font-size: 13px;
    font-weight: bold;
    border: 1px solid $BORDER;
    border-radius: $RADIUS;
    margin-top: 14px;
    padding-top: 12px;
    background: $CARD;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: $PRIMARY;
}
QMessageBox {
    background: $CARD;
}
QMessageBox QLabel {
    font-size: 13px;
}
QScrollArea {
    border: none;
    background: transparent;
}

/* ---------- 年度结算（v1.6.1：一人一张卡片 + 月份小色块） ---------- */
/* v1.6.2：结算页铺一层浅灰背景，白卡片才立得出来 */
QDialog#SettleDialog {
    background: $PANEL_BG;
}
QWidget#SettleContent {
    background: transparent;
}
QFrame#SettleCard {
    background: $CARD;
    border: 1px solid $BORDER;
    border-radius: 8px;
}
QLabel#SettleName {
    font-size: 15px;
    font-weight: bold;
    color: $TEXT;
}
QLabel#SettleAmount {
    font-size: 19px;
    font-weight: bold;
    color: $PRIMARY;
}
/* 月份色块：待结=浅蓝、已结=浅绿，选中时描一圈深蓝（v1.6.2：圆角改成直角圆角，不再是胶囊/椭圆） */
QLabel#SettleChip {
    background: #EDF3FA;
    border: 1px solid #C9DBEF;
    border-radius: 7px;
    padding: 3px 10px;
    font-size: 12px;
    color: $PRIMARY;
}
QLabel#SettleChip[paid="1"] {
    background: #E4F4E7;
    border: 1px solid #B7D9BF;
    color: #1E7B34;
}
QLabel#SettleChip[sel="1"] {
    border: 2px solid #5480C4;
    font-weight: bold;
}
QLabel#SettleChip:disabled {
    color: #9AA5B1;
    background: #F4F6F9;
    border-color: #E3E9F0;
}
/* v1.6.2：结清状态改成「正圆色点 + 文字」 */
QLabel#SettleDot {
    border-radius: 5px;
    min-width: 10px;
    max-width: 10px;
    min-height: 10px;
    max-height: 10px;
}
QLabel#SettleDot[state="paid"] {
    background: #2E9E4F;
}
QLabel#SettleDot[state="unpaid"] {
    background: #E0A03C;
}
QLabel#SettleDot[state="none"] {
    background: #BFC7D2;
}
QLabel#SettleText {
    font-size: 12px;
    font-weight: bold;
}
QLabel#SettleText[state="paid"] {
    color: #1E7B34;
}
QLabel#SettleText[state="unpaid"] {
    color: #9A6209;
}
QLabel#SettleText[state="none"] {
    color: $MUTED;
}

/* ---------- v1.7.0：易用性（提示条 / 筛选胶囊 / 浮动提示 / 使用指南） ---------- */
/* 表格上方的引导提示条：没数据、搜索没结果时出现，不弹窗打断 */
QLabel#HintBar {
    background: #EAF3FD;
    border: 1px solid #C9DBEF;
    border-radius: 6px;
    color: #1B4E79;
    font-size: 13px;
    padding: 7px 12px;
}
QLabel#HintBar[kind="warn"] {
    background: #FFF7E3;
    border-color: #F0DBA8;
    color: #8A5B00;
}
/* 结算页顶部筛选胶囊（可选中） */
QPushButton#Chip {
    background: #FFFFFF;
    border: 1px solid $BORDER;
    border-radius: 13px;
    padding: 0 12px;
    min-height: 26px;
    max-height: 26px;
    font-size: 12px;
    color: $TEXT;
}
QPushButton#Chip:hover {
    border-color: $PRIMARY;
    color: $PRIMARY;
}
QPushButton#Chip:checked {
    background: $PRIMARY;
    border-color: $PRIMARY;
    color: #FFFFFF;
    font-weight: bold;
}
/* 卡片里的小按钮（结清此人 / 看明细） */
QPushButton#CardBtn {
    background: #F5F8FC;
    border: 1px solid #D5E1EE;
    border-radius: 6px;
    padding: 0 10px;
    min-height: 28px;
    max-height: 28px;
    font-size: 12px;
    color: $PRIMARY;
}
QPushButton#CardBtn:hover {
    background: $PRIMARY_LIGHT;
    border-color: $PRIMARY;
}
QPushButton#CardBtn[role="done"] {
    background: #F2F8F3;
    border-color: #BFDCC6;
    color: #1E7B34;
}
/* 浮动小提示：操作成功后右下角浮一下，2 秒自动消失 */
QLabel#Toast {
    background: #1F4E79;
    color: #FFFFFF;
    border-radius: 8px;
    padding: 9px 16px;
    font-size: 13px;
}
/* 使用指南 */
QFrame#GuideCard {
    background: $CARD;
    border: 1px solid $BORDER;
    border-radius: 8px;
}
QLabel#GuideStepNo {
    font-size: 13px;
    font-weight: bold;
    color: #FFFFFF;
    background: $PRIMARY;
    border-radius: 11px;
    min-width: 22px;
    max-width: 22px;
    min-height: 22px;
    max-height: 22px;
}
QLabel#GuideTitle {
    font-size: 14px;
    font-weight: bold;
    color: $PRIMARY;
}
QLabel#GuideBody {
    font-size: 12px;
    color: $TEXT;
}
QLabel#KbdChip {
    font-size: 12px;
    color: $PRIMARY;
    background: #EDF3FA;
    border: 1px solid #CBDCEE;
    border-radius: 4px;
    padding: 1px 7px;
}

/* ---------- 登录页 ---------- */
QLineEdit#LoginInput {
    font-size: 16px;
    min-height: 40px;
    padding: 0 12px;
    letter-spacing: 3px;
}
QPushButton#LoginButton {
    font-size: 15px;
    min-height: 42px;
}
QLabel#LoginError {
    color: $DANGER;
    font-size: 12px;
}
""")

def build_stylesheet(arrow_url="none", theme=None):
    """
    生成全局 QSS。

    theme：主题名（v1.8.3 起只有 classic），不传就用当前主题；
    arrow_url：下拉箭头图片的 QSS url(...) 片段（由 utils.qss_url 生成）。
    传空时箭头写成 none，样式表仍然完全可用。
    """
    name = theme or _current_theme
    pal = theme_palette(name)
    values = {k.upper(): v for k, v in pal.items()}
    values.update({
        "RADIUS": "%dpx" % RADIUS,
        "BTN_HEIGHT": BTN_HEIGHT,
        "INPUT_HEIGHT": INPUT_HEIGHT,
        "ARROW": arrow_url or "none",
    })
    return _QSS.substitute(values) + THEMES.get(name, THEMES["classic"])["extra"]


# 模块加载时先套一遍经典主题：保证 COLORS 里「主题新增的令牌」也都有值，
# 这样任何模块直接读 COLORS["today_fill"] 之类都不会 KeyError。
apply_theme("classic")

# 兼容导入：import theme 时就能拿到一份可用的样式表（箭头为 none）
STYLESHEET = build_stylesheet()


# ==================================================================
# 四、通用控件封装
# ==================================================================

def button(text, role="secondary", height=None, min_width=None):
    """
    统一按钮。
    role: primary 主按钮(深蓝底白字) / secondary 次按钮(白底深蓝字) / danger 危险(红底白字) / ghost 弱化
    """
    btn = QPushButton(text)
    if role != "secondary":
        btn.setProperty("role", role)
    btn.setCursor(Qt.PointingHandCursor)
    h = height or BTN_HEIGHT
    btn.setMinimumHeight(h)
    if min_width:
        btn.setMinimumWidth(min_width)
    return btn


def card_frame(object_name="Card"):
    """白色圆角卡片容器。"""
    frame = QFrame()
    frame.setObjectName(object_name)
    return frame


def title_label(text, level="dialog"):
    """对话框标题 / 页面标题。"""
    lb = QLabel(text)
    lb.setObjectName("AppTitle" if level == "app" else "DialogTitle")
    return lb


def muted_label(text=""):
    lb = QLabel(text)
    lb.setObjectName("Muted")
    return lb


def hline():
    line = QFrame()
    line.setObjectName("Divider")
    line.setFixedHeight(1)
    return line


class DayHeader(QHeaderView):
    """日期表头（v1.8.4）：1—31 号长得完全一样，不再给周末/今天叠任何颜色。

    以前周末叠 10% 白、今天叠实色橙，截图上一眼就看出"这块跟别的不一个色"。
    现在表头统一由 QSS 的 QHeaderView::section 画，paintSection 一个字不加，
    所以无论滚动、换月、切主题，31 个格子都是同一个底色、同一个字色。
    今天靠表格上方的提示条和状态栏说明，不再靠表头变色。
    """

    def __init__(self, orientation, parent=None):
        super().__init__(orientation, parent)
        self.weekend_cols = set()   # 保留字段：老代码还在往里塞，已不参与绘制
        self.today_col = -1         # 同上
        self.setSectionsClickable(False)

    def paintSection(self, painter, rect, logicalIndex):
        super().paintSection(painter, rect, logicalIndex)


class Toast(QLabel):
    """浮动小提示（v1.7.0）：右下角浮出来，2 秒后自己消失，不打断手上的活。

    用法：toast = Toast(窗口)；toast.show_text("已设为出勤")。
    """

    def __init__(self, parent=None, msec=2200):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setWindowFlags(Qt.Widget)
        self.hide()
        self._msec = msec
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_text(self, text, msec=None):
        self.setText(str(text))
        self.adjustSize()
        self._reposition()
        self.show()
        self.raise_()
        self._timer.start(msec or self._msec)

    def _reposition(self):
        p = self.parentWidget()
        if p is None:
            return
        x = p.width() - self.width() - 28
        y = p.height() - self.height() - 56
        self.move(max(12, x), max(12, y))


class StatCard(QFrame):
    """统计条上的一张数字卡片：大号数字 + 小号说明。"""

    def __init__(self, caption, value="0", parent=None):
        super().__init__(parent)
        self.setObjectName("StatCard")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        # v1.5.5：这一栏压薄一点，把高度让给下面的表格
        self.setFixedHeight(66)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 5, 14, 5)
        lay.setSpacing(0)

        self.lbl_value = QLabel(value)
        self.lbl_value.setObjectName("StatValue")
        self.lbl_value.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)

        self.lbl_caption = QLabel(caption)
        self.lbl_caption.setObjectName("StatCaption")

        lay.addWidget(self.lbl_value)
        lay.addWidget(self.lbl_caption)

    def set_value(self, text):
        self.lbl_value.setText(str(text))


class _BlankGridMixin:
    """人少时表格下方会空一大片，这里补画淡淡的网格线，看上去仍是一整张大表。

    只影响绘制，不改变行数、不碰任何数据逻辑。
    """

    def minimumSizeHint(self):
        """
        v1.8.0：横向滚动条常关（ScrollBarAlwaysOff）时，QTableWidget 会把自己的最小宽度
        算成「所有列宽之和」，窗口一缩就顶回去，列宽自适应会陷进"越算越宽"的死循环。
        这里把表格的最小尺寸交还布局，让窗口能正常缩小、fit_columns_to_width 拿到真实视口。
        """
        hint = super().minimumSizeHint()
        return QSize(min(hint.width(), 160), min(hint.height(), 140))

    def paintEvent(self, event):
        super().paintEvent(event)
        rows = self.rowCount()
        if rows <= 0:
            return
        vp = self.viewport()
        w, h = vp.width(), vp.height()
        bottom = self.rowViewportPosition(rows - 1) + self.rowHeight(rows - 1)
        if bottom >= h - 2:
            return
        step = self.rowHeight(0) or ROW_HEIGHT
        painter = QPainter(vp)
        painter.setPen(QPen(QColor("#E9EEF4"), 1))
        y = bottom + step
        while y < h:
            painter.drawLine(0, y, w, y)
            y += step
        for c in range(self.columnCount()):
            x = self.columnViewportPosition(c) + self.columnWidth(c) - 1
            if 0 <= x < w:
                painter.drawLine(x, bottom, x, h)
        painter.end()


class CrossHighlightDelegate(QStyledItemDelegate):
    """十字高亮（类 Excel）：当前格所在的整行、整列各铺一层淡色，当前格再描一圈边框。

    - v1.5.3 起高亮改用**靛紫**：表头是深蓝、选中是浅蓝、出勤是绿、请假是黄、缺勤是红，
      再用蓝色高亮容易和表头/选中混成一片，换成紫后一眼就能分清"这是我点的行列"；
    - 半透明覆盖，所以考勤状态色块不会被盖掉，只是略微加深；
    - row_only=True 只铺整行（左侧冻结表用，它没有"列"的概念）；
    - 当前格由主窗口通过 provider 回调给出，左右两表共用一个坐标，点哪边都对得上。
    """

    # v1.8.2：原来的 30/20 太淡，一眼看不出来"现在停在哪一行"。加深一档，
    # 并且深夜主题换成更亮的紫（深底上暗紫会糊成一片）。
    ROW_ALPHA = 58          # 整行底色
    COL_ALPHA = 42          # 整列底色，浅一点，行看主、列看辅
    ROW_ALPHA_DARK = 48
    COL_ALPHA_DARK = 34
    TINT = "#5B47C8"        # 靛紫：和深蓝表头、浅蓝选中、各种状态色都不撞
    TINT_DARK = "#8E7BFF"   # 深夜主题用亮紫
    # 选区（拖选/多选）：和状态色块同形状的浅蓝色块，不描边（v1.5.6）
    SEL_FILL = "#A9C8EE"
    SEL_ALPHA = 235
    # 当前格：同形状、更深一档的蓝，代替原来的 2px 边框（v1.5.6）
    CUR_FILL = "#4E79C0"
    CUR_ALPHA = 210

    def __init__(self, view, row_only=False):
        super().__init__(view)
        self.view = view
        self.row_only = row_only
        self.provider = None       # () -> (row, col) / (row, None) / None
        self.sel_count = 0         # 当前选中的单元格个数，由表格在 itemSelectionChanged 里刷新
        self._refit_sel_count()

    def _refit_sel_count(self, *args):
        """缓存选中格数量：1 个 = 只是「当前格」，多个 = 真的拖选了一片。"""
        try:
            self.sel_count = len(self.view.selectionModel().selectedIndexes())
        except Exception:
            self.sel_count = 0

    def attach_selection_counter(self):
        """表格建好后调一次，让 sel_count 跟着选择变化走。"""
        try:
            self.view.itemSelectionChanged.connect(self._refit_sel_count)
            self.view.currentCellChanged.connect(self._refit_sel_count)
        except Exception:
            pass

    def set_provider(self, fn):
        self.provider = fn
        self.view.viewport().update()

    def paint(self, painter, option, index):
        """
        自己画单元格（不调用父类），原因有三条：
        1) Qt 只要在 QSS 里出现 ::item 规则，就会用它自己的底板盖掉 setBackground 设的
           考勤色块，所以干脆不用 QSS 画格子，直接按数据里的 brush 填色；
        2) 父类绘制会带 4px 左右文字边距，日期列只有 26~33px 时「出勤」会被省略成
           "…"，自己画可以把边距压到 0，小格子里也能显示完整两个字；
        3) 色块不铺满整格（v1.5.1）：向内缩 2px、揉进一点白、四角微圆，
           看起来像贴了张色卡，不糊住网格线，也不至于压得整张表发花。
        """
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        painter.save()
        rect = opt.rect
        painter.setRenderHint(QPainter.Antialiasing, True)

        # 1) 底板：先铺白（保证网格线干净），再在格里画一块淡色块
        painter.fillRect(rect, QColor(COLORS["card"]))

        # v1.8.7：色块也改成竖向窄条——字是竖排的，块就跟着竖起来，
        # 不再是一整条横着铺满格子的宽色带
        fpx = opt.font.pixelSize() or 13
        # 注意：Qt 会把单元格里的 \n 换成 U+2028（行分隔符），必须先还原再拆行，
        # 否则「整/工」会被当成一行横着画出来（v1.8.11 踩过）
        raw = opt.text.replace("\u2028", "\n") if opt.text else ""
        lines = raw.split("\n") if raw else []
        # v1.8.10：空单元格也按「两个字」算宽度，选中色块才和旁边的状态色块一样宽
        maxlen = max(1, max(len(x) for x in lines)) if lines else 2
        avail = max(8, rect.width() - (16 if rect.width() > 64 else 8))
        # v1.8.11：两行分开算字号——第一行「整工」按汉字宽度收，
        # 第二行「+3.5」这类窄字按真实字宽收，不再因为 4 个字符把两行一起缩小
        sizes = []
        for i, ln in enumerate(lines):
            cap = fpx if i == 0 else min(fpx, 12)
            sizes.append(self._fit_px(ln, avail, cap))
        need = max([self._text_width(ln, px) for ln, px in zip(lines, sizes)] or [0]) + 10
        need = max(need, int(fpx) * 2 + 10)          # 空/单字格也按两个字宽，形状才统一
        bg = opt.backgroundBrush
        if bg.style() != Qt.NoBrush and opt.text:
            color = bg.color()
            if color.alpha() > 0 and color.name().upper() != "#FFFFFF":
                self._vchip(painter, rect, self._soft(color), 255, fpx, maxlen, need)

        # 2) 选中态：拖选了一片（≥2 格）时，选中格铺一块和「出勤」同形状的色块
        #    （v1.5.6：内缩 2px、3px 圆角，不再铺满整格、也不再描任何边框，
        #      拖动时每个格子的形状都是齐的，不会出现"只有最后一格有框"）
        if (opt.state & QStyle.State_Selected) and self.sel_count >= 2 and not self.row_only:
            self._vchip(painter, rect, QColor(self.SEL_FILL), self.SEL_ALPHA, fpx, maxlen, need)

        # 3) 十字高亮：整行 / 整列铺很淡的紫，当前格再压一块更深一点的同形状色块
        #    （v1.5.6 起不再描 2px 边框，改用"更实的一块色块"表示当前格）
        point = self.provider() if self.provider else None
        if point:
            row, col = point
            same_row = (row is not None and index.row() == row)
            same_col = (not self.row_only) and col is not None and index.column() == col
            if same_row or same_col:
                dark = QColor(COLORS["bg"]).lightness() < 120
                tint = QColor(self.TINT_DARK if dark else self.TINT)
                if same_row:
                    tint.setAlpha(self.ROW_ALPHA_DARK if dark else self.ROW_ALPHA)
                else:
                    tint.setAlpha(self.COL_ALPHA_DARK if dark else self.COL_ALPHA)
                painter.fillRect(rect.adjusted(0, 0, -1, -1), tint)
            if same_row and same_col:
                self._vchip(painter, rect, QColor(self.CUR_FILL), self.CUR_ALPHA, fpx, maxlen, need)

        # 4) 文字：逐行排版，每行单独定字号后居中画（v1.8.11）
        #    第一行大、第二行略小；「+3.5」这种窄字不会再把「整工」拖成 8px 小字
        if lines:
            brush = index.data(Qt.ForegroundRole)
            pen_color = brush.color() if isinstance(brush, QBrush) else opt.palette.color(QPalette.Text)
            if not pen_color.isValid():
                pen_color = opt.palette.color(QPalette.Text)
            painter.setPen(QPen(pen_color))
            # 两行紧挨着居中：按基线画（矩形 + flags 会按矩形裁字，汉字上下会被切）
            fms = [QFontMetrics(self._font(px)) for px in sizes]
            heights = [fm.ascent() + fm.descent() for fm in fms]
            total = sum(heights) + 2 * (len(heights) - 1)
            y = rect.center().y() - total / 2.0
            for ln, px, fm, h in zip(lines, sizes, fms, heights):
                painter.setFont(self._font(px))
                painter.drawText(QPointF(rect.center().x() - fm.horizontalAdvance(ln) / 2.0,
                                         y + fm.ascent()), ln)
                y += h + 2
        painter.restore()

    @staticmethod
    def _font(px):
        f = QFont("Microsoft YaHei")
        f.setPixelSize(int(px))
        return f

    @staticmethod
    def _text_width(text, px):
        return QFontMetrics(CrossHighlightDelegate._font(px)).horizontalAdvance(text)

    def _fit_px(self, text, avail, cap):
        """把一行字缩到能塞进 avail 宽，最小 8px。"""
        px = int(cap)
        while px > 8 and self._text_width(text, px) > avail:
            px -= 1
        return px

    def _vchip(self, painter, rect, color, alpha, text_px, maxlen=1, need=None):
        """v1.8.8：竖向色块，跟着格子和字一起放大。

        宽度 = 每行字数 × 字宽 + 10px 内边距，同时至少占格宽 60%，
        再夹在「不超出格子」的范围里；高度顶到格子上下各留 2px。
        这样格子变宽、字号变大时，块跟着一起长，不会出现字跑出色块外面。
        v1.8.11：need 由真实字宽算出来（+3.5 这种窄字不会被算宽）。
        """
        c = QColor(color)
        c.setAlpha(alpha)
        fpx = int(text_px)
        if need is None:
            need = fpx * max(1, int(maxlen)) + 10
        bw = min(rect.width() - 4, max(int(need), int(rect.width() * 0.86)))
        bw = max(10, int(bw))
        bh = max(10, rect.height() - 4)
        block = QRect(rect.center().x() - bw // 2, rect.top() + 2, bw, bh)
        painter.setPen(Qt.NoPen)
        painter.setBrush(c)
        painter.drawRoundedRect(block, 4, 4)
        painter.setBrush(Qt.NoBrush)

    def _chip(self, painter, rect, color, alpha):
        """在格子里画一块内缩 2px、3px 圆角的色块：和「出勤」等状态色块同一个形状。"""
        c = QColor(color)
        c.setAlpha(alpha)
        painter.setPen(Qt.NoPen)
        painter.setBrush(c)
        inner = rect.adjusted(2, 2, -3, -3)
        if inner.width() > 6 and inner.height() > 6:
            painter.drawRoundedRect(inner, 3, 3)
        else:
            painter.fillRect(rect, c)
        painter.setBrush(Qt.NoBrush)

    def _soft(self, color, ratio=None):
        """把状态色往主题的底色里掺一点：浅色主题显淡、深色主题压暗，整张表不刺眼。"""
        if ratio is None:
            ratio = float(COLORS.get("chip_ratio", 0.28))
        base = QColor(COLORS.get("chip_toward", "#FFFFFF"))
        c = QColor(color)
        r = int(c.red() + (base.red() - c.red()) * ratio)
        g = int(c.green() + (base.green() - c.green()) * ratio)
        b = int(c.blue() + (base.blue() - c.blue()) * ratio)
        return QColor(r, g, b)


class FrozenTable(_BlankGridMixin, QTableWidget):
    """左侧冻结表：只读，姓名列鼠标变手型。"""

    NAME_COLUMN = 1

    def __init__(self, rows=0, cols=0, parent=None):
        super().__init__(rows, cols, parent)
        self.setObjectName("FrozenTable")
        self.setMouseTracking(True)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        self.horizontalHeader().setFixedHeight(HEADER_HEIGHT)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignCenter)
        self.horizontalHeader().setHighlightSections(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setFocusPolicy(Qt.NoFocus)
        # 十字高亮：左侧只铺整行
        self.cross = CrossHighlightDelegate(self, row_only=True)
        self.setItemDelegate(self.cross)
        self.currentCellChanged.connect(lambda *_: self.viewport().update())
        self.itemSelectionChanged.connect(self.viewport().update)

    def mouseMoveEvent(self, event):
        idx = self.indexAt(event.pos())
        if idx.isValid() and idx.column() == self.NAME_COLUMN:
            self.viewport().setCursor(Qt.PointingHandCursor)
        else:
            self.viewport().setCursor(Qt.ArrowCursor)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.viewport().setCursor(Qt.ArrowCursor)
        super().leaveEvent(event)


class AttendanceTable(_BlankGridMixin, QTableWidget):
    """右侧主表：方向键移动、回车编辑当前格。"""

    editRequested = Signal(int, int)   # (row, column)

    def __init__(self, rows=0, cols=0, parent=None):
        super().__init__(rows, cols, parent)
        self.setObjectName("MainTable")
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        self.horizontalHeader().setFixedHeight(HEADER_HEIGHT)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignCenter)
        self.horizontalHeader().setHighlightSections(False)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectItems)
        self.setAlternatingRowColors(False)
        self.setShowGrid(True)
        self.setWordWrap(False)
        # 十字高亮：整行 + 整列
        self.cross = None
        if os.environ.get("GREEN_NO_CROSS") != "1":
            self.cross = CrossHighlightDelegate(self)
            self.setItemDelegate(self.cross)
            self.cross.attach_selection_counter()   # 让「选中了几格」实时更新
            self.currentCellChanged.connect(lambda *_: self.viewport().update())
            self.itemSelectionChanged.connect(self.viewport().update)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            idx = self.currentIndex()
            if idx.isValid():
                self.editRequested.emit(idx.row(), idx.column())
                return
        super().keyPressEvent(event)


class DataTable(_BlankGridMixin, QTableWidget):
    """弹窗里的普通数据表（借款、工资明细、状态字典），同样补空白网格。"""

    def __init__(self, rows=0, cols=0, parent=None):
        super().__init__(rows, cols, parent)
        self.setObjectName("DataTable")
        # v1.5.7：选中行统一成浅蓝底 + 深色字。Windows 原生样式会忽略 QSS 的
        # selection-background-color，直接把整行刷成墨绿底，字几乎看不见，改调色板最稳。
        pal = self.palette()
        pal.setColor(QPalette.Highlight, QColor(COLORS["select"]))
        pal.setColor(QPalette.HighlightedText, QColor(COLORS["text"]))
        self.setPalette(pal)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        self.horizontalHeader().setFixedHeight(HEADER_HEIGHT)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignCenter)
        self.horizontalHeader().setHighlightSections(False)
        self.setWordWrap(False)


def apply_shadow_none(widget):
    """占位：本主题不使用重阴影，保持硬朗。"""
    return widget








