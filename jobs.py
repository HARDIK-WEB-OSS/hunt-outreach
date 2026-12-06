"""Inbox filters: eligibility (can I apply from where I live?), resume match score, email published in the post."""
import re
from collections import Counter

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


def eligibility(j: dict, home: str = "India") -> str:
    loc = j["location"]
    if _has(loc, LOC_WORDS.get(home, [home.lower()])):
        return home
    if j["mode"] == "Remote" and (not _has(loc, ANY_REGION) or _has(loc, ["anywhere", "worldwide", "global"])):
        return "Worldwide"
    return "Locked: " + loc[:40]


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


# ---------- posting time ----------

_REL = re.compile(r"(?i)\b(?:posted\s*)?(\d+|an?|one)\s*\+?\s*(sec|second|min|minute|hr|hour|day|week|month)s?\s+ago\b")
_MON = r"((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{1,2}, 20\d\d)"
_ABS = re.compile(_MON + r"\s*·|(?i:posted(?: on)?:?)\s*" + _MON)
# In a short date field ("Today", "Posted Yesterday") these count. In free text (snippets, descriptions) only phrases
# that clearly mean posting time count: "apply today" must never become "posted today".
_JUST_FIELD = re.compile(r"(?i)^\s*(posted\s*)?(just (now|posted)|moments? ago|few (seconds|minutes) ago|today|yesterday)\s*$")
_JUST_TEXT = re.compile(r"(?i)\b(posted\s+(just now|today|moments? ago|a few (seconds|minutes) ago|yesterday)|just posted)\b")


def posted_iso(v, text: str = "") -> str:
    """Normalise a posting time to UTC ISO ('2026-12-05T10:31:00Z'). Accepts ISO strings, epoch ms/s, 'December 4,
    2026', or a relative phrase ('3 hours ago', 'just posted') found in v or text. '' when unknown."""
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    if isinstance(v, (int, float)) and v > 0:
        ts = v / 1000 if v > 1e11 else v
        return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sv = str(v or "").strip()
    if sv:
        try:
            d = datetime.fromisoformat(sv.replace("Z", "+00:00"))
            d = d if d.tzinfo else d.replace(tzinfo=timezone.utc)
            return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            pass
        for fmt in ("%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y", "%Y/%m/%d", "%m/%d/%Y"):
            try:
                d = datetime.strptime(re.sub(r"\s+", " ", sv), fmt).replace(tzinfo=timezone.utc)
                return d.strftime("%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                pass
    m = _ABS.search(text or "")
    if m:
        return posted_iso(m.group(1) or m.group(2))
    for t, just in ((sv, _JUST_FIELD), (text or "", _JUST_TEXT)):
        mj = just.search(t)
        if mj:
            back = 86400 if "yesterday" in mj.group(0).lower() else 0
            return (now - timedelta(seconds=back)).strftime("%Y-%m-%dT%H:%M:%SZ")
        m = _REL.search(t)
        if m:
            n = 1 if m.group(1).lower() in ("a", "an", "one") else int(m.group(1))
            unit = m.group(2).lower()[:3]
            sec = {"sec": 1, "min": 60, "hr": 3600, "hou": 3600, "day": 86400, "wee": 604800, "mon": 2592000}[unit]
            return (now - timedelta(seconds=n * sec)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return ""
