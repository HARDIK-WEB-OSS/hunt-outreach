"""Write one unique email per (job, person), plus optional in-thread follow-ups. Everything lands in the review queue."""
import re
from datetime import datetime, timedelta

from pydantic import BaseModel

from . import db, llm, profile, research
from .config import settings


class Email(BaseModel):
    subject: str
    body: str


ASKS = {
    "recruiter": "Ask to be considered for this specific role (give the job title and link), and whether they can "
                 "route the profile to the hiring team. Recruiter-friendly: scannable, role-first.",
    "engineer": "Ask whether they would be open to referring the candidate for this specific role (job title + link/ID). "
                "Make it low-effort for them: offer to send a 3-line blurb they can paste into the referral form. "
                "Show genuine interest in their team's work. Do not grovel.",
    "manager": "Express interest in joining their team, ask to be considered for this role, and to be kept in mind "
               "for upcoming internship openings. Lead with the technical work most relevant to their team.",
    "other": "Ask for a pointer to the right recruiter or hiring manager for this role.",
}

SYSTEM = """You write cold outreach emails for a student seeking an AI/ML internship. Each email must read like the
student wrote it personally for this one person, after actually reading about the company.

Structure (as natural prose, never as labelled sections):
1. What I have done: one or two concrete projects with real numbers, chosen for relevance to THIS role.
2. How I can be useful to you: connect that work to a specific thing the company is building or its stated vision,
   using the research notes. One specific, accurate reference beats three vague ones.
3. What I am looking for: the ask given below, one clear sentence, easy to say yes to.

Hard rules:
- 90-150 words in the body. Plain text. No bullet lists, no bold, no emojis.
- Greeting "Hi <first name>," (or "Hi there," if unknown). Do NOT add a signature or sign-off name; the footer is appended.
- Use ONLY facts from the candidate profile, job post and research notes. Never invent metrics, mutual connections,
  or claims about the company. If research notes are empty, reference the job post instead.
- Banned: "I hope this email finds you well", "I am writing to", "passionate", "leverage", "synergy", "esteemed",
  "dream company", "kindly", "revert", "I came across", "reach out", flattery, apologies for the email.
- Subject: under 60 characters, specific to the role or their work, no "Re:", no ALL CAPS, no exclamation marks.
- Do not mention an attachment. The resume link is in the footer."""

BANNED = ["hope this email finds", "i am writing to", "passionate", "leverage", "synergy", "esteemed",
          "dream company", "kindly", "revert", "came across", "reach out"]


def footer(s):
    m = s.get("me") or {}
    lines = ["--", " | ".join(x for x in (m.get("name", ""), m.get("college", "")) if x)]
    links = [f"Resume: {m['resume_url']}" if m.get("resume_url") else "",
             f"GitHub: {m['github']}" if m.get("github") else "",
             f"LinkedIn: {m['linkedin']}" if m.get("linkedin") else ""]
    lines.append(" | ".join(x for x in links if x))
    lines.append('Not the right person or not interested? Reply "unsubscribe" and I won\'t email again.')
    return "\n".join(lines)


def _problems(e: Email):
    words = len(e.body.split())
    issues = [b for b in BANNED if b in e.body.lower() or b in e.subject.lower()]
    if words > 175:
        issues.append(f"too long ({words} words)")
    if len(e.subject) > 70 or e.subject.lower().startswith("re:"):
        issues.append("bad subject")
    return issues


def compose(con, job, contact, ptext):
    notes = research.company_notes(con, job["company"])
    prompt = (
        f"<candidate>\n{ptext}\n</candidate>\n\n"
        f"<job>\nCompany: {job['company']}\nTitle: {job['title']}\nLink: {job['url']}\nLocation: {job['location']}\n"
        f"Why it fits (screener): {job['match_reason']}\nLead with project: {job['lead_project']}\n"
        f"Description:\n{(job['description'] or '')[:5000]}\n</job>\n\n"
        f"<research_notes>\n{notes or '(none found)'}\n</research_notes>\n\n"
        f"<recipient>\nName: {contact['name'] or 'unknown'}\nFirst name: {contact['first_name'] or ''}\n"
        f"Title: {contact['title'] or 'unknown'}\n</recipient>\n\n"
        f"The ask: {ASKS.get(contact['kind'], ASKS['other'])}")
    email = None
    for _ in range(2):
        email = llm.parse(Email, SYSTEM, prompt, role="writer", effort="medium", max_tokens=8000)
        if email is None:
            return None
        issues = _problems(email)
        if not issues:
            break
        prompt += f"\n\nYour previous draft had problems: {', '.join(issues)}. Fix them."
    return email


