"""Job sources other than X-ray: public ATS job boards, pasted links, and job-alert emails (IMAP)."""
import email
import html
import imaplib
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from email.utils import parseaddr
from urllib.parse import unquote, urlparse

import httpx
import yaml
from bs4 import BeautifulSoup

import xray
from hunt.config import ROOT, env, settings

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/130.0 Safari/537.36"}
COMPANIES = ROOT / "companies.yaml"


def text_of(h: str | None) -> str:
    return BeautifulSoup(html.unescape(h or ""), "html.parser").get_text(" ", strip=True) if h else ""


# ---------- ATS boards ----------

def _gh(c: httpx.Client, slug: str, q: str = "") -> list[dict]:
    r = c.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
    r.raise_for_status()
    return [{"title": j.get("title", ""), "location": (j.get("location") or {}).get("name", ""),
             "url": j.get("absolute_url", ""), "description": "",
             "posted_at": j.get("first_published") or j.get("updated_at", ""),
             "ats_id": str(j.get("id", ""))} for j in r.json().get("jobs", [])]


def _lever(c: httpx.Client, slug: str, q: str = "") -> list[dict]:
    r = c.get(f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json"})
    r.raise_for_status()
    out = []
    for j in r.json():
        cat = j.get("categories") or {}
        out.append({"title": j.get("text", ""), "location": cat.get("location", "") or "",
                    "url": j.get("hostedUrl", ""), "description": (j.get("descriptionPlain") or "")[:12000],
                    "posted_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime((j.get("createdAt") or 0) / 1000)),
                    "remote": j.get("workplaceType") == "remote", "type_hint": cat.get("commitment", "")})
    return out


def _ashby(c: httpx.Client, slug: str, q: str = "") -> list[dict]:
    r = c.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    r.raise_for_status()
    return [{"title": j.get("title", ""), "location": j.get("location", "") or "", "url": j.get("jobUrl", ""),
             "description": (j.get("descriptionPlain") or "")[:12000], "posted_at": j.get("publishedAt") or "",
             "remote": bool(j.get("isRemote")), "type_hint": j.get("employmentType", "")}
            for j in r.json().get("jobs", []) if j.get("isListed", True)]


def _sr(c: httpx.Client, slug: str, q: str = "") -> list[dict]:
    """SmartRecruiters public postings API (keyword search runs on their side)."""
    out, offset = [], 0
    while offset < 300:
        r = c.get(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings",
                  params={"q": q, "limit": 100, "offset": offset})
        r.raise_for_status()
        j = r.json()
        for x in j.get("content", []):
            loc = x.get("location") or {}
            out.append({"title": x.get("name", ""), "url": f"https://jobs.smartrecruiters.com/{slug}/{x.get('id')}",
                        "location": ", ".join(v for v in (loc.get("city"), loc.get("country", "").upper()) if v),
                        "remote": bool(loc.get("remote")), "description": "", "posted_at": x.get("releasedDate") or "",
                        "type_hint": (x.get("typeOfEmployment") or {}).get("label", "")})
        offset += 100
        if offset >= (j.get("totalFound") or 0):
            break
    return out


def _recruitee(c: httpx.Client, slug: str, q: str = "") -> list[dict]:
    r = c.get(f"https://{slug}.recruitee.com/api/offers/")
    r.raise_for_status()
    return [{"title": x.get("title", ""), "url": x.get("careers_url", ""), "remote": bool(x.get("remote")),
             "location": x.get("location", "") or ", ".join(v for v in (x.get("city"), x.get("country")) if v),
             "description": text_of(x.get("description"))[:12000], "posted_at": x.get("published_at") or "",
             "type_hint": x.get("employment_type_code", "")} for x in r.json().get("offers", [])]


def _oracle(c: httpx.Client, slug: str, q: str = "") -> list[dict]:
    """Oracle Recruiting Cloud (used by many banks and large firms). slug = 'host|siteNumber'."""
    host, site = slug.split("|", 1)
    kw = re.sub(r'["\\]', "", q)[:80]
    finder = f"findReqs;siteNumber={site},facetsList=NONE,limit=200" + (f',keyword="{kw}"' if kw else "")
    r = c.get(f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions",
              params={"onlyData": "true", "expand": "requisitionList", "finder": finder}, headers={"Accept": "application/json"})
    r.raise_for_status()
    items = r.json().get("items") or [{}]
    return [{"title": x.get("Title", ""), "location": x.get("PrimaryLocation", "") or "",
             "url": f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{x.get('Id')}",
             "description": (x.get("ShortDescriptionStr") or "")[:4000], "posted_at": x.get("PostedDate") or "",
             "remote": bool(re.search(r"(?i)remote", x.get("WorkplaceType") or ""))}
            for x in items[0].get("requisitionList", []) or []]


def _amazon_brand(legal: str) -> str:
    """'Amazon EU SARL (Spain Branch) - C16' -> 'Amazon'; subsidiaries keep their own name ('Annapurna Labs', 'Twitch')."""
    if re.search(r"(?i)\b(amazon|amzn|aws)\b", legal or "") or not legal:
        return "Amazon"
    return re.sub(r"(?i)\s*(\(.*?\)|,?\s*(inc|llc|ltd|limited|gmbh|s\.?a\.?r\.?l)\.?|-\s*[A-Z]\d+)\s*", " ", legal).strip(" .,-")


def _amazon(c: httpx.Client, slug: str = "amazon", q: str = "") -> list[dict]:
    """amazon.jobs public search (Amazon and its subsidiaries: AWS, Twitch, Zoox, ...). Keyword search on their side."""
    out = []
    for offset in range(0, 500, 100):
        r = c.get("https://www.amazon.jobs/en/search.json", params={"base_query": q, "result_limit": 100, "offset": offset})
        r.raise_for_status()
        js = r.json().get("jobs") or []
        for x in js:
            desc = " ".join(text_of(x.get(k)) for k in ("description", "basic_qualifications", "preferred_qualifications"))
            out.append({"title": x.get("title", ""), "url": "https://www.amazon.jobs" + (x.get("job_path") or ""),
                        "location": x.get("normalized_location") or x.get("location") or "",
                        "description": desc[:12000], "posted_at": x.get("posted_date", ""),
                        "company_name": _amazon_brand(x.get("company_name", ""))})
        if len(js) < 100:
            break
    return out


# Employers with their own public job search, always included in "Company boards".
PINNED = [{"name": "Amazon", "ats": "amazon", "slug": "amazon"},
          {"name": "JPMorgan Chase", "ats": "oracle", "slug": "jpmc.fa.oraclecloud.com|CX_1001"}]

# Workday, Workable and Eightfold also have JSON endpoints, but they answer automated clients with 429/403, so those
# employers are found through X-ray search (their posting pages are indexed) instead of direct calls.
ATS = {"greenhouse": _gh, "lever": _lever, "ashby": _ashby, "smartrecruiters": _sr, "recruitee": _recruitee,
       "oracle": _oracle, "amazon": _amazon}
LEARNED = ROOT / "data" / "companies_learned.yaml"


def _load(p) -> list[dict]:
    try:
        return (yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("companies", []) or []
    except OSError:
        return []


def companies() -> list[dict]:
    """companies.yaml plus boards learned from job links seen in X-ray / pasted links / alerts."""
    out, seen = [], set()
    for c in PINNED + _load(COMPANIES) + _load(LEARNED):
        k = (c.get("ats"), str(c.get("slug", "")).lower())
        if k not in seen:
            seen.add(k)
            out.append(c)
    return out


def board_of(url: str) -> tuple[str, str] | None:
    """(ats, slug) of a job URL on a board this app can read directly, else None."""
    for ats, rx in SLUG_RX.items():
        m = re.search(rx, url or "")
        if m:
            slug = "|".join(m.groups()) if ats == "oracle" else unquote(m.group(1))
            if slug.lower() not in ("embed", "jobs", "api", "www", "careers"):
                return ats, slug
    return None


_learn_lock = __import__("threading").Lock()


def learn(jobs: list[dict]) -> int:
    """Remember every company whose board we can read directly, so 'Company boards' searches it from now on."""
    have = {(c.get("ats"), str(c.get("slug", "")).lower()) for c in companies()}
    new = []
    for j in jobs:
        b = board_of(j.get("url", ""))
        if b and (b[0], b[1].lower()) not in have:
            have.add((b[0], b[1].lower()))
            new.append({"name": j.get("company") or b[1], "ats": b[0], "slug": b[1]})
    if new:
        with _learn_lock:
            LEARNED.parent.mkdir(parents=True, exist_ok=True)
            cur = _load(LEARNED)
            LEARNED.write_text("# Boards learned automatically from job links. Safe to delete.\n" + yaml.safe_dump(
                {"companies": cur + new}, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return len(new)


def title_ok(title: str, keywords: str, roles: list[str]) -> bool:
    t = title.lower()
    words = [w for w in re.split(r"[,\s]+", keywords.lower()) if w and w not in ("intern", "internship")]
    if words and not all(re.search(rf"(?<![a-z]){re.escape(w)}", t) for w in words[:3]):
        return False
    intern = bool(re.search(r"\b(intern|internship|co-?op|trainee|apprentice|werkstudent|praktikum|stagiaire|"
                            r"summer (analyst|associate|program)|industrial placement|placement year|off-?cycle)\b", t))
    if "Internship" in roles and not (set(roles) - {"Internship"}):
        return intern
    return True


BOARD_CACHE = ROOT / "data" / "boards_cache.json.gz"
BOARD_TTL = 6 * 3600
KEYWORD_ATS = {"oracle", "smartrecruiters", "amazon"}      # these search on their side, so their cache is per keyword
STUDENT_TITLE = re.compile(r"(?i)(intern|internship|co-?op|graduate|grad|junior|entry|trainee|apprentice|student|"
                           r"associate|werkstudent|praktik|stage|fresher|early career|university)")
_cache_lock = __import__("threading").Lock()
_board_mem: dict = {}


def _board_cache() -> dict:
    """{key: {"t": epoch, "jobs": [...]}} shared by all users (public job boards only)."""
    import gzip
    with _cache_lock:
        if not _board_mem:
            try:
                _board_mem.update(json.loads(gzip.decompress(BOARD_CACHE.read_bytes())))
            except (OSError, ValueError):
                pass
        return _board_mem


def _save_board_cache() -> None:
    import gzip
    with _cache_lock:
        now = time.time()
        keep = {k: v for k, v in _board_mem.items() if now - v["t"] < BOARD_TTL * 4}
        BOARD_CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = BOARD_CACHE.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(json.dumps(keep).encode(), 5))
        tmp.replace(BOARD_CACHE)


def _slim(j: dict) -> dict:
    """What the cache keeps per job: descriptions only for student / early-career titles (they feed eligibility)."""
    d = j.get("description", "") if STUDENT_TITLE.search(j.get("title", "")) else ""
    return {k: v for k, v in (j | {"description": d[:3000]}).items() if v not in ("", None, False)}


def fetch_boards(keywords: str, roles: list[str], prog=lambda f, m: None, limit_secs: float = 55,
                 kinds: set | None = None, max_age: float = BOARD_TTL) -> tuple[list[dict], dict]:
    """Search every company board. Boards fetched in the last 6 h come from the cache; the time limit is spent on the
    rest (slowest kinds first), so every search covers more until all boards are fresh."""
    t0 = time.time()
    cos = [c for c in companies() if c.get("ats") in ATS and (not kinds or c["ats"] in kinds)]
    cache = _board_cache()
    kw = keywords.strip().lower()

    def key(c):
        return f"{c['ats']}|{c['slug']}" + (f"|{kw}|{','.join(sorted(roles))}" if c["ats"] in KEYWORD_ATS else "")
    fresh = [c for c in cos if key(c) in cache and t0 - cache[key(c)]["t"] < max_age]
    stale = [c for c in cos if not (key(c) in cache and t0 - cache[key(c)]["t"] < max_age)]
    slow_first = {"amazon": 0, "oracle": 0, "lever": 1, "ashby": 2, "smartrecruiters": 3}
    stale.sort(key=lambda c: (key(c) in cache, slow_first.get(c["ats"], 9)))   # never-fetched first, then slow kinds
    out, failed, total, done, late = [], [], 0, 0, 0

    def take(c, js):
        nonlocal total
        total += len(js)
        for j in js:
            if j.get("title") and j.get("url") and title_ok(j["title"], keywords, roles):
                loc = j.get("location") or ""
                mode = "Remote" if j.get("remote") or re.search(r"(?i)remote", loc) else                     "Hybrid" if re.search(r"(?i)hybrid", loc) else "Onsite"
                out.append({"description": "", "posted_at": ""} | j | {
                    "company": j.get("company_name") or c["name"], "mode": mode, "source": f"board · {c['ats']}", "site": c["ats"],
                    "location": loc or "See post"})
    for c in fresh:
        take(c, cache[key(c)]["jobs"])
    prog(0.05, f"{len(fresh)} boards from the last 6 h · fetching {len(stale)}")
    client = httpx.Client(timeout=15, headers=UA, limits=httpx.Limits(max_connections=120, max_keepalive_connections=120))

    # boards that search on their side get the role word too, so intern roles aren't buried under full-time ones
    role_q = " ".join(x for x in (keywords.strip(), "intern" if roles == ["Internship"] else "") if x)

    def one(c):
        return c, ATS[c["ats"]](client, c["slug"], role_q if c["ats"] in KEYWORD_ATS else keywords)
    ex = ThreadPoolExecutor(max_workers=120)
    futs = [ex.submit(one, c) for c in stale]
    left = max(5.0, limit_secs - (time.time() - t0))
    try:
        for f in as_completed(futs, timeout=left):
            done += 1
            try:
                c, js = f.result()
            except Exception as e:
                failed.append(str(e)[:80])
                continue
            cache[key(c)] = {"t": time.time(), "jobs": [_slim(j) for j in js]}
            take(c, js)
            if done % 100 == 0:
                prog(0.05 + 0.95 * done / max(1, len(futs)), f"{len(fresh) + done}/{len(cos)} boards · {len(out)} matching jobs")
    except TimeoutError:
        late = len(futs) - done
    ex.shutdown(wait=False, cancel_futures=True)
    if done:
        _save_board_cache()
    return out, {"companies": len(cos), "from_cache": len(fresh), "fetched": done - len(failed), "jobs_on_boards": total,
                 "matching": len(out), "failed": len(failed), "not_reached_in_time": late,
                 "secs": round(time.time() - t0, 1)}


def greenhouse_description(url: str) -> str:
    m = re.search(r"greenhouse\.io/([^/]+)/jobs/(\d+)", url) or re.search(r"for=([^&]+).*?token=(\d+)", url)
    if not m:
        return ""
    r = httpx.get(f"https://boards-api.greenhouse.io/v1/boards/{m.group(1)}/jobs/{m.group(2)}", timeout=15)
    return text_of(r.json().get("content")) if r.status_code == 200 else ""


# ---------- companies.yaml builder ----------

LISTINGS = ["https://raw.githubusercontent.com/SimplifyJobs/Summer2026-Internships/dev/.github/scripts/listings.json",
            "https://raw.githubusercontent.com/SimplifyJobs/New-Grad-Positions/dev/.github/scripts/listings.json"]
SLUG_RX = {"greenhouse": r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_app\?for=)?([A-Za-z0-9_-]+)",
           "lever": r"jobs\.lever\.co/([A-Za-z0-9_.-]+)", "ashby": r"jobs\.ashbyhq\.com/([A-Za-z0-9_.%-]+)",
           "smartrecruiters": r"jobs\.smartrecruiters\.com/([A-Za-z0-9_-]+)/\d",
           "recruitee": r"//([a-z0-9-]+)\.recruitee\.com/",
           "oracle": r"//([a-z0-9-]+\.fa(?:\.[a-z0-9-]+)*\.oraclecloud\.com)/hcmUI/CandidateExperience/[^/]+/sites/([A-Za-z0-9_]+)"}


def build_companies(log=print) -> int:
    """Collect candidate (ats, slug) pairs from public listings, keep the ones whose board API answers with jobs."""
    cand: dict[tuple[str, str], str] = {}
    for c in companies():
        if c.get("ats") in ATS:
            cand[(c["ats"], c["slug"].lower())] = c["name"]
    for u in LISTINGS:
        try:
            rows = httpx.get(u, timeout=120, follow_redirects=True).json()
        except (httpx.HTTPError, ValueError) as e:
            log(f"skip {u}: {e}")
            continue
        for x in rows:
            b = board_of(x.get("url") or "")
            if b:
                cand.setdefault((b[0], b[1] if b[0] == "oracle" else b[1].lower()), x.get("company_name") or b[1])
    log(f"{len(cand)} candidate boards; verifying")
    ok = []
    with httpx.Client(timeout=15, headers=UA, limits=httpx.Limits(max_connections=64)) as client:
        def check(k):
            ats, slug = k
            try:
                return k, len(ATS[ats](client, slug, ""))
            except Exception:
                return k, -1
        with ThreadPoolExecutor(max_workers=48) as ex:
            for (ats, slug), n in ex.map(check, cand):
                if n > 0:
                    ok.append({"name": cand[(ats, slug)].strip(), "ats": ats, "slug": slug, "jobs": n})
    ok.sort(key=lambda c: (c["name"].lower(), c["ats"]))
    head = (f"# Public ATS job boards searched by the Inbox. Built {date.today()} by: python sources.py build-companies\n"
            f"# {len(ok)} boards verified live with at least one open job; {len(cand) - len(ok)} dead/empty dropped.\n"
            "# Sources: the previous list, SimplifyJobs internship + new-grad listings. Workday/Workable/Eightfold employers\n"
            "# are not listed: those block direct API calls, so X-ray search finds their postings instead.\n")
    COMPANIES.write_text(head + yaml.safe_dump({"companies": [{k: c[k] for k in ("name", "ats", "slug")} for c in ok]},
                                               sort_keys=False, allow_unicode=True), encoding="utf-8")
    log(f"kept {len(ok)} live boards, dropped {len(cand) - len(ok)}")
    return len(ok)


# ---------- single-posting check against sites.yaml ----------

def all_sites() -> dict:
    out = {}
    for g in xray.conf().get("groups", {}).values():
        out.update(g.get("sites") or {})
    return out


ATS_HOST = {"greenhouse.io": "greenhouse", "lever.co": "lever", "ashbyhq.com": "ashby", "workable.com": "workable",
            "smartrecruiters.com": "smartrecruiters", "myworkdayjobs.com": "workday", "myworkdaysite.com": "workday",
            "oraclecloud.com": "oracle", "icims.com": "icims", "taleo.net": "taleo", "successfactors.com": "successfactors",
            "eightfold.ai": "eightfold", "recruitee.com": "recruitee"}


def ats_of(url: str) -> str:
    h = urlparse(url).netloc.lower()
    return next((v for k, v in ATS_HOST.items() if h == k or h.endswith("." + k)), "")


CLOSED_RX = re.compile(r"(?i)(no longer (open|accepting|available)|role (is )?no longer|position (has been )?(filled|closed)|"
                       r"job (has )?(expired|closed)|this (job|posting|position) (has )?(expired|closed|been removed)|"
                       r"page (not|could not be) found|job not found)")


def _meta(url: str) -> dict:
    """Title/company/location/description of one posting page (JSON-LD JobPosting, then og: tags, then <title>)."""
    m = re.search(r"jobs\.lever\.co/([^/]+)/([0-9a-f-]{36})", url)
    if m:
        r = httpx.get(f"https://api.lever.co/v0/postings/{m.group(1)}/{m.group(2)}", timeout=15)
        if r.status_code == 200:
            j = r.json()
            return {"title": j.get("text", ""), "company": xray._titlecase_slug(m.group(1)),
                    "location": (j.get("categories") or {}).get("location", ""),
                    "description": j.get("descriptionPlain", ""), "posted": j.get("createdAt") or ""}
    m = re.search(r"greenhouse\.io/([^/]+)/jobs/(\d+)", url)
    if m:
        r = httpx.get(f"https://boards-api.greenhouse.io/v1/boards/{m.group(1)}/jobs/{m.group(2)}", timeout=15)
        if r.status_code == 200:
            j = r.json()
            return {"title": j.get("title", ""), "company": j.get("company_name") or xray._titlecase_slug(m.group(1)),
                    "location": (j.get("location") or {}).get("name", ""), "description": text_of(j.get("content")),
                    "posted": j.get("first_published") or j.get("updated_at") or ""}
    m = re.search(r"jobs\.smartrecruiters\.com/([^/]+)/(\d+)", url)
    if m:
        r = httpx.get(f"https://api.smartrecruiters.com/v1/companies/{m.group(1)}/postings/{m.group(2)}", timeout=15)
        if r.status_code == 200:
            j = r.json()
            return {"title": j.get("name", ""), "company": (j.get("company") or {}).get("name", ""), "location": "",
                    "description": "", "posted": j.get("releasedDate") or ""}
    r = httpx.get(url, timeout=20, headers=UA, follow_redirects=True)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            d = json.loads(s.string or "")
        except ValueError:
            continue
        for x in (d if isinstance(d, list) else d.get("@graph", [d]) if isinstance(d, dict) else []):
            typ = x.get("@type") if isinstance(x, dict) else None
            if isinstance(x, dict) and (typ == "JobPosting" or (isinstance(typ, list) and "JobPosting" in typ)):
                org = x.get("hiringOrganization") or {}
                loc = x.get("jobLocation") or {}
                loc = loc[0] if isinstance(loc, list) and loc else loc
                addr = (loc.get("address") or {}) if isinstance(loc, dict) else {}
                where = ", ".join(v for v in (addr.get("addressLocality"), addr.get("addressCountry")) if isinstance(v, str))
                return {"title": html.unescape(str(x.get("title") or "")),
                        "company": html.unescape(str(org.get("name") or "")) if isinstance(org, dict) else "",
                        "location": where or ("Remote" if x.get("jobLocationType") == "TELECOMMUTE" else ""),
                        "description": text_of(x.get("description"))[:12000], "jobposting": True,
                        "closed": bool(x.get("validThrough") and str(x.get("validThrough"))[:10] < date.today().isoformat()),
                        "posted": str(x.get("datePosted") or ""), "valid_through": str(x.get("validThrough") or "")}
    og = {m.get("property"): m.get("content") for m in soup.find_all("meta") if m.get("property")}
    title = og.get("og:title") or (soup.title.string if soup.title else "") or ""
    h1 = soup.find("h1")
    itemprop = soup.find(attrs={"itemprop": "datePosted"})
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    body = soup.get_text(" ", strip=True)[:30000]
    apply = bool(re.search(r"(?i)\bapply( now| for this (job|position|role))?\b", body)) or bool(
        soup.find(["a", "button"], string=re.compile(r"(?i)^\s*apply")))
    posted = ""
    for k in ("article:published_time", "og:updated_time", "datePosted"):
        if og.get(k):
            posted = og[k]
            break
    if not posted and itemprop:
        posted = itemprop.get("content") or itemprop.get("datetime") or itemprop.get_text(" ", strip=True)
    return {"title": title.strip(), "h1": h1.get_text(" ", strip=True)[:200] if h1 else "", "posted": posted,
            "company": og.get("og:site_name", ""), "location": "", "description": (og.get("og:description") or body[:3000]),
            "has_apply": apply, "closed": bool(CLOSED_RX.search(body[:6000]))}


NO_FETCH = ("linkedin.com", "indeed.", "glassdoor.", "naukri.com", "ziprecruiter.com")   # block bots / robots.txt


def posting_date(url: str) -> tuple[str, bool]:
    """(UTC ISO posting date from the posting itself or its ATS API, closed?). ('', False) when the page has none."""
    if any(h in url for h in NO_FETCH):
        return "", False
    from jobs import posted_iso
    m = _meta(url)
    return posted_iso(str(m.get("posted") or "")), bool(m.get("closed"))


def from_links(text: str) -> tuple[list[dict], list[dict]]:
    """Pasted links, one per line, from any site. Known job sites must match their single-posting pattern."""
    sites = all_sites()
    urls = list(dict.fromkeys(u.strip() for u in text.splitlines() if u.strip()))
    jobs, rejected = [], []

    def one(u):
        if not re.match(r"https?://", u):
            return None, {"url": u, "reason": "not a web link"}
        site = xray.site_of(u, sites)
        cu = u
        if site:
            site, cu, why = xray.classify(u, sites)
            if why:
                return None, {"url": u, "reason": why}
        try:
            m = _meta(cu)
        except (httpx.HTTPError, ValueError) as e:
            m = {"title": "", "company": "", "location": "", "description": "", "error": str(e)[:100]}
        title = xray.SITE_SUFFIX.sub("", m.get("title") or "").strip()
        company = m.get("company") or xray._company_from_url(cu) or urlparse(cu).netloc.removeprefix("www.")
        if not title:
            title = "Job posting (open to see title)"
        loc = m.get("location") or "See post"
        return {"title": title[:140], "company": company, "location": loc, "url": cu,
                "mode": "Remote" if re.search(r"(?i)remote", loc + " " + (m.get("description") or "")[:500]) else "Onsite",
                "description": m.get("description", ""), "source": "pasted", "site": site or urlparse(cu).netloc,
                "posted_at": ""}, None

    with ThreadPoolExecutor(max_workers=8) as ex:
        for j, rej in ex.map(one, urls[:200]):
            if j:
                jobs.append(j)
            if rej:
                rejected.append(rej)
    return jobs, rejected


# ---------- job-alert emails (IMAP) ----------

ALERT_SENDERS = ("linkedin.com", "indeed.com", "naukri.com", "internshala.com", "glassdoor.com", "foundit.in",
                 "instahyre.com", "wellfound.com", "cutshort.io", "hirist.tech", "iimjobs.com", "unstop.com",
                 "monster.com", "ziprecruiter.com", "simplyhired.com", "dice.com", "joinhandshake.com", "reed.co.uk",
                 "totaljobs.com", "stepstone.de", "seek.com.au", "jobstreet.com", "bayt.com", "naukrigulf.com",
                 "greenhouse.io", "lever.co", "ashbyhq.com", "builtin.com", "himalayas.app", "weworkremotely.com")
HREF = re.compile(r'href=["\']([^"\']+)["\']', re.I)


def _unwrap(u: str) -> str:
    """Tracking links that carry the target in a query parameter (url=, u=, dest=, redirect=)."""
    u = html.unescape(u)
    for _ in range(2):
        m = re.search(r"[?&](?:url|u|dest|destination|redirect|redirectUrl|target)=(https?%3A[^&]+|https?://[^&]+)", u, re.I)
        if not m:
            break
        u = unquote(m.group(1))
    return u


def _cards(html_body: str) -> dict[str, tuple[str, str]]:
    """{unwrapped job URL: (anchor title, card text)} from an alert email: each job card's title link and the text of
    the smallest box around it (LinkedIn: 'Title | Company · Location (On-site) | Actively recruiting')."""
    out: dict[str, tuple[str, str]] = {}
    soup = BeautifulSoup(html_body, "html.parser")
    for a in soup.find_all("a", href=True):
        u = _unwrap(a["href"])
        t = a.get_text(" ", strip=True)
        box = a
        for _ in range(6):
            if box.parent is None:
                break
            box = box.parent
            if len(box.get_text(" ", strip=True)) > max(60, len(t) + 15):
                break
        card = box.get_text(" | ", strip=True)[:400]
        old = out.get(u)
        # the best title is the shortest non-empty anchor text that starts the card ("Machine Learning Intern")
        if not old or (t and (not old[0] or (len(t) < len(old[0]) and card.startswith(t)))):
            out[u] = (t, card)
    return out


def _card_fields(title: str, card: str) -> tuple[str, str, str, str]:
    """(title, company, location, mode) from a job card's text."""
    parts = [x.strip() for x in card.split(" | ") if x.strip()]
    if parts and (not title or (title.startswith(parts[0]) and len(title) > len(parts[0]))):
        title = parts[0]           # the whole card was one link: its first line is the title
    company = loc = mode = ""
    for x in parts:
        if x == title or x.startswith(title + " "):
            x = x[len(title):].strip()
        m = re.match(r"^(.{2,80}?)\s+[·•]\s+(.{2,80})$", x)
        if m:
            company, loc = m.group(1).strip(), m.group(2).strip()
            break
    mm = re.search(r"\((On-site|Onsite|Remote|Hybrid)\)", loc + " " + card, re.I)
    if mm:
        mode = {"on-site": "Onsite", "onsite": "Onsite"}.get(mm.group(1).lower(), mm.group(1).title())
        loc = re.sub(r"\s*\((On-site|Onsite|Remote|Hybrid)\)", "", loc, flags=re.I).strip()
    return title.strip(), company, loc, mode


def from_alerts(days: int = 14, prog=lambda f, m: None) -> tuple[list[dict], dict]:
    from email.utils import parsedate_to_datetime
    s = settings()
    user, pw = (s.get("me") or {}).get("gmail", ""), env("GMAIL_APP_PASSWORD")
    if not user or not pw:
        raise RuntimeError("Set your Gmail address and App Password in Settings first")
    sites = all_sites()
    since = (date.today() - timedelta(days=days)).strftime("%d-%b-%Y")
    imap = imaplib.IMAP4_SSL("imap.gmail.com")
    imap.login(user, pw)
    imap.select('"[Gmail]/All Mail"', readonly=True)       # alerts filed into labels / Promotions count too
    nums: set[bytes] = set()
    for d in ALERT_SENDERS:                                    # ask Gmail for alert senders only: no full-mailbox scan
        _, data = imap.search(None, f'(SINCE "{since}" FROM "{d}")')
        nums |= set(data[0].split())
    nums_l = sorted(nums, key=int)
    jobs, seen = [], set()
    stats = {"alert_emails": len(nums_l), "links": 0, "kept": 0, "rejected": {}}
    for i, num in enumerate(nums_l, 1):
        _, msg = imap.fetch(num, "(BODY.PEEK[])")
        m = email.message_from_bytes(msg[0][1])
        frm = parseaddr(m.get("From") or "")[1].lower()
        dom = frm.split("@")[-1]
        try:
            sent = parsedate_to_datetime(m.get("Date")).astimezone(__import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception:
            sent = ""
        html_body, text_body = "", ""
        for part in (m.walk() if m.is_multipart() else [m]):
            ct = part.get_content_type()
            if ct == "text/html":
                html_body += (part.get_payload(decode=True) or b"").decode(errors="ignore")
            elif ct == "text/plain":
                text_body += (part.get_payload(decode=True) or b"").decode(errors="ignore")
        cards = _cards(html_body) if html_body else {}
        links = set(cards) | {_unwrap(x) for x in re.findall(r"https?://[^\s<>\"')\]]+", text_body)}
        # one job shows up under several tracking links (image, title, button): merge them per canonical URL
        per: dict[str, list] = {}
        for u in links:
            stats["links"] += 1
            site, cu, why = xray.classify(u, sites)
            if why:
                k = "not a job site" if not site else why
                stats["rejected"][k] = stats["rejected"].get(k, 0) + 1
                continue
            per.setdefault(cu, [u, site, []])[2].append(cards.get(u, ("", "")))
        for cu, (u, site, cs) in per.items():
            if cu in seen:
                continue
            seen.add(cu)
            card = max((c for _, c in cs), key=len, default="")
            anchors = [t for t, _ in cs if t and card.startswith(t)] or [t for t, _ in cs if t]
            best = min(anchors, key=len) if anchors else ""
            title, company, loc, mode = _card_fields(best, card)
            if not title:
                title, company, loc = xray._from_slug(site, urlparse(u).path)
            jobs.append({"title": title or "Job from alert (open to see title)",
                         "company": company or xray._company_from_url(cu) or site, "location": loc or "See post",
                         "url": cu, "mode": mode or ("Remote" if re.search(r"(?i)remote|work-from-home", u) else "Onsite"),
                         "description": card, "source": f"alert · {dom}", "site": site,
                         "posted_at": sent, "posted_how": "alert", "alert_subject": (m.get("Subject") or "")[:120]})
            stats["kept"] += 1
        if i % 10 == 0 or i == len(nums_l):
            prog(i / max(1, len(nums_l)), f"{i}/{len(nums_l)} alert emails · {stats['kept']} postings")
    imap.logout()
    return jobs, stats


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["build-companies"]:
        build_companies()
    else:
        print("usage: python sources.py build-companies")
