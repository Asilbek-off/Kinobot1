import sqlite3, threading
from datetime import datetime
import config

_lock = threading.RLock()
_conn = None
TABLE = {"m": "movies", "s": "series", "e": "episodes"}
COLS = {
    "m": {"code", "title", "poster", "file_id", "vtype", "year", "country", "genre", "description"},
    "s": {"code", "title", "poster", "year", "country", "genre", "description"},
    "e": {"series_id", "number", "title", "file_id", "vtype", "description"},
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(user_id INTEGER PRIMARY KEY, username TEXT, full_name TEXT, joined_at TEXT, last_seen TEXT);
CREATE TABLE IF NOT EXISTS admins(user_id INTEGER PRIMARY KEY, is_main INTEGER DEFAULT 0, added_at TEXT);
CREATE TABLE IF NOT EXISTS movies(id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE NOT NULL, title TEXT NOT NULL,
  poster TEXT DEFAULT '', file_id TEXT NOT NULL, vtype TEXT DEFAULT 'video', year TEXT DEFAULT '', country TEXT DEFAULT '',
  genre TEXT DEFAULT '', description TEXT DEFAULT '', created_at TEXT);
CREATE TABLE IF NOT EXISTS series(id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE NOT NULL, title TEXT NOT NULL,
  poster TEXT DEFAULT '', year TEXT DEFAULT '', country TEXT DEFAULT '', genre TEXT DEFAULT '', description TEXT DEFAULT '', created_at TEXT);
CREATE TABLE IF NOT EXISTS episodes(id INTEGER PRIMARY KEY AUTOINCREMENT, series_id INTEGER NOT NULL REFERENCES series(id) ON DELETE CASCADE,
  number INTEGER NOT NULL, title TEXT DEFAULT '', file_id TEXT NOT NULL, vtype TEXT DEFAULT 'video', description TEXT DEFAULT '',
  created_at TEXT, UNIQUE(series_id, number));
CREATE TABLE IF NOT EXISTS views(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, kind TEXT, item_id INTEGER, series_id INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS channel_posts(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, item_id INTEGER, channel_id TEXT, message_id INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX IF NOT EXISTS idx_views_item ON views(kind, item_id);
CREATE INDEX IF NOT EXISTS idx_ep_series ON episodes(series_id, number);
"""


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today():
    return datetime.now().strftime("%Y-%m-%d")


def conn():
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA foreign_keys=ON")
        try:
            _conn.execute("PRAGMA journal_mode=WAL")
        except sqlite3.Error:
            pass
        _conn.create_function("pylower", 1, lambda s: s.lower() if isinstance(s, str) else "")
    return _conn


def fetch(sql, args=()):
    with _lock:
        return [dict(r) for r in conn().execute(sql, args).fetchall()]


def one(sql, args=()):
    r = fetch(sql, args)
    return r[0] if r else None


def run(sql, args=()):
    with _lock:
        c = conn()
        cur = c.execute(sql, args)
        c.commit()
        return cur.lastrowid


def scalar(sql, args=()):
    r = one(sql, args)
    return list(r.values())[0] if r else 0


def init_db():
    with _lock:
        conn().executescript(SCHEMA)
        conn().commit()
    ids = config.ADMIN_IDS
    for i, uid in enumerate(ids):
        run("INSERT OR IGNORE INTO admins(user_id,is_main,added_at) VALUES(?,?,?)", (uid, 1 if i == 0 else 0, now()))
    if ids:
        run("UPDATE admins SET is_main=1 WHERE user_id=?", (ids[0],))


# ---------- users / admins / settings ----------
def add_user(uid, username, name):
    run("""INSERT INTO users(user_id,username,full_name,joined_at,last_seen) VALUES(?,?,?,?,?)
           ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, full_name=excluded.full_name, last_seen=excluded.last_seen""",
        (uid, username, name, now(), now()))


def get_user(uid):
    return one("SELECT * FROM users WHERE user_id=?", (uid,))


def all_user_ids():
    return [r["user_id"] for r in fetch("SELECT user_id FROM users")]


def users_page(page, size):
    total = scalar("SELECT COUNT(*) FROM users")
    return fetch("SELECT * FROM users ORDER BY joined_at DESC LIMIT ? OFFSET ?", (size, page * size)), total


def is_admin(uid):
    return one("SELECT 1 FROM admins WHERE user_id=?", (uid,)) is not None


def is_main(uid):
    return one("SELECT 1 FROM admins WHERE user_id=? AND is_main=1", (uid,)) is not None


def list_admins():
    return fetch("SELECT a.*, u.full_name, u.username FROM admins a LEFT JOIN users u ON u.user_id=a.user_id ORDER BY is_main DESC, added_at")


def add_admin(uid):
    run("INSERT OR IGNORE INTO admins(user_id,is_main,added_at) VALUES(?,0,?)", (uid, now()))


def remove_admin(uid):
    if is_main(uid):
        return False
    run("DELETE FROM admins WHERE user_id=? AND is_main=0", (uid,))
    return True


def get_setting(key, default=""):
    r = one("SELECT value FROM settings WHERE key=?", (key,))
    return r["value"] if r else default


def set_setting(key, value):
    run("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


# ---------- content ----------
def get_item(kind, iid):
    return one(f"SELECT * FROM {TABLE[kind]} WHERE id=?", (iid,))


def add_item(kind, data):
    cols = [k for k in data if k in COLS[kind]]
    sql = f"INSERT INTO {TABLE[kind]}({','.join(cols)},created_at) VALUES({','.join('?' * len(cols))},?)"
    return run(sql, [data[c] for c in cols] + [now()])


def update_item(kind, iid, data):
    cols = [k for k in data if k in COLS[kind]]
    if cols:
        run(f"UPDATE {TABLE[kind]} SET {','.join(c + '=?' for c in cols)} WHERE id=?", [data[c] for c in cols] + [iid])


def delete_item(kind, iid):
    if kind == "m":
        run("DELETE FROM views WHERE kind='m' AND item_id=?", (iid,))
    elif kind == "s":
        run("DELETE FROM views WHERE kind='e' AND series_id=?", (iid,))
        run("DELETE FROM episodes WHERE series_id=?", (iid,))
    else:
        run("DELETE FROM views WHERE kind='e' AND item_id=?", (iid,))
    run("DELETE FROM channel_posts WHERE kind=? AND item_id=?", (kind, iid))
    run(f"DELETE FROM {TABLE[kind]} WHERE id=?", (iid,))


def code_taken(code, exclude=None):
    c = code.lower()
    for k in ("m", "s"):
        r = one(f"SELECT id FROM {TABLE[k]} WHERE pylower(code)=?", (c,))
        if r and not (exclude and exclude[0] == k and exclude[1] == r["id"]):
            return True
    return False


def next_code():
    nums = [int(r["code"]) for k in ("m", "s") for r in fetch(f"SELECT code FROM {TABLE[k]}") if r["code"].isdigit()]
    n = max(nums) + 1 if nums else 1
    while code_taken(str(n)):
        n += 1
    return str(n)


def find_code(code):
    c = code.strip().lower()
    for k in ("m", "s"):
        r = one(f"SELECT * FROM {TABLE[k]} WHERE pylower(code)=?", (c,))
        if r:
            return k, r
    return None


def list_items(kind, page, size):
    total = scalar(f"SELECT COUNT(*) FROM {TABLE[kind]}")
    rows = fetch(f"SELECT * FROM {TABLE[kind]} ORDER BY id DESC LIMIT ? OFFSET ?", (size, page * size))
    for r in rows:
        r["k"] = kind
    return rows, total


def all_content(page, size):
    total = scalar("SELECT (SELECT COUNT(*) FROM movies)+(SELECT COUNT(*) FROM series)")
    rows = fetch("""SELECT 'm' AS k,id,code,title,year,created_at FROM movies UNION ALL
                    SELECT 's',id,code,title,year,created_at FROM series
                    ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?""", (size, page * size))
    return rows, total


def search(q, kind=None, limit=20):
    q = q.strip().lower()
    out = []
    for k in ("m", "s"):
        if kind in (None, k):
            for r in fetch(f"SELECT * FROM {TABLE[k]} WHERE pylower(title) LIKE ? OR pylower(code)=? ORDER BY id DESC LIMIT ?",
                           (f"%{q}%", q, limit)):
                r["k"] = k
                out.append(r)
    return out[:limit]


def popular_movies(limit=10):
    return fetch("""SELECT m.*, 'm' AS k, COUNT(v.id) AS vc FROM movies m LEFT JOIN views v ON v.kind='m' AND v.item_id=m.id
                    GROUP BY m.id ORDER BY vc DESC, m.id DESC LIMIT ?""", (limit,))


# ---------- episodes ----------
def count_episodes(sid):
    return scalar("SELECT COUNT(*) FROM episodes WHERE series_id=?", (sid,))


def episodes_page(sid, page, size):
    return fetch("SELECT * FROM episodes WHERE series_id=? ORDER BY number LIMIT ? OFFSET ?", (sid, size, page * size))


def next_episode_number(sid):
    return (scalar("SELECT MAX(number) FROM episodes WHERE series_id=?", (sid,)) or 0) + 1


def episode_number_taken(sid, number, exclude_id=None):
    r = one("SELECT id FROM episodes WHERE series_id=? AND number=?", (sid, number))
    return bool(r and r["id"] != exclude_id)


def episode_rank(sid, number):
    return scalar("SELECT COUNT(*) FROM episodes WHERE series_id=? AND number<?", (sid, number))


def neighbors(sid, number):
    p = one("SELECT id FROM episodes WHERE series_id=? AND number<? ORDER BY number DESC LIMIT 1", (sid, number))
    n = one("SELECT id FROM episodes WHERE series_id=? AND number>? ORDER BY number LIMIT 1", (sid, number))
    return (p["id"] if p else None), (n["id"] if n else None)


# ---------- views / stats ----------
def add_view(uid, kind, item_id, series_id=None):
    run("INSERT INTO views(user_id,kind,item_id,series_id,created_at) VALUES(?,?,?,?,?)", (uid, kind, item_id, series_id, now()))


def item_views(kind, iid):
    if kind == "s":
        return scalar("SELECT COUNT(*) FROM views WHERE kind='e' AND series_id=?", (iid,))
    return scalar("SELECT COUNT(*) FROM views WHERE kind=? AND item_id=?", (kind, iid))


def stats():
    t = today() + "%"
    return {
        "users": scalar("SELECT COUNT(*) FROM users"),
        "new_today": scalar("SELECT COUNT(*) FROM users WHERE joined_at LIKE ?", (t,)),
        "active_today": scalar("SELECT COUNT(*) FROM users WHERE last_seen LIKE ?", (t,)),
        "movies": scalar("SELECT COUNT(*) FROM movies"),
        "series": scalar("SELECT COUNT(*) FROM series"),
        "episodes": scalar("SELECT COUNT(*) FROM episodes"),
        "views": scalar("SELECT COUNT(*) FROM views"),
        "views_today": scalar("SELECT COUNT(*) FROM views WHERE created_at LIKE ?", (t,)),
        "posts": scalar("SELECT COUNT(*) FROM channel_posts"),
        "top_movies": fetch("""SELECT m.title, COUNT(v.id) AS vc FROM movies m JOIN views v ON v.kind='m' AND v.item_id=m.id
                               GROUP BY m.id ORDER BY vc DESC LIMIT 5"""),
        "top_series": fetch("""SELECT s.title, COUNT(v.id) AS vc FROM series s JOIN views v ON v.kind='e' AND v.series_id=s.id
                               GROUP BY s.id ORDER BY vc DESC LIMIT 5"""),
    }


# ---------- channel posts ----------
def add_post(kind, iid, channel_id, message_id):
    run("INSERT INTO channel_posts(kind,item_id,channel_id,message_id,created_at) VALUES(?,?,?,?,?)", (kind, iid, str(channel_id), message_id, now()))


def posts_page(page, size):
    total = scalar("SELECT COUNT(*) FROM channel_posts")
    return fetch("SELECT * FROM channel_posts ORDER BY id DESC LIMIT ? OFFSET ?", (size, page * size)), total
