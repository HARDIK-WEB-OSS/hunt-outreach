"""LLM calls in JSON mode: Groq (required), then Gemini if the user added a Gemini key.

Raises GroqError with the real reason. Never falls back to a template. The model that wrote each draft is returned
and shown next to the draft, so a Gemini-written draft is always labelled as such.
"""
import json
import time

import httpx

from hunt.config import env, settings

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"


class GroqError(Exception):
    pass


def _call(url: str, key: str, model: str, system: str, prompt: str, temperature: float, max_tokens: int):
    """Returns (parsed_json | None, error_text)."""
    for _ in range(3):
        try:
            r = httpx.post(url, timeout=60, headers={"Authorization": f"Bearer {key}"}, json={
                "model": model, "temperature": temperature, "max_tokens": max_tokens,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]})
        except httpx.HTTPError as e:
            err = f"{model}: network error: {e}"
            time.sleep(2)
            continue
        if r.status_code == 429:
            err = f"{model}: rate limited (429): {r.text[:200]}"
            time.sleep(min(float(r.headers.get("retry-after", 5) or 5), 30))
            continue
        if r.status_code >= 400:
            return None, f"{model}: HTTP {r.status_code}: {r.text[:300]}"
        try:
            return json.loads(r.json()["choices"][0]["message"]["content"]), ""
        except (KeyError, ValueError, TypeError):
            err = f"{model}: returned invalid JSON"
    return None, err


def chat_json(system: str, prompt: str, temperature: float = 0.3, max_tokens: int = 2500) -> tuple[dict, str]:
    llm = settings().get("llm", {})
    key = env("GROQ_API_KEY")
    if not key:
        raise GroqError("No Groq key. Add it in Settings (free at console.groq.com).")
    errors = []
    for model in llm.get("groq_models") or ["openai/gpt-oss-120b"]:
        out, err = _call(GROQ_URL, key, model, system, prompt, temperature, max_tokens)
        if out is not None:
            return out, model
        errors.append(err)
    gkey = env("GEMINI_API_KEY")
    if gkey:
        model = llm.get("gemini_model") or "gemini-2.5-flash"
        out, err = _call(GEMINI_URL, gkey, model, system, prompt, temperature, max_tokens)
        if out is not None:
            return out, model
        errors.append(err)
    raise GroqError(" | ".join(errors))
