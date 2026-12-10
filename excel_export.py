# -*- coding: utf-8 -*-
"""
Excel 导出模块
--------------
使用 openpyxl 导出当前月份的考勤表和工资明细表。
"""

import os
from datetime import datetime

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

import database as db_mod

# 通用样式
THIN = Side(style="thin", color="999999")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HEADER_FILL = PatternFill("solid", fgColor="FF1F4E79")
TITLE_FONT = Font(name="微软雅黑", size=15, bold=True, color="FF1F4E79")
HEADER_FONT = Font(name="微软雅黑", size=11, bold=True, color="FFFFFFFF")
BODY_FONT = Font(name="微软雅黑", size=11)
BOLD_FONT = Font(name="微软雅黑", size=11, bold=True)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)


def _fill(hex_color):
    """把 #RRGGBB 转成 openpyxl 需要的 aRGB。"""
    c = (hex_color or "#FFFFFF").lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        c = "FFFFFF"
    return PatternFill("solid", fgColor="FF" + c.upper())


def _ensure_dir(path):
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder, exist_ok=True)


def export_attendance(db, year, month, path):
    """导出当月考勤表（含每日状态、汇总列），返回保存路径。"""
    _ensure_dir(path)
    day_count = db_mod.days_in_month(year, month)
    status_map = db.status_map()
    workers = db.get_workers()
    att = db.get_month_attendance(year, month)
    summary = {row["worker_id"]: row for row in db.month_summary(year, month, workers)}

    wb = Workbook()
    ws = wb.active
    ws.title = "%d年%d月考勤" % (year, month)

    # 标题行
    headers = ["序号", "姓名", "工种"]
    headers += [str(d) for d in range(1, day_count + 1)]
    headers += ["出勤天数", "加班小时", "本月借支", "应发工资", "备注"]
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
    title_cell = ws.cell(row=1, column=1, value="%s  %d年%d月考勤表" % (db_mod.APP_NAME, year, month))
    title_cell.font = TITLE_FONT
    title_cell.alignment = CENTER
    ws.row_dimensions[1].height = 30

    # 表头
    for idx, text in enumerate(headers, start=1):
        cell = ws.cell(row=2, column=idx, value=text)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = CENTER
        cell.border = BORDER
    ws.row_dimensions[2].height = 26

    # 数据行
    for r, w in enumerate(workers, start=3):
        s = summary.get(w["id"], {})
        ws.cell(row=r, column=1, value=r - 2).alignment = CENTER
        ws.cell(row=r, column=2, value=w["name"]).alignment = CENTER
        ws.cell(row=r, column=3, value=w.get("job", "")).alignment = CENTER
        for idx, cell in enumerate(ws[r][0:3], start=1):
            cell.font = BODY_FONT
            cell.border = BORDER

        for day in range(1, day_count + 1):
            rec = att.get((w["id"], day))
            status = rec["status"] if rec else "未录"
            hours = float(rec["overtime_hours"]) if rec else 0
            note = rec["note"] if rec else ""
            text = status
            if status in ("未录",):
                text = ""
            elif hours:
                text = "%s\n%.1fh" % (status, hours)
            cell = ws.cell(row=r, column=3 + day, value=text)
            cell.alignment = CENTER
            cell.font = BODY_FONT
            cell.border = BORDER
            cell.fill = _fill(status_map.get(status, "#FFFFFF"))

        base = 3 + day_count
        values = [
            round(float(s.get("days", 0)), 1),
            round(float(s.get("overtime", 0)), 1),
            round(float(s.get("loan_deduct", 0)), 2),
            round(float(s.get("total", 0)), 2),
            w.get("note", ""),
        ]
        for i, v in enumerate(values):
            cell = ws.cell(row=r, column=base + 1 + i, value=v)
            cell.font = BOLD_FONT if i == 3 else BODY_FONT
            cell.alignment = LEFT if i == 4 else CENTER
            cell.border = BORDER
        ws.row_dimensions[r].height = 30

    # 列宽
    ws.column_dimensions["A"].width = 6
    ws.column_dimensions["B"].width = 11
    ws.column_dimensions["C"].width = 10
    for day in range(1, day_count + 1):
        ws.column_dimensions[get_column_letter(3 + day)].width = 6.5
    base = 3 + day_count
    for i, width in enumerate([10, 10, 11, 12, 24]):
        ws.column_dimensions[get_column_letter(base + 1 + i)].width = width

    ws.freeze_panes = "D3"
    wb.save(path)
    return path


