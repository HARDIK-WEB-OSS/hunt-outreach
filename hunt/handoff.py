"""Claude Code mode: the script exports AI tasks as JSON files, Claude Code (your plan) does them, the script imports results.

data/handoff/match_tasks.json   -> Claude Code -> data/handoff/match_results.json  -> import-match
data/handoff/write_tasks.json   -> Claude Code -> data/handoff/write_results.json  -> import-write
"""
import json
import re
from datetime import datetime, timedelta

from pydantic import BaseModel, ValidationError

from . import db, profile, writer
from .config import DATA, settings
from .match import SYSTEM as MATCH_RULES, Match

HANDOFF = DATA / "handoff"
HANDOFF.mkdir(exist_ok=True)


def _dump(name, obj):
    p = HANDOFF / name
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
    return p


def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------------- profile ----------------

def import_profile(path):
    try:
        p = profile.Profile.model_validate(_load(path))
    except ValidationError as e:
        raise SystemExit(f"profile JSON invalid:\n{e}")
    profile.PROFILE.write_text(p.model_dump_json(indent=2), encoding="utf-8")
    print(f"profile saved: {len(p.projects)} projects, {len(p.skills)} skills -> {profile.PROFILE}")


# ---------------- matching ----------------

def export_match(limit=40):
    s = settings()
    con = db.connect()
    rows = con.execute("SELECT * FROM jobs WHERE status='new' ORDER BY found_at DESC LIMIT ?", (limit,)).fetchall()
    left = con.execute("SELECT COUNT(*) FROM jobs WHERE status='new'").fetchone()[0] - len(rows)
    out = {
        "instructions": MATCH_RULES + " Score every job. lead_project must be one of the candidate's project names exactly. "
                        f"A job is kept when score >= {s['search'].get('min_score', 65)} and level_ok and location_ok.",
        "result_file": str(HANDOFF / "match_results.json"),
        "result_format": {"results": [{"id": "<job id>", "score": 0, "level_ok": True, "location_ok": True,
                                       "lead_project": "<project name>", "reason": "<one concrete sentence>",
                                       "gaps": ["<missing skill>"]}]},
        "candidate": profile.as_text(profile.load()),
        "acceptable_locations": s["search"].get("locations", []) + (["remote (India-compatible)"] if s["search"].get("remote_ok") else []),
        "jobs": [{"id": r["id"], "company": r["company"], "title": r["title"], "location": r["location"],
                  "description": (r["description"] or "")[:2500]} for r in rows],
    }
    p = _dump("match_tasks.json", out)
    print(f"export-match: {len(rows)} jobs -> {p}" + (f"  ({left} more waiting; run again after importing)" if left > 0 else ""))
    return len(rows)


def import_match(path=None):
    s = settings()
    con = db.connect()
    data = _load(path or HANDOFF / "match_results.json")
    minimum = s["search"].get("min_score", 65)
    kept = bad = 0
    for r in data.get("results", []):
        try:
            m = Match.model_validate({k: v for k, v in r.items() if k != "id"})
        except ValidationError as e:
            bad += 1
            print(f"  invalid result for {r.get('id')}: {e.errors()[0]['msg']}")
            continue
        ok = m.score >= minimum and m.level_ok and m.location_ok
        con.execute("UPDATE jobs SET score=?, match_reason=?, lead_project=?, gaps=?, status=? WHERE id=? AND status='new'",
                    (m.score, m.reason, m.lead_project, "; ".join(m.gaps), "matched" if ok else "rejected", r["id"]))
        kept += ok
    con.commit()
    print(f"import-match: {len(data.get('results', []))} scored, {kept} matched, {bad} invalid")


# ---------------- writing ----------------

