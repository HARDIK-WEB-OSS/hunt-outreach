"""Outreach after an application: a Groq follow-up email draft, then the existing mailer (daily cap + warmup)."""
import csv
import hashlib
import re

from rapidfuzz import fuzz

from groqllm import GroqError, chat_json
from hunt import db
from hunt.config import settings, user_dir

BANNED = ["hope this email finds", "i am writing to", "passionate", "leverage", "synergy", "esteemed", "dream company",
          "kindly", "revert", "came across", "reach out", "i hope you", "excited", "thrilled", "perfect fit", "rockstar"]
GENERIC = {"jobs", "careers", "career", "hiring", "hr", "hello", "hi", "info", "team", "recruiting", "talent", "apply",
           "contact", "people", "work", "join", "founders", "founder", "admin", "eng", "engineering"}
NUM = re.compile(r"\d+(?:[.,]\d+)?%?")
COMMON = set("i i'm i've i'd my your you we our the a an this that it its as at in on for to of and or with would could "
             "thanks hi hello happy glad quick chat minutes minute team role post posting job opening is are be if "
             "open there application applied".split())

FOLLOWUP_SYSTEM = """A student/early-career candidate has just applied to a job through the company's application form.
Write a short follow-up email to the company contact. Return JSON with exactly these keys:
"subject": under 60 characters, names the role, no "Re:".
"jd_quote": 8-25 words copied EXACTLY from the job description, about what the team builds or needs.
"resume_quote": one line copied EXACTLY from the resume: the result most relevant to THIS job, with its metric.
"body": under 110 words. Say the candidate applied for the role (title) today, connect jd_quote to resume_quote in one
or two first-person sentences (only facts and numbers in resume_quote), then ask for a 15-minute chat or for the right
person to talk to. No greeting line and no sign-off (they are added). Plain, polite, no flattery, no "excited",
"passionate", "I hope", no bullet points. Never invent anything."""


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", t.replace("—", "-").replace("–", "-")).strip().lower()


def _caps(t: str) -> set[str]:
    return {w.strip(".,;:!?()\"'").lower() for w in re.findall(r"\b[A-Z][A-Za-z0-9+#.\-]{2,}", t)} - COMMON


def greeting(email: str, company: str) -> str:
    parts = re.split(r"[._-]", email.split("@")[0].lower())
    if len(parts) == 2 and all(p.isalpha() and len(p) > 1 for p in parts) and parts[0] not in GENERIC:
        return parts[0].capitalize()
    return f"{company} team"


def footer(me: dict) -> str:
    lines = ["--", " | ".join(x for x in (me.get("name", ""), me.get("college", "")) if x)]
    links = [f"Resume: {me['resume_url']}" if me.get("resume_url") else "",
             f"GitHub: {me['github']}" if me.get("github") else "",
             f"LinkedIn: {me['linkedin']}" if me.get("linkedin") else ""]
    lines.append(" | ".join(x for x in links if x))
    lines.append('Not the right person or not interested? Reply "unsubscribe" and I won\'t email again.')
    return "\n".join(l for l in lines if l)


def problems(body: str, subject: str, job: dict, resume: str) -> list[str]:
    mx = settings().get("llm", {}).get("max_words", 120)
    issues = []
    if (n := len(body.split())) > mx:
        issues.append(f"{n} words (max {mx})")
    low = (body + " " + subject).lower()
    issues += [f'banned phrase "{b}"' for b in BANNED if b in low]
    source = (resume + " " + job.get("description", "") + " " + job["title"]).lower()
    plain = re.sub(r"\b\d+[- ]minutes?\b", "", body)
    issues += [f"number {n} not in resume or job post" for n in set(NUM.findall(plain)) if n.lower() not in source]
    if "..." in body or "…" in body:
        issues.append("unfinished sentence (...)")
    return issues


