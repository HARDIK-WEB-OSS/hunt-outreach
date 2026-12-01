"""Free job sources that need no key and no account.

Each source returns job dicts: ext, company, title, location, url, description, posted_at, via,
plus optional type_hint (employment type text) and remote_hint (bool).

  remotive / remoteok / jobicy / himalayas / weworkremotely   remote job boards with public feeds (global hiring)
  arbeitnow                                                    Europe (mostly Germany), public feed
  hn                                                           Hacker News "Who is hiring?" monthly thread (startups, YC)
  yc                                                           Y Combinator companies that are hiring, read from their
                                                               own Greenhouse/Lever/Ashby/Workable boards
LinkedIn / Indeed / Naukri / Glassdoor have no free public feed; they come in through JSearch (free RapidAPI key).
"""
import html
import json
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import requests

from .config import DATA

H = {"User-Agent": "Mozilla/5.0 (personal job search script)"}
T = 45


def _text(h):
    from .jobs import _text as t
    return t(h)


def _get(url, **kw):
    r = requests.get(url, headers=H, timeout=T, **kw)
    r.raise_for_status()
    return r


def _ts(v):
    try:
        return datetime.utcfromtimestamp(int(v)).isoformat()
    except (TypeError, ValueError):
        return str(v or "")


# ---------------- remote boards ----------------

def remotive(queries):
    for j in _get("https://remotive.com/api/remote-jobs").json().get("jobs", []):
        yield dict(ext=str(j["id"]), company=(j.get("company_name") or "").strip(), title=j.get("title", ""),
                   location=(j.get("candidate_required_location") or "Remote") + " (Remote)", url=j.get("url", ""),
                   description=_text(j.get("description")), posted_at=j.get("publication_date", ""), via="remotive",
                   type_hint=j.get("job_type", ""), remote_hint=True)


def remoteok(queries):
    for j in _get("https://remoteok.com/api").json()[1:]:  # item 0 is the legal notice
        if not j.get("id"):
            continue
        yield dict(ext=str(j["id"]), company=j.get("company", ""), title=j.get("position", ""),
                   location=(j.get("location") or "Remote") + " (Remote)", url=j.get("url", ""),
                   description=_text(j.get("description")) + " " + " ".join(j.get("tags") or []),
                   posted_at=j.get("date", ""), via="remoteok", remote_hint=True)


def jobicy(queries):
    seen = set()
    for tag in ("", "machine learning", "python", "data science", "ai"):
        url = "https://jobicy.com/api/v2/remote-jobs?count=100" + (f"&tag={tag}" if tag else "")
        try:
            jobs = _get(url).json().get("jobs", [])
        except (requests.RequestException, ValueError):
            continue
        for j in jobs:
            if j["id"] in seen:
                continue
            seen.add(j["id"])
            yield dict(ext=str(j["id"]), company=j.get("companyName", ""), title=html.unescape(j.get("jobTitle", "")),
                       location=(j.get("jobGeo") or "Anywhere") + " (Remote)", url=j.get("url", ""),
                       description=_text(j.get("jobDescription")), posted_at=j.get("pubDate", ""), via="jobicy",
                       type_hint=" ".join(j.get("jobType") or []), remote_hint=True)


def himalayas(queries):
    seen = set()
    for q in queries:
        try:
            jobs = _get("https://himalayas.app/jobs/api/search", params={"q": q, "limit": 20}).json().get("jobs", [])
        except (requests.RequestException, ValueError):
            continue
        for j in jobs:
            gid = j.get("guid") or j.get("applicationLink")
            if not gid or gid in seen:
                continue
            seen.add(gid)
            locs = j.get("locationRestrictions") or []
            yield dict(ext=gid.rstrip("/").rsplit("/", 1)[-1][:120], company=j.get("companyName", ""),
                       title=j.get("title", ""), location=(", ".join(locs) if locs else "Anywhere") + " (Remote)",
                       url=j.get("applicationLink") or gid, description=_text(j.get("description")),
                       posted_at=_ts(j.get("pubDate")), via="himalayas", type_hint=j.get("employmentType", ""),
                       remote_hint=True)
        time.sleep(0.5)


def weworkremotely(queries):
    root = ET.fromstring(_get("https://weworkremotely.com/remote-jobs.rss").content)
    for it in root.iter("item"):
        g = lambda k: (it.findtext(k) or "").strip()
        title = g("title")
        company, _, role = title.partition(":")
        yield dict(ext=g("guid") or g("link"), company=company.strip(), title=(role or title).strip(),
                   location=(g("region") or "Anywhere") + " (Remote)", url=g("link"), description=_text(g("description")),
                   posted_at=g("pubDate"), via="weworkremotely", type_hint=g("type"), remote_hint=True)


