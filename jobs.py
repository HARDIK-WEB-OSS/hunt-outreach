"""Fetch, normalize, filter and score jobs from free sources. Reuses the source adapters in hunt/."""
import hashlib
import json
import re
import time
from collections import Counter
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote_plus

import requests

from hunt import feeds
from hunt.config import DATA, companies, env
from userctx import submit


ROLES = ["Internship", "Full-time", "Part-time", "Contract"]
LOCATIONS = ["India", "US", "Europe", "Global"]
MODES = ["Remote", "Hybrid", "Onsite", "Any"]

LOC_WORDS = {
    "India": ["india", "bengaluru", "bangalore", "hyderabad", "pune", "mumbai", "delhi", "gurugram", "gurgaon", "noida",
              "chennai", "kolkata", "ahmedabad", "jaipur", "indore", "bhopal", "apac", "asia"],
    "US": ["united states", "usa", "us", "u.s.", "new york", "nyc", "san francisco", "sf", "seattle", "boston", "austin",
           "los angeles", "chicago", "california", "texas", "remote us", "north america", "americas"],
    "Europe": ["europe", "emea", "eu", "uk", "united kingdom", "london", "germany", "berlin", "munich", "france", "paris",
               "netherlands", "amsterdam", "ireland", "dublin", "spain", "portugal", "poland", "sweden", "switzerland",
               "austria", "italy", "denmark", "finland", "norway", "belgium", "czech", "romania", "hamburg", "cologne"],
    "Global": ["anywhere", "worldwide", "global", "remote", "see post"],
}
ANY_REGION = sum((v for k, v in LOC_WORDS.items() if k != "Global"), []) + ["canada", "latam", "brazil", "mexico",
                                                                            "australia", "japan", "singapore", "toronto"]
INTERN = ["intern", "interns", "internship", "trainee", "apprentice", "co-op", "working student", "werkstudent",
          "praktikum", "praktikant"]
SENIOR = ["senior", "sr", "staff", "principal", "lead", "manager", "director", "head", "vp", "architect"]
STOP = set("""a an the and or of to in for on with at by from as is are be this that we you our your will can have has it
its their they them who what which into about more than not but all any also may must should would such other
experience work working team teams role roles job company years year using use used build building strong skills
ability including new well within across based etc per one two help make like time i me my via up out how
able get good great highly need needs plus requirements responsibilities qualifications preferred required""".split())
SYN = {"ml": "machine learning", "ai": "artificial intelligence", "nlp": "natural language processing",
       "llm": "large language model", "llms": "large language model", "genai": "generative ai", "cv": "computer vision"}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+(?:@|\s*[\[(]at[\])]\s*)[A-Za-z0-9-]+(?:(?:\.|\s*[\[(]dot[\])]\s*)[A-Za-z0-9-]+)*"
                   r"(?:\.|\s*[\[(]dot[\])]\s*)[A-Za-z]{2,}\b")
BAD_EMAIL = re.compile(r"(?i)noreply|no-reply|donotreply|example\.|\.(png|jpg|gif|svg)$|sentry|wixpress|domain\.com|"
                       r"^(accommodat|accessib|disabilit|ada|privacy|legal|security|official|gdpr|dpo|dataprotection|"
                       r"data-protection|benefits|fraud|abuse|scam|press|media|ir|investor|compliance|payroll|support|"
                       r"billing|help|webmaster|postmaster)")
APPLY_CTX = re.compile(r"(?i)(send|email|e-mail|apply|reach|contact|cv|resume|résumé|write to|drop)\W+(?:\w+\W+){0,8}$")


def _has(text: str, words: list[str]) -> bool:
    t = (text or "").lower()
    return any(re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", t) for w in words)


def find_email(text: str, source: str = "hn") -> str:
    for m in EMAIL.finditer(text or ""):
        if source != "hn" and (not APPLY_CTX.search(text[max(0, m.start() - 80):m.start()]) or re.search(
                r"(?i)accommodat|disabilit|privacy|equal opportunity|eeo|personal data|fraud|scam",
                text[max(0, m.start() - 250):m.end() + 100])):
            continue
        e = re.sub(r"\s*(\[at\]|\(at\))\s*", "@", m.group(0))
        e = re.sub(r"\s*(\[dot\]|\(dot\))\s*", ".", e).strip(".").lower()
        if "@" in e and not BAD_EMAIL.search(e) and not BAD_EMAIL.search(e.split("@")[0]):
            return e
    return ""


def pdf_text(f) -> str:
    data = f.read() if hasattr(f, "read") else open(f, "rb").read()
    try:
        import pymupdf
        return "\n".join(p.get_text() for p in pymupdf.open(stream=data, filetype="pdf"))
    except Exception:
        import io
        from pypdf import PdfReader
        return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)


