"""Write cold emails (Groq -> local Ollama -> template) and queue approved ones for hunt/mailer.py."""
import csv
import hashlib
import json
import os
import re

import httpx
from rapidfuzz import fuzz

from hunt import db, writer
from hunt.config import ROOT, settings
from jobs import find_email, resume_terms

BANNED = writer.BANNED + ["hope this finds you", "i hope you", "excited", "thrilled", "perfect fit", "rockstar"]
GENERIC = {"jobs", "careers", "career", "hiring", "hr", "hello", "hi", "info", "team", "recruiting", "talent", "apply",
           "contact", "people", "work", "join", "founders", "founder", "admin", "eng", "engineering"}
NUM = re.compile(r"\d+(?:[.,]\d+)?%?")
COMMON = set("i i'm i've i'd my your you we our the a an this that it its as at in on for to of and or with would could "
             "thanks hi hello happy glad quick chat minutes minute team role post posting job opening could would "
             "is are be if open there".split())

SYSTEM = """You help a student/early-career candidate write a short cold email to a company that posted a job.
Return JSON with exactly these keys:
"subject": under 60 characters, names the role, no "Re:".
"jd_quote": 8-25 words copied EXACTLY from the job description, about what the team builds or needs.
"hook": one sentence to the reader about that quote only (e.g. "Your post says the team is building ...").
"resume_quote": one line copied EXACTLY from the resume: the bullet with the most relevant project result and its metric.
"project": one or two first-person sentences about that same bullet, naming the project. Use only facts and numbers in resume_quote.
"ask": one sentence on fit, then ask for a 15-minute chat or for the right person to talk to.
Never invent anything. Never say the company built the candidate's project. No "excited", "passionate", "leverage",
"I hope", flattery or bullet points. Together hook + project + ask must be under 95 words."""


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
    if not body.startswith("Hi "):
        issues.append("missing greeting")
    if not subject or subject.lower().startswith(("re:", "hi ")) or len(subject) > 70:
        issues.append("bad subject")
    return issues


def verify(out: dict, job: dict, resume: str) -> list[str]:
    jd, rs = _norm(job["description"]), _norm(resume)
    jdq, rq = _norm(str(out.get("jd_quote", ""))), _norm(str(out.get("resume_quote", "")))
    hook, proj, ask = (str(out.get(k, "")) for k in ("hook", "project", "ask"))
    issues = []
    if len(jdq) < 20 or fuzz.partial_ratio(jdq, jd) < 90:
        issues.append("jd_quote is not copied from the job description")
    if len(rq) < 20 or fuzz.partial_ratio(rq, rs) < 90:
        issues.append("resume_quote is not copied from the resume")
    if extra := set(NUM.findall(proj)) - set(NUM.findall(rq)):
        issues.append(f"project uses numbers not in resume_quote: {', '.join(extra)}")
    if set(NUM.findall(hook)) - set(NUM.findall(jd)):
        issues.append("hook uses numbers not in the job description")
    jd_side = _norm(f"{job['description']} {job['title']} {job['company']}")
    if bad := [w for w in _caps(hook) if w not in jd_side]:
        issues.append(f"hook names things not in the job post: {', '.join(bad)}")
    if bad := [w for w in _caps(proj + " " + ask) if w not in jd_side + " " + rs]:
        issues.append(f"names not in resume or job post: {', '.join(bad)}")
    return issues


def _prompt(job: dict, resume: str, issues: list[str], n: int) -> str:
    fix = f"\nYour previous answer had these problems, fix them: {'; '.join(issues)}" if issues else ""
    return (f"CANDIDATE RESUME:\n{resume[:n]}\n\nJOB: {job['title']} at {job['company']} ({job['location']})\n"
            f"JOB DESCRIPTION:\n{job['description'][:n]}{fix}")


