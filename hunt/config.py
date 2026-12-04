import copy
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
DATA = Path(os.environ.get("DATA_DIR") or ROOT / "data").resolve()
DATA.mkdir(parents=True, exist_ok=True)

USER_KEYS = {"GMAIL_APP_PASSWORD", "GROQ_API_KEY", "GEMINI_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY",
             "GITHUB_TOKEN", "HUNTER_API_KEY", "TAVILY_API_KEY", "SERPAPI_KEY"}


def _user():
    from userctx import current
    return current()


def settings():
    with open(ROOT / "settings.yaml", encoding="utf-8") as f:
        s = yaml.safe_load(f) or {}
    u = _user()
    if u:
        s = copy.deepcopy(s)
        s["me"] = {**(s.get("me") or {}), **{k: v for k, v in u.me.items() if v not in (None, "")}}
        s["no_api"] = False
    return s


def companies():
    p = ROOT / "companies.yaml"
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as f:
        return (yaml.safe_load(f) or {}).get("companies", []) or []


KEYED_APIS = {"ANTHROPIC_API_KEY", "RAPIDAPI_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY", "HUNTER_API_KEY", "GITHUB_TOKEN"}


def no_api():
    return bool(settings().get("no_api", False))


def env(name, required=False):
    u = _user()
    if u and name in USER_KEYS:
        v = (u.secrets.get(name) or "").strip()
        if required and not v:
            raise SystemExit(f"{name} is not set. Add it in Settings.")
        return v
    if name in KEYED_APIS and no_api():
        return ""
    v = (os.environ.get(name) or "").strip()
    if required and not v:
        raise SystemExit(f"Missing {name}. Put it in {ROOT / '.env'} (see .env.example).")
    return v


def user_dir() -> Path:
    u = _user()
    return u.dir if u else DATA
