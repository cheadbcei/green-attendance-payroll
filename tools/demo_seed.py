# -*- coding: utf-8 -*-
"""
演示数据生成器（开发 / 演示用，不动真实库）
==========================================
给一个空库灌一批"像真的"数据：14 个人、两个班组、全年 12 个月考勤、
借款、补贴扣款、部分月份已结算、一个人手调过年度额度、两个人已离职。

用法（在项目根目录）：
    python tools/demo_seed.py                 # 写到 demo_data/attendance.db
    python tools/demo_seed.py 2026            # 指定年份
"""

import calendar
import os
import random
import sys
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import database as db_mod  # noqa: E402

# 姓名、班组、工种、日工资、加班单价、入职、离职、备注
PEOPLE = [
    ("张建国", "一班", "绿化工", 220, 30, "2024-03-01", "", "负责东区绿化养护"),
    ("李秀兰", "一班", "绿化工", 200, 28, "2024-05-12", "", ""),
    ("王有才", "二班", "修剪工", 260, 35, "2023-09-20", "", "会开三轮车"),
    ("赵大勇", "二班", "绿化工", 210, 30, "2025-02-10", "", ""),
    ("孙小梅", "一班", "养护工", 190, 25, "2025-06-01", "", "负责花坛"),
    ("周国强", "二班", "司机", 280, 40, "2024-11-05", "", "洒水车，B2 驾照"),
    ("吴桂芳", "一班", "绿化工", 200, 28, "2025-09-15", "", ""),
    ("郑海涛", "二班", "修剪工", 240, 32, "2026-01-06", "", "高空修剪"),
    ("冯玉兰", "一班", "养护工", 185, 25, "2026-03-02", "", ""),
    ("陈志强", "二班", "绿化工", 215, 30, "2026-05-18", "", ""),
    ("褚建国", "一班", "绿化工", 230, 30, "2026-08-01", "", "退伍兵，干活利索"),
    ("卫小东", "二班", "临时工", 180, 25, "2026-12-01", "", "本月刚来，试用"),
    ("蒋秀英", "一班", "绿化工", 195, 27, "2024-07-08", "2026-06-30", "回老家带孩子"),
    ("沈立军", "二班", "绿化工", 225, 30, "2024-01-15", "2026-09-15", "去工地了"),
    # ---- v1.8.10 追加：每个功能都要有人用到 ----
    ("高秀英", "三班", "苗圃工", 175, 24, "2026-02-20", "", "苗圃育苗，长期在棚里"),
    ("马长江", "三班", "电焊工", 300, 45, "2025-04-14", "", "焊护栏，有电焊证"),
    ("刘德发", "一班", "班组长", 320, 40, "2023-06-01", "", "带一班，考勤代报"),
    ("袁小燕", "三班", "养护工", 180, 25, "2026-09-08", "", "新来，跟高秀英学"),
    ("邓志明", "二班", "临时工", 170, 0, "2026-10-12", "", "日结零工，不算加班费"),
    ("曹丽华", "一班", "绿化工", 205, 28, "2025-11-03", "", "借支较多，按月扣"),
    ("范国庆", "二班", "司机", 290, 40, "2024-08-19", "2026-11-20", "回县城开货车"),
    ("唐小虎", "三班", "临时工", 165, 22, "2026-12-05", "", "干到年底就回"),
]

LOAN_REASONS = ["家里修房", "孩子学费", "看病", "买电动车", "预支生活费", "买工具"]
ADJUST_NOTES = ["高温补贴", "迟到扣款", "代买手套", "加班餐补", "工具损坏赔偿"]


def _make_idcard(dirpath, tag, bg):
    """生成一张占位身份证图片（纯 PIL，不依赖 Qt），用于演示证件照片功能。"""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return ""
    os.makedirs(dirpath, exist_ok=True)
    img = Image.new("RGB", (420, 264), bg)
    d = ImageDraw.Draw(img)
    d.rectangle([8, 8, 411, 255], outline="#9FB3C8", width=2)
    try:
        font = ImageFont.truetype("msyh.ttc", 24)
    except Exception:
        font = ImageFont.load_default()
    d.text((28, 112), tag, fill="#2B3A55", font=font)
    path = os.path.join(dirpath, "idcard_%s.png" % tag.replace(" ", "_"))
    img.save(path)
    return path


