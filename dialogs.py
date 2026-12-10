# -*- coding: utf-8 -*-
"""
各类弹窗（统一视觉规范）
------------------------
- AttendanceDialog : 考勤登记（420 宽，状态用大色块按钮，颜色与表格一致）
- WorkerDialog     : 员工资料 + 借款记录（760×560，两列表单）
- LoanDialog       : 单条借款
- SalaryDialog     : 本月工资明细（1000×650，可改补贴/扣款）
- SettingsDialog   : 设置（密码、状态颜色、备份恢复）

约定：只有“必须确认/必须报错”才弹 MessageBox；
普通保存成功一律回主界面状态栏提示，不打断操作。
"""

import math
import os
from datetime import date

from PySide6.QtCore import Qt, QDate, QPointF, QRectF, QTimer, Signal, QMarginsF
from PySide6.QtGui import (QColor, QFont, QPixmap, QPainter, QPen,
                           QFontMetrics, QPolygonF, QPageSize, QPageLayout, QTextDocument, QImage)
from PySide6.QtPrintSupport import QPrinter, QPrintDialog
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QFormLayout,
    QLabel, QLineEdit, QComboBox, QDoubleSpinBox, QDateEdit, QCheckBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QMessageBox, QFileDialog,
    QTabWidget, QWidget, QButtonGroup, QColorDialog, QAbstractItemView,
    QFrame, QScrollArea, QPushButton, QGroupBox, QSpinBox, QSizePolicy,
    QAbstractButton, QMenu,
)

import database as db_mod
import excel_export
from theme import (
    APP_TITLE, COLORS, ROW_HEIGHT, HEADER_HEIGHT, INPUT_HEIGHT,
    button, muted_label, title_label, DataTable, StatCard, STATUS_COLORS,
    status_label, chip_text,
)
from utils import generate_arrow_icon, qss_url, rmb_upper


# ==================================================================
# 通用提示
# ==================================================================

def confirm(parent, text, title="请确认"):
    """确认框：中文按钮，默认停在「取消」，避免误触。"""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon(QMessageBox.Question)
    box.setText(text)
    yes = box.addButton("确定", QMessageBox.AcceptRole)
    no = box.addButton("取消", QMessageBox.RejectRole)
    box.setDefaultButton(no)
    box.exec()
    return box.clickedButton() is yes


def info(parent, text, title="提示"):
    """普通提示框：中文按钮，不吓人。"""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon(QMessageBox.Information)
    box.setText(text)
    box.addButton("知道了", QMessageBox.AcceptRole)
    box.exec()


def error(parent, text, title="出错了"):
    """错误框：只在必须让用户看到失败原因时使用。"""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon(QMessageBox.Critical)
    box.setText(text)
    box.addButton("知道了", QMessageBox.AcceptRole)
    box.exec()


def money(v):
    try:
        return "%.2f" % float(v)
    except Exception:
        return "0.00"


def to_float(text, default=0.0):
    try:
        return float(str(text).strip())
    except Exception:
        return default


def right_label(text):
    lb = QLabel(text)
    lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    lb.setMinimumWidth(72)
    return lb


class StatusButton(QPushButton):
    """
    带状态底色的可选中按钮。
    说明：底色来自数据库里可自定义的状态色，属于数据驱动样式，
    所以在这里按颜色生成；其余控件样式全部在 theme.py 统一管理。
    """

    def __init__(self, text, color, px=14):
        super().__init__(text, parent=None)
        self.setStyleSheet(
            "QPushButton{background:%s;color:%s;border:1px solid #C8D4E0;"
            "border-radius:6px;font-size:%dpx;font-weight:bold;}"
            "QPushButton:hover{border:1px solid %s;}"
            "QPushButton:checked{border:2px solid %s;}"
            % (color, COLORS["text"], px, COLORS["primary"], COLORS["primary"]))


class VerticalChip(QAbstractButton):
    """v1.8.9：竖排状态色块（自绘）。

    QPushButton 画多行文字会把字横向压扁，所以这里自己画：
    圆角矩形底 + 竖排文字，选中时描一圈主色。
    """

    def __init__(self, text, color, px=14, w=38, h=56, parent=None):
        super().__init__(parent)
        self._text = text
        self._color = color
        self._px = px
        self.setCheckable(True)
        self.setFixedSize(w, h)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        checked = self.isChecked()
        p.setPen(QPen(QColor(COLORS["primary"]) if checked else QColor("#C8D4E0"),
                      2 if checked else 1))
        p.setBrush(QColor(self._color))
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 6, 6)
        f = QFont("Microsoft YaHei")
        f.setPixelSize(self._px)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(COLORS["text"]))
        p.drawText(self.rect(), int(Qt.AlignCenter), self._text)
        p.end()


def status_chip(text, color):
    """v1.8.9：竖排状态色块——字数决定字号和块高，四个字也不会被切。

    2 字（整工 / 半工 / 请假）14px、56 高；3 字（仅加班）12px、72 高；
    4 字（班后加班）11px、92 高。块宽统一 38px，竖着排、竖着贴。
    """
    n = text.count("\n") + 1
    px = {1: 14, 2: 14, 3: 12}.get(n, 11)
    h = {1: 44, 2: 56, 3: 72}.get(n, 92)
    return VerticalChip(text, color, px, 38, h)


# ==================================================================
# 转盘音效（v1.8.13）
#   不放外部音频文件：起动时用正弦叠加+一点噪声合成一段很短的"咔"，
#   用 winmm 的 sndPlaySound(SND_MEMORY|SND_ASYNC) 直接播内存里的 wav，
#   既不占磁盘、也不用拖 QtMultimedia 进安装包。
#   想让转盘闭嘴：右键转盘 → 取消「转盘声音」。
# ==================================================================

_SOUND = {"on": True, "data": {}, "last": 0.0, "fn": None}


def _tick_wav(freq=1860.0, dur=0.05, vol=0.5, decay=78.0, noise=0.35):
    """合成一声金属牌被拨动的"咔"：几个非谐分音 + 极短噪声瞬态 + 快衰减。"""
    import io as _io
    import random
    import struct
    import wave

    sr = 22050
    n = max(1, int(sr * dur))
    rnd = random.Random(7)
    buf = bytearray()
    for k in range(n):
        t = k / float(sr)
        env = math.exp(-decay * t)
        attack = min(1.0, t / 0.0012)          # 起音 1.2ms，避免"噗"的直流爆音
        s = (math.sin(2 * math.pi * freq * t) * 0.62
             + math.sin(2 * math.pi * freq * 1.63 * t) * 0.24
             + math.sin(2 * math.pi * freq * 0.50 * t) * 0.14)
        s += rnd.uniform(-1.0, 1.0) * noise * math.exp(-240.0 * t)
        v = int(max(-1.0, min(1.0, s * env * attack * vol)) * 32767)
        buf += struct.pack("<h", v)
    bio = _io.BytesIO()
    w = wave.open(bio, "wb")
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(sr)
    w.writeframes(bytes(buf))
    w.close()
    return bio.getvalue()


def _sound_ready():
    if not _SOUND["data"]:
        try:
            _SOUND["data"]["tick"] = _tick_wav()
            # 停稳的那一下用更低更闷的一声，像牌子落进卡槽
            _SOUND["data"]["soft"] = _tick_wav(freq=1120.0, dur=0.075,
                                               vol=0.34, decay=46.0, noise=0.2)
        except Exception:
            _SOUND["data"]["tick"] = b""
            _SOUND["data"]["soft"] = b""
    if _SOUND["fn"] is None and os.name == "nt":
        try:
            import ctypes
            fn = ctypes.windll.winmm.sndPlaySoundA
            fn.argtypes = (ctypes.c_char_p, ctypes.c_uint)
            fn.restype = ctypes.c_bool
            _SOUND["fn"] = fn
        except Exception:
            _SOUND["fn"] = False
    return bool(_SOUND["data"].get("tick"))


def play_tick(kind="tick", gap=0.022):
    """播一声"咔"。gap 是两次之间的最小间隔，转得快时不至于糊成一片。"""
    if not _SOUND["on"] or os.name != "nt":
        return
    import time as _t
    now = _t.monotonic()
    if gap and now - _SOUND["last"] < gap:
        return
    _SOUND["last"] = now
    try:
        if not _sound_ready():
            return
        data = _SOUND["data"].get(kind) or _SOUND["data"]["tick"]
        # SND_MEMORY 4 | SND_ASYNC 1 | SND_NODEFAULT 2
        _SOUND["fn"](data, 4 | 1 | 2)
    except Exception:
        pass


class StatusWheel(QWidget):
    """v1.8.13：状态转盘 —— 色块围成一圈（扁一点的椭圆），拖着能转，点一下就选中。

    为什么不用一排按钮：状态一多（8 个 + 自定义）一行排不下，弹窗被撑得很宽；
    转盘把状态摆到椭圆上，对话框只要一块地方，拖一下就能翻到后面几个。
    交互：
      · 按住拖动 → 整圈跟着鼠标转（带"咔哒"声、松手有惯性，慢慢停下再吸附格位）
      · 点某个色块 → 选中它并自转到顶上，顶部那格最清楚、其余按远近虚化
      · 右键 → 静音 / 开启转盘声音
    """

    picked = Signal(str)

    CARD_W = 54
    CARD_H = 76
    FLAT = 0.56          # 纵向压扁比例：越小越"扁"

    def __init__(self, items, parent=None):
        """items: [(状态名, 块里的字, 底色)]"""
        super().__init__(parent)
        self.items = list(items)
        self.angle = 0.0          # 整圈的旋转角（度）
        self.vel = 0.0            # 松手后的角速度
        self.current = self.items[0][0] if self.items else ""
        self._drag = False
        self._press = None
        self._last_angle = 0.0
        self._cand = None
        self._snapping = False
        self._target = None
        self._detent = 0
        self._arc_key = None
        self._arc = None
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self.setMinimumSize(470, 274)
        self.setMouseTracking(True)
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("按住拖动可以转动这一圈，点一下色块就选中（右键可关声音）")

    # ---------------- 几何：一横一纵两个半径，压扁成椭圆 ----------------
    def _step(self):
        return 360.0 / max(1, len(self.items))

    def _cw(self):
        """状态多的时候卡片略收一点，扁椭圆两侧才不会叠在一起。"""
        return 54.0 if len(self.items) <= 8 else 48.0

    def _ch(self):
        return 76.0 if len(self.items) <= 8 else 66.0

    def _center(self):
        return QPointF(self.width() / 2.0, self.height() / 2.0)

    def _rx(self):
        # 左右要给卡片留半个宽度，再留一点内边距
        return max(112.0, self.width() / 2.0 - self._cw() / 2.0 - 16)

    def _ry(self):
        # 目标 = 横半径 × 压扁比例；但不能顶出控件（上方还要给指针留位）
        room = self.height() / 2.0 - self._ch() / 2.0 - 24
        return max(self._ch() * 0.50, min(self._rx() * self.FLAT, room))

    def _arc_table(self):
        """椭圆周长的采样表：把"角度"换算成"沿圈走的距离"。

        扁椭圆如果按角度平分，左右两侧的格子会挤在一起（上下两个方向反而很空）；
        按周长平分才均匀，所以先把每个采样角的累计弧长算好，再反查。
        """
        rx, ry = self._rx(), self._ry()
        key = (round(rx, 1), round(ry, 1))
        if getattr(self, "_arc_key", None) == key:
            return self._arc
        n = 360
        ths = [2 * math.pi * k / n for k in range(n + 1)]
        lens = [0.0] * (n + 1)
        px = rx * math.sin(ths[0])
        py = -ry * math.cos(ths[0])
        for k in range(1, n + 1):
            x = rx * math.sin(ths[k])
            y = -ry * math.cos(ths[k])
            lens[k] = lens[k - 1] + math.hypot(x - px, y - py)
            px, py = x, y
        self._arc_key = key
        self._arc = (ths, lens, lens[-1] or 1.0)
        return self._arc

    def _theta_of_t(self, t):
        """t ∈ [0,1) 是"走了整圈的第几成"，换回椭圆参数角（弧度）。"""
        ths, lens, total = self._arc_table()
        target = (t % 1.0) * total
        lo, hi = 0, len(lens) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if lens[mid] < target:
                lo = mid + 1
            else:
                hi = mid
        if lo == 0:
            return ths[0]
        seg = lens[lo] - lens[lo - 1] or 1e-6
        k = (target - lens[lo - 1]) / seg
        return ths[lo - 1] + (ths[lo] - ths[lo - 1]) * k

    def _t_of_theta(self, th):
        """参数角（弧度）→ 弧长位置 t，用来把鼠标位置换算成"转过多少"。"""
        ths, lens, total = self._arc_table()
        n = len(ths) - 1
        pos = (th % (2 * math.pi)) / (2 * math.pi) * n
        i = min(n - 1, int(pos))
        k = pos - i
        return (lens[i] + (lens[i + 1] - lens[i]) * k) / total

    def _card_center(self, i):
        c = self._center()
        # 按周长均分：第 i 个格子放在"第 i/n 圈"的位置上，再随 self.angle 整体转
        t = (self.angle / 360.0 + i / float(max(1, len(self.items)))) % 1.0
        th = self._theta_of_t(t)
        return QPointF(c.x() + self._rx() * math.sin(th),
                       c.y() - self._ry() * math.cos(th))

    def _card_rect(self, i, scale=1.0):
        p = self._card_center(i)
        w = self._cw() * scale
        h = self._ch() * scale
        return QRectF(p.x() - w / 2, p.y() - h / 2, w, h)

    def _angle_of(self, pos):
        """鼠标位置 → 圈上的"转过多少度"。横竖分别归一化再换成弧长位置，
        这样在扁椭圆两侧拖动不会被放大成飞转。"""
        c = self._center()
        dx = (pos.x() - c.x()) / max(1.0, self._rx())
        dy = (c.y() - pos.y()) / max(1.0, self._ry())
        th = math.atan2(dx, dy)
        return self._t_of_theta(th) * 360.0

    def _focus(self, i):
        """0 = 在正下方（最虚），1 = 在正上方（最清楚）。"""
        t = (self.angle / 360.0 + i / float(max(1, len(self.items)))) % 1.0
        deg = math.degrees(self._theta_of_t(t))
        if deg > 180.0:
            deg -= 360.0
        return (1.0 + math.cos(math.radians(deg))) / 2.0

    def _card_at(self, pos):
        for i in range(len(self.items)):
            if self._card_rect(i, 1.02).contains(QPointF(pos)):
                return i
        return None

    # ---------------- 绘制 ----------------
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.fillRect(self.rect(), QColor(COLORS["card"]))

        center = self._center()
        rx, ry = self._rx(), self._ry()
        # 底圈：一条虚线椭圆，让"这是个转盘"一眼能看出来
        pen = QPen(QColor(COLORS["border"]))
        pen.setWidth(1)
        pen.setStyle(Qt.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(center, rx, ry)

        # 远的先画、近的后画：顶部那格自然压在所有格子上
        order = sorted(range(len(self.items)), key=lambda i: self._focus(i))
        for i in order:
            name, text, color = self.items[i]
            self._paint_card(p, i, name, text, color, self._focus(i))
        p.setOpacity(1.0)

        # 顶部指针：画在卡片之后，免得被最上面那格盖住
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(COLORS["primary"]))
        tip = center.y() - ry - self._ch() * 0.62 - 4
        tri = QPolygonF([
            QPointF(center.x() - 7, tip - 12),
            QPointF(center.x() + 7, tip - 12),
            QPointF(center.x(), tip),
        ])
        p.drawPolygon(tri)

        # 圆心只留操作提示（当前状态就是顶上那格，不再重复写一遍，免得和卡片打架）
        f2 = QFont("Microsoft YaHei")
        f2.setPixelSize(11)
        p.setFont(f2)
        p.setPen(QColor(COLORS["muted"]))
        p.drawText(QRectF(center.x() - 100, center.y() - 9, 200, 18),
                   int(Qt.AlignCenter), "拖动旋转 · 点一下选中")
        p.end()

    def _paint_card(self, p, i, name, text, color, f):
        sel = (name == self.current)
        scale = 0.84 + 0.22 * (f ** 1.1) + (0.03 if sel and f > 0.8 else 0.0)
        rect = self._card_rect(i, scale)
        opacity = 0.30 + 0.70 * (f ** 1.25)
        p.setOpacity(opacity)

        c = QColor(color)
        # 越远越往卡片底色上褪，配合低透明度形成"虚化"的层次
        mix = 0.30 * (1.0 - f)
        if mix > 0.01:
            bg = QColor(COLORS["card"])
            c = QColor(int(c.red() * (1 - mix) + bg.red() * mix),
                       int(c.green() * (1 - mix) + bg.green() * mix),
                       int(c.blue() * (1 - mix) + bg.blue() * mix))

        # 顶部那格加一层软投影，看起来是浮起来的
        if f > 0.5:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(24, 48, 78, int(30 * f)))
            p.drawRoundedRect(rect.translated(0, 5), 11, 11)

        if sel and f > 0.7:
            p.setPen(QPen(QColor(COLORS["primary"]), 3))
        elif f > 0.65:
            p.setPen(QPen(QColor("#B9C9DA"), 1.2))
        else:
            p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(rect, 9, 9)

        # 竖排文字：一行一行往下画，和表格里的色块一个观感
        lines = text.split("\n")
        fnt = QFont("Microsoft YaHei")
        fnt.setPixelSize(13 if len(lines) <= 2 else 11)
        fnt.setBold(True)
        p.setFont(fnt)
        tc = QColor(COLORS["text"])
        p.setPen(tc)
        fm = QFontMetrics(fnt)
        total = len(lines) * (fm.ascent() + fm.descent())
        y = rect.center().y() - total / 2.0
        for ln in lines:
            p.drawText(QPointF(rect.center().x() - fm.horizontalAdvance(ln) / 2.0,
                               y + fm.ascent()), ln)
            y += fm.ascent() + fm.descent()
        p.setOpacity(1.0)

    # ---------------- 声音：每过一格响一下 ----------------
    def _detent_check(self):
        idx = int(round(self.angle / self._step()))
        if idx != self._detent:
            self._detent = idx
            play_tick("tick")

    # ---------------- 鼠标：拖动旋转 / 点击选中 ----------------
    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        self._timer.stop()
        self._snapping = False
        self._target = None
        self.vel = 0.0
        self._drag = False
        self._press = event.position()
        self._last_angle = self._angle_of(event.position())
        self._cand = self._card_at(event.position())
        self._detent = int(round(self.angle / self._step()))
        self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if not (event.buttons() & Qt.LeftButton):
            idx = self._card_at(event.position())
            self.setCursor(Qt.PointingHandCursor if idx is not None else Qt.OpenHandCursor)
            return
        cur = self._angle_of(event.position())
        delta = cur - self._last_angle
        while delta > 180:
            delta -= 360
        while delta < -180:
            delta += 360
        self.angle += delta
        self.vel = delta
        self._last_angle = cur
        if (event.position() - self._press).manhattanLength() > 4:
            self._drag = True
        self._detent_check()
        self.update()

    def mouseReleaseEvent(self, event):
        self.setCursor(Qt.OpenHandCursor)
        if not self._drag:
            idx = self._card_at(event.position())
            if idx is not None:
                self._select(self.items[idx][0])
            return
        # 甩一下还有惯性：先按速度转，慢下来再吸附到最近的格位
        if abs(self.vel) > 1.2:
            self._timer.start()
        else:
            self._snap()

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        act = menu.addAction("转盘声音")
        act.setCheckable(True)
        act.setChecked(bool(_SOUND["on"]))

        def _toggle(flag):
            _SOUND["on"] = bool(flag)
            if flag:
                play_tick("soft", gap=0)

        act.toggled.connect(_toggle)
        menu.exec(event.globalPos())

    def _select(self, name):
        play_tick("soft", gap=0)
        if name != self.current:
            self.current = name
            self.picked.emit(name)
        # 选中的那格自己转到最上面，带一段短动画（旋转特效）
        names = [it[0] for it in self.items]
        if name in names:
            self._spin_to(-names.index(name) * self._step())
        self.update()

    def _spin_to(self, target):
        k = round((self.angle - target) / 360.0)
        self._target = target + 360.0 * k
        self.vel = 0.0
        self._snapping = False
        self._timer.start()

    def _tick(self):
        if self._target is not None:
            diff = self._target - self.angle
            if abs(diff) < 0.5:
                self.angle = self._target
                self._target = None
                self._timer.stop()
                play_tick("soft", gap=0)
            else:
                self.angle += diff * 0.22
            self._detent_check()
            self.update()
            return
        if self._snapping:
            step = self._step()
            target = round(self.angle / step) * step
            diff = target - self.angle
            if abs(diff) < 0.6:
                self.angle = target
                self._timer.stop()
                self._snapping = False
                play_tick("soft", gap=0)
            else:
                self.angle += diff * 0.25
            self._detent_check()
            self.update()
            return
        self.angle += self.vel
        self.vel *= 0.92
        if abs(self.vel) < 0.8:
            self.vel = 0.0
            self._snapping = True
        self._detent_check()
        self.update()

    def _snap(self):
        self._snapping = True
        self._timer.start()

    # ---------------- 外部接口 ----------------
    def set_current(self, name):
        if not self.items:
            return
        names = [it[0] for it in self.items]
        if name not in names:
            name = names[0]
        self.current = name
        # 让选中的那一格转到最上面，用户不用自己找
        idx = names.index(name)
        self.angle = -idx * self._step()
        self._detent = int(round(self.angle / self._step()))
        self.update()

    def current_name(self):
        return self.current


