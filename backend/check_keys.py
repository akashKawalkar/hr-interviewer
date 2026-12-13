"""Checks that each key in backend/.env is filled in and accepted by its service.

Run from the backend folder: .venv\\Scripts\\python check_keys.py
"""

import sys

import anthropic
import httpx

from app.config import get_settings

settings = get_settings()


def check(url: str, headers: dict[str, str]) -> str | None:
    """Returns None if the service accepts the key, otherwise the problem."""
    try:
        response = httpx.get(url, headers=headers, timeout=20)
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        return f"could not connect ({type(error).__name__})"
    if response.status_code == 200:
        return None
    return f"rejected (HTTP {response.status_code})"


def check_gemini() -> str | None:
    return check(
        "https://generativelanguage.googleapis.com/v1beta/models",
        {"x-goog-api-key": settings.value("GEMINI_API_KEY")},
    )


def check_claude() -> str | None:
    client = anthropic.Anthropic(api_key=settings.value("ANTHROPIC_API_KEY"), timeout=20)
    try:
        client.models.retrieve(settings.claude_model)
    except anthropic.APIStatusError as error:
        return f"rejected (HTTP {error.status_code})"
    except anthropic.APIConnectionError:
        return "could not connect"
    return None


def check_supabase() -> str | None:
    key = settings.value("SUPABASE_SECRET_KEY")
    if key.startswith("sb_publishable_"):
        return "this is the publishable key; use the secret key (sb_secret_...)"
    url = settings.value("SUPABASE_URL")
    return check(f"{url}/rest/v1/", {"apikey": key})


def check_groq() -> str | None:
    return check(
        "https://api.groq.com/openai/v1/models",
        {"Authorization": f"Bearer {settings.value('GROQ_API_KEY')}"},
    )


def main() -> int:
    missing = settings.missing_keys()
    for name in missing:
        print(f"MISSING  {name}")

    if settings.llm_provider == "claude":
        ai = ("Claude", ["ANTHROPIC_API_KEY"], check_claude)
    else:
        ai = ("Gemini", ["GEMINI_API_KEY"], check_gemini)
    checks = [
        ai,
        ("Supabase", ["SUPABASE_URL", "SUPABASE_SECRET_KEY"], check_supabase),
        ("Groq (voice, optional)", ["GROQ_API_KEY"], check_groq),
    ]
    failed = bool(missing)
    for label, names, run in checks:
        if not all(settings.value(name) for name in names):
            print(f"SKIPPED  {label}: not filled in")
            continue
        problem = run()
        print(f"FAILED   {label}: {problem}" if problem else f"OK       {label}")
        failed = failed or problem is not None
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
