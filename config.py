import os, re
from pathlib import Path

BASE = Path(__file__).resolve().parent
_env = BASE / ".env"
if _env.exists():
    for _l in _env.read_text(encoding="utf-8").splitlines():
        _l = _l.strip()
        if _l and not _l.startswith("#") and "=" in _l:
            _k, _v = _l.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
_ids = os.getenv("ADMIN_IDS") or os.getenv("ADMIN_ID") or ""
ADMIN_IDS = [int(x) for x in re.split(r"[,\s]+", _ids) if x.strip().isdigit()]
CHANNEL_ID = os.getenv("CHANNEL_ID", "").strip()
DB_PATH = os.getenv("DB_PATH", str(BASE / "kino.db"))

PAGE_SIZE = 8      # katalog sahifasidagi elementlar
EP_PAGE = 20       # foydalanuvchi uchun qismlar sahifasi
ADMIN_PAGE = 10    # admin ro'yxatlari