# ==================================================================
# 考勤登记
# ==================================================================

class AttendanceDialog(QDialog):
    """点击某个工人某一天 → 选状态、填加班和备注。"""

    def __init__(self, db, worker, day_info, parent=None):
        super().__init__(parent)
        self.db = db
        self.worker = worker
        self.day_info = day_info
        self.result_data = None
        self.setWindowTitle("考勤登记")
        self.setFixedWidth(520)
        # 高度交给内容自己撑（加班小时收起时会缩回去，不留下半屏空白）
        self.setMinimumHeight(430)
        self.setWindowModality(Qt.ApplicationModal)
        self._build()
        self._load()
        self.adjustSize()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # 标题：姓名 + 日期
        head = QHBoxLayout()
        head.setSpacing(8)
        name = QLabel(self.worker["name"])
        name.setObjectName("DialogTitle")
        day = QLabel(self.day_info["date"])
        day.setObjectName("Muted")
        head.addWidget(name)
        head.addWidget(day)
        head.addStretch(1)
        root.addLayout(head)

        sub = muted_label("日工资 %s 元　·　加班单价 %s 元/小时" % (
            money(self.worker.get("daily_wage")), money(self.worker.get("overtime_rate"))))
        root.addWidget(sub)

        # v1.8.12：状态做成转盘（拖着转 + 点一下选中），未录不再作为可选状态
        items = [(n, chip_text(n), self.db.status_color(n))
                 for n in self.db.status_names() if n != "未录"]
        self.wheel = StatusWheel(items, self)
        self.wheel.picked.connect(self._sync_hours_row)
        root.addWidget(self.wheel)

        # 加班小时 / 备注
        form = QFormLayout()
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.spin_hours = QDoubleSpinBox()
        self.spin_hours.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.spin_hours.setRange(0, 24)
        self.spin_hours.setSingleStep(0.5)
        self.spin_hours.setDecimals(1)
        self.spin_hours.setSuffix(" 小时")
        form.addRow("加班小时", self.spin_hours)
        # 加班小时默认收起，只有选中「班后加班 / 仅加班」时才出现（v1.5.2）
        self.form = form
        self.hours_row = form.rowCount() - 1

        self.edit_note = QLineEdit()
        self.edit_note.setPlaceholderText("例如：上午在东区栽苗")
        form.addRow("备注", self.edit_note)
        root.addLayout(form)

        root.addStretch(0)

        # 底部按钮：清空在左，保存取消在右
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.btn_clear = button("清空该天", "ghost")
        self.btn_clear.clicked.connect(self._on_clear)
        self.btn_cancel = button("取消")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_save = button("保存", "primary", min_width=96)
        self.btn_save.clicked.connect(self._on_save)
        bar.addWidget(self.btn_clear)
        bar.addStretch(1)
        bar.addWidget(self.btn_cancel)
        bar.addWidget(self.btn_save)
        root.addLayout(bar)

    def _load(self):
        self.wheel.set_current(self.day_info.get("status") or "出勤")
        self.spin_hours.setValue(float(self.day_info.get("overtime_hours") or 0))
        self.edit_note.setText(self.day_info.get("note") or "")
        self._sync_hours_row()

    @staticmethod
    def _is_overtime(status):
        """三种加班状态才需要填小时；整工、请假这些用不到。"""
        return status in ("班后加班", "半工加班", "仅加班", "加班")

    def _sync_hours_row(self, *args):
        """
        「加班小时」这一行只在选中加班状态时出现（v1.5.2）：
        选中加班且小时还是 0 时，自动给个 1 小时，省得存进去一条 0 小时的加班；
        选回出勤/请假等状态则收起，对话框跟着缩回去，不留一块空白。
        """
        status = self._checked_status()
        show = self._is_overtime(status)
        try:
            self.form.setRowVisible(self.hours_row, show)
        except Exception:
            # 老版本 Qt 没有 setRowVisible，退化成手动隐藏
            self.form.labelForField(self.spin_hours).setVisible(show)
            self.spin_hours.setVisible(show)
        if show and self.spin_hours.value() <= 0:
            self.spin_hours.setValue(1.0)
        # 收起来之后按内容重新算高度，窗口不留一大截空白
        self.adjustSize()

    def _checked_status(self):
        return self.wheel.current_name() or "出勤"

    def _on_save(self):
        status = self._checked_status()
        self.result_data = {
            "date": self.day_info["date"],
            "status": status,
            # 非加班状态一律写 0，避免「仅加班 3h」改成「出勤」后还挂着 3 小时
            "overtime_hours": self.spin_hours.value() if self._is_overtime(status) else 0,
            "note": self.edit_note.text().strip(),
            "clear": False,
        }
        self.accept()

    def _on_clear(self):
        if not confirm(self, "确定把 %s 这天的考勤清空吗？" % self.day_info["date"], "清空考勤"):
            return
        self.result_data = {
            "date": self.day_info["date"],
            "status": "未录",
            "overtime_hours": 0,
            "note": "",
            "clear": True,
        }
        self.accept()


# ==================================================================
# 借款
# ==================================================================

class LoanDialog(QDialog):
    """新增 / 编辑一条借款记录。"""

    def __init__(self, parent=None, loan=None, worker_name=""):
        super().__init__(parent)
        self.loan = loan or {}
        self.setWindowTitle("借款记录")
        self.setFixedWidth(460)
        self._build(worker_name)
        self._load()

    def _build(self, worker_name):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        head = QHBoxLayout()
        head.addWidget(title_label("借款记录"))
        if worker_name:
            head.addWidget(muted_label("工人：%s" % worker_name))
        head.addStretch(1)
        root.addLayout(head)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.edit_date = QDateEdit()
        self.edit_date.setCalendarPopup(True)
        self.edit_date.setDisplayFormat("yyyy-MM-dd")
        form.addRow("借款日期", self.edit_date)

        self.spin_amount = QDoubleSpinBox()
        self.spin_amount.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.spin_amount.setRange(0, 9999999)
        self.spin_amount.setDecimals(2)
        self.spin_amount.setSuffix(" 元")
        form.addRow("借款金额", self.spin_amount)

        self.edit_reason = QLineEdit()
        self.edit_reason.setPlaceholderText("例如：家里急用、买药")
        form.addRow("借款事由", self.edit_reason)

        self.check_deduct = QCheckBox("在本月工资中扣除")
        self.check_deduct.setChecked(True)
        form.addRow("", self.check_deduct)

        self.edit_note = QLineEdit()
        form.addRow("备注", self.edit_note)
        root.addLayout(form)

        root.addStretch(1)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addStretch(1)
        self.btn_cancel = button("取消")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_ok = button("保存", "primary", min_width=96)
        self.btn_ok.clicked.connect(self._on_ok)
        bar.addWidget(self.btn_cancel)
        bar.addWidget(self.btn_ok)
        root.addLayout(bar)

    def _load(self):
        d = self.loan.get("date") or date.today().strftime("%Y-%m-%d")
        qd = QDate.fromString(d, "yyyy-MM-dd")
        self.edit_date.setDate(qd if qd.isValid() else QDate.currentDate())
        self.spin_amount.setValue(float(self.loan.get("amount") or 0))
        self.edit_reason.setText(self.loan.get("reason") or "")
        self.check_deduct.setChecked(bool(self.loan.get("deduct_this_month", 1)))
        self.edit_note.setText(self.loan.get("note") or "")

    def _on_ok(self):
        if self.spin_amount.value() <= 0:
            error(self, "借款金额必须大于 0。", "金额不对")
            return
        self.accept()

    def data(self):
        return {
            "date": self.edit_date.date().toString("yyyy-MM-dd"),
            "amount": self.spin_amount.value(),
            "reason": self.edit_reason.text().strip(),
            "deduct_this_month": self.check_deduct.isChecked(),
            "note": self.edit_note.text().strip(),
        }


# ==================================================================
# 员工资料（含借款）
# ==================================================================

class ClickLabel(QLabel):
    """点一下就能触发动作的标签（用来做身份证缩略图）。"""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self._on_click = None
        self._on_double = None

    def set_on_click(self, func):
        self._on_click = func

    def set_on_double(self, func):
        self._on_double = func

    def mouseReleaseEvent(self, event):
        if self._on_click and event.button() == Qt.LeftButton:
            self._on_click()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self._on_double and event.button() == Qt.LeftButton:
            self._on_double()
        super().mouseDoubleClickEvent(event)


class WageFromDialog(QDialog):
    """
    改工价时的「从哪个月开始生效」（v1.10.0）。
    默认当月：涨工价通常从下个月或这个月算，绝不回头改历史。
    关闭/取消 = 放弃这次保存，工价不动。
    """

    def __init__(self, daily_wage, overtime_rate, parent=None):
        super().__init__(parent)
        self.setWindowTitle("工价生效时间")
        self.setModal(True)
        self.setMinimumWidth(400)
        self.year = 0
        self.month = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        root.addWidget(title_label("新工价从哪个月开始算？", "dialog"))
        tip = muted_label("这个月之前的工资仍按原来的工价，不会被改。\n"
                          "比如 7 月给张建国涨到 %s 元/天，选 2026 年 7 月，5、6 月还是老工价。"
                          % money(daily_wage))
        tip.setWordWrap(True)
        root.addWidget(tip)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.spin_year = QSpinBox()
        self.spin_year.setRange(2000, 2100)
        self.spin_year.setValue(date.today().year)
        self.spin_year.setSuffix(" 年")
        self.spin_month = QSpinBox()
        self.spin_month.setRange(1, 12)
        self.spin_month.setValue(date.today().month)
        self.spin_month.setSuffix(" 月")
        for w in (self.spin_year, self.spin_month):
            w.setMinimumHeight(INPUT_HEIGHT)
            w.setMinimumWidth(110)
        row.addWidget(self.spin_year)
        row.addWidget(self.spin_month)
        row.addStretch(1)
        root.addLayout(row)

        self.lbl_preview = muted_label("")
        root.addWidget(self.lbl_preview)
        self.spin_year.valueChanged.connect(self._update_preview)
        self.spin_month.valueChanged.connect(self._update_preview)
        self._update_preview()

        bar = QHBoxLayout()
        bar.addStretch(1)
        btn_cancel = button("取消")
        self.btn_ok = button("就从这个月起", "primary", min_width=130)
        btn_cancel.clicked.connect(self.reject)
        self.btn_ok.clicked.connect(self._ok)
        bar.addWidget(btn_cancel)
        bar.addWidget(self.btn_ok)
        root.addLayout(bar)

    def _update_preview(self):
        self.lbl_preview.setText("生效后：%d 年 %d 月及以后按新工价；%d 年 %d 月及以前不变。"
                                 % (self.spin_year.value(), self.spin_month.value(),
                                    self.spin_year.value(), self.spin_month.value()))

    def _ok(self):
        self.year = self.spin_year.value()
        self.month = self.spin_month.value()
        self.accept()


