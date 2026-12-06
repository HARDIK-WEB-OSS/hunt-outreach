"""Cold email to companies: pick companies, research each one from its own website, find people and addresses,
write a different email for every company from what it builds and what your resume shows, check it for spam
signals, then send through your Gmail with the warmup cap. Nothing here invents facts: every company claim in an
email must be a quote from the company's own pages, and every claim about you a quote from your resume."""
import hashlib
import json
import re
import smtplib
import ssl
import threading
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup
from rapidfuzz import fuzz

import drafts
import xray
from groqllm import GroqError, chat_json
from hunt import db
from hunt.config import env, settings, user_dir
from jobs import BAD_EMAIL, EMAIL

UA = "Mozilla/5.0 (compatible; hunt-outreach/1.0; personal job search; respects robots.txt)"
NOT_COMPANY = ("linkedin.", "indeed.", "glassdoor.", "naukri.", "greenhouse.io", "lever.co", "ashbyhq.com", "workable.com",
               "smartrecruiters.com", "myworkdayjobs.com", "wellfound.com", "ycombinator.com", "crunchbase.com",
               "facebook.com", "twitter.com", "x.com", "instagram.com", "youtube.com", "wikipedia.org", "github.com",
               "medium.com", "tracxn.com", "zoominfo.com", "pitchbook.com", "f6s.com", "builtin.com", "angel.co",
               "internshala.", "foundit.", "instahyre.", "cutshort.", "unstop.", "google.", "bing.", "yahoo.",
               "apple.com/app", "play.google", "producthunt.com", "inc42.com", "yourstory.com", "techcrunch.com",
               "economictimes.", "forbes.", "reddit.com", "quora.com", "oraclecloud.com", "recruitee.com",
               "personio.", "breezy.hr", "jobvite.com", "icims.com", "taleo.net", "successfactors.", "amazon.jobs")
PAGE_WORDS = ("about", "company", "team", "mission", "careers", "jobs", "join", "blog", "news", "product", "platform",
              "contact", "story", "people", "founders", "customers", "solutions", "research", "press", "culture")
ROLE_LOCAL = {"jobs", "careers", "career", "hiring", "talent", "recruiting", "recruitment", "hr", "people", "join",
              "hello", "hi", "contact", "info", "team", "founders", "founder", "ceo", "cto", "engineering", "eng", "work"}
NEVER_LOCAL = re.compile(r"(?i)^(no-?reply|do-?not-?reply|mailer-daemon|postmaster|abuse|privacy|legal|gdpr|dpo|security|"
                         r"billing|invoice|accounts|payments?|support|help|sales|press|media|pr|investors?|ir|"
                         r"unsubscribe|bounce|notifications?|alerts?|webmaster|admin|compliance|fraud)$")
FREE_MAIL = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "proton.me", "protonmail.com", "icloud.com",
             "rediffmail.com", "yahoo.co.in", "live.com", "aol.com", "zoho.com"}
SHORTENERS = ("bit.ly", "tinyurl.", "goo.gl", "t.co/", "ow.ly", "is.gd", "buff.ly", "rebrand.ly", "cutt.ly", "shorturl.")
SPAM_PHRASES = ["act now", "click here", "limited time", "100%", "guarantee", "risk-free", "risk free", "winner",
                "urgent", "earn money", "make money", "no cost", "free of cost", "cash", "$$$", "dear sir", "dear madam",
                "dear sir/madam", "to whom it may concern", "once in a lifetime", "exclusive deal", "special promotion",
                "buy now", "order now", "apply now", "congratulations", "you have been selected", "money back",
                "lowest price", "best price", "100% free", "double your", "work from home opportunity", "!!!"]
BANNED = drafts.BANNED + ["i came across", "i stumbled", "huge fan", "big fan", "amazing work", "incredible",
                          "revolutionary", "game-changer", "game changer", "cutting-edge", "innovative company",
                          "dear hiring manager", "i am a highly", "hardworking", "hard-working", "go-getter",
                          "i would be a great asset", "valuable asset", "dream", "visionary"]
_lock = threading.RLock()


# ---------------- storage: one JSON file per user ----------------

def _path():
    return user_dir() / "leads.json"


def load() -> dict:
    with _lock:
        try:
            return json.loads(_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}


def save(leads: dict) -> None:
    with _lock:
        tmp = _path().with_suffix(".tmp")
        tmp.write_text(json.dumps(leads), encoding="utf-8")
        tmp.replace(_path())


def update(lid: str, **kw) -> dict:
    with _lock:
        L = load()
        if lid not in L:
            raise KeyError(lid)
        L[lid].update(kw)
        L[lid]["updated"] = _now()
        save(L)
        return L[lid]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _id(name: str, domain: str) -> str:
    return hashlib.md5((domain or _norm_name(name)).encode()).hexdigest()[:12]


def _norm_name(s: str) -> str:
    s = re.sub(r"(?i)\b(inc|llc|ltd|limited|pvt|private|corp|corporation|gmbh|technologies|technology|labs|ai|co)\b\.?", "", s)
    return re.sub(r"[^a-z0-9]", "", s.lower())


def host(url: str) -> str:
    h = urlparse(url if "//" in url else "https://" + url).netloc.lower().split(":")[0]
    return h[4:] if h.startswith("www.") else h


def root(d: str) -> str:
    p = d.split(".")
    return ".".join(p[-3:] if len(p) > 2 and p[-2] in ("co", "com", "org", "ac", "net", "gov", "edu") and len(p[-1]) == 2 else p[-2:])


def _company_site(url: str) -> bool:
    h = host(url)
    return bool(h) and "." in h and not any(x in url.lower() for x in NOT_COMPANY)


# ---------------- web search (Tavily → SerpApi → free engine) ----------------

def search(q: str, n: int = 10) -> tuple[list[dict], str]:
    errs = []
    for eng in xray.engines():
        try:
            if eng == "tavily":
                res = xray._tavily(q, [])
            elif eng == "serpapi":
                res = xray._serpapi(q, pages=1)
            else:
                res = xray._free_one(q, 1)
            if res:
                return res[:n], eng
        except Exception as e:      # noqa: BLE001 - show every engine's error if all fail
            errs.append(f"{eng}: {str(e)[:120]}")
    if errs:
        raise RuntimeError("search failed: " + " | ".join(errs))
    return [], "none"


# ---------------- fetching company pages (robots.txt respected) ----------------

_robots: dict[str, RobotFileParser] = {}


def _allowed(url: str) -> bool:
    h = host(url)
    rp = _robots.get(h)
    if rp is None:
        rp = RobotFileParser()
        try:
            r = httpx.get(f"https://{urlparse(url).netloc}/robots.txt", headers={"User-Agent": UA}, timeout=8,
                          follow_redirects=True)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except httpx.HTTPError:
            rp.parse([])
        _robots[h] = rp
    return rp.can_fetch(UA, url)


def fetch(url: str) -> tuple[str, str]:
    """(final url, html) or ('', '') when blocked, missing or not HTML."""
    if not _allowed(url):
        return "", ""
    try:
        r = httpx.get(url, headers={"User-Agent": UA, "Accept-Language": "en"}, timeout=12, follow_redirects=True)
    except httpx.HTTPError:
        return "", ""
    if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
        return "", ""
    return str(r.url), r.text[:1_500_000]


