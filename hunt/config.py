import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
load_dotenv(ROOT / ".env")


def settings():
    with open(ROOT / "settings.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def companies():
    p = ROOT / "companies.yaml"
    if not p.exists():
        return []
    with open(p, encoding="utf-8") as f:
        return (yaml.safe_load(f) or {}).get("companies", []) or []


# Third-party API keys that `no_api: true` in settings.yaml switches off (treated as unset).
KEYED_APIS = {"ANTHROPIC_API_KEY", "RAPIDAPI_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY", "HUNTER_API_KEY", "GITHUB_TOKEN"}


def no_api():
    return bool(settings().get("no_api", False))


def env(name, required=False):
    if name in KEYED_APIS and no_api():
        return ""
    v = (os.environ.get(name) or "").strip()
    if required and not v:
        raise SystemExit(f"Missing {name}. Put it in {ROOT / '.env'} (see .env.example).")
    return v