class WorkerDialog(QDialog):
    """点击考勤表姓名 → 编辑资料 + 管理借款。"""

    def __init__(self, db, worker_id=None, parent=None, default_team="", tab=0):
        super().__init__(parent)
        self.db = db
        self.worker_id = worker_id
        self.saved = False
        self.worker_name = ""
        self.default_team = default_team
        self.setWindowTitle("员工资料")
        self.resize(760, 560)
        self.setMinimumSize(700, 520)
        self._build()
        self._load()
        if tab:
            self.tabs.setCurrentIndex(tab)

    # ---------- 界面 ----------
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        # 头部
        head = QHBoxLayout()
        head.setSpacing(10)
        self.lbl_title = title_label("员工资料")
        self.lbl_sub = muted_label("")
        head.addWidget(self.lbl_title)
        head.addWidget(self.lbl_sub)
        head.addStretch(1)
        self.lbl_save_state = QLabel("")
        self.lbl_save_state.setStyleSheet("color:%s; font-size:12px;" % COLORS["primary"])
        head.addWidget(self.lbl_save_state)
        root.addLayout(head)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)

        # ===== 基本信息 =====
        page1 = QWidget()
        v1 = QVBoxLayout(page1)
        v1.setContentsMargins(16, 16, 16, 12)
        v1.setSpacing(12)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)

        self.edit_name = QLineEdit()
        self.edit_name.setPlaceholderText("必填，例如：张建国")
        self.edit_phone = QLineEdit()
        self.edit_phone.setPlaceholderText("11 位手机号")
        self.edit_idcard = QLineEdit()
        self.edit_job = QLineEdit()
        self.edit_job.setPlaceholderText("绿化工 / 修剪工 / 小工")
        self.edit_team = QLineEdit()
        self.edit_team.setPlaceholderText("一班 / 二班")

        self.spin_wage = QDoubleSpinBox()
        self.spin_wage.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.spin_wage.setRange(0, 99999)
        self.spin_wage.setDecimals(2)
        self.spin_wage.setSuffix(" 元/天")

        self.edit_hire = QDateEdit()
        self.edit_hire.setCalendarPopup(True)
        self.edit_hire.setDisplayFormat("yyyy-MM-dd")

        # v1.5.8：不再在资料里选「在职 / 离职」，离职改成在考勤表里点某一天标记
        self.lbl_leave = QLabel("—")
        self.lbl_leave.setObjectName("Muted")

        self.edit_note = QLineEdit()
        self.edit_note.setPlaceholderText("例如：负责东区绿化养护")

        # 每位工人自己的加班单价（留空就按设置里的默认单价算）
        self.spin_ot = QDoubleSpinBox()
        self.spin_ot.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.spin_ot.setRange(0, 9999)
        self.spin_ot.setDecimals(2)
        self.spin_ot.setSuffix(" 元/小时")

        grid.addWidget(right_label("姓名 *"), 0, 0)
        grid.addWidget(self.edit_name, 0, 1)
        grid.addWidget(right_label("手机号"), 0, 2)
        grid.addWidget(self.edit_phone, 0, 3)

        grid.addWidget(right_label("身份证号"), 1, 0)
        grid.addWidget(self.edit_idcard, 1, 1)
        grid.addWidget(right_label("工种"), 1, 2)
        grid.addWidget(self.edit_job, 1, 3)

        grid.addWidget(right_label("班组"), 2, 0)
        grid.addWidget(self.edit_team, 2, 1)
        grid.addWidget(right_label("日工资"), 2, 2)
        grid.addWidget(self.spin_wage, 2, 3)

        grid.addWidget(right_label("加班单价"), 3, 0)
        grid.addWidget(self.spin_ot, 3, 1)
        grid.addWidget(right_label("入职日期"), 3, 2)
        grid.addWidget(self.edit_hire, 3, 3)

        grid.addWidget(right_label("离职日期"), 4, 0)
        grid.addWidget(self.lbl_leave, 4, 1)

        grid.addWidget(right_label("备注"), 5, 0)
        grid.addWidget(self.edit_note, 5, 1, 1, 3)

        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        v1.addLayout(grid)

        tip = muted_label("日工资用于工资核算；加班单价留空时按「设置」里的默认单价计算。\n"
                          "离职不在这里选：在考勤表里右键某一天 →「设为离职日」，那天会显示「离」，"
                          "之后的日子不再计入工资。")
        tip.setWordWrap(True)
        v1.addWidget(tip)
        v1.addStretch(1)
        self.tabs.addTab(page1, "基本信息")

        # ===== 证件照片（v1.6.0：身份证正反面上传） =====
        page3 = QWidget()
        v3 = QVBoxLayout(page3)
        v3.setContentsMargins(16, 16, 16, 12)
        v3.setSpacing(10)
        v3.addWidget(muted_label("把身份证拍张照传进来，以后查人、对账号都用得上；"
                                 "图片存在 data/idcards 里，跟着数据目录一起备份。"))
        self.idcard_slots = {}
        for side, text in (("front", "身份证正面（人像面）"), ("back", "身份证反面（国徽面）")):
            box = QGroupBox(text)
            h = QHBoxLayout(box)
            h.setContentsMargins(12, 16, 12, 12)
            h.setSpacing(12)
            preview = ClickLabel("未上传")
            preview.setObjectName("IdCardPreview")
            preview.setFixedSize(168, 106)
            preview.setAlignment(Qt.AlignCenter)
            preview.setCursor(Qt.PointingHandCursor)
            preview.set_on_click(lambda s=side: self._view_idcard(s))
            h.addWidget(preview)
            col = QVBoxLayout()
            col.setSpacing(6)
            btn_pick = button("选择图片…")
            btn_view = button("查看大图")
            btn_del = button("移除")
            btn_pick.clicked.connect(lambda *_, s=side: self._pick_idcard(s))
            btn_view.clicked.connect(lambda *_, s=side: self._view_idcard(s))
            btn_del.clicked.connect(lambda *_, s=side: self._del_idcard(s))
            for b in (btn_pick, btn_view, btn_del):
                b.setMinimumWidth(104)
                col.addWidget(b, 0, Qt.AlignLeft)
            col.addStretch(1)
            h.addLayout(col)
            h.addStretch(1)
            v3.addWidget(box)
            self.idcard_slots[side] = {
                "preview": preview, "pick": btn_pick, "view": btn_view, "del": btn_del,
            }
        self.idcard_files = {"front": "", "back": ""}   # 库里存的文件名
        self.idcard_pending = {"front": "", "back": ""}  # 还没保存时先记着源文件
        v3.addStretch(1)

        # ===== 借款记录 =====
        page2 = QWidget()
        v2 = QVBoxLayout(page2)
        v2.setContentsMargins(16, 16, 16, 12)
        v2.setSpacing(10)

        self.lbl_loan_hint = muted_label("请先保存员工资料，再登记借款。")
        v2.addWidget(self.lbl_loan_hint)

        self.table_loans = DataTable(0, 5)
        self.table_loans.setHorizontalHeaderLabels(["借款日期", "金额(元)", "事由", "本月扣除", "备注"])
        self.table_loans.verticalHeader().setVisible(False)
        self.table_loans.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        self.table_loans.horizontalHeader().setFixedHeight(HEADER_HEIGHT)
        self.table_loans.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table_loans.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table_loans.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hh = self.table_loans.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Fixed)
        hh.setSectionResizeMode(1, QHeaderView.Fixed)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.Fixed)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        self.table_loans.setColumnWidth(0, 110)
        self.table_loans.setColumnWidth(1, 96)
        self.table_loans.setColumnWidth(3, 88)
        self.table_loans.doubleClicked.connect(lambda *_: self._edit_loan())
        v2.addWidget(self.table_loans, 1)

        bar2 = QHBoxLayout()
        bar2.setSpacing(8)
        self.btn_add_loan = button("＋ 新增借款", "primary")
        self.btn_edit_loan = button("编辑")
        self.btn_del_loan = button("删除", "danger")
        self.btn_add_loan.clicked.connect(self._add_loan)
        self.btn_edit_loan.clicked.connect(self._edit_loan)
        self.btn_del_loan.clicked.connect(self._del_loan)
        bar2.addWidget(self.btn_add_loan)
        bar2.addWidget(self.btn_edit_loan)
        bar2.addWidget(self.btn_del_loan)
        bar2.addStretch(1)
        self.lbl_loan_sum = QLabel("合计借款：0.00 元")
        self.lbl_loan_sum.setStyleSheet(
            "font-size:14px; font-weight:bold; color:%s;" % COLORS["primary"])
        bar2.addWidget(self.lbl_loan_sum)
        v2.addLayout(bar2)
        self.tabs.addTab(page2, "借款记录")
        # 证件照片放在最后，保证 tab=1 仍然是借款记录（右键「管理借款」直接跳这页）
        self.tabs.addTab(page3, "证件照片")

        # ===== 底部按钮 =====
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.btn_del_worker = button("删除该员工", "danger")
        self.btn_del_worker.clicked.connect(self._del_worker)
        bar.addWidget(self.btn_del_worker)
        bar.addStretch(1)
        self.btn_cancel = button("取消")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_save = button("保存", "primary", min_width=96)
        self.btn_save.clicked.connect(self._save)
        bar.addWidget(self.btn_cancel)
        bar.addWidget(self.btn_save)
        root.addLayout(bar)

    # ---------- 数据 ----------
    def _load(self):
        if self.worker_id:
            w = self.db.get_worker(self.worker_id)
            if not w:
                error(self, "该员工已不存在，可能已被删除。")
                self.reject()
                return
            self.worker_name = w["name"]
            self.lbl_title.setText(w["name"])
            left = w.get("leave_date") or ""
            self.lbl_sub.setText("%s　·　%s　·　%s" % (
                w.get("job") or "未填工种", w.get("team") or "未分班组",
                ("已离职 %s" % left) if left else "在职"))
            self.edit_name.setText(w["name"])
            self.edit_phone.setText(w["phone"] or "")
            self.edit_idcard.setText(w["id_card"] or "")
            self.edit_job.setText(w["job"] or "")
            self.edit_team.setText(w["team"] or "")
            self.spin_wage.setValue(float(w["daily_wage"] or 0))
            self.spin_ot.setValue(float(w["overtime_rate"] or 0))
            qd = QDate.fromString(w["hire_date"] or "", "yyyy-MM-dd")
            self.edit_hire.setDate(qd if qd.isValid() else QDate.currentDate())
            self.lbl_leave.setText(left if left else "在职（未标记离职）")
            self.edit_note.setText(w["note"] or "")
            self.idcard_files["front"] = w.get("id_card_front") or ""
            self.idcard_files["back"] = w.get("id_card_back") or ""
            self.idcard_pending["front"] = ""
            self.idcard_pending["back"] = ""
            self._refresh_idcard("front")
            self._refresh_idcard("back")
            self._set_loans_enabled(True)
            self._refresh_loans()
        else:
            self.lbl_title.setText("新增员工")
            self.lbl_sub.setText("填写基本信息后保存，再登记借款")
            self.edit_hire.setDate(QDate.currentDate())
            self.spin_ot.setValue(self.db.default_overtime_rate())
            self.edit_team.setText(self.default_team or "")
            self._set_loans_enabled(False)
            self.btn_del_worker.setEnabled(False)

    def _set_loans_enabled(self, enabled):
        self.lbl_loan_hint.setVisible(not enabled)
        for w in (self.table_loans, self.btn_add_loan, self.btn_edit_loan, self.btn_del_loan):
            w.setEnabled(enabled)

    # ---------- 身份证照片 ----------
    def _idcard_source(self, side):
        """优先用刚选的源文件，其次用库里存的图片；都没有返回空串。"""
        if self.idcard_pending[side]:
            return self.idcard_pending[side]
        return self.db.idcard_abs(self.idcard_files.get(side, ""))

    def _refresh_idcard(self, side):
        slot = self.idcard_slots[side]
        src = self._idcard_source(side)
        if src and os.path.exists(src):
            pix = QPixmap(src)
            if not pix.isNull():
                slot["preview"].setPixmap(
                    pix.scaled(slot["preview"].size(), Qt.KeepAspectRatio,
                               Qt.SmoothTransformation))
                slot["preview"].setToolTip("点一下看大图")
                slot["view"].setEnabled(True)
                slot["del"].setEnabled(True)
                return
        slot["preview"].setPixmap(QPixmap())
        slot["preview"].setText("未上传")
        slot["preview"].setToolTip("")
        slot["view"].setEnabled(False)
        slot["del"].setEnabled(False)

    def _pick_idcard(self, side):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择身份证照片", "",
            "图片文件 (*.png *.jpg *.jpeg *.bmp *.webp)")
        if not path:
            return
        if self.worker_id:
            try:
                self.idcard_files[side] = self.db.save_idcard(self.worker_id, side, path)
                self.db.conn.commit()
            except Exception as e:
                error(self, "保存图片失败：%s" % e)
                return
            self.idcard_pending[side] = ""
            self.lbl_save_state.setText("照片已保存")
        else:
            # 员工还没建档，先把路径记着，点保存时再一起落盘
            self.idcard_pending[side] = path
        self._refresh_idcard(side)

    def _view_idcard(self, side):
        src = self._idcard_source(side)
        if not src or not os.path.exists(src):
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("身份证照片")
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(10, 10, 10, 10)
        lab = QLabel()
        lab.setAlignment(Qt.AlignCenter)
        pix = QPixmap(src)
        screen = self.screen().availableGeometry() if self.screen() else None
        max_w = 900 if screen is None else min(1000, int(screen.width() * 0.7))
        max_h = 600 if screen is None else min(700, int(screen.height() * 0.7))
        lab.setPixmap(pix.scaled(max_w, max_h, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        lay.addWidget(lab)
        btn = button("关闭")
        btn.clicked.connect(dlg.accept)
        bar = QHBoxLayout()
        bar.addStretch(1)
        bar.addWidget(btn)
        lay.addLayout(bar)
        dlg.exec()

    def _del_idcard(self, side):
        if self.idcard_pending[side] and not self.worker_id:
            self.idcard_pending[side] = ""
            self._refresh_idcard(side)
            return
        if not self.idcard_files.get(side):
            self.idcard_pending[side] = ""
            self._refresh_idcard(side)
            return
        if not confirm(self, "确定移除这张身份证照片吗？图片文件会一起删掉。", "移除照片"):
            return
        try:
            self.db.remove_idcard(self.worker_id, side)
            self.db.conn.commit()
        except Exception as e:
            error(self, "移除失败：%s" % e)
            return
        self.idcard_files[side] = ""
        self.idcard_pending[side] = ""
        self._refresh_idcard(side)

    def _refresh_loans(self):
        if not self.worker_id:
            return
        loans = self.db.get_loans(self.worker_id)
        self.table_loans.setRowCount(0)
        total = 0.0
        for loan in loans:
            r = self.table_loans.rowCount()
            self.table_loans.insertRow(r)

            item0 = QTableWidgetItem(loan["date"] or "")
            item0.setData(Qt.UserRole, loan["id"])
            item0.setTextAlignment(Qt.AlignCenter)
            self.table_loans.setItem(r, 0, item0)

            item1 = QTableWidgetItem(money(loan["amount"]))
            item1.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            item1.setForeground(QColor(COLORS["danger"]))
            self.table_loans.setItem(r, 1, item1)

            self.table_loans.setItem(r, 2, QTableWidgetItem(loan["reason"] or ""))

            item3 = QTableWidgetItem("是" if loan["deduct_this_month"] else "否")
            item3.setTextAlignment(Qt.AlignCenter)
            self.table_loans.setItem(r, 3, item3)

            self.table_loans.setItem(r, 4, QTableWidgetItem(loan["note"] or ""))
            total += float(loan["amount"] or 0)
        self.lbl_loan_sum.setText("合计借款：%s 元（%d 条）" % (money(total), len(loans)))

    def _current_loan_id(self):
        row = self.table_loans.currentRow()
        if row < 0:
            return None
        item = self.table_loans.item(row, 0)
        return item.data(Qt.UserRole) if item else None

    def _add_loan(self):
        if not self.worker_id:
            error(self, "请先保存员工资料。")
            return
        dlg = LoanDialog(self, None, self.edit_name.text().strip())
        if dlg.exec() == QDialog.Accepted:
            self.db.add_loan(self.worker_id, dlg.data())
            self._refresh_loans()
            self.lbl_save_state.setText("借款已保存")

    def _edit_loan(self):
        loan_id = self._current_loan_id()
        if not loan_id:
            error(self, "请先在表格里选中一条借款记录。")
            return
        loans = {l["id"]: l for l in self.db.get_loans(self.worker_id)}
        dlg = LoanDialog(self, loans.get(loan_id), self.edit_name.text().strip())
        if dlg.exec() == QDialog.Accepted:
            self.db.update_loan(loan_id, dlg.data())
            self._refresh_loans()
            self.lbl_save_state.setText("借款已更新")

    def _del_loan(self):
        loan_id = self._current_loan_id()
        if not loan_id:
            error(self, "请先在表格里选中一条借款记录。")
            return
        if not confirm(self, "删除后无法恢复，确定删除这条借款记录吗？", "删除借款"):
            return
        self.db.delete_loan(loan_id)
        self._refresh_loans()
        self.lbl_save_state.setText("借款已删除")

    # ---------- 保存 / 删除 ----------
    def _collect(self):
        # v1.5.8：离职日期由考勤表里的「设为离职日」维护，这里原样带回去，不动它
        keep_leave = ""
        if self.worker_id:
            old = self.db.get_worker(self.worker_id)
            keep_leave = (old or {}).get("leave_date", "") or ""
        return {
            "name": self.edit_name.text().strip(),
            "phone": self.edit_phone.text().strip(),
            "id_card": self.edit_idcard.text().strip(),
            "job": self.edit_job.text().strip(),
            "team": self.edit_team.text().strip(),
            "daily_wage": self.spin_wage.value(),
            "overtime_rate": self.spin_ot.value(),
            "hire_date": self.edit_hire.date().toString("yyyy-MM-dd"),
            "leave_date": keep_leave,
            "status": "在职",
            "note": self.edit_note.text().strip(),
        }

    def _save(self):
        data = self._collect()
        if not data["name"]:
            error(self, "姓名不能为空。", "保存失败")
            self.edit_name.setFocus()
            return
        try:
            if self.worker_id:
                # v1.10：工价变了要先问"从哪个月起生效"，只写一条新记录，不回头改历史
                old = self.db.get_worker(self.worker_id) or {}
                changed = (abs(float(old.get("daily_wage") or 0) - float(data["daily_wage"])) > 1e-9 or
                           abs(float(old.get("overtime_rate") or 0) - float(data["overtime_rate"])) > 1e-9)
                wage_from = None
                if changed:
                    dlg = WageFromDialog(data["daily_wage"], data["overtime_rate"], self)
                    if dlg.exec() != QDialog.Accepted:
                        self.lbl_save_state.setText("未保存：工价生效时间没确认")
                        return
                    wage_from = (dlg.year, dlg.month)
                self.db.update_worker(self.worker_id, data, wage_from=wage_from)
            else:
                self.worker_id = self.db.add_worker(data)
                self.btn_del_worker.setEnabled(True)
                self._set_loans_enabled(True)
            # 新建时选的身份证照片，现在有了工号，补落盘
            for side in ("front", "back"):
                src = self.idcard_pending.get(side, "")
                if src and self.worker_id:
                    try:
                        self.idcard_files[side] = self.db.save_idcard(self.worker_id, side, src)
                        self.idcard_pending[side] = ""
                    except Exception:
                        pass
            self.db.conn.commit()
            for side in ("front", "back"):
                self._refresh_idcard(side)
            self.worker_name = data["name"]
            self.lbl_title.setText(data["name"])
            self.lbl_sub.setText("%s　·　%s　·　%s" % (
                data["job"] or "未填工种", data["team"] or "未分班组",
                ("已离职 %s" % data["leave_date"]) if data["leave_date"] else "在职"))
            self._refresh_loans()
            self.saved = True
            self.lbl_save_state.setText("已保存 %s" % date.today().strftime("%H:%M"))
        except Exception as e:
            error(self, "保存失败：%s" % e)

    def _del_worker(self):
        if not self.worker_id:
            return
        name = self.edit_name.text().strip()
        if not confirm(self, "确定删除员工「%s」吗？\n\n该员工的考勤、借款、工资调整会一起删除，且无法恢复！" % name,
                       "删除员工"):
            return
        if not confirm(self, "二次确认：真的要永久删除「%s」的全部数据吗？" % name, "删除员工"):
            return
        self.db.delete_worker(self.worker_id)
        self.worker_id = None
        self.saved = True
        self.accept()


# ==================================================================
# 工资明细
# ==================================================================

class SalaryDialog(QDialog):
    """本月工资明细：显示核算过程；补贴 / 扣款 / 应发 直接改，改完即时保存。"""

    # v1.6.2：去掉「手动调整」列，应发可以直接改（差额自动记成手动调整，数据不丢）
    # v1.10.0：加「已发 / 欠发」两列，实发以发放台账为准，欠发 = 应发 − 已发
    COLS = ["姓名", "工种", "日工资", "整工", "半工", "加班", "折算", "加班h",
            "加班费", "补贴", "扣款", "借支", "应发", "已发", "欠发", "备注"]
    COL_SUBSIDY = 9
    COL_DEDUCT = 10
    COL_LOAN = 11
    COL_TOTAL = 12
    COL_PAID = 13
    COL_UNPAID = 14
    COL_NOTE = 15

    def __init__(self, db, year, month, parent=None):
        super().__init__(parent)
        self.db = db
        self.year = year
        self.month = month
        self.rows = []
        self._loading = False
        self.setWindowTitle("工资核算  %d年%d月" % (year, month))
        self.resize(1120, 660)
        self.setMinimumSize(980, 560)
        self._build()
        self.reload()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(10)

        head = QHBoxLayout()
        head.addWidget(title_label("%d年%d月 工资明细" % (self.year, self.month)))
        head.addStretch(1)
        head.addWidget(muted_label("应发 = 整工×日工资 + 半工×0.5×日工资 + 加班h×单价 + 补贴 − 扣款 − 本月借支"
                                   "（班后加班计入出勤，仅加班只算小时；带 ✎ 的列双击就能改）"))
        root.addLayout(head)

        # v1.7.0：人多了按名字找；月底还能一键筛出「谁还没记考勤」
        find_row = QHBoxLayout()
        find_row.setSpacing(8)
        self.edit_find = QLineEdit()
        self.edit_find.setPlaceholderText("按姓名 / 工种查找")
        self.edit_find.setClearButtonEnabled(True)
        self.edit_find.setFixedWidth(190)
        self.edit_find.setMinimumHeight(28)
        self.edit_find.textChanged.connect(lambda *_: self._filter_rows())
        find_row.addWidget(self.edit_find)
        self.btn_missing = button("只看没记考勤的", "ghost", height=28)
        self.btn_missing.setCheckable(True)
        self.btn_missing.setObjectName("CardBtn")
        self.btn_missing.toggled.connect(lambda *_: self._filter_rows())
        find_row.addWidget(self.btn_missing)
        self.lbl_missing = muted_label("")
        find_row.addWidget(self.lbl_missing)
        find_row.addStretch(1)
        root.addLayout(find_row)

        self.table = DataTable(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        # v1.8.0：不再用底色提示可编辑，改成表头带 ✎（抬头就知道哪几列能改）
        for c in (self.COL_SUBSIDY, self.COL_DEDUCT, self.COL_TOTAL, self.COL_NOTE):
            hitem = self.table.horizontalHeaderItem(c)
            if hitem is not None:
                hitem.setText(hitem.text() + " ✎")
                hitem.setToolTip("双击这一格就能改，改完自动保存")
        self.table.setToolTip("带 ✎ 的列（补贴 / 扣款 / 应发 / 备注）双击即可修改，改完自动保存")
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        self.table.horizontalHeader().setFixedHeight(HEADER_HEIGHT)
        # v1.8.0：工资表不要背景色（隔行色、可编辑格的浅黄都去掉），只留文字和细格线
        self.table.setAlternatingRowColors(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Interactive)
        hh.setStretchLastSection(True)
        widths = [78, 64, 66, 50, 50, 46, 54, 56, 74, 74, 74, 78, 92, 76, 76]
        for i, w in enumerate(widths):
            self.table.setColumnWidth(i, w)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.cellDoubleClicked.connect(self._on_double_click)
        root.addWidget(self.table, 1)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.lbl_total = QLabel("合计应发：0.00 元")
        self.lbl_total.setStyleSheet(
            "font-size:16px; font-weight:bold; color:%s;" % COLORS["primary"])
        bar.addWidget(self.lbl_total)
        bar.addWidget(muted_label("改完自动保存；点一行后登记发放 / 打印确认单"))
        bar.addStretch(1)
        self.btn_pay = button("登记发放")
        self.btn_sheet = button("打印确认单")
        self.btn_reload = button("重新计算")
        self.btn_export = button("导出 Excel")
        self.btn_close = button("关闭")
        self.btn_pay.clicked.connect(self._open_payment)
        self.btn_sheet.clicked.connect(self._print_sheet)
        self.btn_reload.clicked.connect(self.reload)
        self.btn_export.clicked.connect(self._export)
        self.btn_close.clicked.connect(self.accept)
        for b in (self.btn_pay, self.btn_sheet, self.btn_reload, self.btn_export, self.btn_close):
            bar.addWidget(b)
        root.addLayout(bar)

    def reload(self):
        self.rows = self.db.month_summary(self.year, self.month)
        self._loading = True
        self.table.setRowCount(0)
        for item in self.rows:
            r = self.table.rowCount()
            self.table.insertRow(r)
            values = [
                item["name"], item["job"], "%.0f" % item["daily_wage"],
                str(item["full_days"]), str(item["half_days"]),
                str(item.get("ot_after_cnt") or 0), "%.1f" % item["days"],
                "%.1f" % item["overtime"], money(item["ot_pay"]),
                money(item["subsidy"]), money(item["deduction"]),
                money(item["loan_deduct"]), money(item["total"]),
                money(item.get("paid") or 0), money(item.get("unpaid") or 0),
                item.get("adj_note", "") or item.get("note", ""),
            ]
            for c, v in enumerate(values):
                cell = QTableWidgetItem(str(v))
                if c in (self.COL_SUBSIDY, self.COL_DEDUCT, self.COL_TOTAL, self.COL_NOTE):
                    cell.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsEditable)
                else:
                    cell.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
                if c in (2, 8, 9, 10, 11, 12, 13, 14):
                    cell.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                else:
                    cell.setTextAlignment(Qt.AlignCenter)
                if c == self.COL_TOTAL:
                    font = QFont()
                    font.setBold(True)
                    cell.setFont(font)
                    cell.setForeground(QColor(COLORS["primary"]))
                    if item.get("adjust"):
                        cell.setToolTip("含手动调整 %s 元（改这里等于直接定这个月的应发）"
                                        % money(item.get("adjust")))
                if c == self.COL_UNPAID:
                    unpaid = float(item.get("unpaid") or 0)
                    if unpaid > 0.005:
                        cell.setForeground(QColor(COLORS["danger"]))
                        cell.setToolTip("还差 %s 元没发（点右下「登记发放」记一笔）" % money(unpaid))
                    elif unpaid < -0.005:
                        cell.setForeground(QColor(COLORS["primary"]))
                        cell.setToolTip("多发 %s 元，可在下个月扣回" % money(-unpaid))
                    else:
                        cell.setForeground(QColor(COLORS["muted"]))
                if c == self.COL_NOTE:
                    cell.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                self.table.setItem(r, c, cell)
        self._loading = False
        self._filter_rows()

    def _row_values(self, r):
        """返回 (基础+加班+补贴-扣款-借支, 当前应发)。"""
        item = self.rows[r]
        base = item["daily_wage"] * item["full_days"] + item["daily_wage"] * 0.5 * item["half_days"]
        ot_pay = item["overtime"] * item["ot_rate"]
        subsidy = to_float(self.table.item(r, self.COL_SUBSIDY).text())
        deduction = to_float(self.table.item(r, self.COL_DEDUCT).text())
        plain = base + ot_pay + subsidy - deduction - item["loan_deduct"]
        total = to_float(self.table.item(r, self.COL_TOTAL).text())
        return plain, total

    def _save_row(self, r):
        """这一行改完立刻落库（补贴、扣款、备注、以及应发的差额）。"""
        item = self.rows[r]
        subsidy = to_float(self.table.item(r, self.COL_SUBSIDY).text())
        deduction = to_float(self.table.item(r, self.COL_DEDUCT).text())
        note = self.table.item(r, self.COL_NOTE).text()
        plain, total = self._row_values(r)
        adjust = round(total - plain, 2)
        try:
            self.db.save_adjustment(item["worker_id"], self.year, self.month,
                                    subsidy, deduction, note, adjust)
            self.db.conn.commit()
        except Exception as e:
            error(self, "保存失败：%s" % e)

    def _on_item_changed(self, item):
        if self._loading:
            return
        r, c = item.row(), item.column()
        if c not in (self.COL_SUBSIDY, self.COL_DEDUCT, self.COL_TOTAL):
            if c == self.COL_NOTE:
                self._save_row(r)
            return
        val = to_float(item.text(), None)
        if val is None:
            val = 0.0
        self._loading = True
        item.setText(money(val))
        self._loading = False
        self._save_row(r)
        self._update_total()
        self.lbl_total.setText(self.lbl_total.text() + "　·　已自动保存")

    def _on_double_click(self, row, col):
        """双击姓名（或任意只读格）看这个月的考勤与工资构成。"""
        if row < 0 or row >= len(self.rows) or col in (
                self.COL_SUBSIDY, self.COL_DEDUCT, self.COL_TOTAL, self.COL_NOTE):
            return
        item = self.rows[row]
        worker = self.db.get_worker(item["worker_id"]) or {"name": item["name"]}
        dlg = MonthDetailDialog(self.db, worker, self.year, self.month, item, parent=self)
        dlg.exec()

    def _update_total(self):
        total = paid = 0.0
        shown = 0
        for r in range(self.table.rowCount()):
            if self.table.isRowHidden(r):
                continue
            total += to_float(self.table.item(r, self.COL_TOTAL).text())
            paid += to_float(self.table.item(r, self.COL_PAID).text())
            shown += 1
        self.lbl_total.setText("应发 %s　·　已发 %s　·　欠发 %s 元　（%d 人）"
                               % (money(total), money(paid), money(total - paid), shown))

    def _selected_item(self):
        """当前选中的那一行（没选/被筛掉就提示一下）。"""
        r = self.table.currentRow()
        if r < 0 or r >= len(self.rows) or self.table.isRowHidden(r):
            info(self, "先在表里点一行，选中要操作的人")
            return None
        return self.rows[r]

    def _open_payment(self):
        item = self._selected_item()
        if not item:
            return
        PaymentDialog(self.db, item, self.year, self.month, self).exec()
        self.reload()

    def _print_sheet(self):
        item = self._selected_item()
        if not item:
            return
        ConfirmSheetDialog(self.db, item, self.year, self.month, self).exec()

    def _filter_rows(self):
        """按姓名/工种过滤，以及「只看没记考勤的」开关（v1.7.0，只隐藏行、不动数据）。"""
        kw = self.edit_find.text().strip()
        only_missing = self.btn_missing.isChecked()
        shown = 0
        for r, item in enumerate(self.rows):
            hit = (not kw) or (kw in (item["name"] or "")) or (kw in (item.get("job") or ""))
            if only_missing and float(item.get("days") or 0) > 0:
                hit = False
            self.table.setRowHidden(r, not hit)
            if hit:
                shown += 1
        total = len(self.rows)
        missing = sum(1 for i in self.rows if float(i.get("days") or 0) <= 0)
        if not total:
            self.lbl_missing.setText("这个月还没有员工，先到主界面新增员工")
        elif kw or only_missing:
            self.lbl_missing.setText("筛出 %d / %d 人　·　本月还没记考勤 %d 人" % (shown, total, missing))
        elif missing:
            self.lbl_missing.setText("本月还有 %d 人没有考勤记录（点右边按钮只看他们）" % missing)
        else:
            self.lbl_missing.setText("本月员工都记过考勤了")
        self._update_total()

    def _save(self):
        for r in range(len(self.rows)):
            self._save_row(r)
        self.reload()
        self.lbl_total.setText(self.lbl_total.text() + "　·　已保存")

    def _export(self):
        from PySide6.QtCore import QStandardPaths
        default_dir = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation) or os.getcwd()
        default_name = excel_export.default_export_name("salary", self.year, self.month)
        path, _ = QFileDialog.getSaveFileName(
            self, "导出工资明细", os.path.join(default_dir, default_name), "Excel 文件 (*.xlsx)")
        if not path:
            return
        try:
            excel_export.export_salary(self.db, self.year, self.month, path)
            self.lbl_total.setText("已导出：%s" % os.path.basename(path))
            QTimer.singleShot(4000, self._update_total)
        except Exception as e:
            error(self, "导出失败：%s" % e)


# ==================================================================
# 年度结算（v1.6.1：卡片式重做，一人一张卡 + 月份小色块）
# ==================================================================

class SettleChip(ClickLabel):
    """月份小色块：待结=浅蓝、已结=浅绿，点一下选中这个月。"""

    def __init__(self, text, paid, parent=None):
        super().__init__(text, parent)
        self.setObjectName("SettleChip")
        self.setAlignment(Qt.AlignCenter)
        self.setProperty("paid", "1" if paid else "0")
        self.setProperty("sel", "0")
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)

    def set_selected(self, on):
        self.setProperty("sel", "1" if on else "0")
        self.style().unpolish(self)
        self.style().polish(self)