def export_salary(db, year, month, path):
    """导出当月工资明细表，返回保存路径。"""
    _ensure_dir(path)
    rows = db.month_summary(year, month)

    wb = Workbook()
    ws = wb.active
    ws.title = "%d年%d月工资" % (year, month)

    headers = ["序号", "姓名", "工种", "班组", "日工资", "出勤天数", "半天次数",
               "班后加班天数", "折算出勤", "加班小时", "加班单价", "加班费", "补贴",
               "手动扣款", "手动调整", "借支扣款", "应发工资", "已发", "欠发", "备注"]
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
    title_cell = ws.cell(row=1, column=1, value="%s  %d年%d月工资明细表" % (db_mod.APP_NAME, year, month))
    title_cell.font = TITLE_FONT
    title_cell.alignment = CENTER
    ws.row_dimensions[1].height = 30

    for idx, text in enumerate(headers, start=1):
        cell = ws.cell(row=2, column=idx, value=text)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = CENTER
        cell.border = BORDER
    ws.row_dimensions[2].height = 26

    total_all = 0.0
    for r, item in enumerate(rows, start=3):
        values = [
            r - 2, item["name"], item["job"], item["team"],
            round(item["daily_wage"], 2), item["full_days"], item["half_days"],
            item.get("ot_after_cnt") or 0,
            round(item["days"], 1), round(item["overtime"], 1), round(item["ot_rate"], 2),
            round(item["ot_pay"], 2), round(item["subsidy"], 2), round(item["deduction"], 2),
            round(item.get("adjust") or 0, 2),
            round(item["loan_deduct"], 2), round(item["total"], 2),
            round(item.get("paid") or 0, 2), round(item.get("unpaid") or 0, 2),
            item.get("adj_note", ""),
        ]
        total_all += item["total"]
        for i, v in enumerate(values):
            cell = ws.cell(row=r, column=i + 1, value=v)
            cell.font = BOLD_FONT if i in (16, 18) else BODY_FONT
            cell.alignment = LEFT if i == 19 else CENTER
            cell.border = BORDER
        ws.row_dimensions[r].height = 26

    # 合计行
    r = len(rows) + 3
    ws.cell(row=r, column=1, value="合计").font = BOLD_FONT
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=5)
    ws.cell(row=r, column=1).alignment = CENTER
    total_cell = ws.cell(row=r, column=17, value=round(total_all, 2))
    total_cell.font = BOLD_FONT
    total_cell.alignment = CENTER
    paid_all = sum(float(i.get("paid") or 0) for i in rows)
    for col, val in ((18, paid_all), (19, total_all - paid_all)):
        cell = ws.cell(row=r, column=col, value=round(val, 2))
        cell.font = BOLD_FONT
        cell.alignment = CENTER
    for c in range(1, len(headers) + 1):
        ws.cell(row=r, column=c).border = BORDER
        ws.cell(row=r, column=c).fill = _fill("#F0F4F0")

    widths = [6, 11, 10, 9, 9, 10, 10, 12, 10, 10, 10, 10, 9, 10, 10, 10, 12, 11, 11, 22]
    for i, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width

    ws.freeze_panes = "C3"
    wb.save(path)
    return path


