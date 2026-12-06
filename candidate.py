import hashlib
import io
import json
import re
import zipfile
from datetime import date

from groqllm import GroqError, chat_json
from hunt.config import user_dir


def _cache_path():
    return user_dir() / "profile_cache.json"


SENIOR = ["senior", "sr", "staff", "principal", "lead", "manager", "director", "head", "vp", "architect"]


def read_resume(name: str, data: bytes) -> str:
    n = name.lower()
    if n.endswith(".pdf"):
        try:
            import pymupdf
            return "\n".join(p.get_text() for p in pymupdf.open(stream=data, filetype="pdf"))
        except Exception:
            from pypdf import PdfReader
            return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)
    if n.endswith(".docx"):
        xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8", "ignore")
        paras = re.findall(r"<w:p[ >].*?</w:p>", xml, flags=re.S)
        return "\n".join("".join(re.findall(r"<w:t[^>]*>(.*?)</w:t>", p, flags=re.S)) for p in paras)
    return data.decode("utf-8", "ignore")


SYSTEM = """Extract facts from a resume. Return JSON with exactly these keys:
"name": string,
"degree": the highest degree being pursued or completed, e.g. "B.Tech Computer Science",
"degree_level": one of "bachelor", "master", "phd", "mba", "diploma", "other",
"grad_year": integer year of (expected) graduation for that degree, or null,
"currently_studying": true or false,
"years_experience": full-time professional experience in years as a number (internships and projects count as 0),
"skills": list of up to 30 technical skills exactly as written in the resume,
"college": name of the college or university for that degree, or "",
"city": the candidate's current city if stated, or "",
"country": the candidate's country if stated or clear from the college/city, or "".
Only use what the resume says. Do not guess."""


def _fallback(text: str) -> dict:
    t = text.lower()
    level = ("phd" if re.search(r"\bph\.?d\b", t) else "mba" if re.search(r"\bmba\b", t) else
             "master" if re.search(r"\b(m\.?tech|m\.?s\.?|master'?s|m\.?sc)\b", t) else
             "bachelor" if re.search(r"\b(b\.?tech|b\.?e\.?|bachelor'?s|b\.?sc|b\.?s\.?)\b", t) else "other")
    years = [int(y) for y in re.findall(r"\b(20\d\d)\b", text) if int(y) <= date.today().year + 6]
    return {"name": text.strip().splitlines()[0][:60] if text.strip() else "", "degree": level, "degree_level": level,
            "grad_year": max(years) if years else None, "currently_studying": bool(years and max(years) >= date.today().year),
            "years_experience": 0, "skills": []}


def extract_profile(text: str) -> tuple[dict, str]:
    key = hashlib.md5(text.encode()).hexdigest()
    try:
        cache = json.loads(_cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    if key in cache and "country" in cache[key]:
        return cache[key], ""
    try:
        prof, _ = chat_json(SYSTEM, text[:8000], temperature=0)
    except GroqError as e:
        return _fallback(text), f"Groq could not read the resume ({e}). Using a basic regex read instead."
    prof.setdefault("skills", [])
    try:
        prof["grad_year"] = int(prof.get("grad_year")) if prof.get("grad_year") else None
        prof["years_experience"] = float(prof.get("years_experience") or 0)
    except (TypeError, ValueError):
        prof["grad_year"], prof["years_experience"] = None, 0.0
    cache[key] = prof
    _cache_path().write_text(json.dumps(cache, indent=1), encoding="utf-8")
    return prof, ""


def _has(text: str, words: list[str]) -> bool:
    t = (text or "").lower()
    return any(re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", t) for w in words)


EXP = re.compile(r"(?i)(\d{1,2})\s*\+?\s*(?:-|to|–)?\s*(?:\d{1,2}\s*)?\+?\s*years?['’]?\s*(?:of\s+)?"
                 r"(?:professional\s+|relevant\s+|industry\s+|hands-on\s+|work(?:ing)?\s+|full[- ]time\s+)?experience")
GRAD = re.compile(r"(?i)(?:graduat\w*|class of|batch(?: of)?|pass(?:ing)?[- ]?out|expected graduation|degree completion)"
                  r"([^.;\n]{0,80})")
BACHELOR = re.compile(r"(?i)\b(bachelor'?s?|b\.?\s?tech|b\.?e\b|b\.?s\.?c?\b|bs/ms|bs or ms|undergrad\w*|graduate degree or|any degree)")
HIGHER = re.compile(r"(?i)\b(ph\.?\s?d|master'?s|m\.?\s?tech|m\.?s\.?\b|m\.?sc|postgrad\w*)\b")


def ineligible(job: dict, prof: dict) -> str | None:
    title, desc = job["title"], job["description"][:8000]
    intern = _has(title, ["intern", "internship", "trainee", "apprentice", "co-op"])
    level = (prof.get("degree_level") or "other").lower()
    if _has(title, SENIOR) and not intern:
        return "senior role"
    if level != "mba" and (re.search(r"\bMBA\b", title) or re.search(
            r"(?i)\b(MBA (required|candidates?|students?|graduates?|program)|pursuing (an )?MBA)", desc)):
        return "MBA only"
    if level in ("bachelor", "diploma", "other"):
        if re.search(r"(?i)\b(ph\.?d|master'?s|m\.?tech|ms)\b", title) and not BACHELOR.search(title):
            return "Masters/PhD only"
        if re.search(r"(?i)(ph\.?d|master'?s|m\.?tech|ms|graduate) (student|candidate|degree|program)s?\b[^.]{0,40}"
                     r"(required|only|must)|(currently )?(enrolled|pursuing) (in )?(a )?(ph\.?d|master'?s|m\.?tech)",
                     desc) and not BACHELOR.search(desc):
            return "Masters/PhD only"
    yrs = float(prof.get("years_experience") or 0)
    need = [int(n) for n in EXP.findall(desc) if 0 < int(n) < 30]
    if need and min(need) >= 2 and min(need) > yrs + 0.5:
        return "needs 2+ years"
    gy = prof.get("grad_year")
    if gy:
        years = {int(y) for w in GRAD.findall(desc) for y in re.findall(r"\b(20\d\d)\b", w)}
        if years and gy not in years:
            return "different grad year"
    return None
