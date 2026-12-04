"""Unique Groq drafts per job: cold email (startups) or referral message (big companies). Queue approved emails."""
import csv
import hashlib
import re

from rapidfuzz import fuzz

from groqllm import GroqError, chat_json
from hunt import db, writer
from hunt.config import settings, user_dir

BANNED = writer.BANNED + ["hope this finds you", "i hope you", "excited", "thrilled", "perfect fit", "rockstar"]
GENERIC = {"jobs", "careers", "career", "hiring", "hr", "hello", "hi", "info", "team", "recruiting", "talent", "apply",
           "contact", "people", "work", "join", "founders", "founder", "admin", "eng", "engineering"}
NUM = re.compile(r"\d+(?:[.,]\d+)?%?")
COMMON = set("i i'm i've i'd my your you we our the a an this that it its as at in on for to of and or with would could "
             "thanks hi hello happy glad quick chat minutes minute team role post posting job opening is are be if "
             "open there referral refer".split())

EMAIL_SYSTEM = """You help a student/early-career candidate write a short cold email to a startup that posted a job.
Return JSON with exactly these keys:
"subject": under 60 characters, names the role, no "Re:".
"jd_quote": 8-25 words copied EXACTLY from the job description, about what the team builds or needs.
"hook": one sentence to the reader about that quote only (e.g. "Your post says the team is building ...").
"resume_quote": one line copied EXACTLY from the resume: the result most relevant to THIS job, with its metric.
"project": one or two first-person sentences about that same line, naming the project. Use only facts and numbers in resume_quote.
"ask": one sentence on fit, then ask for a 15-minute chat or for the right person to talk to.
Write for this specific job; pick the resume line that best matches its description. Never invent anything.
Never say the company built the candidate's project. No "excited", "passionate", "leverage", "I hope", flattery or
bullet points. hook + project + ask together must be under 95 words."""

REFERRAL_SYSTEM = """You help a student/early-career candidate ask an employee of a large company for a referral, as a
LinkedIn message. Return JSON with exactly these keys:
"jd_quote": 8-25 words copied EXACTLY from the job description that show what the role needs.
"resume_quote": one line copied EXACTLY from the resume that best matches that need, with its metric.
"message": the LinkedIn message, under 90 words, starting "Hi {first_name}," (keep that placeholder). Name the role and
its job ID or title, give the one matching result from resume_quote (only its facts and numbers), and ask whether they
would be open to referring the candidate or pointing them to the right recruiter. Plain, polite, no flattery,
no "excited", "passionate", "I hope". Never invent anything."""


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", t.replace("—", "-").replace("–", "-")).strip().lower()


def _caps(t: str) -> set[str]:
    return {w.strip(".,;:!?()\"'").lower() for w in re.findall(r"\b[A-Z][A-Za-z0-9+#.\-]{2,}", t)} - COMMON


def greeting(email: str, company: str) -> str:
    parts = re.split(r"[._-]", email.split("@")[0].lower())
    if len(parts) == 2 and all(p.isalpha() and len(p) > 1 for p in parts) and parts[0] not in GENERIC:
        return parts[0].capitalize()
    return f"{company} team"


def problems(body: str, subject: str, job: dict, resume: str) -> list[str]:
    mx = settings().get("llm", {}).get("max_words", 120)
    issues = []
    if (n := len(body.split())) > mx:
        issues.append(f"{n} words (max {mx})")
    low = (body + " " + subject).lower()
    issues += [f'banned phrase "{b}"' for b in BANNED if b in low]
    source = (resume + " " + job["description"] + " " + job["title"]).lower()
    plain = re.sub(r"\b\d+[- ]minutes?\b", "", body)
    issues += [f"number {n} not in resume or job post" for n in set(NUM.findall(plain)) if n.lower() not in source]
    if "..." in body or "…" in body:
        issues.append("unfinished sentence (...)")
    return issues


def _quotes_ok(out: dict, job: dict, resume: str, texts: list[str]) -> list[str]:
    jd, rs = _norm(job["description"]), _norm(resume)
    jdq, rq = _norm(str(out.get("jd_quote", ""))), _norm(str(out.get("resume_quote", "")))
    issues = []
    if len(jdq) < 20 or fuzz.partial_ratio(jdq, jd) < 90:
        issues.append("jd_quote is not copied from the job description")
    if len(rq) < 20 or fuzz.partial_ratio(rq, rs) < 90:
        issues.append("resume_quote is not copied from the resume")
    allowed = _norm(f"{job['description']} {job['title']} {job['company']}") + " " + rs
    if bad := [w for w in _caps(" ".join(texts)) if w not in allowed and w != "{first_name}"]:
        issues.append(f"names not in resume or job post: {', '.join(sorted(bad))}")
    return issues


def _prompt(job: dict, resume: str, issues: list[str]) -> str:
    fix = f"\nYour previous answer had these problems, fix them: {'; '.join(issues)}" if issues else ""
    return (f"CANDIDATE RESUME:\n{resume[:4000]}\n\nJOB: {job['title']} at {job['company']} ({job['location']})\n"
            f"JOB DESCRIPTION:\n{job['description'][:4500]}{fix}")


