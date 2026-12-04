import re

from drafts import BANNED
from groqllm import GroqError, chat_json

NUM = re.compile(r"\d+(?:[.,]\d+)?%?")

NOTE_SYSTEM = """Write a LinkedIn connection note from a student/early-career candidate to someone at the company.
Return JSON: {"note": "..."}. Hard limit: 280 characters. Polite and direct, no slang, no flattery, no emojis.
Mention the role, one matching fact from the resume, and a short ask. Use ONLY facts in the resume, the job post
and the person details given. Never invent shared connections, titles or experience."""

REF_SYSTEM = """Write a referral request from a student/early-career candidate to an employee of the company.
Use ONLY facts in: the resume, the job post, and the PERSON block (which is all we know about them, from a search
result). Never invent titles, shared connections, mutual friends, or public work that the PERSON block doesn't show.
Polite and direct, no slang, no flattery, no emojis. If the person's country is not India, be a little more formal.
Return JSON with:
{"note": LinkedIn connection note, max 280 characters: who the candidate is + the shared link (only if given) + the job,
 "followup": message for after they accept, max 120 words: job title and link, the candidate's single most relevant
   project with its metric (copied from the resume), the ask "Would you be open to referring me, or pointing me to the
   right person?", and the resume link only if one is given,
 "message": for GitHub / X / blog contacts: max 110 words, opens with one specific, true reference to their public
   work as shown in the PERSON block, then the job and the same ask}
Leave "message" empty for LinkedIn/Xing people and "note"/"followup" empty for GitHub/X/blog people."""


def _issues(texts: dict[str, str], sources: str, limits: dict[str, tuple[str, int]]) -> list[str]:
    out = []
    src = sources.lower()
    for k, t in texts.items():
        if not t:
            continue
        unit, n = limits.get(k, ("", 0))
        size = len(t) if unit == "chars" else len(t.split())
        if n and size > n:
            out.append(f"{k}: {size} {unit} (max {n})")
        out += [f'{k}: banned phrase "{b}"' for b in BANNED if b in t.lower()]
        out += [f"{k}: number {x} not in your resume, the job post or their profile"
                for x in set(NUM.findall(t)) if x.lower() not in src]
    return out


def _person_block(p: dict) -> str:
    return (f"Name: {p.get('name', '')}\nTitle: {p.get('title') or 'not shown'}\nCompany: {p.get('company', '')}\n"
            f"Location: {p.get('location') or 'not shown'}\nPlatform: {p.get('platform', '')}\n"
            f"Shared links (confirmed): {', '.join(p.get('tags') or []) or 'none'}\nSearch snippet: {p.get('snippet', '')}")


def linkedin_note(job: dict, resume: str, person: dict) -> dict:
    prompt = (f"RESUME:\n{resume[:3500]}\n\nJOB: {job['title']} at {job['company']}\nJOB POST:\n"
              f"{job.get('description', '')[:2500]}\n\nPERSON:\n{_person_block(person)}")
    sources = f"{resume} {job.get('description', '')} {job['title']} {person.get('snippet', '')} {person.get('title', '')}"
    try:
        for _ in range(2):
            out, model = chat_json(NOTE_SYSTEM, prompt, temperature=0.3)
            note = str(out.get("note", "")).strip()
            issues = _issues({"note": note}, sources, {"note": ("chars", 300)})
            if not issues:
                break
        return {"note": note, "issues": issues, "model": model}
    except GroqError as e:
        return {"error": f"Groq failed: {e}"}


def referral_request(job: dict, resume: str, resume_url: str, person: dict) -> dict:
    plat = person.get("platform", "")
    social = plat in ("github", "x", "blog", "event", "site")
    prompt = (f"RESUME:\n{resume[:3500]}\n\nRESUME LINK: {resume_url or 'none (do not mention one)'}\n\n"
              f"JOB: {job['title']} at {job['company']}\nJOB LINK: {job['url']}\nJOB POST:\n"
              f"{job.get('description', '')[:2500]}\n\nPERSON:\n{_person_block(person)}\n\n"
              f"Write the {'message' if social else 'note and followup'}.")
    sources = (f"{resume} {job.get('description', '')} {job['title']} {job['url']} {resume_url} "
               f"{person.get('snippet', '')} {person.get('title', '')}")
    limits = {"note": ("chars", 300), "followup": ("words", 120), "message": ("words", 120)}
    try:
        for _ in range(2):
            out, model = chat_json(REF_SYSTEM, prompt, temperature=0.3)
            texts = {k: str(out.get(k) or "").strip() for k in ("note", "followup", "message")}
            if social:
                texts["note"] = texts["followup"] = ""
            else:
                texts["message"] = ""
            issues = _issues(texts, sources, limits)
            if not social and texts["followup"] and "refer" not in texts["followup"].lower():
                issues.append("followup: missing the referral ask")
            if not issues:
                break
        return {**texts, "kind": "social" if social else "linkedin", "issues": issues, "model": model}
    except GroqError as e:
        return {"error": f"Groq failed: {e}"}
