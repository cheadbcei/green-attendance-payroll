# -*- coding: utf-8 -*-
"""
v1.10 新功能的「每个按钮都点一遍」压力测试
==========================================
不弹真对话框：把 confirm / info / error 换成记录器，文件选择换成固定路径，
然后把发放、确认单、云盘备份三块里的每个按钮分支都走一遍，专门抓 KeyError /
空选择 / 取消 / 目录不存在这类边界。
"""
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["LVHUA_DATA_DIR"] = tempfile.mkdtemp(prefix="lvhua_stress_")

from PySide6.QtWidgets import QApplication, QFileDialog, QDialog

import database as db_mod
import dialogs

app = QApplication([])
db = db_mod.Database()
if not db.get_workers():
    db._seed_demo()

# ---- 把弹窗换成记录器 ----
calls = {"info": [], "error": [], "confirm": []}
dialogs.info = lambda parent, text, title="提示": calls["info"].append(text)
dialogs.error = lambda parent, text, title="出错了": calls["error"].append(text)
dialogs.confirm = lambda parent, text, title="请确认": (calls["confirm"].append(text) or True)

w = db.get_workers()[0]
wid = w["id"]
db.set_wage(wid, 2026, 1, 220, 30)
db.save_attendance(wid, "2026-03-02", "出勤", 2, "")
db.save_attendance(wid, "2026-03-03", "半天", 0, "")
db.save_attendance(wid, "2026-03-04", "班后加班", 2, "")
item = [r for r in db.month_summary(2026, 3) if r["worker_id"] == wid][0]

print("== 1. 登记发放：每个按钮都点 ==")
pay = dialogs.PaymentDialog(db, item, 2026, 3)
assert pay.table.rowCount() == 0
pay._fill_left()                                  # 按欠发填满
print("   填满后金额:", pay.spin_amount.value())
pay._save()                                       # 记一笔
pay.spin_amount.setValue(0)
pay._save()                                       # 金额 0 → 应报提示，不崩
assert calls["error"] and "大于 0" in calls["error"][-1]
pay._delete_selected()                            # 没选行 → 提示，不崩
assert "先点一行" in calls["info"][-1]
pay._reload()                                     # 重新拉一遍（含欠发 0 的绿色分支）
print("   欠发显示:", pay.lbl_left.text())
pay.spin_amount.setValue(50)
pay._save()
assert pay.table.rowCount() == 2
pay.table.setCurrentCell(0, 0)
pay._delete_selected()                            # 撤销选中
assert pay.table.rowCount() == 1
print("   撤销后笔数:", pay.table.rowCount())
# 把剩下的发完，走「欠发 = 0」这一支
pay.spin_amount.setValue(float(pay.lbl_left.text().replace(",", "")))
pay._save()
print("   发满后欠发:", pay.lbl_left.text())
assert abs(float(pay.lbl_left.text().replace(",", ""))) < 0.005
pay.close()

print("== 2. 确认单：预览 / 导出 PDF / 打印取消 ==")
item = [r for r in db.month_summary(2026, 3) if r["worker_id"] == wid][0]
sheet = dialogs.ConfirmSheetDialog(db, item, 2026, 3)
assert sheet.preview.pixmap() and not sheet.preview.pixmap().isNull()
pdf = os.path.join(tempfile.mkdtemp(prefix="lvhua_pdf_"), "单.pdf")
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (pdf, ""))
sheet._export_pdf()
assert os.path.exists(pdf) and os.path.getsize(pdf) > 3000
print("   PDF:", os.path.getsize(pdf), "字节")


class _RejectDialog:
    def __init__(self, *a, **k):
        pass

    def setWindowTitle(self, *a):
        pass

    def exec(self):
        return QDialog.Rejected


_orig_print_dialog = dialogs.QPrintDialog
dialogs.QPrintDialog = _RejectDialog
sheet._print()                                     # 取消打印，不崩
dialogs.QPrintDialog = _orig_print_dialog
sheet.close()

print("== 3. 云盘备份：选目录 / 目录不存在 / 同步 / 读写设置 ==")
sd = dialogs.SettingsDialog(db)
sd.tabs.setCurrentIndex(2)
assert sd.edit_cloud.text() == "" and not sd.chk_cloud.isChecked()
assert "还没选" in sd.lbl_cloud_state.text()

missing = os.path.join(tempfile.mkdtemp(prefix="lvhua_c_"), "不存在")
sd.edit_cloud.setText(missing)
sd._refresh_cloud_state()
assert "不存在" in sd.lbl_cloud_state.text()

cloud_dir = os.path.join(tempfile.mkdtemp(prefix="lvhua_one_"), "OneDrive")
os.makedirs(cloud_dir, exist_ok=True)      # 模拟云盘已经建好的同步目录
QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: cloud_dir)
sd._pick_cloud()
assert sd.chk_cloud.isChecked() and sd.edit_cloud.text() == cloud_dir
assert "已有 0 份" in sd.lbl_cloud_state.text()

sd._sync_cloud_now()                               # 真备份 + 复制到云目录
files = [f for f in os.listdir(cloud_dir) if f.endswith(".db")]
assert files, "云目录里没有备份"
print("   云目录副本:", len(files), "份")
assert "已有 1 份" in sd.lbl_cloud_state.text()

sd.spin_keep.setValue(30)
sd._save()                                        # 保存设置 → 关闭
assert db.cloud_enabled() and db.cloud_dir() == cloud_dir
print("   设置已落库：", db.get_setting("cloud_keep", "?"))

sd2 = dialogs.SettingsDialog(db)                  # 重开，确认能读回来
sd2.tabs.setCurrentIndex(2)
assert sd2.chk_cloud.isChecked() and sd2.edit_cloud.text() == cloud_dir
assert sd2.spin_keep.value() == 30

sd2.chk_cloud.setChecked(True)
sd2.edit_cloud.setText("")                        # 开了开关却没选目录 → 拦住
sd2._save()
assert "还没选文件夹" in sd2.lbl_msg.text()
print("   空目录被拦住:", sd2.lbl_msg.text()[:16])

db.set_cloud(False, "", 60)
sd2.close()

print("== 4. 调薪生效月弹窗 ==")
wf = dialogs.WageFromDialog(240, 30)
wf.spin_year.setValue(2026)
wf.spin_month.setValue(3)
assert "2026 年 3 月" in wf.lbl_preview.text()
wf._ok()
assert (wf.year, wf.month) == (2026, 3)

print("== 5. 工资表：空库 / 全员未发 两种状态都能开 ==")
empty_dir = tempfile.mkdtemp(prefix="lvhua_empty_")
db2 = db_mod.Database(os.path.join(empty_dir, "empty.db"))
d2 = dialogs.SalaryDialog(db2, 2026, 3)
assert d2.table.rowCount() == 0
assert "0.00" in d2.lbl_total.text()
d2._open_payment()                                # 没数据时点「登记发放」应提示而不是崩
assert "一行" in calls["info"][-1]
db2.close()

db.close()
print("\n没有 error 调用：", calls["error"] or "无")
shutil.rmtree(os.environ["LVHUA_DATA_DIR"], ignore_errors=True)
print("STRESS OK")