def _text(html: str) -> tuple[str, str, list[tuple[str, str]]]:
    soup = BeautifulSoup(html, "html.parser")
    title = (soup.title.get_text(" ", strip=True) if soup.title else "")[:200]
    meta = " ".join(m.get("content", "") for m in soup.find_all("meta")
                    if (m.get("name") or m.get("property") or "").lower() in ("description", "og:description"))
    links = [(a["href"], a.get_text(" ", strip=True)) for a in soup.find_all("a", href=True)]
    for t in soup(["script", "style", "noscript", "svg", "nav", "footer", "form", "iframe"]):
        t.decompose()
    body = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
    return title, (meta + " " + body).strip(), links


def crawl(domain: str, max_pages: int = 8) -> dict:
    """Home page plus the about/team/careers/blog/contact pages it links to. Returns pages and published emails."""
    base = f"https://{domain}"
    url, html = fetch(base)
    if not html:
        url, html = fetch(f"https://www.{domain}" if not domain.startswith("www.") else f"http://{domain}")
    if not html:
        return {"pages": [], "emails": {}, "error": f"could not open {base} (offline, blocked by robots.txt, or not HTML)"}
    site = host(url)
    seen, pages, emails = {url.rstrip("/")}, [], {}

    def take(u: str, h: str) -> list[tuple[str, str]]:
        title, text, links = _text(h)
        pages.append({"url": u, "title": title, "text": text[:6000]})
        for m in EMAIL.finditer(re.sub(r"(?i)mailto:", " ", h)):
            e = m.group(0).lower().strip(".")
            if "@" in e and root(e.split("@")[1]) == root(site) and not re.search(r"\.(png|jpe?g|gif|svg|webp)$", e):
                emails.setdefault(e, u)
        return links

    links = take(url, html)
    cand = []
    for href, label in links:
        u = urljoin(url, href).split("#")[0].split("?")[0].rstrip("/")
        if host(u) != site or u in seen:
            continue
        path = urlparse(u).path.lower()
        score = sum(w in path or w in label.lower() for w in PAGE_WORDS)
        if score and path.count("/") <= 3 and not re.search(r"\.(pdf|png|jpe?g|zip)$", path):
            seen.add(u)
            cand.append((-score, len(path), u))
    for p in ("about", "about-us", "company", "team", "careers", "contact", "blog"):
        u = f"{url.rstrip('/')}/{p}"
        if u not in seen:
            seen.add(u)
            cand.append((0, 99, u))
    for _, _, u in sorted(cand)[: max_pages * 2]:
        if len(pages) >= max_pages:
            break
        fu, h = fetch(u)
        if h and fu.rstrip("/") not in {p["url"].rstrip("/") for p in pages}:
            take(fu, h)
    return {"pages": pages, "emails": emails, "site": site}


# ---------------- finding the company's website ----------------

def resolve_domain(name: str, hints: list[str] = ()) -> tuple[str, str]:
    """(domain, how). Uses a website in the hints (job description links) first, then a web search."""
    for u in hints:
        if u and _company_site(u):
            return host(u), "link in the job post"
    want = _norm_name(name)
    res, eng = search(f"{name} official website", 8)
    for r in res:
        u = r.get("url", "")
        if not _company_site(u):
            continue
        h = host(u)
        label = _norm_name(h.split(".")[0] if not h.startswith(("app.", "go.")) else h.split(".")[1])
        if want and (want[:6] in _norm_name(h) or label[:6] in want or fuzz.partial_ratio(want, _norm_name(r.get("title", ""))) >= 85):
            return h, f"web search ({eng})"
    return "", f"no website found for '{name}' in {len(res)} search results ({eng})"


# ---------------- adding companies ----------------

def add(items: list[dict]) -> dict:
    """items: {name, domain?, source, job?}. Dedupes by domain or name."""
    L = load()
    have_dom = {l["domain"] for l in L.values() if l.get("domain")}
    have_name = {_norm_name(l["company"]) for l in L.values()}
    added = dup = 0
    for it in items:
        name = (it.get("name") or "").strip()[:120]
        dom = host(it["domain"]) if it.get("domain") else ""
        if not name and dom:
            name = dom.split(".")[0].title()
        if not name or (dom and dom in have_dom) or _norm_name(name) in have_name:
            dup += 1
            continue
        lid = _id(name, dom)
        L[lid] = {"id": lid, "company": name, "domain": dom, "source": it.get("source", ""), "job": it.get("job"),
                  "status": "new", "added": _now(), "updated": _now(), "fit": None, "research": None, "people": [],
                  "contacts": [], "draft": None, "error": "", "log": []}
        have_name.add(_norm_name(name))
        if dom:
            have_dom.add(dom)
        added += 1
    save(L)
    return {"added": added, "duplicate": dup}


def from_inbox(jobs: list[dict]) -> list[dict]:
    out, seen = [], set()
    for j in jobs:
        n = _norm_name(j.get("company", ""))
        if not n or n in seen or j.get("company", "").endswith((".com", ".in")) and "linkedin" in j.get("company", ""):
            continue
        seen.add(n)
        hints = re.findall(r"https?://[^\s\"'<>)]+", j.get("description", "")[:3000])
        dom = next((host(u) for u in hints if _company_site(u)), "")
        out.append({"name": j["company"], "domain": dom, "source": "inbox",
                    "job": {"title": j.get("title", ""), "url": j.get("url", ""), "description": j.get("description", "")[:3000]}})
    return out


