import base64
import hashlib
import json
import os
import secrets as pysecrets
import shutil
import sqlite3
import threading
import time
from datetime import datetime, timedelta

import bcrypt
from cryptography.fernet import Fernet, InvalidToken

from hunt.config import DATA
from userctx import User

DB = DATA / "app.db"
USERS = DATA / "users"
SESSION_DAYS = 14
PROFILE_FIELDS = ("name", "gmail", "phone", "linkedin", "github", "website", "college", "degree", "major", "grad_year",
                  "city", "country", "authorized_countries", "resume_url")
SECRET_FIELDS = ("GMAIL_APP_PASSWORD", "GROQ_API_KEY", "GEMINI_API_KEY", "TAVILY_API_KEY", "SERPAPI_KEY", "HUNTER_API_KEY",
                 "ZEROBOUNCE_API_KEY", "GITHUB_TOKEN")
_lock = threading.Lock()
_fernet: Fernet | None = None


class AppSecretMissing(RuntimeError):
    pass


def fernet() -> Fernet:
    global _fernet
    if _fernet is None:
        raw = (os.environ.get("APP_SECRET") or "").strip()
        if len(raw) < 32:
            raise AppSecretMissing("APP_SECRET is missing or shorter than 32 characters. run.bat / run.sh create one "
                                   "in .env; for Docker set it in the environment (see .env.example).")
        _fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest()))
    return _fernet


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB, timeout=30)
    con.row_factory = sqlite3.Row
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE NOT NULL, pw_hash TEXT NOT NULL, created_at TEXT,
      profile TEXT DEFAULT '{}', secrets TEXT DEFAULT '{}', test_ok_at TEXT, onboarded INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, user_id INTEGER, expires_at REAL);
    CREATE TABLE IF NOT EXISTS resets(token_hash TEXT PRIMARY KEY, user_id INTEGER, expires_at REAL, used INTEGER DEFAULT 0);""")
    return con


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


COMMON = {"password", "password1", "password123", "12345678", "123456789", "1234567890", "qwerty123", "qwertyuiop",
          "iloveyou", "admin123", "welcome1", "letmein1", "abc12345", "11111111", "00000000"}


def check_password_rules(pw: str, email: str = "") -> str | None:
    local = email.split("@")[0].lower()
    rules = [
        (len(pw) >= 8, "Use at least 8 characters."),
        (len(pw.encode()) <= 72, "Use at most 72 characters."),
        (any(c.islower() for c in pw), "Add a lowercase letter."),
        (any(c.isupper() for c in pw), "Add an uppercase letter."),
        (any(c.isdigit() for c in pw), "Add a number."),
        (any(not c.isalnum() for c in pw), "Add a symbol, e.g. ! @ # $ %."),
        (not pw[:1].isspace() and not pw[-1:].isspace(), "Remove spaces at the start or end."),
        (not (len(local) >= 3 and local in pw.lower()), "Don't use your email name in the password."),
        (pw.lower() not in COMMON, "That password is too common."),
    ]
    return next((msg for ok, msg in rules if not ok), None)


def create(email: str, pw: str) -> int:
    h = bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=12)).decode()
    with _lock, connect() as con:
        cur = con.execute("INSERT INTO users(email, pw_hash, created_at) VALUES(?,?,?)", (email, h, _now()))
        uid = cur.lastrowid
    (USERS / str(uid)).mkdir(parents=True, exist_ok=True)
    return uid


def verify(email: str, pw: str) -> int | None:
    with connect() as con:
        r = con.execute("SELECT id, pw_hash FROM users WHERE email=?", (email,)).fetchone()
    if not r:
        bcrypt.checkpw(b"x", bcrypt.hashpw(b"y", bcrypt.gensalt(rounds=12)))
        return None
    return r["id"] if bcrypt.checkpw(pw.encode(), r["pw_hash"].encode()) else None


def new_session(uid: int) -> str:
    token = pysecrets.token_urlsafe(32)
    with connect() as con:
        con.execute("DELETE FROM sessions WHERE expires_at < ?", (time.time(),))
        con.execute("INSERT INTO sessions VALUES(?,?,?)", (_h(token), uid, time.time() + SESSION_DAYS * 86400))
    return token


def session_user(token: str | None) -> int | None:
    if not token:
        return None
    with connect() as con:
        r = con.execute("SELECT user_id FROM sessions WHERE token_hash=? AND expires_at > ?",
                        (_h(token), time.time())).fetchone()
    return r["user_id"] if r else None


def end_session(token: str | None) -> None:
    if token:
        with connect() as con:
            con.execute("DELETE FROM sessions WHERE token_hash=?", (_h(token),))


RESET_MINUTES = 60


def user_id(email: str) -> int | None:
    with connect() as con:
        r = con.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
    return r["id"] if r else None


def set_password(uid: int, pw: str) -> None:
    h = bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=12)).decode()
    with _lock, connect() as con:
        con.execute("UPDATE users SET pw_hash=? WHERE id=?", (h, uid))
        con.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        con.execute("DELETE FROM resets WHERE user_id=?", (uid,))


def new_reset(uid: int) -> str:
    token = pysecrets.token_urlsafe(32)
    with connect() as con:
        con.execute("DELETE FROM resets WHERE expires_at < ? OR user_id=?", (time.time(), uid))
        con.execute("INSERT INTO resets(token_hash, user_id, expires_at) VALUES(?,?,?)",
                    (_h(token), uid, time.time() + RESET_MINUTES * 60))
    return token


def reset_email(token: str) -> str:
    with connect() as con:
        r = con.execute("SELECT u.email FROM resets r JOIN users u ON u.id=r.user_id WHERE r.token_hash=? AND r.used=0 "
                        "AND r.expires_at > ?", (_h(token), time.time())).fetchone()
    return r["email"] if r else ""


def use_reset(token: str) -> int | None:
    with _lock, connect() as con:
        r = con.execute("SELECT user_id FROM resets WHERE token_hash=? AND used=0 AND expires_at > ?",
                        (_h(token), time.time())).fetchone()
        if not r:
            return None
        con.execute("UPDATE resets SET used=1 WHERE token_hash=?", (_h(token),))
        return r["user_id"]


def row(uid: int) -> sqlite3.Row | None:
    with connect() as con:
        return con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


def load(uid: int) -> User | None:
    r = row(uid)
    if not r:
        return None
    enc = json.loads(r["secrets"] or "{}")
    dec = {}
    for k, v in enc.items():
        try:
            dec[k] = fernet().decrypt(v.encode()).decode()
        except InvalidToken:
            pass
    d = USERS / str(uid)
    d.mkdir(parents=True, exist_ok=True)
    return User(id=uid, email=r["email"], dir=d, me=json.loads(r["profile"] or "{}"), secrets=dec)


def public(uid: int) -> dict:
    r = row(uid)
    enc = json.loads(r["secrets"] or "{}")
    return {"email": r["email"], "profile": json.loads(r["profile"] or "{}"),
            "secrets": {k: k in enc for k in SECRET_FIELDS}, "test_ok": bool(r["test_ok_at"]),
            "onboarded": bool(r["onboarded"])}


def update_profile(uid: int, fields: dict) -> None:
    with _lock, connect() as con:
        r = con.execute("SELECT profile FROM users WHERE id=?", (uid,)).fetchone()
        prof = json.loads(r["profile"] or "{}")
        old_gmail = prof.get("gmail", "")
        prof.update({k: str(v).strip() for k, v in fields.items() if k in PROFILE_FIELDS and v is not None})
        con.execute("UPDATE users SET profile=? WHERE id=?", (json.dumps(prof), uid))
        if prof.get("gmail", "") != old_gmail:
            con.execute("UPDATE users SET test_ok_at=NULL WHERE id=?", (uid,))


def set_secret(uid: int, name: str, value: str | None) -> None:
    if name not in SECRET_FIELDS:
        raise KeyError(name)
    with _lock, connect() as con:
        r = con.execute("SELECT secrets FROM users WHERE id=?", (uid,)).fetchone()
        enc = json.loads(r["secrets"] or "{}")
        if value:
            enc[name] = fernet().encrypt(value.strip().encode()).decode()
        else:
            enc.pop(name, None)
        con.execute("UPDATE users SET secrets=? WHERE id=?", (json.dumps(enc), uid))
        if name == "GMAIL_APP_PASSWORD":
            con.execute("UPDATE users SET test_ok_at=NULL WHERE id=?", (uid,))


def mark_test_ok(uid: int) -> None:
    with connect() as con:
        con.execute("UPDATE users SET test_ok_at=? WHERE id=?", (_now(), uid))


def set_onboarded(uid: int) -> None:
    with connect() as con:
        con.execute("UPDATE users SET onboarded=1 WHERE id=?", (uid,))


def count() -> int:
    with connect() as con:
        return con.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def delete(uid: int) -> None:
    with _lock, connect() as con:
        con.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        con.execute("DELETE FROM resets WHERE user_id=?", (uid,))
        con.execute("DELETE FROM users WHERE id=?", (uid,))
    shutil.rmtree(USERS / str(uid), ignore_errors=True)


def import_legacy(uid: int) -> bool:
    d = USERS / str(uid)
    moved = False
    for src, dst in ((DATA / "ui_state.json", d / "state.json"), (DATA / "hunt.db", d / "hunt.db"),
                     (DATA / "profile_cache.json", d / "profile_cache.json")):
        if src.exists() and not dst.exists():
            shutil.copy2(src, dst)
            moved = True
    return moved


_fails: dict[str, list[float]] = {}


def throttled(key: str) -> bool:
    now = time.time()
    _fails[key] = [t for t in _fails.get(key, []) if now - t < 900]
    return len(_fails[key]) >= 5


def failed(key: str) -> None:
    _fails.setdefault(key, []).append(time.time())


def cleared(key: str) -> None:
    _fails.pop(key, None)


def session_cookie_age() -> int:
    return int(timedelta(days=SESSION_DAYS).total_seconds())
