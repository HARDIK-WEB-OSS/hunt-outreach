"""Company research: what they build, where AI fits, stated vision, something recent. Cached per company."""
from datetime import datetime, timedelta

from . import db, llm
from .config import settings


def company_notes(con, name):
    c = con.execute("SELECT * FROM companies WHERE name=?", (name,)).fetchone()
    fresh = c and c["research"] and c["researched_at"] and \
        datetime.fromisoformat(c["researched_at"]) > datetime.now() - timedelta(days=30)
    if fresh:
        return c["research"]
    domain = c["domain"] if c else ""
    prompt = (
        f"Research the company \"{name}\"{f' (website {domain})' if domain else ''} for a student writing a short, "
        "specific outreach email about an AI/ML role. Use web search; prefer the company's own site, engineering blog, "
        "and news from the last 12 months.\n\n"
        "Reply with compact notes (max 180 words), no preamble:\n"
        "WHAT THEY BUILD: products/customers in one or two lines\n"
        "AI/ML AT THE COMPANY: concrete uses, teams, models, papers or blog posts (with titles)\n"
        "VISION: their stated mission, in their words where possible\n"
        "RECENT: 1-2 dated, verifiable items (launch, funding, paper, blog post)\n"
        "If you cannot verify something, leave it out. Never guess.")
    notes = llm.research(prompt, max_searches=settings().get("research", {}).get("max_searches", 4))
    db.ensure_company(con, name)
    con.execute("UPDATE companies SET research=?, researched_at=? WHERE name=?", (notes, db.now(), name))
    con.commit()
    return notes