def from_paste(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        line = line.strip().strip(",;")
        if not line:
            continue
        url = re.search(r"(https?://\S+|\b[a-z0-9-]+(?:\.[a-z0-9-]+)+\.[a-z]{2,}\b|\b[a-z0-9-]+\.(?:com|ai|io|in|co|dev|app|tech|org|net)\b)", line, re.I)
        if url:
            d = host(url.group(1))
            name = line.replace(url.group(1), "").strip(" -|,:") or d.split(".")[0].title()
            out.append({"name": name, "domain": d, "source": "pasted"})
        else:
            out.append({"name": line, "domain": "", "source": "pasted"})
    return out


THEME_SYSTEM = """You get web search results about a theme of companies. List the real companies (startups, firms,
agencies, labs) that the results name and that fit the theme. Return JSON {"companies": [{"name": "...", "website": "domain
or empty", "why": "8-20 words from the results on what the company does"}]}. Only companies named in the results; never
invent one; skip lists, media sites, job boards and investors unless the theme asks for them. Up to 40."""


def from_theme(theme: str, prog=lambda f, m: None) -> tuple[list[dict], dict]:
    qs = [f"{theme}", f"{theme} startups list", f"top {theme} companies", f"{theme} companies hiring interns"]
    res, engines = [], set()
    for i, q in enumerate(qs):
        prog(0.1 + 0.15 * i, f"searching: {q}")
        try:
            r, eng = search(q, 10)
            res += r
            engines.add(eng)
        except RuntimeError as e:
            if not res and i == len(qs) - 1:
                raise
            prog(0.1 + 0.15 * i, str(e)[:150])
    blob = "\n".join(f"- {r.get('title', '')} | {r.get('url', '')} | {r.get('snippet', '')[:400]}" for r in res)[:14000]
    prog(0.75, "reading the results with Groq")
    out, _ = chat_json(THEME_SYSTEM, f"THEME: {theme}\n\nSEARCH RESULTS:\n{blob}", temperature=0.1, max_tokens=4000)
    found = []
    text = blob.lower()
    for c in out.get("companies") or []:
        name = str(c.get("name", "")).strip()
        if not name or name.lower() not in text:       # must actually appear in the results
            continue
        web = str(c.get("website", "")).strip()
        found.append({"name": name, "domain": host(web) if web and _company_site(web) else "", "source": f"theme: {theme}"[:80],
                      "why": str(c.get("why", ""))[:200]})
    return found, {"results": len(res), "engines": sorted(engines), "companies": len(found)}


def from_list(text: str, limit: int = 50) -> list[dict]:
    import sources
    want = [w.strip().lower() for w in text.split(",") if w.strip()]
    out = []
    for c in sources.companies():
        name = c.get("name") or c.get("slug") or ""
        if want and not any(w in name.lower() for w in want):
            continue
        out.append({"name": name, "domain": c.get("domain", ""), "source": f"employer list ({c.get('ats', '')})"})
        if len(out) >= limit:
            break
    return out


# ---------------- research: what the company builds, wants, and how you fit ----------------

RESEARCH_SYSTEM = """You research a company for a student who wants to cold-email it about an internship or entry role.
You get the text of the company's own web pages and the student's resume. Return JSON:
{"what_they_do": "1-2 plain sentences",
 "goals": "what the company says it is trying to achieve: mission, product direction, problems it is working on (1-2 sentences)",
 "recent": "the most recent concrete thing on the pages: a launch, blog post, hire, customer, funding (1 sentence, or empty)",
 "tech": ["technologies, methods or domains the pages mention"],
 "facts": [{"quote": "10-30 words copied EXACTLY from the pages", "url": "page url it came from", "about": "product|goal|recent|hiring|culture"}],
 "hiring": "what the pages say about hiring, interns or open roles (or empty)",
 "people": [{"name": "full name of a person shown on the pages", "title": "their role as written"}],
 "fit_score": 0-100 how well the student's actual skills and projects match what this company does,
 "fit_reason": "1-2 sentences: which resume skills/projects match which company need",
 "angle": "the single most specific way the student could help this company, using only resume facts"}
Give 3-6 facts. Copy quotes character for character. Use only the pages and resume; if the pages say little, say so
and keep fit_score low. Never invent people, numbers, customers or products."""


def _pages_blob(pages: list[dict], cap: int = 11000) -> str:
    out, n = [], 0
    for p in pages:
        chunk = f"=== {p['url']} ({p['title']})\n{p['text'][:2500]}\n"
        if n + len(chunk) > cap:
            break
        out.append(chunk)
        n += len(chunk)
    return "".join(out)


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").replace("—", "-").replace("–", "-").replace("’", "'").replace("“", '"').replace("”", '"')).strip().lower()


def research(lead: dict, resume: str, prog=lambda m: None) -> dict:
    if not lead.get("domain"):
        prog("finding the website")
        hints = re.findall(r"https?://[^\s\"'<>)]+", ((lead.get("job") or {}).get("description") or "")[:3000])
        d, how = resolve_domain(lead["company"], hints)
        if not d:
            raise RuntimeError(how)
        lead["domain"], lead["domain_how"] = d, how
    prog(f"reading {lead['domain']}")
    site = crawl(lead["domain"])
    if not site["pages"]:
        raise RuntimeError(site.get("error") or "no pages")
    news = []
    if env("TAVILY_API_KEY"):
        try:
            news = xray._tavily(f"{lead['company']} news launch funding 2026", [])[:4]
        except Exception:  # noqa: BLE001 - optional extra
            news = []
    blob = _pages_blob(site["pages"])
    if news:
        blob += "\n=== NEWS (other sites)\n" + "\n".join(f"{n['url']}: {n['snippet'][:400]}" for n in news)
    job = lead.get("job") or {}
    jtxt = f"\n\nTHEY POSTED THIS ROLE: {job.get('title')}\n{(job.get('description') or '')[:1500]}" if job.get("title") else ""
    prog("Groq is reading the pages")
    out, model = chat_json(RESEARCH_SYSTEM, f"COMPANY: {lead['company']} ({lead['domain']})\n\nPAGES:\n{blob}{jtxt}\n\n"
                                            f"STUDENT RESUME:\n{resume[:4000]}", temperature=0.1, max_tokens=3500)
    alltext = _norm(blob + jtxt)
    facts = [f for f in out.get("facts") or [] if isinstance(f, dict) and len(_norm(f.get("quote", ""))) >= 25
             and fuzz.partial_ratio(_norm(f["quote"]), alltext) >= 92]
    try:
        score = max(0, min(100, int(out.get("fit_score") or 0)))
    except (TypeError, ValueError):
        score = 0
    names_ok = [p for p in out.get("people") or [] if isinstance(p, dict) and p.get("name")
                and _norm(p["name"]) in alltext]
    return {"what_they_do": out.get("what_they_do", ""), "goals": out.get("goals", ""), "recent": out.get("recent", ""),
            "tech": [str(t) for t in out.get("tech") or []][:15], "facts": facts, "hiring": out.get("hiring", ""),
            "angle": out.get("angle", ""), "fit": {"score": score, "reason": out.get("fit_reason", "")},
            "site_people": names_ok[:10], "pages": [{"url": p["url"], "title": p["title"]} for p in site["pages"]],
            "page_text": blob[:14000], "emails": site["emails"], "model": model, "at": _now(),
            "dropped_facts": len(out.get("facts") or []) - len(facts)}


# ---------------- people: who to write to ----------------

PERSON_TITLE = re.compile(r"(?i)\b(founder|co-?founder|ceo|cto|coo|chief|head of|vp|director|engineering manager|"
                          r"tech lead|lead engineer|principal|recruit|talent|hr\b|hiring|people partner|staff engineer)")


def find_people(lead: dict) -> tuple[list[dict], list[str]]:
    """Founders, engineering leads and recruiters: from the company's own pages, public LinkedIn profiles in search
    results (we only read the search result, never LinkedIn itself), and GitHub org members."""
    people, notes, seen = [], [], set()

    def add(name, title, url, source):
        k = _norm(name)
        first = k.split()[0] if k else ""
        if any(p["name"].lower().split()[0] == first and (k.startswith(_norm(p["name"])) or _norm(p["name"]).startswith(k.rstrip(". ")))
               for p in people):
            return
        if not name or k in seen or len(name.split()) < 2 or len(name) > 60:
            return
        seen.add(k)
        people.append({"name": name.strip(), "title": (title or "").strip()[:120], "url": url, "source": source})

    for p in (lead.get("research") or {}).get("site_people") or []:
        add(p["name"], p.get("title", ""), f"https://{lead['domain']}", "company website")
    comp = lead["company"]
    q = f'site:linkedin.com/in "{comp}" (founder OR "co-founder" OR CEO OR CTO OR "head of engineering" OR "engineering manager" OR recruiter OR "talent acquisition")'
    try:
        res, eng = search(q, 15)
        cn = _norm_name(comp)
        for r in res:
            if "linkedin.com/in/" not in r.get("url", ""):
                continue
            t = re.sub(r"\s*\|\s*LinkedIn.*$", "", r.get("title", ""))
            parts = [x.strip() for x in re.split(r"\s+[-–|]\s+", t) if x.strip()]
            if not parts or cn[:5] not in _norm_name(t + " " + r.get("snippet", "")[:200]):
                continue
            title = " - ".join(parts[1:]) or r.get("snippet", "")[:100]
            if PERSON_TITLE.search(title):
                add(parts[0], title, r["url"].split("?")[0], f"LinkedIn search result ({eng})")
        notes.append(f"LinkedIn search: {len(res)} results ({eng})")
    except RuntimeError as e:
        notes.append(str(e)[:200])
    tok = env("GITHUB_TOKEN")
    if tok:
        h = {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json", "User-Agent": UA}
        try:
            r = httpx.get("https://api.github.com/search/users", params={"q": f"{comp} type:org", "per_page": 3}, headers=h, timeout=10)
            for it in r.json().get("items", []) if r.status_code == 200 else []:
                o = httpx.get(it["url"], headers=h, timeout=10).json()
                if root(host(o.get("blog") or "x.invalid")) != root(lead["domain"]):
                    continue
                lead["github_org"] = o.get("html_url", "")
                if o.get("email"):
                    (lead.setdefault("research", {}) or {}).setdefault("emails", {})[o["email"].lower()] = o["html_url"]
                for m in httpx.get(f"https://api.github.com/orgs/{o['login']}/public_members", headers=h, timeout=10).json()[:8]:
                    u = httpx.get(m["url"], headers=h, timeout=10).json()
                    if u.get("name"):
                        add(u["name"], "engineer (public GitHub member)", u.get("html_url", ""), "GitHub org")
                    if u.get("email") and root(u["email"].split("@")[-1]) == root(lead["domain"]):
                        lead.setdefault("gh_emails", {})[u["email"].lower()] = u.get("html_url", "")
                break
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            notes.append(f"GitHub: {type(e).__name__}")
    return people, notes


# ---------------- email addresses: published, Hunter, pattern guesses; then verification ----------------

def mx_ok(domain: str) -> bool | None:
    try:
        import dns.resolver
        return bool(list(dns.resolver.resolve(domain, "MX", lifetime=6)))
    except ImportError:
        return None
    except Exception:  # noqa: BLE001 - NXDOMAIN, NoAnswer, timeout
        return False


def _hunter_domain(d: str) -> tuple[list[dict], str]:
    key = env("HUNTER_API_KEY")
    if not key:
        return [], ""
    try:
        r = httpx.get("https://api.hunter.io/v2/domain-search", timeout=20, params={"domain": d, "limit": 10, "api_key": key})
        data = r.json().get("data") or {} if r.status_code == 200 else {}
        if r.status_code != 200:
            return [], f"Hunter HTTP {r.status_code}: {r.text[:150]}"
    except (httpx.HTTPError, ValueError) as e:
        return [], f"Hunter: {type(e).__name__}"
    out = []
    for e in data.get("emails") or []:
        src = next((s.get("uri") for s in e.get("sources") or [] if s.get("uri")), "")
        name = " ".join(x for x in (e.get("first_name"), e.get("last_name")) if x)
        out.append({"email": (e.get("value") or "").lower(), "name": name, "title": e.get("position") or "",
                    "source": f"Hunter ({e.get('confidence', '?')}% confidence)", "url": src,
                    "status": "verified" if (e.get("verification") or {}).get("status") == "valid" else "published" if src else "unverified"})
    return out, data.get("pattern") or ""


def _verify(email: str) -> tuple[str, str]:
    """(status, note). status: verified | invalid | risky | unknown."""
    if env("HUNTER_API_KEY"):
        try:
            r = httpx.get("https://api.hunter.io/v2/email-verifier", timeout=30,
                          params={"email": email, "api_key": env("HUNTER_API_KEY")})
            if r.status_code == 200:
                d = r.json().get("data") or {}
                s = d.get("status", "")
                return ({"valid": "verified", "invalid": "invalid"}.get(s, "risky" if s in ("accept_all", "webmail", "disposable") else "unknown"),
                        f"Hunter: {s} (score {d.get('score')})")
        except (httpx.HTTPError, ValueError):
            pass
    if env("ZEROBOUNCE_API_KEY"):
        try:
            r = httpx.get("https://api.zerobounce.net/v2/validate", timeout=30,
                          params={"api_key": env("ZEROBOUNCE_API_KEY"), "email": email, "ip_address": ""})
            if r.status_code == 200:
                s = r.json().get("status", "")
                return ({"valid": "verified", "invalid": "invalid", "spamtrap": "invalid", "abuse": "invalid",
                         "do_not_mail": "invalid"}.get(s, "risky" if s == "catch-all" else "unknown"), f"ZeroBounce: {s}")
        except (httpx.HTTPError, ValueError):
            pass
    return "unknown", "no verifier key (add Hunter or ZeroBounce in Settings)"


def _guess(name: str, domain: str, pattern: str) -> list[str]:
    parts = [re.sub(r"[^a-z]", "", p.lower()) for p in name.split()]
    parts = [p for p in parts if p]
    if len(parts) < 2:
        return []
    f, l = parts[0], parts[-1]
    if pattern:
        local = pattern.replace("{first}", f).replace("{last}", l).replace("{f}", f[0]).replace("{l}", l[0])
        return [f"{local}@{domain}"] if "{" not in local else []
    return [f"{f}@{domain}", f"{f}.{l}@{domain}", f"{f[0]}{l}@{domain}"]


def _pattern_from(emails: list[str], people: list[dict]) -> str:
    for e in emails:
        local = e.split("@")[0]
        for p in people:
            parts = [re.sub(r"[^a-z]", "", x.lower()) for x in p["name"].split()]
            if len(parts) < 2:
                continue
            f, l = parts[0], parts[-1]
            for pat in ("{first}.{last}", "{first}{last}", "{f}{last}", "{first}_{last}", "{first}"):
                if pat.replace("{first}", f).replace("{last}", l).replace("{f}", f[:1]) == local:
                    return pat
    return ""


def find_contacts(lead: dict, people: list[dict]) -> tuple[list[dict], list[str]]:
    d = root(lead["domain"])
    notes = []
    mx = mx_ok(d)
    if mx is False:
        return [], [f"{d} has no mail server (MX record): email to it would bounce"]
    out: dict[str, dict] = {}
    for e, url in ((lead.get("research") or {}).get("emails") or {}).items():
        out[e] = {"email": e, "name": "", "title": "", "source": "published on their website", "url": url, "status": "published"}
    for e, url in (lead.get("gh_emails") or {}).items():
        out.setdefault(e, {"email": e, "name": "", "title": "", "source": "public GitHub profile", "url": url, "status": "published"})
    hun, pattern = _hunter_domain(d)
    if pattern.startswith("Hunter"):
        notes.append(pattern)
        pattern = ""
    for c in hun:
        if c["email"]:
            out.setdefault(c["email"], c)
    pattern = pattern or _pattern_from(list(out), people)
    for p in people[:4]:
        if not PERSON_TITLE.search(p.get("title", "")):
            continue
        for g in _guess(p["name"], d, pattern)[: 1 if pattern else 3]:
            if g not in out:
                out[g] = {"email": g, "name": p["name"], "title": p.get("title", ""), "url": p.get("url", ""),
                          "source": f"guessed from name + {'pattern ' + pattern if pattern else 'common patterns'}", "status": "guessed"}
    res = []
    for c in out.values():
        local = c["email"].split("@")[0]
        if NEVER_LOCAL.match(local) or BAD_EMAIL.search(c["email"]):
            continue
        res.append(c)
    to_verify = [c for c in res if c["status"] in ("guessed", "unverified")][:6]
    for c in to_verify:
        s, note = _verify(c["email"])
        c["verify_note"] = note
        if s == "verified":
            c["status"] = "verified"
        elif s == "invalid":
            c["status"] = "invalid"
        elif s == "risky":
            c["status"] = "risky"
    res = [c for c in res if c["status"] != "invalid"]
    rank = {"verified": 0, "published": 1, "risky": 3, "unverified": 3, "guessed": 4}

    def key(c):
        local = c["email"].split("@")[0]
        person = 0 if c.get("name") and PERSON_TITLE.search(c.get("title", "")) else 1
        role = 0 if local in ("careers", "jobs", "hiring", "talent", "recruiting", "hr", "founders", "founder") else 1
        return (rank.get(c["status"], 5), person, role)
    res.sort(key=key)
    if mx is None:
        notes.append("MX check skipped (dnspython not installed)")
    if not res:
        notes.append("no address found: add one by hand, or add a Hunter key for more")
    return res[:12], notes


# ---------------- writing the email ----------------

COLD_SYSTEM = """You write one cold email from a student/early-career candidate to a specific company. It must only make
sense for THIS company: a reader at any other company should find it does not apply to them.
Return JSON with exactly these keys:
"subject": 4-9 words, specific to their product or goal and the candidate's matching skill. No "Re:", no "!",
  no ALL CAPS, no words like "opportunity", "application", "urgent".
"company_quote": 10-30 words copied EXACTLY from the COMPANY PAGES: what they build, a goal, or something recent.
"resume_quote": one line copied EXACTLY from the resume: the project or result that best matches that, with its metric.
"body": 90-150 words, plain text, first person, no greeting line and no sign-off (both are added). Structure:
  1) one sentence showing you understand what they are building or trying to achieve (from company_quote, in your
     own words, specific - name the product or problem);
  2) two or three sentences connecting the candidate's concrete skills/project (only facts and numbers from
     resume_quote and the resume) to that goal: what exactly the candidate could build, improve or take off their plate;
  3) one sentence on what the candidate is looking for (internship / entry role{role_hint});
  4) a low-effort ask: a 15-minute call, or who the right person is.
Rules: no flattery or hype, no "excited", "passionate", "I hope", "I came across", "dream", "visionary", "leverage",
no bullet points, no links (they are in the signature), no exclamation marks, at most one question mark. Never
invent numbers, customers, products, people or experience. Use the person's role only if given."""


def _caps(t: str) -> set[str]:
    return {w.strip(".,;:!?()\"'").lower() for w in re.findall(r"\b[A-Z][A-Za-z0-9+#.\-]{2,}", t)} - drafts.COMMON - {
        "internship", "intern", "monday", "tuesday", "wednesday", "thursday", "friday", "python", "github", "linkedin"}


def spam_check(subject: str, body: str, to: str = "", contact: dict | None = None) -> list[dict]:
    """Deliverability checks. Each item: {level: block|warn|ok, msg}. 'block' items stop sending."""
    out = []

    def add(level, msg):
        out.append({"level": level, "msg": msg})
    full = f"{subject}\n{body}"
    low = full.lower()
    words = len(body.split())
    if words < 50:
        add("warn", f"Body is {words} words: very short emails with links look like spam. Aim for 80-150.")
    elif words > 220:
        add("warn", f"Body is {words} words: long cold emails get fewer replies. Aim for 80-150.")
    hits = [p for p in SPAM_PHRASES if re.search(r"(?<![a-z])" + re.escape(p) + r"(?![a-z])", low)]
    if hits:
        add("block", f"Spam-filter phrases: {', '.join(hits)}")
    links = re.findall(r"https?://\S+|www\.\S+", body)
    if len(links) > 3:
        add("warn", f"{len(links)} links in the email (signature included). Keep it to 3 or fewer.")
    if any(s in low for s in SHORTENERS):
        add("block", "Link shortener in the email: spam filters distrust them. Use full links.")
    if "!" in subject or body.count("!") > 1:
        add("warn", "Exclamation marks: remove them.")
    caps = re.findall(r"\b[A-Z]{4,}\b", full)
    caps = [c for c in caps if c not in ("HTML", "REST", "JSON", "AWS", "GCP", "SQL", "NLP", "LLM", "LLMS", "API", "APIS", "CUDA", "IIIT", "NIT", "IIT")]
    if len(caps) > 2:
        add("warn", f"Words in capitals ({', '.join(caps[:4])}): looks like shouting.")
    if not (3 <= len(subject.split()) <= 10):
        add("warn", "Subject should be 3-10 words.")
    if re.match(r"(?i)^(re|fwd?):", subject.strip()):
        add("block", 'Subject starts with "Re:"/"Fwd:" on a first email: misleading and flagged by filters.')
    if re.search(r"[\U0001F300-\U0001FAFF]", full):
        add("warn", "Emoji in the email: remove for a first contact.")
    if re.search(r"(?i)\{[a-z_]+\}|\[(name|company)\]", full):
        add("block", "Unfilled placeholder like {name} or [company].")
    if not re.search(r"(?i)unsubscribe|won't email again|not interested", body):
        add("warn", "No opt-out line. The signature adds one when sent.")
    if to:
        local, _, dom = to.partition("@")
        if NEVER_LOCAL.match(local):
            add("block", f"{to} is a no-reply/role address (support, legal, press...): nobody there hires.")
        if dom in FREE_MAIL:
            add("warn", f"{to} is a personal webmail address: make sure it is really the person's.")
        st = (contact or {}).get("status", "")
        if st == "guessed":
            add("warn", "Address is GUESSED and not verified. A bounce hurts your Gmail reputation; add a Hunter or "
                        "ZeroBounce key to verify, or confirm it yourself.")
        elif st == "risky":
            add("warn", f"Address could not be confirmed ({(contact or {}).get('verify_note', 'catch-all domain')}).")
        elif st in ("verified", "published"):
            add("ok", f"Address is {st}.")
        mx = mx_ok(dom) if dom else False
        if mx is False:
            add("block", f"{dom} has no mail server: this would bounce.")
        con = db.connect()
        if con.execute("SELECT 1 FROM optout WHERE email=?", (to.lower(),)).fetchone():
            add("block", f"{to} asked not to be emailed again.")
        if con.execute("SELECT 1 FROM contacts WHERE email=? AND verified='invalid'", (to.lower(),)).fetchone():
            add("block", f"{to} bounced before.")
        recent = con.execute("SELECT c.email FROM drafts d JOIN contacts c ON c.id=d.contact_id WHERE d.status IN "
                             "('approved','sent') AND d.kind='cold' AND c.email LIKE ? AND d.created_at > ?",
                             (f"%@{dom}", (datetime.now() - timedelta(days=30)).isoformat())).fetchall()
        if recent and to.lower() not in {r[0] for r in recent}:
            add("warn", f"You already emailed someone at {dom} in the last 30 days ({recent[0][0]}). One person per company.")
    if not any(o["level"] in ("block", "warn") for o in out):
        add("ok", "No spam signals found in the text.")
    return out


def _greeting(c: dict, company: str) -> str:
    if c.get("name"):
        return c["name"].split()[0]
    return drafts.greeting(c.get("email", ""), company)


def write(lead: dict, resume: str, to: dict, others: list[str], issues_in: list[str] | None = None) -> dict:
    r = lead.get("research") or {}
    pages = r.get("page_text", "")
    if not pages:
        raise RuntimeError("Research this company first")
    job = lead.get("job") or {}
    role_hint = f"; they posted '{job['title']}'" if job.get("title") else ""
    person = f"\nRECIPIENT: {to.get('name') or 'unknown name'}, {to.get('title') or 'role unknown'} <{to.get('email', '')}>" if to else ""
    facts = "\n".join(f"- \"{f['quote']}\" ({f['url']})" for f in r.get("facts") or [])
    prompt = (f"COMPANY: {lead['company']} ({lead['domain']})\nWHAT THEY DO: {r.get('what_they_do', '')}\n"
              f"THEIR GOALS: {r.get('goals', '')}\nRECENT: {r.get('recent', '')}\nVERIFIED QUOTES:\n{facts}\n"
              f"BEST ANGLE: {r.get('angle', '')}\nFIT: {(r.get('fit') or {}).get('reason', '')}{person}\n"
              + (f"ROLE THEY POSTED: {job.get('title')}\n" if job.get("title") else "")
              + f"\nCOMPANY PAGES:\n{pages[:7000]}\n\nCANDIDATE RESUME:\n{resume[:4000]}")
    system = COLD_SYSTEM.replace("{role_hint}", role_hint)
    issues = list(issues_in or [])
    src_all = _norm(pages + " " + (job.get("description") or "") + " " + job.get("title", "") + " " + lead["company"])
    rs = _norm(resume)
    best = None
    for attempt in range(3):
        fix = f"\n\nYour previous answer had these problems, fix all of them: {'; '.join(issues)}" if issues else ""
        out, model = chat_json(system, prompt + fix, temperature=0.5 if attempt else 0.4, max_tokens=3000)
        body = re.sub(r"\n{3,}", "\n\n", str(out.get("body", "")).strip())
        subject = re.sub(r"\s+", " ", str(out.get("subject", "")).strip())[:80]
        cq, rq = _norm(str(out.get("company_quote", ""))), _norm(str(out.get("resume_quote", "")))
        issues = []
        if len(cq) < 25 or fuzz.partial_ratio(cq, src_all) < 90:
            issues.append("company_quote is not copied from the company pages")
        if len(rq) < 20 or fuzz.partial_ratio(rq, rs) < 90:
            issues.append("resume_quote is not copied from the resume")
        low = (body + " " + subject).lower()
        issues += [f'banned phrase "{b}"' for b in BANNED if b in low]
        nums = set(re.findall(r"\d+(?:[.,]\d+)?%?", re.sub(r"\b15[- ]minutes?\b", "", body)))
        issues += [f"number {n} is not in your resume or their pages" for n in nums if n.lower() not in rs and n.lower() not in src_all]
        allowed = src_all + " " + rs + " " + _norm(to.get("name", "") if to else "")
        bad = [w for w in _caps(body + " " + subject) if w not in allowed]
        if bad:
            issues.append(f"names not on their pages or your resume: {', '.join(sorted(bad)[:6])}")
        n = len(body.split())
        if not 70 <= n <= 170:
            issues.append(f"body is {n} words (want 90-150)")
        if _norm(lead["company"]).split()[0] not in _norm(body + subject) and _norm_name(lead["company"])[:5] not in _norm_name(body + subject):
            issues.append("the email never names the company")
        sim = max((fuzz.ratio(_norm(body), _norm(o)) for o in others), default=0)
        if sim > 72:
            issues.append(f"too similar ({sim:.0f}%) to an email you already wrote to another company: make it specific to this one")
        cand = {"subject": subject, "body": body, "issues": issues, "model": model, "similarity": round(sim),
                "evidence": [["Their site", out.get("company_quote", "")], ["Your resume", out.get("resume_quote", "")]]}
        if best is None or len(issues) < len(best["issues"]):
            best = cand
        if not issues:
            break
    hello = _greeting(to or {}, lead["company"])
    best["greeting"] = hello
    best["to"] = (to or {}).get("email", "")
    best["created"] = _now()
    return best


def full_body(d: dict, me: dict) -> str:
    return f"Hi {d.get('greeting') or 'there'},\n\n{d['body'].strip()}\n\nThanks,\n{me.get('name', '')}".rstrip() + "\n\n" + drafts.footer(me)


# ---------------- the pipeline for one company ----------------

def process(lid: str, resume: str, me: dict, prog=lambda m: None, redo: bool = False) -> dict:
    L = load()
    lead = L[lid]
    log = lead.setdefault("log", [])

    def say(m):
        log.append(f"{datetime.now():%H:%M:%S} {m}")
        prog(f"{lead['company']}: {m}")
    try:
        if redo or not lead.get("research"):
            update(lid, status="researching", error="")
            lead["research"] = research(lead, resume, say)
            r = lead["research"]
            say(f"read {len(r['pages'])} pages, {len(r['facts'])} verified facts, fit {r['fit']['score']}/100")
            update(lid, research=r, domain=lead["domain"], domain_how=lead.get("domain_how", ""),
                   fit=r["fit"], log=log)
        if redo or not any(c.get("status") in ("verified", "published") for c in lead.get("contacts") or []):
            say("finding people and addresses")
            mine = [p for p in lead.get("people") or [] if p.get("source", "").startswith(("saved by you", "imported"))]
            mine_c = [c for c in lead.get("contacts") or [] if c.get("source", "").startswith(("saved by you", "imported", "on the page you saved", "entered"))]
            people, n1 = find_people(lead)
            people = mine + [p for p in people if _norm(p["name"]) not in {_norm(m["name"]) for m in mine}]
            contacts, n2 = find_contacts(lead, people)
            contacts = mine_c + [c for c in contacts if c["email"] not in {m["email"] for m in mine_c}]
            for n in n1 + n2:
                say(n)
            say(f"{len(people)} people, {len(contacts)} addresses")
            update(lid, people=people, contacts=contacts, research=lead["research"], github_org=lead.get("github_org", ""), log=log)
            lead["contacts"] = contacts
        to = next((c for c in lead["contacts"] if c.get("source", "").startswith(("saved by you", "imported"))
                   and c["status"] in ("verified", "published")), None) or next(
            (c for c in lead["contacts"] if c["status"] in ("verified", "published")), None) or \
            (lead["contacts"][0] if lead["contacts"] else {})
        others = [l["draft"]["body"] for k, l in load().items() if k != lid and l.get("draft")]
        say("writing the email")
        d = write(lead, resume, to, others)
        d["checks"] = spam_check(d["subject"], full_body(d, me), d["to"], to)
        say("draft ready" + (f" ({len(d['issues'])} issues to look at)" if d["issues"] else ""))
        return update(lid, draft=d, status="drafted", log=log, error="")
    except (GroqError, RuntimeError, httpx.HTTPError) as e:
        say(f"stopped: {e}")
        return update(lid, status="error", error=str(e)[:400], log=log)


def run_many(ids: list[str], resume: str, me: dict, prog=lambda f, m: None, redo: bool = False, stop=lambda: False) -> dict:
    done = {"drafted": 0, "error": 0}
    n = len(ids)
    lock = threading.Lock()

    def one(i_lid):
        i, lid = i_lid
        if stop():
            return
        l = process(lid, resume, me, lambda m: prog(i / max(1, n), m), redo)
        with lock:
            done["drafted" if l["status"] == "drafted" else "error"] += 1
            prog((done["drafted"] + done["error"]) / n, f"{done['drafted'] + done['error']}/{n} companies done")
    with xray._pool(2) as ex:      # Groq free tier: two companies at a time; _pool keeps the user context
        for f in [ex.submit(one, x) for x in enumerate(ids)]:
            f.result()
    return done


# ---------------- sending ----------------

def queue(ids: list[str], me: dict, confirm_guessed: bool = False) -> tuple[int, list[str]]:
    L = load()
    con = db.connect()
    n, skipped = 0, []
    for lid in ids:
        l = L.get(lid)
        d = (l or {}).get("draft")
        if not d or d.get("queued"):
            continue
        to = (d.get("to") or "").lower()
        contact = next((c for c in l["contacts"] if c["email"] == to), {"status": "entered"})
        checks = spam_check(d["subject"], full_body(d, me), to, contact)
        blocks = [c["msg"] for c in checks if c["level"] == "block"]
        if not to:
            skipped.append(f"{l['company']}: no recipient")
            continue
        if blocks:
            skipped.append(f"{l['company']}: {blocks[0]}")
            continue
        if contact.get("status") in ("guessed", "risky", "unverified") and not confirm_guessed:
            skipped.append(f"{l['company']}: {to} is not verified (tick 'I confirm unverified addresses' to send anyway)")
            continue
        con.execute("INSERT OR IGNORE INTO contacts(company, name, email, kind, source, verified, added_at) VALUES(?,?,?,?,?,?,?)",
                    (l["company"], contact.get("name", ""), to, "cold", contact.get("source", "entered by you")[:200],
                     contact.get("status", "entered"), db.now()))
        cid = con.execute("SELECT id FROM contacts WHERE email=?", (to,)).fetchone()["id"]
        cur = con.execute("INSERT INTO drafts(job_id, contact_id, kind, subject, body, status, created_at) VALUES(?,?,?,?,?,'approved',?)",
                          (None, cid, "cold", d["subject"], full_body(d, me), db.now()))
        d.update(queued=True, draft_id=cur.lastrowid, queued_at=_now())
        l["status"] = "queued"
        n += 1
    con.commit()
    save(L)
    return n, skipped


def test_send(lid: str, to: str, me: dict) -> str:
    """Send this exact draft to a test inbox (e.g. a mail-tester.com address, or your other account) right now."""
    d = (load().get(lid) or {}).get("draft")
    if not d:
        return "no draft"
    user, pw = (settings().get("me") or {}).get("gmail", ""), env("GMAIL_APP_PASSWORD")
    if not user or not pw:
        return "Gmail address or App Password is not set"
    msg = EmailMessage()
    msg["From"] = f"{me.get('name') or user} <{user}>"
    msg["To"] = to
    msg["Subject"] = d["subject"]
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=user.split("@")[-1])
    msg.set_content(full_body(d, me))
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=30) as s:
            s.login(user, pw)
            s.send_message(msg)
        return "ok"
    except (smtplib.SMTPException, OSError) as e:
        return f"{type(e).__name__}: {e}"