class SettlementDialog(QDialog):
    """
    年度结算：一个人一张卡片，月份用小色块排开——
    点色块选月份（再点按钮标记/取消），点右侧金额可以手调全年额度。
    """

    def __init__(self, db, year, parent=None):
        super().__init__(parent)
        self.db = db
        self.year = year
        self.rows = []
        self.sel = None        # (worker_id, month) 当前选中的月份
        self.chips = {}        # (worker_id, month) -> SettleChip
        self.setObjectName("SettleDialog")
        self.setWindowTitle("年度结算")
        self.resize(1060, 720)
        self.setMinimumSize(920, 560)
        self._build()
        self.reload()

    # ---------------- 界面 ----------------
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 12)
        root.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(title_label("年度结算"))

        # v1.8.0：结算口径——以农历年为准（春节为界），公历年做对照
        self.chip_lunar = QPushButton("农历年")
        self.chip_greg = QPushButton("公历年")
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        for b_ in (self.chip_lunar, self.chip_greg):
            b_.setObjectName("Chip")
            b_.setCheckable(True)
            b_.setCursor(Qt.PointingHandCursor)
            self._mode_group.addButton(b_)
        self.chip_lunar.setChecked(True)
        self.chip_lunar.setToolTip("以春节为界：农历一年 = 公历本年 2 月 — 次年 1 月")
        self.chip_greg.setToolTip("按自然年 1—12 月结算（和老版本一致）")
        self.chip_lunar.clicked.connect(lambda *_: self.reload())
        self.chip_greg.clicked.connect(lambda *_: self.reload())
        head.addWidget(self.chip_lunar)
        head.addWidget(self.chip_greg)

        self.spin_year = QSpinBox()
        self.spin_year.setButtonSymbols(QSpinBox.NoButtons)
        self.spin_year.setRange(2000, 2100)
        self.spin_year.setValue(self.year)
        self.spin_year.setSuffix(" 年")
        self.spin_year.setFixedWidth(106)
        self.spin_year.valueChanged.connect(self.reload)
        head.addWidget(self.spin_year)

        head.addWidget(QLabel("员工"))
        self.combo_worker = QComboBox()
        self.combo_worker.setFixedWidth(140)
        self.combo_worker.currentIndexChanged.connect(lambda *_: self._fill_cards())
        head.addWidget(self.combo_worker)

        self.btn_refresh = button("刷新")
        self.btn_refresh.clicked.connect(self.reload)
        head.addWidget(self.btn_refresh)

        # v1.7.0：按人筛「还没结清的」，年底结账不用一张张翻
        self.chip_all = QPushButton("全部")
        self.chip_unpaid = QPushButton("未结清")
        self.chip_paid = QPushButton("已结清")
        self._filter_group = QButtonGroup(self)
        self._filter_group.setExclusive(True)
        for i, b in enumerate((self.chip_all, self.chip_unpaid, self.chip_paid)):
            b.setObjectName("Chip")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self._filter_group.addButton(b, i)
            b.clicked.connect(lambda *_: self._fill_cards())
            head.addWidget(b)
        self.chip_all.setChecked(True)

        # 用胶囊按钮代替复选框：和旁边的「全部/未结清/已结清」同一副样子
        self.chk_only = QPushButton("只看有记录的月份")
        self.chk_only.setObjectName("Chip")
        self.chk_only.setCheckable(True)
        self.chk_only.setCursor(Qt.PointingHandCursor)
        self.chk_only.setChecked(True)
        self.chk_only.setToolTip("去掉勾就显示 12 个月全格子（没记录的显示「—」）")
        self.chk_only.toggled.connect(lambda *_: self._fill_cards())
        head.addWidget(self.chk_only)
        head.addStretch(1)
        formula = muted_label("算法同「工资核算」页")
        formula.setToolTip("应发 = 出勤×日工资 + 半天×0.5 + 加班h×单价 + 补贴 − 扣款 ± 调整 − 借支\n"
                           "算法和工资核算页完全一致，这里只是按 1-12 月摊开看")
        head.addWidget(formula)
        root.addLayout(head)

        # 口径说明（农历模式才显示，让「正月=公历2月」一眼看懂）
        self.lbl_mode = muted_label("")
        self.lbl_mode.setWordWrap(True)
        root.addWidget(self.lbl_mode)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)
        self.card_total = StatCard("全年应发（元）", "0.00")
        self.card_paid = StatCard("已结清金额（元）", "0.00")
        self.card_left = StatCard("待结清金额（元）", "0.00")
        self.card_done = StatCard("已结清人数", "0 / 0")
        for c in (self.card_total, self.card_paid, self.card_left, self.card_done):
            cards_row.addWidget(c, 1)
        root.addLayout(cards_row)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName("SettleContent")
        self.cards_box = QVBoxLayout(content)
        self.cards_box.setContentsMargins(2, 2, 6, 2)
        self.cards_box.setSpacing(10)
        self.cards_box.addStretch(1)
        self.scroll.setWidget(content)
        root.addWidget(self.scroll, 1)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.lbl_hint = muted_label("点月份色块选中，再按「标记已结算」；双击右侧金额可以手调全年额度")
        bar.addWidget(self.lbl_hint)
        bar.addStretch(1)
        self.btn_settle = button("标记已结算", "primary")
        self.btn_unsettle = button("取消结算")
        self.btn_export = button("导出 Excel")
        self.btn_close = button("关闭")
        self.btn_settle.clicked.connect(self._mark_settled)
        self.btn_unsettle.clicked.connect(self._unmark)
        self.btn_export.clicked.connect(self._export)
        self.btn_close.clicked.connect(self.accept)
        for b in (self.btn_settle, self.btn_unsettle, self.btn_export, self.btn_close):
            bar.addWidget(b)
        root.addLayout(bar)

    # ---------------- 数据 ----------------
    # 农历月名（以春节为界，正月对应公历 2 月，腊月对应次年 1 月）
    LUNAR_MONTHS = ("正月", "二月", "三月", "四月", "五月", "六月",
                    "七月", "八月", "九月", "十月", "冬月", "腊月")
    LUNAR_ORDER = (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 1)

    def _lunar(self):
        return self.chip_lunar.isChecked()

    @staticmethod
    def _zero_row(base, gyear, month, label):
        """农历年里某人还没入职/已离职的那几个月，摆一个空格子占位。"""
        r = dict(base)
        r.update({"gyear": gyear, "month": month, "label": label,
                  "settle": None, "settled": False,
                  "sum": {"total": 0.0, "days": 0.0, "overtime": 0.0,
                          "loan_deduct": 0.0, "subsidy": 0.0, "deduction": 0.0,
                          "adjust": 0.0, "half_days": 0.0, "full_days": 0,
                          "ot_after_cnt": 0, "ot_only_cnt": 0}})
        return r

    def _collect_rows(self):
        """
        当前口径下的 12 个月。

        公历：直接取 1—12 月；
        农历：农历 Y 年 = 公历 Y 年 2 月 … (Y+1) 年 1 月，金额还是取对应公历月的应发，
              所以和「工资核算」页的数字完全对得上，只是换了月份的叫法。
        """
        y = self.spin_year.value()
        if not self._lunar():
            rows = self.db.year_settlement_rows(y)
            for r in rows:
                r["gyear"] = y
                r["label"] = "%d月" % r["month"]
            return rows

        first = self.db.year_settlement_rows(y)
        nxt = self.db.year_settlement_rows(y + 1)
        merged = {}
        order = []
        for r in [x for x in first if x["month"] >= 2] + [x for x in nxt if x["month"] == 1]:
            wid = r["worker_id"]
            if wid not in merged:
                merged[wid] = {}
                order.append(wid)
            merged[wid][r["month"]] = r

        out = []
        for wid in order:
            got = merged[wid]
            base = dict(next(iter(got.values())))
            for i, m in enumerate(self.LUNAR_ORDER):
                label = "%s·%d月" % (self.LUNAR_MONTHS[i], m)
                gyear = y if m >= 2 else y + 1
                r = got.get(m)
                if r is None:
                    out.append(self._zero_row(base, gyear, m, label))
                else:
                    r = dict(r)
                    r["gyear"] = gyear
                    r["label"] = label
                    out.append(r)
        return out

    def reload(self):
        keep = self.combo_worker.currentData()
        rows = self._collect_rows()
        self.combo_worker.blockSignals(True)
        self.combo_worker.clear()
        self.combo_worker.addItem("全部员工", None)
        seen = set()
        for r in rows:
            if r["worker_id"] in seen:
                continue
            seen.add(r["worker_id"])
            self.combo_worker.addItem(r["name"], r["worker_id"])
        idx = self.combo_worker.findData(keep) if keep else 0
        self.combo_worker.setCurrentIndex(idx if idx >= 0 else 0)
        self.combo_worker.blockSignals(False)
        self._update_mode_text()
        self._fill_cards()

    def _update_mode_text(self):
        y = self.spin_year.value()
        if self._lunar():
            self.lbl_mode.setText(
                "农历 %d 年（生肖年按春节换）：正月 = 公历 %d 年 2 月 … 腊月 = 公历 %d 年 1 月；"
                "金额仍按对应公历月的工资汇总，和「工资核算」页一致。"
                % (y, y, y + 1))
            self.spin_year.setToolTip("农历年号：这一年从公历 %d 年 2 月起算" % y)
        else:
            self.lbl_mode.setText("公历 %d 年：1 月 — 12 月（与老版本口径一致，导出 Excel 也用这个口径）" % y)
            self.spin_year.setToolTip("公历年号")

    @staticmethod
    def _has_data(row):
        """这个月到底有没有东西：考勤 / 加班 / 借支 / 手动调整 / 补贴 / 已结算。"""
        s = row["sum"]
        return bool(row["settled"] or s["days"] or s["overtime"]
                    or s["loan_deduct"] or s.get("adjust") or s.get("subsidy")
                    or s.get("deduction"))

    def _fill_cards(self):
        self.year = self.spin_year.value()
        wid = self.combo_worker.currentData()
        rows = self._collect_rows()
        if wid:
            rows = [r for r in rows if r["worker_id"] == wid]
        if self.chk_only.isChecked():
            rows = [r for r in rows if self._has_data(r)]
        self.rows = rows
        self.chips = {}
        self.sel = None

        # 清空旧卡片
        while self.cards_box.count() > 1:
            item = self.cards_box.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

        blocks = []
        i = 0
        while i < len(rows):
            w_id = rows[i]["worker_id"]
            block = []
            while i < len(rows) and rows[i]["worker_id"] == w_id:
                block.append(rows[i])
                i += 1
            blocks.append(block)

        # v1.7.0：顶部胶囊按「是否结清」筛人
        state = self._filter_state()
        if state != "all":
            blocks = [b for b in blocks if self._block_state(b, self._has_data) == state]

        if not blocks:
            tip = {"paid": "这一年还没有人全部结清（点卡片上的「结清此人」就能记成已发）",
                   "unpaid": "这一年没有待结清的人（都结完了）"}.get(state,
                   "这一年没有需要结算的记录（换个年份、去掉筛选，或先记考勤）")
            empty = muted_label(tip)
            empty.setAlignment(Qt.AlignCenter)
            empty.setMinimumHeight(120)
            self.cards_box.insertWidget(0, empty)
        for block in blocks:
            self.cards_box.insertWidget(self.cards_box.count() - 1, self._build_card(block))

        self._update_cards()
        self._update_hint()

    def _filter_state(self):
        """顶部筛选胶囊当前选的是：all / unpaid / paid。"""
        if getattr(self, "chip_paid", None) is not None and self.chip_paid.isChecked():
            return "paid"
        if getattr(self, "chip_unpaid", None) is not None and self.chip_unpaid.isChecked():
            return "unpaid"
        return "all"

    @staticmethod
    def _block_state(block, has_data):
        data_rows = [b for b in block if has_data(b)]
        paid = [b for b in data_rows if b["settled"]]
        if not data_rows:
            return "none"
        return "paid" if len(paid) == len(data_rows) else "unpaid"

    def _build_card(self, block):
        wid = block[0]["worker_id"]
        name = block[0]["name"]
        team = block[0].get("team") or ""
        data_rows = [b for b in block if self._has_data(b)]
        paid_rows = [b for b in data_rows if b["settled"]]
        computed = sum(b["sum"]["total"] for b in block)
        manual = self.db.get_year_total(wid, self.year)
        shown = float(manual["total"]) if manual else computed
        all_paid = bool(data_rows) and len(paid_rows) == len(data_rows)

        card = QFrame()
        card.setObjectName("SettleCard")
        h = QHBoxLayout(card)
        h.setContentsMargins(16, 12, 16, 12)
        h.setSpacing(16)

        # 左边：姓名 + 月份色块
        left = QVBoxLayout()
        left.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(8)
        nm = QLabel(name)
        nm.setObjectName("SettleName")
        top.addWidget(nm)
        if all_paid:
            state, label = "paid", "已结清"
        elif data_rows:
            state, label = "unpaid", "未结清"
        else:
            state, label = "none", "无记录"
        dot = QLabel("")
        dot.setObjectName("SettleDot")
        dot.setProperty("state", state)
        top.addSpacing(2)
        top.addWidget(dot, 0, Qt.AlignVCenter)
        txt = QLabel(label)
        txt.setObjectName("SettleText")
        txt.setProperty("state", state)
        top.addWidget(txt, 0, Qt.AlignVCenter)
        if team:
            top.addSpacing(4)
            top.addWidget(muted_label(team))
        if data_rows:
            top.addWidget(muted_label("已结 %d / %d 个月" % (len(paid_rows), len(data_rows))))
        top.addStretch(1)
        left.addLayout(top)

        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        for i, it in enumerate(block):
            s = it["sum"]
            has = self._has_data(it)
            label = it.get("label") or "%d月" % it["month"]
            if has:
                text = ("%s\n%.2f" % (label, s["total"])) if self._lunar() \
                    else ("%d月  %.2f" % (it["month"], s["total"]))
            else:
                text = ("%s\n—" % label) if self._lunar() else ("%d月  —" % it["month"])
            chip = SettleChip(text, bool(it["settled"]))
            chip.set_on_click(lambda w=wid, m=it["month"]: self._select(w, m))
            chip.set_on_double(lambda w=wid, m=it["month"]: self._show_detail(w, m))
            if self._lunar():
                tip = "农历%s（公历 %d 年 %d 月）：应发 %.2f 元\n出勤 %.1f 天 · 加班 %.1f 小时 · 借支 %.2f 元" % (
                    it["label"], it["gyear"], it["month"], s["total"],
                    s["days"], s["overtime"], s["loan_deduct"])
            else:
                tip = "%d 年 %d 月：应发 %.2f 元\n出勤 %.1f 天 · 加班 %.1f 小时 · 借支 %.2f 元" % (
                    self.year, it["month"], s["total"], s["days"], s["overtime"], s["loan_deduct"])
            if it["settled"]:
                st = it["settle"] or {}
                tip += "\n已结算 %s（当时 %.2f 元）" % (
                    st.get("settled_at", ""), float(st.get("amount") or 0))
                if abs(float(st.get("amount") or 0) - s["total"]) > 0.005:
                    tip += "\n注意：结算之后这个月的考勤又改过"
            else:
                tip += "\n未结算"
            chip.setToolTip(tip)
            self.chips[(wid, it["month"])] = chip
            grid.addWidget(chip, i // 6, i % 6, Qt.AlignLeft)
        grid.setColumnStretch(6, 1)
        left.addLayout(grid)
        left.addStretch(1)
        h.addLayout(left, 1)

        # 右边：全年额度（双击手调，有手调就带 * 和批注）
        right = QVBoxLayout()
        right.setSpacing(2)
        amount = ClickLabel("%.2f%s" % (shown, " *" if manual else ""))
        amount.setObjectName("SettleAmount")
        amount.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        amount.setCursor(Qt.PointingHandCursor)
        if manual:
            amount.setToolTip("批注：手调额度\n按考勤算原为 %.2f 元\n当前额度 %.2f 元\n双击可以改" % (
                computed, shown))
        else:
            amount.setToolTip("双击可以手调这个人全年的结算额度")
        amount.set_on_double(lambda w=wid, n=name, c=computed: self._edit_total(w, n, c))
        right.addWidget(amount, 0, Qt.AlignRight)
        right.addStretch(1)

        cap = QLabel("全年额度" + ("（手调）" if manual else ""))
        cap.setObjectName("Muted")
        cap.setAlignment(Qt.AlignRight)
        right.addWidget(cap, 0, Qt.AlignRight)

        # v1.7.0：把「结清」这件事直接放到人身上，不用先挑月份再按底部按钮
        if data_rows:
            btns = QHBoxLayout()
            btns.setSpacing(6)
            btns.addStretch(1)
            if all_paid:
                b = QPushButton("取消结清")
                b.setProperty("role", "done")
                b.clicked.connect(lambda *_, w=wid: self._unsettle_worker(w))
            else:
                b = QPushButton("结清此人")
                b.clicked.connect(lambda *_, w=wid: self._settle_worker(w))
            b.setObjectName("CardBtn")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip("按人一次性标记：这人今年所有有记录的月份都记成已发")
            btns.addWidget(b)

            b2 = QPushButton("看明细")
            b2.setObjectName("CardBtn")
            b2.setCursor(Qt.PointingHandCursor)
            last_month = max([x["month"] for x in data_rows])
            b2.setToolTip("打开 %d 月的考勤与工资构成" % last_month)
            b2.clicked.connect(lambda *_, w=wid, m=last_month: self._show_detail(w, m))
            btns.addWidget(b2)
            right.addSpacing(8)
            right.addLayout(btns)

        wrap = QWidget()
        wrap.setLayout(right)
        wrap.setFixedWidth(210)
        h.addWidget(wrap)
        return card

    # ---------------- 选中 / 统计 ----------------
    def _select(self, wid, month):
        self.sel = (wid, month)
        for key, chip in self.chips.items():
            chip.set_selected(key == self.sel)
        it = next((r for r in self.rows
                   if r["worker_id"] == wid and r["month"] == month), None)
        if it is not None:
            self.lbl_hint.setText("已选中 %s · %s（%.2f 元）%s" % (
                it["name"], it.get("label") or "%d 月" % month, it["sum"]["total"],
                "，已结算" if it["settled"] else "，点「标记已结算」记成已发"))

    def _show_detail(self, wid, month):
        """v1.6.2：双击月份色块 → 看这个月到底怎么算出来的。"""
        it = next((r for r in self.rows
                   if r["worker_id"] == wid and r["month"] == month), None)
        if it is None:
            return
        worker = self.db.get_worker(wid) or {"name": it["name"]}
        dlg = MonthDetailDialog(self.db, worker, it.get("gyear", self.year), month,
                                it["sum"], parent=self)
        dlg.exec()

    def _update_hint(self):
        self.lbl_hint.setText("「结清此人」一次结完；只结某个月就点色块再按「标记已结算」；双击色块看明细")


    def _update_cards(self):
        totals = self.db.year_total_map(self.year)
        total = 0.0
        for r in self.rows:
            if r["worker_id"] not in totals:
                total += r["sum"]["total"]
        for wid, m in totals.items():
            if any(r["worker_id"] == wid for r in self.rows):
                total += float(m["total"] or 0)
        paid = sum(float((r["settle"] or {}).get("amount") or 0)
                   for r in self.rows if r["settled"])
        per_worker = {}
        for r in self.rows:
            if self._has_data(r):
                per_worker.setdefault(r["worker_id"], []).append(r["settled"])
        done = sum(1 for v in per_worker.values() if v and all(v))
        self.card_total.set_value("%.2f" % total)
        self.card_paid.set_value("%.2f" % paid)
        self.card_left.set_value("%.2f" % (total - paid))
        self.card_done.set_value("%d / %d" % (done, len(per_worker)))

    # ---------------- 操作 ----------------
    def _current(self):
        if self.sel is None:
            return None
        wid, month = self.sel
        return next((r for r in self.rows
                     if r["worker_id"] == wid and r["month"] == month), None)

    def _edit_total(self, wid, name, computed):
        dlg = YearTotalDialog(self.db, wid, name, self.year, computed, self)
        if dlg.exec() == QDialog.Accepted:
            self._fill_cards()

    def _settle_worker(self, wid):
        """v1.7.0：把这个人今年所有有记录、还没结的月份一次性标记成已结算。"""
        rows = [r for r in self.rows
                if r["worker_id"] == wid and self._has_data(r) and not r["settled"]]
        if not rows:
            self.lbl_hint.setText("这位今年没有待结清的月份了")
            return
        name = rows[0]["name"]
        total = sum(r["sum"]["total"] for r in rows)
        months = "、".join(r.get("label") or "%d月" % r["month"] for r in rows)
        if not confirm(self,
                       "把「%s」这 %d 个月一起记成已结算吗？\n\n%s\n合计 %.2f 元\n\n"
                       "（只想结某一个月：点那个月的小色块，再按底部「标记已结算」）"
                       % (name, len(rows), months, total), "结清此人"):
            return
        try:
            for r in rows:
                self.db.save_settlement(r["worker_id"], r.get("gyear", self.year),
                                        r["month"], r["sum"]["total"])
            self.db.conn.commit()
        except Exception as e:
            error(self, "保存失败：%s" % e)
            return
        self._fill_cards()
        self.lbl_hint.setText("已结清「%s」%d 个月，共 %.2f 元" % (name, len(rows), total))

    def _unsettle_worker(self, wid):
        """把这个人今年的结算记录全部取消。"""
        rows = [r for r in self.rows if r["worker_id"] == wid and r["settled"]]
        if not rows:
            return
        name = rows[0]["name"]
        if not confirm(self, "取消「%s」今年全部 %d 个月的结算记录吗？\n"
                             "取消后这些月份会回到「未结清」。" % (name, len(rows)),
                       "取消结清"):
            return
        try:
            for r in rows:
                self.db.delete_settlement(r["worker_id"], r.get("gyear", self.year),
                                          r["month"])
            self.db.conn.commit()
        except Exception as e:
            error(self, "取消失败：%s" % e)
            return
        self._fill_cards()
        self.lbl_hint.setText("已取消「%s」的 %d 条结算记录" % (name, len(rows)))

    def _mark_settled(self):
        it = self._current()
        if it is None:
            self.lbl_hint.setText("先点一下要结算的那个月（月份色块），再按「标记已结算」")
            return
        s = it["sum"]
        if self._lunar():
            when = "农历%s（公历 %d 年 %d 月）" % (it["label"], it["gyear"], it["month"])
        else:
            when = "%d 年 %d 月" % (self.year, it["month"])
        text = "把「%s」%s标记为已结算吗？\n\n应发金额：%.2f 元" % (
            it["name"], when, s["total"])
        if it["settled"]:
            text += "\n\n这个月之前已经结算过，会按当前金额重新记一次。"
        if not confirm(self, text, "标记已结算"):
            return
        try:
            self.db.save_settlement(it["worker_id"], it.get("gyear", self.year),
                                    it["month"], s["total"])
            self.db.conn.commit()
        except Exception as e:
            error(self, "保存失败：%s" % e)
            return
        key = (it["worker_id"], it["month"])
        self._fill_cards()
        self._select(*key)

    def _unmark(self):
        it = self._current()
        if it is None:
            self.lbl_hint.setText("先点一下要取消结算的那个月（月份色块）")
            return
        if not it["settled"]:
            self.lbl_hint.setText("「%s」%s本来就没结算"
                                  % (it["name"], it.get("label") or "%d 月" % it["month"]))
            return
        when = ("农历%s（公历 %d 年 %d 月）" % (it["label"], it["gyear"], it["month"])
                if self._lunar() else "%d 年 %d 月" % (self.year, it["month"]))
        if not confirm(self, "取消「%s」%s的结算记录吗？" % (it["name"], when), "取消结算"):
            return
        try:
            self.db.delete_settlement(it["worker_id"], it.get("gyear", self.year), it["month"])
            self.db.conn.commit()
        except Exception as e:
            error(self, "取消失败：%s" % e)
            return
        key = (it["worker_id"], it["month"])
        self._fill_cards()
        self._select(*key)

    def _export(self):
        from PySide6.QtCore import QStandardPaths
        default_dir = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation) or os.getcwd()
        name = excel_export.default_export_name("settlement", self.year, 1)
        if self._lunar():
            name = name.replace("结算", "农历结算")
        path, _ = QFileDialog.getSaveFileName(
            self, "导出年度结算", os.path.join(default_dir, name), "Excel 文件 (*.xlsx)")
        if not path:
            return
        try:
            excel_export.export_settlement(self.db, self.year, path,
                                           rows=self.rows if self._lunar() else None,
                                           lunar=self._lunar())
            self.lbl_hint.setText("已导出：%s" % path)
        except Exception as e:
            error(self, "导出失败：%s" % e)


