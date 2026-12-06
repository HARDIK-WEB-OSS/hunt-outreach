"""X-ray job search: search engines restricted to job sites, keeping only single job-posting URLs.

Engine chain (first available, falls back on error or quota):
  tavily   TAVILY_API_KEY  plain query + include_domains (never Google "site:" syntax)
  serpapi  SERPAPI_KEY     real Google query with (site:a OR site:b ...)
  free     no key          ddgs (DuckDuckGo library) with site: queries, 1 query / 3 s, retry once on rate limit
"""
import hashlib
import json
import re
import threading
import time
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

import httpx
import yaml

from hunt.config import ROOT, env, user_dir

SITES_FILE = ROOT / "sites.yaml"
CACHE_SECS = 6 * 3600
FREE_GAP = 3.0
FREE_BACKENDS = ("yahoo", "bing", "yandex", "google")
_lock = threading.Lock()
_be_lock = {b: threading.Lock() for b in FREE_BACKENDS}   # each free backend has its own 3 s lane
_be_last = {b: 0.0 for b in FREE_BACKENDS}
_order = list(FREE_BACKENDS)


def _pool(n: int):
    """Thread pool whose tasks keep the caller's user context (keys, data folder)."""
    import contextvars
    from concurrent.futures import ThreadPoolExecutor

    class P(ThreadPoolExecutor):
        def submit(self, fn, /, *a, **k):
            return super().submit(contextvars.copy_context().run, fn, *a, **k)
    return P(max_workers=n)


class SearchError(Exception):
    pass


