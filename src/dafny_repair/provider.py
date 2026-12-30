"""OpenAI-compatible provider for the four models used in the paper."""

from __future__ import annotations

import json
from typing import Callable, Mapping
from urllib import error as urlerror
from urllib import request as urlrequest

from .config import (
    ModelProfile,
    PaperRequestSettings,
    REQUEST_SETTINGS,
)
from .prompt import SYSTEM_PROMPT


class ProviderError(RuntimeError):
    """Raised when an OpenAI-compatible request or response fails."""


class OpenAICompatibleProvider:
    """Raw Chat Completions client equivalent to the author's APIModels class."""

    def __init__(
        self,
        profile: ModelProfile,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 120.0,
        settings: PaperRequestSettings = REQUEST_SETTINGS,
        env: Mapping[str, str] | None = None,
        opener: Callable[..., object] = urlrequest.urlopen,
    ) -> None:
        self.profile = profile
        self.api_key = api_key or profile.resolve_api_key(env)
        self.base_url = (base_url or profile.base_url).rstrip("/")
        self.timeout = timeout
        self.settings = settings
        self._opener = opener

    @property
    def endpoint(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return f"{self.base_url}/chat/completions"

    def build_payload(self, user_prompt: str) -> dict[str, object]:
        return {
            "model": self.profile.model_id,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.settings.temperature,
            "max_tokens": self.settings.max_tokens,
        }

    def complete(self, user_prompt: str) -> str:
        payload = self.build_payload(user_prompt)
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urlrequest.Request(
            self.endpoint,
            data=data,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            response = self._opener(request, timeout=self.timeout)
            try:
                body = response.read()
            finally:
                close = getattr(response, "close", None)
                if close:
                    close()
        except urlerror.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:500]
            except Exception:
                detail = ""
            suffix = f": {detail}" if detail else ""
            raise ProviderError(
                f"HTTP {exc.code} from {self.endpoint}{suffix}"
            ) from exc
        except (urlerror.URLError, TimeoutError, OSError) as exc:
            raise ProviderError(f"Request to {self.endpoint} failed: {exc}") from exc

        if isinstance(body, bytes):
            content = body.decode("utf-8", errors="replace")
        else:
            content = str(body)
        try:
            parsed = json.loads(content)
            message_content = parsed["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise ProviderError(
                "OpenAI-compatible response is missing choices[0].message.content"
            ) from exc
        if not isinstance(message_content, str):
            raise ProviderError("choices[0].message.content is not a string")
        return message_content


def build_paper_provider(
    profile: ModelProfile,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(profile, api_key=api_key, base_url=base_url)