# ---------- sources ----------

REQ_TIMEOUT = 8
YC_FILE = DATA / "yc_boards.json"


def _get(url: str, **params):
    for attempt in (1, 2):
        try:
            r = requests.get(url, params=params or None, headers=feeds.H, timeout=REQ_TIMEOUT)
            r.raise_for_status()
            return r
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as e:
            code = getattr(e.response, "status_code", 0) or 0
            if attempt == 2 or (code and code < 500 and code != 429):
                raise
            time.sleep(2 if code == 429 else 1)


# ---------- job APIs (every page) ----------

def _himalayas(q, locs):
    out, seen = [], set()
    for page in range(1, 200):
        try:
            js = _get("https://himalayas.app/jobs/api/search", q=q, page=page).json().get("jobs", [])
        except (requests.RequestException, ValueError):
            break
        new = 0
        for j in js:
            gid = j.get("guid") or j.get("applicationLink")
            if gid not in seen:
                seen.add(gid)
                new += 1
                locs_ = j.get("locationRestrictions") or []
                out.append(dict(company=j.get("companyName", ""), title=j.get("title", ""),
                                location=", ".join(locs_) if locs_ else "Anywhere", remote=True,
                                url=j.get("applicationLink") or gid, description=feeds._text(j.get("description")),
                                type_hint=j.get("employmentType", ""), posted_at=feeds._ts(j.get("pubDate"))))
        if not js or not new:
            break
        time.sleep(1.0)  # 60 requests/minute limit
    return out


def _remotive(q, locs):
    js = _get("https://remotive.com/api/remote-jobs", search=q).json().get("jobs", [])
    return [dict(company=j.get("company_name", ""), title=j.get("title", ""), remote=True,
                 location=j.get("candidate_required_location") or "Anywhere", url=j.get("url", ""),
                 description=feeds._text(j.get("description")), type_hint=j.get("job_type", ""),
                 posted_at=j.get("publication_date", "")) for j in js]


def _jobicy(q, locs):
    js = _get("https://jobicy.com/api/v2/remote-jobs", count=100, tag=q).json().get("jobs", [])
    return [dict(company=j.get("companyName", ""), title=feeds.html.unescape(j.get("jobTitle", "")), remote=True,
                 location=j.get("jobGeo") or "Anywhere", url=j.get("url", ""),
                 description=feeds._text(j.get("jobDescription")), type_hint=" ".join(j.get("jobType") or []),
                 posted_at=j.get("pubDate", "")) for j in js]


def _arbeitnow(q, locs):
    out = []
    for page in range(1, 100):
        try:
            d = _get("https://www.arbeitnow.com/api/job-board-api", page=page).json()
        except (requests.RequestException, ValueError):
            break
        out += [dict(company=j.get("company_name", ""), title=j.get("title", ""), remote=bool(j.get("remote")),
                     location=j.get("location") or "Germany", url=j.get("url", ""),
                     description=feeds._text(j.get("description")), type_hint=" ".join(j.get("job_types") or []),
                     posted_at=feeds._ts(j.get("created_at"))) for j in d.get("data", [])]
        if not d.get("data") or not (d.get("links") or {}).get("next"):
            break
    return out


def _hn(q, locs):
    hits = _get("https://hn.algolia.com/api/v1/search_by_date", tags="story,author_whoishiring",
                hitsPerPage=6).json()["hits"]
    story = next((h for h in hits if "who is hiring" in (h.get("title") or "").lower()), None)
    if not story:
        return []
    r = requests.get(f"https://hn.algolia.com/api/v1/items/{story['objectID']}", headers=feeds.H, timeout=30)
    r.raise_for_status()
    out = []
    for c in r.json().get("children", []):
        raw = c.get("text") or ""
        parts = [p.strip() for p in feeds._text(raw.split("<p>")[0]).split("|") if p.strip()]
        if len(parts) < 2:
            continue
        role = next((p for p in parts[1:] if feeds.ROLE_WORDS.search(p) and not feeds.LOC_WORDS.fullmatch(p)), parts[1])
        loc = " / ".join(p for p in parts[1:] if feeds.LOC_WORDS.search(p) and p != role)[:200]
        out.append(dict(company=re.sub(r"\(.*?\)|https?://\S+", "", parts[0]).strip()[:80], title=role[:200],
                        location=loc or "See post", url=f"https://news.ycombinator.com/item?id={c['id']}",
                        description=feeds._text(raw), posted_at=c.get("created_at", "")))
    return out


