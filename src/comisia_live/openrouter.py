"""Cereri directe către modelul de text din OpenRouter."""
from __future__ import annotations

import json
import urllib.request

CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"


def ask_model(api_key: str, model: str, messages: list[dict], timeout: int = 80,
              temperature: float = 0.2, max_tokens: int = 12000, opener=urllib.request.urlopen) -> str:
    """Textul răspunsului. OSError sau ValueError dacă nu a reușit."""
    request = urllib.request.Request(
        CHAT_URL, method="POST",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        data=json.dumps({"model": model, "temperature": temperature, "max_tokens": max_tokens,
                         "reasoning": {"effort": "low"}, "messages": messages}).encode())
    with opener(request, timeout=timeout) as response:
        payload = json.loads(response.read())
    try:
        return payload["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError, AttributeError) as error:
        raise ValueError("răspuns fără text") from error