def pick_people(con, company, n):
    """Prefer one recruiter + one engineer/manager; never re-contact someone."""
    rows = con.execute(
        "SELECT c.* FROM contacts c WHERE c.company=? AND c.verified!='invalid' "
        "AND c.email NOT IN (SELECT email FROM optout) "
        "AND c.id NOT IN (SELECT contact_id FROM drafts WHERE contact_id IS NOT NULL) ", (company,)).fetchall()
    order = {"recruiter": 0, "engineer": 1, "manager": 2, "other": 3}
    rows = sorted(rows, key=lambda r: (order.get(r["kind"], 9), r["verified"] == "guessed"))
    chosen, kinds = [], set()
    for r in rows:  # first pass: diversity of kinds
        if r["kind"] not in kinds and len(chosen) < n:
            chosen.append(r)
            kinds.add(r["kind"])
    ids = {r["id"] for r in chosen}
    for r in rows:
        if r["id"] not in ids and len(chosen) < n:
            chosen.append(r)
            ids.add(r["id"])
    return chosen


def run(limit=None):
    s = settings()
    ptext = profile.as_text(profile.load())
    con = db.connect()
    per_company = s["contacts"].get("max_per_company", 2)
    limit = limit or s["sending"].get("draft_batch", 30)
    made = 0
    companies = con.execute(
        "SELECT company, MAX(score) best FROM jobs WHERE status='matched' GROUP BY company ORDER BY best DESC").fetchall()
    for c in companies:
        if made >= limit:
            break
        already = con.execute("SELECT COUNT(*) FROM drafts d JOIN contacts c ON c.id=d.contact_id "
                              "WHERE c.company=? AND d.kind!='followup' AND d.status!='skipped'", (c["company"],)).fetchone()[0]
        room = per_company - already
        if room <= 0:
            continue
        job = con.execute("SELECT * FROM jobs WHERE company=? AND status='matched' ORDER BY score DESC LIMIT 1",
                          (c["company"],)).fetchone()
        for person in pick_people(con, c["company"], room):
            e = compose(con, job, person, ptext)
            if e is None:
                print(f"  skipped {person['email']}: model declined")
                continue
            body = re.sub(r"\n{3,}", "\n\n", e.body.strip()) + "\n\n" + footer(s)
            con.execute("INSERT INTO drafts(job_id, contact_id, kind, subject, body, status, created_at) "
                        "VALUES(?,?,?,?,?,'pending',?)",
                        (job["id"], person["id"], person["kind"], e.subject.strip(), body, db.now()))
            con.commit()
            made += 1
            print(f"  drafted -> {person['name'] or person['email']} ({person['kind']}) @ {c['company']}: {e.subject}")
    print(f"draft: {made} new drafts waiting for review. Run: python hunt.py review")


FOLLOWUP_SYSTEM = """Write a short follow-up (40-70 words) to a cold email the student sent earlier, sent as a reply in
the same thread. Add one NEW piece of value (e.g. a relevant detail of a project, a short demo link from the profile,
or a thought on something from the research notes) rather than just "bumping". Polite, zero guilt-tripping, easy to
ignore. Greeting "Hi <first name>,". No signature. Subject is ignored (the reply keeps the original subject); set it to ''."""


def followups():
    s = settings()
    f = s.get("followup", {})
    if not f.get("enabled"):
        print("followups are disabled (settings.yaml -> followup.enabled)")
        return
    con = db.connect()
    cutoff = (datetime.now() - timedelta(days=f.get("after_days", 6))).isoformat()
    rows = con.execute(
        "SELECT d.*, c.first_name, c.email, c.company FROM drafts d JOIN contacts c ON c.id=d.contact_id "
        "WHERE d.status='sent' AND d.kind!='followup' AND d.replied=0 AND d.bounced=0 AND d.sent_at < ? "
        "AND c.email NOT IN (SELECT email FROM optout) "
        "AND d.id NOT IN (SELECT parent_id FROM drafts WHERE parent_id IS NOT NULL)", (cutoff,)).fetchall()
    ptext = profile.as_text(profile.load())
    for d in rows:
        notes = research.company_notes(con, d["company"])
        prompt = (f"<candidate>\n{ptext}\n</candidate>\n<research_notes>\n{notes}\n</research_notes>\n"
                  f"<original_email>\nSubject: {d['subject']}\n{d['body']}\n</original_email>\n"
                  f"Recipient first name: {d['first_name'] or 'there'}")
        e = llm.parse(Email, FOLLOWUP_SYSTEM, prompt, role="writer", effort="low", max_tokens=4000)
        if e is None:
            continue
        subj = d["subject"] if d["subject"].lower().startswith("re:") else f"Re: {d['subject']}"
        con.execute("INSERT INTO drafts(job_id, contact_id, kind, subject, body, status, parent_id, created_at) "
                    "VALUES(?,?,'followup',?,?,'pending',?,?)",
                    (d["job_id"], d["contact_id"], subj, e.body.strip() + "\n\n" + footer(s), d["id"], db.now()))
        con.commit()
        print(f"  follow-up drafted -> {d['email']}")
    print(f"followups: {len(rows)} drafted for review")
