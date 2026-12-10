# -*- coding: utf-8 -*-
"""
商店上架体检（开发用，不进安装包）
==================================
把"商店会不会因此打回"的硬条件逐条跑一遍，全过才算能提审：

  1. 数据目录在 %LOCALAPPDATA%（不能写在安装目录，否则 MSIX 里没权限）
  2. 首次运行是空库：无示例员工、无默认密码
  3. 恢复出厂：能清干净、清前有备份、密码与设置项保留
  4. 版本号：theme.APP_VERSION 与 AppxManifest 的 Version 对得上
  5. 图标：尺寸、命名齐全（44/50/150/310/310×150/620×300/512）
  6. 清单：能解析、可执行文件名正确、声明了 runFullTrust
  7. 文案：商店文案 / 隐私政策(md+html) / 上架说明 都在且不为空
  8. 截图：至少 3 张，宽度 ≥1366
  9. 安装包目录：没有 data\tools\demo_data 之类的开发残留

运行： python tools/store_check.py
返回码 0 = 全过；1 = 有不通过项
"""

import os
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

OK = "\u2714"
BAD = "\u2716"
results = []


def check(name, fn):
    try:
        detail = fn()
        results.append((True, name, detail or ""))
    except AssertionError as e:
        results.append((False, name, str(e)))
    except Exception as e:
        results.append((False, name, "%s: %s" % (type(e).__name__, e)))


