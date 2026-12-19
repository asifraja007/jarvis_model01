"""Minimal HTTP clients for Gemini and Groq, with clear actionable errors."""
from __future__ import annotations

import os
from typing import Callable, Iterable

import requests


class ProviderError(RuntimeError):
    pass


SYSTEM_PROMPT = (
    "You are Jarvis, a concise, practical desktop assistant. Reply in the user's "
    "language when possible. Do not claim to have performed local actions unless "
    "the application confirms them."
)


def _response_error(response: requests.Response, provider: str) -> ProviderError:
    try:
        detail = response.json().get("error", {}).get("message") or response.text
    except ValueError:
        detail = response.text
    detail = " ".join(str(detail).split())[:500]
    return ProviderError(f"{provider} request failed ({response.status_code}): {detail or 'unknown error'}")


def _gemini(messages: list[dict[str, str]]) -> str:
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise ProviderError("GEMINI_API_KEY is not set. Add it to .env, then restart Jarvis.")
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    contents = []
    for message in messages:
        role = "model" if message["role"] == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": message["content"]}]})
    response = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        params={"key": key},
        json={"systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]}, "contents": contents},
        timeout=(10, 75),
    )
    if not response.ok:
        raise _response_error(response, "Gemini")
    try:
        candidates = response.json()["candidates"]
        text = "".join(part.get("text", "") for part in candidates[0]["content"]["parts"])
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ProviderError("Gemini returned no usable text response.") from exc
    return text.strip() or "Gemini returned an empty response."


def _groq(messages: list[dict[str, str]]) -> str:
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise ProviderError("GROQ_API_KEY is not set. Add it to .env, then restart Jarvis.")
    model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    response = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={"model": model, "messages": [{"role": "system", "content": SYSTEM_PROMPT}, *messages], "temperature": 0.4},
        timeout=(10, 75),
    )
    if not response.ok:
        raise _response_error(response, "Groq")
    try:
        text = response.json()["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ProviderError("Groq returned no usable text response.") from exc
    return str(text).strip() or "Groq returned an empty response."


def chat(provider: str, messages: list[dict[str, str]]) -> str:
    provider = provider.strip().casefold()
    if provider == "gemini":
        return _gemini(messages)
    if provider == "groq":
        return _groq(messages)
    raise ProviderError(f"Unsupported AI provider: {provider}")
