"""Free, instant job tagging: role type, region, remote, and a resume-match score (no AI, no API).

Everything here runs locally on the title / location / description text, so the dashboard can filter and rank
thousands of listings without spending Claude usage. Claude screening (/hunt) is optional, for the top ones.
"""
import json
import re

from .config import DATA, ROOT, settings

PREFS = DATA / "prefs.json"
TERMS = DATA / "resume_terms.json"

DEFAULT_PREFS = {
    "roles": ["intern", "new_grad"],          # intern | new_grad | full_time | contract
    "regions": ["india", "remote"],           # india | us | global | remote
    "hide_senior": True,
    "min_match": 35,                          # 0-100 local resume-match score
    "daily_target": 100,
    "sources": [],                            # empty = all enabled sources
}


def load_prefs():
    p = dict(DEFAULT_PREFS)
    try:
        p.update(json.loads(PREFS.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return p


def save_prefs(p):
    cur = load_prefs()
    cur.update({k: v for k, v in p.items() if k in DEFAULT_PREFS})
    PREFS.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    return cur


def _rx(words):
    return re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + r")(?![a-z0-9])")


# ---------------- role type ----------------

INTERN = _rx(["intern", "interns", "internship", "internships", "trainee", "apprentice", "apprenticeship", "co-op",
              "coop", "summer student", "working student", "werkstudent", "praktikum", "stage", "stagiaire"])
NEW_GRAD = _rx(["new grad", "new graduate", "graduate", "grad", "entry level", "entry-level", "junior", "jr", "fresher",
                "freshers", "early career", "university", "campus", "associate engineer", "level 1", "engineer i", "sde i",
                "sde-1", "sde 1", "0-1 years", "0-2 years"])
CONTRACT = _rx(["contract", "contractor", "freelance", "freelancer", "part-time", "part time", "temporary", "temp",
                "consultant", "hourly"])
SENIOR = _rx(["senior", "sr", "staff", "principal", "lead", "manager", "director", "head", "vp", "architect",
              "distinguished", "chief", "cto", "ceo", "founding engineer", "engineer iii", "engineer ii", "sde ii",
              "sde iii", "sde-2", "sde-3", "l5", "l6", "expert", "specialist ii"])


def role_of(title, hint=""):
    t, h = (title or "").lower(), (hint or "").lower()
    if INTERN.search(t) or "intern" in h:
        return "intern"
    if NEW_GRAD.search(t):
        return "new_grad"
    if CONTRACT.search(t) or any(x in h for x in ("contract", "freelance", "part", "temporary")):
        return "contract"
    return "full_time"


def is_senior(title):
    return bool(SENIOR.search((title or "").lower()))


# ---------------- region ----------------

INDIA = _rx(["india", "ind", "bengaluru", "bangalore", "hyderabad", "pune", "mumbai", "delhi", "new delhi", "gurugram",
             "gurgaon", "noida", "chennai", "kolkata", "ahmedabad", "jaipur", "indore", "bhopal", "kochi", "trivandrum",
             "thiruvananthapuram", "coimbatore", "chandigarh", "mohali", "nagpur", "lucknow", "vadodara", "mysore",
             "mysuru", "bhubaneswar", "goa", "karnataka", "maharashtra", "telangana", "tamil nadu", "haryana",
             "uttar pradesh", "kerala", "gujarat", "west bengal", "apac", "asia"])
US = _rx(["us", "usa", "u.s.", "u.s", "united states", "america", "americas", "north america", "us only", "usa only",
          "new york", "nyc", "san francisco", "sf", "bay area", "seattle", "austin", "boston", "chicago", "los angeles",
          "sunnyvale", "mountain view", "palo alto", "menlo park", "redwood city", "san jose", "san mateo", "denver",
          "atlanta", "washington", "miami", "dallas", "houston", "philadelphia", "pittsburgh", "portland", "san diego",
          "salt lake city", "raleigh", "phoenix", "minneapolis", "detroit", "nashville", "california", "texas",
          "massachusetts", "colorado", "virginia", "georgia", "illinois", "pst", "est", "cst", "et", "pt"])
US_STATE = re.compile(r",\s*(AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|"
                      r"NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC)\b")
REMOTE = _rx(["remote", "anywhere", "worldwide", "work from home", "wfh", "distributed", "fully remote", "remote-first",
              "global", "any timezone", "any time zone"])
WORLDWIDE = _rx(["anywhere", "worldwide", "global", "any timezone", "any time zone", "international", "all countries"])


def region_of(location, remote_hint=False):
    """-> (region, remote). region: india | us | other | anywhere."""
    loc = location or ""
    low = loc.lower()
    remote = bool(remote_hint or REMOTE.search(low))
    if INDIA.search(low):
        return "india", remote
    if WORLDWIDE.search(low):
        return "anywhere", True
    if US.search(low) or US_STATE.search(loc):
        return "us", remote
    stripped = re.sub(r"[\s,;/()|\-]+|remote|hybrid|onsite|on-site|in-office", "", low)
    if not stripped:
        return "anywhere", remote
    return "other", remote


def region_filter_sql(regions):
    """SQL WHERE fragment for the dashboard's location chips."""
    parts = []
    if "india" in regions:
        parts.append("region='india'")
    if "us" in regions:
        parts.append("region='us'")
    if "global" in regions:
        parts.append("region IN ('other','anywhere')")
    if "remote" in regions:
        parts.append("(remote=1 AND region IN ('anywhere','india'))")
    return "(" + " OR ".join(parts) + ")" if parts else "1=1"


def role_filter_sql(roles, hide_senior):
    roles = [r for r in roles if r in ("intern", "new_grad", "full_time", "contract")]
    sql = "role_type IN (" + ",".join("'%s'" % r for r in roles) + ")" if roles else "1=1"
    return f"({sql}{' AND senior=0' if hide_senior else ''})"


# ---------------- resume match ----------------

# Vocabulary used to pull skills out of the resume text (anything here that appears in the resume becomes a match term).
SINGLE = """python java c++ c# golang rust scala kotlin typescript javascript sql matlab julia bash linux docker kubernetes
aws gcp azure terraform ci/cd mlops airflow spark pyspark hadoop kafka dbt snowflake bigquery postgres postgresql mysql
mongodb redis elasticsearch fastapi flask django react node.js graphql ml ai nlp llm llms genai rag retrieval embeddings
chromadb faiss pinecone weaviate langchain llamaindex agents agentic evals transformers huggingface bert codebert legal-bert
gpt pytorch tensorflow keras jax sklearn xgboost lightgbm pandas numpy scipy opencv asr tts forecasting statistics
analytics etl networkx gnn ocr mlflow wandb onnx triton vllm cuda microservices backend""".split()
VOCAB_TERMS = SINGLE
PHRASES = ["machine learning", "deep learning", "artificial intelligence", "natural language processing",
           "large language models", "generative ai", "retrieval augmented generation", "vector database", "semantic search",
           "prompt engineering", "fine-tuning", "fine tuning", "hugging face", "computer vision", "recommender systems",
           "time series", "data science", "data scientist", "data analysis", "data engineering", "feature engineering",
           "a/b testing", "graph neural networks", "reinforcement learning", "information retrieval", "knowledge graph",
           "document ai", "weights & biases", "distributed systems", "system design", "data structures", "github actions",
           "multi-agent", "llm-as-judge", "scikit-learn", "rest api"]

DOMAIN_TITLE = _rx(["machine learning", "ml", "ai", "artificial intelligence", "nlp", "llm", "llms", "genai", "generative ai",
                    "deep learning", "data science", "data scientist", "computer vision", "rag", "applied scientist",
                    "research engineer", "research scientist", "mlops", "ai/ml", "ml/ai", "language model", "agents",
                    "agentic", "prompt", "data analyst", "data engineer", "analytics", "search", "ranking", "speech",
                    "nlu", "conversational ai", "applied ai"])
TECH_TITLE = _rx(["engineer", "engineering", "developer", "scientist", "science", "research", "researcher", "software",
                  "sde", "swe", "data", "programmer", "backend", "full stack", "fullstack", "python"])
YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:-|to|–)?\s*(?:\d{1,2})?\s*\+?\s*years?", re.I)


