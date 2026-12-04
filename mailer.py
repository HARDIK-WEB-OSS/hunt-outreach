"""python mailer.py run [--dry-run] [--limit N] | sync | test  -- wraps hunt/mailer.py (cap, warmup, delays, opt-outs)."""
import argparse
import smtplib
import ssl
import sys

from hunt import db, mailer
from hunt.config import env, settings
from sysutil import keep_awake


def send_test() -> str:
    """Send one email to the configured Gmail. Returns 'ok' or the exact SMTP error."""
    s = settings()
    user = (s.get("me") or {}).get("gmail", "")
    pw = env("GMAIL_APP_PASSWORD")
    if not user or not pw:
        return "Gmail address or App Password is not set"
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=30) as srv:
            srv.login(user, pw)
            srv.sendmail(user, user, "Subject: Job outreach test\r\n\r\nGmail sending works. Sent from the dashboard.")
        return "ok"
    except (smtplib.SMTPException, OSError) as e:
        return f"{type(e).__name__}: {e}"


def run(dry: bool, limit: int | None) -> None:
    with keep_awake():
        try:
            mailer.send(dry_run=dry, limit=limit)
        except SystemExit as e:
            print(f"SMTP ERROR: {e}")
        except (smtplib.SMTPException, OSError) as e:
            print(f"SMTP ERROR: {type(e).__name__}: {e}")
    con = db.connect()
    for r in con.execute("SELECT d.error, c.email FROM drafts d JOIN contacts c ON c.id=d.contact_id "
                         "WHERE d.status='failed' AND substr(d.created_at,1,10)=? AND d.error IS NOT NULL",
                         (db.today(),)):
        print(f"SMTP ERROR for {r['email']}: {r['error']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["run", "sync", "test"])
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--limit", type=int)
    a = p.parse_args()
    if a.cmd == "run":
        run(a.dry_run, a.limit)
    elif a.cmd == "test":
        print(send_test())
    else:
        with keep_awake():
            mailer.sync()
