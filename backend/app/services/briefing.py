"""
Optional AI officer briefing (Groq).

This narrates an already-computed screening result in plain language — it
never sees raw images, never computes or adjusts the risk score, and can't
change extracted identity fields. The deterministic risk engine remains the
sole source of the score and level; this is a summarization convenience on
top of it. If GROQ_API_KEY isn't set, the feature is simply unavailable and
the frontend hides the button — nothing else in the pipeline depends on it.
"""
import json
import httpx
from ..config import settings

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

SYSTEM_PROMPT = (
    "You are drafting a short briefing note for a border security officer, based ONLY on the "
    "structured screening data provided as JSON. Do not invent any fact not present in the data. "
    "Write 2-4 plain-language sentences: what the risk level is, the one or two strongest reasons "
    "behind it, and one concrete next step for the officer (e.g. 'verify the passport number manually' "
    "or 'no further action needed'). Do not use markdown formatting. Be direct and neutral in tone."
)


def is_enabled() -> bool:
    return bool(settings.GROQ_API_KEY)


def generate_briefing(screening: dict) -> str:
    if not is_enabled():
        raise RuntimeError("AI briefing is not configured (GROQ_API_KEY is unset)")

    payload = {
        "model": settings.GROQ_MODEL,
        "temperature": 0.2,
        "max_tokens": 220,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(screening, default=str)},
        ],
    }
    headers = {"Authorization": f"Bearer {settings.GROQ_API_KEY}", "Content-Type": "application/json"}

    with httpx.Client(timeout=20.0) as client:
        resp = client.post(GROQ_URL, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()

    return data["choices"][0]["message"]["content"].strip()
