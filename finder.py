"""Startup vs big company, published contact discovery on the company's own site, and LinkedIn search links."""
import re
from urllib.parse import quote_plus, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from hunt.config import env
from jobs import BAD_EMAIL, EMAIL

UA = "job-outreach/1.0 (personal job search; respects robots.txt)"
BIG_AT = 40  # a company with this many open roles in the fetch is treated as big
JOB_HOSTS = ("greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "himalayas.app", "remotive.com", "jobicy.com",
             "arbeitnow.com", "ycombinator.com", "linkedin.com", "indeed.", "adzuna.", "smartrecruiters.com", "github.com",
             "workatastartup.com", "wellfound.com", "notion.site", "google.com", "forms.gle", "typeform.com")
PAGES = ["", "careers", "jobs", "contact", "about", "team", "company"]
GOOD = ["careers", "career", "jobs", "hiring", "talent", "recruiting", "people", "join", "founders", "founder", "hr",
        "team", "hello", "hi", "contact", "info"]


def is_big(job: dict) -> bool:
    return job.get("company_jobs", 0) >= BIG_AT


def _host(url: str) -> str:
    h = urlparse(url if "//" in url else "https://" + url).netloc.lower()
    return h[4:] if h.startswith("www.") else h


def domain(job: dict) -> str:
    for u in [job.get("website", "")] + re.findall(r"https?://[^\s\"'<>)]+", job["description"][:3000]) + [job["url"]]:
        h = _host(u) if u else ""
        if h and "." in h and not any(x in h for x in JOB_HOSTS):
            return h
    return ""


def _root(d: str) -> str:
    parts = d.split(".")
    return ".".join(parts[-3:] if len(parts) > 2 and parts[-2] in ("co", "com", "org", "ac", "net") else parts[-2:])


def _ours(e: str, root: str) -> bool:
    local, _, dom = e.partition("@")
    return (dom == root or dom.endswith("." + root)) and not BAD_EMAIL.search(local) and not BAD_EMAIL.search(e)


def _best(found: dict[str, str]) -> tuple[str, str]:
    e = min(found, key=lambda e: GOOD.index(e.split("@")[0]) if e.split("@")[0] in GOOD else len(GOOD))
    return e, found[e]


def _crawl(d: str) -> dict[str, str]:
    """Emails at the company's own domain published on its own site (robots.txt respected)."""
    base, root = f"https://{d}", _root(d)
    rp = RobotFileParser()
    try:
        r = httpx.get(base + "/robots.txt", headers={"User-Agent": UA}, timeout=8, follow_redirects=True)
        rp.parse(r.text.splitlines() if r.status_code == 200 else [])
    except httpx.HTTPError:
        rp.parse([])
    found: dict[str, str] = {}
    for p in PAGES:
        url = f"{base}/{p}"
        if not rp.can_fetch(UA, url):
            continue
        try:
            r = httpx.get(url, headers={"User-Agent": UA}, timeout=8, follow_redirects=True)
        except httpx.HTTPError:
            continue
        if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
            continue
        for m in EMAIL.finditer(re.sub(r"(?i)mailto:", " ", r.text)):
            e = m.group(0).lower().strip(".")
            if _ours(e, root):
                found.setdefault(e, str(r.url))
    return found


def _github_org(company: str) -> tuple[str, str]:
    """(website domain, published org email) from the company's GitHub organisation. Needs GITHUB_TOKEN."""
    token = env("GITHUB_TOKEN")
    if not token:
        return "", ""
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": UA}
    want = re.sub(r"\W", "", company.lower())
    try:
        r = httpx.get("https://api.github.com/search/users", params={"q": f"{company} type:org", "per_page": 5},
                      headers=h, timeout=8)
        for it in (r.json().get("items") or []) if r.status_code == 200 else []:
            o = httpx.get(it["url"], headers=h, timeout=8).json()
            if want and want in re.sub(r"\W", "", f"{o.get('login', '')} {o.get('name') or ''}".lower()):
                return (_host(o["blog"]) if o.get("blog") else ""), (o.get("email") or "").lower()
    except (httpx.HTTPError, ValueError, KeyError):
        pass
    return "", ""


def _tavily(company: str, root: str) -> dict[str, str]:
    key = env("TAVILY_API_KEY")
    if not key:
        return {}
    try:
        r = httpx.post("https://api.tavily.com/search", timeout=20, headers={"Authorization": f"Bearer {key}"},
                       json={"query": f"{company} careers jobs hiring contact email", "max_results": 5,
                             "include_domains": [root]})
        results = r.json().get("results", []) if r.status_code == 200 else []
    except (httpx.HTTPError, ValueError):
        return {}
    found: dict[str, str] = {}
    for it in results:
        for m in EMAIL.finditer(it.get("content", "")):
            e = m.group(0).lower().strip(".")
            if _ours(e, root):
                found.setdefault(e, it.get("url", ""))
    return found


def _hunter(root: str) -> dict[str, str]:
    """Generic addresses Hunter has seen published on the web, with the page it saw each on. Guessed ones are dropped."""
    key = env("HUNTER_API_KEY")
    if not key:
        return {}
    try:
        r = httpx.get("https://api.hunter.io/v2/domain-search", timeout=15,
                      params={"domain": root, "type": "generic", "limit": 10, "api_key": key})
        emails = (r.json().get("data") or {}).get("emails", []) if r.status_code == 200 else []
    except (httpx.HTTPError, ValueError):
        return {}
    found: dict[str, str] = {}
    for e in emails:
        src = [s.get("uri") for s in e.get("sources") or [] if s.get("uri")]
        v = (e.get("value") or "").lower()
        if src and v and _ours(v, root):
            found[v] = src[0]
    return found


def find_contact(job: dict) -> tuple[str, str]:
    """Returns (email, page_url) for an address published on the web for this company, or ("", reason).

    Order: the company's own site, then (only with the user's keys) its GitHub organisation, Tavily search restricted
    to the company's domain, and Hunter's published generic addresses. Every result carries the page it was found on.
    """
    d = domain(job)
    gh_site, gh_email = _github_org(job["company"]) if not d or env("GITHUB_TOKEN") else ("", "")
    d = d or gh_site
    if not d:
        return "", "no company website found in the posting"
    root = _root(d)
    if gh_email and _ours(gh_email, root):
        return gh_email, f"github.com organisation profile of {job['company']}"
    for step in (lambda: _crawl(d), lambda: _tavily(job["company"], root), lambda: _hunter(root)):
        found = step()
        if found:
            return _best(found)
    return "", f"no published email for {d}"


def linkedin_links(company: str, title: str) -> dict[str, str]:
    team = "machine learning engineer" if re.search(r"(?i)\b(ml|machine learning|ai|data)\b", title) else "software engineer"
    s = "https://www.linkedin.com/search/results/people/?keywords="
    return {"Recruiters": s + quote_plus(f"{company} recruiter"),
            "University / campus recruiters": s + quote_plus(f"{company} university recruiter"),
            f"{team.title()}s (for a referral)": s + quote_plus(f"{company} {team}")}
