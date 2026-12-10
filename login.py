# -*- coding: utf-8 -*-
"""
登录窗口
--------
浅灰背景上一张白色卡片，居中显示：软件名 + 密码框 + 登录按钮。
默认密码 admin123，可在「设置」里修改。
"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QFrame,
)

import database as db_mod
from theme import APP_TITLE, APP_VERSION, COLORS, button


class LoginDialog(QDialog):
    def __init__(self, db, parent=None, locked=False):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("登录 - %s" % APP_TITLE)
        self.setFixedSize(480, 380)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._build(locked)

    def _build(self, locked):
        # 外层：浅灰背景 + 居中卡片
        outer = QVBoxLayout(self)
        outer.setContentsMargins(30, 30, 30, 30)

        card = QFrame()
        card.setObjectName("Card")
        card.setFixedSize(420, 300)
        outer.addWidget(card, 0, Qt.AlignCenter)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(32, 26, 32, 22)
        lay.setSpacing(0)

        # 标题
        title = QLabel(APP_TITLE)
        title.setObjectName("AppTitle")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size:22px;")
        lay.addWidget(title)

        sub = QLabel("工地考勤 · 工资核算 · 借款管理（单机离线版）")
        sub.setObjectName("Muted")
        sub.setAlignment(Qt.AlignCenter)
        lay.addWidget(sub)

        lay.addSpacing(22)

        # 提示语
        self.no_pwd = not self.db.has_password()
        if self.no_pwd:
            tip_text = "当前未设置密码，直接点「登录」即可"
        else:
            tip_text = "已锁定，请重新输入密码" if locked else "请输入登录密码"
        tip = QLabel(tip_text)
        tip.setObjectName("SectionTitle")
        tip.setAlignment(Qt.AlignLeft)
        lay.addWidget(tip)
        lay.addSpacing(6)

        # 密码框
        self.edit_pwd = QLineEdit()
        self.edit_pwd.setObjectName("LoginInput")
        self.edit_pwd.setEchoMode(QLineEdit.Password)
        self.edit_pwd.setPlaceholderText("密码")
        self.edit_pwd.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.edit_pwd.returnPressed.connect(self._on_login)
        lay.addWidget(self.edit_pwd)

        # 错误提示（占位，避免界面跳动）
        self.lbl_msg = QLabel(" ")
        self.lbl_msg.setObjectName("LoginError")
        self.lbl_msg.setAlignment(Qt.AlignCenter)
        self.lbl_msg.setFixedHeight(18)
        lay.addWidget(self.lbl_msg)

        # 登录按钮（占满宽度）
        self.btn_login = QPushButton("登 录")
        self.btn_login.setObjectName("LoginButton")
        self.btn_login.setProperty("role", "primary")
        self.btn_login.setDefault(True)
        self.btn_login.setCursor(Qt.PointingHandCursor)
        self.btn_login.clicked.connect(self._on_login)
        lay.addWidget(self.btn_login)

        lay.addSpacing(10)

        hint = QLabel("密码暂为空：直接回车登录　·　可在「设置」里设密码　·　v%s" % APP_VERSION
                      if self.no_pwd else
                      "初始密码：admin123　·　登录后可在「设置」修改　·　v%s" % APP_VERSION)
        hint.setObjectName("Muted")
        hint.setAlignment(Qt.AlignCenter)
        lay.addWidget(hint)

        self.edit_pwd.setFocus()

    def _on_login(self):
        pwd = self.edit_pwd.text()
        if not pwd and not self.no_pwd:
            self.lbl_msg.setText("请输入密码")
            return
        if self.db.verify_password(pwd):
            self.accept()
        else:
            self.lbl_msg.setText("密码不正确，请重新输入")
            self.edit_pwd.selectAll()
            self.edit_pwd.setFocus()