def export_write(limit=None):
    s = settings()
    con = db.connect()
    limit = limit or s["sending"].get("draft_batch", 30)
    per_company = s["contacts"].get("max_per_company", 2)
    tasks, research_needed = [], {}
    fresh_cut = (datetime.now() - timedelta(days=30)).isoformat()
    companies = con.execute(
        "SELECT company, MAX(score) best FROM jobs WHERE status='matched' GROUP BY company ORDER BY best DESC").fetchall()
    for c in companies:
        if len(tasks) >= limit:
            break
        already = con.execute("SELECT COUNT(*) FROM drafts d JOIN contacts c ON c.id=d.contact_id "
                              "WHERE c.company=? AND d.kind!='followup' AND d.status!='skipped'", (c["company"],)).fetchone()[0]
        room = per_company - already
        if room <= 0:
            continue
        job = con.execute("SELECT * FROM jobs WHERE company=? AND status='matched' ORDER BY score DESC LIMIT 1",
                          (c["company"],)).fetchone()
        people = writer.pick_people(con, c["company"], min(room, limit - len(tasks)))
        if not people:
            continue
        co = con.execute("SELECT * FROM companies WHERE name=?", (c["company"],)).fetchone()
        notes = co["research"] if co and co["research"] and (co["researched_at"] or "") > fresh_cut else None
        if not notes:
            research_needed[c["company"]] = co["domain"] if co else ""
        for p in people:
            tasks.append({
                "job_id": job["id"], "contact_id": p["id"], "company": c["company"],
                "job": {"title": job["title"], "url": job["url"], "location": job["location"],
                        "why_it_fits": job["match_reason"], "lead_project": job["lead_project"],
                        "description": (job["description"] or "")[:3000]},
                "recipient": {"name": p["name"], "first_name": p["first_name"], "title": p["title"], "kind": p["kind"]},
                "ask": writer.ASKS.get(p["kind"], writer.ASKS["other"]),
                "research_notes": notes,
            })

    f = s.get("followup", {})
    followups = []
    if f.get("enabled"):
        cutoff = (datetime.now() - timedelta(days=f.get("after_days", 6))).isoformat()
        for d in con.execute(
                "SELECT d.*, c.first_name, c.company FROM drafts d JOIN contacts c ON c.id=d.contact_id "
                "WHERE d.status='sent' AND d.kind!='followup' AND d.replied=0 AND d.bounced=0 AND d.sent_at < ? "
                "AND c.email NOT IN (SELECT email FROM optout) "
                "AND d.id NOT IN (SELECT parent_id FROM drafts WHERE parent_id IS NOT NULL)", (cutoff,)):
            followups.append({"parent_id": d["id"], "company": d["company"], "first_name": d["first_name"],
                              "original_subject": d["subject"], "original_body": d["body"]})

    out = {
        "instructions": writer.SYSTEM,
        "research_instructions": (
            "For each company in research_needed: use web search (company site, engineering blog, news from the last "
            "12 months) and write compact notes, max 180 words: WHAT THEY BUILD / AI-ML AT THE COMPANY / VISION / "
            "RECENT (1-2 dated items). Leave out anything you cannot verify. Use these notes in that company's emails."),
        "followup_instructions": writer.FOLLOWUP_SYSTEM,
        "result_file": str(HANDOFF / "write_results.json"),
        "result_format": {
            "research": {"<company name>": "<notes>"},
            "drafts": [{"job_id": "<from task>", "contact_id": 0, "subject": "<subject>", "body": "<body, no footer>"}],
            "followups": [{"parent_id": 0, "body": "<follow-up body, no footer>"}]},
        "candidate": profile.as_text(profile.load()),
        "research_needed": research_needed,
        "tasks": tasks,
        "followup_tasks": followups,
    }
    p = _dump("write_tasks.json", out)
    print(f"export-write: {len(tasks)} emails, {len(followups)} follow-ups, {len(research_needed)} companies to research -> {p}")
    if not tasks:
        print("  (no matched company has contacts without a draft yet - run `contacts` or `import-contacts` first)")
    return len(tasks)


def import_write(path=None):
    s = settings()
    con = db.connect()
    data = _load(path or HANDOFF / "write_results.json")
    for company, notes in (data.get("research") or {}).items():
        db.ensure_company(con, company)
        con.execute("UPDATE companies SET research=?, researched_at=? WHERE name=?", (notes, db.now(), company))
    made = rejected = 0
    existing = {r[0] for r in con.execute("SELECT contact_id FROM drafts WHERE contact_id IS NOT NULL")}
    for d in data.get("drafts", []):
        e = writer.Email(subject=d.get("subject", "").strip(), body=d.get("body", "").strip())
        cid = int(d.get("contact_id") or 0)
        if not (e.subject and e.body and cid) or cid in existing:
            rejected += 1
            print(f"  skipped draft for contact {cid}: empty or duplicate")
            continue
        issues = writer._problems(e)
        if issues:
            rejected += 1
            print(f"  rejected draft for contact {cid}: {', '.join(issues)} (fix and re-import)")
            continue
        body = re.sub(r"\n{3,}", "\n\n", e.body) + "\n\n" + writer.footer(s)
        con.execute("INSERT INTO drafts(job_id, contact_id, kind, subject, body, status, created_at) "
                    "SELECT ?, id, kind, ?, ?, 'pending', ? FROM contacts WHERE id=?",
                    (d.get("job_id"), e.subject, body, db.now(), cid))
        existing.add(cid)
        made += 1
    fups = 0
    for f in data.get("followups", []) or []:
        parent = con.execute("SELECT * FROM drafts WHERE id=? AND status='sent'", (f.get("parent_id"),)).fetchone()
        if not parent or not (f.get("body") or "").strip():
            continue
        subj = parent["subject"] if parent["subject"].lower().startswith("re:") else f"Re: {parent['subject']}"
        con.execute("INSERT INTO drafts(job_id, contact_id, kind, subject, body, status, parent_id, created_at) "
                    "VALUES(?,?,'followup',?,?,'pending',?,?)",
                    (parent["job_id"], parent["contact_id"], subj, f["body"].strip() + "\n\n" + writer.footer(s),
                     parent["id"], db.now()))
        fups += 1
    con.commit()
    print(f"import-write: {made} drafts + {fups} follow-ups queued for review, {rejected} rejected. Next: python hunt.py review")


