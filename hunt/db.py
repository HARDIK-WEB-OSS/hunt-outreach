import sqlite3
from datetime import date, datetime

from .config import user_dir

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs(
  id TEXT PRIMARY KEY, source TEXT, company TEXT, domain TEXT, title TEXT, location TEXT,
  url TEXT, description TEXT, posted_at TEXT, found_at TEXT,
  score INTEGER, match_reason TEXT, lead_project TEXT, gaps TEXT,
  status TEXT DEFAULT 'new',            -- new | matched | rejected
  applied INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS companies(
  name TEXT PRIMARY KEY, domain TEXT, email_pattern TEXT, research TEXT, researched_at TEXT,
  contacts_searched_at TEXT
);
CREATE TABLE IF NOT EXISTS contacts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, company TEXT, name TEXT, first_name TEXT, title TEXT,
  email TEXT UNIQUE, kind TEXT, source TEXT, verified TEXT, linkedin TEXT, added_at TEXT
);
CREATE TABLE IF NOT EXISTS drafts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT, contact_id INTEGER, kind TEXT,
  subject TEXT, body TEXT, status TEXT DEFAULT 'pending',  -- pending | approved | skipped | sent | failed
  parent_id INTEGER,                    -- set on follow-ups: the draft being followed up
  created_at TEXT, sent_at TEXT, message_id TEXT, replied INTEGER DEFAULT 0, bounced INTEGER DEFAULT 0,
  error TEXT
);
CREATE TABLE IF NOT EXISTS optout(email TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS api_usage(month TEXT, api TEXT, n INTEGER, PRIMARY KEY(month, api));
"""


NEW_JOB_COLS = [("role_type", "TEXT"), ("senior", "INTEGER DEFAULT 0"), ("region", "TEXT"), ("remote", "INTEGER DEFAULT 0"),
                ("rel", "INTEGER"), ("hits", "TEXT"), ("applied_at", "TEXT"), ("hidden", "INTEGER DEFAULT 0"),
                ("apply_url", "TEXT")]
_migrated: set[str] = set()


def connect():
    path = str(user_dir() / "hunt.db")  # one database per user: their jobs, contacts, drafts, sent log, warmup
    con = sqlite3.connect(path, timeout=30)
    con.row_factory = sqlite3.Row
    if path not in _migrated:
        con.executescript(SCHEMA)
        have = {r["name"] for r in con.execute("PRAGMA table_info(jobs)")}
        for col, typ in NEW_JOB_COLS:
            if col not in have:
                con.execute(f"ALTER TABLE jobs ADD COLUMN {col} {typ}")
        con.execute("CREATE INDEX IF NOT EXISTS jobs_rel ON jobs(rel)")
        con.execute("CREATE INDEX IF NOT EXISTS jobs_found ON jobs(found_at)")
        con.commit()
        _migrated.add(path)
    return con


def now():
    return datetime.now().isoformat(timespec="seconds")


def today():
    return str(date.today())


def month():
    return date.today().strftime("%Y-%m")


def usage(con, api):
    r = con.execute("SELECT n FROM api_usage WHERE month=? AND api=?", (month(), api)).fetchone()
    return r["n"] if r else 0


def bump_usage(con, api, k=1):
    con.execute(
        "INSERT INTO api_usage VALUES(?,?,?) ON CONFLICT(month, api) DO UPDATE SET n = n + ?",
        (month(), api, k, k))
    con.commit()


def ensure_company(con, name, domain=None):
    con.execute("INSERT OR IGNORE INTO companies(name, domain) VALUES(?,?)", (name, domain))
    if domain:
        con.execute("UPDATE companies SET domain=? WHERE name=? AND (domain IS NULL OR domain='')", (domain, name))
    con.commit()
    return con.execute("SELECT * FROM companies WHERE name=?", (name,)).fetchone()
