"""Find people to write to at matched companies.

Free sources, in order:
  1. Hunter.io free tier (domain search ~25/month, verifications ~50/month) - recruiters, managers, engineers
  2. GitHub org public members who list a public email (engineers -> referral asks)
  3. Manual CSV import from Chrome extensions / exports (Apollo, ContactOut, SignalHire, Hunter, Snov, Lusha...)
     -> python hunt.py import-contacts file.csv
     Rows with a name but no email get an address built from the company's email pattern (marked 'guessed').
"""
import csv
import re
import unicodedata

import requests

from . import db
from .config import env, no_api, settings, companies as company_list

TIMEOUT = 25

KIND_RULES = [
    ("recruiter", r"recruit|talent|\bhr\b|human resources|people (partner|ops|operations)|hiring|campus|university relations|sourc"),
    ("manager", r"manager|head of|director|\bvp\b|vice president|\bcto\b|founder|\blead\b|principal"),
    ("engineer", r"engineer|scientist|developer|\bsde\b|\bml\b|research|architect|programmer|data"),
]


def kind_of(title):
    t = (title or "").lower()
    for k, rx in KIND_RULES:
        if re.search(rx, t):
            return k
    return "other"


def _ascii(s):
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def guess_email(first, last, domain, pattern):
    f, l = re.sub(r"[^a-z]", "", _ascii(first)), re.sub(r"[^a-z]", "", _ascii(last))
    if not (f and domain and pattern):
        return ""
    if "{last}" in pattern or "{l}" in pattern:
        if not l:
            return ""
    local = pattern.replace("{first}", f).replace("{last}", l).replace("{f}", f[:1]).replace("{l}", l[:1])
    return f"{local}@{domain}"