# 年度额度手调（v1.5.9）
# ==================================================================

class YearTotalDialog(QDialog):
    """把某个工人某一年的结算额度改成手定的数字，或者恢复成按考勤算。"""

    def __init__(self, db, worker_id, name, year, computed, parent=None):
        super().__init__(parent)
        self.db = db
        self.worker_id = worker_id
        self.year = year
        self.computed = float(computed or 0)
        self.setWindowTitle("手调年度额度")
        self.setMinimumWidth(420)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)
        root.addWidget(title_label("%s · %d 年额度" % (name, year)))
        root.addWidget(muted_label("按考勤算出来是 %.2f 元。改了就按你填的数结算，"
                                   "以后考勤怎么变都不动这个额度。" % self.computed))

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(right_label("全年额度"))
        self.spin = QDoubleSpinBox()
        self.spin.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.spin.setRange(-9_999_999, 9_999_999)
        self.spin.setDecimals(2)
        self.spin.setSuffix(" 元")
        self.spin.setFixedHeight(INPUT_HEIGHT)
        old = db.get_year_total(worker_id, year)
        self.spin.setValue(float(old["total"]) if old else self.computed)
        row.addWidget(self.spin, 1)
        root.addLayout(row)

        tip = muted_label("想凑整、抹零、一次性谈好价，直接填总数；点「恢复按考勤算」可以撤销手调。")
        tip.setWordWrap(True)
        root.addWidget(tip)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.btn_reset = button("恢复按考勤算")
        self.btn_reset.clicked.connect(self._reset)
        bar.addWidget(self.btn_reset)
        bar.addStretch(1)
        self.btn_ok = button("保存额度", "primary")
        self.btn_cancel = button("取消")
        self.btn_ok.clicked.connect(self._save)
        self.btn_cancel.clicked.connect(self.reject)
        bar.addWidget(self.btn_ok)
        bar.addWidget(self.btn_cancel)
        root.addLayout(bar)

    def _save(self):
        try:
            self.db.set_year_total(self.worker_id, self.year, self.spin.value())
            self.db.conn.commit()
        except Exception as e:
            error(self, "保存失败：%s" % e)
            return
        self.accept()

    def _reset(self):
        try:
            self.db.clear_year_total(self.worker_id, self.year)
            self.db.conn.commit()
        except Exception as e:
            error(self, "取消失败：%s" % e)
            return
        self.accept()


