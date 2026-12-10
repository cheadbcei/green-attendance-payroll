# -*- coding: utf-8 -*-
"""
数据库模块
----------
负责：数据目录定位、建库建表、默认设置、以及所有业务表的增删改查。
数据库为单机 SQLite 文件，不联网。
"""

import os
import sys
import json
import shutil
import sqlite3
import hashlib
import calendar
from datetime import datetime

# ------------------------------------------------------------------
# 一、路径处理：优先放在 exe 同目录的 data 文件夹；无权限时放用户目录
# ------------------------------------------------------------------

APP_NAME = "绿化工程考勤工资管理"
DEFAULT_PASSWORD = "admin123"

# 考勤状态默认名称与颜色（高对比度，浅底深字，适合工地强光环境）
# v1.5：原来的「加班」拆成两种 ——
#   班后加班 = 当天上了正常班，之后再加班（算出勤 1 天 + 加班费）
#   仅加班   = 当天没上正常班，只来加班（只算加班费，不算出勤）
DEFAULT_STATUS = {
    "出勤": "#C6EFCE",     # 绿色
    "半天": "#E2F0D9",     # 浅绿
    "班后加班": "#BDD7EE",  # 蓝色
    "半工加班": "#BFE3DC",  # 青绿：干了半个工 + 加班
    "仅加班": "#9DC3E6",    # 深一点的蓝
    "请假": "#FFEB9C",     # 黄色
    "缺勤": "#FFC7CE",     # 红色
    "雨休": "#D9D9D9",     # 灰色
    "未录": "#FFFFFF",     # 白色（等于没有记录）
}