# ---------------- contacts (no-API mode: found by web research) ----------------

CONTACT_RULES = (
    "For each company, find up to `want` real people currently working there, using web search only on public pages: "
    "the company's careers/team/about pages, engineering blog author pages, conference talks, press, GitHub profiles, and "
    "public LinkedIn profile titles shown in search results. Prefer, in order: a recruiter / talent acquisition / campus "
    "hiring person (India if possible), then an engineer or manager on an AI/ML/data team. Also find the company's email "
    "domain and its email format (e.g. {first}.{last}, {first}, {f}{last}) ONLY if you see evidence: real addresses of "
    "employees published on the web, or a reputable source stating the format. Never guess a format without evidence; "
    "leave email_pattern empty instead. Only give a person's email if it is published publicly as their work address; "
    "otherwise leave email empty (the script builds it from the pattern and marks it 'guessed'). No personal emails "
    "(gmail etc.), no phone numbers. Don't invent people: every person needs a source URL. If you find nobody, return "
    "an empty people list.")


def export_contacts(limit=15):
    s = settings()["contacts"]
    con = db.connect()
    want = s.get("min_contacts_per_company", 2)
    out_companies = []
    for t in con.execute("SELECT company, MAX(score) best FROM jobs WHERE status='matched' "
                         "GROUP BY company ORDER BY best DESC").fetchall():
        if len(out_companies) >= limit:
            break
        co = con.execute("SELECT * FROM companies WHERE name=?", (t["company"],)).fetchone()
        have = con.execute("SELECT COUNT(*) FROM contacts WHERE company=? AND verified!='invalid'",
                           (t["company"],)).fetchone()[0]
        if have >= want or (co and co["contacts_searched_at"]):
            continue
        job = con.execute("SELECT title, location FROM jobs WHERE company=? AND status='matched' ORDER BY score DESC LIMIT 1",
                          (t["company"],)).fetchone()
        out_companies.append({"company": t["company"], "domain": (co["domain"] if co else "") or "",
                              "known_email_pattern": (co["email_pattern"] if co else "") or "",
                              "want": want - have, "role": f"{job['title']} ({job['location']})"})
    out = {
        "instructions": CONTACT_RULES,
        "result_file": str(HANDOFF / "contacts_results.json"),
        "result_format": {"companies": [{"company": "<exact name>", "domain": "acme.com",
                                         "email_pattern": "{first}.{last} or empty", "pattern_evidence": "<url or empty>",
                                         "people": [{"name": "", "title": "", "email": "", "linkedin": "",
                                                     "source": "<url>"}]}]},
        "companies": out_companies,
    }
    p = _dump("contacts_tasks.json", out)
    print(f"export-contacts: {len(out_companies)} companies need contacts -> {p}")
    return len(out_companies)


def import_contacts(path=None):
    from . import contacts
    from .jobs import _domain
    con = db.connect()
    data = _load(path or HANDOFF / "contacts_results.json")
    added = guessed = no_email = 0
    for c in data.get("companies", []):
        name = (c.get("company") or "").strip()
        if not name:
            continue
        co = db.ensure_company(con, name, _domain(c.get("domain") or "") or None)
        pat = (c.get("email_pattern") or "").strip()
        if pat and "{" in pat and (c.get("pattern_evidence") or "").strip() and not co["email_pattern"]:
            con.execute("UPDATE companies SET email_pattern=? WHERE name=?", (pat, name))
            co = con.execute("SELECT * FROM companies WHERE name=?", (name,)).fetchone()
        for p in c.get("people", []) or []:
            pname = (p.get("name") or "").strip()
            if not pname or not (p.get("source") or "").strip():
                continue
            email, verified = (p.get("email") or "").strip(), "public"
            if email and email.split("@")[-1].lower() in ("gmail.com", "yahoo.com", "outlook.com", "hotmail.com"):
                email = ""
            if not email:
                parts = pname.split()
                email = contacts.guess_email(parts[0], parts[-1] if len(parts) > 1 else "", co["domain"], co["email_pattern"])
                verified = "guessed"
            if not email:
                no_email += 1
                print(f"  {name}: {pname} ({p.get('title', '')}) - no email and no known pattern  {p.get('linkedin') or p.get('source')}")
                continue
            if contacts.add_contact(con, name, pname, p.get("title", ""), email, "web", verified, p.get("linkedin", "")):
                added += 1
                guessed += verified == "guessed"
        con.execute("UPDATE companies SET contacts_searched_at=? WHERE name=?", (db.now(), name))
    con.commit()
    print(f"import-found-contacts: {added} contacts added ({guessed} guessed from pattern), {no_email} without email")
    if no_email:
        print("  People listed above have no email: message them on LinkedIn, or set the pattern with `hunt.py pattern`.")