def sync_status() -> None:
    """Copy sent / replied / bounced from the mail database back onto the companies."""
    con = db.connect()
    L = load()
    changed = False
    for l in L.values():
        d = l.get("draft") or {}
        if not d.get("draft_id"):
            continue
        r = con.execute("SELECT status, sent_at, replied, bounced, error FROM drafts WHERE id=?", (d["draft_id"],)).fetchone()
        if not r:
            continue
        st = "bounced" if r["bounced"] else "replied" if r["replied"] else "sent" if r["status"] == "sent" else \
            "failed" if r["status"] == "failed" else "queued"
        fu = l.get("followup") or {}
        if fu.get("draft_id"):
            f = con.execute("SELECT status, replied FROM drafts WHERE id=?", (fu["draft_id"],)).fetchone()
            if f and f["status"] == "sent" and st == "sent":
                st = "followed up"
        if l.get("status") != st or d.get("sent_at") != r["sent_at"]:
            l["status"], d["sent_at"], d["send_error"] = st, r["sent_at"], r["error"] or ""
            changed = True
    if changed:
        save(L)


FOLLOW_SYSTEM = """Write a short follow-up (40-70 words) to a cold email a student sent a company a few days ago with
no reply. It is sent as a reply in the same thread. Add ONE new, specific point not in the first email: another
matching resume fact or a concrete idea for their product (only facts from the resume and company notes). Then ask
again, lightly. No guilt ("just following up", "bumping this"), no flattery, no greeting or sign-off.
Return JSON {"body": "..."}."""