# ==================================================================
# 设置
# ==================================================================

class PaymentDialog(QDialog):
    """
    登记发放（v1.10.0）
    ------------------
    记的是「给了多少钱」，不是「该给多少」。可以一天给几笔，也可以先给一半。
    已发 = 台账合计，欠发 = 应发 − 已发，两列直接回写到工资表。
    """

    METHODS = ["现金", "微信", "支付宝", "银行转账"]

    def __init__(self, db, item, year, month, parent=None):
        super().__init__(parent)
        self.db = db
        self.item = item
        self.year = year
        self.month = month
        self.worker_id = item["worker_id"]

        self.setWindowTitle("登记发放 · %d 年 %d 月 · %s" % (year, month, item["name"]))
        self.setModal(True)
        self.resize(660, 600)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(title_label("%s　%s" % (item["name"], item.get("job") or ""), "dialog"))
        head.addStretch(1)
        head.addWidget(muted_label("%d 年 %d 月" % (year, month)))
        root.addLayout(head)

        # 三块数字
        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.lbl_due = self._mini_card(cards, "应发", COLORS["text"])
        self.lbl_paid = self._mini_card(cards, "已发", COLORS["primary"])
        self.lbl_left = self._mini_card(cards, "欠发", COLORS["danger"])
        root.addLayout(cards)

        # 记一笔
        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        form.addWidget(QLabel("发放日期"), 0, 0)
        self.date_pay = QDateEdit()
        self.date_pay.setCalendarPopup(True)
        self.date_pay.setDisplayFormat("yyyy-MM-dd")
        self.date_pay.setDate(QDate.currentDate())
        form.addWidget(self.date_pay, 0, 1)

        form.addWidget(QLabel("金额（元）"), 0, 2)
        self.spin_amount = QDoubleSpinBox()
        self.spin_amount.setRange(0, 9999999)
        self.spin_amount.setDecimals(2)
        self.spin_amount.setSingleStep(100)
        form.addWidget(self.spin_amount, 0, 3)

        form.addWidget(QLabel("方式"), 1, 0)
        self.cmb_method = QComboBox()
        self.cmb_method.addItems(self.METHODS)
        form.addWidget(self.cmb_method, 1, 1)

        form.addWidget(QLabel("备注"), 1, 2)
        self.edit_note = QLineEdit()
        self.edit_note.setPlaceholderText("可不填，例如「先给 500，剩下月底」")
        form.addWidget(self.edit_note, 1, 3)
        for w in (self.date_pay, self.spin_amount, self.cmb_method, self.edit_note):
            w.setMinimumHeight(INPUT_HEIGHT)
        form.setColumnStretch(1, 1)
        form.setColumnStretch(3, 1)
        root.addLayout(form)

        row_btn = QHBoxLayout()
        row_btn.setSpacing(8)
        self.btn_add = button("记这一笔", "primary", min_width=110)
        self.btn_fill = button("按欠发填满")
        self.btn_add.clicked.connect(self._save)
        self.btn_fill.clicked.connect(self._fill_left)
        row_btn.addWidget(self.btn_add)
        row_btn.addWidget(self.btn_fill)
        row_btn.addStretch(1)
        root.addLayout(row_btn)

        root.addWidget(muted_label("已经给了的钱（点一行可以撤销记错的一笔）"))
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["日期", "金额", "方式", "备注"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Interactive)
        hh.setStretchLastSection(True)
        for i, w in enumerate([110, 100, 90]):
            self.table.setColumnWidth(i, w)
        self.table.setMinimumHeight(150)
        root.addWidget(self.table, 1)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.btn_del = button("撤销选中这笔")
        self.btn_del.clicked.connect(self._delete_selected)
        bar.addWidget(self.btn_del)
        bar.addStretch(1)
        btn_close = button("关闭")
        btn_close.clicked.connect(self.accept)
        bar.addWidget(btn_close)
        root.addLayout(bar)

        self._reload()

    def _mini_card(self, layout, title, color):
        box = QFrame()
        box.setObjectName("MiniCard")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(14, 8, 14, 10)
        lay.setSpacing(2)
        t = QLabel(title)
        t.setStyleSheet("color:%s; font-size:12px;" % COLORS["muted"])
        v = QLabel("0.00")
        v.setStyleSheet("color:%s; font-size:22px; font-weight:bold;" % color)
        lay.addWidget(t)
        lay.addWidget(v)
        box.setStyleSheet("QFrame#MiniCard{background:%s; border:1px solid %s; border-radius:8px;}"
                          % (COLORS["card"], COLORS["border"]))
        layout.addWidget(box, 1)
        return v

    def _reload(self):
        due = float(self.item.get("total") or 0)
        rows = self.db.get_payments(self.worker_id, self.year, self.month)
        paid = sum(float(r["amount"] or 0) for r in rows)
        left = due - paid
        self.lbl_due.setText(money(due))
        self.lbl_paid.setText(money(paid))
        self.lbl_left.setText(money(left))
        self.lbl_left.setStyleSheet(
            "color:%s; font-size:22px; font-weight:bold;"
            % (COLORS["danger"] if left > 0.005 else COLORS["success"]))

        self.table.setRowCount(0)
        for r in rows:
            i = self.table.rowCount()
            self.table.insertRow(i)
            cells = [str(r["pay_date"] or ""), money(r["amount"]), str(r["method"] or ""),
                     str(r["note"] or "")]
            for c, text in enumerate(cells):
                cell = QTableWidgetItem(text)
                cell.setTextAlignment((Qt.AlignRight if c == 1 else Qt.AlignLeft) | Qt.AlignVCenter)
                cell.setData(Qt.UserRole, r["id"])
                self.table.setItem(i, c, cell)
        self.spin_amount.setValue(max(0.0, left))

    def _fill_left(self):
        left = float(self.item.get("total") or 0) - sum(
            float(r["amount"] or 0) for r in self.db.get_payments(self.worker_id, self.year, self.month))
        self.spin_amount.setValue(max(0.0, left))

    def _save(self):
        amount = round(self.spin_amount.value(), 2)
        if amount <= 0:
            error(self, "金额要大于 0。要想改应发，回到工资表直接改「应发」。")
            return
        self.db.add_payment(self.worker_id, self.year, self.month,
                            self.date_pay.date().toString("yyyy-MM-dd"), amount,
                            self.cmb_method.currentText(), self.edit_note.text().strip())
        self.edit_note.clear()
        self._reload()
        self.spin_amount.setFocus()
        self.spin_amount.selectAll()

    def _delete_selected(self):
        r = self.table.currentRow()
        if r < 0:
            info(self, "先点一行，选中要撤销的那笔")
            return
        pid = self.table.item(r, 0).data(Qt.UserRole)
        text = "%s　%s 元　%s" % (self.table.item(r, 0).text(),
                                  self.table.item(r, 1).text(), self.table.item(r, 2).text())
        if not confirm(self, "撤销这一笔发放记录？\n\n%s" % text):
            return
        self.db.delete_payment(pid)
        self._reload()


class ConfirmSheetDialog(QDialog):
    """
    工资确认单（v1.10.0）
    --------------------
    一张 A4 单据：上半是算账明细，下半是工人签字栏。可以打印，也可以导成 PDF 发微信。
    打印用 Qt 的 QTextDocument，页面排版和预览完全一致。
    """

    def __init__(self, db, item, year, month, parent=None):
        super().__init__(parent)
        self.db = db
        self.item = item
        self.year = year
        self.month = month
        worker = db.get_worker(item["worker_id"]) or {}
        self.worker = worker

        self.setWindowTitle("工资确认单 · %d 年 %d 月 · %s" % (year, month, item["name"]))
        self.setModal(True)
        self.resize(720, 760)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        head = QHBoxLayout()
        head.addWidget(title_label("工资确认单", "dialog"))
        head.addStretch(1)
        head.addWidget(muted_label("发给工人核对、签字留底用"))
        root.addLayout(head)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.scroll.setWidget(self.preview)
        root.addWidget(self.scroll, 1)
        self._refresh_preview()

        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addWidget(muted_label("A4 纵向，打印出来直接签字"))
        bar.addStretch(1)
        self.btn_print = button("打印", "primary", min_width=96)
        self.btn_pdf = button("导出 PDF")
        self.btn_close = button("关闭")
        self.btn_print.clicked.connect(self._print)
        self.btn_pdf.clicked.connect(self._export_pdf)
        self.btn_close.clicked.connect(self.accept)
        for b in (self.btn_print, self.btn_pdf, self.btn_close):
            bar.addWidget(b)
        root.addLayout(bar)

    # ---------- 单据内容 ----------
    def _html(self):
        it = self.item
        w = self.worker
        due = float(it.get("total") or 0)
        paid = float(it.get("paid") or 0)
        left = float(it.get("unpaid") or 0)
        dw = float(it.get("daily_wage") or 0)
        ot_rate = float(it.get("ot_rate") or 0)

        id_card = str(w.get("id_card") or "").strip()
        if len(id_card) >= 10:
            id_card = id_card[:6] + "********" + id_card[-4:]

        def line(name, formula, amount):
            return ("<tr><td class='n'>%s</td><td class='f'>%s</td>"
                    "<td class='a'>%s</td></tr>" % (name, formula, money(amount)))

        rows = []
        rows.append(line("整工", "%d 天 × %s 元/天" % (int(it.get("full_days") or 0), money(dw)),
                         float(it.get("full_days") or 0) * dw))
        rows.append(line("半工", "%d 天 × %s 元/天（半天按半价）"
                         % (int(it.get("half_days") or 0), money(dw * 0.5)),
                         float(it.get("half_days") or 0) * dw * 0.5))
        rows.append(line("加班", "%s 小时 × %s 元/小时"
                         % (("%.1f" % float(it.get("overtime") or 0)).rstrip("0").rstrip("."),
                            money(ot_rate)),
                         float(it.get("ot_pay") or 0)))
        if float(it.get("subsidy") or 0):
            rows.append(line("补贴", "本月补贴", float(it.get("subsidy") or 0)))
        if float(it.get("deduction") or 0):
            rows.append(line("扣款", "本月扣款", -float(it.get("deduction") or 0)))
        if float(it.get("adjust") or 0):
            rows.append(line("手动调整", "人工微调", float(it.get("adjust") or 0)))
        if float(it.get("loan_deduct") or 0):
            rows.append(line("本月借支", "从本月工资里扣回", -float(it.get("loan_deduct") or 0)))

        att = ("整工 %d 天 ／ 半工 %d 天 ／ 加班 %s 小时<br/>"
               "班后加班 %d 次 ／ 半工加班 %d 次 ／ 无工 %d 次 ／ "
               "请假 %d 天 ／ 缺勤 %d 天 ／ 雨休 %d 天"
               % (int(it.get("full_days") or 0), int(it.get("half_days") or 0),
                  ("%.1f" % float(it.get("overtime") or 0)).rstrip("0").rstrip("."),
                  int(it.get("ot_after_cnt") or 0), int(it.get("ot_half_cnt") or 0),
                  int(it.get("ot_only_cnt") or 0), int(it.get("leave_cnt") or 0),
                  int(it.get("absent_cnt") or 0), int(it.get("rain_cnt") or 0)))

        note = str(it.get("adj_note") or it.get("note") or "").strip() or "—"

        return """
<html><head><meta charset="utf-8"/>
<style>
body { font-family: "Microsoft YaHei", "SimSun"; font-size: 10.5pt; color: #111; }
h1 { font-size: 20pt; text-align: center; letter-spacing: 6px; margin: 0 0 4px 0; }
.sub { text-align: center; font-size: 9pt; color: #666; margin-bottom: 14px; }
table.info { width: 100%%; border-collapse: collapse; margin-bottom: 10px; }
table.info td { padding: 4px 2px; font-size: 10pt; }
table.detail { width: 100%%; border-collapse: collapse; }
table.detail th, table.detail td { border: 0.6pt solid #888; padding: 6px 8px; font-size: 10.5pt; }
table.detail th { background: #EFEFEF; font-weight: bold; }
td.n { width: 18%%; }
td.f { width: 52%%; color: #333; }
td.a { width: 30%%; text-align: right; }
tr.sum td { font-weight: bold; background: #F7F7F7; }
.big { font-size: 12pt; }
.sig { width: 100%%; margin-top: 22px; font-size: 10.5pt; }
.sig td { padding: 16px 4px 4px 4px; }
.foot { margin-top: 18px; font-size: 8.5pt; color: #888; text-align: center; }
</style></head><body>
<h1>工 资 确 认 单</h1>
<div class="sub">%d 年 %d 月</div>
<table class="info"><tr>
  <td>姓名：<b>%s</b></td>
  <td>工种：%s</td>
  <td>班组：%s</td>
  <td>联系电话：%s</td>
</tr><tr>
  <td colspan="2">身份证号：%s</td>
  <td colspan="2">日工资：%s 元／天　　加班：%s 元／小时</td>
</tr></table>

<table class="info"><tr><td style="color:#444;">本月出勤：%s</td></tr></table>

<table class="detail">
<tr><th>项目</th><th>算法</th><th>金额（元）</th></tr>
%s
<tr class="sum"><td class="n">应发合计</td><td class="f big">%s</td>
    <td class="a big">%s</td></tr>
<tr><td class="n">已发</td><td class="f">本月已领</td><td class="a">%s</td></tr>
<tr class="sum"><td class="n">尚欠</td><td class="f">应发 − 已发</td><td class="a">%s</td></tr>
</table>

<table class="info"><tr><td>备注：%s</td></tr></table>

<table class="sig"><tr>
  <td style="width:45%%;">工人签字：＿＿＿＿＿＿＿＿＿＿</td>
  <td style="width:35%%;">班组长：＿＿＿＿＿＿＿＿</td>
  <td style="width:20%%;">日期：＿＿＿＿年＿＿月＿＿日</td>
</tr></table>

<div class="foot">本单一式两份，工人与班组各留一份　·　%s　·　打印时间 %s</div>
</body></html>
""" % (self.year, self.month,
       it["name"], it.get("job") or "—", w.get("team") or "—", w.get("phone") or "—",
       id_card or "—", money(dw), money(ot_rate), att,
       "\n".join(rows), rmb_upper(due), money(due), money(paid), money(left),
       note, APP_TITLE, _now_text())

    def _build_doc(self):
        doc = QTextDocument()
        doc.setDefaultFont(QFont("Microsoft YaHei", 10))
        doc.setHtml(self._html())
        return doc

    def _refresh_preview(self):
        doc = self._build_doc()
        width = 740.0
        doc.setTextWidth(width)
        h = doc.size().height()
        scale = 1.5
        img = QImage(int(width * scale), int(max(60.0, h) * scale), QImage.Format_ARGB32)
        img.fill(Qt.white)
        painter = QPainter(img)
        painter.scale(scale, scale)
        doc.drawContents(painter, QRectF(0, 0, width, h))
        painter.end()
        pix = QPixmap.fromImage(img)
        # 留 20px 给滚动条，避免出现横向滚动条把右边「金额」截掉
        view_w = max(400, self.scroll.viewport().width() - 20)
        scaled = pix.scaledToWidth(view_w, Qt.SmoothTransformation)
        self.preview.setPixmap(scaled)
        self.preview.setFixedSize(scaled.size())

    # ---------- 输出 ----------
    def _make_printer(self):
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setPageSize(QPageSize(QPageSize.A4))
        printer.setPageMargins(QMarginsF(15, 15, 15, 15), QPageLayout.Millimeter)
        return printer

    def _print(self):
        try:
            printer = self._make_printer()
            dialog = QPrintDialog(printer, self)
            dialog.setWindowTitle("打印工资确认单")
            if dialog.exec() != QDialog.Accepted:
                return
            doc = self._build_doc()
            doc.print_(printer)
            info(self, "已发送到打印机。")
        except Exception as e:
            error(self, "打印失败：%s" % e)

    def _export_pdf(self):
        from PySide6.QtCore import QStandardPaths
        default_dir = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation) or os.getcwd()
        name = "工资确认单_%s_%d年%d月.pdf" % (self.item["name"], self.year, self.month)
        path, _ = QFileDialog.getSaveFileName(
            self, "导出 PDF", os.path.join(default_dir, name), "PDF 文件 (*.pdf)")
        if not path:
            return
        try:
            printer = self._make_printer()
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(path)
            doc = self._build_doc()
            doc.print_(printer)
            info(self, "已导出：\n%s" % path)
        except Exception as e:
            error(self, "导出失败：%s" % e)


def _now_text():
    from datetime import datetime
    return datetime.now().strftime("%Y-%m-%d %H:%M")