def _groq(prompt: str) -> dict | None:
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        return None
    for model in settings().get("llm", {}).get("groq_models", []):
        try:
            r = httpx.post("https://api.groq.com/openai/v1/chat/completions", timeout=60,
                           headers={"Authorization": f"Bearer {key}"},
                           json={"model": model, "temperature": 0.3, "response_format": {"type": "json_object"},
                                 "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]})
            r.raise_for_status()
            return json.loads(r.json()["choices"][0]["message"]["content"]) | {"provider": f"groq:{model}"}
        except (httpx.HTTPError, KeyError, ValueError):
            continue
    return None


def _ollama(prompt: str) -> dict | None:
    model = settings().get("llm", {}).get("ollama_model")
    if not model:
        return None
    try:
        r = httpx.post("http://127.0.0.1:11434/api/chat", timeout=120, json={
            "model": model, "stream": False, "format": "json", "keep_alive": "10m",
            "options": {"temperature": 0.2, "num_ctx": 4096, "num_predict": 400},
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]})
        r.raise_for_status()
        return json.loads(r.json()["message"]["content"]) | {"provider": f"ollama:{model}"}
    except (httpx.HTTPError, KeyError, ValueError):
        return None


def _best(lines: list[str], terms: set[str], need_digit=False) -> str:
    pool = [l for l in lines if 6 <= len(l.split()) <= 45 and (not need_digit or re.search(r"\d", l))]
    return max(pool, key=lambda l: len(set(re.findall(r"[a-z0-9+#.\-]+", l.lower())) & terms), default="")


def template(job: dict, resume: str, hello: str) -> dict:
    raw = (ROOT / "templates" / "initial.txt").read_text(encoding="utf-8")
    subj_line, _, body = raw.partition("\n\n")
    jd_sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", job["description"]) if s.strip()]
    bullets = [re.sub(r"\s+", " ", b).strip() for b in re.split(r"\n\s*[•\-–*●▪]\s*", "\n" + resume)]
    jd_line = _best(jd_sents, set(resume_terms(resume, 60))).rstrip(".") or job["title"]
    proj = _best(bullets, set(resume_terms(job["description"], 60)), need_digit=True)
    project_line = f"Most relevant from my work: {proj[0].lower() + proj[1:].rstrip('.')}." if proj else ""
    f = dict(title=job["title"], company=job["company"], greeting=hello, jd_line=jd_line, project_line=project_line)
    body = re.sub(r"\n{3,}", "\n\n", body.format(**f)).strip()
    return {"subject": subj_line.replace("Subject:", "").strip().format(**f)[:70], "body": body,
            "provider": "template", "evidence": [("Job post", jd_line), ("Resume", proj)]}


def draft(job: dict, resume: str) -> dict:
    hello = greeting(job.get("email", ""), job["company"])
    issues: list[str] = []
    for call, n, tries in ((_groq, 3500, 2), (_ollama, 1800, 3)):
        for _ in range(tries):
            out = call(_prompt(job, resume, issues, n))
            if not out:
                break
            parts = [str(out.get(k, "")).strip() for k in ("hook", "project", "ask")]
            body = f"Hi {hello},\n\n" + "\n\n".join(parts) + "\n\nThanks,"
            subject = str(out.get("subject", "")).strip()
            issues = verify(out, job, resume) + problems(body, subject, job, resume)
            if not issues:
                return {"subject": subject, "body": body, "provider": out["provider"], "issues": [],
                        "evidence": [("Job post", out["jd_quote"]), ("Resume", out["resume_quote"])]}
    t = template(job, resume, hello)
    return t | {"issues": problems(t["body"], t["subject"], job, resume), "llm_issues": issues}


def queue(items: list[dict]) -> tuple[int, list[str]]:
    """Insert approved drafts into hunt.db as status=approved. Only emails published in the job post are allowed."""
    con = db.connect()
    s = settings()
    done, skipped = 0, []
    log = ROOT / "contacts.csv"
    new = not log.exists()
    with open(log, "a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["queued_at", "email", "company", "title", "job_url", "subject", "body"])
        for it in items:
            j, email = it["job"], it["job"]["email"].lower()
            if not email or find_email(j["description"], j["source"]) != email:
                skipped.append(f"{email or '(none)'}: not published in the post")
                continue
            if con.execute("SELECT 1 FROM optout WHERE email=?", (email,)).fetchone() or con.execute(
                    "SELECT 1 FROM drafts d JOIN contacts c ON c.id=d.contact_id WHERE c.email=? AND d.status IN "
                    "('approved','sent')", (email,)).fetchone():
                skipped.append(f"{email}: already queued, sent or opted out")
                continue
            jid = "ui-" + hashlib.md5(j["url"].encode()).hexdigest()[:16]
            con.execute("INSERT OR IGNORE INTO jobs(id, source, company, title, location, url, description, found_at, "
                        "status, score) VALUES(?,?,?,?,?,?,?,?,?,?)", (jid, j["source"], j["company"], j["title"],
                        j["location"], j["url"], j["description"][:20000], db.now(), "matched", j.get("score")))
            con.execute("INSERT OR IGNORE INTO contacts(company, name, email, kind, source, verified, added_at) "
                        "VALUES(?,?,?,?,?,?,?)", (j["company"], "", email, "hiring", "job-post", "published", db.now()))
            cid = con.execute("SELECT id FROM contacts WHERE email=?", (email,)).fetchone()["id"]
            body = it["body"].strip() + "\n\n" + writer.footer(s)
            con.execute("INSERT INTO drafts(job_id, contact_id, kind, subject, body, status, created_at) "
                        "VALUES(?,?,?,?,?,'approved',?)", (jid, cid, "dashboard", it["subject"], body, db.now()))
            w.writerow([db.now(), email, j["company"], j["title"], j["url"], it["subject"], body])
            done += 1
    con.commit()
    return done, skipped