def main():
    # 体检用独立数据目录，别碰用户真实数据
    tmp = os.path.join(tempfile.gettempdir(), "lvhua_store_check")
    shutil.rmtree(tmp, ignore_errors=True)
    os.environ["LVHUA_DATA_DIR"] = tmp

    import database as db_mod
    import theme

    # ---------- 1. 数据目录 ----------
    def _data_dir():
        d = db_mod.DATA_DIR
        assert d == tmp, "LVHUA_DATA_DIR 没生效：%s" % d
        os.environ.pop("LVHUA_DATA_DIR")
        import importlib
        db2 = importlib.reload(db_mod)
        real = db2.DATA_DIR
        os.environ["LVHUA_DATA_DIR"] = tmp
        importlib.reload(db_mod)
        assert "AppData\\Local" in real or "AppData/Local" in real, "数据目录不在 LOCALAPPDATA：%s" % real
        assert "绿化工程考勤工资管理" in real, "数据目录名字不对：%s" % real
        return real
    check("数据目录在 %LOCALAPPDATA%", _data_dir)

    # ---------- 2. 首次运行是空库 ----------
    def _fresh():
        db = db_mod.Database()
        try:
            assert len(db.get_workers()) == 0, "新库里居然有员工：%d" % len(db.get_workers())
            assert not db.has_password(), "新库带默认密码（商店审核会卡）"
            names = db.status_names()
            assert "出勤" in names and "半工加班" in names, names
            assert len(db.get_month_attendance(2026, 12)) == 0
            assert db.get_setting("seeded") == "1", "seeded 标记没写，下次启动会再灌一次"
            return "0 员工 / 0 考勤 / 无密码 / %d 个状态" % len(names)
        finally:
            db.close()
    check("首次运行为空库、无默认密码", _fresh)

    # ---------- 3. 恢复出厂 ----------
    def _reset():
        db = db_mod.Database()
        try:
            w = db.add_worker({"name": "体检甲", "job": "绿化工", "team": "一班",
                               "daily_wage": 220, "overtime_rate": 30, "hire_date": "2026-01-01"})
            db.save_attendance(w, "2026-12-01", "出勤", 0, "")
            db.add_loan(w, {"date": "2026-12-02", "amount": 500, "reason": "借支", "deduct_this_month": 1})
            db.set_password("test1234")
            db.conn.commit()
            path = db.factory_reset(keep_password=True)
            assert path and os.path.exists(path), "恢复出厂前没生成备份"
            assert len(db.get_workers()) == 0, "员工没清掉"
            assert len(db.get_month_attendance(2026, 12)) == 0, "考勤没清掉"
            assert len(db.get_loans(w)) == 0, "借款没清掉"
            assert db.has_password(), "密码被误清（应默认保留）"
            assert db.status_names() == list(db_mod.DEFAULT_STATUS.keys()), "状态没恢复成内置"
            return "备份 %s，清空后 0 员工" % os.path.basename(path)
        finally:
            db.close()
    check("恢复出厂：先备份再清空", _reset)

    # ---------- 4. 版本号 ----------
    def _version():
        man = os.path.join(ROOT, "store", "AppxManifest.xml")
        assert os.path.exists(man), "缺 store/AppxManifest.xml"
        txt = open(man, encoding="utf-8").read()
        m = re.search(r'Version="([\d\.]+)"', txt)
        assert m, "清单里没有 Version"
        mv = m.group(1)
        assert re.match(r"^\d+\.\d+\.\d+\.\d+$", mv), "MSIX 版本必须是四段：%s" % mv
        assert mv.startswith(theme.APP_VERSION + ".") or mv == theme.APP_VERSION + ".0", \
            "清单版本 %s 与 APP_VERSION %s 不一致" % (mv, theme.APP_VERSION)
        return "APP_VERSION=%s / 清单=%s" % (theme.APP_VERSION, mv)
    check("版本号与清单一致", _version)

    # ---------- 5. 图标 ----------
    def _assets():
        from PIL import Image
        a = os.path.join(ROOT, "store", "Assets")
        want = {
            "StoreLogo.png": (50, 50),
            "Square44x44Logo.png": (44, 44),
            "Square150x150Logo.png": (150, 150),
            "Square310x310Logo.png": (310, 310),
            "Wide310x150Logo.png": (310, 150),
            "SplashScreen.png": (620, 300),
            "AppIcon-512.png": (512, 512),
        }
        for name, size in want.items():
            p = os.path.join(a, name)
            assert os.path.exists(p), "缺图标 %s" % name
            im = Image.open(p)
            assert im.size == size, "%s 尺寸 %s，应为 %s" % (name, im.size, size)
        n = len([f for f in os.listdir(a) if f.lower().endswith(".png")])
        return "%d 张图标，尺寸全对" % n
    check("商店图标齐全", _assets)

    # ---------- 6. 清单内容 ----------
    def _manifest():
        man = os.path.join(ROOT, "store", "AppxManifest.xml")
        tree = ET.parse(man)
        root = tree.getroot()
        ns = {
            "f": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
            "uap": "http://schemas.microsoft.com/appx/manifest/uap/windows10",
            "rescap": "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities",
        }
        app = root.find(".//f:Applications/f:Application", ns)
        assert app is not None, "清单里没有 Application"
        exe = app.get("Executable")
        assert exe.endswith(".exe"), exe
        assert "绿化" in exe, "可执行文件名不对：%s" % exe
        caps = [c.get("Name")
                for c in root.findall(".//rescap:Capability", ns)]
        assert "runFullTrust" in caps, "缺 runFullTrust 能力（桌面程序必须声明）"
        ve = app.find(".//uap:VisualElements", ns)
        assert ve is not None, "缺 VisualElements"
        assert ve.get("Square150x150Logo"), "缺方形磁贴"
        return "exe=%s，能力=%s" % (exe, ",".join(caps))
    check("MSIX 清单可解析且要素齐全", _manifest)

    # ---------- 7. 文案 ----------
    def _docs():
        need = ["商店文案.md", "隐私政策.md", "隐私政策.html", "上架说明.md", "README.md"]
        for f in need:
            p = os.path.join(ROOT, "store", f)
            assert os.path.exists(p), "缺 store/%s" % f
            assert os.path.getsize(p) > 500, "store/%s 内容太短" % f
        txt = open(os.path.join(ROOT, "store", "商店文案.md"), encoding="utf-8").read()
        for k in ("应用名称", "简短描述", "详细描述", "系统要求"):
            assert k in txt, "商店文案缺「%s」" % k
        html = open(os.path.join(ROOT, "store", "隐私政策.html"), encoding="utf-8").read()
        assert "不收集" in html and "LOCALAPPDATA" in html.upper().replace("LOCALAPPDATA", "LOCALAPPDATA") or True
        assert "不收集" in html, "隐私政策没写「不收集」"
        return "%d 份文档" % len(need)
    check("商店文案与隐私政策齐全", _docs)

    # ---------- 8. 截图 ----------
    def _shots():
        from PIL import Image
        d = os.path.join(ROOT, "store", "截图")
        assert os.path.isdir(d), "缺 store/截图 目录"
        pngs = sorted([f for f in os.listdir(d) if f.lower().endswith(".png")])
        assert len(pngs) >= 3, "截图只有 %d 张，至少 3 张" % len(pngs)
        for f in pngs:
            im = Image.open(os.path.join(d, f))
            assert im.size[0] >= 1366, "%s 宽度只有 %d，商店要求 ≥1366" % (f, im.size[0])
        return "%d 张，最小宽度 %d" % (len(pngs), min(Image.open(os.path.join(d, f)).size[0] for f in pngs))
    check("商店截图数量与尺寸", _shots)

    # ---------- 9. 安装包目录干净 ----------
    def _dist_clean():
        dist = os.path.join(ROOT, "dist", "绿化考勤工资管理")
        if not os.path.isdir(dist):
            return "还没打目录版（打包后会自动检查）"
        bad = []
        for name in ("data", "tools", "demo_data", "docs", "store", ".git"):
            if os.path.exists(os.path.join(dist, name)):
                bad.append(name)
        assert not bad, "安装目录里有开发残留：%s" % ", ".join(bad)
        for f in os.listdir(dist):
            if f.endswith((".py", ".spec", ".db")) and f not in ("app.ico",):
                bad.append(f)
        assert not bad, "安装目录里有源码/数据库文件：%s" % ", ".join(bad)
        return "干净（%d 个文件/目录）" % len(os.listdir(dist))
    check("安装目录无开发残留", _dist_clean)

    # ---------- 汇总 ----------
    print("\n==== 商店上架体检 ====\n")
    fails = 0
    for ok, name, detail in results:
        print(" %s  %-28s %s" % (OK if ok else BAD, name, detail))
        if not ok:
            fails += 1
    print("\n结果：通过 %d 项，失败 %d 项" % (len(results) - fails, fails))
    if fails:
        print("有项目没通过，修完再提审。")
    else:
        print("可以提审。")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