def _adzuna(q, locs):
    app_id, key = env("ADZUNA_APP_ID"), env("ADZUNA_APP_KEY")
    if not (app_id and key):
        return []
    out = []
    for country in dict.fromkeys({"India": "in", "US": "us", "Europe": "gb"}.get(l, "in") for l in (locs or ["India"])):
        for page in range(1, 11):
            try:
                js = _get(f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}", app_id=app_id, app_key=key,
                          what=q, results_per_page=50, max_days_old=30).json().get("results", [])
            except requests.RequestException:
                break
            out += [dict(company=(j.get("company") or {}).get("display_name", ""), title=j.get("title", ""),
                         location=(j.get("location") or {}).get("display_name", ""), url=j.get("redirect_url", ""),
                         description=feeds._text(j.get("description")), type_hint=j.get("contract_time", ""),
                         posted_at=j.get("created", "")) for j in js]
            if len(js) < 50:
                break
    return out


# ---------- company job boards (Greenhouse / Lever / Ashby / Workable) ----------

def _gh(slug):
    for j in _get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", content="true").json().get("jobs", []):
        yield dict(title=j.get("title", ""), location=(j.get("location") or {}).get("name", ""),
                   url=j.get("absolute_url", ""), description=feeds._text(j.get("content")),
                   posted_at=j.get("updated_at", ""))


def _lever(slug):
    for j in _get(f"https://api.lever.co/v0/postings/{slug}", mode="json").json():
        c = j.get("categories") or {}
        yield dict(title=j.get("text", ""), location=c.get("location", "") or "", url=j.get("hostedUrl", ""),
                   description=j.get("descriptionPlain", "") or feeds._text(j.get("description")),
                   type_hint=c.get("commitment", ""), remote=(j.get("workplaceType") == "remote"),
                   posted_at=feeds._ts((j.get("createdAt") or 0) // 1000))


def _ashby(slug):
    for j in _get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}").json().get("jobs", []):
        yield dict(title=j.get("title", ""), location=j.get("location", "") or "", url=j.get("jobUrl", ""),
                   description=j.get("descriptionPlain", "") or feeds._text(j.get("descriptionHtml")),
                   type_hint=j.get("employmentType", ""), remote=bool(j.get("isRemote")),
                   posted_at=j.get("publishedAt", ""))


def _workable(slug):
    for j in _get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}", details="true").json().get("jobs", []):
        loc = ", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x)
        yield dict(title=j.get("title", ""), location=loc, url=j.get("url", ""),
                   description=feeds._text(j.get("description")), type_hint=j.get("employment_type", ""),
                   remote=bool(j.get("telecommuting")), posted_at=j.get("published_on", ""))


ATS = {"greenhouse": _gh, "lever": _lever, "ashby": _ashby, "workable": _workable}


def _board_jobs(lst: list[dict]) -> list[dict]:
    def one(c):
        try:
            return [dict(j, company=c["name"], website=c.get("website") or c.get("domain") or "")
                    for j in ATS[c["ats"]](c["slug"])]
        except Exception:
            return None

    out, failed = [], 0
    with ThreadPoolExecutor(max_workers=24) as ex:
        for js in ex.map(one, [c for c in lst if c.get("ats") in ATS]):
            if js is None:
                failed += 1
            else:
                out += js
    return out


def _company_boards(q, locs):
    return _board_jobs(companies())


def _yc_boards(q, locs):
    try:
        lst = json.loads(YC_FILE.read_text(encoding="utf-8"))["boards"]
    except (OSError, ValueError, KeyError):
        raise FileNotFoundError("yc_boards.json missing: click 'Rebuild YC list'")
    return _board_jobs(lst)


def yc_info() -> str:
    try:
        d = json.loads(YC_FILE.read_text(encoding="utf-8"))
        return f"{len(d['boards'])} YC boards, built {d['at'][:16].replace('T', ' ')}"
    except (OSError, ValueError, KeyError):
        return "YC list not built yet"


