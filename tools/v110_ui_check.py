# -*- coding: utf-8 -*-
"""v1.10 UI 层自测：工资表 16 列、发放弹窗、确认单渲染（不弹窗、只构造）"""
import os
import tempfile
import shutil

tmp = tempfile.mkdtemp(prefix="lvhua_t_")
os.environ["LVHUA_DATA_DIR"] = tmp
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
import database as db_mod

app = QApplication([])
db = db_mod.Database()
if not db.get_workers():
    db._seed_demo()

db.set_wage(db.get_workers()[0]["id"], 2026, 1, 220, 30)
w = db.get_workers()[0]
wid = w["id"]
db.save_attendance(wid, "2026-07-01", "出勤", 2, "")
db.save_attendance(wid, "2026-07-02", "半天", 0, "")
db.save_attendance(wid, "2026-07-03", "班后加班", 2, "")
db.add_payment(wid, 2026, 7, "2026-07-31", 100, "微信", "先给一百")

rows = db.month_summary(2026, 7)
item = [r for r in rows if r["worker_id"] == wid][0]
print("summary:", item["full_days"], item["half_days"], item["overtime"], item["total"],
      "paid=", item["paid"], "unpaid=", item["unpaid"])

import dialogs

# 工资表
dlg = dialogs.SalaryDialog(db, 2026, 7)
print("salary cols:", dlg.table.columnCount(), "rows:", dlg.table.rowCount())
print("total label:", dlg.lbl_total.text())
print("headers:", [dlg.table.horizontalHeaderItem(i).text() for i in range(dlg.table.columnCount())])

# 发放弹窗
pay = dialogs.PaymentDialog(db, item, 2026, 7)
print("payment rows:", pay.table.rowCount(), "| due/paid/left:",
      pay.lbl_due.text(), pay.lbl_paid.text(), pay.lbl_left.text(), "| 待填:", pay.spin_amount.value())
pay.spin_amount.setValue(50)
pay._save()
print("after save rows:", pay.table.rowCount(), "left:", pay.lbl_left.text())

# 把剩下的欠发一次性发完：这一支以前没人走过，会 KeyError
pay.spin_amount.setValue(float(pay.lbl_left.text().replace(",", "")))
pay._save()
print("发满后台账笔数:", pay.table.rowCount(), "| 欠发显示:", pay.lbl_left.text(),
      "| 颜色:", pay.lbl_left.styleSheet()[-12:])
assert abs(float(pay.lbl_left.text().replace(",", ""))) < 0.005, "发满后欠发应为 0"

item = [r for r in db.month_summary(2026, 7) if r["worker_id"] == wid][0]
assert abs(float(item["unpaid"])) < 0.005, "发满后 unpaid 应为 0"

# 确认单
sheet = dialogs.ConfirmSheetDialog(db, item, 2026, 7)
html = sheet._html()
print("sheet html len:", len(html), "| 含大写:", "元" in html, "| 含签字:", "工人签字" in html)
pix = sheet.preview.pixmap()
print("preview size:", pix.width(), "x", pix.height())

# 导出 PDF 验证（走同一套 doc）
from PySide6.QtGui import QTextDocument
printer = sheet._make_printer()
printer.setOutputFormat(printer.OutputFormat.PdfFormat)
pdf = os.path.join(tmp, "sheet.pdf")
printer.setOutputFileName(pdf)
doc = sheet._build_doc()
doc.print_(printer)
print("pdf ok:", os.path.exists(pdf), os.path.getsize(pdf) if os.path.exists(pdf) else 0)

# 工价生效月弹窗
wf = dialogs.WageFromDialog(240, 30)
print("wage from default:", wf.spin_year.value(), wf.spin_month.value())

db.close()
shutil.rmtree(tmp, ignore_errors=True)
print("ALL OK")