def export_settlement(db, year, path, rows=None, lunar=False):
    """
    导出整年结算表（1-12 月逐月明细 + 每人合计 + 全年合计），返回保存路径。

    v1.8.0：年度结算支持农历口径，月名要写「正月（公历 2 月）」这种，
    所以允许调用方直接把已经拼好的 12 行传进来（rows），lunar=True 时月份列用农历名。
    """
    _ensure_dir(path)
    if rows is None:
        rows = db.year_settlement_rows(year)

    wb = Workbook()
    ws = wb.active
    ws.title = ("%d年农历结算" % year) if lunar else ("%d年结算" % year)

    headers = ["序号", "姓名", "班组", "月份（农历·公历）" if lunar else "月份",
               "出勤天数", "加班小时",
               "班后加班(天)", "仅加班(次)", "借支扣款", "手动调整", "应发工资",
               "结算状态", "结算时间", "备注"]
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
    title = "农历 %d 年结算总表（公历 %d 年 2 月 — %d 年 1 月）" % (year, year, year + 1) \
        if lunar else "%d 年结算总表" % year
    t = ws.cell(row=1, column=1, value="%s  %s" % (db_mod.APP_NAME, title))
    t.font = TITLE_FONT
    t.alignment = CENTER
    ws.row_dimensions[1].height = 30

    for idx, text in enumerate(headers, start=1):
        cell = ws.cell(row=2, column=idx, value=text)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = CENTER
        cell.border = BORDER
    ws.row_dimensions[2].height = 26

    r = 3
    seq = 0
    grand = 0.0
    settled_sum = 0.0
    # v1.5.9：有人手调过全年额度，导出也按手调的算
    manual_totals = db.year_total_map(year)
    # 按人分组：每人若干月 + 一行「合计」
    name_idx = {}
    for item in rows:
        name_idx.setdefault(item["worker_id"], []).append(item)

    for wid, items in name_idx.items():
        per_total = 0.0
        for it in items:
            s = it["sum"]
            seq += 1
            st = it["settle"]
            values = [
                seq, it["name"], it["team"],
                (it.get("label") or "%d月" % it["month"]) if lunar else "%d月" % it["month"],
                round(s["days"], 1), round(s["overtime"], 1),
                s.get("ot_after_cnt") or 0, s.get("ot_only_cnt") or 0,
                round(s["loan_deduct"], 2), round(s.get("adjust") or 0, 2),
                round(s["total"], 2),
                "已结算" if it["settled"] else ("无记录" if s["total"] == 0 else "待结算"),
                (st["settled_at"] if st else ""),
                "" if not st else ("已结 " + "%.2f" % float(st["amount"] or 0)
                                   if abs(float(st["amount"] or 0) - s["total"]) > 0.005 else ""),
            ]
            per_total += s["total"]
            if it["settled"]:
                settled_sum += float((st or {}).get("amount") or 0)
            for i, v in enumerate(values):
                cell = ws.cell(row=r, column=i + 1, value=v)
                cell.font = BODY_FONT
                cell.alignment = LEFT if i == 13 else CENTER
                cell.border = BORDER
            if it["settled"]:
                ws.cell(row=r, column=12).fill = _fill("#E7F4E8")
            ws.row_dimensions[r].height = 24
            r += 1

        # 每人合计（手调过额度就按手调的，原数额写进单元格批注）
        manual = manual_totals.get(wid)
        shown = float(manual["total"]) if manual else per_total
        grand += shown
        ws.cell(row=r, column=2, value="%s 合计" % items[0]["name"]).font = BOLD_FONT
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
        ws.cell(row=r, column=2).alignment = CENTER
        cell = ws.cell(row=r, column=11, value=round(shown, 2))
        cell.font = BOLD_FONT
        cell.alignment = CENTER
        if manual:
            note_cell = ws.cell(row=r, column=14, value="*")
            note_cell.font = BODY_FONT
            note_cell.alignment = CENTER
            cell.comment = Comment(
                "手调额度：%.2f 元\n按考勤算原为 %.2f 元" % (shown, per_total), "绿化考勤")
            cell.comment.width = 220
            cell.comment.height = 70
        for c in range(1, len(headers) + 1):
            ws.cell(row=r, column=c).border = BORDER
            ws.cell(row=r, column=c).fill = _fill("#F0F4F8")
        ws.row_dimensions[r].height = 24
        r += 1

    # 全年合计
    ws.cell(row=r, column=2, value="全年合计").font = BOLD_FONT
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=10)
    ws.cell(row=r, column=2).alignment = CENTER
    for col, val in ((11, grand), (12, "已结 %.2f" % settled_sum)):
        cell = ws.cell(row=r, column=col, value=round(val, 2) if isinstance(val, float) else val)
        cell.font = BOLD_FONT
        cell.alignment = CENTER
    for c in range(1, len(headers) + 1):
        ws.cell(row=r, column=c).border = BORDER
        ws.cell(row=r, column=c).fill = _fill("#E8EEF6")

    widths = [6, 11, 10, 16 if lunar else 8, 10, 10, 12, 12, 11, 11, 12, 11, 18, 20]
    for i, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width

    ws.freeze_panes = "C3"
    wb.save(path)
    return path


def default_export_name(kind, year, month, ext="xlsx"):
    """生成一个默认导出文件名。"""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    label = {"attendance": "考勤表", "salary": "工资明细",
             "settlement": "年度结算"}.get(kind, "考勤表")
    if kind == "settlement":
        return "%d年%s_%s.%s" % (year, label, stamp, ext)
    return "%d年%02d月%s_%s.%s" % (year, month, label, stamp, ext)
