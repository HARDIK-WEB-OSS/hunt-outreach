"""Score each candidate job against the resume with Claude; keep only real matches."""
from typing import List

from pydantic import BaseModel

from . import db, llm, profile
from .config import settings


class Match(BaseModel):
    score: int  # 0-100
    level_ok: bool  # internship / new-grad / entry level, open to a student graduating in the given year
    location_ok: bool
    lead_project: str  # exact project name from the profile that best proves fit
    reason: str  # one sentence, concrete
    gaps: List[str]


SYSTEM = (
    "You screen job postings for one specific candidate. Be strict and honest: a score of 70+ means the candidate "
    "would plausibly be shortlisted. Senior roles, roles needing years of full-time experience, and non-ML roles "
    "score below 40. Judge only from the text given.")


def run(limit=None):
    s = settings()
    p = profile.load()
    ptext = profile.as_text(p)
    con = db.connect()
    rows = con.execute("SELECT * FROM jobs WHERE status='new' ORDER BY found_at DESC").fetchall()
    if limit:
        rows = rows[:limit]
    minimum = s["search"].get("min_score", 65)
    kept = 0
    for i, j in enumerate(rows, 1):
        prompt = (f"<candidate>\n{ptext}\nLocations acceptable: {', '.join(s['search'].get('locations', []))}\n</candidate>\n\n"
                  f"<job>\nCompany: {j['company']}\nTitle: {j['title']}\nLocation: {j['location']}\n"
                  f"Description:\n{(j['description'] or '')[:7000]}\n</job>\n\n"
                  "Score the fit. lead_project must be one of the candidate's project names exactly.")
        m = llm.parse(Match, SYSTEM, prompt, role="matcher", effort="low", max_tokens=4000)
        if m is None:
            con.execute("UPDATE jobs SET status='rejected', match_reason='model declined' WHERE id=?", (j["id"],))
            continue
        ok = m.score >= minimum and m.level_ok and m.location_ok
        con.execute("UPDATE jobs SET score=?, match_reason=?, lead_project=?, gaps=?, status=? WHERE id=?",
                    (m.score, m.reason, m.lead_project, "; ".join(m.gaps), "matched" if ok else "rejected", j["id"]))
        con.commit()
        kept += ok
        print(f"  [{i}/{len(rows)}] {m.score:>3} {'KEEP' if ok else 'drop'}  {j['company']} - {j['title']}")
    print(f"match: {kept}/{len(rows)} jobs matched (min score {minimum})")