def draft_followups(resume: str, me: dict, days: int = 4) -> int:
    sync_status()
    L = load()
    n = 0
    for lid, l in L.items():
        d = l.get("draft") or {}
        if l.get("status") != "sent" or l.get("followup") or not d.get("sent_at"):
            continue
        if datetime.fromisoformat(d["sent_at"]) > datetime.now() - timedelta(days=days):
            continue
        r = l.get("research") or {}
        out, model = chat_json(FOLLOW_SYSTEM, f"FIRST EMAIL:\n{d['body']}\n\nCOMPANY NOTES: {r.get('what_they_do', '')} "
                                              f"{r.get('goals', '')} {r.get('recent', '')}\n\nRESUME:\n{resume[:3500]}",
                               temperature=0.4, max_tokens=1500)
        body = str(out.get("body", "")).strip()
        if not body:
            continue
        l["followup"] = {"body": body, "subject": "Re: " + d["subject"], "model": model, "created": _now(),
                         "issues": [f'banned phrase "{b}"' for b in BANNED + ["just following up", "bumping"] if b in body.lower()]}
        n += 1
    save(L)
    return n


def queue_followup(lid: str, me: dict) -> str:
    L = load()
    l = L.get(lid) or {}
    f, d = l.get("followup"), l.get("draft") or {}
    if not f or f.get("queued") or not d.get("draft_id"):
        return "nothing to queue"
    con = db.connect()
    p = con.execute("SELECT contact_id, replied, bounced FROM drafts WHERE id=?", (d["draft_id"],)).fetchone()
    if not p or p["replied"] or p["bounced"]:
        return "they replied or it bounced: no follow-up"
    body = f"Hi {d.get('greeting') or 'there'},\n\n{f['body']}\n\nThanks,\n{me.get('name', '')}\n\n" + drafts.footer(me)
    cur = con.execute("INSERT INTO drafts(job_id, contact_id, kind, subject, body, status, parent_id, created_at) "
                      "VALUES(?,?,?,?,?,'approved',?,?)", (None, p["contact_id"], "followup", f["subject"], body, d["draft_id"], db.now()))
    con.commit()
    f.update(queued=True, draft_id=cur.lastrowid)
    save(L)
    return "ok"


