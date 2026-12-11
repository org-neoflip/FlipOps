"""Cliente minimo para endpoints compativeis com chat/completions (OpenAI, Gemini, Groq...).

Re-tenta em 429/503 (congestionamento comum em tiers gratuitos) com backoff."""
from __future__ import annotations

import time

import httpx

from ..config import settings

_RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504}
_ATTEMPTS = 4


def chat_completion(messages: list[dict], **extra) -> dict:
    """POST {base}/chat/completions e retorna o JSON. Levanta HTTPStatusError na ultima falha."""
    url = f"{settings.openai_base_url}/chat/completions"
    body = {"model": settings.openai_model, "messages": messages, **extra}
    headers = {"Authorization": f"Bearer {settings.openai_api_key}"}
    last = None
    for attempt in range(_ATTEMPTS):
        r = httpx.post(url, timeout=90, headers=headers, json=body)
        if r.status_code == 200:
            return r.json()
        last = r
        if r.status_code not in _RETRY_STATUS or attempt == _ATTEMPTS - 1:
            r.raise_for_status()
        time.sleep(2 * (attempt + 1))
    last.raise_for_status()
