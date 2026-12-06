import smtplib
import ssl

import httpx

LINKS = {
    "GMAIL_APP_PASSWORD": "https://myaccount.google.com/apppasswords",
    "GROQ_API_KEY": "https://console.groq.com/keys",
    "GEMINI_API_KEY": "https://aistudio.google.com/apikey",
    "TAVILY_API_KEY": "https://app.tavily.com/home",
    "SERPAPI_KEY": "https://serpapi.com/manage-api-key",
    "HUNTER_API_KEY": "https://hunter.io/api-keys",
    "ZEROBOUNCE_API_KEY": "https://www.zerobounce.net/members/API",
    "GITHUB_TOKEN": "https://github.com/settings/tokens?type=beta",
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
    if name == "TAVILY_API_KEY":
        return _http("POST", "https://api.tavily.com/search", headers={"Authorization": f"Bearer {v}"},
                     json={"query": "test", "max_results": 1})
    if name == "SERPAPI_KEY":
        return _http("GET", "https://serpapi.com/account.json", params={"api_key": v})
    if name == "HUNTER_API_KEY":
        return _http("GET", "https://api.hunter.io/v2/account", params={"api_key": v})
    if name == "ZEROBOUNCE_API_KEY":
        try:
            r = httpx.get("https://api.zerobounce.net/v2/getcredits", params={"api_key": v}, timeout=30)
            c = int(float(r.json().get("Credits", -1)))
        except httpx.HTTPError as e:
            return f"network error: {type(e).__name__}"
        except (ValueError, TypeError):
            return f"unexpected reply: HTTP {r.status_code} {r.text[:120]}"
        return "ok" if c >= 0 else "ZeroBounce rejected the key"
    if name == "GITHUB_TOKEN":
        return _http("GET", "https://api.github.com/user", headers={"Authorization": f"Bearer {v}"})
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