# ---------------- saved by you: the "Save to Hunt" browser extension and imports from other tools ----------------

def _lead_for(company: str, domain: str, source: str) -> str:
    """The id of the company's lead, creating it if needed."""
    L = load()
    dom = root(host(domain)) if domain else ""
    n = _norm_name(company)
    for lid, l in L.items():
        if (dom and l.get("domain") and root(l["domain"]) == dom) or (n and _norm_name(l["company"]) == n):
            if dom and not l.get("domain"):
                l["domain"] = dom
                save(L)
            return lid
    add([{"name": company or (dom.split(".")[0].title() if dom else ""), "domain": dom, "source": source}])
    L = load()
    return next(lid for lid, l in L.items() if (dom and l.get("domain") == dom) or (n and _norm_name(l["company"]) == n))


def _add_person(lid: str, name: str, title: str, url: str, source: str, email: str = "", status: str = "") -> dict:
    with _lock:
        L = load()
        l = L[lid]
        people = l.setdefault("people", [])
        p = next((x for x in people if _norm(x["name"]) == _norm(name)), None) if name else None
        if name and not p:
            p = {"name": name.strip()[:80], "title": (title or "").strip()[:160], "url": url, "source": source}
            people.insert(0, p)
        elif p:
            p["title"] = p.get("title") or title
            p["url"] = p.get("url") or url
        if email:
            cs = l.setdefault("contacts", [])
            c = next((x for x in cs if x["email"] == email), None)
            if not c:
                cs.insert(0, {"email": email, "name": name, "title": title or "", "source": source, "url": url,
                              "status": status or "unverified"})
            elif status and c["status"] in ("guessed", "unverified"):
                c["status"] = status
        l["updated"] = _now()
        save(L)
        return l