PROBE = {"greenhouse": ("https://boards-api.greenhouse.io/v1/boards/{}/jobs", "jobs"),
         "lever": ("https://api.lever.co/v0/postings/{}?mode=json&limit=1", None),
         "ashby": ("https://api.ashbyhq.com/posting-api/job-board/{}", "jobs"),
         "workable": ("https://apply.workable.com/api/v1/widget/accounts/{}", "jobs")}


def _probe_one(ats: str, slug: str) -> bool:
    url, key = PROBE[ats]
    r = requests.get(url.format(slug), headers=feeds.H, timeout=REQ_TIMEOUT)
    if r.status_code != 200:
        return False
    d = r.json()
    return bool(d.get(key) if key else d)


def build_yc_boards(log=print) -> int:
    """One-time mapping of hiring YC companies to their public ATS board (yc-oss open dataset)."""
    cos = requests.get("https://yc-oss.github.io/api/companies/hiring.json", headers=feeds.H, timeout=60).json()
    cos = [c for c in cos if c.get("status") in ("Active", "Public", None)]
    log(f"probing {len(cos)} hiring YC companies")

    def probe(c):
        name = c.get("name") or ""
        slugs = list(dict.fromkeys(s for s in (c.get("slug"), (c.get("slug") or "").replace("-", ""),
                                               re.sub(r"[^a-z0-9]", "", name.lower())) if s))
        for ats in ("ashby", "greenhouse", "lever", "workable"):
            for s in slugs:
                try:
                    if _probe_one(ats, s):
                        return {"name": name, "ats": ats, "slug": s, "batch": c.get("batch", ""),
                                "website": c.get("website", "")}
                except Exception:
                    continue
        return None

    with ThreadPoolExecutor(max_workers=32) as ex:
        found = [b for b in ex.map(probe, cos) if b]
    YC_FILE.write_text(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "boards": found}, indent=1),
                       encoding="utf-8")
    log(f"saved {len(found)} YC boards to {YC_FILE}")
    return len(found)


# ---------- run every source, every click ----------

def _both(fn):
    """Searchable source: run the '<keyword> intern' query too when Internship is picked."""
    def run(qs, locs):
        out, seen = [], set()
        for q in qs:
            for j in fn(q, locs):
                if j.get("url") not in seen:
                    seen.add(j.get("url"))
                    out.append(j)
        return out
    return run


def _once(fn):
    return lambda qs, locs: fn(qs[-1], locs)


SOURCES = {"himalayas": _both(_himalayas), "remotive": _both(_remotive), "jobicy": _both(_jobicy), "hn": _once(_hn),
           "arbeitnow": _once(_arbeitnow), "yc-boards": _once(_yc_boards),
           "company-boards": _once(_company_boards), "adzuna": _once(_adzuna)}


def _norm(j: dict, source: str) -> dict:
    loc = (j.get("location") or "").replace("(Remote)", "").strip(" ,") or "See post"
    text = f"{j.get('title', '')} {loc} {j.get('description', '')[:1500]}".lower()
    if j.get("remote") or _has(loc, ["remote", "anywhere", "worldwide"]):
        mode = "Hybrid" if _has(loc, ["hybrid"]) else "Remote"
    elif _has(text, ["hybrid"]):
        mode = "Hybrid"
    elif _has(text, ["remote"]) and source == "hn":
        mode = "Remote"
    else:
        mode = "Onsite"
    desc = j.get("description") or ""
    return dict(title=(j.get("title") or "").strip(), company=(j.get("company") or "").strip(), location=loc,
                mode=mode, url=j.get("url") or "", description=desc, email=find_email(desc, source), source=source,
                type_hint=(j.get("type_hint") or "").lower(), posted_at=str(j.get("posted_at") or "")[:10],
                website=j.get("website") or "")