def _quotes_ok(out: dict, job: dict, resume: str, texts: list[str]) -> list[str]:
    jd, rs = _norm(job.get("description", "")), _norm(resume)
    jdq, rq = _norm(str(out.get("jd_quote", ""))), _norm(str(out.get("resume_quote", "")))
    issues = []
    if jd and (len(jdq) < 20 or fuzz.partial_ratio(jdq, jd) < 90):
        issues.append("jd_quote is not copied from the job description")
    if len(rq) < 20 or fuzz.partial_ratio(rq, rs) < 90:
        issues.append("resume_quote is not copied from the resume")
    allowed = _norm(f"{job.get('description', '')} {job['title']} {job['company']}") + " " + rs
    if bad := [w for w in _caps(" ".join(texts)) if w not in allowed]:
        issues.append(f"names not in resume or job post: {', '.join(sorted(bad))}")
    return issues


def followup(job: dict, resume: str, email: str) -> dict:
    """Draft a follow-up email for a job you applied to. Returns a draft dict (or {"error": ...})."""
    hello = greeting(email, job["company"])
    issues: list[str] = []
    prompt = (f"CANDIDATE RESUME:\n{resume[:4000]}\n\nJOB: {job['title']} at {job['company']} ({job.get('location', '')})\n"
              f"JOB DESCRIPTION:\n{job.get('description', '')[:4500] or '(not available: use only the title)'}")
    try:
        for _ in range(2):
            out, model = chat_json(FOLLOWUP_SYSTEM, prompt + (f"\nFix these problems: {'; '.join(issues)}" if issues else ""))
            text = str(out.get("body", "")).strip()
            body = f"Hi {hello},\n\n{text}\n\nThanks,"
            subject = str(out.get("subject", "")).strip()[:70]
            issues = _quotes_ok(out, job, resume, [text]) + problems(body, subject, job, resume)
            if not issues:
                break
    except GroqError as e:
        return {"error": f"Groq failed: {e}"}
    return {"kind": "email", "to": email, "subject": subject, "body": body, "issues": issues, "model": model,
            "evidence": [("Job post", out.get("jd_quote", "")), ("Resume", out.get("resume_quote", ""))]}


def job_key(j: dict) -> str:
    return "ui-" + hashlib.md5(j["url"].encode()).hexdigest()[:16]


def _save_job(con, j: dict) -> str:
    jid = job_key(j)
    con.execute("INSERT OR IGNORE INTO jobs(id, source, company, title, location, url, description, found_at, status, "
                "score) VALUES(?,?,?,?,?,?,?,?,?,?)", (jid, j.get("source", ""), j["company"], j["title"],
                j.get("location", ""), j["url"], (j.get("description") or "")[:20000], db.now(), "matched", j.get("score")))
    return jid


def queue(items: list[dict], me: dict) -> tuple[int, list[str]]:
    """Approve drafts into the mailer's queue (it sends with the daily cap, warmup and random gaps)."""
    con = db.connect()
    done, skipped = 0, []
    log = user_dir() / "contacts.csv"
    new = not log.exists()
    with open(log, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["queued_at", "email", "email_source", "company", "title", "job_url", "subject", "body"])
        for it in items:
            j, email = it["job"], (it.get("to") or "").lower()
            if not email:
                skipped.append(f"{j['company']}: no email")
                continue
            if con.execute("SELECT 1 FROM optout WHERE email=?", (email,)).fetchone() or con.execute(
                    "SELECT 1 FROM drafts d JOIN contacts c ON c.id=d.contact_id WHERE c.email=? AND d.status IN "
                    "('approved','sent')", (email,)).fetchone():
                skipped.append(f"{email}: already queued, sent or opted out")
                continue
            jid = _save_job(con, j)
            con.execute("INSERT OR IGNORE INTO contacts(company, name, email, kind, source, verified, added_at) "
                        "VALUES(?,?,?,?,?,?,?)", (j["company"], "", email, "hiring", it.get("to_source", "")[:200],
                                                  "entered" if it.get("to_source") == "entered by you" else "published",
                                                  db.now()))
            cid = con.execute("SELECT id FROM contacts WHERE email=?", (email,)).fetchone()["id"]
            body = it["body"].strip() + "\n\n" + footer(me)
            con.execute("INSERT INTO drafts(job_id, contact_id, kind, subject, body, status, created_at) "
                        "VALUES(?,?,?,?,?,'approved',?)", (jid, cid, "dashboard", it["subject"], body, db.now()))
            w.writerow([db.now(), email, it.get("to_source", ""), j["company"], j["title"], j["url"], it["subject"], body])
            done += 1
    con.commit()
    return done, skipped
