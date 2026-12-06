import email
import imaplib
import random
import re
import smtplib
import ssl
import time
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

from . import db
from .config import env, settings


def todays_cap(con, s):
    w = s["sending"]
    first = con.execute("SELECT MIN(sent_at) FROM drafts WHERE status='sent'").fetchone()[0]
    if not first:
        return w["warmup_start"]
    days = (date.today() - datetime.fromisoformat(first).date()).days
    return min(w["daily_cap"], w["warmup_start"] + days * w["warmup_step"])


def send(dry_run=False, limit=None, log=print, stop=lambda: False):
    s = settings()
    con = db.connect()
    user = s["me"]["gmail"]
    pw = env("GMAIL_APP_PASSWORD", required=not dry_run)
    sent_today = con.execute("SELECT COUNT(*) FROM drafts WHERE status='sent' AND substr(sent_at,1,10)=?",
                             (db.today(),)).fetchone()[0]
    budget = max(0, (limit or todays_cap(con, s)) - sent_today)
    rows = con.execute(
        "SELECT d.*, c.email, c.name, c.company, p.message_id AS parent_mid FROM drafts d "
        "JOIN contacts c ON c.id=d.contact_id LEFT JOIN drafts p ON p.id=d.parent_id "
        "WHERE d.status='approved' AND c.email NOT IN (SELECT email FROM optout) "
        "ORDER BY d.kind='followup', d.id").fetchall()
    rows = [r for r in rows if not (r["parent_id"] and con.execute(
        "SELECT 1 FROM drafts WHERE id=? AND (replied=1 OR bounced=1)", (r["parent_id"],)).fetchone())]
    rows = rows[:budget]
    last = con.execute("SELECT bounced FROM drafts WHERE status IN ('sent','failed') ORDER BY id DESC LIMIT 40").fetchall()
    bounced = sum(r[0] for r in last)
    if bounced >= 3 and bounced / max(1, len(last)) > 0.05:
        log(f"STOP: {bounced} of your last {len(last)} emails bounced. Sending more would hurt your Gmail reputation "
            "and push your mail into spam. Remove unverified addresses, then try tomorrow.")
        return
    log(f"send: cap today={budget + sent_today}, already sent={sent_today}, sending now={len(rows)}")
    if not rows:
        return

    server = None
    if not dry_run:
        server = smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context())
        server.login(user, pw)
    dmin, dmax = s["sending"]["delay_seconds"]
    for i, r in enumerate(rows, 1):
        if stop():
            log("stopped by you")
            break
        msg = EmailMessage()
        msg["From"] = f'{s["me"].get("name") or user} <{user}>'
        msg["To"] = r["email"]
        msg["Subject"] = r["subject"]
        msg["Date"] = formatdate(localtime=True)
        mid = make_msgid(domain=user.split("@")[-1])
        msg["Message-ID"] = mid
        if r["parent_mid"]:
            msg["In-Reply-To"] = r["parent_mid"]
            msg["References"] = r["parent_mid"]
        msg.set_content(r["body"])
        if dry_run:
            log(f"--- [{i}] To: {r['email']} | {r['subject']}\n{r['body']}\n")
            continue
        try:
            server.send_message(msg)
            con.execute("UPDATE drafts SET status='sent', sent_at=?, message_id=? WHERE id=?", (db.now(), mid, r["id"]))
            con.commit()
            log(f"  [{i}/{len(rows)}] sent -> {r['email']} ({r['company']})")
        except smtplib.SMTPRecipientsRefused as e:
            con.execute("UPDATE drafts SET status='failed', bounced=1, error=? WHERE id=?", (str(e)[:300], r["id"]))
            con.execute("UPDATE contacts SET verified='invalid' WHERE email=?", (r["email"],))
            con.commit()
        except (smtplib.SMTPDataError, smtplib.SMTPSenderRefused, smtplib.SMTPAuthenticationError) as e:
            log("STOP: Gmail rejected sending - stop for today and check the account:", e)
            break
        if i < len(rows):
            wait = time.time() + random.uniform(dmin, dmax)
            while time.time() < wait and not stop():
                time.sleep(1)
    if server:
        server.quit()


def _addr(h):
    return parseaddr(h or "")[1].lower()


def sync(log=print):
    s = settings()
    con = db.connect()
    pw = env("GMAIL_APP_PASSWORD", required=True)
    first = con.execute("SELECT MIN(sent_at) FROM drafts WHERE status='sent'").fetchone()[0]
    if not first:
        log("sync: nothing sent yet")
        return
    since = (datetime.fromisoformat(first) - timedelta(days=1)).strftime("%d-%b-%Y")
    sent = {r["email"]: r for r in con.execute(
        "SELECT c.email, d.id, d.message_id FROM drafts d JOIN contacts c ON c.id=d.contact_id WHERE d.status='sent'")}
    by_mid = {r["message_id"]: r for r in sent.values() if r["message_id"]}

    imap = imaplib.IMAP4_SSL("imap.gmail.com")
    imap.login(s["me"]["gmail"], pw)
    imap.select("INBOX", readonly=True)
    _, data = imap.search(None, f'(SINCE "{since}")')
    replies = bounces = unsubs = 0
    for num in data[0].split():
        _, hdr = imap.fetch(num, "(BODY.PEEK[HEADER.FIELDS (FROM)])")
        frm = _addr(email.message_from_bytes(hdr[0][1]).get("From"))
        if not (frm in sent or "mailer-daemon" in frm or "postmaster" in frm):
            continue
        _, msgdata = imap.fetch(num, "(BODY.PEEK[])")
        m = email.message_from_bytes(msgdata[0][1])
        refs = " ".join(filter(None, [m.get("In-Reply-To"), m.get("References")]))
        body = ""
        for part in (m.walk() if m.is_multipart() else [m]):
            if part.get_content_type() == "text/plain":
                body += (part.get_payload(decode=True) or b"").decode(errors="ignore")
        if "mailer-daemon" in frm or "postmaster" in frm:
            hit = next((r for mid, r in by_mid.items() if mid and mid in (refs + body)), None)
            if not hit:
                hit = next((r for e, r in sent.items() if e in body.lower()), None)
            if hit:
                con.execute("UPDATE drafts SET bounced=1 WHERE id=?", (hit["id"],))
                con.execute("UPDATE contacts SET verified='invalid' WHERE email=(SELECT email FROM contacts "
                            "WHERE id=(SELECT contact_id FROM drafts WHERE id=?))", (hit["id"],))
                bounces += 1
            continue
        if frm in sent:
            con.execute("UPDATE drafts SET replied=1 WHERE contact_id=(SELECT id FROM contacts WHERE email=?)", (frm,))
            replies += 1
            first_lines = "\n".join(l for l in body.splitlines() if not l.startswith(">"))[:400].lower()
            if re.search(r"\bunsubscribe\b|\bremove me\b|\bnot interested\b|\bstop emailing\b", first_lines):
                con.execute("INSERT OR IGNORE INTO optout VALUES(?)", (frm,))
                unsubs += 1
    con.commit()
    imap.logout()
    log(f"sync: {replies} replies, {bounces} bounces, {unsubs} unsubscribes recorded")