def conf() -> dict:
    with open(SITES_FILE, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def google(q: str) -> str:
    return "https://www.google.com/search?q=" + quote_plus(q)


def site_or(domains: list[str]) -> str:
    return "(" + " OR ".join(f"site:{d}" for d in domains) + ")"


# ---------- cache ----------

def _json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _cache_get(key: str):
    hit = _json(user_dir() / "xray_cache.json", {}).get(key)
    return hit["v"] if hit and time.time() - hit["t"] < CACHE_SECS else None


def _cache_put(key: str, v) -> None:
    with _lock:
        p = user_dir() / "xray_cache.json"
        c = {k: x for k, x in _json(p, {}).items() if time.time() - x["t"] < CACHE_SECS}
        c[key] = {"t": time.time(), "v": v}
        p.write_text(json.dumps(c), encoding="utf-8")


# ---------- engines ----------

def engines() -> list[str]:
    out = []
    if env("TAVILY_API_KEY"):
        out.append("tavily")
    if env("SERPAPI_KEY"):
        out.append("serpapi")
    return out + ["free"]


def _tavily(text: str, domains: list[str], exclude: list[str] | None = None) -> list[dict]:
    body = {"query": text[:390], "max_results": 20, "search_depth": "basic"}
    if domains:
        body["include_domains"] = domains
    if exclude:
        body["exclude_domains"] = exclude[:150]
    r = httpx.post("https://api.tavily.com/search", timeout=40, json=body,
                   headers={"Authorization": f"Bearer {env('TAVILY_API_KEY')}"})
    if r.status_code >= 400:
        raise SearchError(f"Tavily HTTP {r.status_code}: {r.text[:200]}")
    return [{"title": x.get("title", ""), "url": x.get("url", ""), "snippet": (x.get("content") or "")[:600]}
            for x in r.json().get("results", [])]


def _serpapi(gq: str, pages: int = 2) -> list[dict]:
    out = []
    for start in (0, 10)[:pages]:
        r = httpx.get("https://serpapi.com/search.json", timeout=40,
                      params={"engine": "google", "q": gq, "num": 10, "start": start, "api_key": env("SERPAPI_KEY")})
        if r.status_code >= 400:
            if out:
                break
            raise SearchError(f"SerpApi HTTP {r.status_code}: {r.text[:200]}")
        j = r.json()
        if j.get("error") and not out:
            raise SearchError(f"SerpApi: {j['error'][:200]}")
        out += [{"title": x.get("title", ""), "url": x.get("link", ""), "snippet": x.get("snippet", "")}
                for x in j.get("organic_results", [])]
        if len(j.get("organic_results", [])) < 10:
            break
    return out


def _free_one(q: str, page: int, start: int = 0) -> list[dict]:
    from ddgs import DDGS
    from ddgs.exceptions import DDGSException, RatelimitException, TimeoutException
    last = ""
    order = list(_order)
    order = order[start % len(order):] + order[:start % len(order)]
    for be in order:
        for attempt in (1, 2):
            with _be_lock[be]:
                wait = _be_last[be] + FREE_GAP - time.time()
                if wait > 0:
                    time.sleep(wait)
                _be_last[be] = time.time()
            try:
                res = DDGS(timeout=10).text(q, max_results=20, backend=be, page=page)
                if res:
                    return [{"title": x.get("title", ""), "url": x.get("href", ""), "snippet": x.get("body", "")}
                            for x in res]
                break
            except RatelimitException as e:
                last = f"{be}: rate limited ({e})"
                if attempt == 1:
                    time.sleep(8)
                    continue
            except (TimeoutException, DDGSException) as e:
                last = f"{be}: {str(e)[:80]}"
                if isinstance(e, TimeoutException) and be in _order:
                    _order.remove(be)
                    _order.append(be)
            break
    if last and "No results" not in last:
        raise SearchError(f"free engine: {last}")
    return []


def _free(queries: list[str], pages: int = 1, useful=lambda url: True) -> list[dict]:
    """Free engine: queries spread over the backends' lanes in parallel (each backend still gets 1 query / 3 s)."""
    def one(i, q):
        got, errs = [], []
        for page in range(1, pages + 1):
            if page > 1 and not any(useful(r["url"]) for r in got):
                break
            try:
                res = _free_one(q, page, start=i)
            except SearchError as e:
                errs.append(str(e))
                break
            got += [r | {"query": q} for r in res]
            if not res:
                break
        return got, errs
    out, seen, errors = [], set(), []
    with _pool(len(FREE_BACKENDS)) as ex:
        for got, errs in ex.map(lambda a: one(*a), list(enumerate(queries))):
            errors += errs
            for r in got:
                if r["url"] not in seen:
                    seen.add(r["url"])
                    out.append(r)
    if not out and errors:
        raise SearchError("; ".join(errors[:3]))
    return out


# Aggregators, social sites and content sites: never an employer's own career site.
NOT_EMPLOYER = ["jooble.org", "talent.com", "adzuna.com", "adzuna.in", "careerjet.com", "careerjet.co.in", "jobrapido.com",
                "jora.com", "whatjobs.com", "jobsora.com", "trabajo.org", "neuvoo.com", "learn4good.com", "jobsearcher.com",
                "wikipedia.org", "reddit.com", "youtube.com", "quora.com", "medium.com", "facebook.com", "x.com",
                "twitter.com", "instagram.com", "levels.fyi", "payscale.com", "salary.com", "ambitionbox.com",
                "geeksforgeeks.org", "prepinsta.com", "freshersnow.com", "github.com", "intern-list.com",
                "jobsavior.com", "lensa.com", "recruit.net", "careerbliss.com", "theladders.com", "snagajob.com",
                "getwork.com", "jobilize.com", "jobleads.com", "efinancialcareers.com", "jobs.cz", "glassdoor.co.uk"]


def board_domains() -> list[str]:
    """Every job-board / ATS domain in sites.yaml, plus aggregators: excluded from the open career-site search."""
    out = []
    for g in conf().get("groups", {}).values():
        out += list(g.get("sites") or {})
    big = ["linkedin.com", "indeed.com", "glassdoor.com", "naukri.com", "ziprecruiter.com", "monster.com", "simplyhired.com"]
    seen, res = set(), []
    for d in big + NOT_EMPLOYER + out:
        if d not in seen:
            seen.add(d)
            res.append(d)
    return res


def _chunks(xs: list, n: int) -> list[list]:
    n = max(1, int(n or 1))
    return [xs[i:i + n] for i in range(0, len(xs), n)]


def _parallel(fn, args: list) -> tuple[list[dict], list[str]]:
    out, seen, errors = [], set(), []

    def one(a):
        try:
            return fn(*a), ""
        except (SearchError, httpx.HTTPError, ValueError) as e:
            return [], str(e)[:200]
    with _pool(6) as ex:
        for (res, err), a in zip(ex.map(one, args), args):
            if err:
                errors.append(err)
            for r in res:
                if r["url"] not in seen:
                    seen.add(r["url"])
                    out.append(r | {"query": a[0] + (f"  [{', '.join(a[1])}]" if len(a) > 1 and a[1] else "")})
    return out, errors


def search_group(text: str, group: dict) -> tuple[list[dict], str, list[str]]:
    """One group's results. Returns (results, engine, queries sent)."""
    sites = group.get("sites") or {}
    domains = list(sites)
    is_open = bool(group.get("open"))
    c = conf()
    key = hashlib.md5(json.dumps([text, sorted(domains), is_open, group.get("queries"), engines(),
                                  c.get("tavily_chunk"), c.get("serpapi_chunk")]).encode()).hexdigest()
    hit = _cache_get(key)
    if hit is not None:
        return hit["r"], hit["e"] + " (cached)", hit["q"]
    open_qs = [t.format(q=text) for t in group.get("queries") or ["{q} careers apply"]]
    errors = []
    for eng in engines():
        try:
            if eng == "tavily":
                if is_open:
                    ex = board_domains()
                    args = [(q, [], ex) for q in open_qs]
                else:
                    args = [(text, ch) for ch in _chunks(domains, group.get("tavily_chunk", c.get("tavily_chunk", 4)))]
                res, errs = _parallel(_tavily, args)
                qs = [a[0] + (f"  [{', '.join(a[1])}]" if a[1] else "  [whole web minus job boards]") for a in args]
            elif eng == "serpapi":
                if is_open:
                    minus = " ".join(f"-site:{d}" for d in board_domains()[:12])
                    qs = [f"{q} {minus}" for q in open_qs]
                else:
                    qs = [f"{text} {site_or(ch)}" for ch in _chunks(domains, group.get("serpapi_chunk", c.get("serpapi_chunk", 8)))]
                res, errs = _parallel(lambda q: _serpapi(q, pages=1), [(q,) for q in qs])
            else:
                if is_open:
                    qs = [f"{q} -site:linkedin.com -site:indeed.com -site:glassdoor.com -site:naukri.com" for q in open_qs]
                    res = _free(qs)
                else:
                    # free engines ignore path filters and return few results for OR queries: one query per site
                    qs = [f"{text} {sites[d].get('hint', '')} site:{d}".replace("  ", " ") for d in domains]
                    qs += [tpl.format(q=text) for d in domains for tpl in sites[d].get("free_queries") or []]
                    res = _free(qs, useful=lambda u: not classify(u, sites)[2])
                errs = []
            if not res and errs:
                raise SearchError("; ".join(errs[:3]))
        except (SearchError, httpx.HTTPError, ValueError) as e:
            errors.append(f"{eng}: {e}")
            continue
        _cache_put(key, {"r": res, "e": eng, "q": qs})
        return res, eng + (f" ({len(errs)} of {len(qs)} calls failed: {errs[0][:120]})" if errs else ""), qs
    raise SearchError(" | ".join(errors))


# ---------- URL handling ----------

def _host(url: str) -> str:
    return urlparse(url).netloc.lower().split(":")[0].removeprefix("www.")


def site_of(url: str, sites: dict) -> str:
    h = _host(url)
    return next((d for d in sorted(sites, key=len, reverse=True) if h == d or h.endswith("." + d)), "")


def canonical(url: str, rule: dict) -> str:
    p = urlparse(url)
    qs = parse_qs(p.query)
    c = (rule or {}).get("canon")
    host = p.netloc.lower()
    if c == "linkedin":
        m = re.search(r"/jobs/view/(?:[^/?]*?-)?(\d{6,})", p.path)
        jid = m.group(1) if m else (qs.get("currentJobId") or [""])[0]
        if jid.isdigit():
            return f"https://www.linkedin.com/jobs/view/{jid}"
    if c == "indeed":
        jk = (qs.get("jk") or qs.get("vjk") or [""])[0]
        if re.fullmatch(r"[0-9a-f]{16}", jk):
            return f"https://{host}/viewjob?jk={jk}"
    keep = {k: v for k, v in qs.items() if k in ("jk", "jobListingId", "gh_jid", "id")}
    q = "&".join(f"{k}={v[0]}" for k, v in keep.items())
    return f"{p.scheme or 'https'}://{host}{p.path.rstrip('/') or '/'}" + (f"?{q}" if q else "")


def classify(url: str, sites: dict) -> tuple[str, str, str]:
    """Return (site, canonical_url, drop_reason). drop_reason is '' when the URL is a single posting."""
    if not url.startswith("http"):
        return "", url, "not a web link"
    site = site_of(url, sites)
    if not site:
        return "", url, f"not one of this group's sites ({_host(url)})"
    rule = sites[site] or {}
    cu = canonical(url, rule)
    p = urlparse(cu)
    path = p.path + ("?" + p.query if p.query else "")
    if not rule.get("job"):
        return site, cu, "site has no single-posting pattern"
    if not re.search(rule["job"], path):
        return site, cu, "list/search/company page, not a single posting"
    return site, cu, ""


JOB_PATH = re.compile(r"(?i)(/(jobs?|careers?|positions?|openings?|vacanc(y|ies)|opportunit(y|ies)|requisitions?|postings?|"
                      r"job-?details?|jobdetail|stellen\w*|empleos?|vagas?|offres?|emploi)(/|-|_|\.|$)|[?&](gh_jid|jobid|job_id|jid|reqid|req_id|pid|id)=)")


def classify_open(url: str) -> tuple[str, str, str]:
    """Open career-site search: (host, url, drop_reason). The page check (JobPosting data) happens after this."""
    if not url.startswith("http"):
        return "", url, "not a web link"
    h = _host(url)
    if any(h == d or h.endswith("." + d) for d in board_domains()):
        return h, url, f"job board / aggregator ({h}), searched in its own group"
    p = urlparse(url)
    path = p.path + ("?" + p.query if p.query else "")
    segs = [x for x in p.path.split("/") if x]
    if not JOB_PATH.search(path):
        return h, url, "URL doesn't look like a job page"
    if len(segs) < 2 and not re.search(r"(^|&)\w*id=", p.query or "", re.I):
        return h, url, "careers home / list page, not a single posting"
    return h, url.split("#")[0], ""


# ---------- parsing ----------

SITE_SUFFIX = re.compile(r"(?i)\s*[|\-–·:]\s*(linkedin|indeed(\.com)?|glassdoor|naukri(\.com)?|internshala|monster(\.com)?|"
                         r"ziprecruiter|wellfound|built ?in|dice|foundit|instahyre|cutshort|seek|jobstreet|reed(\.co\.uk)?|"
                         r"stepstone|bayt(\.com)?|glints|remote ?ok|we work remotely|himalayas|remotive|jobicy|"
                         r"y combinator|work at a startup|handshake|totaljobs|cwjobs|simplyhired|careerbuilder|"
                         r"naukrigulf(\.com)?|gulftalent|computrabajo|jobberman|hirist|iimjobs|unstop|shine(\.com)?|"
                         r"workable|lever|greenhouse|ashby|smartrecruiters|jobvite|workday|recruitee|personio)\b.*$")
SLUG_COMPANY_HOSTS = ("greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "smartrecruiters.com")
LOC_RX = re.compile(r"(?i)\b(remote|hybrid|on-?site|bengaluru|bangalore|mumbai|pune|hyderabad|chennai|delhi|gurugram|"
                    r"gurgaon|noida|kolkata|india|united states|usa|new york|san francisco|seattle|austin|boston|"
                    r"toronto|vancouver|canada|london|united kingdom|uk|berlin|germany|paris|amsterdam|dublin|"
                    r"europe|singapore|sydney|melbourne|australia|dubai|uae|riyadh|saudi arabia|tokyo|"
                    r"são paulo|sao paulo|mexico city|lagos|nairobi|cape town|johannesburg)\b")


def _titlecase_slug(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("-", " ").replace("_", " ")).strip().title()


def _from_slug(site: str, path: str) -> tuple[str, str, str]:
    """(title, company, location) from URL slugs that encode them."""
    if site == "linkedin.com":
        m = re.match(r"/jobs/view/([^/?]+)-\d{6,}", path)
        if m and "-at-" in m.group(1):
            t, _, c = m.group(1).rpartition("-at-")
            return _titlecase_slug(t), _titlecase_slug(c), ""
    if site == "internshala.com":
        m = re.match(r"/(?:internship|job)/detail/([^/?]+?)\d{6,}", path)
        if m:
            s = m.group(1)
            t, _, c = s.rpartition("-at-")
            loc = ""
            if "-in-" in t:
                t, _, loc = t.rpartition("-in-")
            t = t.removeprefix("work-from-home-")
            return _titlecase_slug(t), _titlecase_slug(c), _titlecase_slug(loc) or (
                "Remote" if s.startswith("work-from-home") else "")
    if site == "naukri.com":
        m = re.match(r"/job-listings-(.+?)-(\d+-to-\d+-years?)-\d+", path)
        if m:
            return _titlecase_slug(m.group(1)), "", ""
    return "", "", ""


def _company_from_url(url: str) -> str:
    p = urlparse(url)
    host, segs = p.netloc.lower(), [s for s in p.path.split("/") if s]
    if any(host.endswith(h) for h in SLUG_COMPANY_HOSTS) and segs:
        return _titlecase_slug(segs[0])
    if host.endswith("myworkdayjobs.com") or host.endswith("recruitee.com") or host.endswith("jobs.personio.com"):
        return _titlecase_slug(host.split(".")[0])
    if host.endswith("ycombinator.com") and len(segs) > 1:
        return _titlecase_slug(segs[1])
    if host.endswith("himalayas.app") and len(segs) > 1:
        return _titlecase_slug(segs[1])
    return ""


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


LIST_TITLE = re.compile(r"(?i)^\s*[\d,.]+\+?\s+.*\bjobs?\b|\bjobs? (hiring|in|near|available)\b.*\b(now|today)\b|"
                        r"\b(jobs?|vacancies|openings) (in|near) [A-Z]|\bjob search\b|\bbest .* jobs\b")


def parse(r: dict, site: str, url: str) -> dict | None:
    raw = unquote(r.get("title") or "").strip()
    t = re.sub(r"(?i)^(job application for|apply for|job:|\[hiring\])\s+", "", raw)
    t = re.sub(r"(?i)\s+(job|jobs)\s*(\(.*|\.\.\.|…)?$", "", t) if re.search(r"(?i)\bis hiring\b", t) else t
    t = SITE_SUFFIX.sub("", t).strip(" -|–")
    t = re.sub(r"\s*(\.\.\.|…)\s*$", "", t)
    t = re.sub(r"\s+[—–]\s+", " in ", t, count=1) if re.search(r"(?i)\s(at|@)\s", t) else t   # "X at Co — Loc"
    if LIST_TITLE.search(t):
        return None      # a search-page title ("600 Data Analyst Jobs Hiring Now"): needs the posting's own page
    path = urlparse(r.get("url") or url).path
    s_title, s_company, s_loc = _from_slug(site, path)
    url_company = _company_from_url(url)
    title = company = location = ""
    m_hiring = re.match(r"(?i)(.+?)\s+(?:is\s+)?hiring\s+(.+?)(?:\s+in\s+(.+))?$", t)
    m_at = re.match(r"(?i)(.+?)\s+(?:at\s+|@\s*)(.+?)(?:\s+in\s+(.+))?$", t)
    parts = [x.strip() for x in re.split(r"\s+[-–|]\s+", t) if x.strip()]
    if m_hiring:
        company, title, location = m_hiring.group(1), m_hiring.group(2), m_hiring.group(3) or ""
    elif url_company and any(_norm(x) == _norm(url_company) for x in parts) and len(parts) > 1:
        company = next(x for x in parts if _norm(x) == _norm(url_company))
        title = next(x for x in parts if x is not company)
    elif m_at:
        title, company, location = m_at.group(1), m_at.group(2), m_at.group(3) or ""
    elif parts:
        title = parts[0]
        company = url_company or s_company or (parts[1] if len(parts) > 1 else "")
        if len(parts) > 2 and not location:
            location = parts[2]
    title = s_title if (not title or len(title) > 120) and s_title else title
    company = company or s_company or url_company
    location = location or s_loc
    title = re.sub(r"\s+", " ", title).strip(" -–|,")
    company = re.sub(r"\s+", " ", company).strip(" -–|,")
    if not title or not company or len(title) > 140:
        return None
    text = f"{raw} {r.get('snippet', '')}"
    if not location:
        m = LOC_RX.search(text)
        location = m.group(1).title() if m else ""
    mode = "Remote" if re.search(r"(?i)\bremote\b|work from home|wfh", f"{text} {location} {path}") else \
        "Hybrid" if re.search(r"(?i)\bhybrid\b", text) else "Onsite"
    from jobs import posted_iso
    return {"title": title, "company": company, "location": location or "See post", "mode": mode, "url": url,
            "description": r.get("snippet", ""), "site": site, "source": "x-ray",
            "posted_at": r.get("posted") or posted_iso("", f"{raw} {r.get('snippet', '')}"),
            "posted_how": "post" if r.get("posted") else "search"}


# ---------- run ----------

def _page_metas(urls: list[str]) -> dict[str, dict]:
    """Read title/company/location from each posting page (JSON-LD JobPosting / og tags), in parallel."""
    if not urls:
        return {}
    from concurrent.futures import ThreadPoolExecutor
    from sources import _meta

    def one(u):
        try:
            return u, _meta(u)
        except Exception as e:
            return u, {"error": f"{type(e).__name__}: {str(e)[:60]}"}
    with ThreadPoolExecutor(max_workers=8) as ex:
        return dict(ex.map(one, urls))

ROLE_TERM = {"Internship": "intern", "Part-time": "part-time", "Contract": "contract", "Full-time": ""}


def query_text(keywords: str, roles: list[str], location: str) -> str:
    kw = keywords.strip() or "software engineer"
    role = next((ROLE_TERM[r] for r in roles if ROLE_TERM.get(r)), "")
    if role and role.lower() in kw.lower():
        role = ""
    loc = "" if location in ("", "Global") else location.split("/")[0]
    return " ".join(x for x in (kw, role, loc) if x)


def groups_for(locations: list[str]) -> dict:
    gs = conf().get("groups", {})
    if not locations or "Global" in locations:
        return gs
    return {k: g for k, g in gs.items() if g.get("locations") == "all" or set(g.get("locations") or []) & set(locations)}


def google_links(keywords: str, roles: list[str], locations: list[str]) -> list[dict]:
    loc = next((l for l in locations if l != "Global"), "")
    text = query_text(keywords, roles, loc)
    out = []
    for gid, g in groups_for(locations).items():
        if g.get("open"):
            minus = " ".join(f"-site:{d}" for d in board_domains()[:12])
            out.append({"group": gid, "label": g["label"], "url": google(f"{text} careers apply {minus}")})
        else:
            for n, ch in enumerate(_chunks(list(g["sites"]), 10), 1):
                lab = g["label"] + (f" ({n})" if len(g["sites"]) > 10 else "")
                out.append({"group": gid, "label": lab, "url": google(f"{text} {site_or(ch)}")})
    return out


ROLE_WORD = re.compile(r"(?i)\b(intern(ship)?|engineer|developer|analyst|scientist|designer|associate|manager|consultant|"
                       r"specialist|architect|administrator|officer|executive|trainee|apprentice|graduate|co-?op|"
                       r"researcher|technician|coordinator|representative|lead|sde|swe|programmer|tester|qa)\b")
POSTING_ID = re.compile(r"(?i)(\d{4,}|\bR-?\d{3,}|\bJR?\d{3,}|\bREQ[-_]?\d+|[0-9a-f]{8}-[0-9a-f]{4}|"
                        r"/(intern|engineer|developer|analyst|sde|swe)[a-z-]*/?$|[a-z]+-[a-z]+-(intern|engineer|developer|analyst)\b)")
_SITE_SUFFIX = re.compile(r"\s*[|\-–·:]\s*[^|\-–·:]{2,40}(careers?|jobs?|hiring|recruiting)[^|\-–·:]{0,20}$", re.I)


def _run_open(g: dict, res: list[dict], qs: list[str], raw: list, jobs: list, seen: set) -> int:
    """Open-web results: ATS links go through their own pattern; employer pages are kept when they carry JobPosting
    data, or when the URL names one posting and the page shows a job title and an apply action."""
    known = {}
    for gg in conf().get("groups", {}).values():
        known.update(gg.get("sites") or {})
    pre, cands = {}, {}
    for r in res:
        site = site_of(r["url"], known)
        if site:
            s2, cu, why = classify(r["url"], known)
            kind = "ats"
            if not why and parse(r, s2, cu):
                kind = "ats-parsed"
        else:
            s2, cu, why = classify_open(r["url"])
            kind = "open"
        if not why and cu in seen:
            why = "duplicate"
        pre[r["url"]] = (s2, cu, why, kind)
        if not why and kind != "ats-parsed":
            cands[cu] = r
    metas = _page_metas(list(cands))
    kept = 0
    for r in res:
        site, cu, why, kind = pre[r["url"]]
        j = None
        if not why and kind == "ats-parsed":
            j = parse(r, site, cu)
        elif not why:
            m = metas.get(cu) or {}
            title = (m.get("title") or "").strip()
            if m.get("error"):
                why = f"page could not be checked ({m['error']})"
            elif m.get("closed"):
                why = "posting closed / no longer open"
            elif m.get("jobposting") and title:
                pass
            elif not (m.get("has_apply") and POSTING_ID.search(urlparse(cu).path + "?" + urlparse(cu).query)):
                why = "no JobPosting data, and no posting id + apply button: not a single posting"
            else:
                title = m.get("h1") if m.get("h1") and ROLE_WORD.search(m.get("h1", "")) else _SITE_SUFFIX.sub("", title)
                if not ROLE_WORD.search(title or ""):
                    why = "page title is not a job title"
            if not why:
                host = _host(cu)
                company = m.get("company") or ""
                if not company or re.search(r"(?i)careers?|jobs?", company) and len(company) > 30:
                    company = re.sub(r"(?i)\s*(careers?|jobs?)\s*$", "", company) or _titlecase_slug(
                        [x for x in host.split(".") if x not in ("www", "careers", "jobs", "career", "job", "en")][0])
                company = re.sub(r"(?i)[\s.]*(careers?|jobs?)\s*$", "", company).strip(" .-|") or host
                title = re.split(r"\s+[|\-–]\s+", title)[0] if len(title) > 90 else title
                loc = m.get("location") or ""
                if not loc:
                    lm = LOC_RX.search(f"{title} {r.get('snippet', '')}")
                    loc = lm.group(1).title() if lm else ""
                j = {"title": title.strip()[:140], "company": company[:80], "location": loc or "See post",
                     "mode": "Remote" if re.search(r"(?i)remote", f"{loc} {title}") else "Onsite", "url": cu,
                     "description": (m.get("description") or r.get("snippet", ""))[:12000], "site": host,
                     "source": "x-ray", "posted_at": (m.get("posted") or "")[:10]}
        raw.append({"group": g["label"], "url": r["url"], "canonical": cu if cu != r["url"] else "", "title": r.get("title", ""),
                    "kept": not why, "reason": why or ("single posting (ATS)" if kind != "open" else
                                                       "single posting (JobPosting data)" if (metas.get(cu) or {}).get("jobposting")
                                                       else "single posting (job page with apply button)"),
                    "query": r.get("query", qs[0] if qs else "")})
        if j:
            seen.add(cu)
            jobs.append(j | {"group": g["label"]})
            kept += 1
    return kept


def run(keywords: str, roles: list[str], locations: list[str], prog=lambda f, m: None, on_group=None) -> dict:
    """Search every selected group. Returns jobs, a raw log of every URL (kept or dropped + reason) and per-group status."""
    loc = next((l for l in locations if l != "Global"), "")
    text = query_text(keywords, roles, loc)
    groups = groups_for(locations)
    jobs, raw, status, seen = [], [], {}, set()
    from concurrent.futures import as_completed
    ex = _pool(3)
    futs = {ex.submit(search_group, text, g): gid for gid, g in groups.items()}
    prog(0.02, f"searching {len(groups)} groups: " + ", ".join(g["label"] for g in groups.values()))
    for i, f in enumerate(as_completed(futs), 1):
        gid = futs[f]
        g = groups[gid]
        sites = g.get("sites") or {}
        n_before = len(jobs)
        try:
            res, eng, qs = f.result()
        except SearchError as e:
            status[gid] = {"label": g["label"], "engine": "", "results": 0, "kept": 0, "error": str(e)[:300]}
            raw.append({"group": g["label"], "url": "", "title": "", "kept": False, "reason": f"search failed: {e}"})
            continue
        if g.get("open"):
            kept = _run_open(g, res, qs, raw, jobs, seen)
            status[gid] = {"label": g["label"], "engine": eng, "results": len(res), "kept": kept, "error": "", "queries": qs}
            prog(i / len(groups), f"{g['label']}: {kept} postings from {len(res)} results ({eng})")
            if on_group:
                on_group(jobs[n_before:])
            continue
        kept = 0
        need = {}
        # a posting on any known site counts, whichever group's search found it (e.g. in.linkedin.com from India)
        sites = {**{d: r for gg in conf().get("groups", {}).values() for d, r in (gg.get("sites") or {}).items()}, **sites}
        for r in res:
            site, cu, why = classify(r["url"], sites)
            if not why and cu not in seen and not parse(r, site, cu):
                need[cu] = r
        metas = _page_metas(list(need))
        for r in res:
            site, cu, why = classify(r["url"], sites)
            j = None
            if not why and cu in seen:
                why = "duplicate"
            if not why:
                j = parse(r, site, cu)
                if not j and (sites.get(site) or {}).get("company"):
                    j = parse(r | {"title": f"{r.get('title', '')} at {sites[site]['company']}"}, site, cu)
                if not j and cu in metas:
                    m = metas[cu]
                    if m.get("title") and m.get("company"):
                        j = parse({"title": f"{m['title']} at {m['company']}" + (f" in {m['location']}" if m.get("location") else ""),
                                   "snippet": (m.get("description") or r.get("snippet", ""))[:1500], "url": r["url"],
                                   "posted": m.get("posted", "")}, site, cu)
                if not j:
                    why = "could not read title/company from the result or the page" + (
                        f" ({metas[cu]['error']})" if metas.get(cu, {}).get("error") else "")
            raw.append({"group": g["label"], "url": r["url"], "canonical": cu if cu != r["url"] else "",
                        "title": r.get("title", ""), "kept": not why, "reason": why or "single posting",
                        "query": r.get("query", qs[0] if qs else "")})
            if j:
                if (sites.get(site) or {}).get("company"):
                    j["company"] = sites[site]["company"]      # one-company career site: the employer is known
                seen.add(cu)
                jobs.append(j | {"group": g["label"]})
                kept += 1
        status[gid] = {"label": g["label"], "engine": eng, "results": len(res), "kept": kept, "error": "",
                       "queries": qs}
        prog(i / len(groups), f"{g['label']}: {kept} postings from {len(res)} results ({eng})")
        if on_group:
            on_group(jobs[n_before:])
    ex.shutdown(wait=False)
    try:
        (user_dir() / "xray_raw.json").write_text(json.dumps({"at": time.time(), "query": text, "raw": raw,
                                                               "status": status}), encoding="utf-8")
    except OSError:
        pass
    return {"jobs": jobs, "raw": raw, "status": status, "query": text,
            "free": engines()[0] == "free"}