def _base_dir():
    """程序所在目录：打包后为 exe 所在目录，开发时为源码目录。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _writable(path):
    """测试目录是否可写。"""
    try:
        os.makedirs(path, exist_ok=True)
        test_file = os.path.join(path, ".write_test")
        with open(test_file, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(test_file)
        return True
    except Exception:
        return False


def _local_appdata():
    """Windows 每用户可写目录；非 Windows 时退回 home 下的标准位置。"""
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return base
    if os.name == "nt":
        return os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(os.path.expanduser("~"), ".local", "share")


def _migrate_old_data(new_dir):
    """
    老版本把数据放在 exe 旁边的 data\ 里（便携用法）。
    换成商店版的数据目录后，第一次启动把老库整体搬过来，用户无感。
    只在"新目录还没有库、老目录有库"时做一次，绝不覆盖已有数据。
    """
    old_dir = os.path.join(_base_dir(), "data")
    old_db = os.path.join(old_dir, "attendance.db")
    new_db = os.path.join(new_dir, "attendance.db")
    if os.path.exists(new_db) or not os.path.exists(old_db):
        return False
    try:
        os.makedirs(new_dir, exist_ok=True)
        shutil.copytree(old_dir, new_dir, dirs_exist_ok=True)
        return True
    except Exception:
        return False


def get_data_dir():
    """
    返回数据目录（已存在）。

    商店/常规安装都装在 Program Files 这种只读目录里，所以数据一律放
    %LOCALAPPDATA%\绿化工程考勤工资管理\data（每个用户各自一份，不需要管理员权限）。
    便携版可以用环境变量 LVHUA_DATA_DIR 指定到 U 盘。
    """
    override = os.environ.get("LVHUA_DATA_DIR")
    if override:
        os.makedirs(override, exist_ok=True)
        return override
    primary = os.path.join(_local_appdata(), APP_NAME, "data")
    _migrate_old_data(primary)
    if _writable(primary):
        return primary
    # 极端情况（用户目录不可写）：退回 exe 同级，至少能跑起来
    fallback = os.path.join(_base_dir(), "data")
    os.makedirs(fallback, exist_ok=True)
    return fallback


DATA_DIR = get_data_dir()
DB_PATH = os.path.join(DATA_DIR, "attendance.db")
BACKUP_DIR = os.path.join(DATA_DIR, "backups")


def today_str():
    return datetime.now().strftime("%Y-%m-%d")


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def month_str(year, month):
    """统一月份键：2026-12"""
    return "%04d-%02d" % (year, month)


def days_in_month(year, month):
    return calendar.monthrange(year, month)[1]


def parse_date(text):
    """
    把用户可能写的各种日期写法统一成 date：2026-12-01 / 2026/12/1 / 2026.12.1 / 20261201。
    空值或写错返回 None（当作「没填入职日期」，按老规矩全部显示）。
    """
    s = str(text or "").strip()
    if not s:
        return None
    for sep in ("-", "/", "."):
        if sep in s:
            parts = [p for p in s.split(sep) if p.strip()]
            if len(parts) == 3:
                try:
                    return datetime(int(parts[0]), int(parts[1]), int(parts[2])).date()
                except Exception:
                    return None
            return None
    if len(s) == 8 and s.isdigit():
        try:
            return datetime(int(s[:4]), int(s[4:6]), int(s[6:])).date()
        except Exception:
            return None
    return None


def hash_password(password):
    """密码做 SHA256 后保存，不存明文。"""
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------
# 二、数据库操作类
# ------------------------------------------------------------------

class Database:
    """所有数据库读写都通过这个类，保证连接统一、事务可控。"""

    def __init__(self, db_path=None):
        self.db_path = db_path or DB_PATH
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        os.makedirs(BACKUP_DIR, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.init_db()

    # ---------------- 基础 ----------------

    def _exec(self, sql, params=()):
        cur = self.conn.execute(sql, params)
        self.conn.commit()
        return cur

    def _query(self, sql, params=()):
        return self.conn.execute(sql, params).fetchall()

    def _query_one(self, sql, params=()):
        return self.conn.execute(sql, params).fetchone()

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass

    # ---------------- 建表 ----------------

    def init_db(self):
        """第一次运行自动建库建表，并写入默认设置 / 示例数据。"""
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS workers (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                name          TEXT    NOT NULL,
                phone         TEXT    DEFAULT '',
                id_card       TEXT    DEFAULT '',
                job           TEXT    DEFAULT '',
                team          TEXT    DEFAULT '',
                daily_wage    REAL    DEFAULT 0,
                overtime_rate REAL    DEFAULT 0,
                hire_date     TEXT    DEFAULT '',
                leave_date    TEXT    DEFAULT '',
                id_card_front TEXT    DEFAULT '',
                id_card_back  TEXT    DEFAULT '',
                status        TEXT    DEFAULT '在职',
                note          TEXT    DEFAULT '',
                created_at    TEXT    DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS attendance (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                worker_id      INTEGER NOT NULL,
                date           TEXT    NOT NULL,
                status         TEXT    DEFAULT '未录',
                overtime_hours REAL    DEFAULT 0,
                note           TEXT    DEFAULT '',
                UNIQUE (worker_id, date)
            );

            CREATE TABLE IF NOT EXISTS loans (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                worker_id         INTEGER NOT NULL,
                date              TEXT    DEFAULT '',
                amount            REAL    DEFAULT 0,
                reason            TEXT    DEFAULT '',
                deduct_this_month INTEGER DEFAULT 1,
                note              TEXT    DEFAULT '',
                created_at        TEXT    DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS salary_adjustments (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                worker_id INTEGER NOT NULL,
                month     TEXT    NOT NULL,
                subsidy   REAL    DEFAULT 0,
                deduction REAL    DEFAULT 0,
                adjust    REAL    DEFAULT 0,
                note      TEXT    DEFAULT '',
                UNIQUE (worker_id, month)
            );

            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT
            );

            CREATE TABLE IF NOT EXISTS settlements (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                worker_id  INTEGER NOT NULL,
                month      TEXT    NOT NULL,
                amount     REAL    DEFAULT 0,
                note       TEXT    DEFAULT '',
                settled_at TEXT    DEFAULT '',
                UNIQUE (worker_id, month)
            );

            CREATE TABLE IF NOT EXISTS backups (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT,
                file_path  TEXT
            );

            -- v1.5.9：每人每年的「结算额度」可以手调（比如老板一口价），
            -- 有记录就按手调的数算，没有就按考勤算出来的数。
            CREATE TABLE IF NOT EXISTS year_totals (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                worker_id  INTEGER NOT NULL,
                year       INTEGER NOT NULL,
                total      REAL    DEFAULT 0,
                note       TEXT    DEFAULT '',
                updated_at TEXT    DEFAULT '',
                UNIQUE (worker_id, year)
            );

            CREATE INDEX IF NOT EXISTS idx_att_worker_date ON attendance (worker_id, date);
            CREATE INDEX IF NOT EXISTS idx_loans_worker     ON loans (worker_id);

            -- v1.10.0：工价历史。改工价不再覆盖旧值，历史月份仍按当时的价核算。
            CREATE TABLE IF NOT EXISTS wage_history (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                worker_id       INTEGER NOT NULL,
                effective_year  INTEGER NOT NULL,
                effective_month INTEGER NOT NULL,
                daily_wage      REAL    DEFAULT 0,
                overtime_rate   REAL    DEFAULT 0,
                created_at      TEXT    DEFAULT '',
                UNIQUE (worker_id, effective_year, effective_month)
            );

            -- v1.10.0：发放台账。记录"哪天、给了多少、现金还是微信"，
            -- 应发仍是算出来的，实发以这里为准，两者相减就是欠发。
            CREATE TABLE IF NOT EXISTS payments (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                worker_id  INTEGER NOT NULL,
                year       INTEGER NOT NULL,
                month      INTEGER NOT NULL,
                pay_date   TEXT    DEFAULT '',
                amount     REAL    DEFAULT 0,
                method     TEXT    DEFAULT '现金',
                note       TEXT    DEFAULT '',
                created_at TEXT    DEFAULT ''
            );

            CREATE INDEX IF NOT EXISTS idx_wage_worker ON wage_history (worker_id, effective_year, effective_month);
            CREATE INDEX IF NOT EXISTS idx_pay_worker  ON payments (worker_id, year, month);
            """
        )
        self.conn.commit()

        # 默认设置
        defaults = {
            # 商店版：默认不设密码（打开即用），要锁就在「设置」里设一个
            "password": "",
            "status_json": json.dumps(DEFAULT_STATUS, ensure_ascii=False),
            "default_overtime_rate": "30",
            "seeded": "0",
        }
        for k, v in defaults.items():
            if self.get_setting(k) is None:
                self.set_setting(k, v)

        # 商店版：首次运行是空库（不再塞示例员工），界面里给引导提示
        if self.get_setting("seeded") != "1":
            self.set_setting("seeded", "1")

        # 主题升级（v1.2 换了整套配色）：把内置状态的颜色换成新版，
        # 自定义状态、用户改过的名称一律保留，不影响任何考勤数据。
        if self.get_setting("theme_version") != "2":
            self._migrate_theme_colors()
            self.set_setting("theme_version", "2")

        # 状态升级（v1.5）：把老的「加班」拆成「班后加班 / 仅加班」
        if self.get_setting("status_version") != "2":
            self._migrate_split_overtime()
            self.set_setting("status_version", "2")

        # 工价历史（v1.10）：老库第一次升级时，用当前工价补一条 2000-01 的底账，
        # 这样历史月份的工资不会因为以后调价而变。
        self._migrate_wage_history()

        # 工资调整表补一列「手动调整金额」（v1.5）：可正可负，直接加在应发上。
        # 老库用 ALTER TABLE 补列，历史数据不受影响。
        self._ensure_adjust_column()

        # v1.5.8：员工表补一列「离职日期」，离职改成在考勤表里点某天标记，
        # 不再在员工资料里选「在职 / 离职」。老库里 status='离职' 的人自动迁移。
        self._ensure_leave_column()

        # v1.6.0：员工表补两列「身份证照片（正面 / 反面）」，存文件名，图片放在 data/idcards/
        self._ensure_idcard_columns()

        # v1.5：登录密码先清空（用户要求"暂时为空"，直接点登录就能进）。
        # 只做一次，之后在「设置」里重新设了密码也不会被再清掉。
        if self.get_setting("no_password") != "1":
            self.set_setting("password", "")
            self.set_setting("no_password", "1")

    def _ensure_adjust_column(self):
        try:
            cols = [r["name"] for r in self._query("PRAGMA table_info(salary_adjustments)")]
            if cols and "adjust" not in cols:
                self._exec("ALTER TABLE salary_adjustments ADD COLUMN adjust REAL DEFAULT 0")
        except Exception:
            pass

    def _ensure_leave_column(self):
        """
        补 workers.leave_date（离职日期）列，并把老库里 status='离职' 的人迁过来：
        离职日取他最后一条考勤记录的日期，没有记录就取今天；status 复位成「在职」。
        这样界面上只剩一套「离职」逻辑，不会出现两处说法不一致。
        """
        try:
            cols = [r["name"] for r in self._query("PRAGMA table_info(workers)")]
            if cols and "leave_date" not in cols:
                self._exec("ALTER TABLE workers ADD COLUMN leave_date TEXT DEFAULT ''")
        except Exception:
            pass
        if self.get_setting("leave_version") == "1":
            return
        try:
            for w in self._query("SELECT * FROM workers WHERE status='离职'"):
                last = self._query_one(
                    "SELECT MAX(date) AS d FROM attendance WHERE worker_id=?", (w["id"],))
                leave = (last["d"] if last and last["d"] else today_str())
                self._exec("UPDATE workers SET leave_date=?, status='在职' WHERE id=?",
                           (leave, w["id"]))
        except Exception:
            pass
        self.set_setting("leave_version", "1")

    def _migrate_split_overtime(self):
        """
        老的「加班」只算小时、不算出勤，所以历史记录统一归到「仅加班」，
        这样已经算过的工资一个数都不会变；以后想记"上班 + 加班"就用「班后加班」。
        """
        try:
            current = self.status_map()
            new = {}
            touched = False
            for name, color in current.items():
                if name == "加班":
                    new["班后加班"] = DEFAULT_STATUS["班后加班"]
                    new["仅加班"] = DEFAULT_STATUS["仅加班"]
                    touched = True
                else:
                    new[name] = color
            for name in ("班后加班", "仅加班"):
                if name not in new:
                    new[name] = DEFAULT_STATUS[name]
                    touched = True
            if touched:
                self.set_setting("status_json", json.dumps(new, ensure_ascii=False))
                self._exec("UPDATE attendance SET status='仅加班' WHERE status='加班'")
        except Exception:
            pass

    def _migrate_theme_colors(self):
        try:
            current = self.status_map()
            changed = False
            for name in list(current.keys()):
                if name in DEFAULT_STATUS and current[name] != DEFAULT_STATUS[name]:
                    current[name] = DEFAULT_STATUS[name]
                    changed = True
            # v1.8.12：老库里没有「半工加班」，补上（用户自己加的状态不动）
            if "半工加班" not in current:
                current["半工加班"] = DEFAULT_STATUS["半工加班"]
                changed = True
            if changed:
                self.set_setting("status_json", json.dumps(current, ensure_ascii=False))
        except Exception:
            pass

    # ---------------- 工价历史（v1.10.0） ----------------
    def _migrate_wage_history(self):
        """给还没有工价记录的老员工补一条起始记录（2000-01），不改变任何历史金额。"""
        try:
            rows = self._query(
                """SELECT w.id, w.daily_wage, w.overtime_rate FROM workers w
                   WHERE NOT EXISTS (SELECT 1 FROM wage_history h WHERE h.worker_id = w.id)""")
            for r in rows:
                self._exec(
                    """INSERT OR IGNORE INTO wage_history
                       (worker_id, effective_year, effective_month, daily_wage, overtime_rate, created_at)
                       VALUES (?,?,?,?,?,?)""",
                    (r["id"], 2000, 1, float(r["daily_wage"] or 0),
                     float(r["overtime_rate"] or 0), now_str()))
            if rows:
                self.conn.commit()
        except Exception:
            pass

    def set_wage(self, worker_id, year, month, daily_wage, overtime_rate=None):
        """
        写入某个月起生效的工价（改价不覆盖历史）。
        同时把 workers 表里的当前工价更新成"最新一条"，列表和资料页显示的就是现价。
        """
        if overtime_rate is None:
            w = self.get_worker(worker_id) or {}
            overtime_rate = float(w.get("overtime_rate") or 0)
        self._exec(
            """INSERT INTO wage_history
               (worker_id, effective_year, effective_month, daily_wage, overtime_rate, created_at)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(worker_id, effective_year, effective_month)
               DO UPDATE SET daily_wage=excluded.daily_wage, overtime_rate=excluded.overtime_rate""",
            (worker_id, int(year), int(month), float(daily_wage or 0),
             float(overtime_rate or 0), now_str()))
        latest = self._query_one(
            """SELECT daily_wage, overtime_rate FROM wage_history
               WHERE worker_id=? ORDER BY effective_year DESC, effective_month DESC LIMIT 1""",
            (worker_id,))
        if latest:
            self._exec("UPDATE workers SET daily_wage=?, overtime_rate=? WHERE id=?",
                       (float(latest["daily_wage"] or 0), float(latest["overtime_rate"] or 0),
                        worker_id))
        self.conn.commit()

    def wage_at(self, worker, year, month):
        """
        取某个月适用的工价：找生效年月 ≤ 目标月份里最新的一条；
        都没有（比如刚建的员工还没写历史）就退回 workers 表上的当前工价。
        """
        wid = worker["id"] if isinstance(worker, dict) else worker
        row = self._query_one(
            """SELECT daily_wage, overtime_rate FROM wage_history
               WHERE worker_id=? AND (effective_year*100+effective_month) <= ?
               ORDER BY effective_year DESC, effective_month DESC LIMIT 1""",
            (wid, int(year) * 100 + int(month)))
        if row:
            return float(row["daily_wage"] or 0), float(row["overtime_rate"] or 0)
        if isinstance(worker, dict):
            return float(worker.get("daily_wage") or 0), float(worker.get("overtime_rate") or 0)
        w = self.get_worker(wid) or {}
        return float(w.get("daily_wage") or 0), float(w.get("overtime_rate") or 0)

    def wage_history(self, worker_id):
        return self._query(
            """SELECT * FROM wage_history WHERE worker_id=?
               ORDER BY effective_year DESC, effective_month DESC""", (worker_id,))

    def _seed_demo(self):
        demo = [
            ("张建国", "13800001111", "320100199001011234", "绿化工", "一班", 220, 30, "2024-03-01", "在职", "负责东区绿化养护"),
            ("李秀兰", "13800002222", "320100199202022345", "绿化工", "一班", 200, 28, "2024-05-12", "在职", ""),
            ("王有才", "13800003333", "320100198805053456", "修剪工", "二班", 260, 35, "2023-09-20", "在职", "会开三轮车"),
        ]
        for d in demo:
            self.add_worker({
                "name": d[0], "phone": d[1], "id_card": d[2], "job": d[3], "team": d[4],
                "daily_wage": d[5], "overtime_rate": d[6], "hire_date": d[7],
                "status": d[8], "note": d[9],
            })

    # ---------------- 设置项 ----------------

    def get_setting(self, key, default=None):
        row = self._query_one("SELECT value FROM settings WHERE key=?", (key,))
        return row["value"] if row else default

    def set_setting(self, key, value):
        self._exec(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )

    def verify_password(self, password):
        """密码为空（settings.password 置空）时视为“暂不设密码”，任何输入都放行。"""
        stored = self.get_setting("password") or ""
        if stored == "":
            return True
        return stored == hash_password(password)

    def has_password(self):
        return bool(self.get_setting("password"))

    def set_password(self, password):
        """传空字符串 = 关闭密码（登录页直接点登录即可）。"""
        self.set_setting("password", hash_password(password) if password else "")

    def status_map(self):
        """返回 {状态名: 颜色}，顺序按保存顺序。"""
        raw = self.get_setting("status_json")
        try:
            data = json.loads(raw) if raw else dict(DEFAULT_STATUS)
        except Exception:
            data = dict(DEFAULT_STATUS)
        if not isinstance(data, dict) or not data:
            data = dict(DEFAULT_STATUS)
        # 保证「未录」一定存在
        data.setdefault("未录", "#FFFFFF")
        return data

    def save_status_map(self, mapping, old_map=None):
        """
        保存状态字典；若状态被改名，同步更新已有考勤记录里的状态值。
        """
        if old_map:
            for old_name, new_name in old_map.items():
                if old_name != new_name:
                    self._exec("UPDATE attendance SET status=? WHERE status=?", (new_name, old_name))
        self.set_setting("status_json", json.dumps(mapping, ensure_ascii=False))

    def status_names(self):
        return list(self.status_map().keys())

    def status_color(self, name):
        return self.status_map().get(name, "#FFFFFF")

    def default_overtime_rate(self):
        try:
            return float(self.get_setting("default_overtime_rate", "30") or 30)
        except Exception:
            return 30.0

    # ---------------- 工人（workers） ----------------

    def get_workers(self, keyword="", team=""):
        sql = "SELECT * FROM workers WHERE 1=1"
        params = []
        if keyword:
            sql += " AND (name LIKE ? OR job LIKE ? OR team LIKE ? OR phone LIKE ?)"
            like = "%%%s%%" % keyword
            params += [like, like, like, like]
        if team and team != "全部":
            sql += " AND team = ?"
            params.append(team)
        sql += " ORDER BY team, name"
        return [dict(r) for r in self._query(sql, tuple(params))]

    def get_worker(self, worker_id):
        row = self._query_one("SELECT * FROM workers WHERE id=?", (worker_id,))
        return dict(row) if row else None

    def add_worker(self, data):
        cur = self._exec(
            """INSERT INTO workers
               (name, phone, id_card, job, team, daily_wage, overtime_rate,
                hire_date, leave_date, status, note, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                data.get("name", ""), data.get("phone", ""), data.get("id_card", ""),
                data.get("job", ""), data.get("team", ""),
                float(data.get("daily_wage") or 0), float(data.get("overtime_rate") or 0),
                data.get("hire_date", ""), data.get("leave_date", ""),
                data.get("status", "在职"), data.get("note", ""), now_str(),
            ),
        )
        wid = cur.lastrowid
        # v1.10：新员工建档时写一条工价底账，从入职月（没填就 2000-01）开始生效
        try:
            hire = data.get("hire_date", "") or ""
            y, m = (2000, 1)
            if len(hire) >= 7:
                y, m = int(hire[:4]), int(hire[5:7])
            self.set_wage(wid, y, m, float(data.get("daily_wage") or 0),
                          float(data.get("overtime_rate") or 0))
        except Exception:
            pass
        return wid

    def update_worker(self, worker_id, data, wage_from=None):
        """
        更新员工资料。
        v1.10：如果日工资/加班单价变了，并给了 wage_from=(年,月)，
        就写一条"从该月起生效"的工价记录，历史月份不受影响。
        """
        old = self.get_worker(worker_id) or {}
        new_wage = float(data.get("daily_wage") or 0)
        new_ot = float(data.get("overtime_rate") or 0)
        self._exec(
            """UPDATE workers SET name=?, phone=?, id_card=?, job=?, team=?,
               daily_wage=?, overtime_rate=?, hire_date=?, leave_date=?, status=?, note=?
               WHERE id=?""",
            (
                data.get("name", ""), data.get("phone", ""), data.get("id_card", ""),
                data.get("job", ""), data.get("team", ""),
                new_wage, new_ot,
                data.get("hire_date", ""), data.get("leave_date", ""),
                data.get("status", "在职"), data.get("note", ""), worker_id,
            ),
        )
        # 工价变了：只写"从某月生效"的新记录，历史月份照旧
        try:
            wage_changed = (abs(new_wage - float(old.get("daily_wage") or 0)) > 1e-9 or
                            abs(new_ot - float(old.get("overtime_rate") or 0)) > 1e-9)
            if wage_changed and wage_from:
                self.set_wage(worker_id, wage_from[0], wage_from[1], new_wage, new_ot)
            elif wage_changed:
                # 没指定生效月（比如导入、批量改），按当月生效，避免改历史
                today = datetime.now()
                self.set_wage(worker_id, today.year, today.month, new_wage, new_ot)
        except Exception:
            pass

    def delete_worker(self, worker_id):
        """删除工人同时清理其考勤、借款、工资调整、发放与工价记录（调用方需二次确认）。"""
        self.clear_idcards(worker_id)
        self._exec("DELETE FROM attendance WHERE worker_id=?", (worker_id,))
        self._exec("DELETE FROM loans WHERE worker_id=?", (worker_id,))
        self._exec("DELETE FROM salary_adjustments WHERE worker_id=?", (worker_id,))
        self._exec("DELETE FROM payments WHERE worker_id=?", (worker_id,))
        self._exec("DELETE FROM wage_history WHERE worker_id=?", (worker_id,))
        self._exec("DELETE FROM workers WHERE id=?", (worker_id,))

    def get_teams(self):
        rows = self._query("SELECT DISTINCT team FROM workers WHERE team <> '' ORDER BY team")
        return [r["team"] for r in rows]

    # ---------------- 在职筛选（v1.5.7） ----------------

    def hire_day_in_month(self, worker, year, month):
        """
        入职日期落在本月的话，返回入职那天（1-31）；本月之前就入职 / 没填入职日期返回 None。
        用来把「入职前的日子」在表里留空、不给记考勤。
        """
        hire = parse_date(worker.get("hire_date"))
        if hire is None:
            return None
        if (hire.year, hire.month) == (year, month):
            return hire.day
        return None

    def workers_for_month(self, year, month, workers=None):
        """
        只返回这个月「在职过」的人：
          - 入职日期晚于本月月末的，整行不出现；
          - 离职日期早于本月 1 号的，整行也不出现（v1.5.8）。
        没填入职 / 离职日期的一律当作一直在职（兼容老数据）。
        """
        if workers is None:
            workers = self.get_workers()
        start = datetime(year, month, 1).date()
        end = datetime(year, month, days_in_month(year, month)).date()
        out = []
        for w in workers:
            hire = parse_date(w.get("hire_date"))
            if hire is not None and hire > end:
                continue
            leave = parse_date(w.get("leave_date"))
            if leave is not None and leave < start:
                continue
            out.append(w)
        return out

    def leave_date_of(self, worker):
        """员工的离职日期（date 或 None）。"""
        return parse_date(worker.get("leave_date"))

    def leave_day_in_month(self, worker, year, month):
        """离职日期落在本月的话返回那一天（1-31），否则 None。"""
        leave = self.leave_date_of(worker)
        if leave is None:
            return None
        if (leave.year, leave.month) == (year, month):
            return leave.day
        return None

    def set_leave_date(self, worker_id, date_str):
        """标记某员工从某天起不在职（空字符串表示取消离职）。"""
        self._exec("UPDATE workers SET leave_date=? WHERE id=?", (date_str or "", worker_id))

    def clear_leave_date(self, worker_id):
        self._exec("UPDATE workers SET leave_date='' WHERE id=?", (worker_id,))

    # ---------------- 结算（settlements，v1.5.7） ----------------

    def settlement_map(self, year):
        """返回 {(worker_id, month): {...}}，只取这一年。"""
        prefix = "%04d-" % year
        rows = self._query("SELECT * FROM settlements WHERE month LIKE ?", (prefix + "%",))
        result = {}
        for r in rows:
            try:
                m = int(r["month"][-2:])
            except Exception:
                continue
            result[(r["worker_id"], m)] = dict(r)
        return result

    def save_settlement(self, worker_id, year, month, amount, note=""):
        """标记某员工某月已结算：金额按当时的应发记下来，之后再改考勤也不影响已结数。"""
        self._exec(
            """INSERT INTO settlements (worker_id, month, amount, note, settled_at)
               VALUES (?,?,?,?,?)
               ON CONFLICT(worker_id, month) DO UPDATE SET
                   amount=excluded.amount,
                   note=excluded.note,
                   settled_at=excluded.settled_at""",
            (worker_id, month_str(year, month), float(amount or 0), note or "", now_str()),
        )

    def delete_settlement(self, worker_id, year, month):
        self._exec("DELETE FROM settlements WHERE worker_id=? AND month=?",
                   (worker_id, month_str(year, month)))

    # ---------------- 年度结算额度手调（year_totals，v1.5.9） ----------------

    def get_year_total(self, worker_id, year):
        """返回这个人这一年的手调额度记录（dict），没调过就是 None。"""
        row = self._query_one(
            "SELECT * FROM year_totals WHERE worker_id=? AND year=?", (worker_id, year))
        return dict(row) if row else None

    def year_total_map(self, year):
        """{worker_id: dict}，一次取出这一年所有手调额度。"""
        rows = self._query("SELECT * FROM year_totals WHERE year=?", (year,))
        return {r["worker_id"]: dict(r) for r in rows}

    def set_year_total(self, worker_id, year, total, note=""):
        """手调某人某年的结算额度：存绝对值，以后考勤怎么变都按这个数结算。"""
        self._exec(
            """INSERT INTO year_totals (worker_id, year, total, note, updated_at)
               VALUES (?,?,?,?,?)
               ON CONFLICT(worker_id, year) DO UPDATE SET
                   total=excluded.total,
                   note=excluded.note,
                   updated_at=excluded.updated_at""",
            (worker_id, int(year), float(total or 0), note or "", now_str()),
        )

    def clear_year_total(self, worker_id, year):
        """取消手调，回到「按考勤算」。"""
        self._exec("DELETE FROM year_totals WHERE worker_id=? AND year=?", (worker_id, int(year)))

    # ---------------- 身份证照片（v1.6.0） ----------------

    def _ensure_idcard_columns(self):
        """老库补上 id_card_front / id_card_back 两列，历史数据不动。"""
        try:
            cols = [r["name"] for r in self._query("PRAGMA table_info(workers)")]
            if not cols:
                return
            for col in ("id_card_front", "id_card_back"):
                if col not in cols:
                    self._exec("ALTER TABLE workers ADD COLUMN %s TEXT DEFAULT ''" % col)
        except Exception:
            pass

    @staticmethod
    def idcard_dir():
        path = os.path.join(DATA_DIR, "idcards")
        os.makedirs(path, exist_ok=True)
        return path

    def idcard_abs(self, filename):
        """数据库里只存文件名，这里换算成绝对路径（找不到返回空串）。"""
        if not filename:
            return ""
        path = os.path.join(self.idcard_dir(), filename)
        return path if os.path.exists(path) else ""

    def save_idcard(self, worker_id, side, src_path):
        """
        把选中的图片复制进 data/idcards/<工号>_<front|back>.<扩展名>，
        只保存文件名，换电脑搬 data 目录也能一起带走。"""
        import shutil
        side = "back" if side == "back" else "front"
        ext = os.path.splitext(src_path)[1].lower() or ".jpg"
        name = "%d_%s%s" % (int(worker_id), side, ext)
        dest = os.path.join(self.idcard_dir(), name)
        if os.path.abspath(src_path) != os.path.abspath(dest):
            shutil.copyfile(src_path, dest)
        # 换过格式的话，把同一位旧文件删掉，免得 data 目录里堆垃圾
        old = self._query_one(
            "SELECT id_card_%s AS f FROM workers WHERE id=?" % side, (worker_id,))
        if old and old["f"] and old["f"] != name:
            try:
                os.remove(os.path.join(self.idcard_dir(), old["f"]))
            except Exception:
                pass
        self._exec("UPDATE workers SET id_card_%s=? WHERE id=?" % side, (name, worker_id))
        return name

    def remove_idcard(self, worker_id, side):
        side = "back" if side == "back" else "front"
        old = self._query_one(
            "SELECT id_card_%s AS f FROM workers WHERE id=?" % side, (worker_id,))
        if old and old["f"]:
            try:
                os.remove(os.path.join(self.idcard_dir(), old["f"]))
            except Exception:
                pass
        self._exec("UPDATE workers SET id_card_%s='' WHERE id=?" % side, (worker_id,))

    def clear_idcards(self, worker_id):
        """删员工时顺手把他的证件照片删掉。"""
        for side in ("front", "back"):
            self.remove_idcard(worker_id, side)

    def workers_in_year(self, year):
        """这一年里只要在职过的人：年初在职、年中入职、年中离职都算进来。"""
        start = datetime(year, 1, 1).date()
        end = datetime(year, 12, 31).date()
        out = []
        for w in self.get_workers():
            hire = parse_date(w.get("hire_date"))
            if hire is not None and hire > end:
                continue
            leave = self.leave_date_of(w)
            if leave is not None and leave < start:
                continue
            out.append(w)
        return out

    def year_settlement_rows(self, year):
        """
        整年逐月明细（结算页 / 年度导出共用）：
        每人从「入职月（没填入职日期就从 1 月）」到 12 月各一行，
        带出勤、加班、借支、应发，以及是否已经结算。
        """
        rows = []
        smap = self.settlement_map(year)
        for w in self.workers_in_year(year):
            hire = parse_date(w.get("hire_date"))
            start = 1
            if hire is not None:
                if hire.year > year:
                    continue
                if hire.year == year:
                    start = hire.month
            leave = self.leave_date_of(w)
            end = 12
            if leave is not None and leave.year == year:
                end = leave.month
            for m in range(start, end + 1):
                s = self.month_summary(year, m, [w])[0]
                st = smap.get((w["id"], m))
                rows.append({
                    "worker_id": w["id"],
                    "name": w["name"],
                    "team": w.get("team", ""),
                    "hire_date": w.get("hire_date", ""),
                    "month": m,
                    "sum": s,
                    "settle": st,
                    "settled": st is not None,
                })
        return rows

    # ---------------- 考勤（attendance） ----------------

    def get_month_attendance(self, year, month):
        """
        返回 {(worker_id, day): {"status":..,"overtime_hours":..,"note":..}}
        """
        prefix = "%04d-%02d-" % (year, month)
        rows = self._query("SELECT * FROM attendance WHERE date LIKE ?", (prefix + "%",))
        result = {}
        for r in rows:
            try:
                day = int(r["date"][-2:])
            except Exception:
                continue
            result[(r["worker_id"], day)] = {
                "status": r["status"] or "未录",
                "overtime_hours": float(r["overtime_hours"] or 0),
                "note": r["note"] or "",
            }
        return result

    def save_attendance(self, worker_id, date_str, status, overtime_hours=0.0, note=""):
        """保存或更新某工人某天的考勤（同一人同一天只有一条）。"""
        if status in (None, "", "未录"):
            # 「未录」等同于清空该天记录
            self._exec("DELETE FROM attendance WHERE worker_id=? AND date=?", (worker_id, date_str))
            return
        self._exec(
            """INSERT INTO attendance (worker_id, date, status, overtime_hours, note)
               VALUES (?,?,?,?,?)
               ON CONFLICT(worker_id, date) DO UPDATE SET
                   status=excluded.status,
                   overtime_hours=excluded.overtime_hours,
                   note=excluded.note""",
            (worker_id, date_str, status, float(overtime_hours or 0), note or ""),
        )

    def clear_attendance(self, worker_id, date_str):
        self._exec("DELETE FROM attendance WHERE worker_id=? AND date=?", (worker_id, date_str))

    def get_attendance_one(self, worker_id, date_str):
        row = self._query_one(
            "SELECT * FROM attendance WHERE worker_id=? AND date=?", (worker_id, date_str))
        return dict(row) if row else None

    # ---------------- 借款（loans） ----------------

    def get_loans(self, worker_id):
        rows = self._query(
            "SELECT * FROM loans WHERE worker_id=? ORDER BY date DESC, id DESC", (worker_id,))
        return [dict(r) for r in rows]

    def add_loan(self, worker_id, data):
        cur = self._exec(
            """INSERT INTO loans (worker_id, date, amount, reason, deduct_this_month, note, created_at)
               VALUES (?,?,?,?,?,?,?)""",
            (
                worker_id, data.get("date", today_str()), float(data.get("amount") or 0),
                data.get("reason", ""), 1 if data.get("deduct_this_month") else 0,
                data.get("note", ""), now_str(),
            ),
        )
        return cur.lastrowid

    def update_loan(self, loan_id, data):
        self._exec(
            """UPDATE loans SET date=?, amount=?, reason=?, deduct_this_month=?, note=?
               WHERE id=?""",
            (
                data.get("date", ""), float(data.get("amount") or 0), data.get("reason", ""),
                1 if data.get("deduct_this_month") else 0, data.get("note", ""), loan_id,
            ),
        )

    def delete_loan(self, loan_id):
        self._exec("DELETE FROM loans WHERE id=?", (loan_id,))

    def month_loan_total(self, worker_id, year, month):
        """本月应扣借款：只统计「本月工资扣除」且日期落在本月的借款。"""
        prefix = "%04d-%02d-" % (year, month)
        row = self._query_one(
            """SELECT COALESCE(SUM(amount), 0) AS s FROM loans
               WHERE worker_id=? AND deduct_this_month=1 AND date LIKE ?""",
            (worker_id, prefix + "%"),
        )
        return float(row["s"] or 0)

    # ---------------- 工资调整（salary_adjustments） ----------------

    # ---------------- 发放台账（v1.10.0） ----------------
    def add_payment(self, worker_id, year, month, pay_date, amount, method="现金", note=""):
        """登记一笔实际发放。amount 为本次给的金额，可一天给多次。"""
        cur = self._exec(
            """INSERT INTO payments (worker_id, year, month, pay_date, amount, method, note, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (worker_id, int(year), int(month), pay_date, float(amount or 0),
             method or "现金", note or "", now_str()))
        self.conn.commit()
        return cur.lastrowid

    def get_payments(self, worker_id, year=None, month=None):
        sql = "SELECT * FROM payments WHERE worker_id=?"
        args = [worker_id]
        if year is not None and month is not None:
            sql += " AND year=? AND month=?"
            args += [int(year), int(month)]
        sql += " ORDER BY pay_date DESC, id DESC"
        return self._query(sql, tuple(args))

    def delete_payment(self, payment_id):
        self._exec("DELETE FROM payments WHERE id=?", (payment_id,))
        self.conn.commit()

    def month_paid_total(self, worker_id, year, month):
        try:
            row = self._query_one(
                "SELECT COALESCE(SUM(amount),0) AS s FROM payments WHERE worker_id=? AND year=? AND month=?",
                (worker_id, int(year), int(month)))
            return float(row["s"] or 0)
        except Exception:
            return 0.0

    def month_paid_map(self, year, month):
        """{worker_id: 已发合计}，工资表一次性取出来用，避免逐行查库。"""
        try:
            rows = self._query(
                "SELECT worker_id, COALESCE(SUM(amount),0) AS s FROM payments WHERE year=? AND month=? GROUP BY worker_id",
                (int(year), int(month)))
            return {r["worker_id"]: float(r["s"] or 0) for r in rows}
        except Exception:
            return {}

    def get_adjustment(self, worker_id, year, month):
        row = self._query_one(
            "SELECT * FROM salary_adjustments WHERE worker_id=? AND month=?",
            (worker_id, month_str(year, month)),
        )
        if not row:
            return {"subsidy": 0.0, "deduction": 0.0, "adjust": 0.0, "note": ""}
        return {"subsidy": float(row["subsidy"] or 0),
                "deduction": float(row["deduction"] or 0),
                "adjust": float(row["adjust"] or 0) if "adjust" in row.keys() else 0.0,
                "note": row["note"] or ""}

    def save_adjustment(self, worker_id, year, month, subsidy, deduction, note="", adjust=0.0):
        """adjust 为「手动调整金额」，可正可负：+50 表示额外补 50，-30 表示再扣 30。"""
        self._exec(
            """INSERT INTO salary_adjustments (worker_id, month, subsidy, deduction, note, adjust)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(worker_id, month) DO UPDATE SET
                   subsidy=excluded.subsidy,
                   deduction=excluded.deduction,
                   note=excluded.note,
                   adjust=excluded.adjust""",
            (worker_id, month_str(year, month), float(subsidy or 0), float(deduction or 0),
             note or "", float(adjust or 0)),
        )

    # ---------------- 工资核算汇总 ----------------

    def month_summary(self, year, month, workers=None):
        """
        计算指定月份每个工人的工资明细。
        规则：
          应发工资 = 出勤天数×日工资 + 半天天数×0.5×日工资
                     + 加班小时×加班单价 + 补贴 - 手动扣款 - 本月借支扣款
        其中「班后加班」按 1 个出勤整天算（同时算加班小时）；
        「仅加班」只算加班小时，不算出勤天数。
        """
        if workers is None:
            workers = self.get_workers()
        att = self.get_month_attendance(year, month)
        result = []
        for w in workers:
            full_days = 0
            half_days = 0
            overtime = 0.0
            leave_cnt = 0
            absent_cnt = 0
            rain_cnt = 0
            ot_after_cnt = 0      # 班后加班（整工 + 加班）
            ot_half_cnt = 0       # 半工加班（半工 + 加班）
            ot_only_cnt = 0       # 仅加班（只来加班）
            hire_day = self.hire_day_in_month(w, year, month)   # 入职当月的入职日
            leave_day = self.leave_day_in_month(w, year, month)  # 离职当月的离职日
            for day in range(1, days_in_month(year, month) + 1):
                if hire_day and day < hire_day:
                    continue      # 入职前的日子：哪怕库里有旧记录也不参与核算
                if leave_day and day >= leave_day:
                    continue      # 离职日当天起就不算了（那天只是标记，不算出勤）
                rec = att.get((w["id"], day))
                if not rec:
                    continue
                status = rec["status"]
                overtime += float(rec["overtime_hours"] or 0)
                if status == "出勤":
                    full_days += 1
                elif status == "半天":
                    half_days += 1
                elif status == "班后加班":
                    full_days += 1
                    ot_after_cnt += 1
                    # 上班 + 加班：出勤天数照算，加班小时另算
                elif status == "半工加班":
                    half_days += 1
                    ot_half_cnt += 1
                    # 半个工 + 加班：算半天工资，小时照算
                elif status in ("仅加班", "加班"):
                    ot_only_cnt += 1
                    # 只加班：只算小时，不算出勤天数
                elif status == "请假":
                    leave_cnt += 1
                elif status == "缺勤":
                    absent_cnt += 1
                elif status == "雨休":
                    rain_cnt += 1

            # v1.10：按「当月生效」的工价核算，之后调价不会改写这个月的工资
            daily_wage, ot_rate = self.wage_at(w, year, month)
            base_pay = full_days * daily_wage + half_days * 0.5 * daily_wage
            ot_pay = overtime * ot_rate
            loan_deduct = self.month_loan_total(w["id"], year, month)
            adj = self.get_adjustment(w["id"], year, month)
            subsidy = adj["subsidy"]
            deduction = adj["deduction"]
            adjust = adj.get("adjust") or 0.0    # 手动调整：可正可负，直接加减到应发
            total = base_pay + ot_pay + subsidy - deduction + adjust - loan_deduct
            paid = self.month_paid_total(w["id"], year, month)   # v1.10：已发放合计

            result.append({
                "worker_id": w["id"],
                "name": w["name"],
                "job": w.get("job", ""),
                "team": w.get("team", ""),
                "daily_wage": daily_wage,
                "ot_rate": ot_rate,
                "full_days": full_days,
                "half_days": half_days,
                "days": full_days + half_days * 0.5,   # 折算出勤天数
                "overtime": overtime,
                "base_pay": base_pay,
                "ot_pay": ot_pay,
                "subsidy": subsidy,
                "deduction": deduction,
                "adjust": adjust,
                "loan_deduct": loan_deduct,
                "total": total,
                "paid": paid,
                "unpaid": round(total - paid, 2),
                "leave_cnt": leave_cnt,
                "absent_cnt": absent_cnt,
                "rain_cnt": rain_cnt,
                "ot_after_cnt": ot_after_cnt,
                "ot_half_cnt": ot_half_cnt,
                "ot_only_cnt": ot_only_cnt,
                "adj_note": adj["note"],
                "note": w.get("note", ""),
            })
        return result

    # ---------------- 备份 / 恢复 ----------------

    # ---------------- 恢复出厂 ----------------
    def factory_reset(self, keep_password=True):
        """
        清空全部业务数据（员工、考勤、借款、补贴扣款、结算、年度手调），
        考勤状态恢复成内置那几档，证件照文件一并删掉。
        动之前先自动备份一份，返回备份文件路径（失败返回 None）。
        登录密码默认保留，用户勾了"连密码一起清"才清。
        """
        backup_path = None
        try:
            backup_path = self.backup()
        except Exception:
            backup_path = None

        tables = ("attendance", "loans", "salary_adjustments",
                  "settlements", "year_totals", "payments", "wage_history",
                  "workers", "backups")
        for t in tables:
            try:
                self.conn.execute("DELETE FROM %s" % t)
            except Exception:
                pass
        try:
            self.conn.execute("DELETE FROM sqlite_sequence")
        except Exception:
            pass
        self.conn.commit()

        # 证件照是文件，不在库里，单独删
        try:
            d = idcard_dir()
            for fn in os.listdir(d):
                fp = os.path.join(d, fn)
                if os.path.isfile(fp):
                    try:
                        os.remove(fp)
                    except Exception:
                        pass
        except Exception:
            pass

        # 状态表恢复内置（用户自己加的状态也清掉，避免残留脏名字）
        try:
            self.save_status_map(dict(DEFAULT_STATUS))
        except Exception:
            pass
        if not keep_password:
            self.set_setting("password", "")
        self.set_setting("seeded", "1")
        return backup_path

    def backup(self):
        """把数据库文件复制到 backups 目录，文件名带时间戳。"""
        os.makedirs(BACKUP_DIR, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        target = os.path.join(BACKUP_DIR, "attendance_%s.db" % stamp)
        # 先提交，保证磁盘文件是最新的
        self.conn.commit()
        shutil.copy2(self.db_path, target)
        self._exec("INSERT INTO backups (created_at, file_path) VALUES (?,?)",
                   (now_str(), target))
        # v1.10：开了云盘备份就顺手复制一份过去（OneDrive / 坚果云 等同步目录）
        try:
            self.sync_cloud(target)
        except Exception:
            pass
        return target

    # ---------------- 云盘备份（v1.10.0） ----------------
    def cloud_dir(self):
        return (self.get_setting("cloud_dir", "") or "").strip()

    def cloud_enabled(self):
        return self.get_setting("cloud_enabled", "0") == "1" and bool(self.cloud_dir())

    def set_cloud(self, enabled, directory=None, keep=None):
        if directory is not None:
            self.set_setting("cloud_dir", directory)
        if keep is not None:
            self.set_setting("cloud_keep", str(int(keep)))
        self.set_setting("cloud_enabled", "1" if enabled else "0")

    def sync_cloud(self, backup_path=None):
        """
        把备份复制到云盘同步目录（只复制已经生成好的 .db，绝不同步正在写的库）。
        复制完按 cloud_keep（默认 60）只留最近的若干份，避免无限增长。
        返回 (是否同步, 目标路径或错误说明)。
        """
        d = self.cloud_dir()
        if not d:
            return False, "还没选云盘文件夹"
        if not os.path.isdir(d):
            return False, "云盘文件夹不存在：%s" % d
        if not backup_path:
            items = self.list_backups()
            if not items:
                return False, "还没有可同步的备份"
            backup_path = items[0]["path"]
        target = os.path.join(d, os.path.basename(backup_path))
        self.conn.commit()
        shutil.copy2(backup_path, target)
        # 超出保留份数的旧文件删掉（只删本软件命名规则的，不动用户别的文件）
        try:
            keep = int(self.get_setting("cloud_keep", "60") or 60)
        except Exception:
            keep = 60
        try:
            files = [os.path.join(d, f) for f in os.listdir(d)
                     if f.startswith("attendance_") and f.lower().endswith(".db")]
            files.sort(key=os.path.getmtime, reverse=True)
            for old in files[keep:]:
                try:
                    os.remove(old)
                except Exception:
                    pass
        except Exception:
            pass
        self.set_setting("cloud_last", now_str())
        return True, target

    def auto_backup(self, hours=20):
        """
        启动时自动备份（一天最多一次）：距上次自动备份超过 hours 小时就备份一份。
        关掉云盘也不会报错；返回备份路径或 None。
        """
        if self.get_setting("auto_backup", "1") != "1":
            return None
        try:
            last = self.get_setting("auto_backup_at", "") or ""
            if last:
                last_dt = datetime.strptime(last, "%Y-%m-%d %H:%M:%S")
                if (datetime.now() - last_dt).total_seconds() < hours * 3600:
                    return None
        except Exception:
            pass
        path = self.backup()
        self.set_setting("auto_backup_at", now_str())
        return path

    def list_backups(self):
        """列出 backups 目录下的备份文件（含手工放入的）。"""
        os.makedirs(BACKUP_DIR, exist_ok=True)
        files = []
        for name in os.listdir(BACKUP_DIR):
            if name.lower().endswith(".db"):
                p = os.path.join(BACKUP_DIR, name)
                files.append({"path": p, "name": name, "mtime": os.path.getmtime(p)})
        files.sort(key=lambda x: x["mtime"], reverse=True)
        return files

    def restore(self, backup_file):
        """用备份文件覆盖当前数据库（调用方需二次确认），返回是否成功。"""
        if not os.path.exists(backup_file):
            raise FileNotFoundError(backup_file)
        self.conn.commit()
        # 覆盖前先把当前库另存一份，避免恢复错了没救
        safety = os.path.join(BACKUP_DIR, "before_restore_%s.db" % datetime.now().strftime("%Y%m%d_%H%M%S"))
        shutil.copy2(self.db_path, safety)
        self.conn.close()
        shutil.copy2(backup_file, self.db_path)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.init_db()
        return True