def extract_terms(text):
    low = (text or "").lower()
    found = set()
    for t in set(VOCAB_TERMS) | set(PHRASES):
        if len(t) < 2:
            continue
        if re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", low):
            found.add(t)
    return sorted(found)


def resume_terms():
    """Match terms = skills found in resume.pdf + skills in data/profile.json + settings keywords."""
    try:
        cached = json.loads(TERMS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cached = None
        pdf = ROOT / settings()["me"].get("resume_pdf", "resume.pdf")
        if pdf.exists():
            from .profile import resume_text
            cached = {"terms": extract_terms(resume_text())}
            TERMS.write_text(json.dumps(cached, indent=1), encoding="utf-8")
    terms = set((cached or {}).get("terms", []))
    try:
        prof = json.loads((DATA / "profile.json").read_text(encoding="utf-8"))
        terms |= {s.lower() for s in prof.get("skills", []) if 1 < len(s) < 30}
        terms |= {k.lower() for k in prof.get("search_keywords", []) if 1 < len(k) < 40}
    except (OSError, ValueError):
        pass
    terms |= {k.lower() for k in settings()["search"].get("keywords", [])}
    terms -= {"git", "sql", "java", "c++", "react", "linux", "system design", "data structures", "algorithms",
              "data structures & algorithms"}  # too common to signal fit
    return sorted(terms)


_term_rx_cache = {}


def _terms_rx(terms):
    key = tuple(terms)
    if key not in _term_rx_cache:
        _term_rx_cache.clear()
        _term_rx_cache[key] = [(t, re.compile(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])")) for t in terms]
    return _term_rx_cache[key]


def match_score(title, description, terms):
    """0-100 local fit score. Title domain match dominates; skill overlap with the resume adds; seniority subtracts."""
    t = (title or "").lower()
    d = (description or "")[:8000].lower()
    score = 0
    if DOMAIN_TITLE.search(t):
        score += 45
    elif TECH_TITLE.search(t):
        score += 15
    hits = [w for w, rx in _terms_rx(terms) if rx.search(d) or rx.search(t)]
    score += min(45, 5 * len(hits))
    if is_senior(t):
        score -= 40
    yrs = [int(m.group(1)) for m in YEARS.finditer(d[:5000]) if 0 < int(m.group(1)) < 25]
    if yrs and min(yrs) >= 3:
        score -= 20
    elif yrs and min(yrs) == 2:
        score -= 8
    return max(0, min(100, score)), hits[:12]


def tag(job, terms):
    """Add role_type / senior / region / remote / rel / hits to a job dict (in place)."""
    job["role_type"] = role_of(job.get("title"), job.get("type_hint", ""))
    job["senior"] = int(is_senior(job.get("title")))
    region, remote = region_of(job.get("location"), job.get("remote_hint", False))
    job["region"], job["remote"] = region, int(remote)
    job["rel"], hits = match_score(job.get("title"), job.get("description"), terms)
    job["hits"] = ", ".join(hits)
    return job
