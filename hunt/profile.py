"""Turn resume.pdf (+ notes in settings.yaml) into data/profile.json, which every later step reads."""
import json
from typing import List

from pydantic import BaseModel
from pypdf import PdfReader

from . import llm
from .config import DATA, ROOT, settings

PROFILE = DATA / "profile.json"


class Project(BaseModel):
    name: str
    one_liner: str
    metrics: List[str]
    tech: List[str]
    tags: List[str]  # domains it proves, e.g. nlp, rag, agents, eval, cv, mlops, legal, devtools
    url: str


class Profile(BaseModel):
    name: str
    headline: str
    education: str
    graduation_year: str
    skills: List[str]
    projects: List[Project]
    experience: List[str]
    target_roles: List[str]
    search_keywords: List[str]  # phrases that should appear in a matching job post
    strengths: str  # 2-3 sentences: what this person is unusually good at, with evidence


def resume_text():
    s = settings()
    path = ROOT / s["me"].get("resume_pdf", "resume.pdf")
    if not path.exists():
        raise SystemExit(f"Put your resume at {path} first.")
    text = "\n".join((p.extract_text() or "") for p in PdfReader(path).pages).strip()
    if len(text) < 200:
        raise SystemExit("Could not read text from the resume PDF (is it a scanned image?). Export a text PDF.")
    return text


def build():
    s = settings()
    prompt = (
        f"<resume>\n{resume_text()}\n</resume>\n\n"
        f"<extra_notes_from_candidate>\n{s['me'].get('extra_context', '')}\n</extra_notes_from_candidate>\n\n"
        f"Target: {s['search'].get('goal', '')}\n\n"
        "Build the candidate profile. Only use facts present above; never invent metrics, employers or links. "
        "If a project URL is not given, use the GitHub profile URL if present, else an empty string. "
        "search_keywords: 10-20 short lowercase phrases a relevant job description would contain."
    )
    p = llm.parse(Profile, "You extract precise, factual candidate profiles from resumes.", prompt,
                  role="writer", effort="medium")
    if p is None:
        raise SystemExit("Model declined to build the profile.")
    PROFILE.write_text(p.model_dump_json(indent=2), encoding="utf-8")
    return p


def load():
    if not PROFILE.exists():
        raise SystemExit("No profile yet. Run: python hunt.py init")
    return Profile.model_validate(json.loads(PROFILE.read_text(encoding="utf-8")))


def as_text(p: Profile):
    proj = "\n".join(
        f"- {x.name}: {x.one_liner} | metrics: {', '.join(x.metrics)} | tech: {', '.join(x.tech)} | url: {x.url}"
        for x in p.projects)
    return (f"Name: {p.name}\nHeadline: {p.headline}\nEducation: {p.education} (grad {p.graduation_year})\n"
            f"Skills: {', '.join(p.skills)}\nExperience: {'; '.join(p.experience) or 'none listed'}\n"
            f"Projects:\n{proj}\nStrengths: {p.strengths}\nTarget roles: {', '.join(p.target_roles)}")
