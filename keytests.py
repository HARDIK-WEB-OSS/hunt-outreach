"""The "Test" button for each key. Each test makes one cheap, read-only call and returns 'ok' or the exact error.
The key is passed in, used for that one request, and never logged."""
import smtplib
import ssl

import httpx

LINKS = {
    "GMAIL_APP_PASSWORD": "https://myaccount.google.com/apppasswords",
    "GROQ_API_KEY": "https://console.groq.com/keys",
    "GEMINI_API_KEY": "https://aistudio.google.com/apikey",
    "ADZUNA_APP_ID": "https://developer.adzuna.com/signup",
    "ADZUNA_APP_KEY": "https://developer.adzuna.com/signup",
    "GITHUB_TOKEN": "https://github.com/settings/personal-access-tokens/new",
    "HUNTER_API_KEY": "https://hunter.io/api-keys",
    "TAVILY_API_KEY": "https://app.tavily.com/home",
}


def _http(method: str, url: str, **kw) -> str:
    try:
        r = httpx.request(method, url, timeout=20, **kw)
    except httpx.HTTPError as e:
        return f"network error: {type(e).__name__}"
    if r.status_code >= 400:
        return f"HTTP {r.status_code}: {r.text[:200]}"
    return "ok"


def test(name: str, value: str, extra: dict) -> str:
    v = (value or "").strip()
    if not v:
        return "empty"
    if name == "GROQ_API_KEY":
        return _http("GET", "https://api.groq.com/openai/v1/models", headers={"Authorization": f"Bearer {v}"})
    if name == "GEMINI_API_KEY":
        return _http("GET", "https://generativelanguage.googleapis.com/v1beta/models", headers={"x-goog-api-key": v})
    if name in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
        app_id = v if name == "ADZUNA_APP_ID" else extra.get("ADZUNA_APP_ID", "")
        key = v if name == "ADZUNA_APP_KEY" else extra.get("ADZUNA_APP_KEY", "")
        if not (app_id and key):
            return "Adzuna needs both the App ID and the App Key"
        return _http("GET", "https://api.adzuna.com/v1/api/jobs/gb/search/1",
                     params={"app_id": app_id, "app_key": key, "results_per_page": 1})
    if name == "GITHUB_TOKEN":
        return _http("GET", "https://api.github.com/rate_limit",
                     headers={"Authorization": f"Bearer {v}", "Accept": "application/vnd.github+json"})
    if name == "HUNTER_API_KEY":
        return _http("GET", "https://api.hunter.io/v2/account", params={"api_key": v})
    if name == "TAVILY_API_KEY":  # costs 1 search credit
        return _http("POST", "https://api.tavily.com/search", headers={"Authorization": f"Bearer {v}"},
                     json={"query": "test", "max_results": 1})
    if name == "GMAIL_APP_PASSWORD":
        return gmail_login(extra.get("gmail", ""), v)
    return "unknown key"


def gmail_login(gmail: str, password: str) -> str:
    if not gmail:
        return "Enter your Gmail address first"
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=30) as s:
            s.login(gmail, password.replace(" ", ""))
        return "ok"
    except smtplib.SMTPAuthenticationError:
        return ("Gmail rejected the login. Use a 16-letter App Password (not your normal password), and make sure "
                "2-Step Verification is on for this Google account.")
    except (smtplib.SMTPException, OSError) as e:
        return f"{type(e).__name__}: {e}"