def raw_jobs(q: str, locs: list[str], progress=None, intern=False) -> tuple[list[dict], dict[str, str]]:
    """Every source, every page, in parallel. Runs only when Find jobs is clicked; no cache, no caps."""
    qs = [f"{q} intern", q] if intern else [q]
    status, results = {}, {}

    def run(name):
        t = time.time()
        return [_norm(j, name) for j in SOURCES[name](qs, locs)], time.time() - t

    with ThreadPoolExecutor(max_workers=len(SOURCES)) as ex:
        futs = {submit(ex, run, n): n for n in SOURCES}
        for i, f in enumerate(as_completed(futs), 1):
            name = futs[f]
            try:
                js, secs = f.result()
                results[name], status[name] = js, f"{len(js)} in {secs:.0f}s"
            except Exception as e:
                status[name] = f"failed: {str(e)[:60] or type(e).__name__}"
            if progress:
                progress(i / len(SOURCES), f"{name}: {status[name]} ({i}/{len(SOURCES)} sources done)")
    return [j for js in results.values() for j in js], status


# ---------- filter + score ----------

def role_ok(j: dict, roles: list[str]) -> bool:
    t, h = j["title"], j["type_hint"]
    intern = _has(t, INTERN) or "intern" in h or (j["source"] == "hn" and _has(j["description"][:3000], INTERN))
    if not roles:
        return True
    if "Internship" in roles and intern:
        return True
    if _has(t, SENIOR):
        return False
    if "Part-time" in roles and ("part" in h or _has(t, ["part-time", "part time"])):
        return True
    if "Contract" in roles and ("contract" in h or "freelance" in h or _has(t, ["contract", "contractor", "freelance"])):
        return True
    return "Full-time" in roles and not intern and not ("part" in h or "contract" in h)


def location_ok(j: dict, locs: list[str]) -> bool:
    if not locs:
        return True
    if "Global" in locs:
        return True
    return any(_has(j["location"], LOC_WORDS[L]) for L in locs)


def eligibility(j: dict, home: str = "India") -> str:
    loc = j["location"]
    if _has(loc, LOC_WORDS.get(home, [home.lower()])):
        return home
    if j["mode"] == "Remote" and (not _has(loc, ANY_REGION) or _has(loc, ["anywhere", "worldwide", "global"])):
        return "Worldwide"
    return "Locked: " + loc[:40]


def mode_ok(j: dict, mode: str) -> bool:
    return mode in ("Any", "", None) or j["mode"] == mode


def keyword_ok(j: dict, kws: list[str]) -> bool:
    if not kws:
        return True
    words = kws + [SYN[k] for k in kws if k in SYN] + [k for k, v in SYN.items() if v in kws]
    return _has(j["title"], words) or _has(j["description"][:5000], words)


RESUME_NOISE = set("""education experience projects project skills technical languages certifications certificate
achievements activities summary objective profile contact linkedin github gmail.com email phone mobile cgpa gpa
institute university college b.tech btech bachelor technology vellore present demo link live simulation forage
intern internship jan feb mar apr may jun jul aug sep oct nov dec senior engineers cycles applying shipping
tests test core tools custom context cut non-technical undetected review""".split())


def resume_terms(resume: str, n=40) -> list[str]:
    lines = [l for l in resume.splitlines() if l.strip()]
    header = set(re.findall(r"[a-z0-9.@+#\-]+", " ".join(lines[:3]).lower()))
    body = re.sub(r"\S+@\S+|https?://\S+|www\.\S+", " ", "\n".join(lines[3:] or lines).lower())
    toks = [t.strip(".-") for t in re.findall(r"[a-z][a-z0-9+#.\-]{1,}", body)]
    toks = [t for t in toks if t not in STOP and t not in RESUME_NOISE and t not in header and len(t) > 1
            and not t.endswith("ed")]
    return [w for w, _ in Counter(toks).most_common(n)]


