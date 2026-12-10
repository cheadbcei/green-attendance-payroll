# -*- coding: utf-8 -*-
"""
右键菜单构建器
--------------
主界面的三种右键菜单（日期格 / 姓名格 / 表头）都用这里的 ContextMenu 生成，
保证外观统一：白底、圆角 6px、菜单项高 30px、13px 字、hover 浅蓝、危险项红字。

用法（菜单项用字符串 key 标识，避免一堆局部变量比对）：

    menu = ContextMenu(self)
    menu.header("快捷设置")
    menu.item("设为出勤", "set:出勤")
    menu.gap()
    menu.item("粘贴到选中单元格", "paste", enabled=False)
    menu.danger("删除该员工", "del_worker")
    key = menu.pick(self.right.viewport().mapToGlobal(pos))
    if key == "set:出勤":
        ...

pick() 会同步阻塞直到菜单关闭，返回被点中的 key（取消返回 None）。
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QMenu, QPushButton, QWidgetAction, QWidget, QHBoxLayout, QLabel,
)


class ContextMenu(QMenu):
    """统一风格的右键菜单。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("AppMenu")
        self.setSeparatorsCollapsible(False)
        self._picked = None

    # ---------------- 菜单项 ----------------
    def item(self, text, key, enabled=True):
        """普通菜单项。"""
        act = self.addAction(text)
        act.setData(key)
        act.setEnabled(enabled)
        return act

    def items(self, pairs, enabled=True):
        """批量加菜单项：pairs = [(文字, key), ...]"""
        out = []
        for text, key in pairs:
            out.append(self.item(text, key, enabled))
        return out

    def header(self, text):
        """分组小标题（灰色小字，不可点击）。"""
        act = QWidgetAction(self)
        lbl = QLabel(text)
        lbl.setObjectName("MenuHeader")
        act.setDefaultWidget(lbl)
        self.addAction(act)
        return act

    def gap(self):
        """分组分隔线。"""
        self.addSeparator()

    def danger(self, text, key, enabled=True):
        """危险项：红字，hover 淡红底。"""
        holder = QWidget()
        lay = QHBoxLayout(holder)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        btn = QPushButton(text)
        btn.setObjectName("MenuDangerButton")
        btn.setFlat(True)
        btn.setEnabled(enabled)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(lambda: self._choose(key))
        lay.addWidget(btn)

        act = QWidgetAction(self)
        act.setDefaultWidget(holder)
        act.setData(key)
        self.addAction(act)
        return btn

    # ---------------- 弹出 ----------------
    def _choose(self, key):
        self._picked = key
        self.close()

    def pick(self, global_pos):
        """弹出菜单并返回被点中的 key；取消返回 None。"""
        self._picked = None
        act = self.exec(global_pos)
        if self._picked:
            return self._picked
        if act is not None:
            data = act.data()
            if data:
                return data
        return None
