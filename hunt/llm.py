"""Thin wrapper over the Anthropic SDK: structured outputs + web-search research."""
import anthropic

from .config import settings

FALLBACK_BETA = "server-side-fallback-2026-07-01"
_client = None


def client():
    global _client
    if _client is None:
        _client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY (loaded from .env)
    return _client


def _model(role):
    return settings().get("models", {}).get(role, "claude-opus-5-5")


def parse(schema, system, prompt, role="writer", effort="medium", max_tokens=16000):
    """Return a validated pydantic `schema` instance, or None if the model declined."""
    try:
        resp = client().beta.messages.parse(
            model=_model(role),
            max_tokens=max_tokens,
            betas=[FALLBACK_BETA],
            fallbacks="default",  # re-run on a fallback model if a safety classifier declines
            output_config={"effort": effort},
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": prompt}],
            output_format=schema,
        )
    except anthropic.RateLimitError as e:
        raise SystemExit(f"Anthropic rate limit hit; try again later ({e.message}).")
    except anthropic.AuthenticationError:
        raise SystemExit("ANTHROPIC_API_KEY is invalid or missing (.env).")
    if resp.stop_reason == "refusal":
        return None
    return resp.parsed_output


def research(prompt, max_searches=4):
    """Free-text research using Claude's server-side web search + fetch. Returns plain text."""
    messages = [{"role": "user", "content": prompt}]
    tools = [
        {"type": "web_search_20260209", "name": "web_search", "max_uses": max_searches},
        {"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": 3},
    ]
    resp = None
    for _ in range(4):  # handle pause_turn continuations
        resp = client().beta.messages.create(
            model=_model("research"),
            max_tokens=16000,
            betas=[FALLBACK_BETA],
            fallbacks="default",
            output_config={"effort": "low"},
            tools=tools,
            messages=messages,
        )
        if resp.stop_reason != "pause_turn":
            break
        messages = messages + [{"role": "assistant", "content": resp.content}]
    if resp is None or resp.stop_reason == "refusal":
        return ""
    return "\n".join(b.text for b in resp.content if b.type == "text").strip()
