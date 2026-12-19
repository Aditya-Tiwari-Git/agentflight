"""Fixed-host, bounded OpenAI-compatible adapter for opt-in live continuation."""

from __future__ import annotations

import json
from typing import Any

import httpx

OPENAI_CHAT_COMPLETIONS_URL = "https://api.openai.com/v1/chat/completions"
MAX_RESPONSE_BYTES = 64_000
MAX_PROMPT_CHARS = 12_000


class ProviderCallError(RuntimeError):
    """Safe provider error with no request headers, body, or key attached."""


class OpenAICompatibleProvider:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        timeout_seconds: float,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not api_key or len(api_key) > 512:
            raise ValueError("A bounded server-side provider key is required")
        if not model or len(model) > 120:
            raise ValueError("A bounded provider model name is required")
        self._api_key = api_key
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    @property
    def model(self) -> str:
        return self._model

    def complete(self, prompt: str, *, max_tokens: int) -> dict[str, Any]:
        if not 1 <= max_tokens <= 4096 or len(prompt) > MAX_PROMPT_CHARS:
            raise ValueError("Live request exceeds configured prompt or token bounds")
        try:
            with httpx.Client(
                timeout=httpx.Timeout(self._timeout_seconds),
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                with client.stream(
                    "POST",
                    OPENAI_CHAT_COMPLETIONS_URL,
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json={
                        "model": self._model,
                        "messages": [{"role": "user", "content": prompt}],
                        "max_tokens": max_tokens,
                        "temperature": 0.2,
                    },
                ) as response:
                    if response.status_code < 200 or response.status_code >= 300:
                        raise ProviderCallError("Live provider returned a non-success status")
                    body = bytearray()
                    for chunk in response.iter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_RESPONSE_BYTES:
                            raise ProviderCallError("Live provider response exceeded size limit")
            parsed = json.loads(body)
            content = parsed["choices"][0]["message"]["content"]
            usage = parsed.get("usage", {})
            if not isinstance(content, str) or not content.strip() or len(content) > 8000:
                raise ProviderCallError("Live provider returned an invalid completion")
            return {
                "text": content.strip(),
                "prompt_tokens": _bounded_usage(usage.get("prompt_tokens")),
                "completion_tokens": _bounded_usage(usage.get("completion_tokens")),
            }
        except ProviderCallError:
            raise
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderCallError("Live provider request failed or timed out") from exc


def _bounded_usage(value: object) -> int | None:
    return value if isinstance(value, int) and 0 <= value <= 1_000_000 else None
