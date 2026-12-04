import hashlib
import json
import re
import threading
import time
from datetime import date
from urllib.parse import quote_plus, urlparse

import httpx
import yaml

from hunt.config import ROOT, env, user_dir

SITES_FILE = ROOT / "sites.yaml"
CACHE_SECS = 6 * 3600
MAX_WORDS = 32
_lock = threading.Lock()


class SearchError(Exception):
    pass


def conf() -> dict:
    with open(SITES_FILE, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def google(q: str) -> str:
    return "https://www.google.com/search?q=" + quote_plus(q)


def q(*parts: str) -> str:
    return " ".join(f'"{p}"' for p in parts if p)


def _words(s: str) -> int:
    return len(s.split())


def _domain(site: str) -> str:
    return site.split("/")[0]


def _json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _cache_get(key: str):
    c = _json(user_dir() / "xray_cache.json", {})
    hit = c.get(key)
    return hit["v"] if hit and time.time() - hit["t"] < CACHE_SECS else None


def _cache_put(key: str, v) -> None:
    with _lock:
        p = user_dir() / "xray_cache.json"
        c = {k: x for k, x in _json(p, {}).items() if time.time() - x["t"] < CACHE_SECS}
        c[key] = {"t": time.time(), "v": v}
        p.write_text(json.dumps(c), encoding="utf-8")


def _bump(provider: str) -> None:
    with _lock:
        p = user_dir() / "xray_usage.json"
        u = _json(p, {})
        m = date.today().strftime("%Y-%m")
        u.setdefault(m, {}).setdefault(provider, 0)
        u[m][provider] += 1
        p.write_text(json.dumps(u), encoding="utf-8")


def _tavily(text: str, domains: list[str], n: int = 20) -> list[dict]:
    body = {"query": text[:390], "max_results": n, "search_depth": "basic"}
    if domains:
        body["include_domains"] = sorted({_domain(d) for d in domains})
    r = httpx.post("https://api.tavily.com/search", timeout=30, json=body,
                   headers={"Authorization": f"Bearer {env('TAVILY_API_KEY')}"})
    _bump("tavily")
    if r.status_code >= 400:
        raise SearchError(f"Tavily HTTP {r.status_code}: {r.text[:160]}")
    return [{"title": x.get("title", ""), "url": x.get("url", ""), "snippet": x.get("content", "")[:600]}
            for x in r.json().get("results", [])]


def _serpapi(gq: str, n: int = 20) -> list[dict]:
    r = httpx.get("https://serpapi.com/search.json", timeout=30,
                  params={"engine": "google", "q": gq, "num": n, "api_key": env("SERPAPI_KEY")})
    _bump("serpapi")
    if r.status_code >= 400:
        raise SearchError(f"SerpApi HTTP {r.status_code}: {r.text[:160]}")
    return [{"title": x.get("title", ""), "url": x.get("link", ""), "snippet": x.get("snippet", "")}
            for x in r.json().get("organic_results", [])]


def search(text: str, domains: list[str], gq: str) -> tuple[list[dict], str]:
    key = hashlib.md5(json.dumps([text, sorted(domains), gq]).encode()).hexdigest()
    hit = _cache_get(key)
    if hit is not None:
        return hit, "cache"
    errors = []
    if env("TAVILY_API_KEY"):
        try:
            res = _tavily(text, domains)
            _cache_put(key, res)
            return res, "tavily"
        except (SearchError, httpx.HTTPError, ValueError) as e:
            errors.append(str(e))
    if env("SERPAPI_KEY"):
        try:
            res = _serpapi(gq)
            _cache_put(key, res)
            return res, "serpapi"
        except (SearchError, httpx.HTTPError, ValueError) as e:
            errors.append(str(e))
    if not errors:
        raise SearchError("Auto mode needs a Tavily or SerpApi key (Settings). Free mode works without one.")
    raise SearchError(" | ".join(errors))


_quota: dict[int, tuple[float, dict]] = {}


def quota(uid: int) -> dict:
    hit = _quota.get(uid)
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    used = _json(user_dir() / "xray_usage.json", {}).get(date.today().strftime("%Y-%m"), {})
    out = {"tavily": None, "serpapi": None, "used_this_month": used,
           "auto": bool(env("TAVILY_API_KEY") or env("SERPAPI_KEY"))}
    if env("TAVILY_API_KEY"):
        try:
            j = httpx.get("https://api.tavily.com/usage", timeout=10,
                          headers={"Authorization": f"Bearer {env('TAVILY_API_KEY')}"}).json()
            k, a = j.get("key") or {}, j.get("account") or {}
            lim, use = k.get("limit") or a.get("plan_limit"), k.get("usage") if k.get("limit") else a.get("plan_usage")
            out["tavily"] = {"left": (lim - use) if lim is not None and use is not None else None, "limit": lim}
        except (httpx.HTTPError, ValueError, TypeError):
            out["tavily"] = {"left": None, "limit": None}
    if env("SERPAPI_KEY"):
        try:
            j = httpx.get("https://serpapi.com/account.json", timeout=10, params={"api_key": env("SERPAPI_KEY")}).json()
            out["serpapi"] = {"left": j.get("total_searches_left", j.get("plan_searches_left")),
                              "limit": j.get("searches_per_month")}
        except (httpx.HTTPError, ValueError):
            out["serpapi"] = {"left": None, "limit": None}
    _quota[uid] = (time.time(), out)
    return out


ROLE_TERM = {"Internship": "intern", "Part-time": "part-time", "Contract": "contract"}
LOC_NAME = {"India": "India", "US": "United States", "Europe": "Europe"}


def _base(roles: list[str], keywords: str) -> str:
    kws = [k.strip() for k in keywords.split(",") if k.strip()]
    role = next((ROLE_TERM[r] for r in roles if r in ROLE_TERM), "")
    return q(kws[0] if kws else "software engineer", role)


def groups_for(locations: list[str]) -> dict:
    gs = conf().get("groups", {})
    if not locations or "Global" in locations:
        return gs
    return {k: g for k, g in gs.items() if g.get("locations") == "all" or set(g.get("locations") or []) & set(locations)}


def _chunks(base: str, sites: list[str]) -> list[list[str]]:
    per = max(1, (MAX_WORDS - _words(base) - 1) // 2)
    return [sites[i:i + per] for i in range(0, len(sites), per)]


def _site_or(sites: list[str]) -> str:
    return "(" + " OR ".join(f"site:{s}" for s in sites) + ")"


def job_links(roles: list[str], locations: list[str], keywords: str) -> list[dict]:
    base = _base(roles, keywords)
    out = []
    for gid, g in groups_for(locations).items():
        parts = _chunks(f"({base})", list(g["sites"]))
        for i, chunk in enumerate(parts):
            label = g["label"] + (f" ({i + 1}/{len(parts)})" if len(parts) > 1 else "")
            out.append({"group": gid, "label": label, "url": google(f"({base}) {_site_or(chunk)}")})
    loc = " ".join(LOC_NAME[l] for l in locations if l in LOC_NAME)
    out.append({"group": "all", "label": "All of Google", "url": google(f"{base} (apply OR careers OR hiring) {loc}".strip())})
    return out


def _site_of(url: str, sites: dict) -> str:
    p = urlparse(url)
    host, path = p.netloc.lower().removeprefix("www."), p.path
    for s in sorted(sites, key=len, reverse=True):
        d, _, sp = s.partition("/")
        if (host == d or host.endswith("." + d)) and path.startswith("/" + sp if sp else "/"):
            return s
    return ""


def _is_job(url: str, rule: dict, drop: str) -> bool:
    p = urlparse(url)
    full = p.path + ("?" + p.query if p.query else "")
    return bool(re.search(rule["job"], full)) if rule and rule.get("job") else not re.search(drop, full)


SLUG_HOSTS = ("greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "smartrecruiters.com")
SUB_HOSTS = ("myworkdayjobs.com", "recruitee.com", "teamtailor.com", "personio.com", "breezy.hr", "bamboohr.com")
SITE_WORDS = re.compile(r"(?i)\s*[|\-–·]\s*(linkedin|indeed(\.com)?|glassdoor|naukri(\.com)?|internshala|monster|"
                        r"ziprecruiter|wellfound|built in|dice|foundit|instahyre|cutshort|seek|jobstreet|reed(\.co\.uk)?|"
                        r"stepstone|xing|bayt|glints|remote ok|we work remotely|himalayas|remotive|jobicy)\b.*$")


def _company_from_url(url: str) -> str:
    p = urlparse(url)
    host, segs = p.netloc.lower(), [s for s in p.path.split("/") if s]
    if any(host.endswith(h) for h in SLUG_HOSTS) and segs:
        return segs[0].replace("-", " ").title()
    if any(host.endswith(h) for h in SUB_HOSTS):
        return host.split(".")[0].replace("-", " ").title()
    return ""


def _job_from(r: dict, site: str) -> dict | None:
    from jobs import LOC_WORDS, find_email
    t = re.sub(r"(?i)^job application for\s+", "", r["title"]).strip()
    t = SITE_WORDS.sub("", t).strip()
    slug, location = _company_from_url(r["url"]), ""
    company = slug
    parts = [x.strip() for x in re.split(r"\s+[-–|]\s+", t) if x.strip()]
    same = [x for x in parts if slug and _norm(x) == _norm(slug)]
    m = re.match(r"(?i)(.+?)\s+hiring\s+(.+?)\s+in\s+(.+)$", t)
    m2 = re.match(r"(.+?)\s+(?:at|@)\s+(.+)$", t)
    if m:
        company, title, location = m.group(1), m.group(2), m.group(3)
    elif same:
        company = same[0]
        title = next((x for x in parts if x is not same[0]), "")
    elif m2:
        title, company = m2.group(1), m2.group(2)
    else:
        title = parts[0] if parts else ""
        company = slug or (parts[1] if len(parts) > 1 else "")
    title = re.sub(r"\s+", " ", title).strip(" -–|")
    if not title or not company or len(title) > 120:
        return None
    text = f"{title} {r['snippet']}"
    if not location:
        hits = [w for words in LOC_WORDS.values() for w in words
                if len(w) > 3 and re.search(rf"(?i)\b{re.escape(w)}\b", text)]
        location = hits[0].title() if hits else ""
    mode = "Remote" if re.search(r"(?i)\bremote\b", text) else "Hybrid" if re.search(r"(?i)\bhybrid\b", text) else "Onsite"
    return dict(title=title, company=company.strip(), location=location or "See post", mode=mode, url=r["url"],
                description=r["snippet"], email=find_email(r["snippet"], "x-ray"), source=f"x-ray · {_domain(site)}",
                type_hint="", posted_at="", website="")


def run_jobs(roles, locations, keywords, prog) -> tuple[list[dict], dict]:
    cfg = conf()
    drop = cfg.get("default_drop", r"/search")
    base = _base(roles, keywords)
    groups = groups_for(locations)
    out, status, seen = [], {}, set()
    for i, (gid, g) in enumerate(groups.items(), 1):
        sites = g["sites"]
        try:
            res, prov = search(f"{base} job", list(sites), f"({base}) {_site_or(list(sites))}")
        except SearchError as e:
            status[g["label"]] = f"failed: {str(e)[:80]}"
            prog(i / len(groups), f"{g['label']}: failed")
            continue
        kept = 0
        for r in res:
            site = _site_of(r["url"], sites)
            if not site or r["url"] in seen or not _is_job(r["url"], sites[site], drop):
                continue
            j = _job_from(r, site)
            if j:
                seen.add(r["url"])
                out.append(j)
                kept += 1
        status[g["label"]] = f"{kept} job posts of {len(res)} results ({prov})"
        prog(i / len(groups), f"{g['label']}: {kept} job posts")
    return out, status


TA = '("talent acquisition" OR recruiter OR "HR" OR "people ops")'
HM = '("engineering manager" OR "hiring manager" OR founder OR CTO OR "head of engineering")'
PEOPLE_SETS = [("ta", "Recruiters / talent acquisition", TA, "talent acquisition recruiter HR people ops"),
               ("hm", "Hiring managers / founders", HM, "engineering manager hiring manager founder CTO head of engineering")]


def people_links(company: str) -> list[dict]:
    return [{"id": k, "label": label, "url": google(f'site:linkedin.com/in {ops} "{company}"')}
            for k, label, ops, _ in PEOPLE_SETS]


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _mentions(company: str, text: str) -> bool:
    c = _norm(company)
    return len(c) >= 2 and c in _norm(text)


NAME_OK = re.compile(r"^[A-Za-zÀ-ÿ'.\-]+(?: [A-Za-zÀ-ÿ'.\-]+){0,3}$")
LOC_RX = [re.compile(r"(?i)location:\s*([^·|\n]{3,60})"),
          re.compile(r"([A-Z][A-Za-z'-]+(?: [A-Z][A-Za-z'-]+){0,2},\s*[A-Z][A-Za-z'-]+(?: [A-Z][A-Za-z'-]+){0,2}(?:,\s*[A-Z][A-Za-z'-]+(?: [A-Z][A-Za-z'-]+){0,2})?)\s*·")]


def _loc(snippet: str) -> str:
    for rx in LOC_RX:
        m = rx.search(snippet or "")
        if m:
            return m.group(1).strip(" .")
    return ""


def _pid(url: str) -> str:
    return hashlib.md5(url.split("?")[0].rstrip("/").lower().encode()).hexdigest()[:12]


def _platform(url: str) -> str:
    p = urlparse(url)
    host, segs = p.netloc.lower().removeprefix("www."), [s for s in p.path.split("/") if s]
    if host.endswith("linkedin.com") and segs[:1] == ["in"] and len(segs) >= 2:
        return "linkedin"
    if host.endswith("xing.com") and segs[:1] == ["profile"]:
        return "xing"
    if host == "github.com" and len(segs) == 1:
        return "github"
    if host in ("x.com", "twitter.com") and len(segs) == 1 and segs[0] not in ("search", "home", "explore", "i"):
        return "x"
    if host.endswith("wantedly.com") and segs[:1] == ["id"]:
        return "wantedly"
    if host.endswith(("wellfound.com",)) and segs[:1] == ["u"] or host in ("read.cv", "polywork.com"):
        return "profile"
    if host.endswith(("medium.com", "dev.to", "substack.com", "hashnode.dev")):
        return "blog"
    if host.endswith(("sessionize.com", "meetup.com", "confengine.com")):
        return "event"
    return "site"


def _person(r: dict, company: str) -> dict | None:
    url, title, snip = r["url"], r.get("title", ""), r.get("snippet", "")
    plat = _platform(url)
    if not _mentions(company, f"{title} {snip}"):
        return None
    name, role, comp = "", "", company
    if plat in ("linkedin", "xing", "wantedly", "profile"):
        t = re.sub(r"(?i)\s*[|·-]\s*(linkedin|xing|wantedly|wellfound|read\.cv|polywork)\s*$", "", title)
        parts = [x.strip() for x in re.split(r"\s+[-–|]\s+", t) if x.strip()]
        name = parts[0] if parts else ""
        role = parts[1] if len(parts) > 1 else ""
        comp = parts[2] if len(parts) > 2 else company
    elif plat == "github":
        m = re.match(r"(\S+)\s+\(([^)]+)\)", title)
        name = m.group(2) if m else ""
    elif plat == "x":
        m = re.match(r"(.+?)\s+\(@\w+\)", title)
        name = m.group(1) if m else ""
    else:
        m = re.search(r"\bby\s+([A-Z][\w.'-]+(?:\s+[A-Z][\w.'-]+){1,2})", f"{title} {snip}")
        name = m.group(1) if m else ""
    name = re.sub(r"\s+", " ", name).strip()
    if not name or not NAME_OK.match(name) or _mentions(company, name):
        return None
    return {"id": _pid(url), "name": name, "title": role, "company": comp or company, "location": _loc(snip),
            "platform": plat, "url": url, "links": {plat: url}, "snippet": snip[:400], "source": url}


def run_people(company: str) -> tuple[list[dict], list[str]]:
    people, notes = {}, []
    for k, label, ops, words in PEOPLE_SETS:
        try:
            res, prov = search(f'"{company}" {words} LinkedIn', ["linkedin.com"], f'site:linkedin.com/in {ops} "{company}"')
        except SearchError as e:
            notes.append(f"{label}: {e}")
            continue
        notes.append(f"{label}: {len(res)} results ({prov})")
        for r in res:
            if _platform(r["url"]) != "linkedin":
                continue
            p = _person(r, company)
            if p and p["id"] not in people:
                p["group"] = label
                people[p["id"]] = p
    return list(people.values()), notes


NATIONALITY = {"India": "Indian", "Pakistan": "Pakistani", "Bangladesh": "Bangladeshi", "Nepal": "Nepali",
               "Sri Lanka": "Sri Lankan", "China": "Chinese", "Nigeria": "Nigerian", "Kenya": "Kenyan",
               "Brazil": "Brazilian", "Mexico": "Mexican", "Philippines": "Filipino", "Vietnam": "Vietnamese",
               "Indonesia": "Indonesian", "Egypt": "Egyptian", "Turkey": "Turkish", "Iran": "Iranian"}
SCORE = {"Alumni": 3, "Same role": 2, "Diaspora": 2, "Same stack": 1, "Same office": 1, "Public builder": 1}
SENIOR_WORDS = r"(?i)\b(senior|sr\.?|staff|principal|lead|junior|jr\.?|intern(ship)?|new grad|graduate|trainee|i{1,3}|iv)\b"


def _college(c: str) -> str:
    return re.sub(r"\s*\(.*?\)\s*", " ", c or "").split(",")[0].strip()


def referral_plan(job: dict, me: dict, prof: dict) -> dict:
    desc = job.get("description", "").lower()
    skills = [s for s in (prof or {}).get("skills", []) if s and s.lower() in desc]
    skills = sorted(skills, key=lambda s: -desc.count(s.lower()))[:2]
    country = (prof or {}).get("country") or ""
    city = re.split(r"[,/;(]", job.get("location") or "")[0].strip()
    if re.search(r"(?i)remote|anywhere|worldwide|see post|global", city):
        city = ""
    return {"company": job["company"], "title": job["title"],
            "college": _college((prof or {}).get("college") or me.get("college", "")),
            "country": country, "nationality": NATIONALITY.get(country, ""),
            "role": re.sub(r"\s+", " ", re.sub(SENIOR_WORDS, "", job["title"])).strip(" ,-–/"),
            "skills": skills, "my_skill": ((prof or {}).get("skills") or [""])[0], "city": city}


def _people_domains(free: bool = False) -> list[str]:
    src = conf().get("people_sources", {})
    return [d for k, ds in src.items() for d in ds if free or k != "maimai"]


CORE_PEOPLE = ["linkedin.com/in", "xing.com/profile", "github.com", "x.com", "wellfound.com/u", "read.cv",
               "medium.com", "dev.to"]
BUILDER_SITES = ["github.com", "dev.to", "medium.com", "substack.com", "hashnode.dev"]


def referral_sets(p: dict) -> list[dict]:
    c, sets = p["company"], []
    if p["college"]:
        sets.append({"id": "alumni", "label": "Alumni", "q": q(c, p["college"])})
    if p["country"]:
        nat = f' OR "{p["nationality"]}"' if p["nationality"] else ""
        sets.append({"id": "diaspora", "label": "Diaspora", "q": f'"{c}" ("{p["country"]}"{nat})' + (f' "{p["city"]}"' if p["city"] else "")})
    if p["role"]:
        sets.append({"id": "role", "label": "Same role", "q": f'"{c}" ("{p["role"]}" OR "{p["title"]}")'})
    if p["skills"]:
        sets.append({"id": "stack", "label": "Same stack", "q": q(c, *p["skills"])})
    if p["city"]:
        sets.append({"id": "office", "label": "Same office", "q": q(c, p["city"])})
    sets.append({"id": "builders", "label": "Public builders", "q": q(c, p["my_skill"]), "sites": BUILDER_SITES})
    for s in sets:
        s["url"] = google(f'{s["q"]} {_site_or(s.get("sites") or CORE_PEOPLE)}')
    sets.append({"id": "maimai", "label": "Maimai (China)", "q": q(c), "url": google(f'site:maimai.cn "{c}"')})
    return sets


def _tags(person: dict, p: dict) -> list[str]:
    text = f"{person['title']} {person['snippet']}".lower()
    loc = person["location"].lower()
    tags = []
    if p["college"] and p["college"].lower() in text:
        tags.append("Alumni")
    words = [w.lower() for w in (p["country"], p["nationality"]) if w]
    if words and loc and any(w in text for w in words) and p["country"].lower() not in loc:
        tags.append("Diaspora")
    if p["role"] and p["role"].lower() in text:
        tags.append("Same role")
    if any(s.lower() in text for s in p["skills"]):
        tags.append("Same stack")
    if p["city"] and p["city"].lower() in f"{text} {loc}":
        tags.append("Same office")
    if person["platform"] in ("github", "blog", "x", "event"):
        tags.append("Public builder")
    return tags


def run_referrers(job: dict, p: dict, known_names: set[str], company_domain: str) -> tuple[list[dict], list[str]]:
    c = p["company"]
    doms = _people_domains()
    calls = []
    a = [x for x in (p["college"], p["country"], p["nationality"]) if x]
    if a:
        calls.append(("Alumni / diaspora", f'"{c}" ' + " OR ".join(f'"{x}"' for x in a), doms))
    b = [x for x in ([p["role"], p["title"]] + p["skills"]) if x]
    if b:
        calls.append(("Same role / stack", f'"{c}" ' + " OR ".join(f'"{x}"' for x in b), doms))
    if p["city"]:
        calls.append(("Same office", q(c, p["city"]), doms))
    calls.append(("Public builders", f'"{c}" {p["my_skill"]} engineer'.strip(),
                  BUILDER_SITES + ([company_domain] if company_domain else [])))
    found: dict[str, dict] = {}
    notes = []
    for label, text, domains in calls[:4]:
        gq = f"{text} {_site_or([d for d in domains if d in CORE_PEOPLE + BUILDER_SITES] or CORE_PEOPLE)}"
        try:
            res, prov = search(text, domains, gq)
        except SearchError as e:
            notes.append(f"{label}: {e}")
            continue
        notes.append(f"{label}: {len(res)} results ({prov})")
        for r in res:
            person = _person(r, c)
            if not person:
                continue
            person["tags"] = _tags(person, p)
            key = _norm(person["name"]) + "|" + _norm(c)
            if _norm(person["name"]) in known_names:
                continue
            if key in found:
                f = found[key]
                f["links"].update(person["links"])
                f["tags"] = sorted(set(f["tags"]) | set(person["tags"]), key=list(SCORE).index)
                f["title"] = f["title"] or person["title"]
                f["location"] = f["location"] or person["location"]
                f["sources"].append(person["url"])
            else:
                person["sources"] = [person["url"]]
                found[key] = person
    out = list(found.values())
    for x in out:
        x["score"] = sum(SCORE[t] for t in x["tags"])
        x["country"] = (x["location"].split(",")[-1].strip() if x["location"] else "")
    out.sort(key=lambda x: (-x["score"], x["name"]))
    return out[:15], notes


def guess_emails(name: str, domain: str) -> dict:
    parts = [re.sub(r"[^a-z]", "", w.lower()) for w in name.split()]
    parts = [w for w in parts if w]
    if not parts or not domain:
        return {"domain": domain, "mx": False, "guesses": [], "note": "Need a name and the company's website domain"}
    first, last = parts[0], parts[-1] if len(parts) > 1 else ""
    pats = [f"{first}.{last}", f"{first}", f"{first[0]}{last}", f"{first}{last}", f"{first}_{last}", f"{first}{last[:1]}"] \
        if last else [first]
    mx = False
    try:
        j = httpx.get("https://dns.google/resolve", params={"name": domain, "type": "MX"}, timeout=10).json()
        mx = any(a.get("type") == 15 for a in j.get("Answer", []))
    except (httpx.HTTPError, ValueError):
        pass
    return {"domain": domain, "mx": mx, "guesses": [f"{x}@{domain}" for x in dict.fromkeys(pats)],
            "note": "UNVERIFIED guesses from common name patterns. " +
                    ("The domain accepts email (MX found)." if mx else "No mail server (MX) found for this domain.")}