def draft_email(job: dict, resume: str, email: str) -> dict:
    hello = greeting(email, job["company"])
    issues: list[str] = []
    for _ in range(2):
        out, model = chat_json(EMAIL_SYSTEM, _prompt(job, resume, issues))
        hook, proj, ask = (str(out.get(k, "")).strip() for k in ("hook", "project", "ask"))
        body = f"Hi {hello},\n\n{hook}\n\n{proj}\n\n{ask}\n\nThanks,"
        subject = str(out.get("subject", "")).strip()[:70]
        issues = _quotes_ok(out, job, resume, [hook, proj, ask]) + problems(body, subject, job, resume)
        if set(NUM.findall(proj)) - set(NUM.findall(str(out.get("resume_quote", "")))):
            issues.append("project uses numbers not in resume_quote")
        if not issues:
            break
    return {"kind": "email", "subject": subject, "body": body, "issues": issues, "model": model,
            "evidence": [("Job post", out.get("jd_quote", "")), ("Resume", out.get("resume_quote", ""))]}


def draft_referral(job: dict, resume: str) -> dict:
    issues: list[str] = []
    for _ in range(2):
        out, model = chat_json(REFERRAL_SYSTEM, _prompt(job, resume, issues))
        msg = str(out.get("message", "")).strip()
        issues = _quotes_ok(out, job, resume, [msg]) + problems(msg, "x", job, resume)
        if not msg.startswith("Hi {first_name}"):
            issues.append('message must start with "Hi {first_name},"')
        if not issues:
            break
    return {"kind": "referral", "body": msg, "issues": issues, "model": model,
            "evidence": [("Job post", out.get("jd_quote", "")), ("Resume", out.get("resume_quote", ""))]}


def draft(job: dict, resume: str, big: bool) -> dict:
    """One unique draft for this job. Errors are returned, never replaced by a template."""
    from finder import find_contact
    try:
        if big:
            return draft_referral(job, resume)
        email, src = job.get("email", ""), "the job post" if job.get("email") else ""
        if not email:
            email, src = find_contact(job)
            if not email:
                return {"kind": "email", "error": f"No published contact: {src}. Apply via the link instead."}
        return draft_email(job, resume, email) | {"to": email, "to_source": src}
    except GroqError as e:
        return {"kind": "referral" if big else "email", "error": f"Groq failed: {e}"}


def job_key(j: dict) -> str:
    return "ui-" + hashlib.md5(j["url"].encode()).hexdigest()[:16]


def _save_job(con, j: dict) -> str:
    jid = job_key(j)
    con.execute("INSERT OR IGNORE INTO jobs(id, source, company, title, location, url, description, found_at, status, "
                "score) VALUES(?,?,?,?,?,?,?,?,?,?)", (jid, j["source"], j["company"], j["title"], j["location"],
                j["url"], j["description"][:20000], db.now(), "matched", j.get("score")))
    return jid


def mark_applied(items: list[dict]) -> None:
    con = db.connect()
    for j in items:
        con.execute("UPDATE jobs SET applied=1, applied_at=? WHERE id=?", (db.now(), _save_job(con, j)))
    con.commit()


def applied_keys() -> set[str]:
    return {r[0] for r in db.connect().execute("SELECT id FROM jobs WHERE applied=1 AND id LIKE 'ui-%'")}


def history() -> list[dict]:
    return [dict(r) for r in db.connect().execute(
        "SELECT d.status, d.sent_at, c.email, c.company, d.subject, d.replied, d.bounced, d.error FROM drafts d "
        "JOIN contacts c ON c.id=d.contact_id WHERE d.kind='dashboard' ORDER BY d.id DESC LIMIT 200")]


def draft_to(job: dict, resume: str, email: str, src: str) -> dict:
    try:
        return draft_email(job, resume, email) | {"to": email, "to_source": src}
    except GroqError as e:
        return {"kind": "email", "error": f"Groq failed: {e}"}


def queue(items: list[dict]) -> tuple[int, list[str]]:
    """Insert approved email drafts into hunt.db as status=approved. Only published addresses are accepted."""
    con = db.connect()
    s = settings()
    done, skipped = 0, []
    log = user_dir() / "contacts.csv"
    new = not log.exists()
    with open(log, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["queued_at", "email", "email_source", "company", "title", "job_url", "subject", "body"])
        for it in items:
            j, email = it["job"], (it.get("to") or "").lower()
            if not email or not it.get("to_source"):
                skipped.append(f"{j['company']}: no published email")
                continue
            if con.execute("SELECT 1 FROM optout WHERE email=?", (email,)).fetchone() or con.execute(
                    "SELECT 1 FROM drafts d JOIN contacts c ON c.id=d.contact_id WHERE c.email=? AND d.status IN "
                    "('approved','sent')", (email,)).fetchone():
                skipped.append(f"{email}: already queued, sent or opted out")
                continue
            jid = _save_job(con, j)
            con.execute("INSERT OR IGNORE INTO contacts(company, name, email, kind, source, verified, added_at) "
                        "VALUES(?,?,?,?,?,?,?)", (j["company"], "", email, "hiring", it["to_source"][:200],
                                                  "entered" if it["to_source"] == "entered by you" else "published",
                                                  db.now()))
            cid = con.execute("SELECT id FROM contacts WHERE email=?", (email,)).fetchone()["id"]
            body = it["body"].strip() + "\n\n" + writer.footer(s)
            con.execute("INSERT INTO drafts(job_id, contact_id, kind, subject, body, status, created_at) "
                        "VALUES(?,?,?,?,?,'approved',?)", (jid, cid, "dashboard", it["subject"], body, db.now()))
            w.writerow([db.now(), email, it["to_source"], j["company"], j["title"], j["url"], it["subject"], body])
            done += 1
    con.commit()
    return done, skipped