def capture(kind: str, url: str, name: str, title: str, company: str, company_url: str, emails: list[str]) -> dict:
    """One page you saved with the extension: a person (profile/team page) or a company (its own site)."""
    page_host = host(url)
    site = "LinkedIn" if "linkedin.com" in page_host else page_host
    source = f"saved by you from {site}"
    dom = host(company_url) if company_url and _company_site(company_url) else (page_host if kind == "company" and _company_site(url) else "")
    if not company and not dom:
        raise RuntimeError("Need the company name or website")
    lid = _lead_for(company, dom, source)
    l = load()[lid]
    d = root(l.get("domain") or dom) if (l.get("domain") or dom) else ""
    good = [e.lower() for e in emails if "@" in e and (not d or root(e.split("@")[1].lower()) == d)
            and not NEVER_LOCAL.match(e.split("@")[0]) and not BAD_EMAIL.search(e)][:10]
    if kind == "person" and name:
        l = _add_person(lid, name, title, url, source, good[0] if len(good) == 1 else "", "published" if len(good) == 1 else "")
    for e in good if kind != "person" or len(good) != 1 else []:
        l = _add_person(lid, "", "", url, f"on the page you saved ({page_host})", e, "published")
    return {"lead_id": lid, "company": l["company"], "domain": l.get("domain", ""), "people": len(l.get("people") or []),
            "emails": good, "status": l.get("status")}