def score(j: dict, terms: list[str], kws: list[str]) -> int:
    if not terms:
        return 0
    text = f"{j['title']} {j['description']}".lower()
    cover = sum(1 for t in terms if re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", text)) / len(terms)
    title = 1.0 if kws and keyword_ok({"title": j["title"], "description": ""}, kws) else 0.0
    return round(100 * min(1.0, 0.75 * min(1.0, cover * 2) + 0.25 * title))


def fetch(roles: list[str], locations: list[str], mode: str, keywords: str, resume: str = "",
          progress=None, only_eligible=False, home="India", profile: dict | None = None,
          rejected: list | None = None) -> tuple[list[dict], dict[str, str]]:
    kws = []
    for k in (k.strip().lower() for k in keywords.split(",") if k.strip()):
        if re.search(r"\bintern(ship)?s?\b", k):
            roles = list(dict.fromkeys(roles + ["Internship"]))
            k = re.sub(r"\bintern(ship)?s?\b", "", k).strip()
        if k in ("remote", "hybrid", "onsite"):
            mode = k.capitalize()
            continue
        if k:
            kws.append(k)
    raw, status = raw_jobs(kws[0] if kws else "software engineer", locations, progress,
                           intern="Internship" in roles)
    from candidate import ineligible
    terms = resume_terms(resume) + [s.lower() for s in (profile or {}).get("skills", [])[:20]]
    terms = list(dict.fromkeys(terms))
    per_company = Counter(re.sub(r"\W", "", j["company"].lower()) for j in raw)
    seen, out = set(), []
    hidden = Counter()
    checks = (("role", lambda j: role_ok(j, roles)), ("location", lambda j: location_ok(j, locations)),
              ("mode", lambda j: mode_ok(j, mode)), ("keyword", lambda j: keyword_ok(j, kws)))
    for j in raw:
        k = (re.sub(r"\W", "", j["company"].lower()), re.sub(r"\W", "", j["title"].lower()))
        if not j["title"] or k in seen:
            hidden["duplicate"] += 1
            continue
        seen.add(k)
        failed = next((name for name, ok in checks if not ok(j)), None)
        if failed:
            hidden[failed] += 1
            continue
        why = ineligible(j, profile) if profile else None
        if why:
            hidden[f"not eligible: {why}"] += 1
            if rejected is not None:
                rejected.append({k: j[k] for k in ("title", "company", "location", "url")} | {"reason": why})
            continue
        el = eligibility(j, home)
        if only_eligible and el.startswith("Locked"):
            hidden["US/EU-only"] += 1
            if rejected is not None:
                rejected.append({k: j[k] for k in ("title", "company", "location", "url")} | {"reason": "US/EU-only"})
            continue
        out.append({**j, "score": score(j, terms, kws), "eligibility": el,
                    "company_jobs": per_company[k[0]]})
    out.sort(key=lambda j: (j["eligibility"].startswith("Locked"), -j["score"], not j["email"]))
    status["total"] = f"{len(raw)} fetched, {len(out)} shown"
    status["hidden"] = ", ".join(f"{n} {k}" for k, n in hidden.items()) or "none"
    return out, status


# ---------- manual boards (deep links only) ----------

def deep_links(roles: list[str], locations: list[str], mode: str, keywords: str) -> dict[str, str]:
    kw = keywords.split(",")[0].strip() or "software engineer"
    slug = re.sub(r"[^a-z0-9]+", "-", kw.lower()).strip("-")
    intern = "Internship" in roles
    loc = {"India": "India", "US": "United States", "Europe": "European Union", "Global": "Worldwide"}.get(
        (locations or ["India"])[0], "India")
    li = f"https://www.linkedin.com/jobs/search/?keywords={quote_plus(kw)}&location={quote_plus(loc)}&f_TPR=r604800"
    if intern:
        li += "&f_JT=I&f_E=1"
    li += {"Remote": "&f_WT=2", "Hybrid": "&f_WT=3", "Onsite": "&f_WT=1"}.get(mode, "")
    indeed_host = {"US": "www.indeed.com", "Europe": "uk.indeed.com"}.get((locations or ["India"])[0], "in.indeed.com")
    q = f"{kw} intern" if intern else kw
    indeed = f"https://{indeed_host}/jobs?q={quote_plus(q)}&fromage=7" + ("&l=Remote" if mode == "Remote" else "")
    naukri = f"https://www.naukri.com/{slug}-{'internship-' if intern else ''}jobs?k={quote_plus(q)}" + \
             ("&wfhType=2" if mode == "Remote" else "")
    if intern:
        internshala = f"https://internshala.com/internships/{'work-from-home-' if mode == 'Remote' else ''}{slug}-internships/"
    else:
        internshala = f"https://internshala.com/jobs/{'work-from-home-' if mode == 'Remote' else ''}{slug}-jobs/"
    wellfound = f"https://wellfound.com/role/{'r/' if mode == 'Remote' else ''}{slug}"
    yc = f"https://www.workatastartup.com/jobs?query={quote_plus(kw)}" + ("&jobType=intern" if intern else "")
    return {"LinkedIn Jobs": li, "Naukri": naukri, "Internshala": internshala, "Indeed": indeed,
            "Wellfound": wellfound, "YC Work at a Startup": yc}


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["build-yc"]:
        build_yc_boards()
