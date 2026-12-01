"""Job discovery from free/legit sources.

- Greenhouse / Lever / Ashby public job-board APIs (no key, unlimited) for companies in companies.yaml
- JSearch (RapidAPI, free tier) - aggregates Google Jobs, which indexes LinkedIn, Naukri, Indeed, Glassdoor...
- Adzuna India (free key)
"""
import html
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from . import db
from .config import companies, env, settings

UA = {"User-Agent": "job-hunt-script/1.0"}
TIMEOUT = 60


def _text(h):
    if not h:
        return ""
    return BeautifulSoup(html.unescape(h), "html.parser").get_text(" ", strip=True)


def _domain(url):
    if not url:
        return ""
    host = urlparse(url if "//" in url else "https://" + url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def greenhouse(slug):
    r = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true", headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    for j in r.json().get("jobs", []):
        yield dict(ext=str(j["id"]), title=j.get("title", ""), location=(j.get("location") or {}).get("name", ""),
                   url=j.get("absolute_url", ""), description=_text(j.get("content")), posted_at=j.get("updated_at", ""))


def lever(slug):
    r = requests.get(f"https://api.lever.co/v0/postings/{slug}?mode=json", headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    for j in r.json():
        c = j.get("categories") or {}
        yield dict(ext=j["id"], title=j.get("text", ""), location=c.get("location", "") or "",
                   url=j.get("hostedUrl", ""), description=j.get("descriptionPlain", "") or _text(j.get("description")),
                   posted_at=str(j.get("createdAt", "")))


def ashby(slug):
    r = requests.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    for j in r.json().get("jobs", []):
        loc = j.get("location", "") or ""
        if j.get("isRemote"):
            loc = f"{loc} (Remote)"
        yield dict(ext=j["id"], title=j.get("title", ""), location=loc, url=j.get("jobUrl", ""),
                   description=j.get("descriptionPlain", "") or _text(j.get("descriptionHtml")),
                   posted_at=j.get("publishedAt", ""))


ATS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby}


def jsearch(query, key, country):
    r = requests.get("https://jsearch.p.rapidapi.com/search", timeout=TIMEOUT, params={
        "query": query, "page": 1, "num_pages": 1, "country": country, "date_posted": "week"},
        headers={"X-RapidAPI-Key": key, "X-RapidAPI-Host": "jsearch.p.rapidapi.com"})
    r.raise_for_status()
    for j in r.json().get("data", []) or []:
        loc = ", ".join(x for x in (j.get("job_city"), j.get("job_state"), j.get("job_country")) if x)
        if j.get("job_is_remote"):
            loc += " (Remote)"
        yield dict(ext=j["job_id"], company=j.get("employer_name", ""), domain=_domain(j.get("employer_website")),
                   title=j.get("job_title", ""), location=loc, url=j.get("job_apply_link", ""),
                   description=j.get("job_description", ""), posted_at=j.get("job_posted_at_datetime_utc", ""),
                   via=j.get("job_publisher", ""))


def adzuna(query, app_id, app_key):
    r = requests.get("https://api.adzuna.com/v1/api/jobs/in/search/1", timeout=TIMEOUT, params={
        "app_id": app_id, "app_key": app_key, "what": query, "results_per_page": 50, "max_days_old": 14,
        "content-type": "application/json"})
    r.raise_for_status()
    for j in r.json().get("results", []):
        yield dict(ext=str(j["id"]), company=(j.get("company") or {}).get("display_name", ""), domain="",
                   title=j.get("title", ""), location=(j.get("location") or {}).get("display_name", ""),
                   url=j.get("redirect_url", ""), description=_text(j.get("description")), posted_at=j.get("created", ""))


def _has(text, words):
    """Whole-word / whole-phrase match, so 'intern' doesn't hit 'internal' and 'ai' doesn't hit 'said'."""
    t = text.lower()
    return any(re.search(r"(?<![a-z0-9])" + re.escape(w.lower()) + r"(?![a-z0-9])", t) for w in words)


TECH_TITLE = ["engineer", "engineering", "developer", "scientist", "science", "research", "researcher", "software",
              "sde", "data", "analytics", "technology", "tech", "programmer", "applied"]


def location_ok(loc, f):
    loc = loc or ""
    if not loc.strip():
        return True  # unknown -> let the AI matcher judge from the description
    if _has(loc, f.get("locations", [])):
        return True
    return f.get("remote_ok", True) and _has(loc, ["remote", "anywhere"]) and not _has(loc, f.get("exclude_remote_regions", []))


def prefilter(job, s):
    """Cheap gate before spending AI tokens. Looks at title + location field only (descriptions are full of boilerplate)."""
    f = s["search"]
    title = job["title"]
    if f.get("exclude_title") and _has(title, f["exclude_title"]):
        return False
    if f.get("level_title") and not _has(title, f["level_title"]):
        return False
    kw = f.get("keywords", [])
    if kw and not (_has(title, kw) or (_has(title, TECH_TITLE) and _has(job["description"][:6000], kw))):
        return False
    return location_ok(job["location"], f)


def discover(check_only=False):
    s = settings()
    con = db.connect()
    seen = {r["id"] for r in con.execute("SELECT id FROM jobs")}
    excluded = [x.lower() for x in s["search"].get("exclude_companies", [])]
    found = kept = 0
    raw = []

    boards = [c for c in companies() if (c.get("ats") or "").lower() in ATS and c.get("slug")]

    def fetch(c):
        ats, slug = c["ats"].lower(), c["slug"]
        try:
            return c, list(ATS[ats](slug)), None
        except (requests.RequestException, ValueError) as e:
            return c, [], f"{e.__class__.__name__}: {str(e)[:80]}"

    with ThreadPoolExecutor(max_workers=8) as ex:
        for c, jobs, err in ex.map(fetch, boards):
            ats, slug = c["ats"].lower(), c["slug"]
            if err:
                print(f"  FAIL {c['name']:<22} {ats}:{slug}  ({err})")
                continue
            if check_only:
                print(f"  ok   {c['name']:<22} {ats}:{slug}  ({len(jobs)} open roles)")
                continue
            for j in jobs:
                j.update(company=c["name"], domain=c.get("domain", ""), via=ats)
                raw.append((f"{ats}:{slug}:{j['ext']}", j))
    if check_only:
        return

    key = env("RAPIDAPI_KEY")
    if key:
        for q in s["search"]["queries"]:
            try:
                for j in jsearch(q, key, s["search"].get("country", "in")):
                    raw.append((f"jsearch:{j['ext']}", j))
                db.bump_usage(con, "jsearch")
            except requests.RequestException as e:
                print(f"  jsearch '{q}' failed: {e}")
    aid, akey = env("ADZUNA_APP_ID"), env("ADZUNA_APP_KEY")
    if aid and akey:
        for q in s["search"]["queries"]:
            try:
                raw.extend((f"adzuna:{j['ext']}", j) for j in adzuna(q, aid, akey))
            except requests.RequestException as e:
                print(f"  adzuna '{q}' failed: {e}")

    titles_seen = set()
    for jid, j in raw:
        found += 1
        if jid in seen or not j.get("company") or j["company"].lower() in excluded:
            continue
        dedupe = (j["company"].lower(), re.sub(r"\W+", " ", j["title"].lower()).strip())
        if dedupe in titles_seen:
            continue
        titles_seen.add(dedupe)
        seen.add(jid)
        status = "new" if prefilter(j, s) else "rejected"
        con.execute("INSERT OR IGNORE INTO jobs(id, source, company, domain, title, location, url, description, posted_at, "
                    "found_at, status, match_reason) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (jid, j.get("via", ""), j["company"], j.get("domain", ""), j["title"], j["location"], j["url"],
                     j["description"][:12000], j.get("posted_at", ""), db.now(), status,
                     None if status == "new" else "keyword prefilter"))
        if status == "new":
            kept += 1
            db.ensure_company(con, j["company"], j.get("domain"))
    con.commit()
    print(f"discover: {found} listings scanned, {kept} new candidates queued for matching")