def add_contact(con, company, name, title, email, source, verified, linkedin=""):
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        return False
    first = (name or "").split(" ")[0].strip().title() if name else ""
    cur = con.execute(
        "INSERT OR IGNORE INTO contacts(company, name, first_name, title, email, kind, source, verified, linkedin, added_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (company, name, first, title, email, kind_of(title), source, verified, linkedin, db.now()))
    con.commit()
    return cur.rowcount > 0


# ---------------- Hunter ----------------

def hunter_domain_search(con, company, domain):
    key = env("HUNTER_API_KEY")
    s = settings()["contacts"]
    if not key or db.usage(con, "hunter_search") >= s.get("hunter_monthly_searches", 25):
        return 0
    params = {"api_key": key, "limit": 10, "type": "personal"}
    if domain:
        params["domain"] = domain
    else:
        params["company"] = company
    r = requests.get("https://api.hunter.io/v2/domain-search", params=params, timeout=TIMEOUT)
    db.bump_usage(con, "hunter_search")
    if r.status_code != 200:
        print(f"    hunter {company}: HTTP {r.status_code} {r.text[:120]}")
        return 0
    d = r.json().get("data", {})
    dom = d.get("domain") or domain
    pattern = d.get("pattern")
    con.execute("UPDATE companies SET domain=COALESCE(NULLIF(domain,''), ?), email_pattern=? WHERE name=?",
                (dom, pattern, company))
    n = 0
    for e in d.get("emails", []):
        status = (e.get("verification") or {}).get("status") or ("high_confidence" if (e.get("confidence") or 0) >= 90 else "unknown")
        name = " ".join(x for x in (e.get("first_name"), e.get("last_name")) if x)
        n += add_contact(con, company, name, e.get("position") or "", e.get("value"), "hunter", status,
                         e.get("linkedin") or "")
    return n


def hunter_verify(con, email):
    key = env("HUNTER_API_KEY")
    if not key or db.usage(con, "hunter_verify") >= settings()["contacts"].get("hunter_monthly_verifications", 50):
        return None
    r = requests.get("https://api.hunter.io/v2/email-verifier", params={"email": email, "api_key": key}, timeout=60)
    db.bump_usage(con, "hunter_verify")
    if r.status_code != 200:
        return None
    return (r.json().get("data") or {}).get("status")  # valid | invalid | accept_all | webmail | disposable | unknown


# ---------------- GitHub ----------------

def github_engineers(con, company, org, want=3):
    token = env("GITHUB_TOKEN")
    h = {"Accept": "application/vnd.github+json", "User-Agent": "job-hunt-script"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    r = requests.get(f"https://api.github.com/orgs/{org}/public_members?per_page=60", headers=h, timeout=TIMEOUT)
    if r.status_code != 200:
        return 0
    locs = [x.lower() for x in settings()["search"].get("locations", [])]
    n = 0
    for m in r.json():
        if n >= want:
            break
        u = requests.get(m["url"], headers=h, timeout=TIMEOUT)
        if u.status_code != 200:
            continue
        u = u.json()
        if not u.get("email") or not u.get("name"):
            continue
        loc = (u.get("location") or "").lower()
        if locs and loc and not any(l in loc for l in locs):
            continue
        n += add_contact(con, company, u["name"], (u.get("bio") or "Engineer")[:120] + " (GitHub)", u["email"],
                         "github", "public_profile", u.get("html_url", ""))
    return n


# ---------------- Manual import ----------------

HEADER_MAP = {
    "email": ["email", "email address", "work email", "business email", "emails", "e-mail", "value"],
    "name": ["name", "full name", "contact name", "person name"],
    "first": ["first name", "first_name", "firstname", "given name"],
    "last": ["last name", "last_name", "lastname", "surname", "family name"],
    "title": ["title", "job title", "position", "designation", "role", "headline"],
    "company": ["company", "company name", "organization", "account name", "employer", "current company"],
    "domain": ["domain", "company domain", "website", "company website", "company url"],
    "linkedin": ["linkedin", "linkedin url", "person linkedin url", "linkedin profile", "profile url"],
}


def _col(row, field):
    low = {k.strip().lower(): v for k, v in row.items() if k}
    for h in HEADER_MAP[field]:
        if low.get(h):
            return low[h].strip()
    return ""


def import_csv(path):
    from .jobs import _domain
    con = db.connect()
    added = guessed = skipped = 0
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            company = _col(row, "company")
            if not company:
                skipped += 1
                continue
            name = _col(row, "name") or " ".join(x for x in (_col(row, "first"), _col(row, "last")) if x)
            dom = _domain(_col(row, "domain"))
            c = db.ensure_company(con, company, dom or None)
            email, verified = _col(row, "email").split(",")[0].split(";")[0].strip(), "imported"
            if not email:
                parts = name.split()
                email = guess_email(parts[0] if parts else "", parts[-1] if len(parts) > 1 else "",
                                    c["domain"], c["email_pattern"])
                verified = "guessed"
                if email:
                    v = hunter_verify(con, email)
                    verified = v or "guessed"
                    if v == "invalid":
                        email = ""
            if email and add_contact(con, company, name, _col(row, "title"), email, "import", verified, _col(row, "linkedin")):
                added += 1
                guessed += verified == "guessed"
            else:
                skipped += 1
    print(f"import: {added} contacts added ({guessed} with guessed emails), {skipped} skipped "
          f"(duplicates, no company, or no email/pattern)")
    if skipped:
        print("  tip: rows without email need the company's pattern - run `python hunt.py pattern <company> '{first}.{last}' <domain>`")


# ---------------- Auto-find for matched companies ----------------

def run():
    if no_api():
        print("contacts: no_api is on, so Hunter/GitHub are skipped. /hunt finds contacts by web research "
              "(export-contacts -> import-found-contacts); you can also use import-contacts with a CSV.")
        return
    s = settings()["contacts"]
    con = db.connect()
    orgs = {c["name"]: c.get("github_org") for c in company_list() if c.get("github_org")}
    targets = con.execute(
        "SELECT company, MAX(score) best FROM jobs WHERE status='matched' GROUP BY company ORDER BY best DESC").fetchall()
    found = 0
    for t in targets:
        comp = con.execute("SELECT * FROM companies WHERE name=?", (t["company"],)).fetchone()
        have = con.execute("SELECT COUNT(*) FROM contacts WHERE company=? AND verified NOT IN ('invalid')",
                           (t["company"],)).fetchone()[0]
        if have >= s.get("min_contacts_per_company", 2) or (comp and comp["contacts_searched_at"]):
            continue
        n = hunter_domain_search(con, t["company"], comp["domain"] if comp else "")
        if t["company"] in orgs:
            n += github_engineers(con, t["company"], orgs[t["company"]])
        con.execute("UPDATE companies SET contacts_searched_at=? WHERE name=?", (db.now(), t["company"]))
        con.commit()
        found += n
        print(f"  {t['company']}: +{n} contacts")
    left = s.get("hunter_monthly_searches", 25) - db.usage(con, "hunter_search")
    no_contacts = [t["company"] for t in targets if not con.execute(
        "SELECT 1 FROM contacts WHERE company=? AND verified!='invalid'", (t["company"],)).fetchone()]
    print(f"contacts: +{found} new. Hunter searches left this month: {max(0, left)}")
    if no_contacts:
        print("  Matched companies with NO contacts yet (find people with a Chrome extension, export CSV, then import-contacts):")
        for c in no_contacts[:25]:
            print(f"    - {c}")