def seed(db, year=2026, today=None):
    """往 db 里灌一整套演示数据，返回统计信息 dict。"""
    today = today or date.today()
    rnd = random.Random(20261209)

    # 自定义考勤状态先入库，后面灌考勤时才能用到「工伤」「停电」
    smap = db.status_map()
    smap["工伤"] = "#FFD8B0"
    smap["停电"] = "#D8D8D8"
    db.save_status_map(smap)

    front = _make_idcard(os.path.join(ROOT, "demo_data", "idcards"), "张建国 身份证正面", "#EAF3FF")
    back = _make_idcard(os.path.join(ROOT, "demo_data", "idcards"), "张建国 身份证反面", "#FFF3E0")
    has_photo = {"张建国": (front, back)}

    ids = {}
    for name, team, job, wage, ot, hire, leave, note in PEOPLE:
        data = {
            "name": name,
            "phone": "138%08d" % rnd.randint(0, 99999999),
            "id_card": "3201%014d" % rnd.randint(0, 10 ** 14 - 1),
            "job": job,
            "team": team,
            "daily_wage": wage,
            "overtime_rate": ot,
            "hire_date": hire,
            "status": "离职" if leave else "在职",
            "note": note,
        }
        wid = db.add_worker(data)
        if name in has_photo:
            f, b = has_photo[name]
            if f:
                db.save_idcard(wid, "front", f)
            if b:
                db.save_idcard(wid, "back", b)
        if leave:
            db.set_leave_date(wid, leave)
        ids[name] = wid

    # ---------- 考勤：全年 12 个月，9 种状态全都出现 ----------
    att_cnt = 0
    for month in range(1, 13):
        days = calendar.monthrange(year, month)[1]
        for idx, (name, team, job, wage, ot, hire, leave, note) in enumerate(PEOPLE):
            wid = ids[name]
            h = date.fromisoformat(hire)
            l = date.fromisoformat(leave) if leave else None
            for day in range(1, days + 1):
                d = date(year, month, day)
                if d < h:
                    continue
                if l and d > l:
                    continue
                if d > today:
                    continue                      # 未来的日子留空，更真实
                weekday = d.weekday()
                k = (idx * 7 + day) % 23
                if weekday >= 5:                  # 周末：多数休息，偶尔雨休
                    if k == 3:
                        db.save_attendance(wid, d.isoformat(), "雨休", 0, "")
                        att_cnt += 1
                    continue
                status, hours, nt = "出勤", 0.0, ""
                if k in (0, 1):
                    status = "半天"
                elif k == 2:
                    status = "请假"
                elif k == 3:
                    status = "缺勤"
                elif k == 4 and (idx + day) % 3 == 0:
                    status = "雨休"
                elif (idx + day) % 17 == 0:
                    status, hours = "班后加班", float(rnd.choice([2, 2, 3, 3.5]))
                elif (idx + day) % 19 == 0:
                    status, hours = "仅加班", float(rnd.choice([2, 3, 4]))
                elif (idx + day) % 29 == 0:
                    status, hours = "半工加班", float(rnd.choice([1, 2, 3]))
                elif (idx + day) % 31 == 0:
                    status = "工伤"                 # 自定义状态：工伤休养
                elif (idx + day) % 37 == 0:
                    status = "停电"                 # 自定义状态：工地停电
                if status == "出勤" and day in (5, 20) and idx % 4 == 0:
                    nt = "浇东区绿篱"
                if status in ("请假", "缺勤") and day == 13 and idx % 5 == 0:
                    nt = "家里有事"
                if status == "工伤" and idx % 6 == 0:
                    nt = "修剪时划伤手"
                db.save_attendance(wid, d.isoformat(), status, hours, nt)
                att_cnt += 1

    # ---------- 借款：金额、原因、是否本月扣除都要有 ----------
    loan_cnt = 0
    for i, (name, *_rest) in enumerate(PEOPLE):
        wid = ids[name]
        for j in range(i % 3 + 1):
            m = (i * 3 + j * 4) % 12 + 1
            if m > today.month and year == today.year:
                continue
            amount = float(rnd.choice([300, 500, 800, 1000, 1500, 2000]))
            if name == "曹丽华" and j == 0:
                amount = 5000.0                  # 大额借支，看月度扣款效果
            db.add_loan(wid, {
                "date": "%04d-%02d-%02d" % (year, m, min(28, 3 + j * 5 + i)),
                "amount": amount,
                "reason": rnd.choice(LOAN_REASONS),
                "deduct_this_month": 1 if (j == 0 and i % 2 == 0) else 0,
                "note": "分月扣" if i % 3 == 1 else "",
            })
            loan_cnt += 1

    # 近两个月各来几笔「本月扣除」的借支，保证主表「借支」列不是一片 0
    recent = [("曹丽华", 10, 2, 1200.0, "家里修房", 1, "分 5 个月扣"),
              ("邓志明", 11, 3, 800.0, "预支生活费", 1, "月底扣"),
              ("唐小虎", 11, 8, 500.0, "买电动车", 1, ""),
              ("袁小燕", 10, 12, 1000.0, "孩子学费", 1, "一次扣清"),
              ("高秀英", 11, 15, 300.0, "看病", 1, "")]
    for name, m, day, amount, reason, deduct, note in recent:
        if year == today.year and m > today.month:
            continue
        db.add_loan(ids[name], {
            "date": "%04d-%02d-%02d" % (year, m, day),
            "amount": amount, "reason": reason,
            "deduct_this_month": deduct, "note": note,
        })
        loan_cnt += 1

    # ---------- 补贴 / 扣款 / 手动调整（正负都覆盖） ----------
    adj_cnt = 0
    for i, (name, *_rest) in enumerate(PEOPLE):
        wid = ids[name]
        for m in range(1, 13):
            if year == today.year and m > today.month:
                continue
            if (i + m) % 5 != 0:
                continue
            sub = float(rnd.choice([0, 100, 150, 200])) if (i + m) % 2 == 0 else 0
            ded = float(rnd.choice([0, 0, 30, 50])) if (i + m) % 3 == 0 else 0
            adj = float(rnd.choice([0, 0, 0, -50, 80])) if (i + m) % 4 == 0 else 0
            db.save_adjustment(wid, year, m, sub, ded,
                               rnd.choice(ADJUST_NOTES) if (sub or ded or adj) else "", adj)
            adj_cnt += 1

    # ---------- 结算：一人整年结清、几人结到年中、其余未结 ----------
    # 按主表显示顺序取前几个人，保证一进「年度结算」就能看到已结/未结并存
    settle_cnt = 0
    order = [w["name"] for w in db.get_workers()]
    settle_cut = {"冯玉兰": 12, "刘德发": 8, "吴桂芳": 6, "孙小梅": 3, "曹丽华": 2}
    for name, cut in settle_cut.items():
        if name not in ids:
            continue
        wid = ids[name]
        for m in range(1, cut + 1):
            if year == today.year and m > today.month:
                continue
            s = db.month_summary(year, m, [db.get_worker(wid)]).pop()
            if float(s.get("total") or 0) <= 0:
                continue
            db.save_settlement(wid, year, m, s["total"], "微信" if m % 2 else "现金")
            settle_cnt += 1

    # ---------- 年度额度手调（包年、冲抵） ----------
    db.set_year_total(ids["张建国"], year, 38000.0, "跟老板谈好的包年数")
    db.set_year_total(ids["刘德发"], year, 42000.0, "班组长包年，含带班费")

    return {"workers": len(PEOPLE), "attendance": att_cnt, "loans": loan_cnt,
            "adjustments": adj_cnt, "settlements": settle_cnt,
            "statuses": len(db.status_map())}


def _wipe(db):
    """清空业务表：新建库时 Database 会先塞 3 个自带的演示员工，这里要抹掉，
    否则会跟下面这 14 个人重名。"""
    for t in ("attendance", "loans", "salary_adjustments", "settlements",
              "year_totals", "backups", "workers"):
        try:
            db._exec("DELETE FROM %s" % t)
        except Exception:
            pass
    try:
        db._exec("DELETE FROM settings WHERE key IN ('status_json','password')")
    except Exception:
        pass
    db.conn.commit()


def build(path, year=2026):
    if os.path.exists(path):
        os.remove(path)
    db = db_mod.Database(path)
    _wipe(db)
    info = seed(db, year)
    db.close()
    return info


if __name__ == "__main__":
    y = int(sys.argv[1]) if len(sys.argv) > 1 else date.today().year
    out = os.path.join(ROOT, "demo_data", "attendance.db")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    info = build(out, y)
    print("演示库已生成：%s" % out)
    print("  " + " / ".join("%s %s" % (k, v) for k, v in info.items()))