class SettingsDialog(QDialog):
    """登录密码、考勤状态颜色，以及数据库备份/恢复。"""

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.old_status_map = db.status_map()
        self.setWindowTitle("设置")
        self.resize(760, 680)
        self.setMinimumSize(680, 560)
        self._build()
        self._load()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(10)

        head = QHBoxLayout()
        head.addWidget(title_label("设置"))
        head.addWidget(muted_label("改完点右下角「保存设置」生效"))
        head.addStretch(1)
        root.addLayout(head)

        # v1.9.0：改成三个页签，小屏也不用一直往下滚
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        root.addWidget(self.tabs, 1)

        # ---------- 页签 1：通用（登录 + 关于） ----------
        page1 = QWidget()
        l1 = QVBoxLayout(page1)
        l1.setContentsMargins(14, 14, 14, 14)
        l1.setSpacing(12)

        g1 = QGroupBox("登录")
        f1 = QGridLayout(g1)
        f1.setContentsMargins(14, 18, 14, 14)
        f1.setHorizontalSpacing(12)
        f1.setVerticalSpacing(10)

        self.edit_pwd1 = QLineEdit()
        self.edit_pwd1.setEchoMode(QLineEdit.Password)
        self.edit_pwd1.setPlaceholderText("留空表示不修改")
        self.edit_pwd2 = QLineEdit()
        self.edit_pwd2.setEchoMode(QLineEdit.Password)
        self.edit_pwd2.setPlaceholderText("再输入一次新密码")

        f1.addWidget(right_label("新密码"), 0, 0)
        f1.addWidget(self.edit_pwd1, 0, 1)
        f1.addWidget(right_label("确认密码"), 1, 0)
        f1.addWidget(self.edit_pwd2, 1, 1)
        f1.setColumnStretch(1, 1)
        l1.addWidget(g1)
        l1.addWidget(self._build_about_box())
        l1.addStretch(1)
        self.tabs.addTab(page1, "通用")

        # ---------- 页签 2：考勤状态 ----------
        page2 = QWidget()
        l2 = QVBoxLayout(page2)
        l2.setContentsMargins(14, 14, 14, 14)
        l2.setSpacing(8)
        l2.addWidget(muted_label("双击颜色格可改色；名称可直接编辑（改名会同步到已有考勤记录）"))

        self.table_status = DataTable(0, 3)
        self.table_status.setHorizontalHeaderLabels(["状态名称", "颜色（双击修改）", "类型"])
        self.table_status.verticalHeader().setVisible(False)
        self.table_status.verticalHeader().setDefaultSectionSize(38)
        self.table_status.horizontalHeader().setFixedHeight(HEADER_HEIGHT)
        hh = self.table_status.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.Fixed)
        hh.setSectionResizeMode(2, QHeaderView.Fixed)
        self.table_status.setColumnWidth(1, 150)
        self.table_status.setColumnWidth(2, 80)
        self.table_status.cellDoubleClicked.connect(self._pick_color)
        l2.addWidget(self.table_status, 1)

        bar2 = QHBoxLayout()
        bar2.setSpacing(8)
        self.btn_add_status = button("＋ 新增状态")
        self.btn_del_status = button("删除选中", "danger")
        self.btn_add_status.clicked.connect(self._add_status)
        self.btn_del_status.clicked.connect(self._del_status)
        bar2.addWidget(self.btn_add_status)
        bar2.addWidget(self.btn_del_status)
        bar2.addStretch(1)
        l2.addLayout(bar2)
        self.tabs.addTab(page2, "考勤状态")

        # ---------- 页签 3：数据与备份 ----------
        page3 = QWidget()
        l3 = QVBoxLayout(page3)
        l3.setContentsMargins(14, 14, 14, 14)
        l3.setSpacing(10)

        self.lbl_dir = muted_label("数据目录：%s" % db_mod.DATA_DIR)
        self.lbl_dir.setWordWrap(True)
        l3.addWidget(self.lbl_dir)

        bar3 = QHBoxLayout()
        bar3.setSpacing(8)
        self.btn_backup = button("立即备份数据库", "primary")
        self.btn_restore = button("从备份恢复")
        self.btn_open_dir = button("打开数据目录")
        self.btn_backup.clicked.connect(self._backup)
        self.btn_restore.clicked.connect(self._restore)
        self.btn_open_dir.clicked.connect(self._open_dir)
        bar3.addWidget(self.btn_backup)
        bar3.addWidget(self.btn_restore)
        bar3.addWidget(self.btn_open_dir)
        bar3.addStretch(1)
        l3.addLayout(bar3)

        # ---------- v1.10：云盘备份 ----------
        self.g_cloud = QGroupBox("云盘备份（OneDrive / 坚果云 / 百度网盘等）")
        v3 = QVBoxLayout(self.g_cloud)
        v3.setContentsMargins(14, 18, 14, 14)
        v3.setSpacing(8)
        tip_cloud = muted_label(
            "选一个本机已经在同步的云盘文件夹。之后每次备份，软件都会自动往这个文件夹里复制一份，"
            "电脑坏了、丢了，换台机器用「从备份恢复」就能把人和账带回来。\n"
            "开启后，每天第一次打开软件会自动备份一次。")
        tip_cloud.setWordWrap(True)
        v3.addWidget(tip_cloud)

        row_cloud1 = QHBoxLayout()
        row_cloud1.setSpacing(8)
        self.chk_cloud = QCheckBox("开启云盘备份")
        self.edit_cloud = QLineEdit()
        self.edit_cloud.setPlaceholderText("例如  C:\\Users\\你\\OneDrive\\绿化考勤备份")
        self.edit_cloud.setMinimumHeight(INPUT_HEIGHT)
        self.btn_pick_cloud = button("选文件夹")
        self.btn_pick_cloud.clicked.connect(self._pick_cloud)
        row_cloud1.addWidget(self.chk_cloud)
        row_cloud1.addWidget(self.edit_cloud, 1)
        row_cloud1.addWidget(self.btn_pick_cloud)
        v3.addLayout(row_cloud1)

        row_cloud2 = QHBoxLayout()
        row_cloud2.setSpacing(8)
        row_cloud2.addWidget(muted_label("云盘里最多留"))
        self.spin_keep = QSpinBox()
        self.spin_keep.setRange(5, 365)
        self.spin_keep.setValue(60)
        self.spin_keep.setSuffix(" 份")
        self.spin_keep.setMinimumHeight(INPUT_HEIGHT)
        self.spin_keep.setMaximumWidth(110)
        row_cloud2.addWidget(self.spin_keep)
        row_cloud2.addWidget(muted_label("（旧的自动删，防止占满云盘）"))
        row_cloud2.addStretch(1)
        self.btn_sync_now = button("立即备份并同步")
        self.btn_sync_now.clicked.connect(self._sync_cloud_now)
        row_cloud2.addWidget(self.btn_sync_now)
        v3.addLayout(row_cloud2)

        self.lbl_cloud_state = muted_label("")
        self.lbl_cloud_state.setWordWrap(True)
        v3.addWidget(self.lbl_cloud_state)
        l3.addWidget(self.g_cloud)

        l3.addSpacing(4)
        l3.addWidget(muted_label("每天收工后随手备份一次，换电脑时用「从备份恢复」把数据带过去。"))
        l3.addStretch(1)

        # 恢复出厂别挨着日常按钮，单独一块，免得误点
        line = QFrame()
        line.setObjectName("Divider")
        line.setFixedHeight(1)
        l3.addWidget(line)
        g4 = QGroupBox("危险操作")
        v4 = QVBoxLayout(g4)
        v4.setContentsMargins(14, 18, 14, 14)
        v4.setSpacing(8)
        v4.addWidget(muted_label("清空全部员工、考勤、借款、补贴/扣款、结算和年度手调；"
                                 "清空前会自动备份一份。"))
        bar4 = QHBoxLayout()
        bar4.setSpacing(8)
        self.btn_reset = button("清空全部数据（恢复出厂）", "danger")
        self.btn_reset.clicked.connect(self._factory_reset)
        bar4.addWidget(self.btn_reset)
        bar4.addStretch(1)
        v4.addLayout(bar4)
        l3.addWidget(g4)

        # 内容变多了（v1.10 加了云盘），放进滚动区，小屏也不会挤成一团
        scroll3 = QScrollArea()
        scroll3.setWidgetResizable(True)
        scroll3.setFrameShape(QFrame.NoFrame)
        scroll3.setWidget(page3)
        self.tabs.addTab(scroll3, "数据与备份")

        # 底部按钮
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.lbl_msg = muted_label("")
        bar.addWidget(self.lbl_msg)
        bar.addStretch(1)
        self.btn_cancel = button("取消")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_save = button("保存设置", "primary", min_width=110)
        self.btn_save.clicked.connect(self._save)
        bar.addWidget(self.btn_cancel)
        bar.addWidget(self.btn_save)
        root.addLayout(bar)

    def _load(self):
        self._load_cloud()
        self.table_status.setRowCount(0)
        for name, color in self.old_status_map.items():
            if name == "未录":       # v1.8.12：未录不再是可选状态，设置页也不列出来
                continue
            self._append_status_row(name, color)

    def _append_status_row(self, name, color):
        r = self.table_status.rowCount()
        self.table_status.insertRow(r)

        item_name = QTableWidgetItem(name)
        item_name.setTextAlignment(Qt.AlignCenter)
        item_name.setData(Qt.UserRole, name if name in self.old_status_map else "")
        self.table_status.setItem(r, 0, item_name)

        item_color = QTableWidgetItem(color)
        item_color.setBackground(QColor(color))
        item_color.setTextAlignment(Qt.AlignCenter)
        item_color.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
        c = QColor(color)
        item_color.setForeground(QColor("#FFFFFF") if c.lightness() < 150 else QColor(COLORS["text"]))
        self.table_status.setItem(r, 1, item_color)

        item_op = QTableWidgetItem("内置" if name in db_mod.DEFAULT_STATUS else "自定义")
        item_op.setTextAlignment(Qt.AlignCenter)
        item_op.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
        item_op.setForeground(QColor(COLORS["muted"]))
        self.table_status.setItem(r, 2, item_op)

    def _pick_color(self, row, col):
        if col != 1:
            return
        current = QColor(self.table_status.item(row, 1).text())
        color = QColorDialog.getColor(current, self, "选择颜色")
        if not color.isValid():
            return
        item = self.table_status.item(row, 1)
        item.setText(color.name().upper())
        item.setBackground(color)
        item.setForeground(QColor("#FFFFFF") if color.lightness() < 150 else QColor(COLORS["text"]))

    def _add_status(self):
        r = self.table_status.rowCount()
        self._append_status_row("新状态", "#FFFFFF")
        self.table_status.item(r, 2).setText("自定义")
        self.table_status.editItem(self.table_status.item(r, 0))

    def _del_status(self):
        row = self.table_status.currentRow()
        if row < 0:
            self.lbl_msg.setText("请先选中一个状态，再点删除")
            return
        name = self.table_status.item(row, 0).text().strip()
        if name == "未录":
            self.lbl_msg.setText("「未录」是系统保留状态，不能删除")
            return
        if not confirm(self, "删除状态「%s」吗？\n已使用该状态的考勤记录会变成「未录」。" % name,
                       "删除状态"):
            return
        self.table_status.removeRow(row)

    def _save(self):
        p1 = self.edit_pwd1.text()
        p2 = self.edit_pwd2.text()
        if p1 or p2:
            if p1 != p2:
                self.lbl_msg.setText("两次输入的密码不一致")
                return
            if len(p1) < 4:
                self.lbl_msg.setText("密码至少 4 位")
                return

        new_map = {}
        rename_map = {}
        old_names = list(self.old_status_map.keys())
        moved_names = set()
        for r in range(self.table_status.rowCount()):
            name_item = self.table_status.item(r, 0)
            name = name_item.text().strip()
            color = self.table_status.item(r, 1).text().strip() or "#FFFFFF"
            if not name:
                self.lbl_msg.setText("第 %d 行的状态名称为空" % (r + 1))
                return
            if name in new_map:
                self.lbl_msg.setText("状态名称重复：%s" % name)
                return
            new_map[name] = color
            old_name = name_item.data(Qt.UserRole) or ""
            if old_name:
                moved_names.add(old_name)
                if old_name != name:
                    rename_map[old_name] = name
        if "未录" not in new_map:
            new_map["未录"] = "#FFFFFF"

        try:
            if p1:
                self.db.set_password(p1)
            for old in old_names:
                if old not in moved_names and old not in new_map:
                    self.db._exec("UPDATE attendance SET status='未录' WHERE status=?", (old,))
            self.db.save_status_map(new_map, rename_map)
            cloud_dir = self.edit_cloud.text().strip()
            if self.chk_cloud.isChecked() and not cloud_dir:
                self.lbl_msg.setText("开了云盘备份，但还没选文件夹")
                return
            self.db.set_cloud(self.chk_cloud.isChecked(), cloud_dir, self.spin_keep.value())
            self.accept()
        except Exception as e:
            error(self, "保存设置失败：%s" % e)

    # ---- 云盘（v1.10）----
    def _load_cloud(self):
        d = self.db.cloud_dir()
        self.edit_cloud.setText(d)
        self.chk_cloud.setChecked(self.db.cloud_enabled())
        try:
            self.spin_keep.setValue(int(self.db.get_setting("cloud_keep", "60") or 60))
        except Exception:
            self.spin_keep.setValue(60)
        self._refresh_cloud_state()

    def _refresh_cloud_state(self):
        d = self.edit_cloud.text().strip()
        if not d:
            self.lbl_cloud_state.setText("还没选文件夹。OneDrive 默认在 C:\\Users\\你的用户名\\OneDrive")
        elif not os.path.isdir(d):
            self.lbl_cloud_state.setText("这个文件夹现在不存在，检查一下云盘是不是没登录/没同步")
        else:
            n = len([f for f in os.listdir(d) if f.lower().endswith(".db")]) if os.path.isdir(d) else 0
            self.lbl_cloud_state.setText("这个文件夹里已有 %d 份备份" % n)

    def _pick_cloud(self):
        start = self.edit_cloud.text().strip() or os.path.expanduser("~")
        path = QFileDialog.getExistingDirectory(self, "选择云盘里的备份文件夹", start)
        if path:
            self.edit_cloud.setText(path)
            if not self.chk_cloud.isChecked():
                self.chk_cloud.setChecked(True)
            self._refresh_cloud_state()

    def _sync_cloud_now(self):
        cloud_dir = self.edit_cloud.text().strip()
        if not cloud_dir:
            info(self, "先选一个云盘文件夹")
            return
        try:
            os.makedirs(cloud_dir, exist_ok=True)
            self.db.set_cloud(True, cloud_dir, self.spin_keep.value())
            self.chk_cloud.setChecked(True)
            path = self.db.backup()
            self.lbl_msg.setText("已备份并同步到云盘：%s" % os.path.basename(path))
            self._refresh_cloud_state()
        except Exception as e:
            error(self, "同步失败：%s" % e)

    # ---- 备份 ----
    def _backup(self):
        try:
            path = self.db.backup()
            self.lbl_msg.setText("已备份：%s" % path)
        except Exception as e:
            error(self, "备份失败：%s" % e)

    def _restore(self):
        backups = self.db.list_backups()
        start_dir = db_mod.BACKUP_DIR
        if backups:
            start_dir = os.path.dirname(backups[0]["path"])
        path, _ = QFileDialog.getOpenFileName(
            self, "选择备份文件", start_dir, "数据库文件 (*.db)")
        if not path:
            return
        if not confirm(self, "确定用备份文件覆盖当前数据吗？\n\n%s\n\n当前数据会先自动另存一份。" % path,
                       "恢复数据"):
            return
        if not confirm(self, "二次确认：恢复后当前数据将被替换，是否继续？", "恢复数据"):
            return
        try:
            self.db.restore(path)
            self.accept()
        except Exception as e:
            error(self, "恢复失败：%s" % e)

    def _factory_reset(self):
        """清空全部数据：两次确认 + 先自动备份，再清。"""
        if not confirm(self, "这会删掉全部员工、考勤、借款、补贴/扣款、结算和年度手调，\n"
                             "考勤状态也会恢复成默认颜色。\n\n"
                             "清空之前会自动备份一份数据库。确定继续吗？",
                       "清空全部数据"):
            return
        if not confirm(self, "二次确认：清空后不能撤销（只能从备份恢复），仍要继续？",
                       "清空全部数据"):
            return
        try:
            path = self.db.factory_reset(keep_password=True)
        except Exception as e:
            error(self, "清空失败：%s" % e)
            return
        self.accept()
        tip = "已清空全部数据，现在是全新的空库。"
        if path:
            tip += "\n\n清空前的数据已备份到：\n%s" % path
        info(self, tip, "已恢复出厂")

    def _build_about_box(self):
        """关于：版本、运行方式、隐私、许可。商店审核最喜欢看这几条。"""
        from theme import APP_VERSION
        g = QGroupBox("关于")
        v = QVBoxLayout(g)
        v.setContentsMargins(14, 18, 14, 14)
        v.setSpacing(6)
        head = QLabel("%s　v%s" % (APP_TITLE, APP_VERSION))
        head.setObjectName("SectionTitle")
        v.addWidget(head)
        v.addWidget(muted_label("单机离线运行，不需要联网，也不依赖任何账号。"))
        v.addWidget(muted_label("数据位置：%s" % db_mod.DATA_DIR))
        v.addWidget(muted_label("隐私：不收集、不上传任何个人信息；不含广告，也不含统计/崩溃上报 SDK。"))
        v.addWidget(muted_label("许可：使用 Python 与 PySide6（Qt，LGPL v3）构建；Qt 版权归 The Qt Company 所有。"))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.btn_log = button("查看错误日志")
        self.btn_log.clicked.connect(self._open_log)
        row.addWidget(self.btn_log)
        row.addWidget(muted_label("程序出错会自动记录到 error.log，反馈问题时把它发过来即可"), 1)
        v.addLayout(row)
        return g

    def _open_log(self):
        log_path = os.path.join(db_mod.DATA_DIR, "error.log")
        if not os.path.exists(log_path):
            info(self, "还没有错误日志，说明一直运行正常。", "错误日志")
            return
        try:
            os.startfile(log_path)  # noqa
        except Exception:
            self.lbl_msg.setText("日志位置：%s" % log_path)

    def _open_dir(self):
        try:
            os.startfile(db_mod.DATA_DIR)  # noqa
        except Exception as e:
            self.lbl_msg.setText("打不开文件夹：%s" % e)


# ==================================================================
# 加班小时（右键「设为加班」用）
# ==================================================================