def arbeitnow(queries):
    for page in (1, 2, 3):
        try:
            data = _get("https://www.arbeitnow.com/api/job-board-api", params={"page": page}).json().get("data", [])
        except (requests.RequestException, ValueError):
            break
        for j in data:
            yield dict(ext=j["slug"], company=j.get("company_name", ""), title=j.get("title", ""),
                       location=(j.get("location") or "Germany") + (" (Remote)" if j.get("remote") else ""),
                       url=j.get("url", ""), description=_text(j.get("description")), posted_at=_ts(j.get("created_at")),
                       via="arbeitnow", type_hint=" ".join(j.get("job_types") or []), remote_hint=bool(j.get("remote")))


# ---------------- Hacker News "Who is hiring?" ----------------

ROLE_WORDS = re.compile(r"(?i)engineer|developer|scientist|intern|research|ml|ai|data|software|swe|founding|backend|"
                        r"frontend|full.?stack|devops|designer|product|analyst")
LOC_WORDS = re.compile(r"(?i)remote|onsite|on-site|hybrid|anywhere|worldwide|[A-Z][a-z]+,\s*[A-Z]{2}\b|india|usa|\bus\b|"
                       r"\buk\b|europe|london|berlin|new york|nyc|san francisco|\bsf\b|bangalore|bengaluru|toronto")


def hn(queries):
    hits = _get("https://hn.algolia.com/api/v1/search_by_date",
                params={"tags": "story,author_whoishiring", "hitsPerPage": 6}).json()["hits"]
    story = next((h for h in hits if "who is hiring" in (h.get("title") or "").lower()), None)
    if not story:
        return
    thread = _get(f"https://hn.algolia.com/api/v1/items/{story['objectID']}").json()
    for c in thread.get("children", []):
        raw = c.get("text") or ""
        if not raw:
            continue
        first = _text(raw.split("<p>")[0])
        parts = [p.strip() for p in first.split("|") if p.strip()]
        if len(parts) < 2:
            continue
        company = re.sub(r"\(.*?\)|https?://\S+", "", parts[0]).strip()[:80]
        role = next((p for p in parts[1:] if ROLE_WORDS.search(p) and not LOC_WORDS.fullmatch(p)), parts[1])
        loc = " / ".join(p for p in parts[1:] if LOC_WORDS.search(p) and p != role)[:200]
        link = re.search(r'href="([^"]+)"', raw)
        yield dict(ext=str(c["id"]), company=company, title=role[:200], location=loc or "See post",
                   url=f"https://news.ycombinator.com/item?id={c['id']}", description=_text(raw),
                   posted_at=c.get("created_at", ""), via="hn-whoishiring",
                   apply_hint=html.unescape(link.group(1)) if link else "")


# ---------------- Y Combinator companies (their own job boards) ----------------

YC_CACHE = DATA / "yc_boards.json"
YC_AI_TAGS = re.compile(r"(?i)\bai\b|machine learning|artificial intelligence|generative|nlp|llm|developer tools|"
                        r"data|analytics|search|robotics|computer vision|ml")


def _probe(slugs):
    from .jobs import ATS
    for slug in slugs:
        for ats in ("ashby", "greenhouse", "lever", "workable"):
            try:
                if next(iter(ATS[ats](slug)), None):
                    return ats, slug
            except Exception:
                pass
    return None


def yc_boards(log=print, max_age_days=7):
    """YC companies currently hiring -> their public ATS board. Probed once a week and cached (data/yc_boards.json)."""
    try:
        cache = json.loads(YC_CACHE.read_text(encoding="utf-8"))
        if datetime.fromisoformat(cache["at"]) > datetime.now() - timedelta(days=max_age_days):
            return cache["boards"]
    except (OSError, ValueError, KeyError):
        pass
    companies = _get("https://yc-oss.github.io/api/companies/hiring.json").json()
    want = [c for c in companies if c.get("status") == "Active" and (
        YC_AI_TAGS.search(" ".join(c.get("tags") or []) + " " + (c.get("industry") or "") + " " + (c.get("one_liner") or ""))
        or any(r in ("India", "Remote", "Fully Remote") for r in (c.get("regions") or [])))]
    log(f"  yc: probing job boards of {len(want)} hiring YC companies (first run takes a few minutes, then cached a week)")

    def one(c):
        slug = c.get("slug") or ""
        cands = list(dict.fromkeys([slug, slug.replace("-", ""), re.sub(r"[^a-z0-9]", "", (c.get("name") or "").lower())]))
        hit = _probe([s for s in cands if s])
        if not hit:
            return None
        from .jobs import _domain
        return {"name": c["name"], "domain": _domain(c.get("website", "")), "ats": hit[0], "slug": hit[1],
                "batch": c.get("batch", "")}

    with ThreadPoolExecutor(max_workers=24) as ex:
        boards = [b for b in ex.map(one, want) if b]
    YC_CACHE.write_text(json.dumps({"at": datetime.now().isoformat(), "boards": boards}, indent=1), encoding="utf-8")
    log(f"  yc: {len(boards)} YC companies have a public job board")
    return boards


FEEDS = {"remotive": remotive, "remoteok": remoteok, "jobicy": jobicy, "himalayas": himalayas,
         "weworkremotely": weworkremotely, "arbeitnow": arbeitnow, "hn": hn}