ALIASES = {
    "email": ("email", "email address", "work email", "e-mail", "emails", "professional email", "business email"),
    "first": ("first name", "firstname", "first"),
    "last": ("last name", "lastname", "last"),
    "name": ("name", "full name", "fullname", "person", "contact"),
    "title": ("title", "job title", "position", "role", "headline", "designation"),
    "company": ("company", "company name", "organization", "organisation", "account name", "employer"),
    "domain": ("domain", "website", "company website", "company domain", "url", "company url", "website url"),
    "linkedin": ("linkedin", "linkedin url", "person linkedin url", "linkedin profile", "profile url"),
    "status": ("email status", "status", "verification", "email verification", "verification status", "result"),
}


def import_rows(text: str, limit: int = 100, verify_max: int = 10, prog=lambda f, m: None) -> dict:
    """Rows exported from Hunter / Apollo / Snov / Lusha / a spreadsheet (CSV or tab separated), or simple lines like
    'Jane Doe, jane@acme.com, Acme'. At most `limit` rows per import."""
    import csv
    import io
    text = text.strip().lstrip("﻿")
    if not text:
        raise RuntimeError("Nothing to import")
    first = text.splitlines()[0]
    delim = "\t" if first.count("\t") > first.count(",") else ";" if first.count(";") > first.count(",") else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    head = [h.strip().lower() for h in rows[0]]
    col = {k: next((i for i, h in enumerate(head) if h in al), None) for k, al in ALIASES.items()}
    has_header = col["email"] is not None or col["company"] is not None or col["name"] is not None
    body = rows[1:] if has_header else rows
    out = {"rows": len(body), "imported": 0, "companies": set(), "skipped": [], "verified": 0, "invalid": 0,
           "over_limit": max(0, len(body) - limit)}
    to_verify = []
    for r in body[:limit]:
        r = [x.strip() for x in r]
        if not any(r):
            continue
        get = (lambda k: r[col[k]] if col[k] is not None and col[k] < len(r) else "") if has_header else None
        if has_header:
            email = get("email").lower()
            name = get("name") or " ".join(x for x in (get("first"), get("last")) if x)
            title, company, domain, li, st = get("title"), get("company"), get("domain"), get("linkedin"), get("status").lower()
        else:   # loose line: find the email, a website, and treat the rest as name, company
            email = next((x.lower() for x in r if "@" in x), "")
            domain = next((x for x in r if "." in x and "@" not in x and " " not in x), "")
            rest = [x for x in r if x and x.lower() != email and x != domain]
            name, company = (rest + ["", ""])[:2]
            title, li, st = "", "", ""
        if email and not EMAIL.fullmatch(email):
            email = ""
        if not domain and email and email.split("@")[1] not in FREE_MAIL:
            domain = email.split("@")[1]
        if not (company or domain):
            out["skipped"].append(f"{name or email or r[0]}: no company or website")
            continue
        if email and (NEVER_LOCAL.match(email.split("@")[0]) or BAD_EMAIL.search(email)):
            out["skipped"].append(f"{email}: no-reply / role address")
            email = ""
        status = "verified" if re.search(r"\b(verified|valid|deliverable)\b", st) and "un" not in st[:3] else \
            "invalid" if re.search(r"invalid|undeliverable|bounce", st) else "unverified"
        if status == "invalid":
            out["invalid"] += 1
            continue
        try:
            lid = _lead_for(company, domain, "imported by you")
        except StopIteration:
            out["skipped"].append(f"{company or domain}: could not add")
            continue
        _add_person(lid, name, title, li or "", "imported by you", email, status)
        out["companies"].add(lid)
        out["imported"] += 1
        if email and status == "unverified":
            to_verify.append((lid, email))
    for i, (lid, email) in enumerate(to_verify[:verify_max]):
        prog(0.5 + 0.5 * i / max(1, len(to_verify[:verify_max])), f"verifying {email}")
        s, note = _verify(email)
        if s in ("verified", "invalid", "risky"):
            with _lock:
                L = load()
                c = next((c for c in L[lid].get("contacts") or [] if c["email"] == email), None)
                if c:
                    c["status"], c["verify_note"] = s, note
                    if s == "invalid":
                        L[lid]["contacts"].remove(c)
                save(L)
            out["verified" if s == "verified" else "invalid"] += 1
    out["companies"] = len(out["companies"])
    out["unchecked"] = max(0, len(to_verify) - verify_max)
    return out