class HoursDialog(QDialog):
    """只问一件事：这次算几个小时加班。默认沿用上次填过的值。"""

    def __init__(self, value=2.0, title_text="设为加班", sub_text="", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title_text)
        self.setFixedWidth(360)
        self.setWindowModality(Qt.ApplicationModal)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        head = QHBoxLayout()
        head.addWidget(title_label(title_text))
        head.addStretch(1)
        root.addLayout(head)
        if sub_text:
            root.addWidget(muted_label(sub_text))

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.spin = QDoubleSpinBox()
        self.spin.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.spin.setRange(0.5, 24)
        self.spin.setSingleStep(0.5)
        self.spin.setDecimals(1)
        self.spin.setSuffix(" 小时")
        self.spin.setValue(max(0.5, float(value or 0.5)))
        form.addRow("加班小时", self.spin)
        root.addLayout(form)

        root.addStretch(1)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addStretch(1)
        self.btn_cancel = button("取消")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_ok = button("确定", "primary", min_width=88)
        self.btn_ok.clicked.connect(self.accept)
        bar.addWidget(self.btn_cancel)
        bar.addWidget(self.btn_ok)
        root.addLayout(bar)

    def value(self):
        return self.spin.value()


# ==================================================================
# 批量填充（右键「批量填充选中单元格…」）
# ==================================================================

class BatchFillDialog(QDialog):
    """一次把选中的多个日期格填成同一种状态。"""

    def __init__(self, db, count, parent=None, initial_status="出勤"):
        super().__init__(parent)
        self.db = db
        self.count = count
        self.setWindowTitle("批量填充")
        self.setFixedWidth(520)
        # 同考勤弹窗：高度跟内容走，加班小时收起时不空一大块
        self.setMinimumHeight(430)
        self.setWindowModality(Qt.ApplicationModal)
        self._build(initial_status)
        self.adjustSize()

    def _build(self, initial_status):
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(title_label("批量填充"))
        head.addWidget(muted_label("将写入 %d 个单元格" % self.count))
        head.addStretch(1)
        root.addLayout(head)

        root.addWidget(muted_label("1）选择要填充的考勤状态"))

        items = [(n, chip_text(n), self.db.status_color(n))
                 for n in self.db.status_names() if n != "未录"]
        self.wheel = StatusWheel(items, self)
        self.wheel.set_current(initial_status or "出勤")
        self.wheel.picked.connect(self._sync_hours_row)
        root.addWidget(self.wheel)

        self.lbl_step2 = muted_label("2）加班小时和备注（不填则按 0 小时、清空备注写入）")
        root.addWidget(self.lbl_step2)
        form = QFormLayout()
        form.setSpacing(8)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.spin_hours = QDoubleSpinBox()
        self.spin_hours.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.spin_hours.setRange(0, 24)
        self.spin_hours.setSingleStep(0.5)
        self.spin_hours.setDecimals(1)
        self.spin_hours.setSuffix(" 小时")
        form.addRow("加班小时", self.spin_hours)
        # 加班小时只在选加班时出现（v1.5.2）
        self.form = form
        self.hours_row = form.rowCount() - 1
        self.edit_note = QLineEdit()
        self.edit_note.setPlaceholderText("例如：东区苗木补栽")
        form.addRow("备注", self.edit_note)
        root.addLayout(form)

        self._sync_hours_row()

        root.addStretch(1)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addStretch(1)
        self.btn_cancel = button("取消")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_ok = button("确定填充", "primary", min_width=110)
        self.btn_ok.clicked.connect(self.accept)
        bar.addWidget(self.btn_cancel)
        bar.addWidget(self.btn_ok)
        root.addLayout(bar)

    @staticmethod
    def _is_overtime(status):
        return status in ("班后加班", "半工加班", "仅加班", "加班")

    def _sync_hours_row(self, *args):
        """选加班才显示「加班小时」，否则收起，并同步第 2 步的说明文字。"""
        status = self._checked_status()
        show = self._is_overtime(status)
        try:
            self.form.setRowVisible(self.hours_row, show)
        except Exception:
            self.form.labelForField(self.spin_hours).setVisible(show)
            self.spin_hours.setVisible(show)
        if show:
            if self.spin_hours.value() <= 0:
                self.spin_hours.setValue(1.0)
            self.lbl_step2.setText("2）加班小时和备注（不填则按 0 小时、清空备注写入）")
        else:
            self.lbl_step2.setText("2）备注（不填则清空这几个格子的备注）")
        self.adjustSize()

    def _checked_status(self):
        return self.wheel.current_name() or "出勤"

    def data(self):
        status = self._checked_status()
        return {
            "status": status,
            "overtime_hours": self.spin_hours.value() if self._is_overtime(status) else 0,
            "note": self.edit_note.text().strip(),
            "clear": status == "未录",
        }


# ==================================================================
# 本月明细说明（双击 / 右键汇总列）
# ==================================================================

class GuideDialog(QDialog):
    """使用指南（v1.7.0，v1.10 补「发钱留凭证」）：上手流程 + 常用快捷键，新接手的人看一眼就会用。"""

    STEPS = [
        ("先建员工", "点右上「＋ 新增员工」，填姓名、工种、日工资、入职日期。\n"
                     "入职前和离职后的日子会自动留空，不用管。"),
        ("每天记考勤", "双击某个格子，在弹出的转盘上选状态（可以拖着转、点一下选中）：\n"
                        "整工、半工、加班（整工+小时）、半工加班（半工+小时）、仅加班、请假…\n"
                        "一天来一堆人？右键表头「本列批量填充」一次刷完；拖选一片格子再右键也能批量填。"),
        ("月底算工资", "点「工资核算」看本月明细：补贴、扣款、应发都能直接改，\n"
                        "改完自动存。双击姓名能看这个月是怎么算出来的。"),
        ("发钱留凭证", "工资表上点一行 →「登记发放」：给多少记多少（现金/微信），先给一半也行，"
                        "「欠发」自动算出来。\n点「打印确认单」出一张 A4，让工人签字留底，也能导成 PDF 发微信。\n"
                        "调工价时会问从哪个月起算，以前的月份不动。"),
        ("年底结账", "点「年度结算」：一人一张卡，默认按农历年（正月—腊月）摊开看，\n"
                      "点「公历年」可切回 1—12 月。给谁发完了点「结清此人」；\n"
                      "某个月的数想单独核对，双击那个月的小色块。"),
        ("收起高亮", "选中的那一格想取消？点一下表格外面的空白就行，高亮和选区立刻收掉。\n"
                      "表头 1—31 号长得一模一样，想看今天几号：鼠标停在那格上，提示里带「（今天）」。"),
        ("数据自己保管", "所有数据只存在这台电脑上（设置里能看到具体目录），不上传、不联网。\n"
                          "每天第一次打开会自动备份；想更稳就开「云盘备份」，选一个 OneDrive / 坚果云文件夹，"
                          "每次备份自动复制一份进去。\n想彻底重来：设置 →「清空全部数据（恢复出厂）」。"),
    ]

    KEYS = [
        ("双击", "编辑这一格 / 看明细"),
        ("右键", "快捷设置、批量填充、离职标记"),
        ("Ctrl + ← / →", "上一个月 / 下一个月"),
        ("Ctrl + N", "新增员工"),
        ("F5", "刷新"),
        ("Ctrl + S", "手动保存（平时不用点）"),
        ("F1", "打开这份指南"),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("怎么用")
        self.resize(760, 620)
        self.setMinimumSize(680, 520)
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 14)
        root.setSpacing(12)

        head = QVBoxLayout()
        head.setSpacing(4)
        head.addWidget(title_label("七步就能用起来"))
        head.addWidget(muted_label("按顺序做一遍，之后每天只用到第 2 步；月底、发钱、年底各点一次按钮就行。"))
        root.addLayout(head)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        for i, (title, body) in enumerate(self.STEPS):
            card = QFrame()
            card.setObjectName("GuideCard")
            lay = QVBoxLayout(card)
            lay.setContentsMargins(14, 12, 14, 12)
            lay.setSpacing(6)
            top = QHBoxLayout()
            top.setSpacing(8)
            no = QLabel(str(i + 1))
            no.setObjectName("GuideStepNo")
            no.setAlignment(Qt.AlignCenter)
            top.addWidget(no, 0, Qt.AlignTop)
            t = QLabel(title)
            t.setObjectName("GuideTitle")
            top.addWidget(t, 0, Qt.AlignVCenter)
            top.addStretch(1)
            lay.addLayout(top)
            b = QLabel(body)
            b.setObjectName("GuideBody")
            b.setWordWrap(True)
            b.setAlignment(Qt.AlignTop | Qt.AlignLeft)
            lay.addWidget(b)
            lay.addStretch(1)
            grid.addWidget(card, i // 2, i % 2)
        root.addLayout(grid, 1)

        line = QFrame()
        line.setObjectName("Divider")
        line.setFixedHeight(1)
        root.addWidget(line)

        root.addWidget(title_label("常用操作", "dialog"))
        keys = QGridLayout()
        keys.setHorizontalSpacing(10)
        keys.setVerticalSpacing(8)
        for i, (k, desc) in enumerate(self.KEYS):
            chip = QLabel(k)
            chip.setObjectName("KbdChip")
            chip.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            cell = QHBoxLayout()
            cell.setSpacing(6)
            cell.addWidget(chip, 0, Qt.AlignLeft)
            cell.addWidget(muted_label(desc), 1)
            keys.addLayout(cell, i // 2, i % 2)
        root.addLayout(keys)

        bar = QHBoxLayout()
        bar.addWidget(muted_label("提示：所有格子改完就是保存，窗口关掉再开也不会丢。"))
        bar.addStretch(1)
        ok = button("知道了", "primary", min_width=96)
        ok.clicked.connect(self.accept)
        bar.addWidget(ok)
        root.addLayout(bar)


class MonthDetailDialog(QDialog):
    """某个工人本月的考勤与工资构成说明（只读）。"""

    def __init__(self, db, worker, year, month, summary, focus="days", parent=None):
        super().__init__(parent)
        self.db = db
        self.worker = worker
        self.year = year
        self.month = month
        self.summary = summary or {}
        self.focus = focus
        self.open_salary = False
        self.setWindowTitle("本月明细")
        self.setMinimumSize(660, 440)
        self._build()
        # 高度贴着内容走：没借款时不留一大片空白，有借款表时自动长高
        self.resize(700, min(780, max(460, self.sizeHint().height())))

    @staticmethod
    def _fmt(v):
        return "{:,.2f}".format(float(v or 0))

    def _build(self):
        """v1.8.1 重排：抬头 → 应发大数 → 一张「工资构成」账单 → 考勤一览 → 借款记录。

        上一版是十几行 QFormLayout，一行一句长句子、左标签右长文，眼睛没处落。
        这一版把每个数都放到同一列右对齐，左边只留项目名，中间一句口径说明，
        扫一眼就能对上「应发 = 基础 + 加班 + 补贴 − 扣款 ± 调整 − 借支」。
        """
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)

        s = self.summary
        name = self.worker.get("name") or ""

        # ---------- 抬头 ----------
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(title_label(name))
        head.addWidget(muted_label("%d年%d月 · 本月明细" % (self.year, self.month)))
        head.addStretch(1)
        head.addWidget(muted_label("日工资 %s 元/天" % self._fmt(s.get("daily_wage"))))
        root.addLayout(head)

        # ---------- 应发大数 ----------
        hero = QHBoxLayout()
        hero.setSpacing(26)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(muted_label("本月应发"))
        self.lbl_total = QLabel("¥ " + self._fmt(s.get("total")))
        self.lbl_total.setStyleSheet(
            "color:%s;font-size:30px;font-weight:700;" % COLORS["primary"])
        col.addWidget(self.lbl_total)
        hero.addLayout(col)
        hero.addStretch(1)
        for cap, val in (("整工折合", "%.1f 天" % float(s.get("days") or 0)),
                         ("加班合计", "%.1f 小时" % float(s.get("overtime") or 0))):
            c2 = QVBoxLayout()
            c2.setSpacing(0)
            v = QLabel(val)
            v.setAlignment(Qt.AlignRight)
            v.setStyleSheet("color:%s;font-size:17px;font-weight:600;" % COLORS["text"])
            c = muted_label(cap)
            c.setAlignment(Qt.AlignRight)
            c2.addWidget(v)
            c2.addWidget(c)
            hero.addLayout(c2)
        root.addLayout(hero)

        # ---------- 工资构成（一张账单） ----------
        card = QFrame()
        card.setObjectName("DetailCard")
        card.setStyleSheet(
            "QFrame#DetailCard{background:%s;border:1px solid %s;border-radius:6px;}"
            % (COLORS["card"], COLORS["border"]))
        grid = QGridLayout(card)
        grid.setContentsMargins(16, 12, 16, 12)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(9)
        grid.setColumnStretch(1, 1)

        def put(r, name, desc, amount, sign="", strong=False, danger=False):
            lb = QLabel(name)
            lb.setStyleSheet("color:%s;font-size:13px;%s"
                             % (COLORS["text"], "font-weight:600;" if strong else ""))
            grid.addWidget(lb, r, 0)
            d = QLabel(desc)
            d.setStyleSheet("color:%s;font-size:12px;" % COLORS["muted"])
            grid.addWidget(d, r, 1)
            color = COLORS["danger"] if danger else (COLORS["primary"] if strong else COLORS["text"])
            zero = abs(float(amount or 0)) < 0.005
            val = QLabel(("" if zero else sign) + self._fmt(amount) + " 元")
            val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            val.setStyleSheet("color:%s;font-size:%s;font-weight:%s;"
                              % (color, "15" if strong else "13", "700" if strong else "400"))
            grid.addWidget(val, r, 2)
            return val

        put(0, "基础工资",
            "整工 %d 天 + 半工 %d 天（折合 %.1f 天）× 日工资"
            % (int(s.get("full_days") or 0), int(s.get("half_days") or 0),
               float(s.get("days") or 0)),
            s.get("base_pay"))
        put(1, "加班费",
            "%.1f 小时 × %s 元/小时（加班 %d 天 / 仅加班 %d 天）"
            % (float(s.get("overtime") or 0), self._fmt(s.get("ot_rate")),
               int(s.get("ot_after_cnt") or 0), int(s.get("ot_only_cnt") or 0)),
            s.get("ot_pay"), "+")
        put(2, "补贴", "本月额外补贴", s.get("subsidy"), "+")
        put(3, "扣款", "本月罚款 / 代扣", s.get("deduction"), "−",
            danger=float(s.get("deduction") or 0) > 0)
        put(4, "手动调整", "正数加、负数减（工资明细里改的）", s.get("adjust") or 0)
        put(5, "本月借支", "借款中勾选「本月工资扣除」的部分", s.get("loan_deduct"), "−",
            danger=float(s.get("loan_deduct") or 0) > 0)

        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet("background:%s;" % COLORS["border"])
        grid.addWidget(line, 6, 0, 1, 3)

        put(7, "应发工资", "上面几项相加相减的结果", s.get("total"), strong=True)
        root.addWidget(card)

        # ---------- 考勤一览（一排小色块，和表里同一套颜色） ----------
        chips = QHBoxLayout()
        chips.setSpacing(6)
        chips.addWidget(muted_label("考勤"))
        for label, cnt, status in (("整工", s.get("full_days"), "出勤"),
                                   ("半工", s.get("half_days"), "半天"),
                                   ("请假", s.get("leave_cnt"), "请假"),
                                   ("缺勤", s.get("absent_cnt"), "缺勤"),
                                   ("雨休", s.get("rain_cnt"), "雨休")):
            chips.addWidget(self._chip("%s %d" % (label, int(cnt or 0)), status),
                            0, Qt.AlignVCenter)
        chips.addSpacing(8)
        chips.addWidget(self._chip("加班 %d" % int(s.get("ot_after_cnt") or 0), "班后加班"),
                        0, Qt.AlignVCenter)
        chips.addWidget(self._chip("半工加班 %d" % int(s.get("ot_half_cnt") or 0), "半工加班"),
                        0, Qt.AlignVCenter)
        chips.addWidget(self._chip("仅加班 %d" % int(s.get("ot_only_cnt") or 0), "仅加班"),
                        0, Qt.AlignVCenter)
        chips.addStretch(1)
        root.addLayout(chips)

        # ---------- 借款记录 ----------
        box = QGroupBox("本月借款记录（只统计勾选「本月工资扣除」的）")
        vb = QVBoxLayout(box)
        vb.setContentsMargins(10, 10, 10, 10)
        self.table = DataTable(0, 4)
        self.table.setHorizontalHeaderLabels(["日期", "金额", "事由", "本月扣除"])
        self.table.setColumnWidth(0, 110)
        self.table.setColumnWidth(1, 100)
        self.table.setColumnWidth(3, 90)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        loans = [l for l in self.db.get_loans(self.worker["id"])
                 if str(l.get("date") or "").startswith("%04d-%02d-" % (self.year, self.month))]
        self.table.setRowCount(len(loans))
        for r, l in enumerate(loans):
            self.table.setRowHeight(r, ROW_HEIGHT)
            vals = [
                str(l.get("date") or ""),
                "%.2f" % float(l.get("amount") or 0),
                str(l.get("reason") or ""),
                "是" if int(l.get("deduct_this_month") or 0) else "否",
            ]
            for c, v in enumerate(vals):
                item = QTableWidgetItem(v)
                if c in (1, 3):
                    item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(r, c, item)
        vb.addWidget(self.table)
        box.setVisible(bool(loans))       # 没借款就不摆一张空表，省得页面空荡
        root.addWidget(box, 1)
        if not loans:
            root.addStretch(1)            # 空表被隐藏后补根弹簧，把上半部分顶紧

        # ---------- 底部 ----------
        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addStretch(1)
        self.btn_salary = button("打开工资明细", "ghost")
        self.btn_salary.clicked.connect(self._goto_salary)
        self.btn_close = button("关闭", "primary", min_width=88)
        self.btn_close.clicked.connect(self.reject)
        bar.addWidget(self.btn_salary)
        bar.addWidget(self.btn_close)
        root.addLayout(bar)

    def _chip(self, text, status):
        """一枚小色块：和考勤表里的状态色同色，一眼对得上。"""
        lb = QLabel(text)
        lb.setAlignment(Qt.AlignCenter)
        bg = STATUS_COLORS.get(status) or COLORS["empty_fill"]
        lb.setFixedHeight(26)
        lb.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        lb.setStyleSheet(
            "background:%s;color:%s;border-radius:3px;padding:0 10px;font-size:12px;"
            % (bg, COLORS["text"]))
        return lb

    def _goto_salary(self):
        self.open_salary = True
        self.accept()
